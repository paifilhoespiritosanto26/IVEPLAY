# Checklist de liberação — ativação IVEPLAY

Estado: preparação, sem autorização de produção neste documento.

## Evidências já disponíveis
- Os pilotos ORIGINAL, PRO, PREMIUM e ULTRA HD passaram por compilação e testes unitários da política de licença.
- O APK de distribuição não tem URL de ativação configurada por padrão.
- A API Firestore atual é deliberadamente restrita ao emulador.
- Render: serviço gratuito `iveplay-activation-homologacao`, ID `srv-dc8bksom7kps73dnel0g`, publicação `dep-dc8bkt8m7kps73dnelt0` confirmada live. HTTPS: https://iveplay-activation-homologacao.onrender.com. Apenas verificação de hospedagem (`hosting-probe`), sem ativação. Auto-deploy desabilitado. O blueprint legado utiliza plano starter e SQLite; não aplicar automaticamente.

## Portões de liberação
1. Identificar projeto de homologação autorizado e orçamento disponível. Não criar plano pago ou usar dados reais sem autorização.
2. Auditar regras IAM, credenciais de serviço, isolamento entre revendas, limites de uso e tratamento de erros. Não expor emulador à Internet.
3. Definir endpoint HTTPS de homologação com configuração explícita; revisar separadamente rotas de dispositivos e administrativas, excluindo operações financeiras simuladas.
4. Validar registro de dispositivo, identidade MAC persistente, QR/portal, teste de três dias, ativação anual, bloqueio, vencimento, falha de rede e recuperação. Usar exclusivamente contas e listas de teste autorizadas.
5. Verificar retomada de sessão e navegação nos quatro aplicativos, em celular, Android TV e TV Box. Nenhuma lista deve ser carregada sem licença verificada.
6. Gerar APK piloto com endpoint de homologação, assinatura e checksum identificados. Não substituir APK estável.
7. Aprovação funcional pelo fundador antes da publicação final. Migração real e pagamentos exigem validação e autorização próprias.

CRONOSPLAY permanece fora do escopo. A central Foguetinho usa guia local; IA externa não contratada.

## Próximo portão: banco de homologação real
- Confirmar projeto Firebase separado, plano Spark/faturamento desabilitado, Firestore em modo Native e banco dedicado ao teste.
- Confirmar identidade de serviço com acesso somente ao projeto de homologação. Não enviar chave privada pelo chat ou commit; configurar no ambiente seguro da hospedagem.
- Antes de habilitar qualquer rota, verificar projeto e banco explícitos, ausência de emulador e marcador de ambiente de homologação criado por administrador autorizado.
- Limites de escrita e leitura devem considerar todas as origens e o polling Android; não confiar em cabeçalhos de proxy enviados pelo cliente. Não habilitar tráfego público sem proteção de quota.
- Manter o probe atual até aprovação do banco e do controle de quotas; o workflow de APK deve continuar rejeitando `mode=hosting-probe`.

## Conexão real confirmada — 2026-12-03
- Evidência do fundador: captura de `/health` às 05:46 BRT com `ok=true`, `firestore=read_verified`, `mode=hosting-probe`, `activation_ready=false`.
- Projeto `iveplay`, banco `(default)`, plano Spark e conta dedicada com papel Leitor do Cloud Datastore conferidos nas telas fornecidas pelo fundador.
- Publicação Render `dep-dc8d7629lscs73fseaqg` confirmada live. Leitura autenticada aprovada; existência do marcador de homologação, escrita, ativação e isolamento de dados ainda não comprovados.
- Manter credencial somente no ambiente secreto. Revogar chaves antigas ou possivelmente expostas após identificar a chave válida. Não ampliar IAM nem habilitar ativação antes de confirmar uso exclusivo de teste e controles de quota.

## Marcador de homologação validado — 2026-12-03
- Captura fornecida pelo fundador às 07:04 BRT: `/health` retornou `firestore=guard_verified`, `ok=true`, `mode=hosting-probe`, `activation_ready=false`.
- Render deploy `dep-dc8js0c9v7es739e4dc0` live; os quatro campos de `system/homologation_guard` foram validados pelo probe de leitura.
- Testes automatizados do procedimento de escrita sintética aprovados (run 47070251703). Escrita real ainda não executada. A conta permanece somente leitura; confirmar isolamento e autorização de IAM antes de ampliar acesso. Não habilitar ativação pública.

