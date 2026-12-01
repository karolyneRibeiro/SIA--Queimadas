# SIA-Queimadas — modelo de dados e infraestrutura

Este documento descreve o **protótipo implementado**. O [resumo funcional](./RESUMO_PROJETO.md) apresenta o comportamento geral. Aqui, **MER** significa Modelo Entidade-Relacionamento (visão conceitual), **modelo lógico** define entidades, atributos e identificadores, e **DER** representa as estruturas persistidas. Os diagramas abaixo foram reconstruídos a partir do código atual; são documentação do estado observado, não um esquema único previamente implantado.

## 1. Limites do modelo

O sistema não usa um banco central único. As informações estão distribuídas entre **Cloud Firestore**, dois arquivos **SQLite**, um cadastro **JSON** no computador do operador e **SharedPreferences** no Android. O FCM é transporte de mensagens; não é o banco de ocorrências. Os CSVs e o GeoPackage de terceiros são fontes de consulta. Não existe tabela de incêndios confirmados, histórico global de alertas nem chave estrangeira entre os diferentes armazenamentos.

| Armazenamento | Local | Papel | Duração efetiva |
| --- | --- | --- | --- |
| Cloud Firestore | Projeto Firebase, `prototype_devices/{uid}` | Cadastro automático de instalações Android e última posição autorizada | Documento atualizado pela própria instalação. |
| JSON | `server/prototype_devices.json` | Cadastro operacional local de aparelhos, perfis e grupos | Mantido até edição/remoção pelo operador. |
| SQLite de monitoramento | `server/monitoring.sqlite3` | Última leitura de focos INPE/NASA, eventos INPE e clima | Cada conjunto mantém a leitura mais recente, sem série histórica completa. |
| SQLite de envios | `server/alert_history.sqlite3` | Tentativas de envio feitas pelo painel Flet | Acumula uma linha por destinatário e tentativa. |
| SharedPreferences | Armazenamento privado do aplicativo Android | Alerta ativo, deduplicação imediata, etapa de preparo e estado de atualização | Estado local do aparelho; não sincronizado com o servidor. |

Os dois SQLite têm propósitos diferentes e **não possuem relacionamento físico entre si**. O JSON é um arquivo estruturado, não um banco relacional. O Firestore é um banco de documentos. O armazenamento Android é chave/valor.

## 2. MER conceitual

Entidades do domínio observáveis no protótipo:

- **Instalação**: identidade anônima de uma instalação do app, seu token atual e metadados Android.
- **Aparelho cadastrado**: identificação, perfil e grupo definidos pelo operador; pode ser associado a uma instalação automática.
- **Lote de envio** e **tentativa de envio**: a operação do painel e seu resultado para cada destinatário.
- **Consulta de monitoramento**, **detecção** e **ponto de mapa**: leitura mais recente e observações recebidas de INPE/NASA.
- **Leitura meteorológica**: última medição consultada para uma cidade representativa da região.
- **Consulta de eventos** e **evento de fogo**: último produto provisório de eventos ativos publicado pelo INPE.
- **Alerta ativo**: mensagem atualmente guardada no aparelho à espera de OK.

```mermaid
erDiagram
    INSTALACAO o|--o| APARELHO_CADASTRADO : "associada por UID ou token"
    APARELHO_CADASTRADO o|--o{ TENTATIVA_ENVIO : "destinatário registrado por ID"
    LOTE_ENVIO ||--|{ TENTATIVA_ENVIO : "contém"
    CONSULTA_MONITORAMENTO ||--o{ DETECCAO : "contém"
    CONSULTA_MONITORAMENTO ||--o{ PONTO_MAPA : "contém"
    CONSULTA_EVENTOS ||--o{ EVENTO_FOGO : "contém"
    INSTALACAO o|--o| ALERTA_ATIVO : "pode apresentar"
```

