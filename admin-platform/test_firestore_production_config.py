import unittest
from firestore_production_config import validate_environment

class ProductionConfigTests(unittest.TestCase):
    def setUp(self):
        self.env = {"IVEPLAY_FIRESTORE_PROJECT": "iveplay-example",
                    "GOOGLE_CLOUD_PROJECT": "iveplay-example",
                    "IVEPLAY_FIRESTORE_DATABASE": "(default)"}

    def test_explicit_config(self):
        self.assertEqual(validate_environment(self.env).project, "iveplay-example")

    def test_reject_invalid_config(self):
        cases = [
            {"FIRESTORE_EMULATOR_HOST": ""},
            {"DATASTORE_EMULATOR_HOST": "localhost:8080"},
            {"IVEPLAY_FIRESTORE_PROJECT": ""},
            {"IVEPLAY_FIRESTORE_PROJECT": "demo-iveplay", "GOOGLE_CLOUD_PROJECT": "demo-iveplay"},
            {"GOOGLE_CLOUD_PROJECT": "other-project"},
            {"GCLOUD_PROJECT": "other-project"},
            {"IVEPLAY_FIRESTORE_DATABASE": ""},
            {"IVEPLAY_FIRESTORE_DATABASE": "other"},
        ]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_environment({**self.env, **changes})

if __name__ == "__main__":
    unittest.main()
