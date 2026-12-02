# Firestore — checklist de publicação segura

## Estado verificado em 2026-12-02
- CI do piloto aprovado no commit `3ae4de14d1ccfd0413f78ca2d5d2fe51d9bc6853`, execução `46786893814`.
- `firestore_api_pilot.emulator_app()` exige emulador e projeto demo. Preservar essa proteção.
- `render.yaml` ainda aponta para `iveplay-admin-master`, SQLite, plano starter e disco persistente. Não aplicar esse manifesto para a migração.
- PIX é apenas prévia de formato; manutenção e versão mínima são apenas informativas no piloto.

## Portões obrigatórios antes de publicar
- [ ] Confirmar projeto Firebase/Firestore real e limites de uso gratuito; não ativar faturamento sem autorização.
- [ ] Criar entrada de produção separada, com identidade de serviço de menor privilégio, sem credenciais no repositório, projeto explícito e recusa de emulador.
- [ ] Separar health check de liveness e readiness; validar conectividade sem expor dados.
- [ ] Validar autenticação, limites de tentativas, expiração/revogação de sessões, HTTPS, cabeçalhos e ausência de segredos nos logs.
- [ ] Validar isolamento entre os quatro níveis, catálogo, créditos, ativações, bloqueios e auditoria no ambiente de homologação.
- [ ] Inventariar dados existentes, preparar migração idempotente, reconciliação e plano de rollback antes de qualquer escrita real.
- [ ] Integrar os clientes à API real e verificar manutenção, versão mínima e ativação. Não anunciar funções ainda informativas como operacionais.
- [ ] PIX automático somente após integração com provedor autorizado, webhook autenticado, conferência de valor e idempotência; manter pagamento indisponível até lá.
- [ ] Preparar manifesto separado sem disco SQLite nem plano pago; confirmar disponibilidade e limites da hospedagem gratuita antes de criar serviço.
- [ ] Executar testes de ponta a ponta e registrar evidências antes da liberação.

## Restrição
Orçamento adicional autorizado: R$ 0,00. Este documento não autoriza publicação, migração de dados reais, alteração de faturamento ou retirada das proteções do piloto.

## Escopo de integração Android confirmado
- Somente IVEPLAY ORIGINAL, PRO, ULTRA HD e PREMIUM. CRONOSPLAY permanece independente, sem alterações.
- API de licenciamento dos quatro produtos aprovada no emulador: execução 46972083773. Carteira combinada e taxa de saque simulada: execução 46971406118.
- [ ] Validar APK individual, vinheta e ícone oficiais, tela de entrada horizontal, quadros separados de teste e lista, MAC virtual, QR e endereço de ativação.
- [ ] Preservar sessão, cache, navegação e player aprovados; reutilizar controles de episódio existentes, sem duplicação.
- [ ] Séries: controles compactos sobre o vídeo, anterior/próximo, sem reduzir a imagem, ocultação automática em aproximadamente 3 segundos, reexibição por toque ou controle remoto, manter fullscreen durante troca e voltar à lista de episódios.
- [ ] Verificar índices compostos de ofertas e pedidos antes de habilitar consultas no Firestore real.
- [ ] Não considerar o teste do servidor equivalente à compilação e validação dos APKs.

## Hospedagem sem custos adicionais — verificação 2026-12-02
- Consulta ao workspace Render conectado retornou lista vazia de serviços. Nenhuma criação ou alteração realizada.
- Render Free: 750 horas mensais por workspace, suspensão após 15 minutos ociosos, retomada em cerca de um minuto, sistema de arquivos efêmero, limites de banda e build. Não é recomendado pelo fornecedor para produção. https://render.com/docs/free
- Firestore: uma base gratuita por projeto, 1 GiB, 50 mil leituras/dia, 20 mil escritas/dia, 20 mil exclusões/dia e 10 GiB de saída/mês. TTL gerenciado, backup e restauração exigem faturamento. https://firebase.google.com/docs/firestore/quotas
- Antes de publicar: verificar faturamento desabilitado ou controles efetivos de custo, identidade de serviço, quotas, limpeza limitada de registros de tentativas, tempo de retomada e comportamento seguro do Android em indisponibilidade.
- Não publicar o emulador, não reutilizar o manifesto SQLite pago e não prometer disponibilidade comercial contínua no plano gratuito. PIX real, e-mail e publicação continuam bloqueados.

## Preservação das versões aprovadas
- Referências de código inspecionadas: iveplay-original-aprovado-compatibilidade-2026-11-29, iveplay-pro-aprovado-compatibilidade-2026-11-29, iveplay-ultra-hd-aprovado-compatibilidade-2026-11-29 e iveplay-premium. Não alterar essas branches diretamente durante a integração experimental.
- MainActivity.kt dessas quatro referências não apresentou chamadas de licenciamento, QR ou textos de ativação na busca realizada. Isso não comprova ausência em outros arquivos ou APKs distribuídos.
- Reutilizar o cliente de licenciamento e a geração local de QR já desenvolvidos; não substituir o design de entrada aprovado por nova prévia. Validar os quadros Lista de teste e Adicionar lista, separados, com MAC e portal, antes de liberar qualquer APK.
- CRONOSPLAY excluído. Nenhuma publicação ou mudança de identidade visual autorizada por esta inspeção.
