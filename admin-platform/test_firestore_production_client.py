"""Offline production credential preflight; no actual credentials or cloud calls."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from firestore_production_client import build_production_client

class ProductionClientTests(unittest.TestCase):
    def setUp(self):
        self.env={"IVEPLAY_FIRESTORE_PROJECT":"iveplay-example","GOOGLE_CLOUD_PROJECT":"iveplay-example","IVEPLAY_FIRESTORE_DATABASE":"(default)"}
        self.credentials=SimpleNamespace(project_id="iveplay-example")
        self.loader=Mock(return_value=(self.credentials,"iveplay-example"))
        self.factory=Mock()
    def build(self,env=None):
        return build_production_client(self.env if env is None else env,credentials_loader=self.loader,client_factory=self.factory)
    def test_explicit_project_and_minimal_scope(self):
        self.assertIs(self.build(),self.factory.return_value)
        self.loader.assert_called_once_with(scopes=["https://www.googleapis.com/auth/datastore"])
        self.factory.assert_called_once_with(project="iveplay-example",database="(default)",credentials=self.credentials)
    def test_invalid_environment_fails_before_credentials(self):
        with self.assertRaises(ValueError):
            self.build({**self.env,"FIRESTORE_EMULATOR_HOST":"localhost:8080"})
        self.loader.assert_not_called()
        self.factory.assert_not_called()
    def test_wrong_or_missing_credentials_never_construct_client(self):
        for pair in ((None,"iveplay-example"),(self.credentials,None),(self.credentials,"other-project"),(SimpleNamespace(project_id="other-project"),"iveplay-example")):
            with self.subTest(pair=pair):
                self.loader.return_value=pair
                with self.assertRaises(ValueError):
                    self.build()
                self.factory.assert_not_called()
    def test_credential_discovery_failure_never_constructs_client(self):
        self.loader.side_effect=RuntimeError("credential discovery failed")
        with self.assertRaises(RuntimeError):
            self.build()
        self.factory.assert_not_called()
