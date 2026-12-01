# Cadastro, sessão persistente e administração do fundador

Requisitos solicitados pelo proprietário em 01/12/2026. Este documento define a implementação futura; não significa que as funcionalidades estejam publicadas.

## Hierarquia
- Fundador (painel criador): autoridade exclusiva sobre toda a plataforma e criação de CHEF comerciais.
- CHEF comercial: administra somente sua rede; pode criar ULTRA e MASTER REVENDA.
- ULTRA MASTER: administra sua rede autorizada.
- MASTER REVENDA: administra seus clientes, sem revender painéis.
- Separar explicitamente o papel de fundador dos CHEF comerciais antes de habilitar sua criação. Migrar a conta raiz existente sem ampliar privilégios de terceiros.

## Cadastro e primeiro acesso
- Cada painel apresenta Entrar e Cadastrar no primeiro acesso.
- Cadastro solicita e-mail, usuário, senha e confirmação de senha.
- Para impedir criação pública de administradores, o cadastro requer convite de uso único emitido pelo superior autorizado, com papel, rede e modalidade definidos no servidor. O cadastro nunca permite escolher privilégios por conta própria.
- Validar e-mail e unicidade de usuário, guardar somente hash de senha, verificar e-mail antes de ativar o cadastro. Prever recuperação segura de acesso; não expor senha ao fundador.
- O fundador consulta nome de usuário, e-mail cadastrado, papel, superior, status, modalidade e vencimento de cada revendedor em todas as redes. Restringir acesso e auditar consultas administrativas sensíveis.
- Acessos posteriores usam somente usuário e senha, sem pedir e-mail novamente.

## Sessões e modalidades
- Manter conectado por padrão, com credencial de sessão persistente protegida pelo Android Keystore ou mecanismo seguro equivalente; no navegador usar cookie HttpOnly, Secure e SameSite com proteção CSRF.
- Sessões renováveis e revogáveis no servidor, com rotação de tokens, expiração técnica e validação de status/hierarquia. Não armazenar senha em texto nem usar localStorage para credenciais de longa duração.
- Mensalista: no vencimento sem pagamento confirmado, negar operações e revogar acesso, inclusive em sessões já abertas; aplicativo retorna ao login/aviso de renovação na próxima validação. Renovação confirmada restabelece acesso conforme política administrativa.
- Por créditos: permanecer conectado ao reabrir o app, enquanto conta e superiores estiverem autorizados. Saldo zero impede operações que consomem créditos, mas não encerra sessão por si só.
- Separar vencimento de plano ilimitado, validade de conta e modalidade comercial. Não transformar compra de créditos em mensalidade automaticamente. Preservar saldo avulso.
- Bloqueio do fundador/superior autorizado prevalece sobre ambas as modalidades. Não bloquear automaticamente licenças de clientes finais já pagas apenas por inadimplência do revendedor.
- Mudança de senha, logout, bloqueio ou revogação administrativa invalidam as sessões pertinentes. Validar a autorização no servidor a cada operação sensível.

## Ajustes em cada painel
- Minha conta: usuário, e-mail, situação, modalidade e vencimento quando aplicável.
- Alterar senha com confirmação da senha atual.
- Manter conectado: opção padrão ativada, com possibilidade de desativar.
- Sair do aplicativo: fechar a tela, mantendo sessão válida se manter conectado estiver ativo.
- Deslogar: revogar sessão no servidor, limpar credenciais locais e retornar ao login.
- Não confundir sair do aplicativo com deslogar.
- Fundador: gestão de todos os revendedores, pesquisa por usuário/e-mail, filtro por papel/modalidade/status, bloqueio e desbloqueio.

## Critérios de aceite
1. Cadastro por convite em cada nível; tentativa de escalar privilégios rejeitada.
2. Fundador vê os e-mails de todas as redes, nunca senhas.
3. Login posterior usa usuário e senha; reabertura conserva sessão autorizada.
4. Mensalista inadimplente perde acesso mesmo com sessão aberta; crédito zero não desloga vendedor por créditos.
5. Bloqueio de superior impede acesso às operações autorizadas pela hierarquia.
6. Sair do aplicativo preserva sessão conforme preferência; deslogar revoga a sessão.
7. CHEF comercial não acessa dados de outra rede nem bloqueia o fundador.
8. Testes de sessão, segurança, renovação, isolamento e reinstalação antes de produção.

CRONOSPLAY fora do escopo. Nenhum serviço pago sem autorização. A verificação de e-mail e pagamentos dependem de configuração de serviços ainda não concluída.
