"""In-memory order, webhook, replay and rollback tests. No provider or database I/O."""
import copy
import hmac
import unittest
from unittest.mock import patch
import mp_activation as service
import mp_orders as mp

NOW = 1800000000
IDENT = "a"*32
OID = "ORD"+"1"*26
PID = "PAY"+"2"*26
EMAIL = "test@example.org"


class Ref:
    def __init__(self, repo, name, key=None):
        self.repo, self.name, self.key = repo, name, key

    def document(self, key):
        return Ref(self.repo, self.name, key)

    def get(self, transaction):
        assert transaction is self.repo
        return self

    def to_dict(self):
        return copy.deepcopy(self.repo.db.get((self.name, self.key)))

    @property
    def exists(self):
        return self.to_dict() is not None


class Repo:
    def __init__(self):
        self.client = self
        self.db = {("installations", IDENT): dict(owner_id="founder", app="original",
                   mac="02:00:01:02:03:04", key_hash="b"*64, blocked=False)}
        self.db["accounts", "founder"] = dict(id="founder",role="super_admin",status="active")
        self.db["credit_wallets", "founder"] = dict(account_id="founder",balance=0)
        self.writing = False

    def _run(self, action):
        before = copy.deepcopy(self.db)
        try:
            return action(self)
        except Exception:
            self.db = before
            raise
        finally:
            self.writing = False

    def collection(self, name):
        return Ref(self, name)

    def create(self, ref, value):
        assert not ref.exists
        self.writing = True
        self.db[ref.name, ref.key] = copy.deepcopy(value)

    def set(self, ref, value):
        self.writing = True
        self.db[ref.name, ref.key] = copy.deepcopy(value)

    def update(self, ref, patch):
        self.writing = True
        self.db[ref.name, ref.key].update(patch)

    def delete(self, ref):
        self.writing = True
        del self.db[ref.name, ref.key]

    def _device(self, tx, ident, token):
        mp.require(token == "session")
        return self.db["installations", ident]

    def _seller(self, tx, row, now):
        return row["owner_id"]

    def _check_billing_owner(self, tx, seller):
        mp.require(seller == "founder")


