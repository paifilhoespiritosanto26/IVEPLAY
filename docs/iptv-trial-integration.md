# Teste automático de lista IPTV — requisitos aprovados
- Disponível para os quatro níveis: super_admin, chef_master, ultra_master, master_revenda.
- Produtos: original, pro, premium, ultra_hd; CRONOSPLAY excluído.
- Teste de licença do aplicativo (3 dias) independente do teste de conteúdo, cuja duração é determinada pelo fornecedor autorizado.
- Cada revendedor configura sua própria integração autorizada nas configurações existentes. Uso do fornecedor do fundador somente mediante autorização explícita do fundador; sem compartilhamento implícito.
- Resolver revendedor pelo vínculo autenticado da instalação, nunca por um identificador arbitrário enviado pelo cliente. Instalação sem vínculo não deve gerar teste de fornecedor sem política explícita.
- Botão TESTAR LISTA DE CANAIS solicita emissão automática ao backend; backend chama a API oficial autorizada do fornecedor, entrega somente credenciais temporárias do cliente e prazo confirmado pelo fornecedor.
- Credenciais administrativas ficam exclusivamente no servidor, segregadas por revendedor; nunca no APK, QR, logs ou resposta pública.
- Uma emissão por instalação/produto e política adicional de abuso; reserva transacional, idempotência e reconciliação antes de repetir uma emissão incerta.
- Sem API oficial, manter função desabilitada; não automatizar login de painel nem inventar endpoints.
- Sem emissão real, serviços pagos ou conteúdo não autorizado até validar fornecedor, contrato, formato, limites e comportamento de expiração.
- Preservar listas pessoais, design aprovado e sessão; não sobrescrever lista paga com teste.

## Revisão solicitada: duração variável e assinatura mensal
- Não fixar quatro horas na interface ou no backend. Exibir validade efetiva confirmada pelo fornecedor.
- Ao expirar somente a lista de teste, exibir “Seu teste venceu”, com ASSINAR e contato do vendedor vinculado; preservar outras listas e a licença independente do app.
- Preço de assinatura de 30 dias configurado individualmente pelo vendedor, separado do preço anual da licença do aplicativo.
- Assinatura automática somente com API autorizada de contratação/renovação do fornecedor e provedor de pagamento habilitado. Confirmar PIX por evento autenticado, validar valor e vendedor, provisionar exatamente uma vez, reconciliar falhas e notificar vendedor. Nunca cobrar novamente por falha de provisionamento.
- Se integração indisponível, encaminhar pedido ao vendedor responsável com consentimento do cliente; não anunciar ativação automática indisponível.
- Não habilitar cobranças reais, renovação recorrente ou emissão real nesta etapa; validar custos, permissões e direitos de distribuição.

## Troca de painel fornecedor IPTV
- Cada vendedor pode preparar uma nova configuração de fornecedor no menu existente. A configuração nova é um rascunho até validação autorizada; não substituir automaticamente o fornecedor ativo.
- Manter versões imutáveis de configuração vinculadas às emissões e pedidos existentes; novos pedidos usam a versão ativa no momento da reserva. Troca não altera MAC, licença do aplicativo, listas particulares, preço registrado em pedidos anteriores ou validade emitida.
- Credenciais por vendedor e versão ficam em armazenamento seguro exclusivamente no servidor. Nunca retornar segredos à interface; aceitar somente adaptadores aprovados, com destinos HTTPS permitidos e proteção contra SSRF. Não aceitar URLs arbitrárias para chamadas de rede.
- Se não houver API autorizada ou a validação falhar, impedir ativação do novo fornecedor e preservar o anterior. Não prometer migração automática de assinaturas entre fornecedores.
