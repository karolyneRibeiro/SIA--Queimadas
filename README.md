# SIA-Queimadas — protótipo Android

Protótipo de alertas de emergência: **painel Python → Firebase FCM (data message) → aplicativo React Native**. O painel consulta dados de fogo do INPE e permite ao operador analisar ocorrências antes de enviar um alerta. Com permissão do usuário, o app registra a última posição do aparelho no Firestore ao ser aberto; a partir da beta 1.1.15, o usuário também pode ativar envios periódicos em segundo plano. O painel pode usar posições recentes para sugerir destinatários dentro de um raio definido pelo operador. O envio exige confirmação humana e não é Cell Broadcast nem uma medição de área queimada. O recibo do app indica processamento do alerta ou toque em OK, sem garantir apresentação visual pelo sistema operacional.

## Executar

Para abrir o painel de alertas no VS Code, selecione o interpretador Python de `.venv` e execute [abrir_painel.py](./abrir_painel.py) na raiz do projeto. Também é possível usar **Terminal > Executar Tarefa > Painel Flet: abrir**; essa tarefa usa diretamente `.venv/Scripts/python.exe`. Para verificar a importação sem abrir a janela, execute a tarefa **Painel Flet: verificar** ou rode `python abrir_painel.py --check` com o ambiente virtual ativo. No Windows, [Abrir Painel Flet.cmd](./Abrir%20Painel%20Flet.cmd) continua disponível para abrir com dois cliques.

1. Instale as dependências em [mobile](./mobile): `npm ci`.
2. Configure um JDK compatível com o projeto (o ambiente de validação usa Java 17), Android SDK e `ANDROID_HOME`.
3. Mantenha a configuração Firebase Android em [mobile/android/app](./mobile/android/app). A conta de serviço pertence somente ao servidor.
4. Para desenvolvimento: em `mobile`, execute `npm start` e, em outro terminal, `npm run android`, com celular Android conectado e depuração USB autorizada.
5. Para gerar APK de teste sem depender do Metro, a partir de `mobile/android`: `.\gradlew.bat :app:assembleRelease --console=plain`. A configuração release atual usa **assinatura de desenvolvimento**, adequada apenas à bancada.
6. No celular, autorize notificações, sobreposição, bateria e tela cheia usando os botões do aplicativo. Não Perturbe está fora da validação atual.
7. Veja [server/README.md](./server/README.md) para cadastrar celulares e grupos no console do protótipo e enviar alertas pelo terminal.

Para instalar e compartilhar o APK sem ADB, siga [Distribuição do APK de teste](./docs/DISTRIBUICAO_APK.md).

## Testes

Em `mobile`:

```powershell
npm run typecheck
npm run lint
npm test -- --runInBand
```

Na raiz, usando o ambiente virtual existente:

```powershell
cd server
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Os testes usam Firebase e módulo nativo simulados: não enviam alertas reais e não tocam sirene. A compilação Android valida a integração nativa; o funcionamento físico exige o roteiro de [homologação](./docs/VALIDACAO.md).

## Organização

- [sql](./sql): scripts SQL separados do código; veja o README da pasta para o estado atual.
- [mobile/src](./mobile/src): contrato de mensagens, ponte nativa e tela de alerta.
- [Android nativo](./mobile/android/app/src/main/java/com/br.com.projetoa3.siaqueimadas): serviço de áudio/sobreposição e permissões.
- [server/app](./server/app): API opcional e rotina compartilhada de envio.
- [server/send_alert.py](./server/send_alert.py): controlador de bancada com confirmação explícita.
- [server/prototype_console.py](./server/prototype_console.py): menu do protótipo com cadastro local, grupos e seleção de destinatários.
- [server/flet_console.py](./server/flet_console.py): painel gráfico de alertas, aparelhos e coordenadas; abra pelo atalho da raiz ou pela tarefa do VS Code.
- [abrir_painel.py](./abrir_painel.py): entrada Python para executar o painel diretamente pelo workspace.
- [docs/VALIDACAO.md](./docs/VALIDACAO.md): correspondência com os PDFs, evidências e limitações.
- [docs/FLUXO_NOTIFICACOES.md](./docs/FLUXO_NOTIFICACOES.md): sequência do protótipo, espera sem interface e proposta para o projeto final.
- [docs/DISTRIBUICAO_APK.md](./docs/DISTRIBUICAO_APK.md): instalação sem fio e opções de compartilhamento com testers.

A chave de serviço e o arquivo de ambiente local estão ignorados pelo Git. O painel guarda uma cópia local dos eventos provisórios publicados pelo INPE, mas o protótipo ainda não implementa um cadastro operacional de ocorrências confirmadas; esse item não integra o escopo mínimo dos PDFs.
