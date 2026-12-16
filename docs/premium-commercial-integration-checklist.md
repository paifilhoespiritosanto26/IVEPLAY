# IVEPLAY PREMIUM — integração comercial experimental

Base preservada: `iveplay-premium`. Referências verificadas: `iveplay-premium-ativacao-piloto` e `fix/pro-browser-return-license-20261215`.

## Diferenças comprovadas

- A base PREMIUM não contém o controle de licença na MainActivity nem as dependências do cliente de ativação no Gradle.
- O piloto PREMIUM contém IveLicenseClient, IveActivationController, IveActivationPanel e IveLicensePolicy, mas seu onResume retorna sem atualizar o controlador de ativação.
- O PRO contém refreshAfterPortalReturn() no controlador e o chama em onResume; seu cliente distingue checkoutOrigin da API de dispositivo.
- Não foi encontrado botão de suporte WhatsApp na MainActivity das bases PREMIUM examinadas. Identificar a tela e o destino autorizado antes de alterar links.

## Critérios de aceitação para integração

1. Não substituir os métodos de reprodução, catálogo ou player da base PREMIUM funcional.
2. Usar identidade do dispositivo fornecida/validada pelo servidor, sem inventar MAC local; vincular licença ao mesmo identificador.
3. Exibir endereço/QR apenas de ticket comercial válido para o dispositivo e produto premium; não reutilizar ticket vencido.
4. Após retorno do navegador, consultar status confirmado pelo servidor; não ativar por mera abertura do checkout ou retorno do navegador.
5. Distinguir API autenticada e origem HTTPS do checkout; falhas HTTP devem manter o acesso bloqueado, sem perder dados salvos.
6. Corrigir suporte WhatsApp somente com destino oficial confirmado, verificando disponibilidade do aplicativo e fallback seguro.
7. Compilar e testar em branch experimental; sem deploy, cobranças reais ou alteração dos APKs aprovados.

Este arquivo documenta o diagnóstico e os critérios; **não implementa nem valida ainda as correções**.
