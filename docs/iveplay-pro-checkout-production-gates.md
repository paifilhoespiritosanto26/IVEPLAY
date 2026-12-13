# IVEPLAY PRO — critérios de liberação do checkout real (13 dez 2026)

## Evidência já confirmada
- No Render, consultas GET de dispositivo e configuração retornaram 200; POST de activation-ticket retornou 400. O motivo específico do dispositivo real **não foi identificado**.
- A suíte isolada da branch `diagnostico-pro-ticket-13dez` passou **25/25 testes** no GitHub Actions run **49124155239**, incluindo verificações de montagem do painel e de vendedor ausente.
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

## Implantação do diagnóstico no Render — checagens de segurança
- O serviço pago `srv-dcai0f5g1s2s73b6jcug` está na branch `iveplay-firestore-migracao`, com publicação automática desativada. A PR #13 permanece em rascunho: executar deploy agora **não** publicaria a branch de diagnóstico.
- A alteração diagnóstica categoriza internamente `seller_missing` sem alterar o erro HTTP 400 público nem incluir identificadores nos logs.
- A rota de ticket só é anexada ao painel se as flags de portal MAC e API de dispositivos estiverem habilitadas, além dos controles privados exigidos em `panel_hosting_entrypoint.py`. A presença do nome de uma variável no Render **não confirma seu valor**.
- O pareamento hospedado exige `IVEPLAY_HOSTED_MAC_PAIRING_ENABLED=yes` e `IVEPLAY_HOSTED_MAC_SANDBOX_INSTALLATION_ID` autorizado; os nomes não apareceram na lista direta do serviço. Não habilitar indiscriminadamente nem atribuir vendedor padrão.
- Antes de mesclar/publicar: revisar o diff da PR, confirmar os valores das flags sem divulgar segredos, confirmar plano de rollback e executar smoke tests de saúde, painéis, financeiro e notificações.
- Após eventual implantação validada: solicitar **uma** nova tentativa autorizada de ticket e observar apenas a categoria do log. A categoria `seller_missing` é hipótese até evidência do servidor.
