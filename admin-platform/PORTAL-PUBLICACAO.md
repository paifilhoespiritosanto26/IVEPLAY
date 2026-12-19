# Como abrir ou pausar as vendas do IVEPLAY

Use este controle somente depois de instalar a versão que contém portal_release.py. O diagnóstico de leitura do PREMIUM pode ser publicado separadamente e não inclui esse controle.

No Render, abra o serviço do portal, entre em **Environment** e altere apenas a variável `IVEPLAY_PORTAL_MODE`. Salve com a opção de publicar as alterações. Verifique antes se o commit que será publicado é o que passou pelos testes e se não há outras mudanças pendentes. O modo entra em vigor quando a nova instância fica ativa.

| Valor | Efeito após a publicação |
| --- | --- |
| `paused` | Pausa novos pedidos e novas reservas PIX. Permite consultar pedidos em andamento. |
| `premium` | Limita novas vendas ao PREMIUM de teste, ao vendedor configurado e ao plano de R$ 5 por 3 meses (90 dias). |
| `public` | Oferece 3, 6 e 12 meses por R$ 5, R$ 10 e R$ 20 para ORIGINAL, PRO, PREMIUM e ULTRA HD elegíveis. |

A ausência da variável ou um valor desconhecido pausa novas vendas. A pausa abrange os quatro aplicativos. Uma reserva já iniciada pode terminar. Mantenha o recebimento de confirmações e a conciliação ativos.

## Preparação única

- Confirme a instalação, o MAC, o novo vendedor e o cliente Asaas. Resolva bloqueios e a revisão da recuperação antes de vender. O modo do portal não cria cadastros nem concede licenças.
- No piloto, confira os valores internos de IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID, IVEPLAY_PREMIUM_RECOVERY_MAC e IVEPLAY_PREMIUM_NEW_FOUNDER_ID. Nunca coloque a chave privada do aparelho nesse controle.
- Valide em separado a conexão comercial, as permissões PIX, o webhook, a conciliação e a liberação automática. A troca de modo não liga os serviços financeiros. O piloto pode gerar cobrança real se PIX estiver habilitado.
- Antes de abrir ao público, confirme o pagamento autorizado de R$ 5, a licença por 90 dias no próprio PREMIUM, uma única venda na carteira e a ausência de duplicação após nova consulta. Confira os quatro aplicativos, o suporte correto e a recuperação de pedido interrompido. Desative o diagnóstico temporário.
- Verifique também os demais canais de venda. O controle cobre apenas o checkout comercial MAC, sem mudar o portal de revendas.

## Conferência

Abra o portal pelo aplicativo com um link novo. No piloto, confirme que só o aparelho autorizado vê o plano de 3 meses. Em público, confira os três valores. Para suspender novas vendas, volte a `paused`, aguarde a publicação e confirme a pausa com um novo acesso. Um pedido já reservado deve permitir consulta sem criar outro PIX.
