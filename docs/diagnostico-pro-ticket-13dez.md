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
