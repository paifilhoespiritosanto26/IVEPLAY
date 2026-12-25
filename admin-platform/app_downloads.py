"""Verified Android releases. Only the four named binaries are public."""
import hashlib
from pathlib import Path
import tempfile
from functools import lru_cache
from flask import abort, send_file

BASE = "https://iveplay-painel-homologacao.onrender.com/apps/"
RELEASES = (
    ("original", "Original", "1.0.3", "344047b3f4736420dfc1b7aeed8086ac8edef23ff35074c5c754c3fda17286be"),
    ("premium", "Premium", "1.0.3", "51876fceac57942c6e0c82e4f34100e15360b933a5c95e28089f19708da9e485"),
    ("pro", "PRO", "1.0.5", "08dc0eea270b27f572ff8a362e15d09810ca72301cbdf65f2888253c01d523d8"),
    ("ultra_hd", "Ultra HD", "1.0.3", "d311177608db6af6d8cc52c2296743f9f7112602130a5186370dc2566d88a2d6"),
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
