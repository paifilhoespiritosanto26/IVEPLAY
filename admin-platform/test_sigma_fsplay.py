import unittest
from unittest.mock import patch
import sigma_fsplay as s

TRIAL = dict(id="demo", server_id="server", status="ACTIVE", is_trial="YES",
             is_mag="NO", credits=0, connections=1)
MONTH = dict(TRIAL,id="month",is_trial="NO",credits=1,duration=30,duration_in="DAYS")


class PreviewTest(unittest.TestCase):
    def test_orders(self):
        with patch.object(s,"_get",side_effect=AssertionError):
            demo=s.preview(TRIAL,trial=True)
            self.assertEqual(demo.body,dict(server_id="server",package_id="demo",connections=1,trial_hours=4))
            paid=s.preview(MONTH,trial=False)
            self.assertTrue(paid.requires_payment)
            self.assertNotIn("trial_hours",paid.body)
            renewal=s.preview(MONTH,trial=False,customer=dict(id="abc",server_id="server",connections=1))
            self.assertEqual(renewal.path,"/customers/abc/renew")
            self.assertEqual(renewal.body,dict(package_id="month",connections=1))
            self.assertTrue(renewal.requires_payment)

    def test_block(self):
        for changes in [dict(credits=1),dict(credits=None),dict(is_trial="NO"),
                        dict(status="INACTIVE"),dict(connections=2),dict(is_mag="YES")]:
            with self.assertRaises(ValueError):
                s.preview(dict(TRIAL,**changes),trial=True)
        with self.assertRaises(ValueError):
            s.preview(dict(MONTH,duration=31),trial=False)
        for server,ident in [("other","abc"),("server","../me")]:
            with self.assertRaises(ValueError):
                s.preview(MONTH,trial=False,customer=dict(id=ident,server_id=server,connections=1))

    def setUp(self):
        self.env=patch.dict(s.os.environ,SIGMA_API_TOKEN="dummy")
        self.env.start()
        self.addCleanup(self.env.stop)
        s._next=0
        self.addCleanup(setattr,s,"_next",0)

    @patch("sigma_fsplay.http.client.HTTPSConnection")
    def test_reads(self,https):
        conn=https.return_value
        res=conn.getresponse.return_value
        res.status=200
        res.read.return_value=b'{"data":{"creditsBalance":42,"username":"private"}}'
        self.assertEqual(s.balance(),(42,{}))
        self.assertEqual(conn.request.call_args.args,("GET","/api/reseller-api/v1/me"))
        s._next=0
        res.read.return_value=b'{"data":[],"meta":{"current_page":1,"last_page":1}}'
        self.assertEqual(s.package_page(),([],1,{}))
        with self.assertRaises(ValueError):
            s._get("/customers")

    @patch("sigma_fsplay.http.client.HTTPSConnection")
    def test_no_replay(self,https):
        conn=https.return_value
        res=conn.getresponse.return_value
        for code in (302,401,402,403,429):
            s._next=0
            res.status=code
            res.getheaders.return_value=[("Retry-After","70")]
            with self.assertRaises(s.SigmaError) as err:
                s.balance()
            self.assertEqual(err.exception.status,code)
        with self.assertRaises(s.SigmaError):
            s.balance()
        self.assertEqual(conn.request.call_count,5)
        self.assertGreater(s._next-s.time.monotonic(),65)


class FounderBalanceTest(unittest.TestCase):
    def setUp(self):
        import sigma_panel as panel
        from unittest.mock import Mock
        from firestore_panel_homologation import create_panel_homologation_app
        self.panel=panel
        panel._cached=None
        self.addCleanup(setattr,panel,"_cached",None)
        with patch.dict(s.os.environ,{"IVEPLAY_PRIVATE_PANEL_PREVIEW":"yes"},clear=True), patch("firestore_panel_homologation.verify_private_database"):
            self.http=create_panel_homologation_app(Mock()).test_client()
        self.path="/api/founder/sigma/balance"
        self.headers={"Authorization":"Bearer "+"x"*43}

    @patch("sigma_panel.balance",return_value=(100,{"test":"private"}))
    @patch("sigma_panel.authorize_drive_session")
    def test_authorized_read_and_cache(self,auth,read):
        self.assertEqual(self.http.get(self.path).status_code,403)
        self.assertNotEqual(self.http.post(self.path,headers=self.headers).status_code,200)
        read.assert_not_called()
        res=self.http.get(self.path,headers=self.headers)
        self.assertEqual(res.json["credits"],100)
        self.assertEqual(set(res.json),{"credits","status","checked_at"})
        self.assertIn("no-store",res.headers["Cache-Control"])
        self.http.get(self.path,headers=self.headers)
        read.assert_called_once()
        auth.side_effect=self.panel.AuthError("denied")
        self.assertEqual(self.http.get(self.path,headers=self.headers).status_code,403)

    @patch("sigma_panel.balance",side_effect=s.SigmaError("secret",403))
    def test_redaction(self,read):
        with self.assertLogs("sigma_panel",level="WARNING") as logs:
            self.panel.probe()
        self.assertNotIn("secret",str(logs.output))
        self.assertEqual(self.panel.snapshot(),{"status":"access"})
        read.assert_called_once()

class CatalogTest(unittest.TestCase):
    def test_packages(self):
        import sigma_panel as panel
        for pkg in (MONTH,TRIAL):
            self.assertIsNone(panel.offer(dict(pkg,is_adult=True)))
            self.assertEqual(panel.offer(dict(pkg,is_adult=False))["credits"],pkg["credits"])
        with patch.object(panel.time,"sleep"), patch.object(panel,"package_page",side_effect=[([MONTH],2,{}),([TRIAL],2,{})]):
            self.assertEqual(panel.catalog(),[MONTH,TRIAL])
