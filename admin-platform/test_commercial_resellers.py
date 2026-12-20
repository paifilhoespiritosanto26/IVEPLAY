import os,time
from unittest import TestCase
from unittest.mock import patch
from commercial_resellers import identity,plan,owner_valid
from founder_sale_inbox import panel_binding
from founder_mac_view import merge
from test_founder_sale_inbox import DB,ROOT


class Query(DB):
    def collection(self,key):
        return Query(self.data,self.path+"/"+key)
    def where(self,*args):
        return self


class Resellers(TestCase):
    def setUp(self):
        env=patch.dict(os.environ,IVEPLAY_FOUNDER_SALE_INBOX="yes",IVEPLAY_INBOX_PANEL_FOUNDER_ID="panel",IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID="merchant")
        env.start()
        self.addCleanup(env.stop)
        self.private=DB({"/system/super_admin":{"account_id":"panel"}})
        self.db=Query({"/system/super_admin":{"account_id":"merchant"},"/accounts/merchant":dict(ROOT,id="merchant",source="commercial_bootstrap_v1")})
        self.actor=dict(id="b"*32,parent_id="panel",mode="credits",role="ultra_master",status="active",created_at=10)
        self.credits=dict(account_id=self.actor["id"],balance=5)

    def test_no_duplication_or_credentials(self):
        key,data=plan(self.actor["id"],dict(self.actor,password_hash="secret",email="email"),self.credits,20)
        self.assertEqual(data["credit_wallets"]["balance"],0)
        self.assertEqual(data["commercial_wallets"]["available_cents"],0)
        self.assertEqual(self.credits["balance"],5)
        self.assertNotIn("email",str(data))
        self.assertNotIn("secret",str(data))
        self.assertNotEqual(key,self.actor["id"])

    def test_verify_ownership(self):
        ids=[]
        for i,role in enumerate(["ultra_master","chef_master","master_revenda"]):
            ident=str(i)*32
            actor=dict(self.actor,id=ident,role=role)
            key,data=plan(ident,actor,dict(account_id=ident,balance=0),20)
            self.assertEqual(panel_binding(self.private,None,ident,actor),key)
            self.assertFalse(owner_valid(self.db,key))
            self.db.data["/accounts/"+key]=data["accounts"]
            self.db.data["/installations/"+ident]=dict(owner_id=key,app="pro",mac=f"02:00:00:00:00:0{i}",blocked=False)
            self.assertTrue(owner_valid(self.db,key))
            ids.append(key)
        for i,key in enumerate(ids):
            self.assertEqual([r["mac"] for r in merge(self.db,key,[])],[f"02:00:00:00:00:0{i}"])
        self.db.data["/accounts/"+ids[0]]["panel_id"]="1"*32
        self.assertFalse(owner_valid(self.db,ids[0]))

    def test_inactive_or_wrong_parent(self):
        for change in (dict(status="blocked"),dict(parent_id="other"),dict(source="hosted_panel_sandbox_login"),
                       dict(expires_at=1),dict(role="super_admin"),dict(id="c"*32)):
            self.assertIsNone(identity(self.actor["id"],dict(self.actor,**change)))

    def test_monthly_term(self):
        until=int(time.time())+3600
        actor=dict(self.actor,mode="monthly",expires_at=until)
        with self.assertRaises(ValueError):
            plan(actor["id"],actor,self.credits,20)
        _,data=plan(actor["id"],actor,dict(self.credits,unlimited_until=until),20)
        self.assertEqual(data["credit_wallets"]["unlimited_until"],until)