class Activation(unittest.TestCase):
    def setUp(self):
        self.repo = Repo()
        self.keys = []
        self.remote = {}

    @property
    def device(self):
        return self.repo.db["installations", IDENT]

    def api(self, path, payload=None, key=None):
        self.assertFalse(self.repo.writing)
        if path == "/users/me":
            return dict(id=123, site_id="MLB", tags=[], status={"site_status":"active"})
        if payload:
            self.keys.append(key)
            self.remote = dict(payload, id=OID, status="created", user_id="123", currency="BRL",
                               total_paid_amount="0.00", checkout_url=mp.checkout_link(OID))
        else:
            self.assertEqual(path, "/v1/orders/"+OID)
        return self.remote.copy()

    def begin(self, months=3):
        return service.begin(self.repo, IDENT, "session", months, EMAIL, "123", NOW, self.api)

    def pay(self):
        total = self.remote["total_amount"]
        self.payment = dict(id=PID, amount=total, paid_amount=total, status="processed", status_detail="accredited")
        self.remote.update(status="processed", status_detail="accredited", total_paid_amount=total,
                           transactions={"payments":[self.payment]})

    def verify(self):
        return service.reconcile(self.repo, OID, "123", NOW, self.api)

    def test_plans_and_replay(self):
        for app in mp.APPS:
            for months, days in [(3,90),(6,180),(12,365)]:
                with self.subTest(app=app, months=months):
                    self.setUp()
                    self.device.update(app=app)
                    self.assertEqual(self.begin(months), self.begin(months))
                    self.assertEqual(len(self.keys), 1)
                    self.assertEqual(self.verify(), "pending")
                    self.assertNotIn("license_kind", self.device)
                    self.pay()
                    self.assertEqual(self.verify(), "fulfilled")
                    after = copy.deepcopy(self.repo.db)
                    self.assertEqual(self.verify(), "fulfilled")
                    self.assertEqual(self.repo.db, after)
                    self.assertEqual(self.device["expires_at"], NOW+days*86400)
                    self.assertEqual(after["mp_mac_receipts", PID]["gross_cents"], mp.PLANS[months])

    def test_return_after_webhook(self):
        self.begin()
        self.pay()
        self.verify()
        result = service.portal(self.repo,IDENT,"session","123",NOW,self.api)
        self.assertEqual(result["status"],"fulfilled")
        self.assertRaises(mp.Unavailable,self.begin)
        self.assertEqual(len(self.keys),1)

    def test_renewal(self):
        self.device.update(license_kind="paid", expires_at=NOW+600)
        self.begin()
        self.pay()
        self.verify()
        self.assertEqual(self.device["expires_at"], NOW+600+90*86400)

    def test_changed_binding(self):
        for change in [dict(blocked=True),dict(mac="02:00:01:02:03:05"),dict(owner_id="other"),
                       dict(retired=True),dict(key_hash="c"*64),dict(app="pro"),dict(recovery_pending=True)]:
            self.setUp()
            self.begin()
            self.pay()
            self.device.update(change)
            self.assertRaises(mp.Unavailable,self.verify)
            self.assertNotIn(("mp_mac_receipts",PID),self.repo.db)

    def test_mismatches(self):
        for change in [dict(user_id="321"),dict(external_reference="other"),dict(id="ORD"+"2"*26),
                       dict(total_paid_amount="4.99"),dict(total_amount="5.000000000000000000001"),
                       dict(live_mode=False),dict(chargebacks=[1]),dict(currency="USD"),dict(refunds=[1])]:
            self.setUp()
            self.begin()
            self.pay()
            self.remote.update(change)
            self.assertRaises(mp.Unavailable,self.verify)
            self.assertNotIn("expires_at",self.device)

    def test_payment_must_match(self):
        self.begin()
        for change in [dict(id="PAYTST"+"1"*26),dict(paid_amount="4"),dict(refunded_amount="1"),
                       dict(status="pending"),dict(status_detail="rejected")]:
            self.pay()
            self.payment.update(change)
            self.assertRaises(mp.Unavailable,self.verify)
        self.pay()
        self.remote["transactions"]["payments"].append(self.payment)
        self.assertRaises(mp.Unavailable,self.verify)

    def test_pilot_mac(self):
        with patch.dict("os.environ", {"IVEPLAY_MP_PILOT_MAC":"02:00:01:02:03:05"}):
            self.assertRaises(mp.Unavailable,self.begin)
            self.assertFalse(self.keys)

    def test_founder_only(self):
        self.device.update(owner_id="reseller")
        self.assertRaises(mp.Unavailable,self.begin)
        self.assertFalse(self.keys)

    def test_duplicate_receipt_rolls_back(self):
        self.begin()
        self.pay()
        self.repo.db["mp_mac_receipts",PID] = {"order_id":"different"}
        self.assertRaises(AssertionError,self.verify)
        self.assertNotIn("expires_at",self.device)

    def test_resume(self):
        self.begin()
        self.assertRaises(mp.Unavailable,self.begin,6)
        self.assertEqual(service.portal(self.repo,IDENT,"session","123",NOW,self.api)["checkout_url"],mp.checkout_link(OID))
        self.remote.update(status="expired")
        self.assertEqual(self.verify(),"closed")
        self.assertNotIn(("mp_mac_pending",IDENT),self.repo.db)

    def test_retry_after_timeout(self):
        def lost(*args):
            result=self.api(*args)
            if len(args)>1:
                raise TimeoutError()
            return result
        self.assertRaises(TimeoutError,service.begin,self.repo,IDENT,"session",3,EMAIL,"123",NOW,lost)
        self.begin()
        self.assertEqual(self.keys[0], self.keys[1])

    def test_signed_webhook(self):
        from flask import Flask,request
        from mp_order_notice import receive
        self.begin()
        secret="local-only-test-secret"
        env=dict(MP_PRODUCTION_WEBHOOK_SECRET=secret,MP_PRODUCTION_SELLER_ID="123",IVEPLAY_MP_FOUNDER_CHECKOUT="yes")
        sig=hmac.digest(secret.encode(),f"id:{OID.lower()};request-id:req;ts:{NOW};".encode(),"sha256").hex()
        reconcile=service.reconcile
        with Flask(__name__).test_request_context("/?data.id="+OID,method="POST",
            headers={"x-request-id":"req","x-signature":f"ts={NOW},v1="+sig},
            json=dict(action="order.processed",type="order",user_id=123,data=dict(id=OID),live_mode=True)), \
            patch.object(service,"reconcile",side_effect=lambda *a,**kw:reconcile(*a,**kw,call=self.api)):
            self.assertEqual(receive(self.repo,request,env,NOW)[1],503)
            self.assertNotIn("expires_at",self.device)
            self.pay()
            for _ in range(2):
                self.assertEqual(receive(self.repo,request,env,NOW)[1],200)
            self.assertEqual(self.device["expires_at"],NOW+90*86400)

    def test_financial_replay_and_refund(self):
        self.begin()
        self.pay()
        self.payment["reference"]={"id":"777"}
        def provider(path):
            if path=="/v1/payments/777":
                return dict(id=777, collector_id=123, live_mode=True, status="approved",
                            status_detail="accredited", external_reference=self.remote["external_reference"],
                            currency_id="BRL", transaction_amount=5, transaction_amount_refunded=0,
                            transaction_details={"net_received_amount":"4.88"})
            return self.api(path)
        for _ in range(2):
            self.assertEqual(service.reconcile(self.repo,OID,"123",NOW,provider),"fulfilled")
        receipt=self.repo.db["mp_mac_receipts",PID]
        self.assertEqual((receipt["net_cents"],receipt["deductions_cents"]),(488,12))
        self.remote.update(status="refunded")
        self.assertEqual(service.reconcile(self.repo,OID,"123",NOW,provider),"review")
        self.assertEqual(receipt["settlement"],"review")
        self.assertEqual(self.device["expires_at"],NOW+90*86400)
