# Aplicativo Android SIA-Queimadas

React Native CLI com Firebase Messaging e módulo Kotlin local. Este protótipo atende Android; a estrutura iOS herdada não foi implementada nem homologada.

## Desenvolvimento

```powershell
npm ci
npm start
# Em outro terminal, nesta pasta:
npm run android
```

É necessário Android SDK, JDK compatível, celular/emulador com Google Play Services e configuração Firebase correspondente ao pacote `br.com.projetoa3.siaqueimadas`.

O APK debug depende do Metro. Para testar encerramento do processo e recepção em background sem o computador, use a compilação release de bancada:

```powershell
cd android
.\gradlew.bat :app:assembleRelease --console=plain
```

Ela usa a assinatura debug existente: não é um pacote pronto para publicação.
Para instalar em aparelhos sem cabo e escolher entre link privado e Firebase App Distribution, veja [Distribuição do APK de teste](../docs/DISTRIBUICAO_APK.md).

A variante `beta` consulta novas versões pelo Firebase App Distribution sempre que a tela principal é aberta ou retomada, desde que não haja alerta ativo nem outra consulta em andamento. Execute `..\scripts\publish-beta.ps1` para rodar os testes, aumentar `versionCode`, compilar e distribuir o APK aos testadores cadastrados. O Android solicita confirmação para instalar a atualização. A variante `release` mantém apenas a API inerte do SDK; o componente que baixa APKs de teste fica restrito à variante `beta`.

## Fluxo implementado

1. A tela inicial obtém o token, acompanha sua renovação e registra a instalação em `prototype_devices` no Cloud Firestore por autenticação anônima. Repete a tentativa a cada abertura; a tela mostra quando o cadastro está pendente. O servidor lê os registros via conta de serviço, sem disponibilizar tokens para outros clientes.
2. O listener foreground e o handler headless de [index.js](./index.js) validam as mensagens.
3. O módulo nativo persiste o alerta ativo e inicia o serviço de sirene.
4. Em primeiro plano, [AlertScreen](./src/AlertScreen.tsx) mostra a instrução e exige OK.
5. Em segundo plano, a tela desbloqueada usa uma sobreposição nativa, que exige a permissão **Sobrepor a outros aplicativos**. Com a tela bloqueada, a notificação silenciosa com full-screen intent solicita a abertura da Activity nativa exclusiva do alerta, sem carregar a configuração React Native. O Android decide se permite essa abertura. Se não permitir, a notificação mostra a instrução e pode ser tocada para abrir a tela completa.
6. O botão OK remove o alerta ativo, encerra a sirene e restaura o volume de alarme anterior.
7. Serviços oferece rota via `geo:`; se nenhum mapa estiver instalado, o alerta permanece com as coordenadas.

Há apenas um alerta ativo: uma nova mensagem substitui o conteúdo anterior; uma repetição imediata do mesmo ID FCM é ignorada. O alerta permanece salvo até confirmação, inclusive após reabrir o processo. O áudio não é reiniciado automaticamente depois de uma interrupção forçada do serviço.

## Áudio e permissões

A sirene é um arquivo WAV PCM local gerado para este projeto, reproduzido em loop com `USAGE_ALARM`; não é som da notificação. O formato WAV substitui o MP3 citado no PDF, mantendo o comportamento de áudio local e sem dependências externas. O serviço usa uma notificação silenciosa obrigatória para sua execução em primeiro plano.

Na primeira abertura, a tela solicita notificações e conduz o usuário às configurações de sobreposição, tela cheia e bateria, nesta ordem. Ao voltar de cada configuração, o aplicativo consulta novamente o Android e segue para a próxima etapa; os atalhos manuais permanecem disponíveis para corrigir qualquer permissão negada. O indicador **Tudo pronto no aparelho** aparece somente quando notificações, sobreposição, tela cheia e bateria estão autorizadas e o token FCM está disponível. A liberação de bateria é recomendada; **Aguardar em segundo plano** exige notificações, tela cheia e sobreposição, mas não bloqueia por bateria. O token ainda precisa ser cadastrado no controlador para receber um alerta remoto. Em tela desbloqueada, o Android pode mostrar um full-screen intent apenas como notificação; é a sobreposição autorizada que apresenta a mensagem e o OK imediatamente sobre outros aplicativos. Não Perturbe está fora desta etapa a pedido do usuário. Não há tentativa de alterar a política global de som, nem de controlar Home/Recentes ou o encerramento forçado pelo sistema.

## Aguardar sem interface aberta

Depois de configurar, use **Aguardar em segundo plano**. O aplicativo deixa a tela; o FCM continua sendo o transporte de recepção. Não é necessário manter um serviço próprio ativo o tempo todo. Durante um alerta, o serviço de áudio exibe a notificação obrigatória do Android. Após OK, a tela de alerta fecha e o aparelho volta à espera, preservando o bloqueio.

Desde a beta 1.1.15, **Ativar localização em segundo plano** é opcional. Primeiro autorize a localização durante o uso; no Android 11 ou superior, abra as permissões do aplicativo e escolha **Permitir o tempo todo**. Depois volte ao app e toque novamente em **Ativar**. Na beta 1.1.16, a coleta mantém uma notificação de localização ativa e tenta obter uma posição ao iniciar e a cada 15 minutos, enquanto o serviço estiver em execução e houver internet. Uma tarefa periódica do Android continua como apoio. O sistema pode atrasar as execuções ou não obter uma coordenada, especialmente durante economia de bateria; o intervalo não é exato. A tela mostra o horário do último envio bem-sucedido. **Desativar localização em segundo plano** encerra o serviço e cancela as próximas coletas; uma gravação já iniciada pode terminar. O recebimento de alertas FCM continua funcionando com esse recurso desligado.

**Testar tela bloqueada** programa uma simulação local em dez segundos e oculta a configuração. Bloqueie a tela nesse intervalo. O serviço temporário do teste pode ser cancelado pela notificação. Esse teste não envia mensagem pelo Firebase nem comprova inicialização headless com processo morto. Veja a [sequência completa do tráfego](../docs/FLUXO_NOTIFICACOES.md).

Na beta 1.1.17, **Aceitar avisos automáticos** registra um consentimento individual no Firestore e no aparelho. **Desativar avisos automáticos** bloqueia imediatamente esses avisos no aparelho e tenta sincronizar a revogação com a central. Se a rede falhar, o app tenta novamente na próxima abertura. O aviso automático usa uma notificação informativa, sem sirene ou tela cheia; alertas manuais de emergência mantêm o fluxo anterior. **Testar aviso informativo (SIMULAÇÃO)** mostra uma notificação fictícia local e não comprova entrega pelo FCM. As regras atualizadas de [firestore.rules](../firestore.rules) estão publicadas no Firebase para permitir o aceite.

## Validação

```powershell
npm run typecheck
npm run lint
npm test -- --runInBand
```

Jest simula a plataforma Android, Firebase e a ponte Kotlin. Consulte a [matriz de homologação](../docs/VALIDACAO.md) para testes que exigem hardware.
