"""Verified Android releases. Only the four named binaries are public."""
import hashlib
from pathlib import Path
import tempfile
from functools import lru_cache
from flask import abort, send_file, render_template, make_response

BASE = "https://iveplay-painel-homologacao.onrender.com/apps/"
RELEASES = (
    ("original", "Original", "1.0.6", "0f0081cdc609bcaf85b55f3ae2482510b55ac87aaf84d4beaf203401c8b019b4"),
    ("premium", "Premium", "1.0.6", "9699657e994201c8d3205fcdf498aa2d69b8e0b033b2e801430f18a6d2551f65"),
    ("pro", "PRO", "1.0.8", "78d017081167e4bcb3c838e4b8452137195b52ed4dfc6f20b7ae1edd529da634"),
    ("ultra_hd", "Ultra HD", "1.0.6", "a8bfc9193ddfcf106977c5345affe63776f26bc33b574965dcbdc0c2c407b816"),
)
FILES = {"IVEPLAY-"+name.replace(" ","-")+".apk":(i,digest)
         for i,(_,name,_,digest) in enumerate(RELEASES)}
DEFAULTS = {key:dict(id=key,name="IVEPLAY "+name,version=version,
                     download_url=BASE+filename,published=True,downloader_code="",gallery=[])
            for filename,(key,name,version,_) in zip(FILES,RELEASES)}

def catalog_defaults(rows, admin):
    # A saved founder record, including an unpublished draft, always takes priority.
    result = DEFAULTS.copy()
    result.update({item["id"]:item for item in rows})
    return [item.copy() for item in result.values() if admin or item.get("published") is True]

@lru_cache(maxsize=4)
def verified_file(filename):
    index, expected = FILES[filename]
    folder = Path(__file__).resolve().parent / "catalog_apks"
    digest = hashlib.sha256()
    # Read bounded chunks and never serve a partial or mismatched release.
    cache = tempfile.TemporaryDirectory(prefix="iveplay-release-")
    path = Path(cache.name)/filename
    with path.open("wb") as out:
        for part in range(1 if index == 3 else 2):
            with (folder / f"pkg{index}-{part:02d}").open("rb") as stream:
                while data := stream.read(131072):
                    digest.update(data)
                    out.write(data)
    if digest.hexdigest() != expected:
        cache.cleanup()
        raise ValueError("APK checksum mismatch")
    return cache, path

def register(app):
    app.config["IVEPLAY_CATALOG_RELEASES"] = True

    @app.get("/instalar")
    def install_android():
        # Only the same four public, signed releases. Never expose admin catalog records.
        icons = {"original":"ive", "pro":"pro", "premium":"premium", "ultra_hd":"ultra"}
        editions = []
        for key, icon in icons.items():
            entry = DEFAULTS[key]
            editions.append((entry["name"].removeprefix("IVEPLAY "), icon, entry["version"],
                             entry["download_url"].rsplit("/",1)[1]))
        response = make_response(render_template("install.html",editions=editions))
        response.headers["Cache-Control"] = "no-cache"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; img-src 'self'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'none'")
        return response

    @app.get("/apps/<filename>")
    def android_release(filename):
        if filename not in FILES:
            abort(404)
        try:
            cache, path = verified_file(filename)
        except (ValueError,OSError):
            abort(503)
        return send_file(path, as_attachment=True, download_name=filename,
                         mimetype="application/vnd.android.package-archive",
                         conditional=True, etag=FILES[filename][1], max_age=0)
