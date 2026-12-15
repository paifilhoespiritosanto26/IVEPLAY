import os
import unittest
from unittest.mock import Mock, patch
from mac_commercial_webhook import create_commercial_webhook_app


class CommercialWebhookTests(unittest.TestCase):
    def setUp(self):
        self.env = {"IVEPLAY_COMMERCIAL_WEBHOOK_ENABLED":"yes",
                    "IVEPLAY_COMMERCIAL_ASAAS_WEBHOOK_TOKEN":"a"*40,
                    "IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE":"commercial",
                    "ASAAS_WEBHOOK_TOKEN":"b"*40}
        self.db = Mock(project="iveplay")
        self.tx = self.db.transaction.return_value
        self.marker = Mock()
        self.marker.get.return_value.to_dict.return_value = {
            "purpose":"iveplay-commercial","project":"iveplay",
            "database":"commercial","synthetic_data_only":False}
        self.synthetic = Mock()
        self.synthetic.get.return_value.exists = False
        self.inbox = Mock()
        self.inbox.get.return_value.to_dict.return_value = None
        system = Mock()
        system.document.side_effect = lambda name: {
            "commercial_guard":self.marker,"homologation_guard":self.synthetic}[name]
        collection = Mock()
        collection.document.return_value = self.inbox
        self.db.collection.side_effect = lambda name: {
            "system":system,"commercial_mac_inbox":collection}[name]
        for context in (patch.dict(os.environ,self.env,clear=True),
                        patch("mac_commercial_webhook.verify_commercial_configuration"),
                        patch("mac_commercial_webhook.firestore.transactional",lambda fn:fn)):
            context.start()
            self.addCleanup(context.stop)
        self.http = create_commercial_webhook_app(self.db).test_client()
        self.payload = {"id":"evt_1","event":"PAYMENT_RECEIVED",
                        "payment":{"id":"pay_123","value":20000}}

    def post(self, token=None):
        return self.http.post("/api/asaas/commercial/webhook",json=self.payload,
            headers={"asaas-access-token":self.env["IVEPLAY_COMMERCIAL_ASAAS_WEBHOOK_TOKEN"]
                     if token is None else token})

    def test_candidate_only_and_duplicate(self):
        self.assertEqual(self.post().json,{"status":"accepted"})
        row = self.tx.create.call_args.args[1]
        self.assertEqual(row["status"],"pending_verification")
        self.assertNotIn("value",row)
        self.assertNotIn("wallet_credited",row)
        self.inbox.get.return_value.to_dict.return_value = row
        self.assertEqual(self.post().status_code,200)
        self.tx.create.assert_called_once()
        self.tx.update.assert_not_called()

    def test_wrong_token_and_other_event_do_not_write(self):
        self.assertEqual(self.post("b"*40).status_code,400)
        self.payload["event"]="PAYMENT_CREATED"
        self.assertEqual(self.post().json,{"status":"ignored"})
        self.tx.create.assert_not_called()

    def test_guard_change_fails_closed(self):
        self.synthetic.get.return_value.exists = True
        self.assertEqual(self.post().status_code,503)
        self.tx.create.assert_not_called()

    def test_disabled_and_shared_token_refuse_startup(self):
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_WEBHOOK_ENABLED":"no"}):
            with self.assertRaises(RuntimeError):
                create_commercial_webhook_app(self.db)
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_ASAAS_WEBHOOK_TOKEN":"b"*40}):
            with self.assertRaises(RuntimeError):
                create_commercial_webhook_app(self.db)


    def test_webhook_rejects_all_shared_credentials_at_startup(self):
        for key in ("ASAAS_API_KEY","IVEPLAY_COMMERCIAL_ASAAS_READ_KEY",
                    "IVEPLAY_COMMERCIAL_ASAAS_WRITE_KEY"):
            with patch.dict(os.environ,{key:self.env["IVEPLAY_COMMERCIAL_ASAAS_WEBHOOK_TOKEN"]}):
                with self.assertRaises(RuntimeError):
                    create_commercial_webhook_app(self.db)

    def test_runtime_disabled_or_rotated_token_never_writes(self):
        for changes in ({"IVEPLAY_COMMERCIAL_WEBHOOK_ENABLED":"no"},
                        {"IVEPLAY_COMMERCIAL_ASAAS_WEBHOOK_TOKEN":"c"*40},
                        {"IVEPLAY_COMMERCIAL_ASAAS_WRITE_KEY":self.env["IVEPLAY_COMMERCIAL_ASAAS_WEBHOOK_TOKEN"]}):
            with patch.dict(os.environ,changes):
                self.assertEqual(self.post().status_code,503)
        self.tx.create.assert_not_called()
        self.tx.update.assert_not_called()
