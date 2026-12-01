# Validação e correspondência com o escopo

Referências: [Documento de Arquitetura e Escopo](../Documento%20de%20Arquitetura%20e%20Escopo%20-%20SIA-Queimadas.pdf) e [Guia de Desenvolvimento IA](../Guia%20de%20Desenvolvimento%20IA%20-%20SIA-Queimadas.pdf).

## Matriz de requisitos

**Escopo atualizado por solicitação do usuário:** priorizar recepção sem interface aberta e tela bloqueada. Não Perturbe foi adiado e não é critério de aceite desta etapa. As evidências das etapas anteriores são mantidas abaixo como histórico.

| Requisito | Implementação | Validação necessária |
|---|---|---|
| React Native CLI + Python + Firebase | Projeto mantido com módulos nativos e controlador | Compilação + envio real ao aparelho |
| Data messages para população e serviços | Payload validado no servidor e cliente; sem objeto notification | Testes Python/Jest + FCM real |
| Coordenadas para serviços | Latitude/longitude finitas e dentro dos limites | Testes de valores válidos e inválidos |
| FCM em foreground e background | API modular instalada; onMessage e setBackgroundMessageHandler | Jest verifica encaminhamento; entrega real depende do dispositivo |
| Permissões especiais | Manifesto e atalhos de configuração | Conferir concessão efetiva no aparelho |
| Tela cidadã preta, texto branco em caixa alta | Tela React Native e sobreposição nativa | Jest verifica conteúdo; verificar layout no aparelho |
| Confirmação OK | Encerra serviço, áudio, sobreposição e alerta persistido | Jest verifica chamada; confirmar silêncio/restauração de volume no aparelho |
| Tela de serviços e rota | Gravidade, instrução, coordenadas, horário local na sobreposição; intent geo | Jest verifica intent; testar Maps/Waze instalado |
| Sirene local contínua no máximo | MediaPlayer, USAGE_ALARM e restauração de volume ao encerrar | Teste físico de áudio |
| Wake lock / tela bloqueada | Wake lock do MediaPlayer, full-screen intent e turnScreenOn/showWhenLocked | Teste físico por versão/fabricante |
| Ignorar Não Perturbe em qualquer condição | Adiado por solicitação do usuário; política do sistema preservada | Fora do aceite desta etapa |
| Voltar não dispensa alerta | Listener React Native e captura de Back na sobreposição | Jest + gesto/botão no aparelho; Home/Recentes continuam sob controle do Android |
| Latência menor que 5 segundos | Prioridade alta; TTL 60 segundos | Medir com envio real; sem garantia de SLA do FCM |
| Sem cadastro de cidadãos | Sem login; token de dispositivo usado no teste de bancada | Conferência de fluxo |
| Geolocalização simulada | Coordenadas recebidas do controlador; um token destinatário | Não há segmentação de área nem detecção de incêndio |

## Ajustes técnicos em relação aos PDFs

- Sirene em WAV PCM em vez de MP3: áudio local próprio, em loop, sem download.
- Android moderno exige notificação do serviço em primeiro plano. Ela é silenciosa; o som vem do MediaPlayer, como exige a intenção do guia.
- Full-screen intent e sobreposição dependem de concessão e políticas do Android. Um wake lock não concede permissão de abrir telas.
- Não Perturbe com todos os alarmes bloqueados não pode ser tratado como garantia de som. O aplicativo não modifica a política global para simular um resultado aprovado.
- FCM não é Cell Broadcast: precisa de internet e registro/token. Force-stop nas configurações impede a recepção até reabrir o app.
- A API HTTP adicional exige X-API-Key; o controlador previsto no escopo funciona independentemente dela.
- A nova mensagem substitui o alerta ativo; não há fila de ocorrências ou banco de histórico nesta etapa.

