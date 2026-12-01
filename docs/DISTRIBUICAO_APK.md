# Distribuição do APK de teste

O APK do protótipo é gerado por `:app:assembleRelease` e inclui o JavaScript; por isso funciona sem Metro, cabo USB ou ADB. O arquivo resultante é [app-release.apk](../mobile/android/app/build/outputs/apk/release/app-release.apk). Esta configuração ainda usa a chave de desenvolvimento definida em [build.gradle](../mobile/android/app/build.gradle), adequada apenas a testes controlados. Não é uma publicação de produção.

## Atualização dos testadores pelo Firebase App Distribution

O projeto agora tem uma variante `beta` e o script [publish-beta.ps1](../scripts/publish-beta.ps1). Ele executa TypeScript, ESLint e Jest, aumenta `versionCode`, compila `app-beta.apk` e chama o upload do Gradle para o App Distribution. O e-mail dos testadores fica somente na variável de ambiente, nunca no código ou no APK. A credencial local padrão é `server/serviceAccountKey.json`; a conta precisa da função **Firebase App Distribution Admin** no projeto. A **Firebase App Testers API** também precisa estar habilitada no Google Cloud.

```powershell
$env:FIREBASE_APP_DISTRIBUTION_TESTERS = 'seu-email@gmail.com'
.\scripts\publish-beta.ps1 -ReleaseNotes 'Correção da tela de alertas'
```

Para usar outra conta de serviço, defina `GOOGLE_APPLICATION_CREDENTIALS` com o caminho da chave antes de rodar o script. Para validar sem upload e sem alterar a versão, execute `.\scripts\publish-beta.ps1 -BuildOnly`. O arquivo gerado fica em [app-beta.apk](../mobile/android/app/build/outputs/apk/beta/app-beta.apk). A variante `release` não incorpora o componente completo de atualização por APK.

O primeiro APK beta precisa ser instalado pelo convite do App Distribution ou por um arquivo privado. Depois, a cada abertura ou retorno à tela principal da beta, o SDK do Firebase verifica novas versões acessíveis à conta Google do tester. Consultas simultâneas são evitadas e um alerta ativo não é interrompido. Na primeira vez, o SDK pode solicitar login. Quando houver versão nova, baixa o APK e apresenta o pedido de instalação do Android. **A instalação não é silenciosa**. Enquanto o app permanece apenas em segundo plano, não faz consultas periódicas; os testers continuam recebendo e-mail do App Distribution sobre novas versões.

Se uma versão antiga não mostrar o aviso de atualização, abra `https://appdistribution.firebase.google.com/` no celular, entre com **a mesma conta Google que aceitou o convite** e confira se a nova versão aparece. Aceite o convite pendente, se houver, e instale a versão pelo App Tester ou pelo portal. Na versão 1.1.4, o número mostrado no app não distingue a variante `release` da `beta`: um `app-release.apk` instalado manualmente pode mostrar a mesma versão, mas não contém o atualizador. Instalar `app-beta.apk` pelo portal por cima dele estabelece a variante de teste, desde que a assinatura seja a mesma. Se a versão aparecer no portal mas não no app beta, confira a Firebase App Testers API e os logs `FirebaseAppDistribution` no aparelho. A partir da beta 1.1.6, a tela também mostra o canal instalado, o resultado da última consulta e o botão **Verificar atualizações**. A abertura do app não pode pedir atualização quando o tester não tem acesso à nova versão.

Se a consulta mostrar **Conta de testador sem acesso**, confira no cartão da **versão exata instalada** em App Distribution > Lançamentos > Testadores se o e-mail usado no login aparece como **Aceito**. O sucesso do login Google ou da tela de aceite não prova, por si só, que a consulta do SDK já foi autorizada. Se o e-mail não estiver na lista, distribua a versão para esse endereço; se estiver como **Convidado**, abra o convite recebido nesse e-mail e aceite-o com a mesma conta Google. Depois, toque em **Trocar conta de testador** na beta 1.1.9 e faça a consulta novamente. Em betas antigas, como 1.1.7, instale a versão nova manualmente pelo portal usando a conta convidada, pois o código antigo não oferece esse botão. O cadastro anônimo do aparelho no Firestore é independente do login de testador.

