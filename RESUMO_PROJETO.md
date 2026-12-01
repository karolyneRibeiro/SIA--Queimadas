# SIA-Queimadas — resumo do projeto

## Visão geral

O **SIA-Queimadas** é um protótipo acadêmico de emissão e apresentação de alertas de emergência para queimadas. Um operador prepara um alerta em Python, escolhe aparelhos de teste e o envia pelo Firebase Cloud Messaging (FCM). Um aplicativo Android recebe a mensagem e apresenta a instrução com sirene e uma confirmação local. O projeto também oferece um painel de monitoramento com dados públicos sobre focos, eventos de fogo e condições meteorológicas.

**Estado do projeto:** protótipo de bancada. A ocorrência e as coordenadas incluídas no alerta de resgate são informadas pelo operador para simulação. As fontes externas exibidas no painel não disparam alertas automaticamente. O sistema não realiza detecção própria de incêndios, seleção geográfica de destinatários nem Cell Broadcast.

## Componentes e tecnologias

| Componente | Tecnologia | Responsabilidade |
| --- | --- | --- |
| Aplicativo móvel | React Native 0.88, React 19, TypeScript e módulo nativo Kotlin | Receber alertas FCM, orientar permissões e apresentar alerta e sirene no Android. |
| Controlador e painel | Python, Flet e flet-map | Cadastrar aparelhos, selecionar destinatários, enviar alertas e visualizar dados de monitoramento. |
| API opcional | FastAPI e Uvicorn | Expor estado do serviço e uma rota autenticada de envio. |
| Serviços em nuvem | Firebase Cloud Messaging, Cloud Firestore, Authentication e App Distribution | Transportar mensagens, registrar instalações e distribuir versões beta aos testadores. |
| Persistência local | SQLite e JSON | Guardar a última consulta de monitoramento, histórico dos envios pelo painel e cadastro manual de aparelhos. |
| Dados externos | INPE, NASA FIRMS, Open-Meteo e OpenStreetMap | Alimentar indicadores, eventos, comparação de pontos, clima e mapa. |

A estrutura iOS existe no projeto React Native, mas o protótipo foi implementado e documentado para **Android**; iOS não foi homologado.

## Funcionamento dos alertas

1. O operador escolhe **População** ou **Serviços de resgate**, define o nível de perigo e escreve a instrução. Para serviços, também informa coordenadas.
2. O controlador seleciona um token FCM, um aparelho ou vários aparelhos de um grupo. O painel apresenta uma revisão antes do envio; o console de terminal exige uma confirmação explícita.
3. O servidor valida o conteúdo e envia uma *data message* de prioridade alta, com validade de 60 segundos, individualmente para cada token selecionado.
4. O app valida a mensagem recebida em primeiro plano ou pelo handler em segundo plano. Um módulo Kotlin guarda o alerta ativo e inicia a sirene local em repetição.
5. Em primeiro plano, o React Native mostra a tela de alerta. Em segundo plano, o Android usa sobreposição autorizada; na tela bloqueada, usa notificação com solicitação de tela cheia. O comportamento final depende das permissões e políticas do aparelho.
6. O botão **OK** encerra o áudio, restaura o volume anterior, remove o alerta ativo e fecha a interface de alerta. Essa confirmação não é transmitida ao servidor.

O payload contém `tipo_alerta`, `nivel_perigo`, `instrucao` e, nos alertas para serviços, `coordenadas`. O tipo serviços oferece abertura da rota em um aplicativo de mapas. Apenas um alerta fica ativo no aparelho por vez; uma nova mensagem substitui a anterior. O recebimento do ID de mensagem pelo servidor indica aceitação pelo FCM, **não** entrega nem leitura no celular.

## Aplicativo Android

- Solicita e verifica permissões de notificações, sobreposição, tela cheia e bateria, além de mostrar o estado de preparação do aparelho.
- Obtém o token FCM e acompanha sua renovação. O token pode ser usado para cadastro manual de contingência.
- Registra automaticamente a instalação em `prototype_devices/{uid}` no Firestore por autenticação anônima, incluindo token, modelo e versão instalada.
- Com permissão de localização, registra uma posição recente, precisão e horário ao abrir o app ou pelo botão de atualização. Não há rastreamento contínuo em segundo plano, e a posição não seleciona destinatários.
- Permite aguardar alertas em segundo plano e executar testes locais de alerta e tela bloqueada. Esses testes locais não verificam a entrega pelo FCM.
- Na variante beta, consulta atualizações pelo Firebase App Distribution ao abrir ou retomar a tela principal; a instalação do APK exige confirmação do Android.

## Controlador, API e painel

O projeto oferece três formas de preparar o envio:

- **Terminal simples:** [send_alert.py](./server/send_alert.py) recebe os dados do alerta, um token e a confirmação `ENVIAR`.
- **Console de protótipo:** [prototype_console.py](./server/prototype_console.py) gerencia cadastro manual de aparelhos, perfis e grupos, com escolha de um aparelho ou de todos os aparelhos do grupo.
- **Painel gráfico:** [flet_console.py](./server/flet_console.py) reúne cadastro, atualização de aparelhos registrados no Firestore, seleção de destinatários, revisão e envio, além de visualizações de monitoramento.

A API em [main.py](./server/app/main.py) expõe `/`, `/health`, `/api/status` e `POST /api/alerts`. A rota de envio requer o cabeçalho `X-API-Key` e a variável `ALERT_API_KEY`; sem configuração, o envio pela API fica indisponível. A conta de serviço Firebase permanece no servidor e não deve ser incorporada ao aplicativo.