**Interpretação das relações:** `LOTE_ENVIO` e `CONSULTA_MONITORAMENTO` ajudam a explicar o domínio, mas não implicam tabelas relacionais completas ou FKs. A associação instalação/aparelho é feita pelo código, primeiro por `cloud_uid` e, em alguns casos, pelo token FCM. A tentativa conserva uma cópia do ID e nome do destinatário no momento do envio; não depende da manutenção posterior do cadastro. A leitura meteorológica é independente da consulta INPE.

## 3. Modelo lógico de dados

### 3.1 Identificadores e atributos

| Entidade lógica | Identificador | Atributos principais | Materialização |
| --- | --- | --- | --- |
| Instalação | `uid` anônimo do Firebase Auth, usado como ID do documento | `fcmToken`, `platform`, `model`, `manufacturer`, `versionName`, `versionCode`, `lastSeen`, `lastLocation` | Firestore. |
| Última localização | Integrada ao documento da instalação | `latitude`, `longitude`, `accuracyMeters`, `capturedAtMs` | Mapa `lastLocation` no Firestore; não há coleção própria. |
| Aparelho cadastrado | `id` local, único sem diferenciar maiúsculas/minúsculas | `name`, `profile`, `group`, `token`; opcionais como `cloud_uid`, modelo, versão e última posição | Objeto no array JSON local. |
| Lote de envio | `batch_id` UUID | Instante da operação implícito nas linhas | Valor repetido nas tentativas; não há tabela `batch`. |
| Tentativa de envio | `id` inteiro local | `batch_id`, `sent_at`, `recipient_id`, `recipient_name`, `alert_type`, `danger_level`, `instruction`, `coordinates`, `accepted` | SQLite de histórico. |
| Consulta de monitoramento | `id = 1` e `snapshot_id` UUID | Datas de atualização/gravação, totais 24 h/7 d, contagem por região, estado NASA | SQLite de monitoramento. |
| Detecção | `position` no conjunto atual | Data, região, estado, satélite, latitude e longitude opcionais | SQLite de monitoramento. |
| Ponto de mapa | (`source`, `position`) | Data, latitude e longitude; fonte `inpe` ou `nasa` | SQLite de monitoramento. |
| Leitura meteorológica | `region` | Cidade de referência, datas, temperatura, umidade, vento, UV e visibilidade | SQLite de monitoramento. |
| Consulta de eventos | `id = 1` | Data da fonte e data da gravação | SQLite de monitoramento. |
| Evento de fogo | `event_id` da fonte | Tipo, status, datas, área estimada, municípios, estados e geometria | SQLite de monitoramento. |
| Alerta ativo | Chave `active` | JSON do payload recebido, ID da última mensagem e horário de recepção | SharedPreferences `emergency` no Android. |

### 3.2 Regras de negócio e cardinalidade

- Uma instalação possui **no máximo um** documento `prototype_devices/{uid}`. O token pode mudar, sem alterar o UID anônimo enquanto a identidade da instalação for preservada.
- Um aparelho no cadastro local pertence a **um perfil** (`populacao` ou `servicos`) e **um grupo textual**. Grupo não é uma entidade persistida separadamente: é derivado dos valores dos aparelhos.
- Um lote de envio gera **uma tentativa por destinatário** no histórico do painel. O `batch_id` agrupa linhas, mas não tem tabela pai nem integridade referencial declarada.
- Há **uma consulta principal de monitoramento por vez** e **uma consulta de eventos por vez**, ambas representadas por `id = 1`. Detecções e pontos são substituídos na atualização; a relação com a consulta é lógica, sem coluna `snapshot_id` nem FK nas tabelas filhas.
- A comparação NASA pertence ao `snapshot_id` corrente. O código rejeita a gravação se outra consulta INPE já substituiu a anterior.
- Cada região mantém **uma última leitura meteorológica**. Uma leitura mais antiga não substitui uma mais recente.
- O aparelho mantém **um alerta ativo**. Outro alerta pode substituí-lo; o OK remove o estado ativo. Esse alerta não vira automaticamente uma linha no histórico do servidor.

