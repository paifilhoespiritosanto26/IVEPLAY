"""Simulated devices and HTTPS browser cookies. No network or live licenses."""
import unittest
from unittest.mock import patch
from werkzeug.security import generate_password_hash
import firestore_auth as auth
from firestore_device_surface import _build_device_app
from firestore_api_pilot import create_app


class Store:
    def __init__(self, data, name=None, key=None):
        self.data, self.name, self.id = data, name, key
    def collection(self, name):
        return Store(self.data, name)
    def document(self, key):
        return Store(self.data, self.name, key)
    def get(self, transaction):
        return self
    def to_dict(self):
        return self.data.get((self.name, self.id))
    @property
    def exists(self):
        return self.to_dict() is not None
    def transaction(self):
        return self
    def create(self, doc, data):
        assert not doc.exists
        self.data[doc.name,doc.id] = data
    def delete(self):
        self.data.pop((self.name,self.id),None)


@patch("google.cloud.firestore.transactional",lambda f:f)
class CatalogAccess(unittest.TestCase):
    @patch("firestore_device_surface.PilotBudget.reserve",return_value=True)
    @patch("firestore_device_surface.PersistentPilotBudget.reserve",return_value=True)
    @patch("firestore_device_surface.reserve",return_value=(True,0))
    def test_first_registration_only(self,*_):
        for product in ("original","pro","premium","ultra_hd"):
            with self.subTest(product=product):
                db=Store({})
                verify=lambda value:value=="verified"
                app=_build_device_app(db,persistent=True,private=True,enrollment_hash=None,
                    registration_only=True,app_check_verifier=verify,original_pilot_verifier=verify,
                    extra_app_verifiers={product:verify,"original":verify})
                app.config["CATALOG_FIRST_TRIAL"]=True
                http=app.test_client()
                body=dict(app=product,device_hint="1"*64,device_key="a"*64)
                headers={"X-Firebase-AppCheck":"verified"}
                if product=="original":
                    headers["X-IVEPLAY-Pilot"]="originalpilot"
                self.assertEqual(http.post("/api/device/register",json=body).status_code,403)
                def enroll():
                    result=http.post("/api/device/register",headers=headers,json=body)
                    self.assertEqual(result.status_code,201)
                    return result.json["id"]
                def status(ident):
                    return http.get("/api/device/"+ident,headers={"Authorization":"Bearer "+body["device_key"]}).json
                with patch("time.time",return_value=2000000000):
                    ident=enroll()
                    initial=status(ident)
                    self.assertTrue(initial["active"])
                    self.assertEqual(initial["license_kind"],"trial")
                    self.assertEqual(initial["expires_at"],2000000000+259200)
                with patch("time.time",return_value=initial["expires_at"]-1):
                    self.assertTrue(status(ident)["active"])
                with patch("time.time",return_value=initial["expires_at"]):
                    self.assertEqual(enroll(),ident)
                    self.assertFalse(status(ident)["active"])
                    self.assertTrue(status(ident)["trial_used"])
                    db.data["installations",ident].update(license_kind="paid",expires_at=2100000000)
                    self.assertEqual(status(enroll())["license_kind"],"paid")
                    body["device_key"]="b"*64
                    self.assertFalse(status(enroll())["active"])

    @patch("firestore_login_limit.reserve_login_attempt",return_value=(True,0))
    def test_remember_matches_role_and_logout(self,_):
        db=Store({})
        password="test-password-123456"
        db.data["accounts","root"]=dict(role="super_admin",status="active")
        for role in auth.ROLES:
            db.data["accounts","me"]=dict(role=role,status="active",parent_id=None if role=="super_admin" else "root",
                password_hash=generate_password_hash(password,method="pbkdf2:sha256:1000"))
            db.data["usernames",auth.username_key("test")]=dict(account_id="me")
            http=create_app(db).test_client()
            def post(path, data, **headers):
                return http.post("/api/"+path,json=data,base_url="https://panel.test",headers={"Origin":"https://panel.test",**headers})
            login=dict(username="test",password=password)
            regular=post("login",login)
            self.assertEqual(regular.json["expires_in"],28800)
            self.assertEqual(post("session/resume",{}).status_code,403)
            result=post("login",dict(login,remember=True))
            self.assertIn("HttpOnly",result.headers["Set-Cookie"])
            self.assertIn("Secure",result.headers["Set-Cookie"])
            self.assertEqual(result.json["expires_in"],2592000)
            self.assertEqual(post("session/resume",dict(panel="invalid")).status_code,403)
            self.assertEqual(post("session/resume",dict(panel=role)).json["token"],result.json["token"])
            self.assertEqual(post("logout",{},Authorization="Bearer "+result.json["token"]).status_code,204)
            self.assertEqual(post("session/resume",{}).status_code,403)
