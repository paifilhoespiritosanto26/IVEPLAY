# Pedidos automáticos de streaming

Estes são os pacotes do catálogo de homologação assinados para atualizar a instalação existente. O Original corresponde ao IVEPLAY MAC TESTE, identificado por com.ive.play.originalpilot. Instale por cima do app atual para preservar o MAC e a chave do aparelho.

| App | Versão | Fonte | GitHub Actions |
|---|---|---|---|
| Original | 1.0.7 | streaming/originalpilot-sigma @ 1159203 | 51990508477 |
| PRO | 1.0.9 | streaming/pro-sigma @ 469e440 | 51990508376 |
| Premium | 1.0.7 | streaming/premium-sigma @ ed0529d | 51990509172 |
| Ultra HD | 1.0.7 | streaming/ultra-sigma @ 297307a | 51990509292 |

## Duração do teste de canais

O servidor verifica o prazo confirmado pelo cliente e seleciona somente pacotes gratuitos de uma conexão que tenham essa duração no catálogo do Sigma. O prazo é validado novamente na emissão. A consulta e o download do app não criam uma lista.

A oferta geral usa `IVEPLAY_CHANNEL_TRIAL_HOURS` (3 ou 4, padrão 4). A instalação que já recebeu uma recusa 400 sem emissão pode receber uma oferta específica com `IVEPLAY_RETRY_TRIAL_HOURS` quando a autorização de recuperação de uso único estiver vigente. O cliente deve confirmar a nova duração. Versões antigas que mostram quatro horas só podem iniciar testes de quatro horas. Pedidos concluídos usam o vencimento original.

## Pelo aplicativo

O primeiro teste do aplicativo dura 72 horas. Nos cadastros antigos, toque em **Consultar ativação**. Se a instalação estiver verificada e o histórico confirmar que o aparelho nunca recebeu o teste nessa edição, o prazo começa nessa consulta. Reinstalar o aplicativo não reinicia o prazo.

1. A licença do app e a lista de canais são separadas. Se aparecer **Ativação necessária**, toque em **Ativar MAC / Gerar QR**. O portal reconhece o cadastro direto do aparelho nessa etapa. Use o QR com o celular ou escolha **Abrir aqui**. O código vale por até cinco minutos e só pode ser usado uma vez. Abrir o portal não gera cobrança. Depois da confirmação de uma licença, toque em **Consultar ativação**. Mantenha a instalação e os dados do app para preservar o vínculo.
2. Com o app ativo, escolha **Teste de canais** ou **Criar assinatura**. O primeiro toque consulta o pedido anterior. O app mostra a duração antes da confirmação. A contagem começa na emissão da lista e a primeira lista abre automaticamente. Cada MAC pode receber um teste por edição do app.
3. Para a assinatura de um mês, informe o e-mail do pagador, gere o Pix de R$ 25 e confira o valor e o destinatário no banco. O Pix vale até uma hora. O sistema não faz cobrança recorrente. A validade de 28 a 31 dias começa na emissão.
4. Aguarde a confirmação ou toque no mesmo botão para consultar. O app acompanha o pedido em primeiro plano por cerca de 15 minutos. Se você sair do app, o servidor continua a processar o pedido. Ao voltar, o app consulta o pedido pendente sem repetir a compra. A primeira lista abre automaticamente após a confirmação da licença. Se já houver uma lista salva, escolha **Abrir lista** para substituí-la ou **Manter atual** para conservá-la.
5. O suporte pelo WhatsApp usa +55 27 98102-3984. Na TV, escaneie o QR de suporte. A mensagem inicial não inclui MAC, credenciais ou Pix. O usuário decide se vai enviá-la.

## Chef Fundador

Abra **Streaming → Pendentes** para conferir o andamento. Pedidos automáticos não exigem aprovação. Em **Entregues**, confira as emissões concluídas. Se o cliente já tiver uma lista salva, a substituição depende da confirmação dele no aparelho.

A automação atende instalações diretas do fundador ou do catálogo sem revendedor, com licença válida. Uma licença comercial depende da associação verificada entre fundador e comercial. Pedidos anteriores, antigos aplicativos e links individuais externos continuam no fluxo assistido. Para o envio de convites, escolha o contato do cliente no WhatsApp.

O serviço escolhe um pacote ativo, sem conteúdo adulto, não MAG, de uma conexão e sem revenda. Dá preferência ao menor custo e desempata pelo identificador do servidor e do pacote. O limite é zero crédito para o teste e um crédito para o mês. Antes de pedir o Pix, confere pacote e saldo. Mudança de pacote, saldo insuficiente após o pagamento ou divergências de pagamento podem exigir conferência.

Para cada Pix, o servidor confere a conta do Mercado Pago, a ordem, o pagamento individual, o valor em BRL, o recebedor, a referência e a ausência de estorno. Uma notificação assinada apenas antecipa a consulta. O servidor também consulta de forma independente. Não use comprovante enviado pelo cliente para liberar o acesso.

Se o pedido entrar em verificação, confira a transação e a emissão no fornecedor antes de agir. Não repita o pagamento ou a emissão quando a resposta for incerta. Não apague os dados do app. A chave de leitura permanece no aparelho e o servidor guarda a lista cifrada.

Alterações posteriores feitas diretamente no Sigma, como cancelamentos e renovações, ainda não são sincronizadas por webhook. O atendimento via WhatsApp abre a conversa com o suporte. Não há robô de respostas no WhatsApp.

## Validação

Use o emulador Firestore para executar test_stream_auto, test_stream_mobile, test_activation_whatsapp, test_sigma_fsplay e test_streaming_center. As chamadas de emissão e pagamento nesses testes são simuladas. A verificação com uma lista real requer um aparelho autorizado e um pedido real do cliente.