## 4. DER físico implementado

### 4.1 SQLite de monitoramento

O esquema é criado por [monitoring_store.py](./server/app/monitoring_store.py) sob demanda. O DER a seguir mostra **somente as relações lógicas** entre as tabelas: o código ativa `PRAGMA foreign_keys = ON`, mas o `CREATE TABLE` não declara nenhuma `FOREIGN KEY`.

```mermaid
erDiagram
    monitoring_snapshot ||--o{ monitoring_detections : "conjunto atual, sem FK"
    monitoring_snapshot ||--o{ monitoring_points : "conjunto atual, sem FK"
    fire_events_snapshot ||--o{ fire_events : "conjunto atual, sem FK"

    monitoring_snapshot {
        INTEGER id PK "sempre 1"
        TEXT snapshot_id UK
        TEXT updated_at
        TEXT saved_at
        INTEGER last_24h
        INTEGER last_7d
        TEXT by_region "JSON"
        TEXT nasa_status
        INTEGER nasa_matches "opcional"
        INTEGER nasa_examined "opcional"
        TEXT nasa_error "opcional"
    }
    monitoring_detections {
        INTEGER position PK
        TEXT recorded_at
        TEXT region
        TEXT state
        TEXT satellite
        REAL latitude "opcional"
        REAL longitude "opcional"
    }
    monitoring_points {
        TEXT source PK "inpe ou nasa"
        INTEGER position PK
        TEXT recorded_at
        REAL latitude
        REAL longitude
    }
    region_weather {
        TEXT region PK
        TEXT location
        TEXT observed_at
        TEXT saved_at
        REAL temperature_c
        REAL humidity_pct
        REAL wind_kmh
        REAL uv_index
        REAL visibility_km
    }
    fire_events_snapshot {
        INTEGER id PK "sempre 1"
        TEXT updated_at
        TEXT saved_at
    }
    fire_events {
        INTEGER event_id PK
        TEXT fire_type
        TEXT status
        TEXT started_at
        TEXT last_seen_at
        REAL area_km2 "opcional"
        TEXT municipalities
        TEXT states
        TEXT last_focus_at "opcional"
        BLOB geometry "opcional"
    }
```

`by_region` é JSON serializado dentro de uma coluna `TEXT`. `geometry` guarda a geometria GeoPackage do evento como `BLOB`; o painel extrai apenas uma prévia dos contornos para exibição. As datas são guardadas como texto em formato ISO 8601. A tabela `monitoring_points` tem chave primária composta (`source`, `position`). As detecções não têm uma chave estável da fonte: `position` é a posição na última consulta.

### 4.2 SQLite de histórico de envios

O esquema é criado por [alert_history.py](./server/app/alert_history.py) no primeiro registro:

```mermaid
erDiagram
    alert_dispatches {
        INTEGER id PK
        TEXT batch_id
        TEXT sent_at
        TEXT recipient_id
        TEXT recipient_name
        TEXT alert_type
        TEXT danger_level
        TEXT instruction
        TEXT coordinates
        INTEGER accepted "0 ou 1"
    }
```

`recipient_id` é uma cópia do identificador local, não uma FK. `accepted = 1` indica que o FCM aceitou a solicitação; não confirma entrega, leitura ou ação do usuário. A tabela não grava o token FCM nem o ID da mensagem retornado pelo Firebase. Somente envios do painel Flet entram aqui; o console de terminal e a API não alimentam essa tabela.

### 4.3 Documento Firestore, JSON e estado Android

