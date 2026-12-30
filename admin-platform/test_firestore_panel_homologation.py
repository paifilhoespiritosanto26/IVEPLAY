import unittest
from unittest.mock import Mock, patch
from firestore_panel_homologation import create_panel_homologation_app

class PanelHomologationTests(unittest.TestCase):
    def test_default_refuses_startup(self):
        with patch.dict("os.environ",{},clear=True):
            with self.assertRaises(RuntimeError):
                create_panel_homologation_app(Mock())

    def test_emulator_cannot_start_real_preview(self):
        with patch.dict("os.environ",{"IVEPLAY_PRIVATE_PANEL_PREVIEW":"yes","FIRESTORE_EMULATOR_HOST":"localhost:8080"},clear=True):
            with self.assertRaises(RuntimeError):
                create_panel_homologation_app(Mock())

    def test_database_guard_required(self):
        with patch.dict("os.environ",{"IVEPLAY_PRIVATE_PANEL_PREVIEW":"yes"},clear=True), patch("firestore_panel_homologation.verify_private_database",side_effect=RuntimeError("Invalid guard")):
            with self.assertRaises(RuntimeError):
                create_panel_homologation_app(Mock())

    def test_exhausted_device_quota_preserves_panel_and_wallet_auth(self):
        db=Mock(project="iveplay",_database_string="projects/iveplay/databases/(default)")
        docs={"homologation_guard":dict(purpose="iveplay-homologation",project="iveplay",
              database="(default)",synthetic_data_only=True),"private_pilot_budget_v1":dict(enabled=True,remaining=0)}
        db.collection.return_value.document.side_effect=lambda name: Mock(get=Mock(return_value=Mock(to_dict=Mock(return_value=docs[name]))))
        with patch.dict("os.environ",{"IVEPLAY_PRIVATE_PANEL_PREVIEW":"yes"},clear=True):
            http=create_panel_homologation_app(db).test_client()
            self.assertEqual(http.get("/health").status_code,200)
            self.assertEqual(http.get("/admin").status_code,200)
            self.assertEqual(http.get("/api/wallet/mercadopago").status_code,403)
            self.assertEqual(docs["private_pilot_budget_v1"]["remaining"],0)
            from firestore_private_preflight import verify_private_database
            self.assertRaises(RuntimeError,verify_private_database,db)
            for bad in (-1,False,None,2001):
                docs["private_pilot_budget_v1"]["remaining"]=bad
                self.assertRaises(RuntimeError,create_panel_homologation_app,db)
            docs["private_pilot_budget_v1"]=dict(enabled=False,remaining=0)
            self.assertRaises(RuntimeError,create_panel_homologation_app,db)

    def test_route_scope_and_authentication(self):
        db=Mock()
        with patch.dict("os.environ",{"IVEPLAY_PRIVATE_PANEL_PREVIEW":"yes"},clear=True), patch("firestore_panel_homologation.verify_private_database") as guard:
            http=create_panel_homologation_app(db).test_client()
            guard.assert_called_once_with(db,panel_only=True)
            self.assertEqual(http.get("/health").json["mode"],"panel-homologation")
            self.assertEqual(http.get("/admin").status_code,200)
            self.assertEqual(http.post("/api/credits/transfer",json={}).status_code,403)
            self.assertEqual(http.post("/api/subscriptions/"+"a"*32,json={}).status_code,403)
            self.assertEqual(http.get("/api/me").status_code,403)
            self.assertEqual(http.get("/api/clients").status_code,403)
            self.assertEqual(http.get("/api/support").status_code,403)
            self.assertEqual(http.post("/api/support", json={"subject":"test","message":"test"}).status_code,403)
            self.assertEqual(http.patch("/api/support/"+"a"*32, json={"reply":"test","status":"closed"}).status_code,403)
            self.assertEqual(http.delete("/api/support/"+"a"*32).status_code,404)
            self.assertEqual(http.post("/api/clients/"+"a"*32+"/reactivation-preview", json={"months":6}).status_code,403)
            self.assertEqual(http.get("/api/finance").status_code,403)
            self.assertEqual(http.get("/api/storefront").status_code,403)
            self.assertEqual(http.get("/api/storefront/pix-settings").status_code,404)
            self.assertEqual(http.put("/api/storefront/pix-settings",json={}).status_code,404)
            self.assertEqual(http.get("/api/wallet/mercadopago").status_code,403)
            self.assertNotIn(b'pixForm',http.get("/admin").data)
            self.assertEqual(http.put("/api/storefront",json={"display_name":"IVEPLAY","annual_price_cents":2000,"enabled":True}).status_code,403)
            self.assertEqual(http.put("/api/admin/config",json={"portal_url":"https://example.invalid"}).status_code,403)
            self.assertEqual(http.get("/api/storefront/"+"a"*24).status_code,404)
            self.assertEqual(http.get("/venda/"+"a"*24).status_code,404)
            self.assertEqual(http.get("/api/founder/asaas/test-charge-config").status_code,403)
            self.assertEqual(http.post("/api/founder/asaas/test-pix-qr",json={"payment_id":"pay_test"}).status_code,403)
            self.assertEqual(http.post("/api/founder/asaas/test-charge",json={"confirm":"CREATE_SANDBOX_PIX","request_id":"a"*32}).status_code,403)
            for method,path in (
                ("POST","/api/device/register"),
                ("POST","/api/wallet/withdrawals"),
                ("POST","/api/clients/"+"a"*32+"/activate"),
                ("POST","/api/panel-sale/orders"),
                ("GET","/api/streaming/supplier-draft"),
                ("GET","/api/wallet"),
                ("GET","/"),
            ):
                self.assertEqual(http.open(path,method=method,json={}).status_code,404,path)
            db.collection.assert_not_called()

    def test_annual_activation_opt_in_preserves_auth_and_route_isolation(self):
        db = Mock()
        path = "/api/clients/" + "a" * 32
        with patch.dict("os.environ", {"IVEPLAY_PRIVATE_PANEL_PREVIEW": "yes", "IVEPLAY_PANEL_ANNUAL_ACTIVATION_ENABLED": "yes"}, clear=True), patch("firestore_panel_homologation.verify_private_database"):
            http = create_panel_homologation_app(db).test_client()
            self.assertEqual(http.post(path + "/activate", json={}).status_code, 403)
            for suffix in ("/recover-installation", "/transfer-license", "/transfer-license-request-preview"):
                self.assertEqual(http.post(path + suffix, json={}).status_code, 404)
            self.assertEqual(http.patch(path, json={"blocked": False}).status_code, 404)
            self.assertEqual(http.post("/api/panel-sale/orders", json={}).status_code, 404)
            db.collection.assert_not_called()

    def test_mac_transfer_opt_in_requires_auth_and_does_not_enable_recovery(self):
        db = Mock()
        path = "/api/clients/" + "a" * 32
        with patch.dict("os.environ", {"IVEPLAY_PRIVATE_PANEL_PREVIEW": "yes"}, clear=True), patch("firestore_panel_homologation.verify_private_database"):
            http = create_panel_homologation_app(db).test_client()
            self.assertEqual(http.post(path + "/transfer-license", json={}).status_code, 404)
            with patch.dict("os.environ", {"IVEPLAY_PANEL_MAC_TRANSFER_ENABLED": "yes"}):
                self.assertEqual(http.post(path + "/transfer-license", json={}).status_code, 403)
                for suffix in ("/recover-installation", "/transfer-license-request-preview", "/activate"):
                    self.assertEqual(http.post(path + suffix, json={}).status_code, 404)
                self.assertEqual(http.get("/api/clients/recovery-requests-preview").status_code, 404)
            db.collection.assert_not_called()

    def test_founder_setup_requires_valid_temporary_authorization(self):
        import hashlib
        import time
        from firestore_auth import AuthError
        code = "a" * 64
        payload = {"code": code, "username": "founder_test", "email": "founder@example.invalid", "password": "synthetic-password-123", "confirm_password": "synthetic-password-123"}
        db = Mock()
        with patch.dict("os.environ", {"IVEPLAY_PRIVATE_PANEL_PREVIEW": "yes"}, clear=True), patch("firestore_panel_homologation.verify_private_database"), patch("firestore_auth.bootstrap") as bootstrap:
            http = create_panel_homologation_app(db).test_client()
            self.assertEqual(http.post("/api/founder/setup", json=payload).status_code, 404)
            with patch.dict("os.environ", {"IVEPLAY_FOUNDER_SETUP_HASH": hashlib.sha256(code.encode()).hexdigest(), "IVEPLAY_FOUNDER_SETUP_EXPIRES": str(int(time.time())-1)}):
                self.assertEqual(http.post("/api/founder/setup", json=payload).status_code, 404)
            with patch.dict("os.environ", {"IVEPLAY_FOUNDER_SETUP_HASH": hashlib.sha256(code.encode()).hexdigest(), "IVEPLAY_FOUNDER_SETUP_EXPIRES": str(int(time.time())+600)}):
                self.assertEqual(http.post("/api/founder/setup", json=dict(payload, code="b"*64)).status_code, 403)
                self.assertEqual(http.post("/api/founder/setup", json=dict(payload, email=None)).status_code, 400)
                self.assertEqual(http.post("/api/founder/setup", json=dict(payload, confirm_password="different")).status_code, 400)
                bootstrap.assert_not_called()
                self.assertEqual(http.post("/api/founder/setup", json=payload).status_code, 201)
                bootstrap.assert_called_once_with(db, payload["username"], payload["password"], require_new=True, email=payload["email"])
                bootstrap.side_effect = AuthError("Founder already configured")
                self.assertEqual(http.post("/api/founder/setup", json=payload).status_code, 403)
            db.collection.assert_not_called()

    def test_hosted_buyer_route_requires_opt_in_origin_and_confirmation(self):
        db=Mock()
        path="/api/panel-sale/offers/"+"a"*32+"/buyer-demo"
        payload={"request_id":"b"*64,"action":"stage","confirm":"SANDBOX_ONLY"}
        env={"IVEPLAY_PRIVATE_PANEL_PREVIEW":"yes","IVEPLAY_HOSTED_PANEL_OFFER_PREVIEW":"yes"}
        with patch.dict("os.environ",env,clear=True), patch("firestore_panel_homologation.verify_private_database"), patch("asaas_hosted_panel_preview.buyer_demo") as buyer:
            http=create_panel_homologation_app(db).test_client()
            origin={"Origin":"https://localhost"}
            self.assertEqual(http.post(path,json=payload,headers=origin).status_code,403)
            with patch.dict("os.environ",{"IVEPLAY_HOSTED_PANEL_SANDBOX_ENABLED":"yes"}):
                self.assertEqual(http.post(path,json=payload).status_code,403)
                self.assertEqual(http.post(path,json=dict(payload,confirm="REAL"),headers=origin).status_code,400)
                buyer.assert_not_called()
                buyer.return_value={"status":"awaiting_payment_sandbox","payment_enabled":False}
                self.assertEqual(http.post(path,json=payload,headers=origin).status_code,400)
                fields=dict(full_name="Nome Teste",email="teste@example.invalid",whatsapp="11999999999",username="comprador",password="Teste123!",confirm_password="Teste123!")
                for field in fields:
                    for invalid in ({k:v for k,v in fields.items() if k!=field},dict(fields,**{field:"   "})):
                        self.assertEqual(http.post(path,json=dict(payload,buyer=invalid),headers=origin).status_code,400)
                for invalid in (dict(fields,confirm_password="diferente"),dict(fields,email="invalido"),dict(fields,whatsapp="123")):
                    self.assertEqual(http.post(path,json=dict(payload,buyer=invalid),headers=origin).status_code,400)
                buyer.assert_not_called()
                self.assertEqual(http.post(path,json=dict(payload,buyer=fields),headers=origin).status_code,200)
                buyer.assert_called_once_with(db,"a"*32,"b"*64,"stage",password=None)
                self.assertEqual(http.post(path,json=dict(payload,action="prepare-pix"),headers=origin).status_code,403)
                self.assertEqual(http.post(path,json=dict(payload,action="activate-demo"),headers=origin).status_code,400)
                self.assertEqual(http.post("/api/panel-sale/orders",json={}).status_code,404)

    def test_temporary_buyer_session_is_read_only(self):
        import firestore_auth as auth
        from flask import Flask
        from unittest.mock import MagicMock
        app=Flask(__name__)
        for rule,method in (("/api/me","GET"),("/api/panels","GET"),("/api/panels","POST"),("/api/credits/transfer","POST"),("/api/clients/<ident>/activate","POST"),("/api/session/resume","POST")):
            app.add_url_rule(rule,endpoint=rule+method,view_func=lambda **kw:"",methods=[method])
        client=Mock()
        doc=MagicMock()
        doc.get.return_value.to_dict.return_value={"account_id":"demo","expires_at":200,"session_epoch":0}
        with patch.object(auth,"ref",return_value=doc), patch.object(auth,"account_chain",return_value={"demo":{"source":"hosted_panel_sandbox_login","session_epoch":0}}):
            for method,path in (("GET","/api/me"),("GET","/api/panels"),("POST","/api/session/resume")):
                with app.test_request_context(path,method=method):
                    self.assertEqual(auth.session_actor(client,Mock(),"a"*43,100)[0],"demo")
            for method,path in (("POST","/api/panels"),("POST","/api/credits/transfer"),("POST","/api/clients/test/activate")):
                with app.test_request_context(path,method=method):
                    with self.assertRaises(auth.AuthError):
                        auth.session_actor(client,Mock(),"a"*43,100)
