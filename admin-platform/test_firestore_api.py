"""HTTP integration tests using only the disposable Firestore emulator."""
import os
import secrets
import unittest
import uuid
from google.cloud import firestore
from firestore_auth import bootstrap
from firestore_api_pilot import create_app

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"),"Requires Firestore emulator")
class ApiTests(unittest.TestCase):
    def setUp(self):
        self.db=firestore.Client(project="demo-api-"+uuid.uuid4().hex[:12])
        self.root=bootstrap(self.db,"chef","test-password-123456")
        self.http=create_app(self.db).test_client()
        self.chef=self.login("chef","test-password-123456")
    def tearDown(self):
        for col in self.db.collections():
            for doc in col.list_documents():
                doc.delete()
        self.db.close()
    def login(self,user,password):
        r=self.http.post("/api/login",json={"username":user,"password":password})
        self.assertEqual(r.status_code,200)
        return r.json["token"]
    def call(self,method,path,token=None,data=None):
        return self.http.open(path,method=method,json=data,headers={"Authorization":"Bearer "+token} if token else {})
    def panel(self,token,name,role,mode="credits"):
        r=self.call("POST","/api/panels",token,{"username":name,"password":"test-password-123456","role":role,"mode":mode,"days":365 if mode=="monthly" else None})
        self.assertEqual(r.status_code,201)
        return r.json["id"],self.login(name,"test-password-123456")
    def test_panel_remember_cookie_restores_only_matching_role(self):
        origin="https://iveplay-painel-homologacao.onrender.com"
        def post(path,body,token=None):
            headers={"Origin":origin}
            if token:
                headers["Authorization"]="Bearer "+token
            return self.http.post("/api/"+path,base_url=origin,headers=headers,json=body)
        credentials=dict(username="chef",password="test-password-123456",remember=True)
        login=post("login",credentials)
        self.assertEqual(login.status_code,200)
        for attr in ("HttpOnly","Secure","Max-Age=2592000","SameSite=Strict"):
            self.assertIn(attr,login.headers["Set-Cookie"])
        token=login.json["token"]
        self.assertEqual(post("session/resume",{"panel":"master_revenda"}).status_code,403)
        self.assertEqual(post("session/resume",{"panel":"super_admin"}).json["token"],token)
        self.assertEqual(post("logout",{},token).status_code,204)
        self.assertEqual(post("session/resume",{}).status_code,403)
        self.assertEqual(post("login",dict(credentials,remember=False)).status_code,200)
        self.assertEqual(post("session/resume",{}).status_code,403)

    def test_remembered_session_four_levels_and_parent_block(self):
        import firestore_auth as auth
        origin="https://iveplay-painel-homologacao.onrender.com"
        def post(client,path,data,token=None,source=origin):
            headers={"Origin":source}
            if token:
                headers["Authorization"]="Bearer "+token
            return client.post("/api/"+path,base_url=origin,headers=headers,json=data)
        chef_id,chef=self.panel(self.chef,"chain-chief","chef_master")
        _,ultra=self.panel(chef,"chain-ultra","ultra_master")
        self.panel(ultra,"chain-master","master_revenda")
        roles={"chef":"super_admin","chain-chief":"chef_master",
               "chain-ultra":"ultra_master","chain-master":"master_revenda"}
        self.http.application.config["LIST_SETTINGS_AVAILABLE"]=False
        clients={}
        for name,role in roles.items():
            with self.subTest(role=role):
                client=self.http.application.test_client()
                credentials=dict(username=name,password="test-password-123456",remember=True)
                login=post(client,"login",credentials)
                self.assertEqual(login.json["expires_in"],30*86400)
                token=login.json["token"]
                profile=self.call("GET","/api/me",token).json
                self.assertFalse(profile["list_settings_available"])
                self.assertEqual(profile["role"],role)
                self.assertNotIn("password_hash",profile)
                for target in roles.values():
                    res=post(client,"session/resume",dict(panel=target))
                    self.assertEqual(res.status_code,200 if target==role else 403)
                self.assertEqual(post(client,"session/resume",{},source="https://other.invalid").status_code,403)
                self.assertEqual(post(client,"logout",{},token).status_code,204)
                self.assertEqual(post(client,"session/resume",{}).status_code,403)
                self.assertEqual(self.call("GET","/api/me",token).status_code,403)
                login=post(client,"login",credentials)
                doc=auth.ref(self.db,"sessions",auth.digest(login.json["token"]))
                doc.update({"expires_at":1})
                self.assertEqual(post(client,"session/resume",{}).status_code,403)
                self.assertEqual(post(client,"login",credentials).status_code,200)
                clients[role]=client
        self.assertEqual(self.call("PATCH","/api/panels/"+chef_id,self.chef,{"status":"blocked"}).status_code,200)
        for role,client in clients.items():
            self.assertEqual(post(client,"session/resume",dict(panel=role)).status_code,
                             200 if role=="super_admin" else 403)

    def test_first_email_from_direct_seller_binds_only_on_external_redemption(self):
        from unittest.mock import patch
        import panel_access_code as codes
        import founder_email_recovery as mail
        import firestore_auth as auth
        uid,token=self.panel(self.chef,"legacy-manual","chef_master")
        email="legacy@example.invalid"
        doc=auth.ref(self.db,"accounts",uid)
        doc.update(dict(contact_email=email))
        app=create_app(self.db)
        codes.register(app,self.db)
        mail.register(app,self.db)
        self.http=app.test_client()
        path="/api/panels/"+uid+"/access-code"
        data=dict(current_password="test-password-123456",confirm_email=email)
        index=auth.ref(self.db,"account_emails",auth.digest(email))
        with patch.object(mail,"ready",return_value=True),patch.object(mail,"deliver") as deliver:
            self.assertEqual(self.call("POST",path,token,data).status_code,403)
            self.assertEqual(self.call("POST",path,self.chef,dict(data,confirm_email="wrong@example.invalid")).status_code,403)
            deliver.assert_not_called()
            self.assertEqual(self.call("POST",path,self.chef,data).json,{"ok":True})
            self.assertFalse(index.get().exists)
            self.assertNotIn("email",doc.get().to_dict())
            destination,code,purpose=deliver.call_args.args
            self.assertRegex(code,"^[0-9]{6}$")
            self.assertEqual((destination,purpose),(email,"first_access"))
            new="Test!888"
            form=dict(username="legacy-manual",code=code,password=new,confirm_password=new)
            def redeem():
                return self.call("POST","/api/session/recover-panel",None,form).status_code
            doc.update({"contact_email":"another@example.invalid"})
            self.assertEqual(redeem(),403)
            doc.update({"contact_email":email})
            self.assertEqual(redeem(),200)
            self.assertEqual(redeem(),403)
            self.assertTrue(doc.get().to_dict()["email_verified"])
            self.assertEqual(index.get().to_dict(),{"account_id":uid})
            self.assertEqual(self.call("GET","/api/me",token).status_code,403)
            doc.update({"contact_email":"another@example.invalid"})
            self.assertEqual(self.http.post("/api/founder/email-recovery",headers={"Origin":"https://iveplay-painel-homologacao.onrender.com"},json=dict(email=email,purpose="reset")).status_code,200)
            self.assertEqual(deliver.call_args.args[0],email)
            self.assertEqual(deliver.call_args.args[2],"reset")

    def test_manual_reseller_self_enrollment_and_public_reset(self):
        import founder_email_recovery as mail
        import firestore_auth as auth
        from unittest.mock import patch
        uid,token=self.panel(self.chef,"manual-self","chef_master")
        email="owner@example.invalid"
        auth.ref(self.db,"accounts",uid).update({"contact_email":email})
        app=create_app(self.db)
        mail.register(app,self.db)
        http=app.test_client()
        def post(purpose,**fields):
            headers={"Origin":"https://iveplay-painel-homologacao.onrender.com"}
            if purpose=="verify":
                headers["Authorization"]="Bearer "+token
            return http.post("/api/founder/email-recovery",headers=headers,
                             json=dict(purpose=purpose,email=email,**fields))
        with patch.object(mail,"ready",return_value=True),patch.object(mail,"deliver") as send:
            with self.assertLogs("iveplay.panel_mail",level="INFO") as log:
                self.assertEqual(post("reset").json,{"ok":True})
            self.assertIn("reason=no_binding",log.output[0])
            send.assert_not_called()
            self.assertEqual(post("verify",password="test-password-123456").status_code,200)
            self.assertEqual(post("verify",code=send.call_args.args[1]).status_code,200)
            self.assertEqual(post("reset").status_code,200)
            destination,code,purpose=send.call_args.args
            self.assertEqual((destination,purpose),(email,"reset"))
            self.assertRegex(code,"^[0-9]{6}$")
            new="new-password-123456"
            self.assertEqual(post("reset",code=code,password=new).status_code,200)
            self.assertTrue(self.login("manual-self",new))

    def test_external_first_reset_for_registered_resellers(self):
        import founder_email_recovery as recovery
        import firestore_auth as auth
        from unittest.mock import patch
        app=create_app(self.db)
        recovery.register(app,self.db)
        http=app.test_client()
        def reset(email,**extra):
            return http.post("/api/founder/email-recovery",headers={"Origin":"https://iveplay-painel-homologacao.onrender.com"},
                environ_overrides={"REMOTE_ADDR":f"192.0.2.{i+1}"},json=dict(purpose="reset",email=email,**extra))
        parent=self.chef
        for i,role in enumerate(("chef_master","ultra_master","master_revenda")):
            name=f"external-{i}"
            uid,token=self.panel(parent,name,role)
            email=f"buyer{i}@example.invalid"
            contact=f"seller{i}@example.invalid"
            account=auth.ref(self.db,"accounts",uid)
            account.update(dict(email=email,email_verified=False,contact_email=contact))
            auth.ref(self.db,"account_emails",auth.digest(email)).set(dict(account_id=uid))
            new="fresh-password-12345"
            with patch.object(recovery,"ready",return_value=True),patch.object(recovery,"deliver") as send:
                self.assertEqual(reset(contact).status_code,200)
                send.assert_not_called()
                self.assertEqual(reset(email.upper()).status_code,200)
                self.assertEqual(send.call_args.args[0],email)
                code=send.call_args.args[1]
                self.assertRegex(code,"^[0-9]{6}$")
                self.assertEqual(reset(email,code="invalid",password=new).status_code,400)
                self.assertFalse(account.get().to_dict()["email_verified"])
                self.assertEqual(reset(email,code=code,password=new).status_code,200)
                self.assertTrue(account.get().to_dict()["email_verified"])
                self.assertEqual(reset(email,code=code,password=new).status_code,400)
                self.assertEqual(self.call("GET","/api/me",token).status_code,403)
                parent=self.login(name,new)

    def test_panel_verified_recovery_all_roles(self):
        from unittest.mock import patch
        import founder_email_recovery as recovery
        import firestore_auth as auth
        app=create_app(self.db)
        recovery.register(app,self.db)
        http=app.test_client()
        origin="https://iveplay-painel-homologacao.onrender.com"
        def submit(purpose,email,token=None,**extra):
            headers={"Origin":origin}
            if token:
                headers["Authorization"]="Bearer "+token
            return http.post("/api/founder/email-recovery",environ_overrides={"REMOTE_ADDR":f"192.0.2.{i+1}"},headers=headers,json=dict(purpose=purpose,email=email,**extra))
        a,at=self.panel(self.chef,"mail-chief","chef_master")
        b,bt=self.panel(at,"mail-ultra","ultra_master")
        c,ct=self.panel(bt,"mail-master","master_revenda")
        with patch.object(recovery,"ready",return_value=True),patch.object(recovery,"deliver") as send:
            for i,(uid,tok) in enumerate([(self.root,self.chef),(a,at),(b,bt),(c,ct)]):
                email=f"mail{i}@example.invalid"
                if i<2:
                    auth.ref(self.db,"accounts",uid).update(dict(email=email,email_verified=False))
                    auth.ref(self.db,"account_emails",auth.digest(email)).set(dict(account_id=uid))
                old="test-password-123456"
                send.reset_mock()
                with self.assertLogs("iveplay.panel_mail",level="INFO") as trace:
                    self.assertEqual(submit("reset",email if i!=1 else "unknown@example.invalid").status_code,200)
                self.assertIn("result=not_sent",trace.output[0])
                self.assertNotIn(email,trace.output[0])
                send.assert_not_called()
                self.assertEqual(submit("verify",email,tok,password=old).status_code,200)
                self.assertEqual(send.call_args.args[0],email)
                self.assertEqual(submit("verify",email,tok,password=old).status_code,429)
                self.assertEqual(send.call_count,1)
                self.assertEqual(submit("verify",email,tok,code=send.call_args.args[1]).status_code,200)
                self.assertEqual(submit("reset",email).status_code,200)
                self.assertEqual(send.call_args.args[2],"reset")
                code=send.call_args.args[1]
                self.assertRegex(code,"^[0-9]{6}$")
                new="Test!888"
                self.assertEqual(submit("reset",email,code=code,password=new[:-1]).status_code,403)
                self.assertEqual(submit("reset",email,code=code,password=new).status_code,200)
                self.assertEqual(self.call("GET","/api/me",tok).status_code,403)
                row=auth.ref(self.db,"accounts",uid).get().to_dict()
                self.assertEqual(self.call("GET","/api/me",self.login(row["username"],new)).status_code,200)
                if i==0:
                    self.assertEqual(submit("reset",email,code=code,password=new).status_code,400)

    def test_mac_diagnosis_read_only(self):
        from unittest.mock import patch
        a,at=self.panel(self.chef,"check-chef","chef_master")
        b,bt=self.panel(at,"check-ultra","ultra_master")
        c,ct=self.panel(bt,"check-master","master_revenda")
        with patch("founder_sale_inbox.panel_binding",return_value=None):
            for owner,tok in [(self.root,self.chef),(a,at),(b,bt),(c,ct)]:
                key=uuid.uuid4().hex
                doc=self.db.collection("installations").document(key)
                data=dict(owner_id=owner,app="premium",mac="02:00:00:00:00:01",blocked=False,key_hash="private")
                doc.set(data)
                path="/api/clients/"+key+"/diagnosis"
                self.assertEqual(self.call("GET",path,ct if tok==self.chef else self.chef).status_code,403)
                result=self.call("GET",path,tok)
                self.assertEqual(result.status_code,200)
                self.assertEqual(result.json["mac"],data["mac"])
                self.assertNotIn("key_hash",result.json)
                self.assertNotIn("owner_id",result.json)
                self.assertEqual(doc.get().to_dict(),data)
                doc.update({"license_kind":"paid","expires_at":1900000000})
                self.assertEqual(self.call("GET",path,tok).json["license_kind"],"paid")

    def test_mac_list_exclusion_per_seller_and_level(self):
        from unittest.mock import patch
        a,at=self.panel(self.chef,"mac-chef","chef_master")
        b,bt=self.panel(at,"mac-ultra","ultra_master")
        c,ct=self.panel(bt,"mac-master","master_revenda")
        path="/api/clients"
        def change(token,key,hidden):
            return self.call("POST",path+"/"+key+"/visibility",token,{"hidden":hidden}).status_code
        def listing(token,hidden=False):
            return self.call("GET",path+("?archived=1" if hidden else ""),token).json
        with patch("founder_sale_inbox.panel_binding",return_value=None):
            for owner,tok in [(self.root,self.chef),(a,at),(b,bt),(c,ct)]:
                key=uuid.uuid4().hex
                doc=self.db.collection("installations").document(key)
                data=dict(owner_id=owner,app="premium",mac="02:00:00:00:00:01",blocked=False)
                doc.set(data)
                self.assertEqual(change(ct if tok==self.chef else self.chef,key,True),403)
                self.assertEqual(change(tok,key,True),200)
                self.assertEqual(listing(tok),[])
                self.assertEqual(listing(tok,True)[0]["id"],key)
                self.assertEqual(doc.get().to_dict(),data)
                self.assertEqual(change(tok,key,False),200)
                self.assertEqual(listing(tok)[0]["id"],key)
        key="commercial:pro:02:00:00:00:00:02"
        row=dict(id=key,commercial=True,license_kind="unknown",blocked=False)
        with patch("founder_sale_inbox.panel_binding",return_value="seller"), patch("founder_mac_view.combined",return_value=[row]) as merge:
            self.assertEqual(change(at,key,"true"),400)
            self.assertEqual(change(at,key,True),200)
            self.assertEqual(listing(at),[])
            self.assertEqual(listing(bt),[row])
            for kind in ("trial","paid","review"):
                row["license_kind"]=kind
                self.assertEqual(listing(at),[row])
                self.assertEqual(listing(at,True),[])
                self.assertEqual(change(at,key,True),400)
            merge.side_effect=RuntimeError()
            self.assertEqual(change(at,key,True),400)

    def test_private_direct_messages(self):
        child,ct=self.panel(self.chef,"chat-child","chef_master")
        grandchild,gt=self.panel(ct,"chat-grandchild","ultra_master")
        sibling,st=self.panel(self.chef,"chat-sibling","master_revenda")
        self.assertEqual({x["id"] for x in self.call("GET","/api/messages",ct).json["contacts"]},{self.root,grandchild})
        path="/api/messages/"+child
        self.assertEqual(self.call("POST",path,self.chef,{"text":"Olá, revendedor!"}).status_code,201)
        incoming=self.call("GET","/api/messages/"+self.root,ct)
        self.assertEqual(incoming.status_code,200)
        self.assertEqual(incoming.json["messages"][0]["text"],"Olá, revendedor!")
        self.assertFalse(incoming.json["messages"][0]["mine"])
        self.assertTrue(self.call("GET",path,self.chef).json["messages"][0]["mine"])
        self.assertEqual(self.call("POST","/api/messages/"+self.root,ct,{"text":"Recebido"}).status_code,201)
        self.assertEqual(len(self.call("GET",path,self.chef).json["messages"]),2)
        for token,peer in ((st,child),(gt,self.root),(self.chef,grandchild),(ct,child)):
            self.assertEqual(self.call("GET","/api/messages/"+peer,token).status_code,403)
            self.assertEqual(self.call("POST","/api/messages/"+peer,token,{"text":"denied"}).status_code,403)
        self.assertEqual(self.call("GET",path).status_code,403)
        self.assertEqual(self.call("POST",path,self.chef,{"text":" "}).status_code,400)
        self.assertEqual(self.call("POST",path,self.chef,{"text":"x"*1001}).status_code,400)
        self.db.collection("accounts").document(child).update({"status":"blocked"})
        self.assertEqual(self.call("GET",path,self.chef).status_code,403)
        self.assertEqual(self.call("GET","/api/messages/"+self.root,ct).status_code,403)

    def test_credit_distribution_across_four_levels(self):
        chef_id,ct=self.panel(self.chef,"credit-chef","chef_master")
        ultra_id,ut=self.panel(ct,"credit-ultra","ultra_master")
        master_id,mt=self.panel(ut,"credit-master","master_revenda")
        other_id,ot=self.panel(self.chef,"credit-outside","master_revenda")
        def transfer(token,target,quantity,request_id=None):
            return self.call("POST","/api/credits/transfer",token,{"target_id":target,"quantity":quantity,"request_id":request_id or uuid.uuid4().hex})
        def balance(token):
            result=self.call("GET","/api/credits",token)
            self.assertEqual(result.status_code,200)
            return result.json["balance"]
        self.assertTrue(self.call("GET","/api/credits",ct).json["unlimited"])
        self.assertEqual(transfer(self.chef,chef_id,2).status_code,200)
        self.assertEqual(balance(ct),2)
        self.assertEqual(transfer(ct,ultra_id,5).status_code,200)
        self.assertEqual(balance(ct),2)
        self.assertEqual(balance(ut),5)
        request_id=uuid.uuid4().hex
        self.assertEqual(transfer(ut,master_id,3,request_id).status_code,200)
        replay=transfer(ut,master_id,3,request_id)
        self.assertEqual(replay.status_code,200)
        self.assertTrue(replay.json["replayed"])
        self.assertEqual(balance(ut),2)
        self.assertEqual(balance(mt),3)
        for case,token,target,quantity in (
            ("chef_outside_network",ct,other_id,1),
            ("ultra_outside_network",ut,other_id,1),
            ("ultra_insufficient_balance",ut,master_id,3),
            ("master_to_peer",mt,other_id,1),
            ("master_to_superior",mt,ultra_id,1),
        ):
            with self.subTest(case=case):
                response=transfer(token,target,quantity)
                self.assertEqual(response.status_code,409,msg=f"{case}: {response.json}")
                self.assertEqual(response.json,{"error":"Financial operation denied"})
                self.assertEqual(balance(ct),2)
                self.assertEqual(balance(ut),2)
                self.assertEqual(balance(mt),3)
                self.assertEqual(balance(ot),0)
        self.assertEqual(balance(ct),2)
        self.assertEqual(balance(ut),2)
        self.assertEqual(balance(mt),3)
        self.assertEqual(balance(ot),0)

    def test_four_level_panel_creation_hierarchy(self):
        chef_id,ct=self.panel(self.chef,"network-chef","chef_master")
        ultra_id,ut=self.panel(ct,"network-ultra","ultra_master")
        master_id,mt=self.panel(ut,"network-master","master_revenda")
        for ident,parent,role in (
            (chef_id,self.root,"chef_master"),
            (ultra_id,chef_id,"ultra_master"),
            (master_id,ultra_id,"master_revenda"),
        ):
            row=self.db.collection("accounts").document(ident).get().to_dict()
            self.assertEqual(row["parent_id"],parent)
            self.assertEqual(row["role"],role)
        for token,role in ((ct,"chef_master"),(ut,"chef_master"),(ut,"ultra_master"),(mt,"master_revenda"),(self.chef,"super_admin")):
            payload={"username":"denied-"+uuid.uuid4().hex,"password":"test-password-123456","role":role,"days":365}
            self.assertEqual(self.call("POST","/api/panels",token,payload).status_code,403)
        self.assertTrue(self.call("GET","/api/credits",ct).json["unlimited"])

    def test_android_license_contract_all_products(self):
        for product in ("original","pro","premium","ultra_hd"):
            with self.subTest(product=product):
                key=secrets.token_hex(32)
                registration={"app":product,"device_key":key}
                r=self.call("POST","/api/device/register",data=registration)
                self.assertEqual(r.status_code,201)
                ident,mac=r.json["id"],r.json["mac"]
                self.assertRegex(mac,r"^02(?::[0-9A-F]{2}){5}$")
                self.assertEqual(self.call("POST","/api/device/register",data=registration).json["id"],ident)
                path="/api/device/"+ident
                self.assertNotEqual(self.call("GET",path,secrets.token_hex(32)).status_code,200)
                fresh=self.call("GET",path,key)
                self.assertEqual(fresh.status_code,200)
                self.assertEqual(fresh.json["app"],product)
                self.assertEqual(fresh.json["mac"],mac)
                self.assertFalse(fresh.json["active"])
                self.assertIsNone(fresh.json["expires_at"])
                self.assertTrue(fresh.json["trial_available"])
                trial=self.call("POST",path+"/trial",key)
                self.assertEqual(trial.status_code,200)
                self.assertTrue(trial.json["active"])
                self.assertEqual(trial.json["expires_at"]-trial.json["server_time"],3*86400)
                self.assertNotEqual(self.call("POST",path+"/trial",key).status_code,200)
                self.assertEqual(self.call("PATCH","/api/clients/"+ident,self.chef,{"blocked":True}).status_code,403)
                code=self.call("POST",path+"/claim-code",key).json["claim_code"]
                self.assertEqual(self.call("POST","/api/clients/claim",self.chef,{"app":product,"mac":mac,"claim_code":code}).status_code,200)
                self.assertEqual(self.call("PATCH","/api/clients/"+ident,self.chef,{"blocked":True}).status_code,200)
                blocked=self.call("GET",path,key).json
                self.assertTrue(blocked["blocked"])
                self.assertFalse(blocked["active"])

    def test_trial_availability_matches_server_policy(self):
        for blocked in (False, True):
            key=secrets.token_hex(32)
            registration=self.call("POST","/api/device/register",data={"app":"pro","device_key":key})
            self.assertEqual(registration.status_code,201)
            ident=registration.json["id"]
            path="/api/device/"+ident
            if blocked:
                self.assertEqual(self.call("PATCH","/api/clients/"+ident,self.chef,{"blocked":True}).status_code,403)
                code=self.call("POST",path+"/claim-code",key).json["claim_code"]
                self.assertEqual(self.call("POST","/api/clients/claim",self.chef,{"app":"pro","mac":registration.json["mac"],"claim_code":code}).status_code,200)
                self.assertEqual(self.call("PATCH","/api/clients/"+ident,self.chef,{"blocked":True}).status_code,200)
            status=self.call("GET",path,key)
            self.assertEqual(status.json["trial_available"],not blocked)
            if blocked:
                self.assertNotEqual(self.call("POST",path+"/trial",key).status_code,200)
            else:
                self.assertEqual(self.call("POST",path+"/trial",key).status_code,200)
                self.assertFalse(self.call("GET",path,key).json["trial_available"])

    def test_support_history_isolation(self):
        path="/api/support/history"
        _,first=self.panel(self.chef,"support-first","master_revenda")
        _,second=self.panel(self.chef,"support-second","master_revenda")
        for method in ("GET","DELETE"):
            self.assertEqual(self.call(method,path).status_code,403)
        self.assertEqual(self.call("POST",path,data={"topic":"mac"}).status_code,403)
        self.assertEqual(self.call("GET",path,first).json,{"messages":[]})
        result=self.call("POST",path,first,{"topic":"mac"})
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json["messages"][0]["topic"],"mac")
        self.assertEqual(self.call("GET",path,second).json,{"messages":[]})
        self.assertEqual(self.call("GET",path,self.chef).json,{"messages":[]})
        self.assertEqual(self.call("POST",path,first,{"topic":"revendas"}).status_code,403)
        self.assertEqual(self.call("POST",path,first,{"topic":"unknown"}).status_code,400)
        self.assertEqual(self.call("POST",path,first,{"topic":"mac","account_id":"other"}).status_code,400)
        self.assertEqual(self.call("POST",path,self.chef,{"topic":"revendas"}).status_code,200)
        self.assertEqual(self.call("DELETE",path,second).status_code,200)
        self.assertEqual(len(self.call("GET",path,first).json["messages"]),1)
        self.assertEqual(self.call("DELETE",path,first).json,{"messages":[]})
        self.assertEqual(len(self.call("GET",path,self.chef).json["messages"]),1)
        self.assertEqual(self.call("POST","/api/logout",first).status_code,204)
        self.assertEqual(self.call("GET",path,first).status_code,403)

    def test_seller_recovery_isolated_and_preserves_original_license(self):
        seller, st = self.panel(self.chef,"recovery-seller","master_revenda")
        _, other = self.panel(self.chef,"recovery-other","master_revenda")
        old_key, new_key = [secrets.token_hex(32) for _ in range(2)]
        source = self.call("POST","/api/device/register",data={"app":"pro","device_key":old_key}).json
        source_path = "/api/device/"+source["id"]
        proof = self.call("POST",source_path+"/claim-code",old_key).json["claim_code"]
        self.assertEqual(self.call("POST","/api/clients/claim",st,{"app":"pro","mac":source["mac"],"claim_code":proof}).status_code,200)
        first = self.call("POST",source_path+"/trial",old_key)
        self.assertEqual(first.status_code,200)
        target = self.call("POST","/api/device/register",data={"app":"pro","device_key":new_key}).json
        target_path = "/api/device/"+target["id"]
        target_proof = self.call("POST",target_path+"/claim-code",new_key).json["claim_code"]
        path = "/api/clients/"+source["id"]+"/recover-installation"
        payload = {"target_mac":target["mac"],"claim_code":target_proof}
        before = self.db.collection("installations").document(source["id"]).get().to_dict()
        for unauthorized in (None,other,self.chef):
            self.assertEqual(self.call("POST",path,unauthorized,payload).status_code,403)
        self.assertEqual(self.db.collection("installations").document(source["id"]).get().to_dict(),before)
        result = self.call("POST",path,st,payload)
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json["mac"],source["mac"])
        self.assertEqual(result.json["expires_at"],first.json["expires_at"])
        self.assertTrue(result.json["trial_used"])
        self.assertNotEqual(self.call("GET",source_path,old_key).status_code,200)
        state = self.call("GET",source_path,new_key)
        self.assertEqual(state.status_code,200)
        self.assertEqual(state.json["expires_at"],first.json["expires_at"])
        self.assertNotEqual(self.call("POST",path,st,payload).status_code,200)

    def test_same_mac_reactivation_preview_is_read_only_and_owner_scoped(self):
        import time
        from unittest.mock import patch
        from firestore_reactivation_term import reactivation_term
        seller, st = self.panel(self.chef,"preview-term-owner","master_revenda")
        _, other = self.panel(self.chef,"preview-term-other","master_revenda")
        key = secrets.token_hex(32)
        device = self.call("POST","/api/device/register",data={"app":"pro","device_key":key}).json
        proof = self.call("POST","/api/device/"+device["id"]+"/claim-code",key).json["claim_code"]
        self.assertEqual(self.call("POST","/api/clients/claim",st,{"app":"pro","mac":device["mac"],"claim_code":proof}).status_code,200)
        path = "/api/clients/"+device["id"]+"/reactivation-preview"
        doc = self.db.collection("installations").document(device["id"])
        now = int(time.time())
        doc.update({"license_kind":"paid","expires_at":now-86400,"trial_started_at":now-100*86400})
        before = doc.get().to_dict()
        balance = self.call("GET","/api/credits",st).json["balance"]
        for token in (None,other,self.chef):
            self.assertEqual(self.call("POST",path,token,{"months":6}).status_code,403)
        for invalid in (0,13,True,"6",None,1.5):
            self.assertEqual(self.call("POST",path,st,{"months":invalid}).status_code,400)
        with patch("firestore_api_pilot.time.time",return_value=now):
            for months in range(1,13):
                result = self.call("POST",path,st,{"months":months})
                self.assertEqual(result.status_code,200)
                self.assertEqual(result.json["mac"],device["mac"])
                self.assertEqual(result.json["proposed_expires_at"],reactivation_term(now,months))
                self.assertTrue(result.json["preview"])
        self.assertEqual(doc.get().to_dict(),before)
        self.assertEqual(self.call("GET","/api/credits",st).json["balance"],balance)
        doc.update({"blocked":True})
        self.assertEqual(self.call("POST",path,st,{"months":1}).status_code,400)

    def test_paid_seller_reactivation_months(self):
        import calendar
        from datetime import datetime, timezone
        from unittest.mock import patch
        seller, st = self.panel(self.chef,"term-seller","master_revenda")
        _, other = self.panel(self.chef,"term-other","master_revenda")
        for months in (1,6,12):
            with self.subTest(months=months):
                old_key,new_key=[secrets.token_hex(32) for _ in range(2)]
                source=self.call("POST","/api/device/register",data={"app":"pro","device_key":old_key}).json
                source_path="/api/device/"+source["id"]
                proof=self.call("POST",source_path+"/claim-code",old_key).json["claim_code"]
                self.assertEqual(self.call("POST","/api/clients/claim",st,{"app":"pro","mac":source["mac"],"claim_code":proof}).status_code,200)
                doc=self.db.collection("installations").document(source["id"])
                now=int(__import__("time").time())
                # Seed paid history in disposable emulator; recovery must not debit credits.
                previous=now+45*86400 if months==1 else now-86400
                doc.update({"license_kind":"paid","expires_at":previous,"trial_started_at":now-100*86400})
                target=self.call("POST","/api/device/register",data={"app":"pro","device_key":new_key}).json
                target_path="/api/device/"+target["id"]
                code=self.call("POST",target_path+"/claim-code",new_key).json["claim_code"]
                path="/api/clients/"+source["id"]+"/recover-installation"
                payload={"target_mac":target["mac"],"claim_code":code,"reactivation_months":months}
                before=doc.get().to_dict()
                balance=self.call("GET","/api/credits",st).json["balance"]
                for invalid in (0,13,-1,True,"6",None,1.5):
                    self.assertGreaterEqual(self.call("POST",path,st,{**payload,"reactivation_months":invalid}).status_code,400)
                for unauthorized in (None,other,self.chef):
                    self.assertEqual(self.call("POST",path,unauthorized,payload).status_code,403)
                self.assertEqual(doc.get().to_dict(),before)
                with patch("firestore_devices.time.time",return_value=now):
                    result=self.call("POST",path,st,payload)
                self.assertEqual(result.status_code,200,msg=str(result.json))
                dt=datetime.fromtimestamp(now,timezone.utc)
                index=dt.month-1+months
                year,month=dt.year+index//12,index%12+1
                expected=max(previous,int(dt.replace(year=year,month=month,day=min(dt.day,calendar.monthrange(year,month)[1])).timestamp()))
                self.assertEqual(result.json["mac"],source["mac"])
                self.assertEqual(result.json["expires_at"],expected)
                self.assertEqual(self.call("GET","/api/credits",st).json["balance"],balance)
                self.assertNotEqual(self.call("GET",source_path,old_key).status_code,200)
                state=self.call("GET",source_path,new_key)
                self.assertEqual(state.status_code,200)
                self.assertEqual(state.json["expires_at"],expected)
                self.assertEqual(doc.get().to_dict()["owner_id"],seller)
                self.assertEqual(doc.get().to_dict()["trial_started_at"],before["trial_started_at"])
                self.assertNotEqual(self.call("POST",path,st,payload).status_code,200)

    def test_financial_and_device_flow(self):
        master,mt=self.panel(self.chef,"master","master_revenda")
        other,ot=self.panel(self.chef,"other","master_revenda")
        self.assertEqual(self.call("GET","/api/credits").status_code,403)
        data={"target_id":master,"quantity":3,"request_id":"transfer-"+uuid.uuid4().hex}
        self.assertEqual(self.call("POST","/api/credits/transfer",self.chef,data).status_code,200)
        self.assertTrue(self.call("POST","/api/credits/transfer",self.chef,data).json["replayed"])
        self.assertEqual(self.call("GET","/api/credits",mt).json["balance"],3)
        self.assertEqual(self.call("POST","/api/credits/transfer",mt,{**data,"target_id":other,"request_id":uuid.uuid4().hex}).status_code,409)
        key=secrets.token_hex(32)
        r=self.call("POST","/api/device/register",data={"app":"original","device_key":key})
        self.assertEqual(r.status_code,201)
        ident,mac=r.json["id"],r.json["mac"]
        code=self.call("POST",f"/api/device/{ident}/claim-code",key).json["claim_code"]
        self.assertEqual(self.call("POST","/api/clients/claim",mt,{"app":"original","mac":mac,"claim_code":code}).status_code,200)
        self.assertEqual(self.call("PATCH",f"/api/clients/{ident}",ot,{"blocked":True}).status_code,403)
        self.assertEqual(self.call("POST",f"/api/clients/{ident}/activate",ot,{"request_id":uuid.uuid4().hex}).status_code,409)
        activation_request={"request_id":uuid.uuid4().hex}
        first=self.call("POST",f"/api/clients/{ident}/activate",mt,activation_request)
        self.assertEqual(first.status_code,200)
        self.assertEqual(self.call("GET","/api/credits",mt).json["balance"],2)
        replay=self.call("POST",f"/api/clients/{ident}/activate",mt,activation_request)
        self.assertEqual(replay.status_code,200)
        self.assertTrue(replay.json["replayed"])
        self.assertEqual(replay.json["expires_at"],first.json["expires_at"])
        self.assertEqual(self.call("GET","/api/credits",mt).json["balance"],2)
        conflict=self.call("POST",f"/api/clients/{ident}/activate",mt,{**activation_request,"sale_cents":100})
        self.assertEqual(conflict.status_code,409)
        self.assertEqual(self.call("GET","/api/credits",mt).json["balance"],2)
        self.assertNotEqual(self.call("POST",f"/api/subscriptions/{master}",self.chef,{"request_id":uuid.uuid4().hex,"monthly_price_cents":10000}).status_code,200)
        self.assertFalse(self.call("GET","/api/credits",mt).json["unlimited"])
        self.assertEqual(self.call("GET","/api/credits",mt).json["balance"],2)
        self.assertEqual(self.call("POST","/api/logout",mt).status_code,204)
        self.assertEqual(self.call("GET","/api/credits",mt).status_code,403)


    def test_monthly_panel_renewal_preserves_credits(self):
        import time
        seller,st=self.panel(self.chef,"monthly-renewal","master_revenda",mode="monthly")
        self.assertTrue(self.call("GET","/api/credits",st).json["unlimited"])
        self.assertEqual(self.call("POST","/api/credits/transfer",self.chef,{"target_id":seller,"quantity":2,"request_id":uuid.uuid4().hex}).status_code,200)
        account=self.db.collection("accounts").document(seller)
        wallet=self.db.collection("credit_wallets").document(seller)
        expiry=account.get().to_dict()["expires_at"]
        request={"request_id":uuid.uuid4().hex,"monthly_price_cents":5000}
        url=f"/api/subscriptions/{seller}"
        self.http.application.config["REQUIRE_RENEWAL_EXPIRY"]=True
        self.assertEqual(self.call("POST",url,self.chef,request).status_code,400)
        request["expected_expiry"]=expiry
        self.assertEqual(self.call("POST",url,self.chef,{**request,"monthly_price_cents":10000}).status_code,409)
        self.assertEqual(self.call("POST",url,self.chef,request).status_code,200)
        self.assertEqual(account.get().to_dict()["expires_at"],expiry+30*86400)
        self.assertEqual(self.call("POST",url,self.chef,request).status_code,200)
        self.assertEqual(account.get().to_dict()["expires_at"],expiry+30*86400)
        stale={**request,"request_id":uuid.uuid4().hex}
        self.assertEqual(self.call("POST",url,self.chef,stale).status_code,409)
        self.assertEqual(account.get().to_dict()["expires_at"],expiry+30*86400)
        expired=int(time.time())-60
        request["expected_expiry"]=expired
        account.update({"expires_at":expired})
        wallet.update({"unlimited_until":expired})
        self.assertEqual(self.call("POST",url,self.chef,{**request,"request_id":uuid.uuid4().hex}).status_code,200)
        self.assertGreater(account.get().to_dict()["expires_at"],int(time.time()))
        self.assertEqual(wallet.get().to_dict()["balance"],2)

    def test_invited_registration(self):
        invite={"role":"master_revenda","mode":"credits"}
        self.assertEqual(self.call("POST","/api/panel-invites",data=invite).status_code,403)
        self.assertEqual(self.call("POST","/api/panel-invites",self.chef,{"role":"super_admin","mode":"credits"}).status_code,403)
        issued=self.call("POST","/api/panel-invites",self.chef,invite)
        self.assertEqual(issued.status_code,201)
        data=dict(code=issued.json["code"],full_name="Test Seller",email="seller@example.com",whatsapp="27999999999",username="invited",password="test-password-123456",confirm_password="test-password-123456")
        reg=self.call("POST","/api/register",data=data)
        self.assertEqual(reg.status_code,201)
        self.assertEqual(reg.json["status"],"pending_email")
        self.assertEqual(self.call("POST","/api/register",data=data).status_code,403)
        self.assertEqual(self.call("POST","/api/login",data={"username":"invited","password":data["password"]}).status_code,403)
        row=next(x for x in self.call("GET","/api/panels",self.chef).json if x["id"]==reg.json["id"])
        self.assertEqual(row["email"],data["email"])
        self.assertIsNone(row["expires_at"])
        self.assertNotIn("password_hash",row)
        _,mt=self.panel(self.chef,"other","master_revenda")
        self.assertEqual(self.call("POST","/api/panel-invites",mt,invite).status_code,403)
        self.assertEqual(self.call("GET","/api/panels",mt).json,[])
        self.assertEqual(self.call("GET","/api/me",mt).json["username"],"other")

    def test_panel_block_controls(self):
        ultra,ut=self.panel(self.chef,"ultra","ultra_master")
        master,mt=self.panel(ut,"master","master_revenda")
        other,ot=self.panel(self.chef,"other","ultra_master")
        self.assertEqual(self.call("PATCH","/api/panels/"+master,ot,{"status":"blocked"}).status_code,403)
        self.assertEqual(self.call("PATCH","/api/panels/"+self.root,ut,{"status":"blocked"}).status_code,403)
        self.assertEqual(self.call("PATCH","/api/panels/"+master,self.chef,{"status":"blocked"}).status_code,200)
        self.assertEqual(self.call("GET","/api/me",mt).status_code,403)
        self.assertEqual(self.call("PATCH","/api/panels/"+master,ut,{"status":"active"}).status_code,403)
        self.assertEqual(self.call("PATCH","/api/panels/"+master,self.chef,{"status":"active"}).status_code,200)
        self.assertEqual(self.call("GET","/api/me",mt).status_code,403)
        fresh=self.login("master","test-password-123456")
        self.assertEqual(self.call("GET","/api/me",fresh).status_code,200)
        self.assertEqual(self.call("PATCH","/api/panels/"+ultra,self.chef,{"status":"blocked"}).status_code,200)
        self.assertEqual(self.call("GET","/api/me",fresh).status_code,403)

    def test_catalog_founder_publication(self):
        _,mt=self.panel(self.chef,"seller","master_revenda")
        _,ut=self.panel(self.chef,"catalog-ultra","ultra_master")
        _,child=self.panel(ut,"catalog-child","master_revenda")
        payload={"name":"IVEPLAY TEST","version":"1","download_url":"https://example.com/app.apk","downloader_code":"1234567","published":False}
        self.assertEqual(self.call("PUT","/api/admin/apps/test_app",mt,payload).status_code,403)
        self.assertEqual(self.call("PUT","/api/admin/apps/test_app",self.chef,payload).status_code,200)
        self.assertEqual(self.call("GET","/api/apps",mt).json,[])
        self.assertEqual(self.call("GET","/api/admin/apps",mt).status_code,403)
        self.assertEqual(self.call("PUT","/api/admin/apps/test_app",self.chef,{**payload,"published":True,"downloader_code":""}).status_code,400)
        self.assertEqual(self.call("PUT","/api/admin/apps/test_app",self.chef,{**payload,"published":True}).status_code,200)
        for token in (mt,ut,child):
            catalog=self.call("GET","/api/apps",token)
            self.assertEqual(catalog.status_code,200)
            self.assertEqual(len(catalog.json),1)
            self.assertEqual(catalog.json[0]["downloader_code"],"1234567")
            self.assertEqual(catalog.json[0]["download_url"],payload["download_url"])
            self.assertEqual(self.call("PUT","/api/admin/apps/test_app",token,payload).status_code,403)
        self.assertEqual(self.call("PUT","/api/admin/apps/test_app",self.chef,payload).status_code,200)
        for token in (mt,ut,child):
            self.assertEqual(self.call("GET","/api/apps",token).json,[])

    def test_operations_founder_only(self):
        _,mt=self.panel(self.chef,"seller","master_revenda")
        _,ut=self.panel(self.chef,"ultra","ultra_master")
        path="/api/admin/operations/original"
        data={"maintenance":True,"message":"Teste de manutenção","minimum_version":"2.0.0"}
        for token in (None,mt,ut):
            self.assertEqual(self.call("PUT",path,token,data).status_code,403)
        self.assertEqual(self.call("GET","/api/operations").status_code,403)
        self.assertEqual(self.call("PUT",path,self.chef,data).status_code,200)
        for token in (mt,ut,self.chef):
            result=self.call("GET","/api/operations",token)
            self.assertEqual(result.status_code,200)
            self.assertFalse(result.json["enforcement_enabled"])
            self.assertEqual(result.json["settings"][0]["message"],data["message"])
        self.assertEqual(self.call("PUT","/api/admin/operations/cronosplay",self.chef,data).status_code,400)
        self.assertEqual(self.call("PUT",path,self.chef,{**data,"minimum_version":"invalid"}).status_code,400)
        self.assertEqual(self.call("PUT",path,self.chef,{**data,"maintenance":"true"}).status_code,400)
        self.assertEqual(self.call("PUT","/api/admin/operations/panels",self.chef,data).status_code,400)
        self.assertEqual(self.call("PUT",path,self.chef,{**data,"maintenance":False}).status_code,200)
        self.assertFalse(self.call("GET","/api/operations",mt).json["settings"][0]["maintenance"])

    def test_revoke_all_sessions(self):
        _,mt=self.panel(self.chef,"seller","master_revenda")
        second=self.login("seller","test-password-123456")
        path="/api/session/revoke-all"
        self.assertEqual(self.call("POST",path,data={"password":"test-password-123456"}).status_code,403)
        self.assertEqual(self.call("POST",path,mt,{"password":"incorrect"}).status_code,403)
        self.assertEqual(self.call("GET","/api/me",second).status_code,200)
        self.assertEqual(self.call("POST",path,mt,{"password":"test-password-123456"}).status_code,200)
        for token in (mt,second):
            self.assertEqual(self.call("GET","/api/me",token).status_code,403)
        self.assertEqual(self.call("GET","/api/me",self.chef).status_code,200)
        fresh=self.login("seller","test-password-123456")
        self.assertEqual(self.call("GET","/api/me",fresh).status_code,200)

    def test_panel_password_boundary(self):
        from firestore_panel_sale_registration import validate_buyer
        from firestore_auth import AuthError
        data=dict(username="boundary",role="chef_master",mode="credits",days=None)
        fields=("Test User","test@example.invalid","27999999999","boundary")
        password="Test!888"
        with self.assertRaises(AuthError):
            validate_buyer(*fields,password[:-1],password[:-1])
        validate_buyer(*fields,password,password)
        self.assertEqual(self.call("POST","/api/panels",self.chef,dict(data,password=password[:-1])).status_code,403)
        self.assertEqual(self.call("POST","/api/panels",self.chef,dict(data,password=password)).status_code,201)
        self.assertTrue(self.login("boundary",password))

    def test_change_password_session_rotation(self):
        _,mt=self.panel(self.chef,"seller","master_revenda")
        second=self.login("seller","test-password-123456")
        path="/api/session/change-password"
        new="Test!888"
        data={"current_password":"test-password-123456","new_password":new,"confirm_password":new}
        self.assertEqual(self.call("POST",path,mt,{**data,"confirm_password":"mismatch"}).status_code,400)
        self.assertEqual(self.call("POST",path,mt,data).status_code,200)
        self.assertEqual(self.call("GET","/api/me",mt).status_code,403)
        self.assertEqual(self.call("GET","/api/me",second).status_code,403)
        self.assertEqual(self.call("GET","/api/me",self.chef).status_code,200)
        fresh=self.login("seller",new)
        self.assertEqual(self.call("GET","/api/me",fresh).status_code,200)

    def test_login_history_is_account_scoped(self):
        _,seller=self.panel(self.chef,"seller","master_revenda")
        self.login("seller","test-password-123456")
        path="/api/session/history"
        self.assertEqual(self.call("GET",path).status_code,403)
        founder=self.call("GET",path,self.chef)
        own=self.call("GET",path,seller)
        self.assertEqual(founder.status_code,200)
        self.assertEqual(own.status_code,200)
        self.assertEqual(len(founder.json),1)
        self.assertEqual(len(own.json),2)
        for row in own.json:
            self.assertEqual(set(row),{"created_at","action"})
            self.assertEqual(row["action"],"session.login")

    def test_support_direct_superior_and_private_ticket(self):
        _,seller=self.panel(self.chef,"seller","master_revenda")
        _,other=self.panel(self.chef,"other","master_revenda")
        path="/api/support"
        payload={"subject":"Teste de suporte","message":"Solicitação de teste"}
        self.assertEqual(self.call("POST",path,self.chef,payload).status_code,403)
        created=self.call("POST",path,seller,payload)
        self.assertEqual(created.status_code,201)
        ticket=created.json["id"]
        self.assertEqual(self.call("GET",path,other).json,[])
        self.assertEqual(self.call("GET",path,seller).json[0]["id"],ticket)
        self.assertEqual(self.call("GET",path,self.chef).json[0]["id"],ticket)
        reply={"reply":"Resposta de teste","status":"closed"}
        self.assertEqual(self.call("PATCH",path+"/"+ticket,other,reply).status_code,403)
        self.assertEqual(self.call("PATCH",path+"/"+ticket,seller,reply).status_code,403)
        self.assertEqual(self.call("PATCH",path+"/"+ticket,self.chef,reply).status_code,200)
        self.assertEqual(self.call("GET",path,seller).json[0]["status"],"closed")
        self.assertEqual(self.call("PATCH",path+"/"+ticket,self.chef,reply).status_code,400)

    def test_license_transfer_preserves_expiry_and_credits(self):
        master,mt=self.panel(self.chef,"seller","master_revenda")
        _,other=self.panel(self.chef,"other","master_revenda")
        self.assertEqual(self.call("POST","/api/credits/transfer",self.chef,{"target_id":master,"quantity":3,"request_id":uuid.uuid4().hex}).status_code,200)
        def device():
            key=secrets.token_hex(32)
            result=self.call("POST","/api/device/register",data={"app":"original","device_key":key})
            self.assertEqual(result.status_code,201)
            row=result.json
            code=self.call("POST","/api/device/"+row["id"]+"/claim-code",key).json["claim_code"]
            return row,code
        source,proof=device()
        self.assertEqual(self.call("POST","/api/clients/claim",mt,{"app":"original","mac":source["mac"],"claim_code":proof}).status_code,200)
        self.assertEqual(self.call("POST","/api/clients/"+source["id"]+"/activate",mt,{"request_id":uuid.uuid4().hex}).status_code,200)
        old=self.db.collection("installations").document(source["id"]).get().to_dict()
        balance=self.call("GET","/api/credits",mt).json["balance"]
        target,code=device()
        path="/api/clients/"+source["id"]+"/transfer-license"
        data={"target_mac":target["mac"],"claim_code":code}
        self.assertEqual(self.call("POST",path,other,data).status_code,403)
        source_ref=self.db.collection("installations").document(source["id"])
        target_ref=self.db.collection("installations").document(target["id"])
        from google.cloud import firestore
        for archived in (source_ref,target_ref):
            archived.update({"archived_at":1})
            self.assertEqual(self.call("POST",path,mt,data).status_code,400)
            self.assertEqual(self.call("GET","/api/credits",mt).json["balance"],balance)
            self.assertEqual(source_ref.get().to_dict()["expires_at"],old["expires_at"])
            archived.update({"archived_at":firestore.DELETE_FIELD})
        result=self.call("POST",path,mt,data)
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json["expires_at"],old["expires_at"])
        moved=self.db.collection("installations").document(target["id"]).get().to_dict()
        previous=self.db.collection("installations").document(source["id"]).get().to_dict()
        self.assertEqual(moved["owner_id"],master)
        self.assertEqual(moved["expires_at"],old["expires_at"])
        self.assertTrue(previous["blocked"])
        self.assertTrue(previous["retired"])
        self.assertEqual(previous["transferred_to"],target["id"])
        self.assertEqual(previous["transferred_expires_at"],old["expires_at"])
        self.assertIsNone(previous["expires_at"])
        self.assertNotEqual(self.call("PATCH","/api/clients/"+source["id"],mt,{"blocked":False}).status_code,200)
        self.assertNotEqual(self.call("POST","/api/clients/"+source["id"]+"/activate",mt,{"request_id":uuid.uuid4().hex}).status_code,200)
        self.assertEqual(self.call("GET","/api/credits",mt).json["balance"],balance)
        self.assertEqual(self.call("POST",path,mt,data).status_code,400)

    def test_activation_receipts_are_private_and_not_bank_confirmation(self):
        master,mt=self.panel(self.chef,"seller","master_revenda")
        _,other=self.panel(self.chef,"other","master_revenda")
        self.assertEqual(self.call("POST","/api/credits/transfer",self.chef,{"target_id":master,"quantity":3,"request_id":uuid.uuid4().hex}).status_code,200)
        key=secrets.token_hex(32)
        device=self.call("POST","/api/device/register",data={"app":"original","device_key":key}).json
        ident=device["id"]
        code=self.call("POST","/api/device/"+ident+"/claim-code",key).json["claim_code"]
        self.assertEqual(self.call("POST","/api/clients/claim",mt,{"app":"original","mac":device["mac"],"claim_code":code}).status_code,200)
        self.assertEqual(self.call("POST","/api/clients/"+ident+"/activate",mt,{"request_id":uuid.uuid4().hex}).status_code,200)
        path="/api/finance/receipts"
        self.assertEqual(self.call("GET",path).status_code,403)
        self.assertEqual(self.call("GET",path,other).json,[])
        self.assertEqual(self.call("GET",path,self.chef).json,[])
        result=self.call("GET",path,mt)
        self.assertEqual(result.status_code,200)
        self.assertEqual(len(result.json),1)
        receipt=result.json[0]
        self.assertEqual(receipt["installation_id"],ident)
        self.assertEqual(receipt["added_days"],365)
        self.assertFalse(receipt["bank_payment_verified"])
        self.assertEqual(receipt["expires_at"],self.db.collection("installations").document(ident).get().to_dict()["expires_at"])
        # Exercise the existing internal plan-aware activation in the emulator.
        from firestore_activation import activate_annual
        for months in (3,6):
            activate_annual(self.db,master,ident,uuid.uuid4().hex,plan_months=months)
        result=self.call("GET",path,mt)
        self.assertEqual(result.status_code,200)
        self.assertEqual(len(result.json),3)
        by_days={row["added_days"]:row for row in result.json}
        self.assertEqual(set(by_days),{90,180,365})
        self.assertEqual(by_days[90]["recorded_amount_cents"],500)
        self.assertEqual(by_days[180]["recorded_amount_cents"],1000)
        self.assertTrue(all(row["bank_payment_verified"] is False for row in result.json))
        self.assertEqual(self.call("GET",path,other).json,[])

    def test_atomic_mac_fulfillment_fixture_and_replay(self):
        from decimal import Decimal
        from mac_fulfillment_emulator import rehearse_mac_fulfillment
        from mac_license_transition_preflight import MacTransitionError
        seller, token = self.panel(self.chef, "atomic-seller", "master_revenda")
        self.assertEqual(self.call("POST","/api/credits/transfer",self.chef,
            {"target_id":seller,"quantity":1,"request_id":uuid.uuid4().hex}).status_code,200)
        key = secrets.token_hex(32)
        device = self.call("POST","/api/device/register",data={"app":"pro","device_key":key}).json
        ident = device["id"]
        proof = self.call("POST","/api/device/"+ident+"/claim-code",key).json["claim_code"]
        self.assertEqual(self.call("POST","/api/clients/claim",token,
            {"app":"pro","mac":device["mac"],"claim_code":proof}).status_code,200)
        device_ref = self.db.collection("installations").document(ident)
        row = device_ref.get().to_dict()
        order_id = "b"*64
        payment_id = "pay_fixture_123"
        reference = "iveplay-mac-"+order_id
        order = dict(fixture_only=True, environment="production", order_id=order_id,
                     payment_id=payment_id, customer_id="cus_fixture", billing_type="PIX",
                     external_reference=reference, seller_id=seller, installation_id=ident,
                     plan_months=3, duration_days=90, amount_cents=500, currency="BRL",
                     status="payment_verified", operation="activation", app="pro",
                     mac=row["mac"], key_hash=row["key_hash"], license_expires_at=row.get("expires_at"))
        order_ref = self.db.collection("mac_fulfillment_fixtures").document(order_id)
        order_ref.set(order)
        self.db.collection("activation_order_pending").document(ident).set({"order_id":order_id})
        payment = dict(id=payment_id,status="RECEIVED",deleted=False,billingType="PIX",
                       customer="cus_fixture",externalReference=reference,
                       value=Decimal("5.00"),netValue=Decimal("4.00"))
        wallet_ref = self.db.collection("sim_wallets").document(seller)
        wallet_ref.set({"available":100,"reserved":0})
        with self.assertRaises(MacTransitionError):
            rehearse_mac_fulfillment(self.db,order_id,dict(payment,status="PENDING"))
        self.assertEqual(device_ref.get().to_dict(),row)
        self.assertEqual(wallet_ref.get().to_dict()["available"],100)
        self.assertEqual(self.call("GET","/api/credits",token).json["balance"],1)
        result = rehearse_mac_fulfillment(self.db,order_id,payment)
        self.assertFalse(result["replayed"])
        self.assertFalse(result["real_funds_moved"])
        self.assertEqual(device_ref.get().to_dict()["expires_at"],result["expires_at"])
        self.assertTrue(self.call("GET","/api/device/"+ident,key).json["active"])
        self.assertEqual(self.call("GET","/api/credits",token).json["balance"],0)
        self.assertEqual(wallet_ref.get().to_dict()["available"],500)
        self.assertEqual(len(self.call("GET","/api/finance/receipts",token).json),1)
        replay = rehearse_mac_fulfillment(self.db,order_id,payment)
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["expires_at"],result["expires_at"])
        self.assertEqual(wallet_ref.get().to_dict()["available"],500)
        self.assertEqual(self.call("GET","/api/credits",token).json["balance"],0)
        self.assertEqual(len(self.call("GET","/api/finance/receipts",token).json),1)

    def test_supported_apps_license_lifecycle(self):
        master,mt=self.panel(self.chef,"licseller","master_revenda")
        self.assertEqual(self.call("POST","/api/credits/transfer",self.chef,{"target_id":master,"quantity":4,"request_id":uuid.uuid4().hex}).status_code,200)
        for app in ("original","premium","pro","ultra_hd"):
            with self.subTest(app=app):
                key=secrets.token_hex(32)
                registered=self.call("POST","/api/device/register",data={"app":app,"device_key":key})
                self.assertEqual(registered.status_code,201)
                ident,mac=registered.json["id"],registered.json["mac"]
                path="/api/device/"+ident
                self.assertEqual(self.call("POST","/api/device/register",data={"app":app,"device_key":key}).json,registered.json)
                self.assertEqual(self.call("GET",path,secrets.token_hex(32)).status_code,400)
                trial=self.call("POST",path+"/trial",key)
                self.assertEqual(trial.status_code,200)
                self.assertEqual(trial.json["expires_at"]-trial.json["server_time"],3*86400)
                self.assertEqual(self.call("POST",path+"/trial",key).status_code,400)
                code=self.call("POST",path+"/claim-code",key).json["claim_code"]
                self.assertEqual(self.call("POST","/api/clients/claim",mt,{"app":app,"mac":mac,"claim_code":code}).status_code,200)
                activation=self.call("POST","/api/clients/"+ident+"/activate",mt,{"request_id":uuid.uuid4().hex})
                self.assertEqual(activation.status_code,200)
                self.assertEqual(activation.json["expires_at"],trial.json["expires_at"]+365*86400)
                self.assertTrue(self.call("GET",path,key).json["active"])
                self.assertEqual(self.call("PATCH","/api/clients/"+ident,mt,{"blocked":True}).status_code,200)
                self.assertFalse(self.call("GET",path,key).json["active"])
                self.assertEqual(self.call("PATCH","/api/clients/"+ident,mt,{"blocked":False}).status_code,200)
                self.assertTrue(self.call("GET",path,key).json["active"])
        self.assertEqual(self.call("GET","/api/credits",mt).json["balance"],0)

    def test_retired_installation_cannot_consume_credit(self):
        master,mt=self.panel(self.chef,"retiredseller","master_revenda")
        self.assertEqual(self.call("POST","/api/credits/transfer",self.chef,{"target_id":master,"quantity":1,"request_id":uuid.uuid4().hex}).status_code,200)
        key=secrets.token_hex(32)
        registered=self.call("POST","/api/device/register",data={"app":"pro","device_key":key})
        self.assertEqual(registered.status_code,201)
        ident,mac=registered.json["id"],registered.json["mac"]
        code=self.call("POST","/api/device/"+ident+"/claim-code",key).json["claim_code"]
        self.assertEqual(self.call("POST","/api/clients/claim",mt,{"app":"pro","mac":mac,"claim_code":code}).status_code,200)
        doc=self.db.collection("installations").document(ident)
        doc.update({"retired":True})
        before=doc.get().to_dict()
        for token in (mt,self.chef):
            request_id=uuid.uuid4().hex
            self.assertEqual(self.call("POST","/api/clients/"+ident+"/activate",token,{"request_id":request_id}).status_code,409)
            self.assertFalse(self.db.collection("credit_events").document(request_id).get().exists)
            self.assertFalse(self.db.collection("activation_sales").document(request_id).get().exists)
        self.assertEqual(self.call("GET","/api/credits",mt).json["balance"],1)
        self.assertEqual(doc.get().to_dict(),before)

    def test_sensitive_response_headers(self):
        responses=[self.call("GET","/admin"),self.call("GET","/api/me",self.chef),self.call("GET","/api/me"),self.call("POST","/api/login",data={"username":"chef","password":"test-password-123456"}),self.call("POST","/api/login",data={"username":"chef","password":"wrong"})]
        self.assertEqual([r.status_code for r in responses],[200,200,403,200,403])
        for response in responses:
            self.assertEqual(response.headers["Cache-Control"],"no-store")
            self.assertEqual(response.headers["X-Content-Type-Options"],"nosniff")
            self.assertEqual(response.headers["X-Frame-Options"],"DENY")
            self.assertEqual(response.headers["Referrer-Policy"],"no-referrer")
            self.assertIn("geolocation=()",response.headers["Permissions-Policy"])

    def test_optional_iptv_offer_isolation(self):
        _,seller=self.panel(self.chef,"iptvseller","master_revenda")
        _,other=self.panel(self.chef,"iptvother","master_revenda")
        offer="/api/iptv/offer"
        self.assertFalse(self.call("GET",offer,seller).json["enabled"])
        self.assertEqual(self.call("PUT",offer,seller,{"enabled":True,"monthly_price_cents":2500}).status_code,200)
        self.assertEqual(self.call("PUT",offer,other,{"enabled":True,"monthly_price_cents":3500}).status_code,200)
        self.assertEqual(self.call("GET",offer,seller).json["monthly_price_cents"],2500)
        self.assertEqual(self.call("GET",offer,other).json["monthly_price_cents"],3500)
        self.assertEqual(self.call("PUT",offer,seller,{"enabled":True,"monthly_price_cents":None}).status_code,400)
        self.assertEqual(self.call("GET",offer).status_code,403)
        key=secrets.token_hex(32)
        device=self.call("POST","/api/device/register",data={"app":"original","device_key":key}).json
        base="/api/device/"+device["id"]
        self.assertFalse(self.call("GET",base+"/iptv-offer",key).json["enabled"])
        code=self.call("POST",base+"/claim-code",key).json["claim_code"]
        self.assertEqual(self.call("POST","/api/clients/claim",seller,{"app":"original","mac":device["mac"],"claim_code":code}).status_code,200)
        result=self.call("GET",base+"/iptv-offer",key).json
        self.assertTrue(result["enabled"])
        self.assertEqual(result["monthly_price_cents"],2500)
        self.assertFalse(result["trial_available"])
        self.assertFalse(result["subscription_available"])
        self.assertEqual(self.call("GET",base+"/iptv-offer",secrets.token_hex(32)).status_code,400)
        self.assertEqual(self.call("PUT",offer,seller,{"enabled":False}).status_code,200)
        self.assertFalse(self.call("GET",base+"/iptv-offer",key).json["enabled"])
        self.assertEqual(self.call("GET",offer,other).json["monthly_price_cents"],3500)

    def test_iptv_supplier_draft_isolation(self):
        _,seller=self.panel(self.chef,"supplierone","master_revenda")
        _,other=self.panel(self.chef,"suppliertwo","master_revenda")
        path="/api/iptv/supplier-draft"
        self.assertEqual(self.call("GET",path).status_code,403)
        self.assertEqual(self.call("GET",path,seller).json["status"],"not_configured")
        first=self.call("PUT",path,seller,{"name":"Fornecedor A"})
        self.assertEqual(first.status_code,200)
        self.assertEqual(first.json["status"],"pending_validation")
        self.assertEqual(self.call("PUT",path,other,{"name":"Fornecedor B"}).status_code,200)
        second=self.call("PUT",path,seller,{"name":"Fornecedor C"})
        self.assertEqual(second.status_code,200)
        self.assertNotEqual(first.json["revision"],second.json["revision"])
        self.assertEqual(self.call("GET",path,other).json["name"],"Fornecedor B")
        self.assertEqual(self.call("GET",path,seller).json["name"],"Fornecedor C")
        self.assertEqual(self.call("PUT",path,seller,{"name":"X","status":"active"}).status_code,400)
        self.assertEqual(self.call("PUT",path,seller,{"name":""}).status_code,400)


    def test_pro_annual_activation_from_trial_is_owner_scoped_and_idempotent(self):
        seller, st = self.panel(self.chef,"pro-annual-seller","master_revenda")
        other, ot = self.panel(self.chef,"pro-annual-other","master_revenda")
        for account in (seller,other):
            self.assertEqual(self.call("POST","/api/credits/transfer",self.chef,{"target_id":account,"quantity":1,"request_id":uuid.uuid4().hex}).status_code,200)
        key=secrets.token_hex(32)
        device=self.call("POST","/api/device/register",data={"app":"pro","device_key":key}).json
        path="/api/device/"+device["id"]
        trial=self.call("POST",path+"/trial",key)
        self.assertEqual(trial.status_code,200)
        code=self.call("POST",path+"/claim-code",key).json["claim_code"]
        self.assertEqual(self.call("POST","/api/clients/claim",st,{"app":"pro","mac":device["mac"],"claim_code":code}).status_code,200)
        activate="/api/clients/"+device["id"]+"/activate"
        payload={"request_id":uuid.uuid4().hex}
        for unauthorized in (None,ot,self.chef):
            self.assertNotEqual(self.call("POST",activate,unauthorized,payload).status_code,200)
        self.assertEqual(self.call("GET","/api/credits",st).json["balance"],1)
        self.assertEqual(self.call("GET","/api/credits",ot).json["balance"],1)
        from google.cloud import firestore
        doc=self.db.collection("installations").document(device["id"])
        doc.update({"archived_at":1})
        self.assertNotEqual(self.call("POST",activate,st,payload).status_code,200)
        self.assertNotEqual(self.call("PATCH","/api/clients/"+device["id"],st,{"blocked":False}).status_code,200)
        self.assertEqual(self.call("GET","/api/credits",st).json["balance"],1)
        self.assertEqual(doc.get().to_dict()["expires_at"],trial.json["expires_at"])
        doc.update({"archived_at":firestore.DELETE_FIELD})
        first=self.call("POST",activate,st,payload)
        self.assertEqual(first.status_code,200)
        self.assertEqual(first.json["expires_at"],trial.json["expires_at"]+365*86400)
        replay=self.call("POST",activate,st,payload)
        self.assertEqual(replay.status_code,200)
        self.assertTrue(replay.json["replayed"])
        self.assertEqual(replay.json["expires_at"],first.json["expires_at"])
        current=self.call("GET",path,key).json
        self.assertTrue(current["active"])
        self.assertEqual(current["license_kind"],"paid")
        self.assertEqual(current["mac"],device["mac"])
        self.assertEqual(self.call("GET","/api/credits",st).json["balance"],0)
        self.assertEqual(self.call("GET","/api/credits",ot).json["balance"],1)
        self.assertNotEqual(self.call("POST",activate,st,{"request_id":uuid.uuid4().hex}).status_code,200)
        self.assertEqual(self.call("GET",path,key).json["expires_at"],first.json["expires_at"])


    def test_seller_request_transfers_new_mac_without_manual_code(self):
        for product in ("original","pro","premium","ultra_hd"):
            with self.subTest(product=product):
                self._assert_seller_request_transfer(product)

    def _assert_seller_request_transfer(self,product):
        seller,st=self.panel(self.chef,"request-transfer-seller-"+product,"master_revenda")
        _,ot=self.panel(self.chef,"request-transfer-other-"+product,"master_revenda")
        self.assertEqual(self.call("POST","/api/credits/transfer",self.chef,{"target_id":seller,"quantity":1,"request_id":uuid.uuid4().hex}).status_code,200)
        old_key,new_key=secrets.token_hex(32),secrets.token_hex(32)
        source=self.call("POST","/api/device/register",data={"app":product,"device_key":old_key}).json
        old_path="/api/device/"+source["id"]
        proof=self.call("POST",old_path+"/claim-code",old_key).json["claim_code"]
        self.assertEqual(self.call("POST","/api/clients/claim",st,{"app":product,"mac":source["mac"],"claim_code":proof}).status_code,200)
        paid=self.call("POST","/api/clients/"+source["id"]+"/activate",st,{"request_id":uuid.uuid4().hex})
        self.assertEqual(paid.status_code,200)
        target=self.call("POST","/api/device/register",data={"app":product,"device_key":new_key}).json
        target_path="/api/device/"+target["id"]
        request_path=target_path+"/recovery-request-preview"
        self.assertNotEqual(self.call("POST",request_path,old_key,{"seller_id":seller}).status_code,201)
        # A live ordinary pairing must not be replaced by a recovery request.
        pairing=self.call("POST",target_path+"/claim-code",new_key)
        self.assertEqual(pairing.status_code,200)
        proof_doc=self.db.collection("device_claim_codes").document(target["id"])
        before=proof_doc.get().to_dict()
        self.assertNotEqual(self.call("POST",request_path,new_key,{"seller_id":seller}).status_code,201)
        self.assertEqual(proof_doc.get().to_dict(),before)
        self.assertFalse(self.call("GET",target_path,new_key).json["recovery_pending"])
        proof_doc.update({"expires_at":1})
        seller_doc=self.db.collection("accounts").document(seller)
        original_expiry=seller_doc.get().to_dict()["expires_at"]
        seller_doc.update({"expires_at":1})
        self.assertNotEqual(self.call("POST",request_path,new_key,{"seller_id":seller}).status_code,201)
        self.assertFalse(self.call("GET",target_path,new_key).json["recovery_pending"])
        seller_doc.update({"expires_at":original_expiry})
        self.assertEqual(self.call("POST",request_path,new_key,{"seller_id":seller}).status_code,201)
        pending="/api/clients/recovery-requests-preview"
        self.assertEqual(self.call("GET",pending,ot).json,[])
        requests=self.call("GET",pending,st).json
        self.assertEqual(len(requests),1)
        self.assertEqual(requests[0]["target_mac"],target["mac"])
        transfer="/api/clients/"+source["id"]+"/transfer-license-request-preview"
        contact={"name":"Cliente teste","whatsapp":"27999990000","notes":"Histórico de atendimento"}
        old_contact="/api/clients/"+source["id"]+"/contact"
        new_contact="/api/clients/"+target["id"]+"/contact"
        self.assertEqual(self.call("PUT",old_contact,st,contact).status_code,200)
        payload={"target_mac":target["mac"],"request_id":requests[0]["request_id"]}
        self.assertNotEqual(self.call("POST",transfer,ot,payload).status_code,200)
        self.assertNotEqual(self.call("POST",transfer,st,{**payload,"request_id":secrets.token_urlsafe(18)}).status_code,200)
        self.assertFalse(self.call("GET",target_path,new_key).json["active"])
        result=self.call("POST",transfer,st,payload)
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json["expires_at"],paid.json["expires_at"])
        self.assertEqual(self.call("GET",new_contact,st).json,contact)
        self.assertNotEqual(self.call("GET",new_contact,ot).status_code,200)
        self.assertNotEqual(self.call("PUT",old_contact,st,contact).status_code,200)
        rows={row["id"]:row for row in self.call("GET","/api/clients",st).json}
        self.assertTrue(rows[source["id"]]["retired"])
        self.assertEqual(rows[source["id"]]["transferred_to"],target["id"])
        self.assertEqual(rows[target["id"]]["transferred_from"],source["id"])
        self.assertFalse(rows[target["id"]]["retired"])
        self.assertNotIn(source["id"],{row["id"] for row in self.call("GET","/api/clients",ot).json})
        self.assertNotIn(target["id"],{row["id"] for row in self.call("GET","/api/clients",ot).json})
        current=self.call("GET",target_path,new_key).json
        self.assertTrue(current["active"])
        self.assertEqual(current["mac"],target["mac"])
        self.assertFalse(current["recovery_pending"])
        self.assertFalse(self.call("GET",old_path,old_key).json["active"])
        self.assertEqual(self.call("GET","/api/credits",st).json["balance"],0)
        self.assertEqual(self.call("GET",pending,st).json,[])
        self.assertNotEqual(self.call("POST",transfer,st,payload).status_code,200)