## Escrita sintética real validada — 2026-12-03
- Captura do fundador às 07:26 BRT: `/health` retornou `firestore=write_read_cleanup_verified`, `ok=true`, `mode=hosting-probe`, `activation_ready=false`.
- Deploy `dep-dc8k6smi0phs73cv3evg` live. Criação, leitura e exclusão do registro sintético confirmadas. Desabilitar execução de escrita no startup após teste. Ativação pública continua desabilitada; faltam controles de quota, integração do painel e teste de APK.


## Fase futura — expansão multiplataforma oficial (solicitada pelo fundador em 2026-12-03)
Iniciar somente após conclusão e aprovação integral do projeto atual CHEF FUNDADOR e seus aplicativos integrados. Não desviar recursos, contratar serviços ou publicar nesta fase atual.

- Planejar versões oficiais para Google Play (Android, Android TV, Google TV), iPhone/iPad (iOS), Apple TV (tvOS), LG (webOS), Samsung (Tizen), Roku, Amazon Fire TV, Hisense/VIDAA, Web e outras plataformas viáveis, conforme compatibilidade e exigências vigentes.
- Nas versões oficiais das lojas, direcionar testes próprios, assinaturas, pagamentos e suporte ao CHEF FUNDADOR como criador, observadas as regras de cobrança de cada loja e os direitos sobre o conteúdo.
- Nas versões destinadas às revendas, preservar vínculo do cliente, teste de lista, assinatura, pagamento e suporte do respectivo provedor vendedor. Separar teste de licença do aplicativo e teste de lista de canais. A origem comercial deve ser validada pelo servidor, não escolhida arbitrariamente pelo cliente.
- Reutilizar o gabarito visual e funcional aprovado do PRO e preservar identidade visual dos aplicativos.
- Antes de executar: verificar requisitos técnicos, contas de desenvolvedor, custos, privacidade, direitos de distribuição, certificação, pagamentos e regras de publicação de cada plataforma. Solicitar aprovação explícita para despesas e publicação. Não garantir aprovação das lojas nem compatibilidade universal.
- CRONOSPLAY permanece intacto e fora do escopo atual; qualquer inclusão futura requer decisão específica do fundador.

Status: planejamento futuro registrado; sem implementação ou publicação nesta etapa. Orçamento adicional autorizado: R$ 0,00.

## Entrega final obrigatória — backup e recuperação do fundador
Após conclusão e aprovação integral do projeto atual, antes da expansão multiplataforma, preparar backup versionado de todos os documentos aprovados, código-fonte, configurações não secretas, inventário de versões e APKs aprovados, esquema de dados, regras de segurança, instruções de implantação e recuperação. Incluir manifesto de arquivos e checksums e validar restauração em ambiente isolado. Separar dados pessoais e exportações do banco, com autorização específica e minimização de dados. Nunca incluir chaves privadas, tokens, senhas ou credenciais em texto aberto, repositório ou e-mail. Guardar backup criptografado em armazenamento privado controlado pelo fundador, com autenticação multifator e recuperação sob controle do titular; não depender de acesso exclusivo ou permanente do assistente. Enviar ao e-mail confirmado pelo fundador apenas após sua autorização e configuração de canal seguro, preferencialmente link restrito ou arquivo criptografado, sem enviar senha de descriptografia pelo mesmo canal. Não criar serviço pago sem aprovação. Registrar também gerenciamento futuro de troca de aparelho administrativo com autenticação forte, revogação e trilha de auditoria.
Status: requisito solicitado pelo fundador; execução e entrega pendentes da conclusão e aprovação do projeto.

## Registro automático de instalações — requisito aprovado
Na distribuição comercial, registrar automaticamente na primeira abertura, recuperar o mesmo MAC nas próximas sessões e consultar a licença sem intervenção manual. O botão Consultar ativação é apenas atualização opcional; código de vinculação é independente. Preservar identificação e regras de teste único; validar recuperação após reinstalação e troca de aparelho, limites de admissão e isolamento de revendas antes de liberar cadastro público. Não remover a restrição de identificação do piloto privado nesta etapa.
Em 2026-12-03, o PRO privado apresentou MAC registrado no aparelho do fundador; logs Render confirmaram POST register 201 e GET status 200. Licença de teste, login e reprodução ainda requerem validação no aparelho.