## Monitoramento no painel

- **Focos do INPE:** contagens nas últimas 24 horas e nos últimos sete dias, distribuição pelas cinco regiões brasileiras e lista paginada com filtros de região e período. Os registros filtrados podem ser exportados em CSV com horário UTC.
- **Mapa:** amostra visual de até 120 focos recentes do INPE sobre mosaicos OpenStreetMap. Ao escolher um foco, o painel delimita geometricamente observações próximas, dentro de 10 km e seis horas. Essa área geométrica **não mede a área queimada**.
- **Comparação NASA FIRMS:** pontos MODIS próximos de observações INPE, dentro de 5 km e duas horas, aparecem em outra cor. A correspondência entre catálogos não confirma um incêndio de forma independente.
- **Eventos de fogo do INPE:** consulta o produto provisório de eventos ativos, mostra quantidade, soma das áreas estimadas fornecidas pela fonte e prévia de contornos. Esses valores não equivalem à área queimada no dia nem a ocorrências confirmadas em campo.
- **Clima por região:** consulta a Open-Meteo para uma cidade de referência por região: Manaus, Recife, Brasília, São Paulo ou Porto Alegre. Exibe temperatura, umidade, vento, índice UV e visibilidade; a leitura da cidade não representa toda a região.
- **Histórico:** registra as tentativas feitas pelo próprio painel, com destinatário, tipo, perigo, horário e resultado. Envios anteriores ou feitos por outros meios não aparecem nesse histórico.

O painel guarda a última consulta de monitoramento e as últimas leituras meteorológicas em SQLite para exibição quando uma fonte externa falha. A consulta INPE é atualizada ao abrir e aproximadamente a cada 15 minutos; a de eventos, ao abrir e aproximadamente a cada hora. A consulta externa e a atualização da lista de aparelhos dependem de internet.

## Dados e segurança

| Dado | Local | Observação |
| --- | --- | --- |
| Instalações e tokens automáticos | Cloud Firestore, coleção `prototype_devices` | As regras permitem à instalação anônima criar/atualizar apenas o próprio registro; a leitura é feita pelo servidor via Admin SDK. |
| Cadastro manual e grupos | `server/prototype_devices.json` | Arquivo local com tokens; fica fora do versionamento. |
| Consulta de monitoramento e clima | `server/monitoring.sqlite3` | Última consulta salva localmente; não sincroniza com a nuvem. |
| Histórico dos envios pelo painel | `server/alert_history.sqlite3` | Registro local; não armazena tokens FCM nem IDs das mensagens. |
| Configuração privada | `.env` e `server/serviceAccountKey.json` | Credenciais locais do servidor; não devem ser publicadas nem incluídas no APK. |

As regras de acesso estão em [firestore.rules](./firestore.rules). O cadastro automático requer Firebase Authentication com login anônimo habilitado. O painel, por possuir credenciais e capacidade de envio real, é destinado a uso local controlado.

## Execução e validação

- **Painel:** selecionar o Python do ambiente `.venv` e executar [abrir_painel.py](./abrir_painel.py), ou usar a tarefa **Painel Flet: abrir** do VS Code. As dependências estão em [requirements.txt](./server/requirements.txt).
- **Aplicativo:** em `mobile`, executar `npm ci`, `npm start` e `npm run android`, com Node.js 22.11 ou superior, JDK compatível, Android SDK e um aparelho ou emulador configurado. Os scripts estão em [package.json](./mobile/package.json).
- **API opcional:** em `server`, executar `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload` após configurar as dependências e credenciais.
- **APK de teste:** em `mobile/android`, executar `.\gradlew.bat :app:assembleRelease --console=plain`. A configuração atual usa assinatura de desenvolvimento e não serve para publicação em produção.
- **Verificações automatizadas:** `npm run typecheck`, `npm run lint` e `npm test -- --runInBand` no diretório `mobile`; `..\.venv\Scripts\python.exe -m unittest discover -s tests -v` em `server`.
- **Validação física:** recepção FCM, tela bloqueada, permissões, sirene e comportamento em aparelhos diferentes exigem testes em dispositivos reais.

## Limitações e evolução prevista

O sistema não substitui uma plataforma oficial de alerta. Não há Cell Broadcast, geofencing, confirmação remota de recebimento ou leitura, banco operacional de ocorrências confirmadas, detecção automática de incêndios ou distribuição em produção. O Android pode restringir a abertura em tela cheia e a atividade em segundo plano; o modo Não Perturbe está fora da validação atual. Os dados INPE/NASA são observações e produtos de monitoramento, sujeitos às limitações de cada fonte.

Uma evolução futura descrita na documentação inclui ingestão e validação de ocorrências reais, decisão autorizada de alertar, seleção por área e perfil, fila de distribuição, auditoria e confirmação no servidor. Essas capacidades são propostas, não funcionalidades já entregues.

## Documentação de referência

- [README principal](./README.md): visão inicial, execução e testes.
- [Backend e painel](./server/README.md): operação detalhada dos controladores, API, dados e interface.
- [Aplicativo móvel](./mobile/README.md): comportamento Android, permissões e fluxo de recepção.
- [Fluxo das notificações](./docs/FLUXO_NOTIFICACOES.md): sequência técnica e proposta de evolução.
- [Validação](./docs/VALIDACAO.md): correspondência com os requisitos e roteiro de homologação.
- [Distribuição do APK](./docs/DISTRIBUICAO_APK.md): geração e entrega de versões de teste.
- PDFs na raiz do repositório: documento de arquitetura e escopo e guia de desenvolvimento do projeto.
