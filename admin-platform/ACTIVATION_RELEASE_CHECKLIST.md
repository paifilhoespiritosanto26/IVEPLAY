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