## Recuperação de licença após reinstalação — requisito aprovado
O piloto PRO confirmou cadastro e teste real (POST trial 200 em 2026-12-03), mas uma desinstalação seguida de instalação gerou nova identidade. Não reiniciar o teste nem substituir o MAC anterior silenciosamente. Para produção, manter assinatura digital estável nas atualizações; oferecer recuperação autenticada vinculada ao titular ou ao revendedor autorizado, com rotação atômica da chave de instalação, preservação do MAC, proprietário, vencimento e histórico de teste, revogação da chave antiga, auditoria e limite de tentativas. Não autenticar recuperação apenas pelo MAC ou fingerprint público. Identidade local por si só não garante prevenção de testes repetidos após reinstalação. Validar recuperação, concorrência, isolamento e rejeição de chave antiga em emulador antes de publicar. Não conceder novo teste ao aparelho piloto como atalho.

## Aviso de encerramento do teste do aplicativo — todos os apps integrados
Separar explicitamente a licença do aplicativo (teste de 3 dias) da assinatura/teste da lista de canais, cujo prazo é independente e definido pelo fornecedor autorizado. Quando o servidor confirmar o encerramento do teste do aplicativo sem licença ativa, impedir acesso ao login e à reprodução, preservar listas e configurações locais e apresentar aviso: “Seu período gratuito de 3 dias do aplicativo terminou. Isso não significa que sua lista de canais esteja vencida ou com problemas. Ative a licença do aplicativo para continuar utilizando sua lista normalmente.” Botão ATIVAR APLICATIVO direciona ao portal de ativação quando configurado; VOLTAR retorna à tela de ativação, sem apagar dados. Exibir também quando o prazo terminar durante o uso. Não confundir falha de rede, bloqueio administrativo ou vencimento da lista com término confirmado do teste. Aplicar identidade visual de cada app, sem modificar login/player além do controle de licença necessário. CRONOSPLAY permanece intacto. Validar no PRO antes de replicar.

## Entrega automática de lista autorizada após pagamento — requisito aprovado
O cliente escolhe o plano do revendedor dentro do app, recebe cobrança PIX e aguarda confirmação autenticada pelo provedor de pagamento. Vincular pedido, valor, moeda, vendedor, instalação e plano; não liberar por comprovante, QR gerado ou indicação local de pagamento. Após confirmação verificada, provisionar a lista pela API autorizada do fornecedor, com idempotência e retentativas limitadas; disponibilizar credenciais exclusivamente à instalação autenticada por HTTPS, sem exposição em logs, e registrar a venda no painel do revendedor. Mostrar estados pagamento pendente, pagamento confirmado/provisionamento pendente, lista disponível e falha de entrega com suporte. Não cobrar novamente em caso de falha de provisionamento. O botão Assistir agora exige licença do aplicativo ativa, independente da validade da lista contratada. Renovação da lista não renova a licença do app. Não contratar serviços nem publicar integração comercial antes de validar APIs, direitos de distribuição e fluxo de pagamento em ambiente de teste.

## Recuperação automática com lista reconhecida — experiência prioritária aprovada
Permitir informar a lista anterior na reinstalação antes de exigir licença ativa, exclusivamente para recuperação; não liberar reprodução sem licença. Priorizar identificação automática quando houver prova segura do vínculo anterior (por exemplo, identidade autenticada do assinante junto ao fornecedor autorizado e vínculo inequívoco com a instalação, ou credencial de recuperação preservada com segurança). A mesma URL ou credenciais compartilháveis da lista, MAC ou identificador do dispositivo isoladamente não autorizam transferência. Não enviar senhas de listas ao servidor de licenciamento nem registrar URLs com credenciais em logs; qualquer reconhecimento auxiliar deve minimizar dados e usar identificador protegido, com consentimento e isolamento por fornecedor/aplicativo. Se houver vínculo ambíguo ou falta de prova, oferecer confirmação simples ou código secreto como alternativa, sem exigir intervenção manual no Render. Recuperar atomicamente MAC, validade, titularidade e histórico de teste, revogar chave anterior, não cobrar créditos nem iniciar outro teste. Após validação de licença e da lista, abrir automaticamente a programação; se licença expirada, mostrar aviso específico do aplicativo. Testar cenários de listas compartilhadas, reinstalação, concorrência, falha de rede e recuperação legítima. Não alterar CRONOSPLAY nem disponibilizar comercialmente antes da validação.


## Recuperação real do piloto PRO validada — 2026-12-03 (BRT)
- Render deploy `dep-dc907o6c6qcc73a8lvj0` live; logs de 21:09 BRT confirmam POST register 201, GET status 200 e GET streaming-offer 200. Captura do fundador confirma o mesmo MAC anterior e mensagem Licença ativa após reinstalação e rotação autorizada.
- O APK de identificação com assinatura permanente foi usado no aparelho de teste. A recuperação foi operada manualmente; não equivale a recuperação automática para clientes nem autorização de produção.
- Confirmar data de vencimento e início do teste inalterados no documento original, revogação da chave anterior e evento de auditoria; não registrar hashes ou identificadores pessoais neste checklist.
- Após confirmação, desabilitar o gatilho de rotação no startup mantendo a restrição de matrícula privada, e validar nova consulta de licença. Portal/QR, painel, recuperação autenticada automática, reprodução e demais apps permanecem pendentes.


