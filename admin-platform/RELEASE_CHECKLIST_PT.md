# Checklist de liberação dos painéis IVEPLAY

Estado: piloto Firestore; não autorizado para produção. Não remover a proteção do emulador para simular uma entrega.

## Escopo
- CHEF FUNDADOR, CHEF ULTRA MASTER, ULTRA MASTER, MASTER REVENDA.
- Aplicativos original, pro, ultra_hd, premium. CRONOSPLAY fora do escopo.

## Critérios obrigatórios antes da entrega
- [ ] Validar todas as permissões e hierarquia com contas de teste dos quatro níveis.
- [ ] Configurar verificação de e-mail e recuperação de senha, sem exposição de códigos nem enumeração de contas.
- [ ] Implementar e testar segundo fator, recuperação e revogação.
- [ ] Validar interface em navegador, celular e navegação por teclado; corrigir falhas.
- [ ] Configurar índices Firestore, identidade de serviço de privilégio mínimo e segredos fora do repositório.
- [ ] Configurar backups, restauração testada, observabilidade, limites de requisição e proteção de dados.
- [ ] Validar avisos, manutenção, versões, lixeira e histórico conforme escopo aprovado; não confundir configuração com aplicação efetiva.
- [ ] Validar fluxo PIX de cada revendedor. Chave PIX não confirma pagamento; manter confirmação bancária desativada enquanto não houver integração verificada.
- [ ] Verificar hospedagem, HTTPS, custos e autorização do proprietário antes de criar recursos pagos.
- [ ] Testar integração de licenciamento e ativação nos quatro aplicativos; preservar identidade e funções existentes.
- [ ] Registrar evidências de testes e aprovação do proprietário antes da publicação.

## Evidências já observadas
- Testes de alteração de senha e rotação de sessões, histórico individual, suporte e transferência de licença aprovados no emulador.
- Execuções GitHub Actions: 46784239478, 46784519971, 46784867992, 46785007751.
- Teste de comprovantes ainda não confirmado nesta revisão.
- Render: consulta do workspace retornou lista vazia; produção não verificada.

Percentuais subjetivos não substituem os critérios de liberação. Sem aprovação, não tem conclusão.
