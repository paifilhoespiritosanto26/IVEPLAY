"""Publish only the public installer, signed APKs and the activation UI."""
from pathlib import Path
from shutil import copyfile
import sys

from flask import Flask
from app_downloads import FILES, register, verified_file

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "public-catalog"
API = "https://iveplay-painel-homologacao.onrender.com"


def dest(relative):
    path = OUT / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def main():
    if OUT.exists():
        raise RuntimeError("Build into a clean directory")
    app = Flask(__name__)
    register(app)
    resp = app.test_client().get("/instalar")
    if resp.status_code != 200:
        sys.exit("Catalog rendering failed")
    page = resp.get_data(as_text=True)
    assert "MAC TESTE" not in page and "homologacao" not in page
    dest("index.html").write_text(page)
    dest("instalar/index.html").write_text(page)
    for name in FILES:
        cache, apk = verified_file(name)
        copyfile(apk, dest("apps/" + name))
    for path in ("ive-install.css", "IVEPLAY.pdf", "catalog/ive.webp",
                 "catalog/pro.webp", "catalog/premium.webp", "catalog/ultra.webp"):
        copyfile(ROOT / "static" / path, dest("static/" + path))
    for src, name in [("logos/ativacao.png","logo.png"),
                      ("backgrounds/ativacao_fundo.png","background.png")]:
        copyfile(ROOT / "static" / src, dest("commercial-activation/assets/" + name))
    html = (ROOT / "static/commercial-activation.html").read_text()
    policy = ("default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
              "img-src 'self' data:; connect-src " + API + "; base-uri 'none'; form-action 'none'")
    assert "<head>" in html
    html = html.replace("<head>", '<head><meta name="referrer" content="no-referrer">'
             '<meta http-equiv="Content-Security-Policy" content="' + policy + '">', 1)
    dest("ativar/index.html").write_text(html)
    js = (ROOT / "static/commercial-activation.js").read_text()
    assert js.count('fetch("/api/commercial/mac/') == 1
    js = js.replace('fetch("/api/commercial/mac/', 'fetch("' + API + '/api/commercial/mac/')
    js = js.replace('(async () => {','(async () => {\n  if (window.self !== window.top) return;',1)
    dest("commercial-activation.js").write_text(js)


if __name__ == "__main__":
    main()
