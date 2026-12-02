# Migração de dados STREAMING — etapa 72.6

Estado: preparação; nenhuma migração executada.

Coleções de destino: streaming_offers, streaming_supplier_drafts, streaming_trials.

1. Identificar as coleções legadas existentes no ambiente autorizado e obter contagem e backup verificável, sem exportar credenciais para logs.
2. Validar em emulador a cópia preservando IDs, tipos, vínculos, revisões, estados e expirações. Não sobrescrever documentos divergentes; registrar conflito sem dados sensíveis.
3. Bloquear escritas concorrentes durante a cópia final, verificar igualdade integral e contagens. Não remover dados de origem.
4. Atualizar conjuntamente os leitores, escritores e testes para os destinos. Validar autenticação, isolamento, concorrência, expiração e reversão.
5. Manter compatibilidade com aplicativos existentes durante transição das rotas HTTP; não remover rotas antigas sem validar todas as versões distribuídas.
6. Liberar produção somente após testes e verificação do ambiente. Manter caminho de reversão sem perder alterações posteriores à migração.

Não realizar chamadas a fornecedores nem gerar cobranças durante esta migração. A emissão externa continua desabilitada.
