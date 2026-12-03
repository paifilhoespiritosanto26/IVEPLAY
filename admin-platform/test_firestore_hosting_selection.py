import os
import unittest
from unittest.mock import Mock, patch
from firestore_hosting_selection import select_app

class HostingSelectionTests(unittest.TestCase):
    def test_disabled_returns_probe(self):
        probe=Mock()
        with patch.dict(os.environ,{},clear=True), patch("firestore_hosting_selection.firestore.Client") as client:
            self.assertIs(select_app(probe),probe)
            client.assert_not_called()

    def test_invalid_config_returns_probe(self):
        probe=Mock()
        with patch.dict(os.environ,{"IVEPLAY_PRIVATE_PILOT_ENABLED":"yes"},clear=True), patch("firestore_hosting_selection.firestore.Client") as client:
            self.assertIs(select_app(probe),probe)
            client.assert_not_called()

    def test_factory_failure_closes_client(self):
        probe=Mock()
        credentials=Mock(project_id="iveplay",service_account_email="iveplay-render@iveplay.iam.gserviceaccount.com")
        with patch.dict(os.environ,{"IVEPLAY_PRIVATE_PILOT_ENABLED":"yes"},clear=True), patch("firestore_private_preflight.private_configuration"), patch("firestore_hosting_selection.service_account.Credentials.from_service_account_file",return_value=credentials), patch("firestore_hosting_selection.firestore.Client") as client, patch("firestore_device_surface.create_private_device_app",side_effect=RuntimeError("invalid")):
            self.assertIs(select_app(probe),probe)
            client.return_value.close.assert_called_once()

    def test_valid_factory_selected(self):
        probe=Mock()
        private=Mock()
        credentials=Mock(project_id="iveplay",service_account_email="iveplay-render@iveplay.iam.gserviceaccount.com")
        with patch.dict(os.environ,{"IVEPLAY_PRIVATE_PILOT_ENABLED":"yes"},clear=True), patch("firestore_private_preflight.private_configuration"), patch("firestore_hosting_selection.service_account.Credentials.from_service_account_file",return_value=credentials), patch("firestore_hosting_selection.firestore.Client") as client, patch("firestore_device_surface.create_private_device_app",return_value=private):
            self.assertIs(select_app(probe),private)
            client.return_value.close.assert_not_called()
