# Base aprovada IVEPLAY — 29/11/2026

As três edições foram compiladas com sucesso e aprovadas pelo usuário em teste no celular. Preservar os backups antigos e os novos snapshots abaixo. Para criar um novo aplicativo, partir do snapshot escolhido, alterar applicationId e identidade visual, manter compatibilidade e testar novamente.

| Edição | Commit aprovado | Execução | Artefato |
|---|---|---|---|
| ORIGINAL | 71ac2348fd3bff10a170bcb8ae193816d2a3c342 | 46329948027 | 15337532544 |
| PRO | bd380e17b43228b66fbed942f8117a1518b93d33 | 46316661152 | 15332266427 |
| ULTRA HD | 9ff12d341cb795581c5df7054ebeee0387a2cbd1 | 46329954060 | 15337029135 |

Backups: `iveplay-original-aprovado-compatibilidade-2026-11-29`, `iveplay-pro-aprovado-compatibilidade-2026-11-29`, `iveplay-ultra-hd-aprovado-compatibilidade-2026-11-29`.

## Reutilizar
- MainActivity.kt: conexão compartilhada de catálogo e login, HTTP/HTTPS, redirecionamentos limitados no mesmo host sem downgrade HTTPS, gzip, JsonReader, cache e lotes de catálogo.
- Ordenação de SBT News e categorias adultas ao final, preservando controle parental onde presente.
- Media3/ExoPlayer, diagnóstico sem exposição de credenciais, tela cheia FIT sem cortes.
- Preservar recursos visuais, manifestos, dependências Gradle e workflows dos snapshots completos.
- Usar somente fontes autorizadas; nunca guardar credenciais de clientes no código ou nos logs. Não contornar autenticação, permissões ou restrições do fornecedor.
- Validação: testar duas fontes autorizadas, login, canais, filmes, séries, ordenação, reprodução e instalação. Compatibilidade universal não foi comprovada.

## Distribuição
Release `iveplay-2026-11-29`: manter os três nomes de APK e verificar os assets após publicação. A tag histórica não substitui os commits aprovados acima como referência do código.
