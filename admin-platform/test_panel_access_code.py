import unittest
from unittest.mock import patch, Mock
import panel_access_code as codes
import firestore_auth as auth
from werkzeug.security import generate_password_hash, check_password_hash


class Recovery(unittest.TestCase):
    def setUp(self):
        self.child = dict(parent_id="owner", role="chef_master", username="test", status="active", session_epoch=1)
        self.owner = dict(role="super_admin",password_hash=generate_password_hash("dummy",method="pbkdf2:sha256:1000"))
        self.db = Mock()
        self.tx = Mock()
        self.rows = {("usernames",auth.username_key("test")):dict(account_id="customer")}
        def ref(db, collection, key):
            doc = Mock()
            doc.key = (collection,key)
            doc.get.return_value.to_dict.return_value = self.rows.get(doc.key)
            return doc
        self.tx.set.side_effect = lambda doc,row:self.rows.update({doc.key:row})
        self.tx.delete.side_effect = lambda doc:self.rows.pop(doc.key)
        for name, args in [("ref",dict(side_effect=ref)),("session_actor",dict(return_value=("owner",self.owner))),
                            ("account_chain",dict(return_value={"customer":self.child,"owner":self.owner}))]:
            mock = patch.object(auth,name,**args)
            mock.start()
            self.addCleanup(mock.stop)

    def issue(self,pw="dummy"):
        return codes.issue(self.db,self.tx,"session","customer",pw,100)["code"]

    def redeem(self,code,now=101):
        return codes.consume(self.db,self.tx,"test",code,"example password only",now)

    def test_numeric_code_and_lockout(self):
        with patch.object(codes.recovery.secrets,"randbelow",return_value=37):
            code=self.issue()
        self.assertEqual(code,"000037")
        for _ in range(5):
            with self.assertRaises(auth.AuthError):
                self.redeem("123456")
            doc,changes=self.tx.update.call_args.args
            self.rows[doc.key].update(changes)
        with self.assertRaises(auth.AuthError):
            self.redeem(code)

    def test_once(self):
        code = self.issue()
        self.assertNotIn(code,str(self.rows))
        self.assertTrue(self.redeem(code)["ok"])
        update = self.tx.update.call_args.args[1]
        self.assertEqual(update["session_epoch"],2)
        self.assertTrue(check_password_hash(update["password_hash"],"example password only"))
        with self.assertRaises(auth.AuthError):
            self.redeem(code)

    def test_expired_replaced_revoked(self):
        old = self.issue()
        new = self.issue()
        for code,now in [(old,101),(new,1000),("x"*24,102)]:
            with self.assertRaises(auth.AuthError):
                self.redeem(code,now)
        self.child["session_epoch"] += 1
        with self.assertRaises(auth.AuthError):
            self.redeem(new)
        self.assertTrue(all("errors" in call.args[1] for call in self.tx.update.call_args_list))

    def test_permissions(self):
        with self.assertRaises(auth.AuthError):
            self.issue("incorrect")
        for key,value in [("parent_id","another"),("email_verified",False),("status","blocked"),("role","super_admin")]:
            with patch.dict(self.child,{key:value}), self.assertRaises(auth.AuthError):
                self.issue()
        self.tx.set.assert_not_called()