## Estabilidade do piloto após reinicialização — 2026-12-03 (BRT)
- Deploy `dep-dc90bek0916s738l6ba0` live com rotação manual desabilitada. Consultas de status às 21:16 BRT retornaram HTTP 200. Fundador confirmou carregamento automático do MAC original e licença ativa sem tocar em Consultar ativação.
- Manter matrícula privada e proteção de quotas. Recuperação autônoma após desinstalação, validade exata e portal/QR ainda pendentes. Não habilitar cobrança ou tráfego comercial nesta fase.


## Portal de homologação integrado ao PRO — 2026-12-03 (BRT)
- Workflow 47236204920 concluído com sucesso; deploy `dep-dc90ig67bikc73a2fpf0` live com descoberta do endereço HTTPS da prévia habilitada explicitamente.
- Capturas do fundador confirmam abertura direta da prévia no navegador e preenchimento automático do endereço e exibição do QR no PRO, com MAC original e licença ativa. Não houve reinstalação.
- Validar abertura pelo botão Acessar e leitura do QR em outro aparelho antes de aprovar navegação completa. A prévia é somente leitura, sem identificação comercial, pagamentos, alterações de licença ou coleta de credenciais. Não confundir com portal comercial pronto.


## Leitura externa do QR de homologação confirmada — 2026-12-03 (BRT)
- Fundador confirmou que a leitura do QR por outro aparelho abriu a mesma página de prévia do portal; captura confirma acesso à página de homologação.
- Navegação externa por QR aprovada pelo fundador. A captura não comprova isoladamente o acionamento do botão Acessar; registrar separadamente se necessário.
- Próximo portão: integração administrativa autenticada, vínculo de instalação e revendedor, ativação anual transacional por créditos e testes de isolamento. Pagamentos e tráfego comercial permanecem desabilitados.


## Reinstalação PRO — validação de recuperação (2026-12-04)
- Fundador confirmou recuperação manual após nova reinstalação; deploy `dep-dc97cq6q1p3s73co3meg` live. Gatilho de rotação desativado no deploy `dep-dc97eoeq1p3s73co9qeg`, confirmado live.
- Workflow 47296641132 aprovado integralmente: testes de recuperação preservam titularidade, MAC, datas e tipo de licença, rejeitam dispositivo bloqueado e impedem reutilização indevida do segredo.
- Próximo passo técnico: separar autorização persistente do piloto da chave de instalação rotativa. Projetar autorização persistente vinculada ao cadastro original, emissão autenticada de segredo, recuperação transacional com limite de tentativas e autorização da nova chave após prova válida. Validar reinício do servidor, revogação da chave anterior, concorrência e ausência de cadastro novo por recuperação. Não liberar rotas de recuperação pública ou aceitar MAC/fingerprint como prova.
- Reconhecimento automático pela lista exige identidade verificada de fornecedor autorizado; não transmitir credenciais de streaming ao servidor de licenças. Manter recuperação por segredo como alternativa. Não desinstalar o piloto ativo antes de disponibilizar e testar o fluxo de recuperação. Nenhum pagamento ou tráfego comercial habilitado.


