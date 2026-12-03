# Publicação do site público e da API no Render

O site estático em `web/` consulta a API pública de leitura em `server/app/public_api.py`. O painel Flet, o APK e a API operacional permanecem separados. Use a branch atual `main`; não é necessário criar outra branch.

## 1. Antes de conectar o repositório

Inclua no push `web/`, `scripts/build_public_site.py`, `server/app/public_api.py`, `server/requirements-public.txt` e `server/assets/wildfire-web.png`. A imagem de fundo não é gerada automaticamente. Não envie `.env`, `server/serviceAccountKey.json` nem bancos SQLite locais.

## 2. Web Service da API (crie primeiro)

| Campo do painel Render | Valor |
| --- | --- |
| Tipo | Web Service |
| Branch | `main` |
| Language | Python 3 |
| Root Directory | `server` |
| Build Command | `pip install -r requirements-public.txt` |
| Start Command | `python -m uvicorn app.public_api:app --host 0.0.0.0 --port $PORT` |
| Health Check Path | `/health` |
| Instâncias/workers | Uma instância, um worker Uvicorn |

O endpoint `/health` não depende de fontes externas. Depois do deploy, teste `https://SUA-API.onrender.com/health` e guarde essa origem HTTPS para o site. A API pública também oferece `/api/v1/focos` (com resumo INPE de 24 h e 7 dias), `/api/v1/locais?q=...` e `/api/v1/proximos?latitude=...&longitude=...&raio_km=25&periodo_h=24`. Todas as rotas são somente de consulta; a API não expõe aparelhos nem envio de alertas.

Variáveis do **Web Service**:

| Variável | Uso |
| --- | --- |
| `PUBLIC_SITE_ORIGINS` | Obrigatória para o navegador: origem HTTPS exata do Static Site, sem barra final. Aceita várias origens separadas por vírgula. Configure assim que souber a URL do site e refaça o deploy da API. |
| `PUBLIC_REFRESH_SECONDS` | Opcional; padrão `900` (15 minutos). |
| `PUBLIC_RETRY_SECONDS` | Opcional; padrão `60` após falha. |
| `PUBLIC_MAX_POINTS_PER_SOURCE` | Opcional; padrão `300` marcadores por fonte na resposta. Os totais continuam completos. |

**Não configure `MAP_KEY`:** esta implementação usa os arquivos CSV públicos de INPE e NASA VIIRS já utilizados pelo projeto, sem chave FIRMS. Nenhuma variável de Firebase é necessária para esta API.

## 3. Static Site (crie após obter a URL da API)

| Campo do painel Render | Valor |
| --- | --- |
| Tipo | Static Site |
| Branch | `main` |
| Root Directory | Deixar em branco (raiz do repositório) |
| Build Command | `python3 scripts/build_public_site.py` |
| Publish Directory | `web-dist` |

Variável de **build do Static Site**:

| Variável | Uso |
| --- | --- |
| `PUBLIC_API_BASE_URL` | Obrigatória: origem HTTPS da API, por exemplo `https://SUA-API.onrender.com`, sem caminho e sem barra final. É pública e vai para `config.js`; nunca coloque segredos aqui. |
| `SKIP_INSTALL_DEPS` | Recomendado: `true`. O site estático usa apenas a biblioteca padrão do Python no build e não precisa instalar as dependências da raiz. |

Depois de criar o Static Site, copie sua origem HTTPS, ajuste `PUBLIC_SITE_ORIGINS` no Web Service e refaça o deploy da API. Abra o site em aba anônima e confirme que `/api/v1/focos` retorna JSON e que o mapa exibe INPE e NASA.

## 4. Teste local (PowerShell, dois terminais)

Na raiz do projeto, instale as dependências da API no ambiente virtual já existente e gere o site:

```powershell
.\.venv\Scripts\python.exe -m pip install -r server\requirements-public.txt
$env:PUBLIC_API_BASE_URL = 'http://127.0.0.1:8000'
.\.venv\Scripts\python.exe scripts\build_public_site.py
```

Terminal 1, a partir da raiz:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.public_api:app --app-dir server --host 127.0.0.1 --port 8000
```

Terminal 2, também na raiz:

```powershell
.\.venv\Scripts\python.exe -m http.server 8080 --bind 127.0.0.1 --directory web-dist
```

Abra `http://127.0.0.1:8080/`, `http://127.0.0.1:8000/health` e `http://127.0.0.1:8000/api/v1/focos`. As origens locais `127.0.0.1:8080` e `localhost:8080` já são permitidas pelo CORS.

## 5. Limites conhecidos

O cache de cada fonte fica em memória por processo. No plano gratuito, o Web Service pode dormir e reiniciar, perdendo o cache; a primeira consulta após isso aguarda nova coleta. Uma fonte pode ficar indisponível enquanto a outra continua atendendo. `503` significa que nenhuma fonte possui coleta válida. Uma coleta válida com zero pontos responde `200`.

A busca de proximidade usa o catálogo INPE completo dos últimos sete dias mantido no cache do processo, não a amostra de marcadores do mapa. Isso aumenta o uso de memória frente à versão inicial; acompanhe a memória da instância e a latência das buscas no Render após o deploy. O cálculo e a busca de locais têm concorrência limitada a quatro tarefas por instância.

Termos de busca por cidade ou CEP não são guardados pelo cache da aplicação, mas a URL GET pode aparecer nos logs de acesso do servidor e é enviada aos serviços externos de localização. Se o acesso público crescer, revise a retenção desses logs e os limites de uso dos provedores.

Os pontos do INPE são do Brasil nas últimas 24 horas. Os da NASA VIIRS são do produto América do Sul nas últimas 24 horas; **não** some as duas contagens como número de incêndios. A resposta pode limitar os marcadores enviados; consulte `limitado`, `total_pontos`, `idade_segundos`, `estado` e `ultima_coleta_utc` por fonte.

Os testes locais de 40 consultas verificam a ausência de coletas duplicadas, mas não garantem que o plano Free suporte 40 navegadores reais. Depois do deploy, meça latência e memória com 20–40 sessões antes da apresentação.
