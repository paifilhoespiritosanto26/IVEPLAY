# IVEPLAY PRO — critérios de liberação do checkout real (13 dez 2026)

## Evidência já confirmada
- No Render, consultas GET de dispositivo e configuração retornaram 200; POST de activation-ticket retornou 400. O motivo específico do dispositivo real **não foi identificado**.
- A suíte isolada da branch `diagnostico-pro-ticket-13dez` passou 14/14 testes no GitHub Actions run 49122679928.
- Os testes não fazem chamadas reais ao Asaas, Firestore ou ao aparelho.

## Bloqueios explícitos do código atual
1. `firestore_devices._activation_quote_in_transaction` exige instalação elegível, `owner_id`, cadeia do vendedor, `seller_profiles.enabled`, preço anual válido, `public_id` e índice `storefront_ids` consistente. Uma falha retorna 400 genérico ao aplicativo.
2. `firestore_devices._mac_browser_checkout_scope` restringe o checkout hospedado a Sandbox e instalação sintética previamente autorizada.
3. `asaas_mac_checkout.configuration` exige `ASAAS_ENVIRONMENT=sandbox`, chave de homologação e cliente de teste. **Não suporta produção**.
4. `asaas_payment_reconciliation.retrieve_payment` consulta o endpoint Sandbox e rejeita configuração de produção.
5. As rotas disponíveis no `firestore_device_surface.py` são `sandbox-charge`, `sandbox-qr`, `sandbox-status` e `sandbox-complete`; não há rota de cobrança real comprovada nessa superfície.

## Condições antes de liberar PIX real
- Confirmar por verificação administrativa autorizada qual guarda está negando o ticket do aparelho real, sem revelar MAC, token ou chave.
- Definir cliente Asaas real por comprador e confirmar propriedade da cobrança, sem reutilizar `IVEPLAY_ASAAS_TEST_CUSTOMER_ID`.
- Implementar fluxo de produção separado do Sandbox, com configuração explícita e sem fallback silencioso.
- Vincular pedido, vendedor, dispositivo, plano e valor no servidor; usar referência única e prevenção de cobranças duplicadas.
- Confirmar pagamento no Asaas por consulta autenticada ao provedor, não apenas por payload de webhook ou tela do comprador.
- Ativar licença e lançar carteira uma única vez por pedido, com idempotência, auditoria, tratamento de falhas e reconciliação.
- Validar plano de reversão e testes de integração sem valores reais; publicar somente após aprovação da validação.

## Regra operacional
Não mudar o serviço pago, não gerar cobrança real e não substituir o APK funcional até concluir os bloqueios acima.
