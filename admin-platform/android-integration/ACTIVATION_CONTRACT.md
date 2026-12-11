# Contrato de ativação IVEPLAY — homologação

## Escopo compartilhado
- Aplicativos: original, pro, premium, ultra_hd.
- O servidor emite MAC no formato `02:XX:XX:XX:XX:XX` e vincula o identificador à instalação autenticada.
- O cliente Android nunca fabrica um MAC para substituir a identidade emitida pelo servidor.
- O QR codifica somente o URL HTTPS de checkout autenticado com ticket temporário, não o segredo do dispositivo.
- O ticket é emitido pelo endpoint autenticado `POST /api/device/{id}/activation-ticket`, vinculado à instalação e expira em 300 segundos.
- A emissão exige dispositivo válido, vendedor ativo e oferta habilitada; falhas devem manter o checkout indisponível.
- O servidor decide se a licença está ativa. O QR não autoriza reprodução.

## Estado comprovado em 11/12/2026
- Compilação Android compartilhada aprovada nas execuções GitHub Actions 48899214367 e 48899274997.
- Regressão de encaminhamento seguro de rotas aprovada na execução 48899615874.
- Os testes acima NÃO validam QR escaneado em aparelho, emissão real de ticket no Render, cobrança PIX ou concessão de licença.
- O portal visual `/activation-visual` é demonstração sem cobrança e não deve ser usado como QR operacional.
- A configuração de portal MAC operacional não foi confirmada no Render; não alterar flags ou publicar sem validação isolada.

## Critérios antes de replicar para os quatro APKs
1. Testar registro e persistência de MAC no mesmo aparelho sem reinstalação.
2. Confirmar emissão de ticket autenticado, QR legível e abertura de `/activation-checkout` no navegador.
3. Confirmar ticket expirado, inválido ou reutilizado rejeitado pelo servidor.
4. Confirmar licença ativa/bloqueada/expirada e licença permanente do fundador sem acesso indevido.
5. Validar integração do portal e pagamento em ambiente isolado antes de habilitar no Render.
6. Integrar os quatro aplicativos mantendo IDs de produto e Firebase App Check específicos.

Não publicar APK nem alterar dados reais do Firestore apenas com base em compilação ou testes unitários.