Referências técnicas: [FCM em background](https://rnfirebase.io/messaging/usage), [notificações de tela cheia](https://developer.android.com/develop/ui/views/notifications/time-sensitive), [restrições de serviços em background](https://developer.android.com/develop/background-work/services/fgs/restrictions-bg-start), [mudanças do Não Perturbe no Android 15](https://developer.android.com/about/versions/15/behavior-changes-15#dnd-changes).

## Evidências automatizadas

Em 13/11/2026, o APK release universal para teste fechado foi gerado com `:app:assembleRelease` e passou em `apksigner verify` (esquema v2). O `aapt` confirmou pacote `br.com.projetoa3.siaqueimadas`, versão 1.0 (código 1), mínimo Android 7.0/API 24 e arquiteturas `arm64-v8a`, `armeabi-v7a`, `x86` e `x86_64`. O arquivo inicial incluía `assets/index.android.bundle` e não incluía a credencial do servidor nem o cadastro local de tokens. A assinatura ainda é `Android Debug`, apropriada somente para teste controlado. O [guia de distribuição](./DISTRIBUICAO_APK.md) explica instalação sem ADB; upload ao Firebase App Distribution continua por validar.

Após a correção da apresentação em segundo plano, o APK release foi recompilado em 13/11/2026: `BUILD SUCCESSFUL`, 57.222.417 bytes, assinatura v2 verificada e SHA-256 `73DADD2F9065AF76C957976639CCF6115D2C8D1D05557460CADB6AFB636D8AFC`. TypeScript e ESLint passaram; Jest passou em 29 testes. Ainda não há validação física dessa nova versão no aparelho.

Resultados obtidos em 08/11/2026, antes da retomada em 09/11:

| Verificação | Resultado |
|---|---|
| Python unittest | 20 testes aprovados |
| Jest | 24 testes aprovados em 3 suítes |
| TypeScript | Sem erros |
| ESLint | Sem erros |
| Android assembleDebug | BUILD SUCCESSFUL, quatro arquiteturas |
| Android assembleRelease | BUILD SUCCESSFUL em 09/11, ARM64; lintVitalRelease aprovado |
| Instalação debug por ADB | Success no aparelho CPH2695, Android 16 (API 36) |
| Instalação release por ADB | Success; assinatura de desenvolvimento, uso de bancada |
| Abertura sem Metro | Tela inicial renderizada e dispositivo registrado; redirecionamento USB ao Metro removido |
| APK final com texto corrigido | Recompilado e reinstalado; TypeScript e lint do arquivo alterado aprovados |
| Recursos do APK | JavaScript incluído; SHA-256 da sirene empacotada idêntico ao arquivo original |
| Firebase Android e servidor | Mesmo projeto e pacote Android compatível |
| Credencial local Firebase Admin | Inicialização bem-sucedida em 09/11; sem comprovar autorização de envio remoto |
| Firebase remoto, modo dry-run | Aprovado em 09/11 com autorização específica; credencial e token aceitos, sem entrega |

Os testes usam mocks para Firebase e para a ponte Android; não equivalem à homologação física. A inicialização da Activity não comprova renderização, entrega FCM nem reprodução do áudio.

O APK debug depende do Metro. Na retomada, abrir esse APK sem o Metro produziu "Unable to load script". A versão release de bancada inclui o JavaScript e abriu corretamente sem o redirecionamento ao Metro. O pacote contém a sirene local (renomeada para res/ND.wav pela otimização de recursos), bibliotecas ARM64 e não contém serviceAccountKey.json.

Na verificação visual inicial, notificações, tela cheia e exceção de bateria estavam autorizadas; sobreposição não estava autorizada. O modo Não Perturbe estava desligado. A indicação da tela foi ajustada para "Alarmes na configuração atual", evitando sugerir que um teste em Não Perturbe já havia sido realizado.

Em 13/11/2026, dois envios FCM reais, identificados como simulação, foram aceitos pelo Firebase para o CEL-01. O usuário confirmou que, para ambos, a sirene tocou, o alerta apareceu na barra de notificações e o áudio parou ao pressionar OK. **A mensagem e o botão OK não surgiram automaticamente sobre a tela**, portanto esse requisito físico ainda não foi aprovado. A causa provável é a ausência de permissão de sobreposição no aparelho; o estado dessa permissão no momento dos envios precisa ser confirmado. O app foi ajustado para exigir a permissão antes de ocultar a configuração e para mostrar a instrução na notificação de contingência. É necessário instalar o APK recompilado e repetir os envios com a tela desbloqueada e a sobreposição concedida, além do ensaio separado de tela bloqueada.

Os testes locais foram executados no aparelho com o APK final: a tela cidadã apareceu, Back não dispensou o alerta, a tela de serviços apresentou as coordenadas e OK encerrou ambos os modos. O volume STREAM_ALARM foi observado em 16/16 durante o alerta e voltou ao valor original 9 após OK. Não havia EmergencyAlertService ativo após os testes. Essas evidências confirmam controle de volume e ciclo de vida; não comprovam, sozinhas, audibilidade em Não Perturbe. O tempo de tela foi ampliado temporariamente para 120 segundos e restaurado ao valor original de 15 segundos ao final.

A compilação integrada corrigiu duplicação de módulos Firebase e caminhos C++ longos no Windows. O staging CMake fica na raiz do projeto; a configuração limita os caminhos de objetos a 250 caracteres. Os diagnósticos de importação isolada das dependências pelo editor não foram corrigidos alterando node_modules.

## Distribuição beta e atualização — 15/11/2026

A variante `beta` com consulta a novas versões pelo Firebase App Distribution compilou com sucesso (`:app:assembleBeta`). O script de publicação em modo `-BuildOnly` executou TypeScript, ESLint e 29 testes Jest com sucesso antes da compilação. O APK beta tem `versionCode` 2, `versionName` 1.1.2 e assinatura APK v2 válida. A variante comum `:app:assembleRelease` também compilou após a mudança. A dependência completa de atualização está restrita à variante `beta`; a variante `release` contém somente a API necessária para compilar o código compartilhado.

A chave local pertence ao mesmo projeto Firebase do app. A consulta inicial à API de releases do App Distribution retornou HTTP 403 (`PERMISSION_DENIED`); após a concessão do papel de administrador do App Distribution à conta de serviço, o upload da beta 1.1.2 foi concluído com sucesso. Uma nova consulta retornou HTTP 200 e listou a release. O plugin de distribuição foi atualizado para 5.3.1, a beta recompilou com sucesso e o APK final foi enviado novamente. Em seguida, a API aceitou a distribuição da release `592h666l6dn1o` para os dois e-mails informados pelo usuário e a listagem de testadores confirmou ambos cadastrados. **Recebimento dos convites, aceitação, atualização e instalação física ainda dependem de confirmação nos aparelhos.**

## Preparação automática do aparelho

Na primeira abertura, o app solicita notificações e abre sequencialmente as configurações de sobreposição, tela cheia e bateria. A etapa fica persistida no Android para continuar quando o usuário volta das configurações e não repetir a sequência em cada abertura. A tela mostra prontidão somente com token FCM e todas as permissões concedidas; se a exceção de bateria for negada, informa que os alertas estão habilitados, mas recomenda liberar essa restrição. Os atalhos manuais continuam disponíveis. Testes Jest cobrem a solicitação inicial, a ordem das telas e o estado de prontidão; a aceitação física das permissões na nova beta ainda precisa ser confirmada nos aparelhos.

A beta 1.1.3 (`versionCode` 3) foi compilada e distribuída aos dois testadores cadastrados. TypeScript, ESLint e 32 testes Jest passaram; `:app:assembleBeta` e `:app:appDistributionUploadBeta` terminaram com sucesso. O APK local tem assinatura v2 válida e SHA-256 `4E4A4DCA94585CAFDFC7DAF1EE9CC7AAA2F3D8E44524B1456674269F781E583C`, igual ao identificador do binário informado pelo Firebase. A sequência de autorizações e o texto de prontidão ainda requerem observação no aparelho.

A beta 1.1.4 (`versionCode` 4) verifica atualizações em cada `onResume` da tela principal, inclusive após voltar do segundo plano, desde que não exista um alerta ativo ou consulta em andamento. TypeScript, ESLint e 32 testes Jest passaram; `:app:assembleBeta` e `:app:appDistributionUploadBeta` terminaram com sucesso para os dois testadores. O APK local tem assinatura v2 válida e SHA-256 `54BC2B1082E8724E185B9CADCCF376A98B73E3FFA69A531CBA00BF0D715B5379`. A apresentação da nova versão, o download e a instalação ainda precisam de confirmação física no aparelho.

O cadastro automático foi implementado na beta 1.1.5 (`versionCode` 5): o app publica UID anônimo, modelo, token FCM e última atividade em `prototype_devices` no Firestore na abertura, retomada e renovação de token. O painel Flet lê a coleção na abertura e a cada 30 segundos, preservando nome e grupo locais. Regras restritas foram publicadas no Firestore; só o próprio UID pode escrever seu documento, sem leitura pelo cliente. TypeScript, ESLint e 35 testes Jest passaram; os 34 testes do servidor passaram. `:app:assembleBeta` e `:app:appDistributionUploadBeta` passaram e o APK v2 tem SHA-256 `2E170E1458651E025E815CFB2B9390B902E2C2C09FA3613EE03C15CD9FC3F8E8`. **Firebase Authentication ainda não foi inicializado:** o provedor Anônimo precisa ser habilitado no console. A coleção ainda contém zero instalações. O cadastro e a identificação reais nos dois celulares só podem ser aprovados após ativar o provedor, atualizar ambos os APKs e abrir cada app com internet. Nenhum alerta real foi enviado nesta etapa.

A beta 1.1.6 (`versionCode` 6) foi publicada com canal, versão, resultado da consulta e botão de verificação de atualizações visíveis. A consulta automática na abertura permanece. TypeScript, ESLint, 36 testes Jest e `:app:assembleBeta` passaram; `:app:appDistributionUploadBeta` publicou o APK SHA-256 `683531DECBDBA6746EECC53FDF69D25DF8B0A9B3618DAC011948ED5B59D25316`. O Firebase confirma a versão 1.1.6 e informa dois convites ligados à versão, um aceito e outro pendente. Sem aparelho conectado, ainda não foi possível verificar a variante da 1.1.4 instalada nem observar a tela de atualização real; o teste físico continua pendente.

A beta 1.1.7 (`versionCode` 7) passou a gravar o modelo Android, `versionName` e `versionCode` em cada cadastro automático. A central Flet preserva nome e grupo locais e mostra modelo e versão para cada instalação; versões anteriores continuam podendo atualizar seu próprio registro após a ampliação compatível das regras do Firestore. TypeScript, ESLint, 36 testes Jest e 34 testes do servidor passaram. O APK foi compilado com cache Gradle separado devido a um hard link inválido no cache anterior, publicado no App Distribution e verificado com assinatura v2; SHA-256 `1871CCFF7DA1AB859FDD5051207B64343809C80D93449EFF0B4DBC0CE84E32DB`. A API confirma versão 1.1.7, build 7 e dois convites aceitos. O registro existente CEL-01 já mostra modelo CPH2695; a versão real no Firestore só poderá ser confirmada após a instalação e abertura da 1.1.7 no celular.

A beta 1.1.8 (`versionCode` 8) adiciona captura pontual da posição do aparelho com permissão de localização em primeiro plano. O documento da instalação guarda latitude, longitude, precisão estimada e horário da captura; gravações sem posição preservam a última posição salva. O painel Flet mostra esses dados no botão **Detalhes**, junto com o nome comercial dos três modelos cadastrados, mapeados a partir dos códigos Android. As regras do Firestore foram publicadas e permitem somente a própria instalação gravar esses campos validados. TypeScript, ESLint, 39 testes Jest e 36 testes do servidor passaram; Kotlin e APK beta compilaram. O APK tem assinatura v2 válida e SHA-256 `DE018CE056E854A2D45D5EADDFB1A52D69D0B32B904A87428A67348BC93681D8`. O App Distribution confirmou a versão 1.1.8, build 8, APK e três convites aceitos. A instalação no aparelho, a concessão da permissão e a chegada de uma coordenada real ao Firestore ainda exigem teste físico dos testadores.

A beta 1.1.9 (`versionCode` 9) trata erros do SDK App Distribution por código, orienta o testador quando sua conta não tem acesso e oferece **Trocar conta de testador** para refazer o login do SDK e consultar novamente. O projeto Firebase e o app ID do `google-services.json` Android coincidem com os da distribuição. TypeScript, ESLint e 40 testes Jest passaram; a compilação Kotlin e o APK beta passaram, com assinatura v2 válida e SHA-256 `57EBC7A72B5606BD144B6EE3AB14328DE6D5C79D7156AB848AF55567E59D8903`. O upload ao App Distribution foi concluído. A conta efetivamente usada pelo SDK no aparelho e o sucesso da consulta após o login exigem teste físico na instalação do testador.

## Roteiro de homologação no aparelho

O painel local em Flet (`server/flet_console.py`) foi adicionado para cadastrar aparelhos e enviar alertas dos dois tipos. Testes cobrem seleção, envio simulado aos dois celulares, atualização de cadastro sem duplicar tokens e proteção contra cadastro corrompido. A suíte completa do servidor passou com 34 testes após a descoberta automática. O cliente desktop Flet entrou na preparação da primeira execução, mas a renderização visual não foi confirmada nesta sessão. O cadastro local ainda contém apenas um celular; o segundo deverá aparecer após a atualização, autenticação e abertura do APK. Nenhum alerta real foi disparado nesta validação.

Use apenas aparelho e mensagens de teste. A sirene é alta; o teste local pede confirmação.

1. Instalar APK, abrir uma vez e verificar token FCM.
2. Autorizar notificações, sobreposição, tela cheia e exceção de bateria. Não Perturbe fica fora desta etapa.
3. Testar população localmente: tela preta, texto em caixa alta, sirene contínua, Back sem dispensar; OK silencia e restaura o volume anterior.
4. Testar serviços: conferir gravidade, instrução, coordenadas e abertura do mapa. Voltar ao alerta pela notificação e confirmar OK.
5. Usar o controlador Python para enviar os dois tipos ao token. Registrar horário do disparo e da apresentação.
6. Repetir em primeiro plano, em segundo plano com outro app aberto e com processo removido dos recentes.
7. Repetir com tela bloqueada e apagada. Primeiro executar o teste local de 10 segundos, depois medir a latência de um envio FCM real autorizado.
8. Repetir com permissões negadas e sem internet: conferir comportamento limitado, ausência de travamento e descarte pelo FCM após TTL.
9. Testar envio duplicado com o mesmo ID e chegada de novo alerta enquanto há outro ativo.
10. Registrar modelo, versão Android, estado de permissões, latência, som, visibilidade e confirmação. Sem essas evidências, não marcar o aceite final dos PDFs como aprovado.

| Cenário físico | Resultado |
|---|---|
| Dispositivo | CPH2695, Android 16; APK independente de bancada instalado |
| Tela inicial sem Metro | Confirmada |
| Tela cidadã e bloqueio do botão Voltar | Aprovados em teste local no aparelho |
| Tela de serviços e coordenadas | Aprovadas em teste local no aparelho |
| Confirmação OK e encerramento do serviço | Aprovados nos dois modos |
| Volume de alarme e restauração | 16/16 durante o alerta; 9 após OK, igual ao valor original |
| Validação dry-run no Firebase | Aprovada após autorização explícita; nenhuma mensagem entregue |
| Entrega FCM real | Dois alertas recebidos no CEL-01; sirene e OK confirmados pelo usuário, apresentação automática da mensagem pendente |
| Despertar tela bloqueada | APK atualizado instalado em 13/11; simulação local acordou a tela e abriu EmergencyAlertActivity. A primeira execução parou na checagem de keyguard baseada em mIsShowing; checagem corrigida para deviceLocked. Repetição completa pendente. |
| Som em silencioso | Pendente; Não Perturbe fora do escopo atual |
| Latência abaixo de 5 segundos | Pendente |

## Verificação da beta 1.1.11 no OPPO A5 Pro 5G — 24/11/2026

- APK beta arm64 gerado e instalado no CPH2695 (Android 16): `versionCode=11`, `versionName=1.1.11`, assinatura APK v2 válida, SHA-256 `51F066BB130A70F50B72FFC4B1CA156C754DB533EB210692658DE1D87FEAE6CE`.
- O aparelho mostrou **Tudo pronto no aparelho**, com notificações, sobreposição e tela cheia autorizadas e token disponível. O AppOps confirmou `SYSTEM_ALERT_WINDOW: allow` e `USE_FULL_SCREEN_INTENT: allow`.
- O teste local de população exibiu a tela de alerta e a instrução de simulação. A notificação de alerta foi criada e removida após a confirmação pelo botão OK. O teste local de serviços foi iniciado e encerrado; a apresentação completa de coordenadas não foi registrada nesta repetição.
- Dois envios FCM de simulação, destinados somente ao CEL-01 (população e serviços), foram aceitos pelo Firebase. O log de eventos do Android registrou início do `EmergencyAlertService`, notificação de alerta e foco na janela de sobreposição em ambos, seguido de encerramento do serviço e cancelamento da notificação.
- No teste local de tela bloqueada, a notificação de espera `4002` foi criada, a `EmergencyAlertActivity` iniciou às 17:22:44 e o serviço encerrou às 17:22:47. Antes do disparo, o Android indicava bloqueio de tela ativo; o registro prova a abertura da Activity, mas não substitui a confirmação humana do som e da legibilidade.
- A compilação terminou com um worker e limites de memória. O processo do OneDrive chegou a aproximadamente 7,7 GB de memória privada; foi reiniciado após a compilação, retornando a menos de 0,5 GB de memória privada na última checagem e retomando a sincronização.

**Pendências para o aceite final:** confirmar no aparelho som, legibilidade e OK no teste bloqueado; medir latência de entrega FCM com a tela bloqueada; executar os cenários restantes do roteiro (sem internet/permissões, duplicação e alerta concorrente); publicar a 1.1.11 aos testadores depois de definir a lista de destinatários. Não classificar a homologação integral como concluída até registrar esses resultados.

## Preparação da beta 1.1.12 para o OPPO — 27/11/2026

- As regras de recibo em `firestore.rules` foram publicadas no projeto Firebase e a consulta posterior confirmou correspondência com o arquivo local.
- O aparelho escolhido para o próximo teste é somente **CEL-01 / OPPO CPH2695**; o cadastro no Firestore ainda informava versão 1.1.11. Nenhum alerta FCM foi enviado nesta preparação.
- `scripts/publish-beta.ps1 -BuildOnly` passou por TypeScript, ESLint e 45 testes Jest. O Gradle concluiu `assembleBeta`; `app-beta.apk` tem `versionCode=12`, `versionName=1.1.12`, assinatura APK v2 válida e SHA-256 `ABA56EA8DBFB63E995E7E071C219DD492D315BA77120A34F27ACEEB08CF92AD9`.
- Seis testes Python focados no histórico e nos recibos também passaram. O APK validado foi enviado ao Firebase App Distribution para os quatro testadores cadastrados no projeto; a API confirmou a versão 1.1.12, build 12, no lançamento `6js48toic6nq0`. O SHA-256 do arquivo permaneceu igual após o upload.
- **Próxima verificação:** a beta 1.1.12 foi instalada no OPPO, mas anunciou a versão antiga; a continuação do teste usa a beta 1.1.13 descrita abaixo. Após instalá-la e abrir o app, confirmar o cadastro no Firestore, enviar uma simulação apenas ao CEL-01, conferir a apresentação no aparelho e tocar em OK. No histórico do painel, consultar a transição para **OK no app**.

## Correção da versão informada pelo OPPO — 27/11/2026

- O Android confirmou a beta 1.1.12 instalada (`versionCode=12`), mas o cadastro recém-atualizado no Firestore continuava em 1.1.11. A inspeção do bytecode mostrou que `EmergencyAlertsModule` e `MainActivity` tinham os valores de `BuildConfig.VERSION_NAME` e `VERSION_CODE` da compilação anterior incorporados como constantes. Assim, a tela e o cadastro anunciavam a versão antiga apesar da instalação nova.
- As duas leituras passaram a consultar os metadados do pacote instalado em tempo de execução. A beta 1.1.13 (`versionCode=13`) passou em TypeScript, ESLint, 45 testes Jest, compilação e lint vital Android. O APK tem assinatura v2 válida e SHA-256 `AE191C768C0224EA64416F8F07DE514BE1E1D8DCA99D6BFEB0A23BA076CB65C8`. A inspeção das classes compiladas confirmou o uso da nova leitura e a ausência da constante 1.1.11.
- A beta 1.1.13 foi distribuída aos quatro testadores cadastrados; a API do App Distribution confirmou o lançamento `36qp5krcp03jo`, versão 1.1.13 e build 13. A validação final do cadastro e dos recibos no OPPO depende da instalação e abertura dessa beta. Nenhum alerta FCM foi enviado nesta correção.

## Teste real da beta 1.1.13 e correção do OK nativo — 27/11/2026

- O cadastro remoto do CEL-01 / OPPO CPH2695 informou 1.1.13, build 13. Foi enviada uma única mensagem FCM identificada como simulação apenas a esse aparelho; o Firebase aceitou o envio e o recibo mudou para `received`.
- O recibo não avançou para `acknowledged`. A inspeção mostrou que o botão OK das telas Android nativas encerrava o alerta sem gravar a confirmação no Firestore. Isso foi corrigido no serviço de sobreposição e na Activity de tela bloqueada.
- A beta 1.1.14 passou em TypeScript, ESLint, 45 testes Jest, compilação Kotlin, `assembleBeta`, lint vital e upload. O APK tem assinatura v2 válida e SHA-256 `AF62DDC5E7FB0D413231662245B6F5429F82D85E0D0504241C83893D3E6D06AF`. A API do App Distribution confirmou versão 1.1.14, build 14, lançamento `3gcohl1ds05d8`.
- **Pendente:** instalar 1.1.14 no OPPO e repetir uma simulação para verificar som, apresentação e mudança do recibo para `acknowledged` ao tocar em OK. O aparelho não estava conectado via ADB durante esta etapa; o som e o toque físico não foram observados remotamente. A revisão automática do código não pôde ser executada porque as ferramentas do agente Revisor retornaram `unknown thread`.

## Repetição no OPPO com a beta 1.1.14 — 27/11/2026

- O cadastro remoto do OPPO CPH2695 informou versão 1.1.14, build 14, antes do envio. Uma única simulação FCM foi enviada somente ao CEL-01 às 00:03:57 UTC de 28/11. O Firebase aceitou a mensagem.
- O recibo dessa mensagem avançou de `received` para `acknowledged` no Firestore. Isso confirma o registro do OK no aplicativo. O usuário confirmou que o alerta apareceu e a sirene tocou normalmente no celular. O ADB não mostrou dispositivo conectado nesta repetição, portanto a apresentação e o som foram validados pelo relato do usuário.

## Localização em segundo plano — beta 1.1.15 — 28/11/2026

- O envio periódico da localização foi adicionado como opção explícita no APK. Requer a permissão de localização em primeiro plano e a opção **Permitir o tempo todo** nas configurações do Android. O usuário pode desativar o envio na própria tela. A gravação usa `prototype_devices/{uid}.lastLocation` e atualiza `lastSeen`; o app mostra o horário do último envio concluído.
- TypeScript, ESLint, 46 testes Jest, compilação Kotlin, `assembleBeta` e lint vital passaram. O APK beta 1.1.15 (`versionCode=15`) contém a permissão `ACCESS_BACKGROUND_LOCATION`, tem assinatura v2 válida e SHA-256 `AFF2694F5B2FE13527F4BA5F2806006EB4E0CFB0E6FE0CA4150C47623C30D0A4`.
- O upload ao App Distribution terminou com sucesso para a lista configurada de testadores. A API confirmou a versão 1.1.15, build 15, lançamento `6tbnrkfgr9g5g`. Nenhum alerta FCM foi enviado nesta etapa.
- **Teste físico pendente:** o OPPO não apareceu no ADB. Instalar a beta 1.1.15, ativar a localização em segundo plano, conceder **Permitir o tempo todo**, retornar ao app e tocar em ativar novamente. Deixar o app em segundo plano com internet e localização ligadas, depois conferir o horário de envio no app e `lastLocation` no Firestore. O agendamento periódico não garante execução em minuto exato, especialmente com economia de bateria.
- O agente Revisor apontou a necessidade de suporte à API Android 24–29; foi incluído o caminho com `requestSingleUpdate` e `Looper` ativo. A revisão integral do diff não foi possível porque as ferramentas do agente retornaram `unknown thread`.

## Timer de localização — beta 1.1.16 — 29/11/2026

- O OPPO mostrou que a tarefa periódica anterior podia executar sem obter uma posição recente. A beta 1.1.16 inicia, enquanto o app está visível, um serviço de localização com notificação contínua. Ele solicita uma posição ao iniciar e depois a cada 15 minutos. O WorkManager periódico permanece como apoio; as duas tarefas compartilham uma trava e ignoram uma nova captura nos 2 minutos após um envio bem-sucedido.
- TypeScript, ESLint, 46 testes Jest, compilação Kotlin, manifesto, lint vital e `assembleBeta` passaram. O APK local tem `versionCode=16`, `versionName=1.1.16`, assinatura v2 válida e SHA-256 `7E432FE8A5E49245046790EE15C49394DA8AE58F6326E2DEBF14E8FC52759F38`.
- No OPPO, a compilação de teste instalada sobre a 1.1.15 iniciou o serviço `BackgroundLocationService` em primeiro plano; o Android mostrou a notificação de localização ativa. Com o launcher na tela, o registro remoto informou uma posição capturada às 21:39:04 UTC e outra às 21:54:05 UTC. Os horários de gravação foram 21:39:08 e 21:54:05 UTC, confirmando um segundo envio aproximadamente 15 minutos depois sem abrir o app.
- Em 29/11, a beta 1.1.16 foi instalada no OPPO via ADB e o Android confirmou `versionCode=16`. O app mostrou o envio em segundo plano ativo e o serviço em primeiro plano. Ao tocar em **Desativar**, a tela passou a mostrar o recurso desligado, o serviço foi encerrado e a notificação desapareceu. Ao tocar em **Ativar** novamente, a tela voltou ao estado ativo e o serviço reiniciou. O aparelho foi deixado com o recurso ativo.
- A beta 1.1.16 foi gerada localmente, mas não enviada ao App Distribution nesta validação. O intervalo de 15 minutos continua sujeito a suspensão do aparelho, falta de posição ou internet e restrições de bateria.
- A revisão pelo agente Revisor não encontrou achados pendentes após a serialização das tarefas e a retomada do serviço ao reabrir o app. A revisão foi limitada aos trechos compartilhados porque o acesso direto aos arquivos retornou `unknown thread`.


