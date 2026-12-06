"""Public informational pages, separate from the private administrative panel."""
from flask import Response
from html import escape

CONTACT = "paifilhoespiritosanto26@gmail.com"

PAGES = {
    "/iveplay-info": ("IVEPLAY — CHEF FUNDADOR", """
<p>O CHEF FUNDADOR é o painel administrativo da plataforma IVEPLAY. A integração CHEF NA TOCA é destinada ao armazenamento de arquivos administrativos e cópias de segurança autorizadas pelo Fundador.</p>
<p>A integração solicita acesso limitado aos arquivos criados ou selecionados para uso com o aplicativo no Google Drive. Não é necessário conceder acesso a todos os arquivos pessoais.</p>
<p>O serviço está em homologação. A autorização do Google Drive não inicia automaticamente a realização de backups nesta versão.</p>
"""),
    "/privacy": ("Política de Privacidade — integração Google Drive", """
<p>Esta política descreve especificamente a integração Google Drive do IVEPLAY — CHEF FUNDADOR, atualmente em homologação.</p>
<h2>Dados e finalidade</h2><p>O serviço utiliza a autorização OAuth do Google para acessar arquivos permitidos pelo escopo drive.file. Os dados e arquivos autorizados destinam-se ao armazenamento e à recuperação de arquivos administrativos do Fundador. Não solicitamos acesso ao Gmail ou ao conjunto completo de arquivos do Drive.</p>
<h2>Armazenamento e segurança</h2><p>O token de renovação é armazenado de forma criptografada no Firestore; a chave de criptografia é configurada no ambiente do servidor Render. O acesso às operações de autorização é restrito à conta do Fundador. A comunicação utiliza HTTPS.</p>
<h2>Compartilhamento e retenção</h2><p>Google e Render fornecem a infraestrutura necessária à integração. O uso pretendido não inclui venda de dados do Google, publicidade ou treinamento de modelos de inteligência artificial. O token é mantido enquanto necessário à integração. Solicitações de exclusão da credencial armazenada e de arquivos gerados podem ser encaminhadas ao contato abaixo; a exclusão automática ainda não está disponível.</p>
<h2>Controle de acesso</h2><p>O Fundador pode revogar a autorização em <a href="https://myaccount.google.com/connections">Conexões da Conta Google</a>. A revogação interrompe futuras operações autorizadas, mas não exclui automaticamente arquivos já criados ou registros armazenados.</p>
<h2>Contato</h2><p>Para dúvidas, solicitações de acesso ou exclusão de dados, utilize o contato informado nesta página.</p>
"""),
    "/terms": ("Termos de Serviço — integração Google Drive", """
<p>A integração CHEF NA TOCA é um recurso administrativo em homologação destinado exclusivamente ao Fundador do IVEPLAY.</p>
<p>O uso exige uma conta autorizada do painel e consentimento do titular da conta Google. Utilize somente arquivos e conteúdos que tenha direito de armazenar e administrar.</p>
<p>A autorização pode ser revogada nas configurações da Conta Google. A disponibilidade depende dos serviços de infraestrutura utilizados, das permissões concedidas e dos limites de armazenamento aplicáveis.</p>
<p>Nesta versão, a realização automática de backups e a recuperação de arquivos ainda dependem de implementação e validação. A autorização por si só não garante que uma cópia de segurança tenha sido criada.</p>
<p>Para dúvidas ou solicitações de suporte, utilize o contato informado abaixo.</p>
"""),
}

def register_drive_public_info(app):
    def info(path):
        title, body = PAGES[path]
        page = ('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width, initial-scale=1">'
                '<title>' + escape(title) + '</title></head><body><main><h1>' + escape(title)
                + '</h1>' + body + '<p>Contato: <a href="mailto:' + CONTACT + '">' + CONTACT
                + '</a></p><nav><a href="/iveplay-info">Início</a> · <a href="/privacy">Privacidade</a> · '
                '<a href="/terms">Termos</a></nav></main></body></html>')
        response = Response(page, mimetype="text/html")
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        return response
    for index, path in enumerate(PAGES):
        app.add_url_rule(path, "drive_public_info_" + str(index), lambda path=path: info(path), methods=["GET"])
