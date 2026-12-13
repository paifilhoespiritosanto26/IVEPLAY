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

## Nova hipótese prioritária: instalação sem vendedor (inspeção 13 dez)
Em `firestore_devices.register`, a instalação nova recebe `owner_id=seller['seller_id'] if seller else None`. No fluxo de registro `registration_only` da API, não é passado `referral_code`; portanto, uma instalação recém-criada por essa rota pode permanecer sem vendedor. Já `_activation_quote_in_transaction` recusa `owner_id` ausente, devolvendo o mesmo HTTP 400 genérico observado. **Esta é uma hipótese sustentada pelo código, não a confirmação do registro do celular.**

Correção segura proposta: o vendedor deve ser associado mediante fluxo autenticado e autorizado de atribuição/pareamento, antes de emitir o ticket. Nunca preencher `owner_id` com um vendedor padrão ou com dado informado apenas pelo cliente; isso pode desviar recebíveis e violar o isolamento entre revendas. Conferir a instalação de teste por acesso administrativo autorizado, sem divulgar MAC ou credenciais, e então testar ticket, checkout e reconciliação.

O fluxo atual de cobrança real permanece indisponível independentemente desse vínculo; os módulos Asaas consultados exigem Sandbox.

## Fluxo de pareamento existente — verificação do código
A atribuição autorizada **já existe** em `firestore_devices.py`:
- `claim_code(client, ident, key, hosted=True)` exige credencial válida do dispositivo, instalação de homologação autorizada e ausência de proprietário, bloqueio, recuperação pendente ou licença permanente; emite código temporário de 600 segundos.
- `claim(client, token, product, mac, code, hosted=True)` exige sessão do vendedor com papel `super_admin`, verifica MAC e código temporário, checa elegibilidade, cria ou valida `seller_profiles` e índice `storefront_ids`, associa `owner_id` e grava evento de auditoria.
- `hosted_mac_pairing_scope` restringe o fluxo hospedado a uma única instalação sintética, exigindo configuração explícita. **Não é uma solução de pareamento geral de clientes reais.**

Conclusão: o caminho correto para a instalação sintética de homologação é o pareamento já existente, não alterar `owner_id` diretamente. Para produção, é preciso projetar o vínculo autorizado com vendedor real e provas de posse, sem relaxar os guardas de homologação. A hipótese de `owner_id` ausente no aparelho real continua não confirmada.

## Validação de integração — 13/12

- GitHub Actions run 49123312404: **23 testes aprovados**, incluindo quatro testes de integração do painel montado com a API de dispositivos.
- Correção do import inexistente `check_connected_host` em `test_pro_mounted.py` aplicada na branch de diagnóstico.
- Comparação com `iveplay-firestore-migracao`: branch de diagnóstico 18 commits à frente, 0 atrás (sem merge).
- Render ainda serve commit `a9833811646dd825d80f51afe4c1aea2669b14e8`; não houve publicação das mudanças.
- `asaas_mac_checkout.py` permanece restrito ao Sandbox: PIX de produção ainda não foi validado.
- Próximo gate: revisão de integração e implantação controlada do diagnóstico, sem habilitar cobrança real; confirmar categoria do HTTP 400 em teste autorizado.