## Recuperação de acesso — alternativas aprovadas pelo fundador
Prioridade atual: recuperar a licença original mediante identidade da conta da lista comprovada pelo fornecedor autorizado, sem enviar senhas de streaming ao painel. Se não houver integração confiável com o fornecedor, oferecer código de recuperação e atendimento manual, sem prometer reconhecimento automático.
No CHEF FUNDADOR, em cada cadastro existente, incluir ação "Liberar acesso / Recuperar dispositivo" para recuperação manual excepcional. Exibir MAC original, aplicativo, estado da licença e vencimento; organizar a página Clientes cadastrados em grade responsiva de cartões individuais, lado a lado na horizontal e em novas fileiras verticais conforme a quantidade e a largura disponível, com rolagem/paginação para grandes volumes e busca por nome, e-mail ou MAC. Na grade inicial, cada cartão deve ser compacto e mostrar somente nome ou identificador do cliente, aplicativo e estado da licença, com botão 'Ver opções' para maximizar a quantidade de cartões por fileira. Ao selecionar o botão ou cartão, abrir ficha individual em modal/painel sobre a grade, com ações autorizadas (liberar acesso, renovar, bloquear/desbloquear, editar e histórico) e botão fechar/voltar que preserva busca e posição da grade. Na ficha aberta, incluir um memo compacto com fonte menor porém legível, contendo nome, e-mail, telefone/WhatsApp, identificador interno do cliente, revendedor responsável, data de cadastro e última recuperação quando disponíveis. Identificar campos ausentes sem inventar valores; limitar a visualização de dados pessoais a operadores autorizados e nunca exibir senhas da lista, chaves ou códigos secretos; confirmar titularidade por procedimento autenticado e vincular a nova instalação mediante prova de posse temporária, de uso único. Restringir ao fundador autorizado, exigir confirmação explícita, registrar auditoria e revogar a chave anterior atomicamente. Preservar o cadastro, MAC, plano, vencimento e saldo de créditos; não conceder novo teste, não renovar nem desbloquear inadimplência por essa ação. Bloqueio financeiro e renovação permanecem operações separadas. Testar duplicidade, repetição, concorrência, acesso indevido e recuperação após reinstalação antes de liberar para uso comercial. Status: requisito aprovado, implementação e validação pendentes.

## Responsabilidade individual dos vendedores — regra aprovada
Aplicar a mesma grade compacta de clientes, ficha individual, memo e ações de gerenciamento a todos os níveis: CHEF FUNDADOR, Chef Ultra Master, Ultra Master e Master Revendas. Cada vendedor atende, cobra, ativa, renova, recupera acesso e administra exclusivamente seus próprios clientes, identificados pelo owner_id autenticado no servidor, sem herdar a carteira dos subordinados. O fundador mantém governança global da plataforma e gestão da rede, separadas do atendimento individual; superiores gerenciam seus revendedores, planos e créditos conforme permissões, não os clientes destes. Encaminhar suporte e cobrança ao vendedor responsável; não transferir automaticamente demandas ao fundador. A recuperação manual por vendedor deve exigir titularidade direta e prova de posse; eventual intervenção excepcional do fundador deve ser separada, explícita e auditada, sem se tornar obrigação de atendimento. Esta regra substitui a restrição anterior de recuperação manual exclusivamente pelo fundador para operações de clientes próprios. Revisar todas as rotas, consultas, contatos, histórico, pagamentos, renovação e suporte; testar isolamento entre categorias, inclusive fundador, subordinados e vendedores irmãos. A listagem e bloqueio/desbloqueio já receberam alterações de código (commits 2b9e89e e 15c9f76); testes, demais operações e interface permanecem pendentes. Não publicar sem validação.
 
## Atualização de versões dos aplicativos — requisito aprovado
Implementar como última funcionalidade do escopo atual, após a recuperação de licença do PRO, integração dos demais aplicativos e conclusão de todos os demais requisitos, inclusive fluxos administrativos e de pagamento. Somente depois realizar a validação final integrada e liberar a distribuição comercial. O CHEF FUNDADOR deve controlar versões por aplicativo, com publicação explícita, versão mínima suportada, atualização opcional ou obrigatória, notas de versão e possibilidade de suspender uma publicação incorreta. Restringir publicação ao fundador e registrar auditoria. Aplicativos consultam automaticamente um manifesto HTTPS autenticado quanto à origem, sem bloquear reprodução por falha temporária da consulta; distinguir falha de rede de versão mínima efetivamente confirmada. Verificar identificador de pacote, versionCode crescente, SHA-256 e assinatura esperada do APK antes de encaminhar ao instalador Android; não aceitar downgrade nem substituir a assinatura digital permanente. Distribuir somente APKs aprovados e verificar disponibilidade e integridade antes de anunciar. Exigir confirmação do usuário e permissões normais do Android, sem instalação silenciosa ou contorno de segurança; para distribuição futura pela Play Store, usar o fluxo oficial de atualização aplicável. Preservar MAC, licença, login, listas, favoritos, histórico e configurações em atualizações compatíveis, com testes de migração de dados. Manter identidade visual e comportamento de cada aplicativo. Validar primeiro no PRO, incluindo atualização sobre versão instalada, cancelamento, interrupção de download, hash incorreto, assinatura divergente e indisponibilidade do servidor; replicar somente após aprovação. CRONOSPLAY permanece fora do escopo atual. Não contratar serviços adicionais; orçamento autorizado R$ 0,00.
Status: requisito aprovado pelo fundador; implementação futura, sem alteração nos APKs ou servidor nesta etapa.
