# Diagnóstico Android / Firebase — IVEPLAY PRO

Data: 2026-12-12. Escopo: inspeção sem alterar produção.

## Evidências verificadas

- `app/build.gradle.kts` define `namespace` e `applicationId` como `com.ive.play`. **Não há evidência suficiente de que esse seja o ID do APK IVEPLAY PRO instalado**.
- O projeto Android consultado não declara configuração de assinatura de release no arquivo `app/build.gradle.kts`.
- O workflow `.github/workflows/founder-apk.yml` compila o **painel Fundador** em modo debug; não é a compilação do IVEPLAY PRO.
- Na captura do Google Cloud fornecida pelo proprietário, a chave Android está configurada para "Apps Android", mas a tabela de pacotes e SHA-1 aparece vazia.
- Não há confirmação de SHA-1 de assinatura do IVEPLAY PRO nem de que essa chave seja usada pelo aplicativo PRO.

## Próximas verificações sem risco

1. Identificar o módulo e o `applicationId` exatos da variante IVEPLAY PRO, separando-o do app base e do painel Fundador.
2. Identificar o APK de homologação correspondente e extrair o certificado SHA-1 **do APK efetivamente assinado** usando `apksigner verify --print-certs` ou `keytool` no keystore correto. Nunca publicar keystore, senhas ou chaves privadas.
3. Confirmar qual chave de API e quais APIs o APK usa; não presumir que a chave Android do Firebase seja a causa da falha.
4. Comparar pacote + SHA-1 com os registros Firebase/Google Cloud antes de qualquer alteração de restrição.
5. Compilar e testar em ambiente isolado; só então propor mudança de produção, com reversão definida.

## Proteções

- Não alterar restrições de chave, credenciais, PIX, carteiras, notificações ou configuração do Render sem evidência específica.
- Não declarar APK pronto antes de artefato verificável e teste de assinatura.
- A tela piscando no navegador móvel do Google Cloud não comprova erro no aplicativo Android.
