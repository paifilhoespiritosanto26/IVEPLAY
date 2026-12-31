"""Exercise the APK's exact HTTP sequence. Two local stores and a simulated Pix only."""
import os
import time
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch
from flask import Flask
from google.cloud import firestore

import catalog_checkout
import commercial_checkout_mount
import firestore_auth as auth
import firestore_device_surface
import firestore_devices as devices
import panel_hosting_entrypoint
import stream_mobile
import test_commercial_mp_pix


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"), "emulator required")
class CatalogCheckout(unittest.TestCase):
    def setUp(self):
        self.panel = Flask("catalog")
        self.a = firestore.Client(project="demo-source-" + uuid.uuid4().hex[:8])
        self.b = firestore.Client(project="demo-target-" + uuid.uuid4().hex[:8])
        for client in (self.a, self.b):
            self.addCleanup(client.close)
        source = SimpleNamespace(collection=self.a.collection, transaction=self.a.transaction,
            project="iveplay", _database_string="projects/iveplay/databases/(default)")
        self.owner, self.seller = "a"*32, "b"*32
        for db, root in ((self.a,self.owner),(self.b,self.seller)):
            auth.ref(db,"system","super_admin").set({"account_id":root})
            auth.ref(db,"accounts",root).set(dict(id=root, role="super_admin", status="active",
                parent_id=None, source="commercial_bootstrap_v1" if db is self.b else "panel"))
        auth.ref(self.b,"commercial_wallets",self.seller).set(dict(seller_id=self.seller,
            currency="BRL",environment="production",available_cents=0,reserved_cents=0,revision=0))
        auth.ref(self.b,"credit_wallets",self.seller).set(dict(account_id=self.seller,balance=0))
        # The hosted catalog remains usable after the old pilot has run out.
        auth.ref(self.a,"system","private_pilot_budget_v1").set(dict(enabled=True,remaining=0))
        auth.ref(self.a,"system","homologation_guard").set(dict(purpose="iveplay-homologation",
            project="iveplay",database="(default)",synthetic_data_only=True))
        auth.ref(self.b,"system","commercial_guard").set(dict(purpose="iveplay-commercial",
            project=self.b.project,database="(default)",synthetic_data_only=False))
        self.enterContext(patch.dict(os.environ, IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED="yes",
            IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED="yes", IVEPLAY_COMMERCIAL_CHECKOUT_ENABLED="yes",
            IVEPLAY_PANEL_MAC_PORTAL_ENABLED="yes", IVEPLAY_PRIVATE_MULTI_APP_REGISTRATION="yes",
            IVEPLAY_PANEL_DEVICE_API_ENABLED="yes", IVEPLAY_PRIVATE_REGISTRATION_ONLY="yes",
            IVEPLAY_INBOX_PANEL_FOUNDER_ID=self.owner, IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID=self.seller,
            IVEPLAY_FOUNDER_SALE_INBOX="yes", IVEPLAY_MP_FOUNDER_CHECKOUT="yes",
            MP_PRODUCTION_ACCESS_TOKEN="APP_USR-fictional", MP_PRODUCTION_SELLER_ID="123",
            MP_PRODUCTION_WEBHOOK_SECRET="fictional-local-test", IVEPLAY_MP_RESELLER_CHECKOUT="yes"))
        self.enterContext(patch("mac_commercial_checkout_repository.verify_commercial_configuration",
                                return_value=(self.b.project,"(default)")))
        for name in ("commercial_checkout_http.enabled", "commercial_checkout_mount.enabled",
                     "firestore_device_surface.PersistentPilotBudget.reserve",
                     "firestore_device_surface.PilotBudget.reserve"):
            self.enterContext(patch(name,return_value=True))
        self.enterContext(patch("firestore_device_surface.reserve",return_value=(True,0)))
        verify = lambda token: token == "verified"
        app = firestore_device_surface._build_device_app(source, persistent=True,
            enrollment_hash=None, private=True, registration_only=True, app_check_verifier=verify,
            extra_app_verifiers={p:verify for p in devices.APPS}, original_pilot_verifier=verify)
        self.device_app = app
        with patch("firestore_device_surface.create_private_device_app",return_value=app):
            panel_hosting_entrypoint._attach_mac_portal(self.panel,source)
        self.panel.extensions["iveplay_commercial_scheduler"]=SimpleNamespace(client=self.b,ready=lambda:True)
        self.assertTrue(commercial_checkout_mount.attach_commercial_checkout(self.panel))
        self.http=self.panel.test_client()
        self.pix=test_commercial_mp_pix.DirectPix()
        self.pix.setUp()
        self.enterContext(patch("mp_activation.authorized_api",return_value=self.pix.api))
        self.notice=self.enterContext(patch("mp_sale_notice.deliver"))
        self.enterContext(patch("http.client.HTTPSConnection",side_effect=AssertionError("No provider I/O")))
        self.key="c"*64

    def test_existing_commercial_customer_without_local_registration(self):
        import panel_registry
        self.enterContext(patch.dict(os.environ,RENDER_SERVICE_ID=panel_registry.SERVICE))
        self.device_app.extensions["commercial_only_status"]=(
            lambda ident,key:catalog_checkout.legacy_commercial_status(self.panel,ident,key))
        ident="4"*32
        remote=auth.ref(self.b,"installations",ident)
        local=auth.ref(self.a,"installations",ident)
        row=dict(id=ident,app="premium",mac="02:12:34:56:78:90",owner_id=self.seller,
                 license_kind="paid",key_hash=devices.digest(self.key),blocked=False,
                 expires_at=int(time.time())+3600)
        remote.set(row)
        before=remote.get().update_time
        def check(key=self.key, path=""):
            return self.http.get("/api/device/"+ident+path, headers={"Authorization":"Bearer "+key})
        self.assertEqual(check("f"*64).status_code,400)
        self.assertTrue(check().json["active"])
        self.assertEqual(check(path="/streaming-offer").status_code,200)
        self.assertFalse(local.get().exists)
        self.assertEqual(before,remote.get().update_time)
        remote.update({"blocked":True})
        self.assertEqual(check().status_code,400)
        remote.update({"blocked":False,"expires_at":int(time.time())-60})
        self.assertFalse(check().json["active"])
        remote.set(row)
        local.set(dict(row,key_hash=devices.digest("d"*64)))
        self.assertEqual(check().status_code,400)

    def register(self, product="premium"):
        body=dict(app=product,device_key=self.key,device_hint="f"*64)
        # A second key on the same Android installation must not get another trial.
        devices.register(self.a,product,"d"*64,registration_hint=body["device_hint"],catalog_trial=True)
        headers={"X-Firebase-AppCheck":"verified"}
        if product=="original":
            headers["X-IVEPLAY-Pilot"]="originalpilot"
        result=self.http.post("/api/device/register",json=body,headers=headers)
        self.assertEqual(result.status_code,201)
        self.ident=result.json["id"]
        self.mac=result.json["mac"]
        self.local=auth.ref(self.a,"installations",self.ident)
        self.remote=auth.ref(self.b,"installations",self.ident)
        self.assertFalse(self.status()["active"])
        self.assertFalse(self.remote.get().exists)

    def status(self):
        result=self.http.get("/api/device/"+self.ident,headers={"Authorization":"Bearer "+self.key})
        self.assertEqual(result.status_code,200)
        return result.json

    def post(self, action, token=None, **data):
        if action!="redeem":
            data["installation_id"]=self.ident
        return self.http.post("/api/commercial/mac/"+action,json=data,
            headers={"Authorization":"Bearer "+(token or self.key)})

    def ticket(self):
        r=self.post("ticket")
        self.assertEqual(r.status_code,201,r.json)
        token=r.json["ticket"]
        self.assertEqual(r.json["portal_path"],"/commercial-activation#"+token)
        self.assertRegex(token,"^[0-9a-zA-Z_-]{43}$")
        return token

    def test_four_players_one_use_ticket_without_grant(self):
        for product in sorted(devices.APPS):
            with self.subTest(product=product):
                self.register(product)
                original=self.local.get().to_dict()
                old=self.ticket()
                new=self.ticket()
                self.assertEqual(self.post("redeem",ticket=old).status_code,409)
                session=self.post("redeem",ticket=new).json["checkout_token"]
                self.assertEqual(self.post("redeem",ticket=new).status_code,409)
                info=self.post("mp-status",session).json
                self.assertEqual((info["status"],info["mac"]),("ready",self.mac))
                self.assertEqual(info.get("choice"), "open")
                self.assertFalse(self.status()["active"])
                target=self.remote.get().to_dict()
                self.assertEqual((target["license_kind"],target["expires_at"],target["owner_id"]),
                                 ("unknown",None,self.seller))
                self.assertNotIn(self.key,str(target))
                self.assertNotIn("registration_hint_index_id",target)
                self.assertEqual(original,self.local.get().to_dict())
                self.assertFalse(self.pix.calls)

    def test_simulated_payment_visible_in_premium_and_streaming(self):
        self.register()
        session=self.post("redeem",ticket=self.ticket()).json["checkout_token"]
        pix=self.post("mp-checkout",session,months=3,email="test@example.org")
        self.assertEqual(pix.json["pix_code"],self.pix.code)
        self.assertFalse(self.status()["active"])
        self.pix.order.update(status="processed",status_detail="accredited",total_paid_amount="5.00")
        self.pix.payment.update(status="processed",status_detail="accredited",paid_amount="5.00")
        self.assertEqual(self.post("mp-status",session).json["status"],"fulfilled")
        self.notice.assert_called_once()
        state=self.status()
        self.assertTrue(state["active"])
        self.assertEqual((state["license_kind"],state["mac"]),("paid",self.mac))
        self.assertIsNone(self.local.get().to_dict()["expires_at"])
        with self.panel.app_context():
            @firestore.transactional
            def check(tx):
                return stream_mobile.eligible(self.a,tx,self.ident,devices.digest(self.key),int(time.time()))
            owner,row=check(self.a.transaction())
            self.assertEqual((owner,row["mac"]),(self.owner,self.mac))
        self.local.update({"blocked":True})
        self.assertFalse(self.status()["active"])
        self.assertEqual(self.post("device-status").status_code,409)
        self.assertEqual(self.post("ticket").status_code,409)

    def check_three_days(self, product, pilot=False):
        # Only the device clock moves. The simulated payment happens at present time.
        end=int(time.time())-3
        start=end-72*3600
        body=dict(app=product,device_key=self.key,device_hint="a"*64)
        headers={"X-Firebase-AppCheck":"verified"}
        if pilot:
            headers["X-IVEPLAY-Pilot"]="originalpilot"
        def register(key):
            result=self.http.post("/api/device/register",json=dict(body,device_key=key),headers=headers)
            self.assertEqual(result.status_code,201)
            return result.json
        with patch.object(devices,"time") as clock:
            clock.time.return_value=start
            initial=register(self.key)
            self.ident,self.mac=initial["id"],initial["mac"]
            first=self.status()
            self.assertEqual((first["app"],first["mac"],first["license_kind"]),(product,self.mac,"trial"))
            self.assertTrue(first["active"] and first["trial_used"])
            self.assertEqual(first["expires_at"]-first["server_time"],259200)
            clock.time.return_value=end-1
            self.assertEqual(register(self.key)["id"],self.ident)
            last=self.status()
            self.assertTrue(last["active"])
            self.assertEqual(last["expires_at"],end)
            clock.time.return_value=end
            expired=self.status()
            self.assertFalse(expired["active"] or expired["trial_available"])
            self.assertTrue(expired["trial_used"])
            self.assertEqual(expired["mac"],self.mac)
        self.assertFalse(self.status()["active"])
        repeat=register("d"*64)
        self.assertNotEqual(repeat["id"],self.ident)
        check=self.http.get("/api/device/"+repeat["id"],headers={"Authorization":"Bearer "+"d"*64})
        self.assertEqual(check.status_code,200)
        self.assertFalse(check.json["active"] or check.json["trial_available"])
        self.assertFalse(self.pix.calls)
        session=self.post("redeem",ticket=self.ticket()).json["checkout_token"]
        self.assertEqual(self.post("mp-checkout",session,months=3,email="test@example.org").json["pix_code"],self.pix.code)
        self.assertFalse(self.status()["active"])
        self.pix.order.update(status="processed",status_detail="accredited",total_paid_amount="5.00")
        self.pix.payment.update(status="processed",status_detail="accredited",paid_amount="5.00")
        self.assertEqual(self.post("mp-status",session).json["status"],"fulfilled")
        paid=self.status()
        self.assertTrue(paid["active"])
        self.assertEqual((paid["app"],paid["mac"],paid["license_kind"]),(product,self.mac,"paid"))
        self.assertEqual(auth.ref(self.a,"installations",self.ident).get().to_dict()["expires_at"],end)

    def test_original_three_days_and_paid_activation(self):
        self.check_three_days("original")

    def test_original_pilot_three_days_and_paid_activation(self):
        self.check_three_days("original",pilot=True)

    def test_pro_three_days_and_paid_activation(self):
        self.check_three_days("pro")

    def test_premium_three_days_and_paid_activation(self):
        self.check_three_days("premium")

    def test_ultra_hd_three_days_and_paid_activation(self):
        self.check_three_days("ultra_hd")

    def test_first_install_keeps_its_trial_and_can_open_checkout(self):
        body=dict(app="premium",device_key=self.key,device_hint="f"*64)
        result=self.http.post("/api/device/register",json=body,headers={"X-Firebase-AppCheck":"verified"})
        self.assertEqual(result.status_code,201)
        self.ident=result.json["id"]
        initial=self.status()
        self.assertTrue(initial["active"])
        self.assertEqual(initial["license_kind"],"trial")
        self.ticket()
        self.assertEqual(self.status()["expires_at"],initial["expires_at"])
        self.assertFalse(self.post("device-status").json["active"])
        self.assertFalse(self.pix.calls)

    def test_wallet_check_and_ticket_creation_are_atomic(self):
        self.register()
        wallet=auth.ref(self.b,"commercial_wallets",self.seller)
        wallet.update({"environment":"sandbox"})
        self.assertEqual(self.post("ticket").status_code,409)
        self.assertFalse(self.remote.get().exists)
        self.assertFalse(any(i.get().exists for i in catalog_checkout.indexes(self.b,self.local.get().to_dict())))
        wallet.update({"environment":"production"})
        self.ticket()

    def test_no_reassignment_or_invalid_credentials(self):
        self.register()
        self.assertEqual(self.post("ticket","e"*64).status_code,409)
        self.assertEqual(self.post("ticket",owner_id=self.seller).status_code,409)
        original=self.local.get().to_dict()
        for values in ({"blocked":True},{"archived_at":1},{"retired":True},{"owner_id":"another"},
                       {"recovery_pending":True},{"license_kind":"founder_permanent"},
                       {"registration_hint_index_id":"c"*64},{"referral_code":"other"}):
            self.local.update(values)
            self.assertEqual(self.post("ticket").status_code,409)
            self.local.set(original)
        with patch.dict(os.environ,IVEPLAY_INBOX_PANEL_FOUNDER_ID="another"):
            self.assertEqual(self.post("ticket").status_code,409)
        with patch.dict(os.environ,IVEPLAY_MP_FOUNDER_CHECKOUT="no"):
            self.assertEqual(self.post("ticket").status_code,409)
        self.assertFalse(self.remote.get().exists)
        for doc in catalog_checkout.indexes(self.b,original):
            doc.set({"id":"other"})
            self.assertEqual(self.post("ticket").status_code,409)
            self.assertFalse(self.remote.get().exists)
            self.assertEqual(doc.get().to_dict(),{"id":"other"})
            doc.delete()
        occupied=dict(original,key_hash="0"*64,owner_id="other")
        self.remote.set(occupied)
        self.assertEqual(self.post("ticket").status_code,409)
        self.assertEqual(self.remote.get().to_dict(),occupied)

    def test_revocation_seller_and_mac_changes(self):
        self.register()
        token=self.ticket()
        self.remote.update({"owner_id":"another"})
        self.assertEqual(self.post("redeem",ticket=token).status_code,409)
        self.remote.update({"owner_id":self.seller})
        session=self.post("redeem",ticket=token).json["checkout_token"]
        self.remote.update({"mac":"02:01:23:45:67:89","license_kind":"paid","expires_at":int(time.time())+600})
        self.assertFalse(self.status()["active"])
        self.remote.update({"mac":self.mac})
        next(catalog_checkout.indexes(self.a,self.local.get().to_dict())).update({"revoked":True})
        self.assertFalse(self.status()["active"])
        self.assertEqual(self.post("mp-checkout",session,months=3,email="test@example.org").status_code,409)
        self.assertFalse(self.pix.calls)

    def test_scoped_trial_check_is_read_only_and_redacted(self):
        from catalog_trial_check import run
        self.register()
        repo=self.panel.extensions["iveplay_commercial_checkout"].extensions["iveplay_catalog_status"].__self__
        index=devices.digest("premium:"+self.mac)
        row=self.local.get().to_dict()
        now=int(time.time())
        for seconds in (-1,960):
            with patch.dict(os.environ,IVEPLAY_CATALOG_TRIAL_CHECK=f"{now+seconds}:{index}"), \
                 patch("catalog_trial_check.inspect") as inspect:
                run(repo)
                inspect.assert_not_called()
        with patch.dict(os.environ,IVEPLAY_CATALOG_TRIAL_CHECK=f"{now+300}:{index}"), \
             self.assertLogs("catalog_trial_check",level="WARNING") as log:
            run(repo)
            marker=auth.ref(self.a,"registration_hint_index",row["registration_hint_index_id"])
            marker.update({"trial_started_at":now-270000,"trial_expires_at":now-10800})
            run(repo)
            marker.set({"app":"premium"})
            run(repo)
            other=auth.ref(self.a,"device_keys",devices.digest("premium:"+devices.digest("d"*64)))
            auth.ref(self.a,"installations",other.get().to_dict()["id"]).update({
                "license_kind":None,"trial_started_at":None,"expires_at":None})
            run(repo)
        for history,output in zip(("trial_running","trial_expired","other_history","no_trial_recorded"),log.output,strict=True):
            self.assertIn("repeat=True history="+history,output)
            self.assertIn("linked=False channel_request=False monthly_request=False",output)
            for value in (index,self.ident,self.mac,self.key,row["registration_hint_index_id"]):
                self.assertNotIn(value,output)
        self.assertEqual(self.local.get().to_dict(),row)
        self.assertFalse(self.remote.get().exists)

    def legacy(self, product="premium"):
        hint="7"*64
        old=devices.register(self.a,product,"e"*64,registration_hint=hint)
        new=devices.register(self.a,product,self.key,registration_hint=hint,catalog_trial=True)
        self.ident,self.mac=new["id"],new["mac"]
        self.local=auth.ref(self.a,"installations",self.ident)
        self.remote=auth.ref(self.b,"installations",self.ident)
        self.marker=auth.ref(self.a,"registration_hint_index",self.local.get().to_dict()["registration_hint_index_id"])
        self.assertTrue(self.local.get().to_dict()["repeat_registration"])
        self.assertEqual(self.marker.get().to_dict(),{"app":product})
        return auth.ref(self.a,"installations",old["id"])

    def test_legacy_registration_first_trial_all_products(self):
        for product in sorted(devices.APPS):
            with self.subTest(product=product):
                prior=self.legacy(product)
                before=prior.get().to_dict()
                path="/api/device/"+self.ident
                self.assertEqual(self.http.get(path,headers={"Authorization":"Bearer "+"8"*64}).status_code,400)
                self.assertEqual(self.http.head(path,headers={"Authorization":"Bearer "+self.key}).status_code,200)
                self.assertIsNone(self.local.get().to_dict()["expires_at"])
                if product=="pro":
                    self.ticket()  # Unpaid portal access alone is not a license.
                first=self.status()
                self.assertTrue(first["active"])
                self.assertEqual((first["app"],first["mac"],first["license_kind"]),(product,self.mac,"trial"))
                self.assertEqual(first["expires_at"]-first["server_time"],259200)
                self.assertEqual(self.status()["expires_at"],first["expires_at"])
                self.assertEqual(self.marker.get().to_dict()["trial_expires_at"],first["expires_at"])
                self.assertEqual(before,prior.get().to_dict())
                old=self.http.get("/api/device/"+prior.id,headers={"Authorization":"Bearer "+"e"*64})
                self.assertFalse(old.json["active"])
                self.assertFalse(self.pix.calls)
                # Neither app expiry nor reinstall may start a new 72-hour period.
                self.local.update(dict(expires_at=1))
                self.assertFalse(self.status()["active"])
                self.assertEqual(self.local.get().to_dict()["expires_at"],1)

    def test_trial_refuses_ambiguous_or_ineligible_history(self):
        old=self.legacy()
        original=old.get().to_dict()
        for values in (dict(trial_started_at=42),dict(license_kind="paid"),dict(expires_at=1),
                       dict(blocked=True),dict(archived_at=42),dict(transferred_to="elsewhere"),
                       dict(retired=True),dict(recovery_pending=True)):
            old.update(values)
            self.assertFalse(self.status()["active"])
            old.set(original)
        with patch("commercial_browser_handoff.CommercialBrowserRepository._run",side_effect=RuntimeError):
            self.assertFalse(self.status()["active"])
        self.remote.set(dict(original,key_hash=devices.digest("6"*64)))
        self.assertFalse(self.status()["active"])
        self.remote.delete()
        self.local.update(dict(owner_id="reseller"))
        self.assertFalse(self.status()["active"])
        self.local.update(dict(owner_id=None))
        next(catalog_checkout.indexes(self.a,self.local.get().to_dict())).update({"revoked":True})
        self.assertFalse(self.status()["active"])
        self.assertEqual(self.marker.get().to_dict(),{"app":"premium"})

    def test_trial_after_lock_conflict_rechecks_device_and_shared_marker(self):
        from google.api_core.exceptions import Aborted
        from catalog_trials import start_missing
        prior=self.legacy()
        client=self.panel.extensions["iveplay_catalog_client"]
        original=client.transaction
        local=devices.status(self.a,self.ident,self.key)
        results=[]
        def conflict():
            results.append(True)
            if len(results)==1:
                raise ValueError("Commit aborted") from Aborted("Transaction lock timeout")
            return original()
        with patch.object(client,"transaction",side_effect=conflict):
            trial=start_missing(client,self.ident,self.key,local)
        self.assertEqual(len(results),2)
        self.assertTrue(trial["active"])
        self.assertEqual(trial["expires_at"],self.marker.get().to_dict()["trial_expires_at"])
        self.assertEqual(start_missing(client,self.ident,self.key,local)["expires_at"],trial["expires_at"])
        self.assertIsNone(prior.get().to_dict()["expires_at"])

    def test_simultaneous_consults_share_one_trial(self):
        from concurrent.futures import ThreadPoolExecutor
        old=self.legacy()
        def read(pair):
            ident,key=pair
            response=self.panel.test_client().get("/api/device/"+ident,headers={"Authorization":"Bearer "+key})
            self.assertEqual(response.status_code,200)
            return response.json["active"]
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(read,[(self.ident,self.key),(old.id,"e"*64)]))
        self.assertEqual(sum(results),1)
        records=[r.get().to_dict() for r in (self.local,old)]
        self.assertEqual(sum(r.get("license_kind")=="trial" for r in records),1)

    def test_check_old_mac_identifies_exactly_one_live_trial_for_diagnosis_only(self):
        import stream_inspection
        self.register()
        local=self.local.get().to_dict()
        ident=auth.ref(self.a,"device_keys",devices.digest("premium:"+devices.digest("d"*64))).get().to_dict()["id"]
        source=auth.ref(self.a,"installations",ident)
        with patch("stream_inspection.inspect_trial") as inspect:
            stream_inspection.inspect_active_trial(self.a,self.owner,local,int(time.time()))
            inspect.assert_called_once_with(self.a,self.owner,ident,"premium",source.get().to_dict()["mac"])
            source.update({"blocked":True})
            stream_inspection.inspect_active_trial(self.a,self.owner,local,int(time.time()))
            self.assertEqual(inspect.call_count,1)
        self.assertEqual(self.local.get().to_dict(),local)

    def test_operator_scoped_resume_only_moves_remaining_app_time(self):
        from catalog_trial_check import run
        self.register()
        first=auth.ref(self.a,"device_keys",devices.digest("premium:"+devices.digest("d"*64))).get().to_dict()["id"]
        source=auth.ref(self.a,"installations",first)
        original=source.get().to_dict()
        unchanged=self.local.get().to_dict()
        oldbox=stream_mobile.mailbox(self.a,first,"trial")
        oldbox.set({"order":"8"*32, "sealed":"unrelated-old-data"})
        approved=devices.digest(":".join([first,self.ident,"premium",self.mac]))
        now=int(time.time())
        for config in ("", str(now-1)+":"+approved,str(now+300)+":"+"0"*64):
            with patch.dict(os.environ,IVEPLAY_CATALOG_TRIAL_RESUME=config):
                self.assertFalse(self.status()["active"])
        repo=self.panel.extensions["iveplay_commercial_checkout"].extensions["iveplay_catalog_status"].__self__
        with patch.dict(os.environ,IVEPLAY_CATALOG_TRIAL_RESUME=str(now+600)+":"+approved,
                        IVEPLAY_CATALOG_TRIAL_CHECK=str(now+300)+":"+devices.digest("premium:"+self.mac)):
            with self.assertLogs("catalog_trial_check",level="WARNING") as log:
                run(repo)
            self.assertIn("resume_eligible=True",str(log.output))
            self.assertEqual(self.local.get().to_dict(),unchanged)
            self.assertEqual(source.get().to_dict(),original)
            path="/api/device/"+self.ident
            self.assertEqual(self.http.get(path,headers={"Authorization":"Bearer "+"3"*64}).status_code,400)
            self.assertEqual(self.http.head(path,headers={"Authorization":"Bearer "+self.key}).status_code,200)
            self.assertEqual(self.local.get().to_dict(),unchanged)
            for fields in (dict(license_kind="paid"),dict(blocked=True),dict(recovery_pending=True),
                           dict(owner_id="other"),dict(transferred_to="other"),dict(retired=True)):
                source.update(fields)
                self.assertFalse(self.status()["active"])
                source.set(original)
            status=self.status()
            self.assertTrue(status["active"])
            self.assertEqual((status["mac"],status["expires_at"]),(self.mac,original["expires_at"]))
            self.assertEqual(self.status()["expires_at"],original["expires_at"])
            self.assertEqual(self.local.get().to_dict()["trial_started_at"],original["trial_started_at"])
            self.assertFalse(devices.state(source.get().to_dict(),int(time.time()))["active"])
            self.assertEqual(oldbox.get().to_dict(),{"order":"8"*32,"sealed":"unrelated-old-data"})
            self.assertFalse(stream_mobile.mailbox(self.a,self.ident,"trial").get().exists)
            self.assertTrue(auth.ref(self.a,"audit_events","app_trial_"+self.ident).get().exists)
            self.assertFalse(self.pix.calls)
