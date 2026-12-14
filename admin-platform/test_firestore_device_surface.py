import os
import secrets
import time
import unittest
import uuid
from unittest.mock import patch
from google.cloud import firestore
from firestore_device_surface import create_device_app

class GuardTests(unittest.TestCase):
    def test_refuses_missing_emulator(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                create_device_app(None)

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Requires emulator")
class SurfaceTests(unittest.TestCase):
    def test_seller_recovery_device_route(self):
        from unittest.mock import Mock
        from firestore_device_surface import _build_device_app
        db=Mock(project="demo-recovery-route")
        ident="a"*32
        headers={"Authorization":"Bearer "+"b"*64}
        path="/api/device/"+ident+"/recovery-request-preview"
        with patch("firestore_device_surface.PilotBudget") as budget, patch("firestore_device_surface.reserve",return_value=(True,0)), patch("firestore_device_surface.devices.request_seller_recovery_preview",return_value={"target_mac":"02:12:34:56:78:90"}) as submit:
            budget.return_value.reserve.return_value=True
            http=create_device_app(db).test_client()
            self.assertNotEqual(http.post(path,json={"seller_id":"seller"}).status_code,201)
            submit.assert_not_called()
            self.assertEqual(http.post(path,json={"seller_id":"seller"},headers=headers).status_code,201)
            submit.assert_called_once_with(db,ident,"b"*64,"seller")
            submit.reset_mock()
            private=_build_device_app(db,persistent=False,enrollment_hash=None,private=True).test_client()
            self.assertEqual(private.post(path,json={"seller_id":"seller"},headers=headers).status_code,404)
            submit.assert_not_called()


    def test_mac_activation_quote_is_owner_bound_and_read_only(self):
        import firestore_devices as devices
        from firestore_auth import bootstrap
        from firestore_api_pilot import create_app
        db = firestore.Client(project="demo-mac-quote-"+uuid.uuid4().hex[:10])
        try:
            seller = bootstrap(db,"chef","test-password-123456")
            admin = create_app(db).test_client()
            session = admin.post("/api/login",json={"username":"chef","password":"test-password-123456"}).json["token"]
            self.assertEqual(admin.put("/api/storefront",headers={"Authorization":"Bearer "+session},json={"display_name":"Vendedor teste","annual_price_cents":2990,"enabled":True}).status_code,200)
            key = secrets.token_hex(32)
            device = devices.register(db,"pro",key)
            path = "/api/device/"+device["id"]+"/activation-quote"
            headers = {"Authorization":"Bearer "+key}
            http = create_device_app(db).test_client()
            self.assertEqual(http.get(path).status_code,400)
            self.assertEqual(http.get(path,headers=headers).status_code,400)
            code = devices.claim_code(db,device["id"],key)["claim_code"]
            devices.claim(db,session,"pro",device["mac"],code)
            doc = db.collection("installations").document(device["id"])
            initial = doc.get().to_dict()
            self.assertEqual(http.get(path,headers={"Authorization":"Bearer "+secrets.token_hex(32)}).status_code,400)
            result = http.get(path,headers=headers)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json,{"app":"pro","mac":device["mac"],"duration_days":365,"plan_months":12,"amount_cents":2000,"currency":"BRL","operation":"activation","payment_available":False})
            self.assertEqual(doc.get().to_dict(),initial)
            doc.update({"license_kind":"paid"})
            self.assertEqual(http.get(path,headers=headers).json["operation"],"renewal")
            doc.update({"archived_at":1})
            self.assertEqual(http.get(path,headers=headers).status_code,400)
            doc.update({"archived_at":firestore.DELETE_FIELD})
            profile=db.collection("seller_profiles").document(seller)
            profile.update({"enabled":False})
            self.assertEqual(http.get(path,headers=headers).status_code,400)
            self.assertFalse(list(db.collection("activation_sales").stream()))
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_activation_portal_handoff_is_single_use_and_owner_bound(self):
        import firestore_devices as devices
        from firestore_auth import bootstrap
        from firestore_api_pilot import create_app
        db = firestore.Client(project="demo-portal-ticket-"+uuid.uuid4().hex[:10])
        try:
            seller = bootstrap(db,"chef","test-password-123456")
            admin = create_app(db).test_client()
            session = admin.post("/api/login",json={"username":"chef","password":"test-password-123456"}).json["token"]
            self.assertEqual(admin.put("/api/storefront",headers={"Authorization":"Bearer "+session},json={"display_name":"Teste","annual_price_cents":2990,"enabled":True}).status_code,200)
            key=secrets.token_hex(32)
            device=devices.register(db,"pro",key)
            code=devices.claim_code(db,device["id"],key)["claim_code"]
            devices.claim(db,session,"pro",device["mac"],code)
            doc=db.collection("installations").document(device["id"])
            original=doc.get().to_dict()
            http=create_device_app(db).test_client()
            issue="/api/device/"+device["id"]+"/activation-ticket"
            redeem="/api/activation-checkout/quote"
            headers={"Authorization":"Bearer "+key}
            with patch("firestore_device_surface.PilotBudget") as budget:
                # Use a fresh app with a deterministic local budget for this functional test.
                budget.return_value.reserve.return_value=True
                http=create_device_app(db).test_client()
            def new_ticket():
                response=http.post(issue,headers=headers,json={})
                self.assertEqual(response.status_code,201)
                path=response.json["portal_path"]
                self.assertTrue(path.startswith("/activation-checkout#"))
                self.assertNotIn(key,path)
                self.assertFalse(response.json["payment_available"])
                return path.split("#")[1]
            def use(ticket,months=12):
                return http.post(redeem,json={"ticket":ticket,"plan_months":months})
            self.assertEqual(http.post(issue,json={}).status_code,400)
            self.assertEqual(http.post(issue,headers=headers,json={"amount_cents":1}).status_code,400)
            page=http.get("/activation-checkout")
            self.assertEqual(page.status_code,200)
            self.assertIn(b"IVEPLAY",page.data)
            self.assertEqual(page.headers["Cache-Control"],"no-store")
            self.assertEqual(http.get("/activation-checkout.js").status_code,200)
            # A registered MAC without a seller must give a precise reason,
            # never create a ticket or assign itself to an arbitrary seller.
            doc.update({"owner_id":None})
            with self.assertLogs(http.application.logger, level="WARNING") as captured:
                denied=http.post(issue,headers=headers,json={})
            self.assertEqual(denied.status_code,400)
            self.assertEqual(denied.json["code"],"seller_not_linked")
            messages=[line for line in captured.output if "activation_ticket_denied" in line]
            self.assertEqual(len(messages),1)
            self.assertTrue(messages[0].endswith("activation_ticket_denied reason=seller_not_linked"))
            for private in (key,device["id"],device["mac"]):
                self.assertNotIn(private,messages[0])
            self.assertFalse(db.collection("activation_portal_pending").document(device["id"]).get().exists)
            self.assertIsNone(doc.get().to_dict()["owner_id"])
            doc.update({"owner_id":seller})
            first=new_ticket()
            second=new_ticket()
            with self.assertLogs(http.application.logger, level="WARNING") as captured:
                self.assertEqual(use(first).status_code,400)
            logs=[line for line in captured.output if "activation_quote_denied" in line]
            self.assertEqual(len(logs),1)
            self.assertTrue(logs[0].endswith("reason=ticket_invalid_or_superseded"))
            self.assertNotIn(first,logs[0])
            self.assertNotIn(key,logs[0])
            result=use(second)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json["mac"],device["mac"])
            self.assertEqual(result.json["amount_cents"],2000)
            self.assertFalse(result.json["payment_available"])
            self.assertEqual(result.json["order_status"],"staged")
            order_id=result.json["order_id"]
            order=db.collection("activation_checkout_orders").document(order_id)
            saved=order.get().to_dict()
            self.assertEqual(saved["installation_id"],device["id"])
            self.assertEqual(saved["seller_id"],seller)
            self.assertEqual(saved["amount_cents"],2000)
            self.assertEqual(saved["plan_months"],12)
            self.assertFalse(saved["access_granted"])
            self.assertEqual(use(second).status_code,400)
            repeated=use(new_ticket())
            self.assertEqual(repeated.status_code,200)
            self.assertEqual(repeated.json["order_id"],order_id)
            self.assertEqual(order.get().to_dict(),saved)
            db.collection("seller_profiles").document(seller).update({"annual_price_cents":3990})
            same=use(new_ticket())
            self.assertEqual(same.status_code,200)
            self.assertEqual(same.json["order_id"],order_id)
            self.assertEqual(same.json["amount_cents"],2000)
            updated=use(new_ticket(),6)
            self.assertEqual(updated.status_code,200)
            self.assertNotEqual(updated.json["order_id"],order_id)
            self.assertEqual(updated.json["amount_cents"],1000)
            self.assertEqual(updated.json["duration_days"],180)
            self.assertEqual(order.get().to_dict()["status"],"superseded")
            self.assertEqual(order.get().to_dict()["amount_cents"],2000)
            short=use(new_ticket(),3)
            self.assertEqual(short.status_code,200)
            self.assertEqual(short.json["amount_cents"],500)
            self.assertEqual(short.json["duration_days"],90)
            self.assertEqual(use(new_ticket(),1).status_code,400)
            self.assertEqual(use(new_ticket(),True).status_code,400)
            expired=new_ticket()
            db.collection("activation_portal_tickets").document(devices.digest(expired)).update({"expires_at":1})
            self.assertEqual(use(expired).status_code,400)
            changed=new_ticket()
            doc.update({"owner_id":"other-seller"})
            self.assertEqual(use(changed).status_code,400)
            doc.update({"owner_id":seller})
            blocked=new_ticket()
            doc.update({"blocked":True})
            self.assertEqual(use(blocked).status_code,400)
            doc.update({"blocked":original["blocked"]})
            self.assertEqual(doc.get().to_dict(),original)
            self.assertFalse(list(db.collection("activation_sales").stream()))
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_mac_browser_session_hash_expiry_and_rotation(self):
        import firestore_devices as devices
        from firestore_auth import bootstrap
        from firestore_api_pilot import create_app
        db=firestore.Client(project="demo-browser-proof-"+uuid.uuid4().hex[:10])
        try:
            seller=bootstrap(db,"chef","test-password-123456")
            api=create_app(db).test_client()
            token=api.post("/api/login",json={"username":"chef","password":"test-password-123456"}).json["token"]
            self.assertEqual(api.put("/api/storefront",headers={"Authorization":"Bearer "+token},json={"display_name":"Teste","annual_price_cents":2000,"enabled":True}).status_code,200)
            key=secrets.token_hex(32)
            device=devices.register(db,"pro",key)
            devices.claim(db,token,"pro",device["mac"],devices.claim_code(db,device["id"],key)["claim_code"])
            def issue(months=3):
                ticket=devices.issue_activation_portal_ticket(db,device["id"],key)["ticket"]
                with patch("asaas_mac_checkout.configuration",return_value=("fixture","cus_test")):
                    return devices.redeem_activation_portal_ticket(db,ticket,stage_order=True,plan_months=months,checkout_session=True)
            def validate(q,proof=None):
                @firestore.transactional
                def read(tx):
                    return devices.authenticated_checkout_session(db,tx,q["order_id"],proof or q["checkout_token"])[0]
                return read(db.transaction())
            q=issue()
            self.assertEqual(validate(q),device["id"])
            self.assertNotIn(key,str(q))
            stored=db.collection("private_mac_checkout_sessions").document(q["order_id"])
            self.assertEqual(stored.get().to_dict()["token_hash"],devices.digest(q["checkout_token"]))
            self.assertNotIn(q["checkout_token"],str(stored.get().to_dict()))
            self.assertLessEqual(q["checkout_token_expires_at"],q["order_expires_at"])
            with self.assertRaises(devices.DeviceError):
                validate(q,"A"*43 if q["checkout_token"]!="A"*43 else "B"*43)
            rotated=issue()
            self.assertEqual(rotated["order_id"],q["order_id"])
            with self.assertRaises(devices.DeviceError):
                validate(q)
            self.assertEqual(validate(rotated),device["id"])
            stored.update({"expires_at":1})
            with self.assertRaises(devices.DeviceError):
                validate(rotated)
            fresh=issue()
            order_ref=db.collection("activation_checkout_orders").document(fresh["order_id"])
            saved=order_ref.get().to_dict()
            order_ref.update({"status":"sandbox_charge_bound","expires_at":1})
            binding_ref=db.collection("private_asaas_mac_orders").document(fresh["order_id"])
            binding={k:saved[k] for k in ("installation_id","seller_id","key_hash","app","mac","amount_cents","currency","duration_days","plan_months","operation","license_expires_at")}
            binding.update(order_id=fresh["order_id"],status="bound",environment="sandbox",
                           billing_type="PIX",customer_id="cus_test",payment_id="pay_fixture",
                           external_reference="iveplay-mac-"+fresh["order_id"])
            binding_ref.set(binding)
            index=db.collection("private_asaas_mac_payment_ids").document("pay_fixture")
            index.set({"order_id":fresh["order_id"]})
            with self.assertRaises(devices.DeviceError):
                issue(6)
            index.update({"order_id":"a"*64})
            with self.assertRaises(devices.DeviceError):
                issue()
            index.update({"order_id":fresh["order_id"]})
            resumed=issue()
            self.assertEqual(resumed["order_id"],fresh["order_id"])
            self.assertEqual(resumed["order_status"],"sandbox_charge_bound")
            self.assertEqual(validate(resumed),device["id"])
            self.assertEqual(binding_ref.get().to_dict(),binding)
            self.assertEqual(len(list(db.collection("activation_checkout_orders").stream())),1)
            self.assertFalse(order_ref.get().to_dict()["access_granted"])
            self.assertFalse(list(db.collection("activation_sales").stream()))
            with self.assertRaises(devices.DeviceError):
                validate(fresh)
            fresh=resumed
            receipt_ref=db.collection("private_asaas_mac_receipts").document("pay_fixture")
            verified=int(time.time())
            receipt={"order_id":fresh["order_id"],"payment_id":"pay_fixture","installation_id":device["id"],
                     "seller_id":saved["seller_id"],"environment":"sandbox","access_granted":False,
                     "wallet_credited":False,"gross_cents":500,"net_cents":400,"provider_fee_cents":100,
                     "duration_days":90,"plan_months":3,"verified_at":verified}
            receipt_ref.set(receipt)
            device_ref=db.collection("installations").document(device["id"])
            before=device_ref.get().to_dict()
            with patch.dict(os.environ,{"FIRESTORE_EMULATOR_HOST":"","IVEPLAY_HOSTED_MAC_SANDBOX_TEST_ACCESS_ENABLED":"yes",
                                       "IVEPLAY_HOSTED_MAC_SANDBOX_INSTALLATION_ID":device["id"]}), patch.object(devices,"_mac_browser_checkout_scope",return_value=device["id"]):
                active=devices.status(db,device["id"],key)
                self.assertTrue(active["active"])
                self.assertTrue(active["homologation_only"])
                self.assertEqual(active["expires_at"],verified+90*86400)
                self.assertEqual(devices.status(db,device["id"],key)["expires_at"],active["expires_at"])
                self.assertEqual(device_ref.get().to_dict(),before)
                # A valid Sandbox receipt unlocks only this scoped test device.
                # Every tampered proof must fail closed without changing the license.
                for changes in (
                    {"net_cents":401},
                    {"access_granted":True},
                    {"wallet_credited":True},
                    {"seller_id":"different_seller"},
                    {"installation_id":"f"*32},
                    {"environment":"production"},
                    {"verified_at":int(time.time())+3600},
                    {"provider_fee_cents":101},
                    {"order_id":"f"*64},
                    {"payment_id":"pay_other"},
                    {"gross_cents":501},
                    {"duration_days":180},
                    {"plan_months":6},
                    {"net_cents":True},
                    {"provider_fee_cents":-1},
                    {"verified_at":0},
                    {"verified_at":"invalid"},
                    {"environment":"sandbox_modified"},
                ):
                    with self.subTest(tampered=changes):
                        receipt_ref.update(changes)
                        self.assertFalse(devices.status(db,device["id"],key)["active"])
                        receipt_ref.set(receipt)
                        self.assertTrue(devices.status(db,device["id"],key)["active"])
                with patch.dict(os.environ,{"IVEPLAY_HOSTED_MAC_SANDBOX_TEST_ACCESS_ENABLED":"no"}):
                    self.assertFalse(devices.status(db,device["id"],key)["active"])
                with patch.dict(os.environ,{"IVEPLAY_HOSTED_MAC_SANDBOX_INSTALLATION_ID":"a"*32}):
                    self.assertFalse(devices.status(db,device["id"],key)["active"])
                device_ref.update({"blocked":True})
                self.assertFalse(devices.status(db,device["id"],key)["active"])
            db.collection("installations").document(device["id"]).update({"blocked":True})
            with self.assertRaises(devices.DeviceError):
                validate(fresh)
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_mac_browser_routes_default_denied_and_opt_in(self):
        from unittest.mock import Mock
        db=Mock(project="demo-mac-browser-routes")
        base="/api/activation-checkout/sandbox-"
        proof={"Authorization":"Bearer "+"a"*43}
        order={"order_id":"b"*64}
        with patch.dict(os.environ,{"IVEPLAY_MAC_SANDBOX_BROWSER_ENABLED":"no"}):
            http=create_device_app(db).test_client()
            for route in ("charge","qr","status"):
                self.assertEqual(http.post(base+route,json=order,headers=proof).status_code,404)
        with patch.dict(os.environ,{"IVEPLAY_MAC_SANDBOX_BROWSER_ENABLED":"yes"}), patch("asaas_mac_checkout.configuration",return_value=("fixture","cus_test")), patch("firestore_device_surface.reserve",return_value=(True,0)), patch("firestore_device_surface.PilotBudget") as budget, patch("asaas_mac_checkout.create_mac_sandbox_charge",return_value={"environment":"sandbox"}) as charge, patch("asaas_sandbox_pix_qr.get_mac_sandbox_pix_qr",return_value={"environment":"sandbox"}) as qr, patch("asaas_sandbox_pix_qr.get_mac_sandbox_payment_status",return_value={"environment":"sandbox"}) as status:
            budget.return_value.reserve.return_value=True
            http=create_device_app(db).test_client()
            for route,fn in (("charge",charge),("qr",qr),("status",status)):
                self.assertEqual(http.post(base+route,json=order).status_code,400)
                self.assertEqual(http.post(base+route,json={**order,"amount_cents":1},headers=proof).status_code,400)
                fn.assert_not_called()
                self.assertEqual(http.post(base+route,json=order,headers=proof).status_code,200)
                fn.assert_called_once_with(db,order_id=order["order_id"],checkout_token="a"*43)
            self.assertIn("img-src data:",http.get("/activation-checkout").headers["Content-Security-Policy"])

    def test_mutation_limit(self):
        from firestore_device_limit import reserve, LIMITS
        db = firestore.Client(project="demo-limit-"+uuid.uuid4().hex[:10])
        try:
            for _ in range(LIMITS["register"]):
                self.assertEqual(reserve(db,"register","127.0.0.1",now=600),(True,0))
            self.assertEqual(reserve(db,"register","127.0.0.1",now=600),(False,300))
            self.assertEqual(reserve(db,"trial","127.0.0.1",now=600),(True,0))
            self.assertEqual(reserve(db,"register","127.0.0.2",now=600),(True,0))
            self.assertEqual(reserve(db,"register","127.0.0.1",now=900),(True,0))
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_budget_rejects_before_database_access(self):
        from unittest.mock import Mock
        db = Mock(project="demo-budget")
        with patch("firestore_device_surface.PilotBudget") as budget:
            budget.return_value.reserve.return_value = False
            http = create_device_app(db).test_client()
            for method,path in (("POST","/api/device/register"),("GET","/api/device/id"),("POST","/api/device/id/trial"),("POST","/api/device/id/claim-code"),("GET","/api/device/id/streaming-offer")):
                response = http.open(path,method=method)
                self.assertEqual(response.status_code,429)
            self.assertEqual(http.get("/health").status_code,200)
            db.collection.assert_not_called()

    def test_scoped_shape_rejected_before_persistent_budget(self):
        from unittest.mock import Mock
        db = Mock(project="demo-scoped-budget")
        ident = "a"*32
        with patch("firestore_device_surface.PilotBudget") as local, patch("firestore_device_surface.PersistentPilotBudget") as persistent:
            http = create_device_app(db,persistent=True,recovery_installation_id=ident).test_client()
            for method,path,payload,headers in (
                ("POST","/api/device/register",{"app":"premium","device_key":"b"*64},{}),
                ("POST","/api/device/recover",{"app":"pro","mac":"invalid","recovery_code":"x"*43},{"Authorization":"Bearer "+"b"*64}),
                ("GET","/api/device/"+ident,None,{}),
                ("GET","/api/device/"+"c"*32,None,{"Authorization":"Bearer "+"b"*64}),
            ):
                self.assertEqual(http.open(path,method=method,json=payload,headers=headers).status_code,400)
            local.return_value.reserve.assert_not_called()
            persistent.return_value.reserve.assert_not_called()
            db.collection.assert_not_called()
            local.return_value.reserve.return_value = True
            persistent.return_value.reserve.return_value = False
            response = http.post("/api/device/recover",json={"app":"pro","mac":"02:11:22:33:44:55","recovery_code":"x"*43},headers={"Authorization":"Bearer "+"b"*64})
            self.assertEqual(response.status_code,429)
            local.return_value.reserve.assert_called_once_with(16)
            persistent.return_value.reserve.assert_called_once_with(16)
            db.collection.assert_not_called()

    def test_persistent_budget_across_app_restarts(self):
        from firestore_persistent_pilot_budget import reserve_block
        db = firestore.Client(project="demo-persistent-"+uuid.uuid4().hex[:10])
        doc = db.collection("system").document("private_pilot_budget_v1")
        try:
            # Missing budget must refuse admission rather than create a default.
            http = create_device_app(db, persistent=True).test_client()
            self.assertEqual(http.get("/api/device/id").status_code,429)
            self.assertFalse(doc.get().exists)
            doc.create({"enabled":True,"remaining":100})
            first = create_device_app(db, persistent=True).test_client()
            # Unauthenticated status request consumes admission but reaches validation.
            self.assertEqual(first.get("/api/device/id").status_code,400)
            self.assertEqual(doc.get().to_dict()["remaining"],0)
            self.assertEqual(first.get("/api/device/id").status_code,400)
            second = create_device_app(db, persistent=True).test_client()
            self.assertEqual(second.get("/api/device/id").status_code,429)
            self.assertEqual(second.get("/health").status_code,200)
            self.assertEqual(reserve_block(db),0)
        finally:
            doc.delete()
            db.close()

    def test_private_enrollment_before_budget(self):
        import hashlib
        from unittest.mock import Mock
        key = "a"*64
        expected = hashlib.sha256(key.encode()).hexdigest()
        db = Mock(project="demo-enrollment")
        with patch("firestore_device_surface.PilotBudget") as local, patch("firestore_device_surface.PersistentPilotBudget") as persistent:
            http = create_device_app(db,persistent=True,enrollment_hash=expected).test_client()
            self.assertEqual(http.post("/api/device/register",json={"app":"premium","device_key":key}).status_code,403)
            self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":"b"*64}).status_code,403)
            self.assertEqual(http.get("/api/device/id",headers={"Authorization":"Bearer "+"b"*64}).status_code,403)
            local.return_value.reserve.assert_not_called()
            persistent.return_value.reserve.assert_not_called()
            db.collection.assert_not_called()
            local.return_value.reserve.return_value = True
            persistent.return_value.reserve.return_value = False
            self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":key}).status_code,429)
            persistent.return_value.reserve.assert_called_once()
            self.assertEqual(http.get("/health").status_code,200)
        with self.assertRaises(RuntimeError):
            create_device_app(db,enrollment_hash=expected)

    def test_second_private_test_identity_is_bounded(self):
        import hashlib
        from unittest.mock import Mock
        from firestore_device_surface import _build_device_app
        keys = ["a"*64, "b"*64, "c"*64]
        hashes = [hashlib.sha256(k.encode()).hexdigest() for k in keys]
        db = Mock(project="demo-second-enrollment")
        with patch("firestore_device_surface.PilotBudget") as local, patch("firestore_device_surface.PersistentPilotBudget") as persistent:
            http = _build_device_app(db,persistent=True,enrollment_hash=hashes[0],private=True,second_enrollment_hash=hashes[1]).test_client()
            config = http.get("/api/device/portal-config").json
            self.assertFalse(config["automatic_registration_enabled"])
            self.assertTrue(config["restricted_enrollment_enabled"])
            self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":keys[2]}).status_code,403)
            self.assertEqual(http.post("/api/device/register",json={"app":"premium","device_key":keys[1]}).status_code,403)
            self.assertEqual(http.get("/api/device/id",headers={"Authorization":"Bearer "+keys[2]}).status_code,403)
            local.return_value.reserve.assert_not_called()
            persistent.return_value.reserve.assert_not_called()
            db.collection.assert_not_called()
            local.return_value.reserve.return_value = True
            persistent.return_value.reserve.return_value = False
            for key in keys[:2]:
                self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":key}).status_code,429)
                self.assertEqual(http.get("/api/device/id",headers={"Authorization":"Bearer "+key}).status_code,429)
            self.assertEqual(persistent.return_value.reserve.call_count,4)
        for kwargs in ({"private":False,"second_enrollment_hash":hashes[1]}, {"private":True,"second_enrollment_hash":hashes[0]}):
            with self.assertRaises(RuntimeError):
                _build_device_app(db,persistent=True,enrollment_hash=hashes[0],**kwargs)

    def test_verified_device_reinstall_preserves_expired_trial_and_revokes_old_key(self):
        import firestore_devices as devices
        db = firestore.Client(project="demo-reinstall-"+uuid.uuid4().hex[:10])
        try:
            old_key, new_key, subject = (secrets.token_hex(32) for _ in range(3))
            first = devices.register(db,"pro",old_key,automatic_trial=True,verified_device_subject=subject)
            doc = db.collection("installations").document(first["id"])
            before = doc.get().to_dict()
            doc.update({"expires_at":1})
            with self.assertRaises(devices.DeviceError):
                devices.recover_verified_device_subject(db,"pro",secrets.token_hex(32),new_key)
            recovered = devices.recover_verified_device_subject(db,"pro",subject,new_key)
            self.assertEqual(recovered["mac"],first["mac"])
            self.assertEqual(recovered["id"],first["id"])
            self.assertEqual(devices.recover_verified_device_subject(db,"pro",subject,new_key),recovered)
            after = doc.get().to_dict()
            for field in ("mac","owner_id","trial_started_at","created_at","license_kind"):
                self.assertEqual(after[field],before[field])
            self.assertEqual(after["expires_at"],1)
            status = devices.status(db,first["id"],new_key)
            self.assertFalse(status["active"])
            self.assertFalse(status["trial_available"])
            with self.assertRaises(devices.DeviceError):
                devices.status(db,first["id"],old_key)
            with self.assertRaises(devices.DeviceError):
                devices.register(db,"pro",old_key)
            doc.update({"blocked":True})
            with self.assertRaises(devices.DeviceError):
                devices.recover_verified_device_subject(db,"pro",subject,secrets.token_hex(32))
        finally:
            for col in db.collections():
                for item in col.list_documents():
                    item.delete()
            db.close()

    def test_verified_device_trial_index_prevents_duplicate_registration(self):
        import firestore_devices as devices
        db = firestore.Client(project="demo-device-dedup-"+uuid.uuid4().hex[:10])
        try:
            first_key, replacement_key = secrets.token_hex(32), secrets.token_hex(32)
            subject = secrets.token_hex(32)
            first = devices.register(db,"pro",first_key,automatic_trial=True,verified_device_subject=subject)
            doc = db.collection("installations").document(first["id"])
            original = doc.get().to_dict()
            self.assertEqual(devices.register(db,"pro",first_key,automatic_trial=True,verified_device_subject=subject),first)
            for expired in (False, True):
                if expired:
                    doc.update({"expires_at":original["trial_started_at"]-1})
                with self.assertRaisesRegex(devices.DeviceError,"Existing installation requires verified recovery"):
                    devices.register(db,"pro",replacement_key,automatic_trial=True,verified_device_subject=subject)
                self.assertEqual(len(list(db.collection("installations").stream())),1)
                self.assertEqual(doc.get().to_dict()["trial_started_at"],original["trial_started_at"])
                self.assertEqual(doc.get().to_dict()["mac"],first["mac"])
            distinct = devices.register(db,"pro",replacement_key,automatic_trial=True,verified_device_subject=secrets.token_hex(32))
            self.assertNotEqual(distinct["id"],first["id"])
            self.assertTrue(devices.status(db,distinct["id"],replacement_key)["active"])
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_first_install_verified_subject_registers_mac_without_trial(self):
        import firestore_devices as devices
        db=firestore.Client(project="demo-mac-only-"+uuid.uuid4().hex[:10])
        try:
            subject=secrets.token_hex(32)
            key=secrets.token_hex(32)
            first=devices.register(db,"pro",key,verified_device_subject=subject)
            self.assertRegex(first["mac"],r"^02(?::[0-9A-F]{2}){5}$")
            self.assertEqual(devices.register(db,"pro",key,verified_device_subject=subject),first)
            row=db.collection("installations").document(first["id"]).get().to_dict()
            self.assertIsNone(row["trial_started_at"])
            self.assertIsNone(row["expires_at"])
            with self.assertRaises(devices.DeviceError):
                devices.register(db,"pro",secrets.token_hex(32),verified_device_subject=subject)
            self.assertEqual(len(list(db.collection("installations").stream())),1)
            second=devices.register(db,"pro",secrets.token_hex(32),verified_device_subject=secrets.token_hex(32))
            self.assertNotEqual(first["mac"],second["mac"])
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_automatic_trial_is_atomic_and_idempotent(self):
        import firestore_devices as devices
        db = firestore.Client(project="demo-auto-trial-"+uuid.uuid4().hex[:10])
        try:
            key = secrets.token_hex(32)
            first = devices.register(db,"pro",key,automatic_trial=True)
            record = db.collection("installations").document(first["id"])
            original = record.get().to_dict()
            self.assertEqual(original["license_kind"],"trial")
            self.assertEqual(original["expires_at"]-original["trial_started_at"],3*86400)
            state = devices.status(db,first["id"],key)
            self.assertTrue(state["active"])
            self.assertFalse(state["trial_available"])
            self.assertEqual(devices.register(db,"pro",key,automatic_trial=True),first)
            self.assertEqual(record.get().to_dict(),original)
            with self.assertRaises(devices.DeviceError):
                devices.trial(db,first["id"],key)
            record.update({"expires_at":original["trial_started_at"]-1})
            self.assertEqual(devices.register(db,"pro",key,automatic_trial=True),first)
            expired = devices.status(db,first["id"],key)
            self.assertFalse(expired["active"])
            self.assertTrue(expired["trial_used"])
            self.assertFalse(expired["trial_available"])
            self.assertEqual(record.get().to_dict()["trial_started_at"],original["trial_started_at"])
            with self.assertRaises(devices.DeviceError):
                devices.trial(db,first["id"],key)
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_expired_trial_cannot_restart(self):
        db = firestore.Client(project="demo-trial-"+uuid.uuid4().hex[:10])
        try:
            http = create_device_app(db).test_client()
            key = secrets.token_hex(32)
            r = http.post("/api/device/register",json={"app":"pro","device_key":key})
            self.assertEqual(r.status_code,201)
            ident = r.json["id"]
            path = "/api/device/"+ident
            headers = {"Authorization":"Bearer "+key}
            before = http.get(path,headers=headers).json
            self.assertFalse(before["trial_used"])
            self.assertTrue(before["trial_available"])
            first = http.post(path+"/trial",headers=headers).json
            self.assertTrue(first["trial_used"])
            self.assertTrue(first["active"])
            self.assertEqual(first["expires_at"]-first["server_time"],3*86400)
            doc = db.collection("installations").document(ident)
            expiry = first["server_time"]-1
            doc.update({"expires_at":expiry})
            # New app instance and same identity must not restore trial.
            http = create_device_app(db).test_client()
            expired = http.get(path,headers=headers).json
            self.assertTrue(expired["trial_used"])
            self.assertFalse(expired["trial_available"])
            self.assertFalse(expired["active"])
            self.assertEqual(http.post(path+"/trial",headers=headers).status_code,400)
            self.assertEqual(doc.get().to_dict()["expires_at"],expiry)
            self.assertEqual(doc.get().to_dict()["trial_started_at"],first["server_time"])
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_panel_api_recovery_preview_roundtrip(self):
        import firestore_devices as devices
        import firestore_auth as auth
        from firestore_api_pilot import create_app
        db = firestore.Client(project="demo-panel-rec-"+uuid.uuid4().hex[:10])
        try:
            auth.bootstrap(db,"founder","SyntheticPassword123!")
            token = auth.login(db,"founder","SyntheticPassword123!")["token"]
            founder_id = db.collection("accounts").get()[0].id
            panel_headers = {"Authorization":"Bearer "+token}
            old_key, new_key = secrets.token_hex(32), secrets.token_hex(32)
            source = devices.register(db,"pro",old_key)
            first = devices.trial(db,source["id"],old_key)
            target = devices.register(db,"pro",new_key)
            device_headers = {"Authorization":"Bearer "+new_key}
            http = create_app(db).test_client()
            path = "/api/device/"+target["id"]+"/recovery-request-preview"
            response = http.post(path,json={"seller_id":founder_id},headers=device_headers)
            self.assertEqual(response.status_code,201)
            repeated = http.post(path,json={"seller_id":founder_id},headers=device_headers)
            self.assertEqual(repeated.status_code,201)
            self.assertEqual(repeated.json,response.json)
            pending_state = http.get("/api/device/"+target["id"],headers=device_headers)
            self.assertEqual(pending_state.status_code,200)
            self.assertFalse(pending_state.json["trial_available"])
            self.assertEqual(http.post("/api/device/"+target["id"]+"/trial",headers=device_headers).status_code,400)
            self.assertEqual(http.post("/api/device/"+target["id"]+"/claim-code",headers=device_headers).status_code,400)
            listing = "/api/clients/recovery-requests-preview"
            self.assertEqual(http.get(listing).status_code,403)
            self.assertEqual(http.get(listing,headers=device_headers).status_code,403)
            pending = http.get(listing,headers=panel_headers)
            self.assertEqual(pending.status_code,200)
            self.assertEqual(len(pending.json),1)
            entry = pending.json[0]
            self.assertEqual(entry["target_mac"],target["mac"])
            self.assertEqual(entry["request_id"],response.json["request_id"])
            approval = http.post("/api/clients/"+source["id"]+"/recover-installation",
                json={"target_mac":entry["target_mac"],"claim_code":entry["request_id"]},headers=panel_headers)
            self.assertEqual(approval.status_code,200)
            self.assertEqual(approval.json["mac"],source["mac"])
            self.assertEqual(approval.json["expires_at"],first["expires_at"])
            self.assertEqual(http.get(listing,headers=panel_headers).json,[])
            recovery_path = "/api/device/"+target["id"]+"/recovery-identity"
            self.assertEqual(http.get(recovery_path,headers={"Authorization":"Bearer "+old_key}).status_code,400)
            restored = http.get(recovery_path,headers=device_headers)
            self.assertEqual(restored.status_code,200)
            self.assertEqual(restored.json,{"id":source["id"],"mac":source["mac"],"app":"pro"})
            status = http.get("/api/device/"+source["id"],headers=device_headers)
            self.assertEqual(status.status_code,200)
            self.assertEqual(status.json["expires_at"],first["expires_at"])
            self.assertFalse(status.json["trial_available"])
            with self.assertRaises(devices.DeviceError):
                devices.status(db,source["id"],old_key)
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_seller_recovery_preview_is_scoped_and_not_ordinary_pairing(self):
        import firestore_devices as devices
        import firestore_auth as auth
        db = firestore.Client(project="demo-seller-rec-"+uuid.uuid4().hex[:10])
        try:
            founder = auth.bootstrap(db,"founder","SyntheticPassword123!")
            token = auth.login(db,"founder","SyntheticPassword123!")["token"]
            old_key, new_key = secrets.token_hex(32), secrets.token_hex(32)
            source = devices.register(db,"pro",old_key)
            first = devices.trial(db,source["id"],old_key)
            target = devices.register(db,"pro",new_key)
            founder_id = db.collection("accounts").get()[0].id
            db.collection("accounts").document("other-seller").set({"role":"master_revenda","status":"active"})
            request = devices.request_seller_recovery_preview(db,target["id"],new_key,"other-seller")
            with self.assertRaises(auth.AuthError):
                devices.recover_installation(db,token,source["id"],target["mac"],request["request_id"])
            with self.assertRaises(devices.DeviceError):
                devices.request_seller_recovery_preview(db,target["id"],new_key,founder_id)
            self.assertEqual(devices.request_seller_recovery_preview(db,target["id"],new_key,"other-seller"),request)
            db.collection("device_claim_codes").document(target["id"]).update({"expires_at":0})
            request = devices.request_seller_recovery_preview(db,target["id"],new_key,founder_id)
            with self.assertRaises(devices.DeviceError):
                devices.claim(db,token,"pro",target["mac"],request["request_id"])
            with self.assertRaises(devices.DeviceError):
                devices.request_seller_recovery_preview(db,target["id"],old_key,founder_id)
            recovered = devices.recover_installation(db,token,source["id"],target["mac"],request["request_id"])
            self.assertEqual(recovered["mac"],source["mac"])
            self.assertEqual(recovered["expires_at"],first["expires_at"])
            self.assertTrue(recovered["trial_used"])
            self.assertEqual(devices.recovered_identity(db,target["id"],new_key)["id"],source["id"])
            with self.assertRaises(devices.DeviceError):
                devices.recover_installation(db,token,source["id"],target["mac"],request["request_id"])
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_recovery_preserves_original_license_and_revokes_old_key(self):
        import firestore_devices as devices
        import firestore_auth as auth
        db = firestore.Client(project="demo-recover-"+uuid.uuid4().hex[:10])
        try:
            founder = auth.bootstrap(db,"founder","SyntheticPassword123!")
            token = auth.login(db,"founder","SyntheticPassword123!")["token"]
            old_key, new_key = secrets.token_hex(32), secrets.token_hex(32)
            source = devices.register(db,"pro",old_key)
            first = devices.trial(db,source["id"],old_key)
            target = devices.register(db,"pro",new_key)
            proof = devices.claim_code(db,target["id"],new_key)["claim_code"]
            with self.assertRaises(devices.DeviceError):
                devices.recover_installation(db,token,source["id"],target["mac"],"x"*24)
            recovered = devices.recover_installation(db,token,source["id"],target["mac"],proof)
            self.assertEqual(recovered["mac"],source["mac"])
            self.assertEqual(recovered["id"],source["id"])
            self.assertEqual(recovered["expires_at"],first["expires_at"])
            self.assertTrue(recovered["trial_used"])
            self.assertEqual(devices.register(db,"pro",new_key)["id"],source["id"])
            http = create_device_app(db).test_client()
            recovery_path = "/api/device/"+target["id"]+"/recovery-identity"
            self.assertEqual(http.get(recovery_path).status_code,400)
            self.assertEqual(http.get(recovery_path,headers={"Authorization":"Bearer "+old_key}).status_code,400)
            self.assertEqual(http.get(recovery_path,headers={"Authorization":"Bearer "+secrets.token_hex(32)}).status_code,400)
            response = http.get(recovery_path,headers={"Authorization":"Bearer "+new_key})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json,{"id":source["id"],"mac":source["mac"],"app":"pro"})
            self.assertEqual(response.headers["Cache-Control"],"no-store")
            self.assertEqual(http.post("/api/clients/"+source["id"]+"/recover-installation").status_code,404)

            self.assertEqual(devices.status(db,source["id"],new_key)["expires_at"],first["expires_at"])
            with self.assertRaises(devices.DeviceError):
                devices.status(db,source["id"],old_key)
            with self.assertRaises(devices.DeviceError):
                devices.register(db,"pro",old_key)
            with self.assertRaises(devices.DeviceError):
                devices.status(db,target["id"],new_key)
            with self.assertRaises(devices.DeviceError):
                devices.recover_installation(db,token,source["id"],target["mac"],proof)
            db.collection("installations").document(source["id"]).update({"expires_at":first["server_time"]-1})
            with self.assertRaises(devices.DeviceError):
                devices.trial(db,source["id"],new_key)
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_private_pilot_rotation_preserves_trial_and_is_idempotent(self):
        import firestore_devices as devices
        db = firestore.Client(project="demo-rotate-"+uuid.uuid4().hex[:10])
        try:
            old_key, new_key = secrets.token_hex(32), secrets.token_hex(32)
            source = devices.register(db,"pro",old_key)
            first = devices.trial(db,source["id"],old_key)
            old_hash, new_hash = devices.digest(old_key), devices.digest(new_key)
            with self.assertRaises(devices.DeviceError):
                devices.rotate_private_pilot_key(db,old_hash,new_hash,"02:00:00:00:00:00")
            occupied_key = secrets.token_hex(32)
            devices.register(db,"pro",occupied_key)
            with self.assertRaises(devices.DeviceError):
                devices.rotate_private_pilot_key(db,old_hash,devices.digest(occupied_key),source["mac"])
            doc = db.collection("installations").document(source["id"])
            before = doc.get().to_dict()
            devices.rotate_private_pilot_key(db,old_hash,new_hash,source["mac"])
            devices.rotate_private_pilot_key(db,old_hash,new_hash,source["mac"])
            self.assertEqual(doc.get().to_dict(),{**before,"key_hash":new_hash})
            self.assertEqual(devices.register(db,"pro",new_key)["id"],source["id"])
            self.assertEqual(devices.status(db,source["id"],new_key)["expires_at"],first["expires_at"])
            with self.assertRaises(devices.DeviceError):
                devices.register(db,"pro",old_key)
            with self.assertRaises(devices.DeviceError):
                devices.status(db,source["id"],old_key)
            with self.assertRaises(devices.DeviceError):
                devices.trial(db,source["id"],new_key)
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_license_kind_distinguishes_trial_paid_and_unknown(self):
        import firestore_devices as devices
        t = 1700000000
        base = {"mac":"02:00:00:00:00:01","app":"pro","blocked":False,"trial_started_at":t-3*86400,"expires_at":t}
        self.assertEqual(devices.state(base,t)["license_kind"],"trial")
        self.assertEqual(devices.state({**base,"license_kind":"paid"},t)["license_kind"],"paid")
        self.assertEqual(devices.state({**base,"expires_at":t-1},t)["license_kind"],"unknown")
        self.assertFalse(devices.state(base,t)["active"])
        self.assertFalse(devices.state(base,t)["trial_available"])
        self.assertTrue(devices.state({**base,"blocked":True,"expires_at":t+100},t)["blocked"])

    def test_customer_recovery_secret_single_use(self):
        import firestore_devices as devices
        db = firestore.Client(project="demo-secret-"+uuid.uuid4().hex[:10])
        try:
            old, new, attacker = [secrets.token_hex(32) for _ in range(3)]
            source = devices.register(db,"pro",old)
            first = devices.trial(db,source["id"],old)
            discarded = devices.issue_recovery_secret(db,source["id"],old)["recovery_code"]
            code = devices.issue_recovery_secret(db,source["id"],old)["recovery_code"]
            for product,proof in (("pro",discarded),("premium",code),("pro","x"*43)):
                with self.assertRaises(devices.DeviceError):
                    devices.redeem_recovery_secret(db,product,source["mac"],proof,attacker)
            document = db.collection("installations").document(source["id"])
            before = document.get().to_dict()
            document.update({"blocked": True})
            with self.assertRaises(devices.DeviceError):
                devices.redeem_recovery_secret(db,"pro",source["mac"],code,new)
            document.update({"blocked": False})
            for wrong_scope in ("invalid", uuid.uuid4().hex):
                with self.assertRaises(devices.DeviceError):
                    devices.redeem_recovery_secret(db,"pro",source["mac"],code,new,expected_installation_id=wrong_scope)
                self.assertEqual(document.get().to_dict(), before)
            result = devices.redeem_recovery_secret(db,"pro",source["mac"],code,new,expected_installation_id=source["id"])
            after = document.get().to_dict()
            for field in ("mac", "app", "owner_id", "created_at", "trial_started_at", "expires_at", "license_kind"):
                self.assertEqual(after.get(field), before.get(field), field)
            self.assertEqual(result,{"id":source["id"],"mac":source["mac"],"app":"pro"})
            self.assertEqual(devices.redeem_recovery_secret(db,"pro",source["mac"],code,new),result)
            self.assertEqual(devices.status(db,source["id"],new)["expires_at"],first["expires_at"])
            with self.assertRaises(devices.DeviceError):
                devices.redeem_recovery_secret(db,"pro",source["mac"],code,attacker)
            with self.assertRaises(devices.DeviceError):
                devices.register(db,"pro",old)
            with self.assertRaises(devices.DeviceError):
                devices.status(db,source["id"],old)
            with self.assertRaises(devices.DeviceError):
                devices.trial(db,source["id"],new)
            row = db.collection("installations").document(source["id"]).get().to_dict()
            self.assertNotIn("recovery_secret_hash",row)
            self.assertNotIn(code,str(row))
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_customer_recovery_http_and_restricted_surface(self):
        import firestore_devices as devices
        db = firestore.Client(project="demo-recovery-http-"+uuid.uuid4().hex[:10])
        try:
            old, new = secrets.token_hex(32), secrets.token_hex(32)
            source = devices.register(db,"pro",old)
            initial = devices.trial(db,source["id"],old)
            http = create_device_app(db).test_client()
            issue_path = "/api/device/"+source["id"]+"/recovery-code"
            self.assertEqual(http.post(issue_path).status_code,400)
            issued = http.post(issue_path,headers={"Authorization":"Bearer "+old})
            self.assertEqual(issued.status_code,200)
            self.assertEqual(issued.headers["Cache-Control"],"no-store")
            data = {"app":"pro","mac":source["mac"],"recovery_code":issued.json["recovery_code"]}
            self.assertEqual(http.post("/api/device/recover",json=data).status_code,400)
            headers = {"Authorization":"Bearer "+new}
            result = http.post("/api/device/recover",json=data,headers=headers)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json["id"],source["id"])
            self.assertEqual(result.json["mac"],source["mac"])
            self.assertEqual(result.headers["Cache-Control"],"no-store")
            self.assertEqual(devices.status(db,source["id"],new)["expires_at"],initial["expires_at"])
            # Simulate a process restart and a lost recovery response.
            http = create_device_app(db).test_client()
            retry = http.post("/api/device/recover",json=data,headers=headers)
            self.assertEqual(retry.status_code,200)
            self.assertEqual(retry.json,result.json)
            path = "/api/device/"+source["id"]
            self.assertEqual(http.get(path,headers=headers).json["expires_at"],initial["expires_at"])
            self.assertEqual(http.get(path,headers={"Authorization":"Bearer "+old}).status_code,400)
            self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":new}).json["id"],source["id"])
            self.assertEqual(len(list(db.collection("installations").stream())),1)
            restricted = create_device_app(db,persistent=True,enrollment_hash=devices.digest(new)).test_client()
            self.assertTrue(http.get("/api/device/portal-config").json["customer_recovery_enabled"])
            self.assertFalse(restricted.get("/api/device/portal-config").json["customer_recovery_enabled"])
            self.assertIn(restricted.post("/api/device/recover",json=data,headers=headers).status_code,(404,405))
            self.assertEqual(restricted.post(issue_path,headers=headers).status_code,404)
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_private_recovery_anchor_survives_key_rotation(self):
        import firestore_devices as devices
        db = firestore.Client(project="demo-anchor-"+uuid.uuid4().hex[:10])
        try:
            old, new, other = [secrets.token_hex(32) for _ in range(3)]
            source = devices.register(db,"pro",old)
            unrelated = devices.register(db,"pro",other)
            initial_hash = devices.digest(old)
            devices.trial(db,source["id"],old)
            self.assertEqual(devices.verify_private_recovery_anchor(db,source["id"],initial_hash),source["id"])
            with self.assertRaises(devices.DeviceError):
                devices.verify_private_recovery_anchor(db,unrelated["id"],initial_hash)
            proof = devices.issue_recovery_secret(db,source["id"],old)["recovery_code"]
            devices.redeem_recovery_secret(db,"pro",source["mac"],proof,new,expected_installation_id=source["id"])
            self.assertEqual(devices.verify_private_recovery_anchor(db,source["id"],initial_hash),source["id"])
            with self.assertRaises(devices.DeviceError):
                devices.verify_private_recovery_anchor(db,source["id"],devices.digest(other))
            db.collection("installations").document(source["id"]).update({"blocked":True})
            with self.assertRaises(devices.DeviceError):
                devices.verify_private_recovery_anchor(db,source["id"],initial_hash)
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_private_recovery_registration_never_creates_installation(self):
        import firestore_devices as devices
        db = firestore.Client(project="demo-private-registration-"+uuid.uuid4().hex[:10])
        try:
            old, new, unrelated = [secrets.token_hex(32) for _ in range(3)]
            source = devices.register(db,"pro",old)
            first = devices.trial(db,source["id"],old)
            proof = devices.issue_recovery_secret(db,source["id"],old)["recovery_code"]
            devices.redeem_recovery_secret(db,"pro",source["mac"],proof,new,expected_installation_id=source["id"])
            for denied in (old,unrelated):
                with self.assertRaises(devices.DeviceError):
                    devices.private_recovery_registration(db,source["id"],denied)
            self.assertEqual(devices.private_recovery_registration(db,source["id"],new),
                             {"id":source["id"],"mac":source["mac"],"attributed":False})
            self.assertEqual(devices.status(db,source["id"],new)["expires_at"],first["expires_at"])
            self.assertEqual(len(list(db.collection("installations").stream())),1)
            db.collection("installations").document(source["id"]).update({"retired":True})
            with self.assertRaises(devices.DeviceError):
                devices.private_recovery_registration(db,source["id"],new)
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_private_identity_lookup_preserves_scope_and_license(self):
        import firestore_devices as devices
        db = firestore.Client(project="demo-private-identity-"+uuid.uuid4().hex[:10])
        try:
            original, other = [secrets.token_hex(32) for _ in range(2)]
            source = devices.register(db,"pro",original)
            devices.register(db,"pro",other)
            initial = devices.trial(db,source["id"],original)
            db.collection("system").document("private_pilot_budget_v1").set({"enabled":True,"remaining":200})
            http = create_device_app(db,persistent=True,recovery_installation_id=source["id"],private_recovery_preview=True).test_client()
            path = "/api/device/private-identity"
            self.assertTrue(http.get("/api/device/portal-config").json["private_identity_enabled"])
            self.assertEqual(http.get(path).status_code,400)
            self.assertEqual(http.get(path,headers={"Authorization":"Bearer "+other}).status_code,400)
            auth = {"Authorization":"Bearer "+original}
            result = http.get(path,headers=auth)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json["id"],source["id"])
            self.assertEqual(result.json["mac"],source["mac"])
            self.assertEqual(devices.status(db,source["id"],original)["expires_at"],initial["expires_at"])
            self.assertEqual(len(list(db.collection("installations").stream())),2)
            public = create_device_app(db).test_client()
            self.assertFalse(public.get("/api/device/portal-config").json["private_identity_enabled"])
            self.assertNotEqual(public.get(path,headers=auth).status_code,200)
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_private_recovery_preview_lifecycle(self):
        import firestore_devices as devices
        db = firestore.Client(project="demo-private-preview-"+uuid.uuid4().hex[:10])
        try:
            old, new = [secrets.token_hex(32) for _ in range(2)]
            source = devices.register(db,"pro",old)
            initial = devices.trial(db,source["id"],old)
            quota = db.collection("system").document("private_pilot_budget_v1")
            quota.set({"enabled":True,"remaining":200})
            with self.assertRaises(RuntimeError):
                create_device_app(db,recovery_installation_id=source["id"],private_recovery_preview=True)
            http = create_device_app(db,persistent=True,recovery_installation_id=source["id"],private_recovery_preview=True).test_client()
            self.assertTrue(http.get("/api/device/portal-config").json["customer_recovery_enabled"])
            self.assertEqual(http.get("/api/admin/apps").status_code,404)
            auth = {"Authorization":"Bearer "+old}
            issued = http.post("/api/device/"+source["id"]+"/recovery-code",headers=auth)
            self.assertEqual(issued.status_code,200)
            payload = {"app":"pro","mac":source["mac"],"recovery_code":issued.json["recovery_code"]}
            auth_new = {"Authorization":"Bearer "+new}
            recovered = http.post("/api/device/recover",json=payload,headers=auth_new)
            self.assertEqual(recovered.status_code,200)
            self.assertEqual(recovered.json["id"],source["id"])
            self.assertEqual(quota.get().to_dict()["remaining"],100)
            http = create_device_app(db,persistent=True,recovery_installation_id=source["id"],private_recovery_preview=True).test_client()
            self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":new}).json["mac"],source["mac"])
            self.assertEqual(http.get("/api/device/"+source["id"],headers=auth).status_code,400)
            self.assertEqual(http.get("/api/device/"+source["id"],headers=auth_new).json["expires_at"],initial["expires_at"])
            self.assertFalse(http.get("/api/device/"+source["id"]+"/streaming-offer",headers=auth_new).json["enabled"])
            self.assertEqual(len(list(db.collection("installations").stream())),1)
            self.assertEqual(quota.get().to_dict()["remaining"],0)
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_scoped_http_recovery_rejects_other_installations(self):
        import firestore_devices as devices
        db = firestore.Client(project="demo-scope-"+uuid.uuid4().hex[:10])
        try:
            old, other, new = [secrets.token_hex(32) for _ in range(3)]
            source = devices.register(db,"pro",old)
            unrelated = devices.register(db,"pro",other)
            initial = devices.trial(db,source["id"],old)
            other_code = devices.issue_recovery_secret(db,unrelated["id"],other)["recovery_code"]
            from firestore_pilot_budget import PilotBudget
            clock = [0]
            with patch("firestore_device_surface.PilotBudget", side_effect=lambda: PilotBudget(clock=lambda: clock[0])):
                http = create_device_app(db,recovery_installation_id=source["id"]).test_client()
            self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":new}).status_code,400)
            self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":other}).status_code,400)
            self.assertEqual(http.post("/api/device/register",json={"app":"premium","device_key":old}).status_code,400)
            self.assertEqual(http.get("/api/device/"+unrelated["id"],headers={"Authorization":"Bearer "+other}).status_code,400)
            self.assertEqual(http.post("/api/device/"+unrelated["id"]+"/recovery-code",headers={"Authorization":"Bearer "+other}).status_code,400)
            headers = {"Authorization":"Bearer "+new}
            payload = {"app":"pro","mac":unrelated["mac"],"recovery_code":other_code}
            self.assertEqual(http.post("/api/device/recover",json=payload,headers=headers).status_code,400)
            self.assertEqual(devices.register(db,"pro",other)["id"],unrelated["id"])
            issued = http.post("/api/device/"+source["id"]+"/recovery-code",headers={"Authorization":"Bearer "+old})
            self.assertEqual(issued.status_code,200)
            payload = {"app":"pro","mac":source["mac"],"recovery_code":issued.json["recovery_code"]}
            result = http.post("/api/device/recover",json=payload,headers=headers)
            self.assertEqual(result.status_code,429)
            self.assertEqual(result.headers["Retry-After"],"60")
            clock[0] += 60
            result = http.post("/api/device/recover",json=payload,headers=headers)
            self.assertEqual(result.status_code,200)
            self.assertEqual(result.json["id"],source["id"])
            self.assertEqual(devices.status(db,source["id"],new)["expires_at"],initial["expires_at"])
            http = create_device_app(db,recovery_installation_id=source["id"]).test_client()
            self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":new}).json["id"],source["id"])
            self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":old}).status_code,400)
            self.assertEqual(http.get("/api/device/"+source["id"],headers=headers).json["expires_at"],initial["expires_at"])
            self.assertEqual(len(list(db.collection("installations").stream())),2)
            with self.assertRaises(RuntimeError):
                create_device_app(db,recovery_installation_id="invalid")
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_verified_list_binding_is_unique_and_requires_active_license(self):
        import firestore_devices as devices
        db = firestore.Client(project="demo-list-binding-"+uuid.uuid4().hex[:10])
        try:
            old, other = secrets.token_hex(32), secrets.token_hex(32)
            first = devices.register(db,"pro",old)
            second = devices.register(db,"pro",other)
            subject = secrets.token_hex(32)
            with self.assertRaises(devices.DeviceError):
                devices.bind_verified_list_subject(db,first["id"],old,"provider_test",subject)
            devices.trial(db,first["id"],old)
            devices.trial(db,second["id"],other)
            with self.assertRaises(devices.DeviceError):
                devices.bind_verified_list_subject(db,first["id"],other,"provider_test",subject)
            self.assertEqual(devices.bind_verified_list_subject(db,first["id"],old,"provider_test",subject),{"ok":True})
            self.assertEqual(devices.bind_verified_list_subject(db,first["id"],old,"provider_test",subject),{"ok":True})
            with self.assertRaises(devices.DeviceError):
                devices.bind_verified_list_subject(db,second["id"],other,"provider_test",subject)
            self.assertEqual(devices.bind_verified_list_subject(db,second["id"],other,"another_provider",subject),{"ok":True})
            http = create_device_app(db).test_client()
            self.assertIn(http.post("/api/device/"+first["id"]+"/verified-list-binding",json={"provider":"provider_test","subject":subject},headers={"Authorization":"Bearer "+old}).status_code,(404,405))
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_verified_provider_recovery_preserves_license_and_rejects_collisions(self):
        import firestore_devices as devices
        db = firestore.Client(project="demo-provider-recovery-"+uuid.uuid4().hex[:10])
        try:
            old, new, occupied, another = [secrets.token_hex(32) for _ in range(4)]
            source = devices.register(db,"pro",old)
            devices.register(db,"pro",occupied)
            initial = devices.trial(db,source["id"],old)
            subject = secrets.token_hex(32)
            devices.bind_verified_list_subject(db,source["id"],old,"provider_test",subject)
            recovery_code = devices.issue_recovery_secret(db,source["id"],old)["recovery_code"]
            for app, provider, proof, key in (
                ("premium","provider_test",subject,new),
                ("pro","wrong_provider",subject,new),
                ("pro","provider_test",secrets.token_hex(32),new),
                ("pro","provider_test",subject,occupied)):
                with self.assertRaises(devices.DeviceError):
                    devices.recover_verified_list_subject(db,app,provider,proof,key)
            doc = db.collection("installations").document(source["id"])
            before = doc.get().to_dict()
            result = devices.recover_verified_list_subject(db,"pro","provider_test",subject,new)
            self.assertEqual(result,{"id":source["id"],"mac":source["mac"],"app":"pro"})
            self.assertEqual(devices.recover_verified_list_subject(db,"pro","provider_test",subject,new),result)
            after = doc.get().to_dict()
            for field in ("mac","owner_id","created_at","trial_started_at","expires_at","license_kind"):
                self.assertEqual(after[field],before[field])
            self.assertEqual(devices.status(db,source["id"],new)["expires_at"],initial["expires_at"])
            with self.assertRaises(devices.DeviceError):
                devices.redeem_recovery_secret(db,"pro",source["mac"],recovery_code,another)
            with self.assertRaises(devices.DeviceError):
                devices.register(db,"pro",old)
            with self.assertRaises(devices.DeviceError):
                devices.trial(db,source["id"],new)
            doc.update({"blocked":True})
            with self.assertRaises(devices.DeviceError):
                devices.recover_verified_list_subject(db,"pro","provider_test",subject,another)
            http = create_device_app(db).test_client()
            self.assertIn(http.post("/api/device/recover-list",json={"app":"pro","provider":"provider_test","subject":subject},headers={"Authorization":"Bearer "+another}).status_code,(404,405))
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_clean_installations_get_unique_stable_macs_and_independent_trials(self):
        db = firestore.Client(project="demo-first-install-"+uuid.uuid4().hex[:10])
        try:
            http = create_device_app(db).test_client()
            self.assertTrue(http.get("/api/device/portal-config").json["automatic_registration_enabled"])
            keys = [secrets.token_hex(32) for _ in range(2)]
            records = []
            for key in keys:
                payload = {"app":"pro","device_key":key}
                created = http.post("/api/device/register",json=payload)
                self.assertEqual(created.status_code,201)
                record = created.json
                self.assertRegex(record["mac"],r"^02(?::[0-9A-F]{2}){5}$")
                records.append(record)
                path = "/api/device/"+record["id"]
                headers = {"Authorization":"Bearer "+key}
                state = http.get(path,headers=headers)
                self.assertEqual(state.status_code,200)
                self.assertEqual(state.json["mac"],record["mac"])
                self.assertFalse(state.json["active"])
                self.assertTrue(state.json["trial_available"])
                again = http.post("/api/device/register",json=payload)
                self.assertEqual(again.status_code,201)
                self.assertEqual(again.json["id"],record["id"])
                self.assertEqual(again.json["mac"],record["mac"])
            self.assertNotEqual(records[0]["id"],records[1]["id"])
            self.assertNotEqual(records[0]["mac"],records[1]["mac"])
            first_path = "/api/device/"+records[0]["id"]
            second_path = "/api/device/"+records[1]["id"]
            first_headers = {"Authorization":"Bearer "+keys[0]}
            second_headers = {"Authorization":"Bearer "+keys[1]}
            self.assertNotEqual(http.get(first_path,headers=second_headers).status_code,200)
            # Simulate the next admission window without changing production limits.
            http = create_device_app(db).test_client()
            trial = http.post(first_path+"/trial",headers=first_headers)
            self.assertEqual(trial.status_code,200)
            self.assertEqual(trial.json["expires_at"]-trial.json["server_time"],3*86400)
            self.assertEqual(http.post(first_path+"/trial",headers=first_headers).status_code,400)
            restarted = create_device_app(db).test_client()
            self.assertEqual(restarted.get(first_path,headers=first_headers).json["mac"],records[0]["mac"])
            self.assertTrue(restarted.get(second_path,headers=second_headers).json["trial_available"])
            self.assertFalse(restarted.get(second_path,headers=second_headers).json["active"])
            private = create_device_app(db,persistent=True,recovery_installation_id=records[0]["id"],private_recovery_preview=True).test_client()
            self.assertFalse(private.get("/api/device/portal-config").json["automatic_registration_enabled"])
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_app_check_registration_preview_rejects_before_database_write(self):
        from firestore_app_check import AppCheckDenied
        from unittest.mock import Mock
        db = firestore.Client(project="demo-appcheck-"+uuid.uuid4().hex[:10])
        try:
            def verify(token):
                if token != "valid-test-token":
                    raise AppCheckDenied("App verification rejected")
                return True
            verifier = Mock(side_effect=verify)
            http = create_device_app(db,app_check_verifier=verifier).test_client()
            config = http.get("/api/device/portal-config").json
            self.assertTrue(config["app_check_registration_required"])
            self.assertTrue(config["automatic_registration_enabled"])
            self.assertFalse(config["restricted_enrollment_enabled"])
            self.assertFalse(create_device_app(db).test_client().get("/api/device/portal-config").json["app_check_registration_required"])
            with self.assertRaises(RuntimeError):
                create_device_app(db,persistent=True,enrollment_hash="a"*64,app_check_verifier=verifier)
            with self.assertRaises(RuntimeError):
                create_device_app(db,app_check_verifier=False)
            payload = {"app":"pro","device_key":secrets.token_hex(32)}
            response = http.post("/api/device/register",json=payload)
            self.assertEqual(response.status_code,403)
            response = http.post("/api/device/register",json=payload,headers={"X-Firebase-AppCheck":"invalid"})
            self.assertEqual(response.status_code,403)
            response = http.post("/api/device/register",json={**payload,"app":"premium"},headers={"X-Firebase-AppCheck":"valid-test-token"})
            self.assertEqual(response.status_code,403)
            self.assertEqual(list(db.collection("installations").stream()),[])
            self.assertEqual(list(db.collection("device_request_limits").stream()),[])
            response = http.post("/api/device/register",json=payload,headers={"X-Firebase-AppCheck":"valid-test-token"})
            self.assertEqual(response.status_code,201)
            self.assertRegex(response.json["mac"],r"^02(?::[0-9A-F]{2}){5}$")
            self.assertEqual(len(list(db.collection("installations").stream())),1)
            self.assertEqual(verifier.call_count,3)
            state = http.get("/api/device/"+response.json["id"],headers={"Authorization":"Bearer "+payload["device_key"]})
            self.assertEqual(state.status_code,200)
            self.assertEqual(state.json["mac"],response.json["mac"])
            self.assertTrue(state.json["trial_available"])
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_device_only(self):
        db = firestore.Client(project="demo-surface-"+uuid.uuid4().hex[:10])
        try:
            http = create_device_app(db).test_client()
            for path in ("/api/login", "/api/admin/apps", "/api/panels", "/api/wallet", "/api/support/history"):
                for method in ("GET", "POST"):
                    self.assertEqual(http.open(path, method=method).status_code,404)
            key = secrets.token_hex(32)
            r = http.post("/api/device/register",json={"app":"pro","device_key":key})
            self.assertEqual(r.status_code,201)
            path="/api/device/"+r.json["id"]
            self.assertEqual(http.get(path).status_code,400)
            headers={"Authorization":"Bearer "+key}
            self.assertFalse(http.get(path,headers=headers).json["active"])
            self.assertTrue(http.post(path+"/trial",headers=headers).json["active"])
            self.assertEqual(http.post(path+"/trial",headers=headers).status_code,400)
            self.assertEqual(http.get(path,headers=headers).headers["Cache-Control"],"no-store")
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()


    def test_reinstallation_generates_new_mac_without_granting_trial(self):
        from firestore_devices import register, DeviceError, status, trial
        db = firestore.Client(project="demo-hint-"+uuid.uuid4().hex[:10])
        try:
            key = secrets.token_hex(32)
            hint = secrets.token_hex(32)
            first = register(db,"pro",key,registration_hint=hint)
            self.assertEqual(register(db,"pro",key,registration_hint=hint),first)
            new_key = secrets.token_hex(32)
            second = register(db,"pro",new_key,registration_hint=hint)
            self.assertNotEqual(first["mac"],second["mac"])
            self.assertEqual(register(db,"pro",new_key,registration_hint=hint),second)
            self.assertEqual(len(list(db.collection("installations").stream())),2)
            self.assertEqual(len(list(db.collection("device_macs").stream())),2)
            self.assertEqual(len(list(db.collection("registration_hint_index").stream())),1)
            for installation, secret in ((first,key),(second,new_key)):
                current = status(db,installation["id"],secret)
                self.assertFalse(current["active"])
                self.assertFalse(current["trial_available"])
                with self.assertRaises(DeviceError):
                    trial(db,installation["id"],secret)
            self.assertTrue(db.collection("installations").document(second["id"]).get().to_dict()["repeat_registration"])
            self.assertFalse(db.collection("installations").document(first["id"]).get().to_dict()["repeat_registration"])
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()


    def test_first_registration_trial_preview_has_fixed_deadline(self):
        from firestore_devices import register, status, trial, DeviceError
        db = firestore.Client(project="demo-trialhint-"+uuid.uuid4().hex[:10])
        try:
            key = secrets.token_hex(32)
            hint = secrets.token_hex(32)
            with patch("firestore_devices.time") as clock:
                clock.time.return_value = 1700000000
                first = register(db,"pro",key,registration_hint=hint,registration_trial_preview=True)
                state = status(db,first["id"],key)
                self.assertTrue(state["active"])
                self.assertEqual(state["expires_at"],1700000000+3*86400)
            with patch("firestore_devices.time") as clock:
                clock.time.return_value = 1700003600
                self.assertEqual(register(db,"pro",key,registration_hint=hint,registration_trial_preview=True),first)
                self.assertEqual(status(db,first["id"],key)["expires_at"],1700000000+3*86400)
                new_key = secrets.token_hex(32)
                second = register(db,"pro",new_key,registration_hint=hint,registration_trial_preview=True)
                self.assertNotEqual(first["mac"],second["mac"])
                self.assertFalse(status(db,second["id"],new_key)["active"])
                with self.assertRaises(DeviceError):
                    trial(db,second["id"],new_key)
            with patch("firestore_devices.time") as clock:
                clock.time.return_value = 1700000000+3*86400
                self.assertFalse(status(db,first["id"],key)["active"])
                with self.assertRaises(DeviceError):
                    trial(db,first["id"],key)
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()


    def test_scoped_pilot_trial_grants_only_once_to_authenticated_mac(self):
        from firestore_devices import register, scoped_pilot_trial_status, DeviceError
        db = firestore.Client(project="demo-scopedtrial-"+uuid.uuid4().hex[:10])
        try:
            key, other_key = secrets.token_hex(32), secrets.token_hex(32)
            first = register(db,"pro",key,registration_hint=secrets.token_hex(32))
            other = register(db,"pro",other_key,registration_hint=secrets.token_hex(32))
            with self.assertRaises(DeviceError):
                scoped_pilot_trial_status(db,first["id"],other_key,first["mac"])
            self.assertFalse(scoped_pilot_trial_status(db,other["id"],other_key,first["mac"])["active"])
            with patch("firestore_devices.time") as clock:
                clock.time.return_value = 1700000000
                granted = scoped_pilot_trial_status(db,first["id"],key,first["mac"])
                self.assertTrue(granted["active"])
                self.assertEqual(granted["expires_at"],1700000000+3*86400)
                clock.time.return_value += 3600
                self.assertEqual(scoped_pilot_trial_status(db,first["id"],key,first["mac"])["expires_at"],granted["expires_at"])
                self.assertFalse(scoped_pilot_trial_status(db,other["id"],other_key,other["mac"])["active"])
                clock.time.return_value = granted["expires_at"]
                self.assertFalse(scoped_pilot_trial_status(db,first["id"],key,first["mac"])["active"])
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()


    def test_clean_install_pilot_automatically_grants_single_trial(self):
        from firestore_devices import register, status, DeviceError
        db = firestore.Client(project="demo-cleantrial-"+uuid.uuid4().hex[:10])
        try:
            hint = secrets.token_hex(32)
            key = secrets.token_hex(32)
            with self.assertRaises(DeviceError):
                register(db,"pro",key,registration_hint=hint,clean_install_pilot=True)
            db.collection("system").document("homologation_guard").set({"purpose":"iveplay-homologation","project":"iveplay","database":"(default)","synthetic_data_only":True})
            old_key = secrets.token_hex(32)
            old = register(db,"pro",old_key,registration_hint=hint)
            self.assertFalse(status(db,old["id"],old_key)["active"])
            with patch("firestore_devices.time") as clock:
                clock.time.return_value = 1700000000
                fresh = register(db,"pro",key,registration_hint=hint,clean_install_pilot=True)
                self.assertNotEqual(old["mac"],fresh["mac"])
                granted = status(db,fresh["id"],key)
                self.assertTrue(granted["active"])
                self.assertEqual(granted["expires_at"],1700000000+3*86400)
                clock.time.return_value += 3600
                self.assertEqual(register(db,"pro",key,registration_hint=hint,clean_install_pilot=True),fresh)
                self.assertEqual(status(db,fresh["id"],key)["expires_at"],granted["expires_at"])
                for next_hint in (hint,secrets.token_hex(32)):
                    next_key=secrets.token_hex(32)
                    next_device=register(db,"pro",next_key,registration_hint=next_hint,clean_install_pilot=True)
                    self.assertFalse(status(db,next_device["id"],next_key)["active"])
                clock.time.return_value = granted["expires_at"]
                self.assertFalse(status(db,fresh["id"],key)["active"])
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()


    def test_second_clean_install_pilot_preserves_history_and_blocks_previous(self):
        from firestore_devices import register, status
        db = firestore.Client(project="demo-repeatclean-"+uuid.uuid4().hex[:10])
        try:
            db.collection("system").document("homologation_guard").set({"purpose":"iveplay-homologation","project":"iveplay","database":"(default)","synthetic_data_only":True})
            hint=secrets.token_hex(32)
            first_key=secrets.token_hex(32)
            second_key=secrets.token_hex(32)
            with patch("firestore_devices.time") as clock:
                clock.time.return_value=1700000000
                first=register(db,"pro",first_key,registration_hint=hint,clean_install_pilot=True)
                self.assertTrue(status(db,first["id"],first_key)["active"])
                clock.time.return_value+=3600
                other_key=secrets.token_hex(32)
                other=register(db,"pro",other_key,registration_hint=secrets.token_hex(32),clean_install_pilot=True,repeat_clean_pilot=True)
                self.assertFalse(status(db,other["id"],other_key)["active"])
                second=register(db,"pro",second_key,registration_hint=hint,clean_install_pilot=True,repeat_clean_pilot=True)
                self.assertNotEqual(first["mac"],second["mac"])
                self.assertTrue(status(db,second["id"],second_key)["active"])
                self.assertEqual(status(db,second["id"],second_key)["expires_at"],1700003600+3*86400)
                self.assertFalse(status(db,first["id"],first_key)["active"])
                self.assertEqual(db.collection("installations").document(first["id"]).get().to_dict()["expires_at"],1700000000+3*86400)
                self.assertEqual(register(db,"pro",second_key,registration_hint=hint,clean_install_pilot=True,repeat_clean_pilot=True),second)
                third_key=secrets.token_hex(32)
                third=register(db,"pro",third_key,registration_hint=hint,clean_install_pilot=True,repeat_clean_pilot=True)
                self.assertFalse(status(db,third["id"],third_key)["active"])
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()
