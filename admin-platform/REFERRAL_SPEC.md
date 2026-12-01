# Atribuição comercial de aplicativos IVEPLAY

Requisito aprovado pelo proprietário: cada painel CHEF ULTRA MASTER, ULTRA MASTER e MASTER REVENDA terá um código de divulgação exclusivo, com links personalizados para IVEPLAY Original, Pro, Premium e Ultra HD. CRONOSPLAY fica fora.

## Contrato proposto para implementação

- Código público aleatório e único, gerado no servidor; não equivale a senha nem autoriza operações administrativas.
- Link por aplicativo e vendedor, por exemplo /d/{codigo}/{app}. O código identifica o vendedor e o aplicativo é validado pelo servidor.
- O fluxo de instalação Android deve transportar a atribuição até o primeiro registro autenticado por chave do dispositivo. Um link de download de APK comum não preserva automaticamente parâmetros; implementar entrega de configuração de instalação, APK personalizado assinado, ou vinculação explícita por código como fallback. Não apresentar atribuição automática como validada antes do teste de instalação real.
- Registrar a atribuição do vendedor na primeira vinculação válida, em transação, sem sobrescrever MAC já atribuído. Reinstalações com a mesma identidade preservam o vínculo. Transferência excepcional somente por operação administrativa autorizada e auditada, com motivo.
- Mostrar ao vendedor os links, código, clientes atribuídos, ativações e vendas próprias. Respeitar a hierarquia de acesso já definida; nunca expor senhas ou dados bancários aos outros vendedores.
- No portal, identificar o vendedor a partir do registro do MAC e aplicativo, nunca a partir de um identificador arbitrário de recebedor fornecido pelo cliente.
- Cada vendedor poderá configurar sua oferta e conta/chave Pix verificada. Não coletar segredos bancários nem aceitar alterações de recebedor sem autenticação.
- Pagamento automático depende de provedor Pix com suporte ao modelo comercial, confirmação verificável do recebedor, valor, identificador único e estado liquidado; webhook autenticado e idempotente. Sem confirmação, não ativar automaticamente. Não contratar provedor pago sem aprovação.
- Na confirmação, validar saldo de créditos ou plano vigente, registrar pagamento e ativação anual de forma idempotente, sem debitar duas vezes. Definir política para pagamento recebido sem saldo antes de habilitar pagamentos reais.
- Manter compra de créditos e planos entre superiores separada do pagamento final do cliente.

## Testes de aceitação
1. Dois vendedores divulgam o mesmo app; seus clientes são atribuídos separadamente.
2. Abertura do app após instalação real mantém o código ou oferece fallback claro.
3. Um MAC já vinculado não muda de vendedor por novo link.
4. Vendedor não consulta/edita conta de recebimento nem vendas de outro vendedor fora de sua autorização.
5. Confirmação de pagamento duplicada não consome crédito nem renova licença duas vezes.
6. Código inválido, vendedor bloqueado ou sem saldo, valor divergente e recebedor divergente não produzem ativação automática.
7. Aplicativos existentes e CRONOSPLAY permanecem intocados durante a preparação.

Estado: especificação de implementação; ainda não representa integração funcional, pagamento habilitado ou APK personalizado.
