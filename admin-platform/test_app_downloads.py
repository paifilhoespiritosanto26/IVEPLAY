import hashlib
import unittest
from flask import Flask
from app_downloads import DEFAULTS, FILES, register, catalog_defaults

class ApkCatalog(unittest.TestCase):
    def test_public_files_and_ranges(self):
        app = Flask(__name__)
        register(app)
        c = app.test_client()
        for name,(_,digest) in FILES.items():
            url = "/apps/"+name
            with c.get(url) as r:
                self.assertEqual(r.status_code,200)
                self.assertIn(name,r.headers["Content-Disposition"])
                h = hashlib.sha256()
                for block in r.response:
                    h.update(block)
                self.assertEqual(h.hexdigest(),digest)
            with c.get(url,headers={"Range":"bytes=0-1"}) as r:
                self.assertEqual((r.status_code,r.data),(206,b"PK"))
        for f in ("pkg0-00","other.apk","../firestore_auth.py"):
            self.assertEqual(c.get("/apps/"+f).status_code,404)

    def test_override_and_unpublish(self):
        self.assertEqual(len(catalog_defaults([],False)),4)
        draft = dict(DEFAULTS["original"], published=False)
        self.assertEqual(len(catalog_defaults([draft],False)),3)
        self.assertIn(draft,catalog_defaults([draft],True))
        self.assertEqual(len(catalog_defaults([draft],True)),4)
