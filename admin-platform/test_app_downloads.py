import hashlib
import unittest
from flask import Flask
from app_downloads import BASE, LEGACY, DEFAULTS, FILES, register, catalog_defaults, download_name

class ApkCatalog(unittest.TestCase):
    def test_public_files_and_ranges(self):
        app = Flask(__name__)
        register(app)
        c = app.test_client()
        for name,(_,digest) in FILES.items():
            url = "/apps/"+name
            with c.get(url) as r:
                self.assertEqual(r.status_code,200)
                self.assertIn(download_name(name),r.headers["Content-Disposition"])
                h = hashlib.sha256()
                for block in r.response:
                    h.update(block)
                self.assertEqual(h.hexdigest(),digest)
            with c.get(url,headers={"Range":"bytes=0-1"}) as r:
                self.assertEqual((r.status_code,r.data),(206,b"PK"))
        for f in ("pkg0-00","other.apk","../firestore_auth.py"):
            self.assertEqual(c.get("/apps/"+f).status_code,404)

    def test_install_page(self):
        app = Flask(__name__)
        register(app)
        c = app.test_client()
        page = c.get("/instalar")
        self.assertEqual(page.status_code,200)
        self.assertIn("frame-ancestors 'none'",page.headers["Content-Security-Policy"])
        html = page.get_data(as_text=True)
        self.assertNotIn('homologacao',html)
        self.assertNotIn('MAC TESTE',html)
        for filename in FILES:
            self.assertIn('href="'+BASE+filename+'"',html)
            self.assertIn('download="'+download_name(filename)+'"',html)
        self.assertIn('href="https://wa.me/5527981023984"',html)
        self.assertIn('href="'+BASE+'IVEPLAY-Instalacao.pdf"',html)
        with c.get("/static/IVEPLAY.pdf") as guide:
            self.assertEqual(guide.status_code,200)
            self.assertTrue(guide.data.startswith(b"%PDF"))
        self.assertNotIn("/admin",html)
        self.assertNotIn("<script",html)

    def test_old_official_links_are_upgraded_in_memory_only(self):
        for name,key in zip(FILES,DEFAULTS):
            prev = dict(DEFAULTS[key],download_url=LEGACY+name+"?v=1.0.1")
            for admin in (True,False):
                row=next(r for r in catalog_defaults([prev],admin) if r["id"]==key)
                self.assertEqual(row["download_url"], BASE+name)
                self.assertNotIn("homologacao",row["release_url"])
                self.assertEqual(row["downloader_code"],prev["downloader_code"])
            self.assertTrue(prev["download_url"].startswith(LEGACY))

    def test_override_and_unpublish(self):
        self.assertEqual(len(catalog_defaults([],False)),4)
        draft = dict(DEFAULTS["original"], published=False)
        self.assertEqual(len(catalog_defaults([draft],False)),3)
        self.assertIn(draft,catalog_defaults([draft],True))
        self.assertEqual(len(catalog_defaults([draft],True)),4)

    def test_published_release_tracks_file_without_changing_saved_record(self):
        builtin = DEFAULTS["premium"]
        self.assertEqual(builtin["downloader_code"],"2621231")
        saved = dict(builtin,version="1.0.3",downloader_code="7654321",gallery=[{"label":"TV"}])
        for admin in (True,False):
            rows = {row["id"]:row for row in catalog_defaults([saved],admin)}
            premium = rows["premium"]
            self.assertEqual(premium["version"],builtin["version"])
            self.assertEqual(premium["release_url"],builtin["download_url"]+"?v="+builtin["version"])
            for field in ("download_url","downloader_code","name","gallery"):
                self.assertEqual(premium[field],saved[field])
        self.assertEqual(saved["version"],"1.0.3")
        self.assertNotIn("release_url",saved)
        self.assertNotIn("release_url",builtin)
        custom = dict(saved,download_url="https://example.com/other.apk")
        self.assertIn(custom,catalog_defaults([custom],False))

    def test_stable_link_and_version_query_have_same_bytes(self):
        app = Flask(__name__)
        register(app)
        c = app.test_client()
        name = "IVEPLAY-Premium.apk"
        version = DEFAULTS["premium"]["version"]
        for suffix in ("","?v="+version,"?v=old"):
            with c.get("/apps/"+name+suffix,headers={"Range":"bytes=0-1"}) as r:
                self.assertEqual((r.status_code,r.data),(206,b"PK"))
                self.assertEqual(r.get_etag()[0],FILES[name][1])
                self.assertIn("IVEPLAY-Premium-"+version+".apk",r.headers["Content-Disposition"])
