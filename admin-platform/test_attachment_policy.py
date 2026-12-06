import unittest
from attachment_policy import validate_metadata, validate_content

class AttachmentPolicyTests(unittest.TestCase):
    def test_allowed_metadata(self):
        for name, mime in [("foto.jpg","image/jpeg"),("captura.png","image/png"),("manual.pdf","application/pdf"),("video.mp4","video/mp4")]:
            self.assertEqual(validate_metadata(name,mime,100)["size"],100)

    def test_reject_invalid_metadata(self):
        for name,mime,size in [("../foto.png","image/png",100),("app.apk","application/octet-stream",100),("foto.png","text/html",100),("foto.png","image/png",0),("foto.png","image/png",5*1024*1024+1),("foto.png","image/png",True),("video.mp4","video/mp4",10*1024*1024+1)]:
            with self.subTest(name=name,size=size):
                with self.assertRaises(ValueError):
                    validate_metadata(name,mime,size)

    def test_disguised_and_truncated_files(self):
        for name,mime in [("foto.jpg","image/jpeg"),("foto.png","image/png"),("arquivo.pdf","application/pdf"),("video.mp4","video/mp4")]:
            for payload in (b"<html>not an attachment</html>", b"", b"abc"):
                with self.subTest(name=name,payload=payload):
                    with self.assertRaises(ValueError):
                        validate_content(name,mime,payload)

    def test_signature_only(self):
        # These fixtures exercise signatures, not complete valid media.
        fixtures = [
            ("foto.jpg","image/jpeg",bytes.fromhex("ffd8ff00ffd9")),
            ("arquivo.pdf","application/pdf",b"%PDF-1.7\n%%EOF"),
            ("video.mp4","video/mp4",bytes.fromhex("000000106674797069736f6d00000000")),
        ]
        for name,mime,payload in fixtures:
            self.assertEqual(validate_content(name,mime,payload)["size"],len(payload))
