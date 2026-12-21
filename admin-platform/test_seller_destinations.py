import hashlib
import os
import unittest
from unittest.mock import patch
from seller_destinations import validate
from founder_email_recovery import valid, ready

class PayoutTests(unittest.TestCase):
    def test_pix(self):
        validate("pix",{"type":"email","key":"conta@example.com"})
        validate("pix",{"type":"phone","key":"+5511999999999"})

    def test_reject_injection(self):
        for row in [{"type":"cpf","key":"12345678901","seller_id":"other"},
                    {"type":"phone","key":"123"},{"type":"email","key":"a@x"},
                    {"type":"cpf","key":"bad"},{"type":"x","key":"y"}]:
            with self.assertRaises(ValueError):
                validate("pix",row)

    def test_bank(self):
        bank=dict(holder="Conta Teste",document="12345678909",bank="001",agency="0123",
                  number="000123",digit="X",type="checking")
        validate("bank",bank)
        for invalid in [dict(document="00000000000"),dict(digit="123"),dict(number="-5"),dict(bank="1"),dict(type="fake")]:
            with self.assertRaises(ValueError):
                validate("bank",{**bank,**invalid})

    def test_mail_closed(self):
        with patch.dict(os.environ,{},clear=True):
            self.assertFalse(ready())

    def test_token_scope(self):
        digest=lambda s:hashlib.sha256(s.encode()).hexdigest()
        code="a"*24
        user=dict(email="test@example.com",session_epoch=4)
        ticket=dict(purpose="reset",expires=1000,epoch=4,address=digest(user["email"]),proof=digest(code))
        self.assertTrue(valid(ticket,user,"reset",code,900,digest))
        for changes in [dict(epoch=5),dict(address=""),dict(purpose="verify"),dict(expires=900),dict(proof="")]:
            self.assertFalse(valid({**ticket,**changes},user,"reset",code,900,digest))