O upload ao App Distribution não envia alertas de emergência e não coloca o app na Play Store. O app continua exigindo permissões locais, internet e um token FCM cadastrado no controlador para receber mensagens de teste. Se o Android solicitar, o participante deve permitir instalações daquela fonte.

## Alternativa para um ou dois aparelhos

Compartilhe o APK por um link privado de arquivo (por exemplo, armazenamento em nuvem), abra o link no próprio celular e instale o arquivo. Essa opção dispensa conta de tester e é a mais rápida para uma bancada pequena, mas a entrega de novas versões e o controle de quem recebeu o arquivo ficam manuais.

## Preparação de cada celular sem ADB

1. Instale o APK e abra o app. A primeira abertura solicita notificações e leva às configurações de sobreposição, tela cheia e bateria; volte ao aplicativo após cada autorização. Confirme o indicador de prontidão na tela. Se alguma etapa for negada, use o atalho correspondente na tela de preparação.
2. Copie o token FCM mostrado pelo app para o [console do protótipo](../server/prototype_console.py), informando identificador, perfil e grupo do aparelho.
3. Use **Aguardar em segundo plano**. Para validar a entrega real, envie um alerta de teste pelo console e registre se apareceu, em quanto tempo e se a sirene/OK funcionaram.
4. Repita com a tela apagada e bloqueada. Não Perturbe está fora deste ciclo de validação.

Para atualizar um APK instalado, mantenha o mesmo `applicationId`, use `versionCode` maior que o distribuído anteriormente e assine com a mesma chave. A beta 1.1.12 (`versionCode` 12) foi gerada localmente em [app-beta.apk](../mobile/android/app/build/outputs/apk/beta/app-beta.apk) e enviada ao App Distribution para os quatro testadores cadastrados. A assinatura de desenvolvimento continua igual à dos APKs beta anteriores, permitindo instalar por cima da 1.1.11. Ao migrar para uma chave própria de distribuição, será necessário desinstalar a instalação anterior ou planejar a troca de assinatura. Antes de distribuir fora de um grupo fechado de teste, configure e preserve uma chave de release própria.

[Instalar a beta 1.1.13 pelo Firebase App Distribution](https://appdistribution.firebase.google.com/testerapps/1:207056067668:android:2c877c44aacc439ea561c1/releases/36qp5krcp03jo) (acesso restrito aos testadores convidados). A 1.1.12 podia informar 1.1.11 na tela e no cadastro porque a versão tinha sido incorporada no código Kotlin durante a compilação anterior; a 1.1.13 consulta a versão real do pacote instalado.

[Instalar a beta 1.1.14 pelo Firebase App Distribution](https://appdistribution.firebase.google.com/testerapps/1:207056067668:android:2c877c44aacc439ea561c1/releases/3gcohl1ds05d8) (acesso restrito aos testadores convidados). Esta versão registra no Firestore a confirmação pelo botão OK das telas Android nativas.

[Instalar a beta 1.1.15 pelo Firebase App Distribution](https://appdistribution.firebase.google.com/testerapps/1:207056067668:android:2c877c44aacc439ea561c1/releases/6tbnrkfgr9g5g) (acesso restrito aos testadores convidados). Esta versão permite ativar e desativar o envio periódico da localização em segundo plano. No Android 11 ou superior, conceda **Permitir o tempo todo** nas configurações do aplicativo e, ao voltar, toque em **Ativar localização em segundo plano** novamente. A atualização depende da internet, da localização ligada e do agendamento do Android; não ocorre em intervalos exatos.

Referências: [distribuição pelo Firebase Console](https://firebase.google.com/docs/app-distribution/android/distribute-console), [instalação pelo participante](https://firebase.google.com/docs/app-distribution/get-set-up-as-a-tester?platform=android), [assinatura de aplicativos Android](https://developer.android.com/studio/publish/app-signing).
