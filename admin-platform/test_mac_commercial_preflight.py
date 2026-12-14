import unittest
from unittest.mock import Mock
from mac_commercial_preflight import verify_commercial_configuration


class CommercialBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            "IVEPLAY_COMMERCIAL_MAC_ENABLED":"yes",
            "IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT":"iveplay",
            "IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE":"commercial",
            "IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT":"production",
        }
        self.client = Mock(project="iveplay")
        self.client._database_string = "projects/iveplay/databases/commercial"
        self.marker = Mock()
        self.marker.to_dict.return_value = {
            "purpose":"iveplay-commercial","project":"iveplay",
            "database":"commercial","synthetic_data_only":False,
        }
        self.synthetic = Mock(exists=False)
        def document(name):
            result = Mock()
            result.get.return_value = self.marker if name == "commercial_guard" else self.synthetic
            return result
        self.client.collection.return_value.document.side_effect = document

    def test_explicit_commercial_database(self):
        self.assertEqual(verify_commercial_configuration(self.env,self.client),
                         ("iveplay","commercial"))

    def test_disabled_sandbox_emulator_and_default_database_rejected(self):
        for field, value in (
            ("IVEPLAY_COMMERCIAL_MAC_ENABLED","no"),
            ("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT","sandbox"),
            ("FIRESTORE_EMULATOR_HOST","localhost:8080"),
            ("IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE","(default)"),
        ):
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                verify_commercial_configuration(dict(self.env,**{field:value}),self.client)
        self.client.collection.assert_not_called()

    def test_nonproduction_provider_values_rejected_without_database_access(self):
        for value in ("sandbox", "homologation", "", "PRODUCTION", "production "):
            with self.subTest(environment=value), self.assertRaises(RuntimeError):
                verify_commercial_configuration(
                    dict(self.env, IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT=value),
                    self.client)
        self.client.collection.assert_not_called()

    def test_separate_free_project_default_database(self):
        env = dict(self.env, IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT="iveplay-fbbac",
                   IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE="(default)")
        self.client.project = "iveplay-fbbac"
        self.client._database_string = "projects/iveplay-fbbac/databases/(default)"
        self.marker.to_dict.return_value.update(project="iveplay-fbbac",database="(default)")
        self.assertEqual(verify_commercial_configuration(env,self.client),
                         ("iveplay-fbbac","(default)"))
        self.synthetic.exists = True
        with self.assertRaises(RuntimeError):
            verify_commercial_configuration(env,self.client)

    def test_client_mismatch_rejected_before_reads(self):
        self.client._database_string = "projects/iveplay/databases/(default)"
        with self.assertRaises(RuntimeError):
            verify_commercial_configuration(self.env,self.client)
        self.client.collection.assert_not_called()

    def test_missing_or_synthetic_marker_rejected(self):
        marker = self.marker.to_dict.return_value
        for value in (None,dict(marker,synthetic_data_only=True)):
            self.marker.to_dict.return_value = value
            with self.assertRaises(RuntimeError):
                verify_commercial_configuration(self.env,self.client)

    def test_homologation_marker_rejected_even_with_commercial_marker(self):
        self.synthetic.exists = True
        with self.assertRaises(RuntimeError):
            verify_commercial_configuration(self.env,self.client)
