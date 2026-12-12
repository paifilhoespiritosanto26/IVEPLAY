from unittest import TestCase
from unittest.mock import Mock
from types import SimpleNamespace
from founder_pro_authorization import approve, apply_configured_approval
from unittest.mock import patch


class Approval(TestCase):
    def setUp(self):
        self.tx = Mock()
        self.mac = "02:12:34:56:78:90"
        self.fp = "b"*64
        self.row = dict(id="a"*32,app="pro",key_hash=self.fp,mac=self.mac,
                        blocked=False,license_kind="trial",expires_at=90)
        self.docs = dict(system={},device_macs={"id":"a"*32},device_keys={"id":"a"*32},
                         installations=self.row)
        self.client = Mock()
        def collection(name):
            snap = SimpleNamespace(to_dict=lambda:self.docs[name],exists=bool(self.docs[name]))
            return SimpleNamespace(document=lambda key:SimpleNamespace(get=lambda transaction:snap))
        self.client.collection.side_effect = collection

    def run_grant(self):
        return approve(self.tx,self.client,self.mac,self.fp,100)

    def test_expired_trial(self):
        self.assertTrue(self.run_grant())
        self.tx.create.assert_called_once()
        self.tx.update.assert_called_once()
        change = self.tx.update.call_args.args[1]
        self.assertEqual(change["license_kind"],"founder_permanent")
        self.assertIsNone(change["expires_at"])

    def test_single_grant(self):
        self.docs["system"]["installation_id"] = "c"*32
        self.assertFalse(self.run_grant())
        self.assertFalse(self.tx.mock_calls)

    def test_refuse_unverified_or_managed(self):
        for key,value in dict(blocked=True,owner_id="seller",app="original",
             key_hash="c"*64,mac="02:00:00:00:00:00",retired=True,archived_at=1,
             license_kind="paid",recovery_pending=True).items():
            with self.subTest(key=key), patch.dict(self.row,{key:value}):
                with self.assertRaises(ValueError):
                    self.run_grant()
                self.assertFalse(self.tx.mock_calls)

    def test_wrong_index(self):
        self.docs["device_keys"]["id"] = "c"*32
        with self.assertRaises(ValueError):
            self.run_grant()
        self.assertFalse(self.tx.mock_calls)

    @patch.dict("os.environ",{},clear=True)
    def test_default_off(self):
        self.assertFalse(apply_configured_approval(self.client))
        self.assertFalse(self.client.mock_calls)
