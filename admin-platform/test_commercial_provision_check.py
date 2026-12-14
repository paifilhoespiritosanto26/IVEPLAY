import os
import unittest
from unittest.mock import Mock,patch
from commercial_provision_check import check_provisioning,COLLECTIONS,FLAGS

class ProvisionCheckTests(unittest.TestCase):
    def test_disabled_never_connects(self):
        with patch.dict(os.environ,{},clear=True),patch("commercial_provision_check.create_commercial_client") as factory:
            self.assertEqual(check_provisioning(),{"status":"disabled"})
            factory.assert_not_called()

    def test_bounded_reads_and_missing_flags(self):
        client=Mock()
        query=client.collection.return_value.limit.return_value
        query.stream.return_value=[Mock()]
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_PROVISION_CHECK_ENABLED":"yes"},clear=True),patch("commercial_provision_check.create_commercial_client",return_value=client),patch("commercial_provision_check.verify_commercial_configuration"):
            result=check_provisioning()
        self.assertEqual(result["collections"],dict.fromkeys(COLLECTIONS,True))
        self.assertIn("IVEPLAY_COMMERCIAL_ASAAS_WRITE_KEY",result["missing_configuration"])
        self.assertEqual(query.stream.call_count,len(COLLECTIONS))
        query.stream.assert_called_with(timeout=5,retry=None)
        client.collection.return_value.limit.assert_called_with(1)
        client.close.assert_called_once()

    def test_empty_collections_and_configured_flags(self):
        client=Mock()
        client.collection.return_value.limit.return_value.stream.return_value=[]
        env=dict.fromkeys(FLAGS,"yes")
        env.update(IVEPLAY_COMMERCIAL_PROVISION_CHECK_ENABLED="yes",
            IVEPLAY_COMMERCIAL_MAC_ENABLED="yes",IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT="production",
            IVEPLAY_COMMERCIAL_ASAAS_READ_KEY="$aact_prod_example_read",
            IVEPLAY_COMMERCIAL_ASAAS_WRITE_KEY="$aact_prod_example_write",
            IVEPLAY_COMMERCIAL_ASAAS_WEBHOOK_TOKEN="x"*40)
        with patch.dict(os.environ,env,clear=True),patch("commercial_provision_check.create_commercial_client",return_value=client),patch("commercial_provision_check.verify_commercial_configuration"):
            result=check_provisioning()
        self.assertEqual(result["collections"],dict.fromkeys(COLLECTIONS,False))
        self.assertEqual(result["missing_configuration"],[])

    def test_failed_guard_never_reads_collections(self):
        client=Mock()
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_PROVISION_CHECK_ENABLED":"yes"},clear=True),patch("commercial_provision_check.create_commercial_client",return_value=client),patch("commercial_provision_check.verify_commercial_configuration",side_effect=RuntimeError("private")):
            self.assertEqual(check_provisioning(),{"status":"failed"})
        client.collection.assert_not_called()
        client.close.assert_called_once()

    def test_existing_connection_probe_switch_enables_diagnostic(self):
        client=Mock()
        client.collection.return_value.limit.return_value.stream.return_value=[]
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_CONNECTION_CHECK_ENABLED":"yes"},clear=True),patch("commercial_provision_check.create_commercial_client",return_value=client),patch("commercial_provision_check.verify_commercial_configuration"):
            self.assertEqual(check_provisioning()["status"],"checked")
        client.close.assert_called_once()

    def test_verified_connection_diagnostic_does_not_enable_mutations(self):
        client=Mock()
        client.project="iveplay-fbbac"
        client._database_string="projects/iveplay-fbbac/databases/(default)"
        system=Mock()
        marker=Mock()
        marker.to_dict.return_value={"purpose":"iveplay-commercial","project":"iveplay-fbbac","database":"(default)","synthetic_data_only":False}
        synthetic=Mock()
        synthetic.exists=False
        system.document.side_effect=lambda key: {"commercial_guard":Mock(**{"get.return_value":marker}),
                                                "homologation_guard":Mock(**{"get.return_value":synthetic})}[key]
        query=Mock()
        query.limit.return_value.stream.return_value=[]
        client.collection.side_effect=lambda name:system if name=="system" else query
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_CONNECTION_CHECK_ENABLED":"yes"},clear=True),patch("commercial_provision_check.create_commercial_client") as factory:
            result=check_provisioning(verified_client=client)
            self.assertEqual(result["status"],"checked")
            self.assertIn("IVEPLAY_COMMERCIAL_MAC_ENABLED",result["missing_configuration"])
            self.assertIn("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT",result["missing_configuration"])
            factory.assert_not_called()
        client.close.assert_not_called()

    def test_verified_client_wrong_project_refused(self):
        client=Mock()
        client.project="iveplay"
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_CONNECTION_CHECK_ENABLED":"yes"},clear=True):
            self.assertEqual(check_provisioning(verified_client=client),{"status":"failed"})
        client.collection.assert_not_called()
