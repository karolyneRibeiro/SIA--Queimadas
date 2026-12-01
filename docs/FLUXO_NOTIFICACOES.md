# Tráfego de notificações: protótipo e evolução final

## Escopo desta etapa

Recepção sem interface aberta, apresentação sobre a tela bloqueada e retorno à espera após confirmação. Não Perturbe foi retirado da interface de configuração e não integra os critérios de aceite desta etapa. A política de som do Android não é alterada.

## Sequência do protótipo

1. Abrir o app uma vez, obter o token FCM e conceder notificações, tela cheia e sobreposição. A configuração é uma tela de preparação, não precisa permanecer aberta.
2. Usar **Aguardar em segundo plano**. Não há loop de consultas nem serviço próprio permanentemente ativo durante a espera: o transporte push usa FCM/Google Play Services.
3. O operador escolhe população ou serviços no controlador Python, informa os dados simulados e o token destinatário. A API HTTP opcional permite o mesmo envio, exigindo X-API-Key.
4. A conta de serviço autentica somente o servidor perante o Firebase. A chave privada não trafega para o app nem é empacotada no APK.
5. O servidor envia uma mensagem somente de dados, de prioridade alta e validade de 60 segundos: tipo_alerta, nivel_perigo, instrucao e coordenadas para serviços.
6. FCM encaminha o pacote ao dispositivo registrado, usando internet. A aceitação do envio não comprova entrega ou leitura.
7. Com o app em segundo plano, setBackgroundMessageHandler executa o processamento headless, valida o payload e chama a ponte nativa; não monta a tela de configuração.
8. O serviço Android salva o alerta ativo, inicia a sirene local e publica a notificação exigida pelo sistema. Com tela desbloqueada, a sobreposição autorizada apresenta imediatamente a instrução e o OK. Com tela bloqueada, o full-screen intent da notificação aponta para EmergencyAlertActivity, uma Activity exclusiva do alerta, independente do React Native visual.
9. Essa Activity solicita acender a tela e mostrar-se sobre o bloqueio, sem desbloquear o aparelho nem expor a configuração. As permissões e políticas do Android continuam aplicáveis. Sem abertura automática, a notificação mostra a instrução e oferece acesso à tela completa pelo toque.
10. OK encerra o áudio, restaura o volume anterior, remove o alerta ativo e fecha a tarefa de alerta. O celular continua protegido pelo bloqueio. Para abrir mapas a partir da tela bloqueada, o Android pede a autenticação normal do usuário.

```mermaid
sequenceDiagram
    participant O as Operador / Python
    participant F as Firebase FCM
    participant H as Handler headless
    participant S as Serviço Android
    participant A as Tela nativa do alerta
    O->>F: Data message + token (alta prioridade, TTL 60 s)
    F-->>O: Aceitação / ID (não é confirmação de leitura)
    F->>H: Entrega ao aparelho
    H->>S: Payload validado
    S->>S: Persistir alerta e iniciar áudio
    S->>A: Full-screen intent autorizado
    A->>A: Apresentar sobre bloqueio
    A->>S: Usuário confirma OK
    S->>S: Parar áudio e restaurar volume
    A->>A: Fechar; voltar à espera
```

A confirmação atual é **local**: não é enviada ao servidor. Não há seleção geográfica de destinatários: coordenadas de resgate não equivalem a geofencing. Fechar a tela ou remover a tarefa dos recentes é diferente de usar **Forçar parada**, que impede a recepção até reabrir o app. Restrições de bateria do fabricante também podem interferir.

Separadamente do alerta, ao abrir o app o usuário pode autorizar o registro de sua localização. A última coordenada disponível, a precisão estimada e o instante da captura ficam no documento `prototype_devices/{uid}` no Firestore e aparecem em **Detalhes** no painel Flet. A coleta ocorre somente com o app aberto; ela não altera a escolha dos destinatários nem as coordenadas enviadas nos alertas de resgate. Se a permissão for negada ou não houver posição recente, o cadastro e a recepção de alertas continuam sem nova coordenada.

## Teste local de tela bloqueada

O botão de teste pede confirmação, inicia um serviço temporário e oculta a configuração. Após dez segundos, o serviço injeta um payload fixo identificado como SIMULAÇÃO LOCAL no mesmo caminho de apresentação nativa. Durante a espera, uma notificação permite cancelar o teste.

Esse teste valida a Activity sobre bloqueio, o despertar, o áudio e o fechamento. **Não valida entrega FCM, inicialização headless a partir de processo morto nem latência ponta a ponta.** Não requer nem transmite token ou conta de serviço. A espera programada existe apenas no teste; os alertas recebidos pelo Firebase são processados imediatamente.

## Evolução para o projeto final — proposta

Os PDFs locais definem o MVP de simulação, não uma arquitetura completa de produção. A sequência abaixo é uma proposta de evolução, não funcionalidade já entregue:

**Fontes reais de ocorrência → ingestão/validação → detecção e classificação → banco de ocorrências → decisão autorizada de alertar → seleção da área e público → fila de distribuição → FCM → app → confirmação e auditoria no servidor.**

| Aspecto | Protótipo atual | Projeto final com aplicativo (proposta) |
|---|---|---|
| Origem | Digitação do operador, dados simulados | Fontes reais integradas e ocorrências validadas |
| Destinatários | Token copiado manualmente | Cadastro técnico e renovação de dispositivos; seleção por área e perfil |
| Geografia | Coordenadas para abrir mapa | Delimitação da área afetada e seleção de destinatários |
| Persistência | Um alerta ativo no aparelho | Banco de ocorrências, versões, histórico e auditoria |
| Entrega | Envio simples FCM com TTL | Fila, deduplicação, expiração, observabilidade e tratamento de falhas |
| Confirmação | OK apenas local | Eventos autenticados de recebimento/leitura para o backend |
| Operação | Bancada, assinatura de desenvolvimento | Autenticação, autorização, monitoramento, contingência e homologação por aparelho |

## Se o objetivo final for Cell Broadcast verdadeiro

O transporte muda: **autoridade responsável → plataforma de alertas → operadoras/estações da área selecionada → aparelhos compatíveis naquela cobertura → interface de emergência do sistema operacional**.

Não é o caminho FCM e não utiliza o token deste app. Requer integração institucional e com operadoras; não se obtém esse comportamento apenas acrescentando permissões Android. O aplicativo de resgate pode continuar existindo como canal complementar para detalhes e rotas.

Referências: [FCM e prioridade Android](https://firebase.google.com/docs/cloud-messaging/android-message-priority), [alertas em tela cheia no Android](https://developer.android.com/develop/ui/views/notifications/time-sensitive), [restrições de abertura em background](https://developer.android.com/guide/components/activities/background-starts), [Defesa Civil Alerta — funcionamento oficial](https://www.gov.br/mdr/pt-br/assuntos/protecao-e-defesa-civil/defesa-civil-alerta/mas-o-que-e-defesa-civil-alerta).
