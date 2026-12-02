# Etapa 72 — Integração de fornecedores autorizados

Status: especificação preparatória; nenhuma chamada externa habilitada.

## Contrato de integração

Cada revendedor configura seu próprio fornecedor autorizado. O adaptador deve implementar emissão de teste e consulta de estado conforme documentação oficial do fornecedor. Não presumir URLs, formatos de autenticação ou duração. Credenciais ficam exclusivamente no servidor, em armazenamento seguro, nunca no APK ou em documentos públicos.

## Regras de execução

- Autenticar dispositivo e verificar vínculo com revendedor e produto antes de qualquer emissão.
- Exigir fornecedor validado e oferta habilitada; verificar autorização de distribuição do conteúdo.
- Separar licença do aplicativo, teste da lista e assinatura comercial.
- Usar identificador idempotente por solicitação; impedir emissão duplicada e concorrente.
- Registrar estado pendente antes da chamada externa; em timeout ambíguo reconciliar antes de repetir. Não emitir nova solicitação automaticamente.
- Validar resposta e expiração fornecida pelo servidor externo; não inventar prazo.
- Armazenar credenciais da lista de modo protegido; retornar somente ao dispositivo autenticado e vinculado.
- Não registrar segredos em logs; limitar chamadas e bloquear destinos privados, redirecionamentos e URLs não aprovadas.
- Não cobrar, comprar ou renovar automaticamente. Pagamentos serão integração separada.

## Critérios de aceite

Testes com adaptador simulado: sucesso, indisponibilidade, expiração, resposta inválida, concorrência, isolamento entre revendedores, dispositivo bloqueado, fornecedor desabilitado e timeout ambíguo. Teste real somente com documentação e ambiente autorizado do fornecedor. Habilitar botão TESTAR LISTA DE CANAIS somente após validação do backend. Preservar login e layout existentes; piloto PRO antes de demais aplicativos. CRONOSPLAY fora do escopo.
