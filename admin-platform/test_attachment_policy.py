import unittest
from attachment_policy import validate_metadata

class AttachmentPolicyTests(unittest.TestCase):
    def test_allowed_metadata(self):
        for name, mime in [("foto.jpg","image/jpeg"),("captura.png","image/png"),("manual.pdf","application/pdf"),("video.mp4","video/mp4")]:
            self.assertEqual(validate_metadata(name,mime,100)["size"],100)

    def test_reject_invalid_metadata(self):
        for name,mime,size in [("../foto.png","image/png",100),("app.apk","application/octet-stream",100),("foto.png","text/html",100),("foto.png","image/png",0),("foto.png","image/png",5*1024*1024+1),("foto.png","image/png",True),("video.mp4","video/mp4",10*1024*1024+1)]:
            with self.subTest(name=name,size=size):
                with self.assertRaises(ValueError):
                    validate_metadata(name,mime,size)
