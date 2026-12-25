# Pedidos de streaming no catálogo Android

O catálogo usa as compilações assinadas de homologação indicadas abaixo. O Original corresponde ao pacote de atualização de IVEPLAY MAC TESTE, com identificador com.ive.play.originalpilot.

| App | Versão | Fonte | GitHub Actions |
|---|---|---|---|
| Original | 1.0.3 | streaming/originalpilot-sigma @ 67cc2cf | 51864920633 |
| PRO | 1.0.5 | streaming/pro-sigma @ a398b8f | 51864891836 |
| Premium | 1.0.3 | streaming/premium-sigma @ c7975f1 | 51864924095 |
| Ultra HD | 1.0.3 | streaming/ultra-sigma @ 8a61a35 | 51864928819 |

## Atendimento

1. Com a licença do aplicativo ativa, toque em **Teste de canais** ou **Criar assinatura** e confirme o pedido. Um toque consulta o estado antes de oferecer um pedido novo.
2. No Chef Fundador, abra **Streaming → Pendentes**. Verifique o aplicativo e o MAC. Confira o pagamento de R$ 25 para o plano mensal. O pedido por si só não movimenta dinheiro.
3. Use **Gerar pelo Sigma**, confira pacote e custo e confirme. A validade começa na emissão. O teste de 4 horas aceita somente pacotes de custo zero. O mês segue o vencimento do fornecedor. Em caso de dúvida após a emissão, consulte o Sigma antes de qualquer ação e não repita o pedido.
4. O app consulta um pedido pendente a cada 30 segundos por até 5 minutos com a tela aberta. Toque de novo no mesmo botão para consultar depois. Confirme a abertura da lista. Confira o aviso de substituição se já tiver uma lista salva.

## Limites e verificação

A emissão Sigma é exclusiva do fundador. O fluxo atende aparelhos diretos do fundador e instalações do catálogo sem revendedor. A licença comercial exige a associação existente entre o fundador do painel e o comercial. Um aparelho vinculado a outro vendedor não é redirecionado. O link individual do painel continua disponível para atendimento manual.

O app usa a prova de instalação já registrada. A entrega cifrada usa a chave pública do aparelho. O servidor só devolve o conteúdo cifrado para a instalação autorizada até o vencimento. Desinstalar ou apagar os dados pode remover a chave local. Em caso de perda da chave, conferir o cadastro no Sigma antes de tratar manualmente.

O app consulta o painel. A resposta de criação do Sigma fornece a validade inicial. Não há sincronização posterior por webhook de cancelamentos, alterações ou renovações realizadas diretamente no fornecedor.

Para validar sem emitir acessos reais, execute os testes de test_stream_mobile, test_sigma_fsplay e test_streaming_center com o emulador do Firestore. No aparelho de teste, confirme primeiro o registro do pedido, verifique se o custo exibido é zero e valide o ingresso, a reprodução e o vencimento. A validação real do plano mensal exige um pagamento confirmado.
