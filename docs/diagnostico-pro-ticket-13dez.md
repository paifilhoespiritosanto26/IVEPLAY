# Diagnóstico IVEPLAY PRO — ticket de ativação (13/12/2026)

## Evidência observada
- Render `iveplay-painel-homologacao`: GET `/api/device/<id>` retornou HTTP 200.
- GET `/api/device/portal-config` retornou HTTP 200.
- POST `/api/device/<id>/activation-ticket` retornou HTTP 400 repetidamente.
- O handler `firestore_device_surface.py` responde `{"error":"Invalid operation"}` para `DeviceError` e `ValueError`, impedindo diferenciar causas pelo cliente.

## Hipóteses a verificar (não confirmadas)
1. Corpo JSON do POST diferente de `{}`.
2. Dispositivo sem direito à cotação/ativação, incluindo bloqueio, expiração ou licença permanente.
3. Credencial válida para consulta, mas estado da instalação incompatível com emissão do ticket.

## Testes de regressão necessários
- Corpo `{}` autenticado com instalação elegível deve gerar HTTP 201 e `portal_path` com ticket de uso único.
- Corpo ausente, inválido ou credencial inválida deve falhar sem emitir ticket.
- Instalação permanente ativa não deve receber checkout desnecessário.
- Nunca incluir token, MAC completo ou credencial nos logs.
- Falha de ticket não deve bloquear consultas de status, painel, carteira, PIX ou notificações.
- QR e botão de ativação devem usar somente URL de checkout vinculada à instalação.
- Validar também o fluxo em Android 16 e Android TV.

## Condição para correção
Antes de modificar código de produção, reproduzir a falha com testes isolados e identificar a condição específica que retorna HTTP 400. Não habilitar PIX real nem modificar webhook sem testes e aprovação de publicação.

## Rastreamento do HTTP 400 no código (inspeção estática)
`firestore_device_surface.py` recebe POST com JSON exatamente `{}`, autentica a chave e chama `issue_activation_portal_ticket`. O manipulador de exceções transforma `DeviceError` e `ValueError` em HTTP 400 genérico.

Em `firestore_devices.py`, `issue_activation_portal_ticket` chama `_activation_quote_in_transaction`. A cotação é negada quando:
- `license_kind == founder_permanent` (não deve gerar cobrança);
- plano inválido;
- vendedor ausente ou inválido; instalação bloqueada, retirada, arquivada ou com recuperação pendente; app inválido;
- `account_chain` do vendedor falha;
- perfil `seller_profiles` não está habilitado, preço anual ou `public_id` inválidos;
- índice `storefront_ids` não aponta para o vendedor correto.

**Não está comprovado qual desses motivos ocorreu no dispositivo real.** O HTTP 200 no status confirma que a consulta respondeu, mas não comprova elegibilidade comercial.

## Sequência segura de diagnóstico
1. Reproduzir em teste isolado a negação da cotação para cada condição e verificar que não se emite ticket.
2. Conferir no ambiente autorizado, sem expor credenciais, se o vendedor e o perfil comercial da instalação de teste estão habilitados e vinculados.
3. Se necessário, adicionar códigos de erro genéricos e limitados, preservando os detalhes privados apenas em logs seguros; jamais retornar credenciais, identificadores sensíveis ou dados de outros vendedores.
4. Somente depois habilitar e validar o checkout de produção, conciliação PIX idempotente e ativação pós-confirmação.
