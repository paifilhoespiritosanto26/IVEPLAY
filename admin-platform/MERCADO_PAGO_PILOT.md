# Mercado Pago no IVEPLAY

Versão experimental exclusiva do aplicativo Flask firestore_api_pilot com Firestore Emulator. Não instalar sobre o painel comercial nem conectar vendedores reais. As rotas só são registradas com IVEPLAY_MP_MODE=sandbox, projeto demo-* e FIRESTORE_EMULATOR_HOST. Não existe rota de saldo, extrato ou transferência no módulo. A conta do Fundador continua separada e não há comissão do IVEPLAY.

## Como testar

1. Use um projeto descartável do emulador com uma revenda ativa, vitrine publicada e crédito ou plano válido. Use um comprador e um vendedor de teste diferentes.
2. Em Suas integrações do Mercado Pago, confira se a aplicação tem acesso a OAuth para vendedores e Checkout Pro com API de Orders. Configure PKCE S256 e o retorno HTTPS em /api/mp/callback. Cadastre o evento de Orders (order) em /api/mp/webhook. Use um domínio HTTPS exclusivo de testes. Retire parâmetros de consulta dos registros de acesso para proteger os códigos de autorização.
3. Configure no ambiente isolado IVEPLAY_MP_ORIGIN (origem HTTPS sem barra final), IVEPLAY_MP_TEST_SELLER_ID (ID da única conta vendedora fictícia autorizada), IVEPLAY_MP_TEST_BUYER_EMAIL (endereço fictício para o pedido de teste), IVEPLAY_MP_CLIENT_ID, IVEPLAY_MP_CLIENT_SECRET, IVEPLAY_MP_WEBHOOK_SECRET, IVEPLAY_MP_FOUNDER_USER_ID (ID numérico do recebedor proibido) e IVEPLAY_MP_ENCRYPTION_KEY (chave Fernet própria do ambiente). Não grave valores no repositório, painel ou chat.
4. Na carteira da revenda, conecte o vendedor de teste. Use o fluxo de indicação para uma instalação vinculada. POST /api/device/<ident>/activation-ticket exige a credencial do aparelho. Abra /activation-checkout#<ticket> sem expor a chave permanente. Selecione o plano. Verifique o recebedor no ambiente do provedor, o MAC ativo após confirmação e o saldo de créditos. O retorno do navegador não autoriza a licença.
5. Execute python -m unittest test_mercado_pago_pilot test_play_attribution e node test_mercado_pago_ui.cjs. Os testes locais usam respostas e armazenamento em memória.

O piloto aceita somente identificadores ORDTST e redirecionamentos de teste do Checkout Pro Brasil. Valide o formato com o provedor antes de ampliar a lista permitida. A notificação é assinada e a consulta da order exige status processed e detalhe accredited, vendedor, referência, moeda e valores correspondentes.

## Pendências antes de qualquer uso real

- Confirmar regras de distribuição e faturamento do Google Play antes de exibir o checkout externo. O APK publicado não foi alterado.
- Validar OAuth, URL de teste do checkout, vendedor, assinatura do webhook e renovação no ambiente oficial. Autorizações revogadas ou sem renovação exigem reconexão.
- Comprovar que a plataforma não tem acesso à movimentação do vendedor. Tokens criptografados no servidor de teste ainda podem ser usados pelo operador com acesso aos segredos. Avaliar custódia separada e escopos mínimos antes da produção.
- No piloto o crédito é conferido no pedido e consumido na confirmação. Implementar reserva com expiração para pedidos simultâneos, conciliação de pagamentos atrasados e reprocessamento de orders interrompidas. Preparar devoluções, contestações e cancelamentos antes de aceitar dinheiro real.
