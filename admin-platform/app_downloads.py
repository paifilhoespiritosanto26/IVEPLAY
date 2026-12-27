"""Verified Android releases. Only the four named binaries are public."""
import hashlib
from pathlib import Path
import tempfile
from functools import lru_cache
from flask import abort, send_file, render_template, make_response

BASE = "https://iveplay-painel-homologacao.onrender.com/apps/"
RELEASES = (
    ("original", "Original", "1.0.7", "2af97d6cff36cb7390ee188d1a0028d2b7221674211682687be935b0ae501b16"),
    ("premium", "Premium", "1.0.7", "e4eac4ffc2973b8ee48ecefb0f3e33d645a2b7b742edbed30bb9526d063decba"),
    ("pro", "PRO", "1.0.9", "389047bcea7ac1478594d8554dfdaf4dc2c054a8bb34e3ca8d0458cacf1449bb"),
    ("ultra_hd", "Ultra HD", "1.0.7", "551332e6f76d375141e248ba4a0a59e331268c6fd3921011500bd05c6b614c88"),
)
FILES = {"IVEPLAY-"+name.replace(" ","-")+".apk":(i,digest)
         for i,(_,name,_,digest) in enumerate(RELEASES)}
# Verified against the four stable, unversioned download URLs.
DOWNLOADER = {"original":"3940584", "premium":"2621231", "pro":"5676979", "ultra_hd":"3520933"}
DEFAULTS = {key:dict(id=key,name="IVEPLAY "+name,version=version,
                     download_url=BASE+filename,published=True,downloader_code=DOWNLOADER[key],gallery=[])
            for filename,(key,name,version,_) in zip(FILES,RELEASES)}

def download_name(filename):
    version = RELEASES[FILES[filename][0]][2]
    return filename[:-4]+"-"+version+".apk"

def catalog_defaults(rows, admin):
    # Respect custom hosts, codes and unpublished drafts. The version of a
    # published built-in URL comes from the signed binary served at that URL.
    result = DEFAULTS.copy()
    result.update({item["id"]:item for item in rows})
    visible = []
    for key, item in result.items():
        if not admin and item.get("published") is not True:
            continue
        row = item.copy()
        builtin = DEFAULTS.get(key)
        if (builtin and row.get("published") is True
                and row.get("download_url") == builtin["download_url"]):
            row["version"] = builtin["version"]
            # Keep the saved link stable for editing and existing Downloader codes.
            row["release_url"] = builtin["download_url"]+"?v="+builtin["version"]
        visible.append(row)
    return visible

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
            filename = entry["download_url"].rsplit("/",1)[1]
            editions.append((entry["name"].removeprefix("IVEPLAY "), icon, entry["version"],
                             filename, download_name(filename)))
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
        return send_file(path, as_attachment=True, download_name=download_name(filename),
                         mimetype="application/vnd.android.package-archive",
                         conditional=True, etag=FILES[filename][1], max_age=0)
