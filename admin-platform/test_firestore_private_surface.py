import unittest
from unittest.mock import Mock, patch
from firestore_device_surface import create_private_device_app

class PrivateSurfaceTests(unittest.TestCase):
    def test_disabled_never_builds(self):
        with patch("firestore_private_preflight.private_configuration",side_effect=RuntimeError("disabled")), patch("firestore_device_surface._build_device_app") as build:
            with self.assertRaises(RuntimeError):
                create_private_device_app(Mock())
            build.assert_not_called()

    def test_invalid_database_never_builds(self):
        with patch("firestore_private_preflight.private_configuration",return_value="a"*64), patch("firestore_private_preflight.verify_private_database",side_effect=RuntimeError("invalid")), patch("firestore_device_surface._build_device_app") as build:
            with self.assertRaises(RuntimeError):
                create_private_device_app(Mock())
            build.assert_not_called()

    def test_private_routes_require_enrollment(self):
        db=Mock()
        with patch("firestore_private_preflight.private_configuration",return_value="a"*64), patch("firestore_private_preflight.verify_private_database"):
            http=create_private_device_app(db).test_client()
            self.assertEqual(http.get("/health").json["mode"],"homologation")
            self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":"b"*64}).status_code,403)
            self.assertEqual(http.get("/api/device/id").status_code,403)
            self.assertEqual(http.get("/api/admin/apps").status_code,404)
            self.assertEqual(http.post("/api/login").status_code,404)
            db.collection.assert_not_called()
