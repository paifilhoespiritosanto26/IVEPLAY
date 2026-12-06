import unittest
from flask import Flask
from drive_public_info import register_drive_public_info

class DrivePublicInfoTests(unittest.TestCase):
    def test_public_pages(self):
        app = Flask(__name__)
        register_drive_public_info(app)
        client = app.test_client()
        for path in ("/iveplay-info", "/privacy", "/terms"):
            with self.subTest(path=path):
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn("text/html", response.content_type)
                self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
                self.assertIn(b'/privacy', response.data)
                self.assertIn(b'/terms', response.data)
                self.assertEqual(client.post(path).status_code, 405)
        self.assertIn(b'drive.file', client.get("/privacy").data)