```text
prototype_devices/{uid}                 # Firestore: um documento por instalação
  fcmToken: string
  platform: "android"
  model: string
  manufacturer?: string
  versionName?: string
  versionCode?: number
  lastSeen: timestamp do servidor
  lastLocation?: {
    latitude: number,
    longitude: number,
    accuracyMeters: number,
    capturedAtMs: number
  }

server/prototype_devices.json            # Array de objetos locais
  [{ id, name, profile, group, token,
     cloud_uid?, model?, manufacturer?, version_name?, version_code?,
     last_seen?, latitude?, longitude?, location_accuracy_meters?,
     location_captured_at? }]

Android SharedPreferences
  emergency: active, lastMessageId, receivedAt
  setup: stage
  updates: status e outros estados da consulta de versão
```

O cadastro automático é escrito pelo aplicativo em [deviceRegistration.ts](./mobile/src/deviceRegistration.ts). A leitura pelo servidor e a conciliação com o JSON estão em [device_directory.py](./server/app/device_directory.py). O cadastro local exige `id`, `name`, `profile`, `group` e `token`; os demais campos são opcionais e podem vir da nuvem. O arquivo contém tokens e deve ser tratado como dado operacional privado.

## 5. Tratamento e ciclo de vida dos dados

### Cadastro e conciliação

O app autentica anonimamente no Firebase, usa o UID como ID do documento e executa `setDoc(..., {merge: true})`. Assim, a atualização do token e dos metadados não elimina uma `lastLocation` antiga quando não há nova posição autorizada. O campo `lastSeen` usa horário do servidor. O painel consulta os documentos ao abrir e periodicamente, combina-os com o cadastro local e preserva nome, perfil e grupo editados pelo operador. A correspondência usa `cloud_uid`; na primeira associação, pode usar o token. Uma instalação desconhecida ganha identificação `AUTO-...`, perfil padrão `populacao` e grupo `Sem grupo`. A gravação do JSON usa arquivo temporário seguido de substituição atômica; a leitura valida campos obrigatórios, perfis e IDs duplicados.

### Monitoramento

Os CSVs diários do INPE são convertidos em detecções, totais e pontos. O painel consulta também o CSV MODIS da NASA FIRMS para comparação espacial/temporal e o GeoPackage de eventos ativos do INPE. A Open-Meteo fornece uma leitura pontual por cidade de referência. Essas fontes são **somente leitura**; não criam automaticamente alertas FCM. O mapa usa mosaicos OpenStreetMap, que não são armazenados nessas tabelas.

`save_summary` substitui, em uma transação SQLite, o resumo INPE, as detecções e os pontos, e gera um novo `snapshot_id`. A comparação NASA é gravada depois apenas se o ID ainda corresponder à consulta atual; uma falha deixa o estado `unavailable` e remove os pontos NASA anteriores. `save_fire_events` também substitui o conjunto de eventos em transação. `save_region_weather` usa *upsert* por região e só troca a leitura se o horário recebido não for anterior ao salvo. Se uma nova consulta externa falha antes da gravação, a última leitura local pode continuar visível com aviso de desatualização. O cache guarda o **último estado**, não uma linha do tempo completa.

### Envio e estado no aparelho

O servidor valida tipo, perigo, instrução e latitude/longitude quando necessárias. Cada destinatário recebe uma mensagem FCM individual de dados, prioridade Android alta e TTL de 60 segundos. Após a tentativa do painel, uma transação grava uma linha de histórico por destinatário; falha de gravação do histórico não altera o resultado já obtido do FCM. No Android, a mensagem ativa é guardada como JSON em SharedPreferences antes da apresentação. O último ID FCM evita repetição imediata do mesmo alerta. O OK remove `active`; essa confirmação é **somente local**, sem evento de retorno ao backend.

### Proteção e limitações de integridade

As [regras do Firestore](./firestore.rules) permitem à instalação autenticada anonimamente criar ou atualizar apenas seu próprio documento, com campos e valores validados; leitura e exclusão pelo cliente são negadas. O servidor usa Firebase Admin SDK com conta de serviço. A API de envio exige `X-API-Key` se habilitada. `.env`, a conta de serviço, os SQLite e o JSON local estão excluídos do Git por [.gitignore](./.gitignore). A ausência de FKs entre armazenamentos significa que exclusão, troca de token e conciliação dependem do código; não há garantia transacional distribuída entre Firestore, JSON e SQLite. Não há política automática de retenção ou cópia de segurança implementada para esses arquivos locais.

