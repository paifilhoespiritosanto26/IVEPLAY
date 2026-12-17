import unittest
from unittest.mock import Mock,patch
from commercial_browser_handoff import CommercialBrowserRepository,token_hash
from mac_license_transition_preflight import MacTransitionError

class BrowserHandoffTests(unittest.TestCase):
    def setUp(self):
        self.db=Mock()
        self.tx=Mock()
        self.repo=CommercialBrowserRepository(self.db,clock=lambda:1000)
        self.repo._run=lambda fn:fn(self.tx)
        self.repo._seller=Mock()
        self.ident="a"*32
        self.ticket="b"*43
        self.session="c"*43
        self.row=dict(key_hash="d"*64,owner_id="seller",blocked=False,app="pro",mac="02:B5:7D:03:F8:0D",license_kind="trial")
        self.proof=dict(installation_id=self.ident,seller_id="seller",key_hash="d"*64,expires_at=1100)
        self.docs={}
        for col,key,row in (
            ("installations",self.ident,self.row),
            ("commercial_mac_ticket_pending",self.ident,{"ticket_hash":token_hash(self.ticket)}),
            ("commercial_mac_tickets",token_hash(self.ticket),self.proof),
            ("commercial_mac_session_pending",self.ident,{"session_hash":token_hash(self.session)}),
            ("commercial_mac_sessions",token_hash(self.session),dict(self.proof)),
        ):
            doc=Mock()
            doc.get.return_value.to_dict.return_value=row
            self.docs[col,key]=doc
        def lookup(client,col,key):
            if (col,key) not in self.docs:
                self.docs[col,key]=Mock()
                self.docs[col,key].get.return_value.to_dict.return_value=None
            return self.docs[col,key]
        for p in (patch("commercial_browser_handoff.ref",lookup),
                  patch("commercial_browser_handoff.authenticated_device",return_value=(Mock(),self.row))):
            p.start()
            self.addCleanup(p.stop)

    def test_ticket_issued_without_plain_device_key(self):
        with patch("commercial_browser_handoff.secrets.token_urlsafe",return_value="e"*43):
            result=self.repo.issue_ticket(self.ident,"f"*64)
        self.assertEqual(result["ticket"],"e"*43)
        self.assertNotIn("f"*64,str(self.tx.create.call_args))
        self.assertEqual(self.tx.create.call_args.args[1]["expires_at"],1300)

    def test_blocked_device_never_issues(self):
        self.row["blocked"]=True
        with self.assertRaises(MacTransitionError):
            self.repo.issue_ticket(self.ident,"f"*64)
        self.tx.create.assert_not_called()

    def test_redeem_consumes_ticket_and_returns_session(self):
        with patch("commercial_browser_handoff.secrets.token_urlsafe",return_value="e"*43):
            result=self.repo.redeem_ticket(self.ticket)
        self.assertEqual(result,dict(installation_id=self.ident,mac="02:B5:7D:03:F8:0D",checkout_token="e"*43,expires_at=2800))
        self.tx.delete.assert_any_call(self.docs["commercial_mac_tickets",token_hash(self.ticket)])
        self.tx.delete.assert_any_call(self.docs["commercial_mac_ticket_pending",self.ident])
        self.assertNotIn("e"*43,str(self.tx.create.call_args.args[1]))

    def test_premium_ticket_displays_same_authenticated_mac(self):
        self.row["app"]="premium"
        self.row["mac"]="02:B5:7D:03:F8:0D"
        with patch("commercial_browser_handoff.secrets.token_urlsafe",return_value="e"*43):
            result=self.repo.redeem_ticket(self.ticket)
        self.assertEqual(result["mac"],self.row["mac"])
        self.assertEqual(result["installation_id"],self.ident)
        self.assertNotIn("device_key",result)

    def test_ticket_rejects_missing_or_malformed_mac_without_session(self):
        for mac in (None,"", "02:B5:7D:03:F8:0D:11", "invalid"):
            self.row["mac"]=mac
            self.tx.create.reset_mock()
            with self.assertRaises(MacTransitionError):
                self.repo.redeem_ticket(self.ticket)
            self.tx.create.assert_not_called()
        self.row["mac"]="02:B5:7D:03:F8:0D"

    def test_expired_ticket_refused(self):
        self.proof["expires_at"]=1000
        with self.assertRaises(MacTransitionError):
            self.repo.redeem_ticket(self.ticket)
        self.tx.create.assert_not_called()

    def test_superseded_ticket_refused(self):
        self.docs["commercial_mac_ticket_pending",self.ident].get.return_value.to_dict.return_value={}
        with self.assertRaises(MacTransitionError):
            self.repo.redeem_ticket(self.ticket)
        self.tx.create.assert_not_called()

    def test_session_authenticates_device(self):
        self.assertEqual(self.repo._device(self.tx,self.ident,self.session),self.row)

    def test_changed_seller_or_key_revokes_session(self):
        for field,value in (("owner_id","other"),("key_hash","e"*64)):
            old=self.row[field]
            self.row[field]=value
            with self.assertRaises(MacTransitionError):
                self.repo._device(self.tx,self.ident,self.session)
            self.row[field]=old

    def test_expired_or_wrong_session_refused(self):
        self.docs["commercial_mac_sessions",token_hash(self.session)].get.return_value.to_dict.return_value["expires_at"]=1000
        for token in (self.session,"f"*64):
            with self.assertRaises(MacTransitionError):
                self.repo._device(self.tx,self.ident,token)
