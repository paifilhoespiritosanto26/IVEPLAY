"""No live Asaas, credentials, or Firestore. Simulate the HTTP handler end to end."""
import json
import os
import sys
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
from cryptography.fernet import Fernet
import founder_pix_once as pix


class Doc:
    def __init__(self):
        self.data=None

    def get(self, **kw):
        return self

    def to_dict(self):
        return self.data

    def create(self, row):
        if self.data is not None:
            raise ValueError("exists")
        self.data=row.copy()

    def update(self, row):
        self.data.update(row)

    def set(self, row):
        self.data=row.copy()


class Wallet(unittest.TestCase):
    def setUp(self):
        self.data={}
        self.sent=[]
        self.balance=10
        self.fee=0
        self.name="Test Owner"
        self.active=True
        self.token="test-session"
        self.status="PENDING"
        self.request=NS(content_length=100,headers={"Origin":"https://iveplay-painel-homologacao.onrender.com"})
        db=NS(collection=lambda name:NS(document=lambda key:self.doc(name,key)),
              transaction=lambda:NS(set=lambda doc,row:doc.set(row)),close=lambda:None)
        auth=NS(ref=lambda db,name,key:self.doc(name,key),session_actor=lambda *args:("admin",{"password_hash":"sample"}),
                digest=lambda s:s,require_password=lambda *args:None)
        modules={"flask":NS(request=self.request,jsonify=lambda obj:NS(headers={},data=obj)),
                 "werkzeug.security":NS(check_password_hash=lambda h,p:p=="sample"),
                 "google.cloud":NS(firestore=NS(transactional=lambda f:f)),
                 "firestore_auth":auth,
                 "founder_sale_inbox":NS(binding=lambda *a:"seller" if self.active else None,pinned=lambda *a:True),
                 "seller_destinations":NS(validate=lambda *a:None),
                 "commercial_resellers":NS(owner_valid=lambda *a:True),
                 "mac_commercial_client":NS(create_commercial_client=lambda:db),
                 "mac_commercial_preflight":NS(verify_commercial_configuration=lambda *a:None),
                 "mac_commercial_pix_transport":NS(_key=lambda write:"test",_request=self.provider)}
        def bind(fn):
            self.endpoint=fn
            return fn
        with patch.dict(sys.modules,modules):
            pix.register(NS(post=lambda path:bind),db)
        key=Fernet.generate_key()
        env=patch.dict(os.environ,{"IVEPLAY_PAYOUT_DESTINATION_V1":key.decode()})
        env.start()
        self.addCleanup(env.stop)
        data=dict(seller="seller",method="pix",destination=dict(type="random",key="example-key"))
        self.saved=self.doc("seller_payout_destinations","seller")
        self.saved.set(dict(seller_id="seller",pix=Fernet(key).encrypt(json.dumps(data).encode()).decode()))

    def doc(self,name,key):
        return self.data.setdefault((name,key),Doc())

    def provider(self,url,key,payload=None):
        if url.endswith("finance/balance"):
            return dict(balance=self.balance)
        if url.endswith("myAccount/fees/"):
            return dict(transfer=dict(pix=dict(feeValue=self.fee)))
        if "addressKeys/external?" in url:
            return dict(name=self.name,cpfCnpj="masked-document")
        if payload:
            self.assertEqual(url,pix.BASE+"transfers")
            self.sent.append(payload)
            if self.status=="timeout":
                raise TimeoutError
        return dict(id="transfer-123",value=pix.Decimal(str(self.sent[0]["value"])),netValue=pix.Decimal(str(self.sent[0]["value"])),transferFee=0,status=self.status,
                    externalReference=self.sent[0]["externalReference"],operationType="PIX")

    def call(self,action="review",**fields):
        if action=="review": fields.setdefault("amount",500)
        self.request.headers["Authorization"]="Bearer "+self.token
        self.request.get_json=lambda **kw:dict(action=action,**fields)
        return self.endpoint().data

    def quote(self):
        response=self.call()
        self.assertEqual(response["state"],"REVIEW")
        self.assertFalse(self.sent)
        return dict(ticket=response["ticket"],amount=500,max_fee=response["fee"],password="sample")

    def test_once_and_status(self):
        data=self.quote()
        self.assertEqual(self.call("confirm",**data)["state"],"PENDING")
        self.status="DONE"
        self.assertEqual(self.call("status")["state"],"DONE")
        self.assertEqual(self.call("confirm",**data)["state"],"DONE")
        self.assertEqual(len(self.sent),1)
        self.assertEqual(self.sent[0]["value"],5)

    def test_timeout(self):
        data=self.quote()
        self.status="timeout"
        self.assertEqual(self.call("confirm",**data)["state"],"UNCERTAIN")
        self.assertEqual(self.call("confirm",**data)["state"],"RESERVED")
        self.assertEqual(len(self.sent),1)

    def test_invalid(self):
        data=self.quote()
        for changes in [dict(amount=501),dict(password="wrong"),dict(max_fee=2),dict(ticket="a"*48)]:
            self.assertEqual(self.call("confirm",**{**data,**changes})["state"],"BLOCKED")
        self.token="other"
        self.assertEqual(self.call("confirm",**data)["state"],"BLOCKED")
        self.assertFalse(self.sent)

    def test_destination_change(self):
        data=self.quote()
        self.name="Other"
        self.assertEqual(self.call("confirm",**data)["state"],"BLOCKED")
        self.assertFalse(self.sent)

    def test_fee_change(self):
        data=self.quote()
        self.fee=1
        self.assertEqual(self.call("confirm",**data)["state"],"BLOCKED")
        self.assertFalse(self.sent)

    def test_not_founder(self):
        self.active=False
        self.assertEqual(self.call()["state"],"BLOCKED")
        self.assertFalse(self.sent)

    def test_insufficient(self):
        self.balance=4
        self.assertEqual(self.call()["reason"],"insufficient")
        self.assertFalse(self.sent)

    def test_custom_amount(self):
        self.balance=20
        review=self.call(amount=1342)
        self.assertEqual(review["amount"],1342)
        data=dict(ticket=review["ticket"],amount=1342,max_fee=0,password="sample")
        self.assertEqual(self.call("confirm",**{**data,"amount":1343})["state"],"BLOCKED")
        self.assertFalse(self.sent)
        self.assertEqual(self.call("confirm",**data)["state"],"PENDING")
        self.assertEqual(self.sent[0]["value"],13.42)
        self.status="DONE"
        self.assertEqual(self.call(amount=900)["amount"],1342)
        self.assertEqual(len(self.sent),1)

    def test_invalid_amounts(self):
        for value in (0,-1,True,1.5,"500",None,10**12):
            self.assertEqual(self.call(amount=value)["state"],"BLOCKED")
        self.assertFalse(self.sent)

    def test_custom_margin(self):
        self.fee=1
        self.assertEqual(self.call(amount=999)["reason"],"margin")
        self.assertEqual(self.call(amount=1001)["reason"],"insufficient")
        self.assertFalse(self.sent)
