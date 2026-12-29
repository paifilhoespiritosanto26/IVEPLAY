"""Verified Android releases. Only the four named binaries are public."""
import hashlib
from pathlib import Path
import tempfile
from functools import lru_cache
from flask import abort, send_file, render_template, make_response

LEGACY = "https://iveplay-painel-homologacao.onrender.com/apps/"
BASE = "https://github.com/paifilhoespiritosanto26/IVEPLAY/releases/download/iveplay-android/"
RELEASES = (
    ("original", "Original", "1.0.9", "4939158d52333082b53e40e9c5c79ced827601868583f599c117d98b54c0351b"),
    ("premium", "Premium", "1.0.9", "eec413e3b3398b7be1cc8a94816b9d721dde4c30f0c91c8927c9af282967ee95"),
    ("pro", "PRO", "1.0.11", "3d485a7553c375e2a1954fea62ae63038b47145cd2c7fc335ef7d259f769cabf"),
    ("ultra_hd", "Ultra HD", "1.0.9", "c10a2f80151ec8fd7c3f349654fccb10c9c65380486855bb0c4313eed5f04b87"),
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
        # Only the previous official path for this edition is an alias.
        # Never replace the operator's custom URL or publish a hidden entry.
        if builtin and row.get("published") is True:
            old_url = LEGACY + builtin["download_url"].rsplit("/",1)[1]
            if (row.get("download_url") or "").split("?",1)[0] == old_url:
                row["download_url"] = builtin["download_url"]
            if row.get("name","").strip().upper() == "IVEPLAY MAC TESTE":
                row["name"] = builtin["name"]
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
        response = make_response(render_template("install.html",editions=editions,download_base=BASE))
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
