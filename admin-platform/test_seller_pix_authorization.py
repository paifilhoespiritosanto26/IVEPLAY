"""Offline fixtures. No bank credentials, API calls or transfers."""
from dataclasses import replace
import json
from threading import Lock
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from seller_pix_authorization import Owner, Intent, authorize


class Verify(TestCase):
    def setUp(self):
        self.owner=Owner("A","seller-account","00000000000","founder",b"x"*32,True)
        self.row=Intent("A","seller-account","transfer-001","reference",1234,0,1234,
                        "00000001","0001","0002","3",100,250,"AWAITING_AUTH")
        self.bank=dict(cpfCnpj=self.owner.document,bank={"ispb":"00000001"},
                       agency="0001",account="0002",accountDigit="3")
        self.tx=dict(id=self.row.transfer_id,object="transfer",type="BANK_ACCOUNT",
                     status="PENDING",operationType="PIX",value=12.34,netValue=12.34,
                     transferFee=0,bankAccount=self.bank)
        self.lock=Lock()
        self.count=0

    def decide(self,account,tid,check):
        with self.lock:
            if not check(self.row):
                return False
            if self.row.state=="AWAITING_AUTH":
                self.row=replace(self.row,state="AUTHORIZED")
                self.count+=1
            return True

    def call(self,owner=None,token=None,now=105,raw=None,**fields):
        data=json.dumps(dict(type="TRANSFER",transfer={**self.tx,**fields})).encode()
        return authorize(owner or self.owner,token or self.owner.token,raw or data,now,self.decide)["status"]

    def test_repeated(self):
        with ThreadPoolExecutor(5) as pool:
            self.assertEqual(list(pool.map(lambda _:self.call(),range(10))),["APPROVED"]*10)
        self.assertEqual(self.count,1)
        self.assertEqual(self.call(value=13),"REFUSED")

    def test_other_owner(self):
        for changes in [dict(account="founder"),dict(account="other"),dict(seller="B"),
                        dict(active=False),dict(document="11111111111")]:
            self.assertEqual(self.call(owner=replace(self.owner,**changes)),"REFUSED")
        self.assertEqual(self.count,0)

    def test_bank(self):
        for changes in [dict(account="1002"),dict(agency="0123"),dict(accountDigit="5"),
                        dict(bank={"ispb":"12345678"}),dict(cpfCnpj=None)]:
            self.assertEqual(self.call(bankAccount={**self.bank,**changes}),"REFUSED")

    def test_invalid(self):
        for changes in [dict(token=b"y"*32),dict(now=250),dict(value=12.345),
                        dict(value=True),dict(transferFee=1),dict(netValue=11),
                        dict(externalReference="another"),dict(operationType="TED"),
                        dict(status="DONE"),dict(id="transfer-002"),dict(raw=b"bad"),
                        dict(raw=b'{"type":"BILL","type":"TRANSFER"}')]:
            self.assertEqual(self.call(**changes),"REFUSED")
        self.assertEqual(self.count,0)

    def test_missing_cancelled_and_offline(self):
        self.row=replace(self.row,state="CANCELLED")
        self.assertEqual(self.call(),"REFUSED")
        self.row=None
        self.assertEqual(self.call(),"REFUSED")
        self.decide=lambda *args:1/0
        self.assertEqual(self.call(),"REFUSED")

    def test_http_adapter(self):
        import sys
        from types import SimpleNamespace as NS
        from unittest.mock import patch
        from seller_pix_authorization import register
        routes={}
        app=NS(post=lambda path:lambda fn:routes.setdefault(path,fn))
        raw=json.dumps({"type":"TRANSFER","transfer":self.tx}).encode()
        request=NS(is_json=True,content_length=len(raw),query_string=b"",headers={},
                   get_data=lambda cache:raw)
        module=NS(request=request,jsonify=lambda obj:NS(data=obj,headers={}))
        with patch.dict(sys.modules,flask=module):
            register(app,lambda:self.owner,self.decide,lambda:105)
        check=routes["/asaas/authorize-pix"]
        self.assertEqual(check().data["status"],"REFUSED")
        request.headers["asaas-access-token"]=self.owner.token.decode()
        request.content_length=50000
        self.assertEqual(check().data["status"],"REFUSED")
        request.content_length=len(raw)
        self.assertEqual(check().data["status"],"APPROVED")
        self.assertEqual(self.count,1)
