import unittest
from unittest.mock import Mock, patch
from firestore_device_surface import create_private_device_app

class PrivateSurfaceTests(unittest.TestCase):
    def test_disabled_never_builds(self):
        with patch("firestore_private_preflight.private_configuration",side_effect=RuntimeError("disabled")), patch("firestore_device_surface._build_device_app") as build:
            with self.assertRaises(RuntimeError):
                create_private_device_app(Mock())
            build.assert_not_called()

    def test_invalid_database_never_builds(self):
        with patch("firestore_private_preflight.private_configuration",return_value="a"*64), patch("firestore_private_preflight.verify_private_database",side_effect=RuntimeError("invalid")), patch("firestore_device_surface._build_device_app") as build:
            with self.assertRaises(RuntimeError):
                create_private_device_app(Mock())
            build.assert_not_called()

    def test_recovery_startup_requires_verified_anchor(self):
        db = Mock()
        with patch("firestore_private_preflight.private_configuration",return_value="a"*64), patch("firestore_private_preflight.private_recovery_anchor_configuration",return_value="b"*32), patch("firestore_private_preflight.verify_private_database") as verify, patch("firestore_device_surface.devices.verify_private_recovery_anchor") as anchor, patch("firestore_device_surface._build_device_app") as build:
            self.assertIs(create_private_device_app(db),build.return_value)
            verify.assert_called_once_with(db)
            anchor.assert_called_once_with(db,"b"*32,"a"*64)
            build.assert_called_once_with(db,persistent=True,enrollment_hash=None,private=True,recovery_installation_id="b"*32)
            build.reset_mock()
            anchor.side_effect = RuntimeError("Invalid anchor")
            with self.assertRaisesRegex(RuntimeError,"Invalid anchor"):
                create_private_device_app(db)
            build.assert_not_called()

    def test_private_routes_require_enrollment(self):
        db=Mock()
        with patch("firestore_private_preflight.private_configuration",return_value="a"*64), patch("firestore_private_preflight.verify_private_database"):
            http=create_private_device_app(db).test_client()
            self.assertEqual(http.get("/health").json["mode"],"homologation")
            self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":"b"*64}).status_code,403)
            self.assertEqual(http.get("/api/device/id").status_code,403)
            self.assertEqual(http.get("/api/admin/apps").status_code,404)
            self.assertEqual(http.post("/api/login").status_code,404)
            db.collection.assert_not_called()


    def test_preview_discovery_is_explicit_and_read_only(self):
        db=Mock()
        with patch("firestore_private_preflight.private_configuration",return_value="a"*64), patch("firestore_private_preflight.verify_private_database"), patch.dict("os.environ", {"IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED":"no","IVEPLAY_PRIVATE_PORTAL_PREVIEW_ENABLED":"no"}):
            http=create_private_device_app(db).test_client()
            self.assertEqual(http.get("/api/device/portal-config").json["portal_url"],"")
            with patch.dict("os.environ", {"IVEPLAY_PRIVATE_PORTAL_PREVIEW_ENABLED":"yes"}):
                config=http.get("/api/device/portal-config").json
                self.assertEqual(config["portal_url"],"https://iveplay-activation-homologacao.onrender.com/activation-preview")
                self.assertFalse(config["customer_recovery_enabled"])
                page=http.get("/activation-preview")
                self.assertEqual(page.status_code,200)
                self.assertIn("form-action 'none'",page.headers["Content-Security-Policy"])
                self.assertIn("img-src 'self'",page.headers["Content-Security-Policy"])
                self.assertIn(b"/activation-preview/assets/logo.png",page.data)
                self.assertIn(b"/activation-preview/assets/background.png",page.data)
                for asset in ("logo.png","background.png"):
                    with http.get("/activation-preview/assets/"+asset) as response:
                        self.assertEqual(response.status_code,200)
                        self.assertEqual(response.mimetype,"image/png")
                        self.assertTrue(response.data.startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertEqual(http.get("/activation-preview/assets/unknown.png").status_code,404)
                self.assertEqual(http.get("/activation-preview/assets/..%2Ffirestore_device_surface.py").status_code,404)
                self.assertEqual(http.post("/activation-preview",json={}).status_code,405)
                self.assertEqual(http.post("/api/login",json={}).status_code,404)
            db.collection.assert_not_called()


    def test_registration_only_denies_activation_and_unverified_registration(self):
        from firestore_device_surface import _build_device_app
        db = Mock()
        verifier = Mock(return_value=False)
        with patch("firestore_device_surface.PersistentPilotBudget") as budget, patch("firestore_device_surface.devices.register") as register:
            budget.return_value.reserve.return_value = True
            http = _build_device_app(db, persistent=True, enrollment_hash=None,
                                     private=True, app_check_verifier=verifier,
                                     registration_only=True).test_client()
            config = http.get("/api/device/portal-config").json
            self.assertTrue(config["automatic_registration_enabled"])
            self.assertTrue(config["app_check_registration_required"])
            self.assertFalse(config["automatic_app_trial_enabled"])
            self.assertFalse(config["customer_recovery_enabled"])
            self.assertEqual(http.post("/api/device/register", json={"app":"pro","device_key":"b"*64,"device_hint":"c"*64}).status_code,403)
            register.assert_not_called()
            for endpoint in ("trial","claim-code"):
                self.assertEqual(http.post("/api/device/id/"+endpoint).status_code,403)
            self.assertEqual(http.get("/api/device/id/recovery-identity").status_code,403)
            self.assertEqual(http.post("/api/device/recover").status_code,405)
            verifier.return_value = True
            register.return_value = {"mac":"02:12:34:56:78:90"}
            with patch("firestore_device_surface.reserve",return_value=(True,0)):
                response = http.post("/api/device/register",json={"app":"pro","device_key":"b"*64,"device_hint":"c"*64},headers={"X-Firebase-AppCheck":"test"})
            self.assertEqual(response.status_code,201)
            self.assertEqual(response.json["mac"],"02:12:34:56:78:90")
            register.assert_called_once_with(db,"pro","b"*64,registration_hint="c"*64)


    def test_multi_app_registration_requires_matching_verifier_and_isolated_trial(self):
        from firestore_device_surface import _build_device_app
        db = Mock()
        pro = Mock(return_value=True)
        original = Mock(side_effect=lambda token: token == "original-token")
        with patch("firestore_device_surface.PersistentPilotBudget"), patch("firestore_device_surface.reserve", return_value=(True,0)), patch("firestore_device_surface.devices.register", return_value={"mac":"02:12:34:56:78:90"}) as register:
            http = _build_device_app(db, persistent=True, enrollment_hash=None,
                                     private=True, app_check_verifier=pro,
                                     extra_app_verifiers={"original":original},
                                     registration_only=True, clean_install_pilot=True,
                                     repeat_clean_pilot=True).test_client()
            payload = {"app":"original","device_key":"b"*64,"device_hint":"c"*64}
            self.assertEqual(http.post("/api/device/register",json=payload,headers={"X-Firebase-AppCheck":"pro-token"}).status_code,403)
            self.assertEqual(http.post("/api/device/register",json={**payload,"app":"premium"},headers={"X-Firebase-AppCheck":"original-token"}).status_code,403)
            register.assert_not_called()
            pro.assert_not_called()
            self.assertEqual(http.post("/api/device/register",json=payload,headers={"X-Firebase-AppCheck":"original-token"}).status_code,201)
            register.assert_called_once_with(db,"original","b"*64,registration_hint="c"*64,clean_install_pilot=True)
            self.assertEqual(http.post("/api/login",json={}).status_code,404)

    def test_customer_preview_is_original_only(self):
        from firestore_device_surface import _build_device_app
        db=Mock()
        pro=Mock(side_effect=lambda token: token=="pro-token")
        original=Mock(side_effect=lambda token: token=="original-token")
        with patch("firestore_device_surface.PersistentPilotBudget"), patch("firestore_device_surface.reserve",return_value=(True,0)), patch("firestore_device_surface.devices.register",return_value={"mac":"02:12:34:56:78:90"}) as register:
            http=_build_device_app(db,persistent=True,enrollment_hash=None,private=True,app_check_verifier=pro,extra_app_verifiers={"original":original},registration_only=True,clean_install_pilot=True,repeat_clean_pilot=True,customer_trial_preview=True).test_client()
            config=http.get("/api/device/portal-config").json
            self.assertTrue(config["customer_trial_preview_enabled"])
            self.assertEqual(config["customer_trial_preview_apps"],["original"])
            payload={"app":"original","device_key":"b"*64,"device_hint":"c"*64}
            self.assertEqual(http.post("/api/device/register",json=payload,headers={"X-Firebase-AppCheck":"pro-token"}).status_code,403)
            register.assert_not_called()
            self.assertEqual(http.post("/api/device/register",json=payload,headers={"X-Firebase-AppCheck":"original-token"}).status_code,201)
            register.assert_called_once_with(db,"original","b"*64,registration_hint="c"*64,customer_trial_preview=True)
            register.reset_mock()
            self.assertEqual(http.post("/api/device/register",json={**payload,"app":"pro"},headers={"X-Firebase-AppCheck":"pro-token"}).status_code,201)
            register.assert_called_once_with(db,"pro","b"*64,registration_hint="c"*64,clean_install_pilot=True,repeat_clean_pilot=True)
            self.assertEqual(http.post("/api/login",json={}).status_code,404)
        with self.assertRaises(RuntimeError):
            _build_device_app(db,persistent=True,enrollment_hash=None,private=True,app_check_verifier=pro,registration_only=True,customer_trial_preview=True)

    def test_all_app_customer_preview(self):
        from firestore_device_surface import _build_device_app
        db=Mock()
        products=("original","pro","premium","ultra_hd")
        verifiers={p:Mock(side_effect=lambda token,p=p: token==p+"-token") for p in products}
        with patch("firestore_device_surface.PilotBudget") as process_budget, patch("firestore_device_surface.PersistentPilotBudget") as persistent_budget, patch("firestore_device_surface.reserve",return_value=(True,0)), patch("firestore_device_surface.devices.register",return_value={"mac":"02:12:34:56:78:90"}) as register:
            process_budget.return_value.reserve.return_value=True
            persistent_budget.return_value.reserve.return_value=True
            http=_build_device_app(db,persistent=True,enrollment_hash=None,private=True,app_check_verifier=verifiers["pro"],extra_app_verifiers={p:verifiers[p] for p in products if p!="pro"},registration_only=True,clean_install_pilot=True,repeat_clean_pilot=True,customer_trial_preview=True,customer_trial_all_apps=True).test_client()
            config=http.get("/api/device/portal-config").json
            self.assertTrue(config["customer_trial_preview_enabled"])
            self.assertEqual(config["customer_trial_preview_apps"],sorted(products))
            self.assertFalse(config["automatic_app_trial_enabled"])
            for product in products:
                payload={"app":product,"device_key":"b"*64,"device_hint":"c"*64}
                register.reset_mock()
                self.assertEqual(http.post("/api/device/register",json=payload,headers={"X-Firebase-AppCheck":"wrong-token"}).status_code,403)
                register.assert_not_called()
                self.assertEqual(http.post("/api/device/register",json=payload,headers={"X-Firebase-AppCheck":product+"-token"}).status_code,201)
                register.assert_called_once_with(db,product,"b"*64,registration_hint="c"*64,customer_trial_preview=True)
            self.assertEqual(http.post("/api/login",json={}).status_code,404)
        with self.assertRaises(RuntimeError):
            _build_device_app(db,persistent=True,enrollment_hash=None,private=True,app_check_verifier=verifiers["pro"],extra_app_verifiers={"original":verifiers["original"]},registration_only=True,customer_trial_preview=True,customer_trial_all_apps=True)
