import unittest
from unittest.mock import Mock, patch
import streaming_center as s
import test_mp_activation as fixture


class Memory:
    def __init__(self, rows, path=()):
        self.rows, self.path = rows, path

    def collection(self, name):
        return Memory(self.rows, self.path+(name,))

    document = collection

    def get(self, transaction):
        return self

    def to_dict(self):
        return self.rows.get(self.path)

    def create(self, doc, data):
        assert doc.path not in self.rows
        self.rows[doc.path] = data

    def delete(self, doc):
        del self.rows[doc.path]

    def update(self, doc, data):
        self.rows[doc.path].update(data)


class Streaming(unittest.TestCase):
    def setUp(self):
        self.db = Memory({})
        self.code = self.manage("invite")["code"]
        self.data = dict(code=self.code, name="Maria", mac="02:00:00:00:12:ab",
                         app="Premium", kind="monthly")

    def manage(self, action, owner="a", **data):
        return s.manage(self.db, self.db, owner, dict(action=action, **data), 1000)

    @patch("streaming_center.auth.account_chain")
    def test_scope_replay_and_delivery(self, check):
        key = "a"*32
        self.assertEqual(s.submit(self.db,self.db,self.data,1020,key),"a")
        check.assert_called_once_with(self.db,self.db,"a",1020)
        self.assertRaises(ValueError,s.submit,self.db,self.db,self.data,1021,key)
        self.assertEqual(len(self.db.rows),2)
        self.assertRaises(ValueError,self.manage,"cancelled","b",id=key)
        self.assertRaises(ValueError,self.manage,"done",id=key,expiry=2222,delivered=True)
        self.manage("done",id=key,expiry=2222,paid=True,delivered=True)
        self.assertRaises(ValueError,self.manage,"cancelled",id=key)

    def test_invalid_requests(self):
        for extra in (dict(mac="bad"),dict(kind="unknown"),dict(owner="x"),dict(password="x")):
            self.assertRaises(ValueError,s.submit,self.db,self.db,{**self.data,**extra},1001,"a")
        self.assertRaises(ValueError,s.submit,self.db,self.db,self.data,99000,"a")

    @patch("mp_sale_notice.deliver",side_effect=RuntimeError)
    def test_new_payment_only_and_push_failure_isolated(self, deliver):
        f=fixture.Activation()
        f.setUp()
        f.begin()
        f.verify()
        deliver.assert_not_called()
        f.pay()
        self.assertEqual(f.verify(),"fulfilled")
        self.assertEqual(f.verify(),"fulfilled")
        deliver.assert_called_once()
