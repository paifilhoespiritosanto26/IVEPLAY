import os
import unittest
from unittest.mock import patch, Mock
from firestore_private_preflight import private_configuration, verify_private_database

class PrivatePreflightTests(unittest.TestCase):
    def test_explicit_configuration(self):
        env={"IVEPLAY_PRIVATE_PILOT_ENABLED":"yes","IVEPLAY_HOMOLOGATION_WRITE_TEST":"no","IVEPLAY_HOMOLOGATION_PROJECT":"iveplay","IVEPLAY_HOMOLOGATION_DATABASE":"(default)","IVEPLAY_HOMOLOGATION_CONFIRMED":"yes","IVEPLAY_PRIVATE_PRO_KEY_HASH":"a"*64}
        with patch.dict(os.environ,env,clear=True):
            self.assertEqual(private_configuration(),"a"*64)
        for name in env:
            with patch.dict(os.environ,{k:v for k,v in env.items() if k!=name},clear=True):
                with self.assertRaises(RuntimeError):
                    private_configuration()
        with patch.dict(os.environ,{**env,"FIRESTORE_EMULATOR_HOST":"localhost:8080"},clear=True):
            with self.assertRaises(RuntimeError):
                private_configuration()

    def test_private_recovery_anchor_configuration(self):
        from firestore_private_preflight import private_recovery_anchor_configuration
        enabled = {"IVEPLAY_PRIVATE_PILOT_ENABLED":"yes",
                   "IVEPLAY_PRIVATE_PRO_RECOVERY_ENABLED":"yes",
                   "IVEPLAY_PRIVATE_PRO_RECOVERY_INSTALLATION_ID":"a"*32}
        for env in ({}, {"IVEPLAY_PRIVATE_PRO_RECOVERY_ENABLED":"no"}):
            with patch.dict(os.environ,env,clear=True):
                self.assertIsNone(private_recovery_anchor_configuration())
        with patch.dict(os.environ,enabled,clear=True):
            self.assertEqual(private_recovery_anchor_configuration(),"a"*32)
        invalid = [
            {**enabled,"IVEPLAY_PRIVATE_PRO_RECOVERY_ENABLED":"no"},
            {**enabled,"IVEPLAY_PRIVATE_PRO_RECOVERY_ENABLED":"true"},
            {**enabled,"IVEPLAY_PRIVATE_PILOT_ENABLED":"no"},
            {**enabled,"IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED":"yes"},
            {**enabled,"IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED":"invalid"},
            {**enabled,"IVEPLAY_PRIVATE_PRO_RECOVERY_INSTALLATION_ID":"invalid"},
            {k:v for k,v in enabled.items() if k!="IVEPLAY_PRIVATE_PRO_RECOVERY_INSTALLATION_ID"},
        ]
        for env in invalid:
            with self.subTest(env=env), patch.dict(os.environ,env,clear=True):
                with self.assertRaises(RuntimeError):
                    private_recovery_anchor_configuration()

    def test_real_client_database_identity(self):
        from google.cloud import firestore
        from google.auth.credentials import AnonymousCredentials
        with patch.dict(os.environ,{},clear=True):
            db=firestore.Client(project="iveplay",database="(default)",credentials=AnonymousCredentials())
            self.assertEqual(db._database_string,"projects/iveplay/databases/(default)")
            db.close()

    def test_database_guard_and_budget(self):
        db=Mock(project="iveplay",_database_string="projects/iveplay/databases/(default)")
        marker={"purpose":"iveplay-homologation","project":"iveplay","database":"(default)","synthetic_data_only":True}
        docs={"homologation_guard":marker,"private_pilot_budget_v1":{"enabled":True,"remaining":100}}
        db.collection.return_value.document.side_effect=lambda name: Mock(get=Mock(return_value=Mock(to_dict=Mock(return_value=docs[name]))))
        verify_private_database(db)
        docs["private_pilot_budget_v1"]["remaining"]=0
        with self.assertRaises(RuntimeError):
            verify_private_database(db)
        docs["private_pilot_budget_v1"]["remaining"]=100
        marker["synthetic_data_only"]=1
        with self.assertRaises(RuntimeError):
            verify_private_database(db)
