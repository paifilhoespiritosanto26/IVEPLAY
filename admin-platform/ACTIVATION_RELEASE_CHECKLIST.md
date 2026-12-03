# Checklist de liberação — ativação IVEPLAY

Estado: preparação, sem autorização de produção neste documento.

## Evidências já disponíveis
- Os pilotos ORIGINAL, PRO, PREMIUM e ULTRA HD passaram por compilação e testes unitários da política de licença.
- O APK de distribuição não tem URL de ativação configurada por padrão.
- A API Firestore atual é deliberadamente restrita ao emulador.
- O conector Render não retornou serviços no workspace consultado. O blueprint legado utiliza plano starter e SQLite; não aplicar automaticamente.

## Portões de liberação
1. Identificar projeto de homologação autorizado e orçamento disponível. Não criar plano pago ou usar dados reais sem autorização.
2. Auditar regras IAM, credenciais de serviço, isolamento entre revendas, limites de uso e tratamento de erros. Não expor emulador à Internet.
3. Definir endpoint HTTPS de homologação com configuração explícita; revisar separadamente rotas de dispositivos e administrativas, excluindo operações financeiras simuladas.
4. Validar registro de dispositivo, identidade MAC persistente, QR/portal, teste de três dias, ativação anual, bloqueio, vencimento, falha de rede e recuperação. Usar exclusivamente contas e listas de teste autorizadas.
5. Verificar retomada de sessão e navegação nos quatro aplicativos, em celular, Android TV e TV Box. Nenhuma lista deve ser carregada sem licença verificada.
6. Gerar APK piloto com endpoint de homologação, assinatura e checksum identificados. Não substituir APK estável.
7. Aprovação funcional pelo fundador antes da publicação final. Migração real e pagamentos exigem validação e autorização próprias.

CRONOSPLAY permanece fora do escopo. A central Foguetinho usa guia local; IA externa não contratada.
