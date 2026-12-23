# Issue #15 — integração PIX → licença MAC (projeto isolado)

Status: especificação de implementação; **não habilita cobranças nem ativa licenças**.

## Contrato mínimo de pedido
Documento imutável criado pelo servidor: `order_id`, `seller_id`, `installation_id`, `app`, `plan_months`, `amount_cents`, `currency=BRL`, `billing_type=PIX`, `environment`, `external_reference`, `created_at`, `status`. Nunca confiar em valores enviados pelo navegador para confirmar pagamento.

## Confirmação
O webhook deve autenticar a origem, registrar evento deduplicado e enfileirar conciliação. A conciliação consulta diretamente o provedor no ambiente correto e verifica identidade, titular, status recebido, referência externa, moeda, valor e método. Um evento webhook sozinho nunca concede licença.

## Fulfillment atômico
A chave idempotente é o identificador do pagamento, associado a um único pedido. Uma transação Firestore verifica pedido, dispositivo, vendedor, plano, saldo/créditos e ausência de fulfillment anterior; grava evento único, atualiza validade e saldo conforme regras vigentes, marca pedido concluído e cria notificação única. Em caso de reprocessamento, retorna o resultado existente sem alterar validade ou créditos. Nunca misturar documentos Sandbox com produção.

## Aplicativo
Após retorno do checkout, o IVEPLAY PRO consulta a API de licença do próprio dispositivo. Falha de rede não deve ser interpretada como licença expirada. A confirmação visual só aparece após resposta do servidor com licença ativa.

## Critérios de teste
- Pagamento pendente, falso, valor incorreto, outro MAC, outro vendedor, referência diferente: nenhuma licença.
- Recebido válido: exatamente uma ativação e um evento.
- Webhook duplicado, concorrência e retry: nenhuma segunda extensão ou consumo.
- Falha parcial e recuperação: resultado consistente.
- Notificação registrada uma vez; push pode ser tentado novamente com segurança.
- Consulta do IVEPLAY PRO instalado reflete o estado atualizado.
- Testar primeiro com emulador/ambiente controlado; nunca produzir cobrança real para testar.
- Validar rollback antes de publicar no serviço Render compartilhado.

## Proteções existentes a preservar
`asaas_sandbox_event_processor.py` e `asaas_mac_checkout.py` não concedem licença real. `firestore_wallet_simulation._guard` exige emulador descartável. `firestore_activation.py` declara que não está ligado à API de produção. Não remover essas proteções como atalho.

Referência: https://github.com/paifilhoespiritosanto26/IVEPLAY/issues/15
