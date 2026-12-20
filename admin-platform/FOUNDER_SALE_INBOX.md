# Sininho do Chef Fundador

A integração fica desligada por padrão. Para uma futura ativação autorizada, confira os dois identificadores de conta em fonte administrativa confiável. Um nome de usuário igual nas duas bases não comprova identidade.

- IVEPLAY_INBOX_PANEL_FOUNDER_ID identifica a conta privada autorizada.
- IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID identifica o vendedor comercial correspondente.
- IVEPLAY_FOUNDER_SALE_INBOX habilita a leitura com o valor yes. Remova essa opção para desativar.

O código exige contas ativas no topo da hierarquia e usa o cliente comercial já protegido pelas verificações do projeto. Leia a caixa com a sessão do Fundador e confira uma ocorrência da venda já concluída entre os 50 avisos mais recentes. Marque como lida, atualize a página e confira o contador. Uma sessão de revenda nunca deve exibir esse aviso. Sem acesso à base comercial o painel continua exibindo as notificações privadas. Confira os registros de indisponibilidade antes de concluir que não houve venda.

A única persistência adicional é uma marca de leitura na base privada, em panel_sale_reads/{conta}/items/{chave}. Nenhuma cobrança, reentrega de evento ou transferência financeira faz parte dessa rotina. O envio por FCM e o financeiro continuam separados. Testes locais em admin-platform com python -m unittest test_founder_sale_inbox.

Os identificadores autorizados precisam corresponder também ao documento system/super_admin de cada base. A conta comercial deve ter origem commercial_bootstrap_v1. A sessão privada continua obrigatória e a configuração não deve ser deduzida do MAC, de um apelido ou do cadastro do cliente.

Para cada aviso comercial recente, o painel confere venda, evento, pedido concluído e recibo verificado com liberação e crédito. A descrição vem do aplicativo no pedido original, mesmo após transferência da licença. Um teste ativo ou pedido em preparação não gera aviso de venda. Os lotes são limitados a 50 avisos. Avalie consumo de leituras e latência antes de habilitar a consulta periódica.

O teste test_pro_offline_checkout_to_inbox usa respostas simuladas e as funções de cálculo do servidor. A taxa simulada não estima o custo real. A aprovação depende ainda de conferir o vínculo e o aviso anterior no ambiente autorizado, sem reprocessar o pagamento.
