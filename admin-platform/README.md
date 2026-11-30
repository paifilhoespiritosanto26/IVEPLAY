# IVEPLAY ADMIN MASTER
Projeto separado dos players em produção.

## Escopo aprovado
- Super Admin proprietário; Ultra Master pode criar Ultra Master e Master Revenda subordinados; Master Revenda somente clientes próprios.
- Painéis Android separados, autenticação e autorização no servidor. Validade mensal/anual configurável e bloqueio manual.
- Portal público com quatro downloads IVEPLAY (CRONOSPLAY independente), ativação por identificador MAC virtual, QR de ativação e Pix confirmado por webhook autenticado.
- Teste de 72 horas por instalação e aplicativo, sem pagamento. Preservar catálogo e preferências ao vencer.
- URL do portal configurável pelo Super Admin, distribuída aos players através da API.
- Os quatro IVEPLAY atuais permanecem intactos até validação da infraestrutura.

## Decisões de segurança
MAC virtual é identificador público, nunca credencial. Cada instalação deve possuir chave aleatória privada e identificador de app. A API deve exigir autenticação para mutações e verificar a árvore de propriedade. Senhas com hash forte; TLS obrigatório; segredos fora do Git. Pagamento só confirmado após consulta autenticada ao provedor, com idempotência, valor, moeda e referência conferidos.
Não armazenar credenciais das listas de streaming no painel.
Testes e pagamentos referem-se à licença do software, não ao fornecimento de conteúdo.
## Pendências
Definir hospedagem, domínio real, provedor Pix, preços e regra comercial para licenças de clientes já pagas quando um painel superior vence. Proposta inicial: suspender operações administrativas de descendentes enquanto o superior está vencido, preservar licenças de clientes já pagas até seu próprio vencimento.

## Implantação inicial (ainda não publicada)
Requisitos: servidor Linux com Docker Compose, volume persistente, domínio próprio e proxy reverso HTTPS.
Defina IVEPLAY_ADMIN_USER, IVEPLAY_ADMIN_PASSWORD (mínimo 16 caracteres) e IVEPLAY_PORTAL_URL em um arquivo .env local protegido, nunca no Git. Execute docker compose up -d --build neste diretório. O serviço escuta somente na interface local do host, porta 8000. Configure o proxy HTTPS antes de permitir acesso público.
Rotas: / (portal), /admin (painéis por perfil), /health (monitoramento).
O volume iveplay_data deve ser preservado. Nunca execute docker compose down -v em produção. Faça backups consistentes com a API SQLite de backup, criptografe-os e teste restauração.
Antes de comercializar: testar implantação e restauração, limitar requisições e tentativas de login no proxy, configurar monitoramento, implementar Pix com confirmação verificada, revisar licenciamento e compilar/testar os APKs. O catálogo de downloads não deve publicar builds sem licença integrada como se fossem licenciados.