## 6. Infraestrutura e fluxo de comunicação

```mermaid
flowchart LR
    OP[Operador] --> FLET[Painel Flet ou consoles Python]
    OP --> API[FastAPI opcional]
    FLET <--> JSON[Cadastro JSON local]
    FLET <--> MON[SQLite monitoramento]
    FLET --> HIST[SQLite histórico]
    FLET --> SRC[INPE / NASA / Open-Meteo]
    FLET --> MAP[OpenStreetMap]
    FLET --> FS[Cloud Firestore]
    APP[App Android React Native + Kotlin] --> AUTH[Firebase Auth anônimo]
    APP --> FS
    FLET --> ADMIN[Firebase Admin SDK]
    API --> ADMIN
    ADMIN --> FCM[Firebase Cloud Messaging]
    FCM --> APP
    APP <--> PREF[SharedPreferences locais]
    DIST[Firebase App Distribution] --> APP
```

| Camada | Implantação e dependências |
| --- | --- |
| Cliente | APK Android React Native com módulo Kotlin. Requer Google Play Services/FCM, internet e permissões locais. Android mínimo configurado: API 24; `compileSdk` e `targetSdk`: 35. A estrutura iOS não foi homologada. |
| Estação do operador | Python com FastAPI, Firebase Admin SDK, Flet e flet-map. O painel é aplicativo desktop local; a API é opcional e não precisa estar ativa para os consoles enviarem mensagens. |
| Nuvem Firebase | Authentication anônimo, Cloud Firestore, FCM e App Distribution para a variante beta. A credencial Admin fica somente no computador/servidor. |
| Fontes externas | INPE, NASA FIRMS e Open-Meteo são acessados pela estação do operador; OpenStreetMap entrega mosaicos do mapa. Falhas de rede limitam a atualização. |
| Build e distribuição | Node.js e npm para o app; Gradle, Android SDK e JDK para o APK. O script [publish-beta.ps1](./scripts/publish-beta.ps1) executa verificações, aumenta a versão, compila e envia a variante beta aos testadores. A assinatura atual é de desenvolvimento e serve a testes controlados. |

A configuração Python vem do `.env` na raiz, lido por [config.py](./server/app/config.py). O servidor encontra a conta de serviço pelo caminho configurado ou pelo arquivo local padrão. O aplicativo usa sua configuração Firebase Android, sem incorporar essa chave privada. O endpoint HTTP de envio está em [main.py](./server/app/main.py); a preparação do payload e chamada ao FCM estão em [alerts.py](./server/app/alerts.py). O projeto não define contêiner, orquestrador, fila de mensagens, banco relacional remoto ou implantação pública da API.

## 7. Arquivos que definem o modelo

- [monitoring_store.py](./server/app/monitoring_store.py): DDL, transações e leitura do SQLite de monitoramento.
- [alert_history.py](./server/app/alert_history.py): DDL e gravação do histórico de envios.
- [prototype_console.py](./server/prototype_console.py): formato e validação do cadastro JSON.
- [deviceRegistration.ts](./mobile/src/deviceRegistration.ts) e [device_directory.py](./server/app/device_directory.py): contrato e conciliação dos documentos Firestore.
- [firestore.rules](./firestore.rules): controle de acesso e validação do cadastro na nuvem.
- [EmergencyAlertsModule.kt](./mobile/android/app/src/main/java/com/br.com.projetoa3.siaqueimadas/EmergencyAlertsModule.kt): estado persistido do alerta no Android.
- [fire_data.py](./server/app/fire_data.py), [fire_events.py](./server/app/fire_events.py) e [weather_data.py](./server/app/weather_data.py): transformação dos dados externos.
