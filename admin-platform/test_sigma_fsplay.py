import unittest
from unittest.mock import patch
import sigma_fsplay as s

TRIAL = dict(id="demo", server_id="server", status="ACTIVE", is_trial="YES",
             is_mag="NO", credits=0, connections=1, duration=4, duration_in="HOURS")
MONTH = dict(TRIAL,id="month",is_trial="NO",credits=1,duration=30,duration_in="DAYS")


class PreviewTest(unittest.TestCase):
    def test_orders(self):
        with patch.object(s,"_get",side_effect=AssertionError):
            demo=s.preview(TRIAL,trial=True)
            self.assertEqual(demo.body,dict(server_id="server",package_id="demo",connections=1))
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
    def test_monthly_readiness_never_logs_balance(self):
        import sigma_panel as panel
        month = dict(MONTH,is_adult=False,duration=1,duration_in="months")
        for amount in (0, 7811):
            with patch("sigma_panel.snapshot",return_value=dict(status="connected", credits=amount)), \
                 patch("sigma_panel.catalog",return_value=[month]), \
                 self.assertLogs("sigma_panel",level="WARNING") as logs:
                panel.probe()
            self.assertIn("affordable="+str(amount>0),str(logs.output))
            self.assertNotIn("7811",str(logs.output))

    def test_packages(self):
        self.enterContext(patch("sigma_panel._trial_plans", None))
        import sigma_panel as panel
        for pkg in (MONTH,TRIAL):
            self.assertIsNone(panel.offer(dict(pkg,is_adult=True)))
            self.assertEqual(panel.offer(dict(pkg,is_adult=False))["credits"],pkg["credits"])
        with patch.object(panel.time,"sleep"), patch.object(panel,"package_page",side_effect=[([MONTH],2,{}),([TRIAL],2,{})]):
            self.assertEqual(panel.catalog(),[MONTH,TRIAL])

class SigmaOrderTest(unittest.TestCase):
    def setUp(self):
        from test_streaming_center import Memory
        import streaming_center
        import sigma_issue
        from sigma_panel import offer
        self.db=Memory({})
        self.db.transaction=lambda:self.db
        self.module=sigma_issue
        self.offer=offer
        self.pkg=dict(MONTH,is_adult=False)
        self.data=dict(id="a"*32,confirmed=True,paid=True,package="month",server="server",cost=1)
        self.orders=streaming_center.orders(self.db,"owner")
        self.ref=self.orders.document(self.data["id"])
        self.db.create(self.ref,dict(app="Pro",mac="test",state="pending",kind="monthly",cents=2500))

    def issue(self):
        with patch.object(self.module.firestore,"transactional",lambda f:f),patch.object(
                self.module,"require_drive_founder",return_value="owner"),patch.object(
                self.module.time,"sleep"):
            return self.module.issue(self.db,"session","owner",self.data,lambda:[self.pkg],self.offer)

    @patch("sigma_issue.create_customer")
    def test_paid(self,create):
        from datetime import datetime,timezone
        end=datetime.fromtimestamp(s.time.time()+2592000,timezone.utc)
        create.return_value=dict(id="demo",server_id="server",package_id="month",status="ACTIVE",
            connections=1,is_trial="NO",expires_at=end.isoformat(),m3u_url="https://example.test/get.php?username=demo&password=private")
        for bad in [dict(paid=False),dict(cost=0),dict(confirmed=False),dict(server="other")]:
            with patch.dict(self.data,bad):
                self.assertRaises(ValueError,self.issue)
        create.assert_not_called()
        self.assertEqual(self.issue()["status"],"issued")
        self.assertNotIn("private",str(self.db.rows))
        self.assertRaises(ValueError,self.issue)
        self.data["id"]="b"*32
        self.db.create(self.orders.document(self.data["id"]),dict(app="Pro",mac="test",state="pending",kind="monthly",cents=2500))
        self.assertRaises(ValueError,self.issue)
        create.assert_called_once()

    @patch("sigma_issue.create_customer",side_effect=s.SigmaError("network"))
    def test_timeout(self,create):
        self.assertEqual(self.issue()["status"],"review")
        self.assertRaises(ValueError,self.issue)
        create.assert_called_once()

    @patch("sigma_issue.create_customer",side_effect=s.SigmaError("refused",403))
    def test_refused(self,create):
        self.assertEqual(self.issue()["status"],"refused")
        self.assertFalse(self.ref.to_dict()["sigma_state"])

    @patch("sigma_fsplay.http.client.HTTPSConnection")
    def test_single_post(self,https):
        import json
        res=https.return_value.getresponse.return_value
        res.status=201
        res.read.return_value=b'{"data":{"id":"demo"}}'
        with patch.dict(s.os.environ,SIGMA_API_TOKEN="dummy"),patch.object(s,"_next",0):
            self.assertEqual(s.create_customer(TRIAL,True)["id"],"demo")
            req=https.return_value.request
            req.assert_called_once()
            self.assertEqual(req.call_args.args,("POST","/api/reseller-api/v1/customers"))
            self.assertEqual(json.loads(req.call_args.kwargs["body"]),
                             dict(server_id="server",package_id="demo",connections=1))

    @patch("sigma_issue.create_customer")
    def test_trial_and_incomplete_response(self,create):
        self.data.update(package="demo",paid=False,cost=0)
        self.pkg=dict(TRIAL,is_adult=False)
        self.ref.to_dict().update(kind="trial",cents=0)
        create.return_value={"password":"private"}
        self.assertEqual(self.issue()["status"],"review")
        create.assert_called_once_with(self.pkg,True)
        self.assertNotIn("private",str(self.db.rows))
        self.assertRaises(ValueError,self.issue)

    def test_no_anonymous_or_reseller_issue(self):
        from flask import Flask
        from sigma_panel import register,AuthError
        app=Flask(__name__)
        register(app,self.db)
        with app.test_request_context("/api/founder/sigma/issue", method="POST",json=self.data):
            self.assertRaises(AuthError,app.view_functions["sigma_issue"])
        with app.test_request_context("/api/founder/sigma/issue", method="POST",json=self.data,
                headers={"Authorization":"Bearer other"}),patch("sigma_panel.authorize_drive_session",
                side_effect=AuthError("denied")),patch("sigma_panel.catalog") as catalog:
            self.assertRaises(AuthError,app.view_functions["sigma_issue"])
            catalog.assert_not_called()

    @patch("sigma_issue.create_customer")
    def test_calendar_requires_new_terms(self,create):
        from datetime import datetime,timezone
        self.pkg.update(duration=1,duration_in="MONTHS")
        self.assertRaises(ValueError,self.issue)
        create.assert_not_called()
        self.ref.to_dict().update(kind="calendar")
        end=datetime.fromtimestamp(s.time.time()+28*86400,timezone.utc)
        create.return_value=dict(id="demo",server_id="server",package_id="month",status="ACTIVE",
            connections=1,is_trial="NO",expires_at=end.isoformat(),m3u_url="https://example.test/get.php?username=demo&password=private")
        self.assertEqual(self.issue()["expiry"],int(end.timestamp()))
        create.assert_called_once()

class SecureTrialResponse(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(s.os.environ,SIGMA_API_TOKEN="fixture"))
        self.enterContext(patch.object(s,"_next",0))
        self.conn=self.enterContext(patch.object(s.http.client,"HTTPSConnection")).return_value
        self.response=self.conn.getresponse.return_value
        self.response.getheaders.return_value=[]
        self.now=1800000000
        from datetime import datetime,timezone
        self.row=dict(id="fixture",server_id="server",package_id="demo",is_trial="YES",
                      connections="1",status="ACTIVE",is_mag="NO",package_is_adult=False,
                      expires_at=datetime.fromtimestamp(self.now+14400,timezone.utc).isoformat())
        self.link="https://example.test/get.php?username=fixture&password=private"
        self.choice=dict(id="demo",server_id="server",kind="trial")

    def test_direct_and_nested_response(self):
        import json,sigma_issue
        for status,data in ((201,dict(self.row,m3u_url=self.link)),(200,dict(customer=self.row,playlist=self.link))):
            self.response.status=status
            self.response.read.return_value=json.dumps(dict(data=data)).encode()
            customer=s.create_customer(TRIAL,True)
            self.assertEqual(customer.http_status,status)
            self.assertEqual(sigma_issue.delivery(customer,self.choice,self.now),
                             ("fixture",self.now+14400,self.link))
        self.assertEqual(self.conn.request.call_count,2)

    def test_malformed_or_ambiguous_customer_never_delivers(self):
        import sigma_issue
        for changed in (dict(id=None),dict(status="DISABLED"),dict(is_mag=True),dict(connections=True),
                        dict(is_trial="NO"),dict(package_is_adult=True),dict(password="other"),
                        dict(expires_at="2026-01-01 12:00:00"),dict(package_id="foreign"),
                        dict(server_id="foreign"),dict(m3u_url=self.link+"&password=another")):
            with self.assertRaises(sigma_issue.DeliveryError):
                sigma_issue.delivery({**self.row,"m3u_url":self.link,**changed},self.choice,self.now)
        with self.assertRaises(sigma_issue.DeliveryError):
            sigma_issue.delivery(dict(customer=dict(self.row,playlist=self.link),m3u_url=self.link+"x"),
                                 self.choice,self.now)

    def test_validation_error_carries_only_known_field(self):
        self.response.status=422
        self.response.read.return_value=b'{"errors":{"token":"private","trial_hours":["private"]}}'
        with self.assertRaises(s.SigmaError) as info:
            s.create_customer(TRIAL,True)
        self.assertEqual(info.exception.field,"trial_hours")
        self.assertNotIn("private",str(vars(info.exception)))
        self.conn.request.assert_called_once()

    def test_400_private_text_is_not_recorded(self):
        import json
        self.response.status=400
        for document, expected in [
                (dict(errors={"package_id":["private"]}), "package_id"),
                (dict(errors={"package_id":["private"]},data=dict(id="private")), None),
                (dict(errors={"package_id":["private"],"email":["private"]}), "email"),
                (dict(errors={"server_id":["private"]}), "server_id"),
                (dict(message="Duração inválida para private"), "hint_duration"),
                (dict(message="Limite diário de testes private"), "hint_trial_limit"),
                (dict(error="invalid_package private"), "hint_package"),
                (dict(message="private"), None), (["private"], None)]:
            s._next=0
            self.response.read.return_value=json.dumps(document).encode()
            with self.assertRaises(s.SigmaError) as info:
                s.create_customer(TRIAL,True)
            self.assertEqual(info.exception.status,400)
            self.assertEqual(info.exception.field,expected)
            self.assertNotIn("private",str(vars(info.exception)))
        self.assertEqual(self.conn.request.call_count,9)


class CalendarMonthTest(unittest.TestCase):
    def test_brazil_calendar_close_only_for_one_month(self):
        from datetime import datetime
        import sigma_issue
        for first, last in [("2024-12-28","2025-01-28"), ("2026-07-20","2026-08-20"),
                            ("2024-01-31","2024-02-29"), ("2025-01-31","2025-02-28")]:
            start = int(datetime.fromisoformat(first+"T16:40:26-03:00").timestamp())
            finish = last+"T23:59:59-03:00"
            end = int(datetime.fromisoformat(finish).timestamp())
            row = dict(id="fixture",server_id="server",package_id="month",is_trial="NO",
                       status="ACTIVE",connections=1,expires_at=finish,
                       m3u_url="https://example.test/get.php?username=test&password=fixture")
            choice = dict(id="month",server_id="server",kind="calendar")
            self.assertEqual(sigma_issue.delivery(row,choice,start)[1],end)
            self.assertRaises(sigma_issue.DeliveryError, sigma_issue.delivery,
                              row,dict(choice,kind="monthly"),start)
            self.assertRaises(sigma_issue.DeliveryError, sigma_issue.delivery,
                              dict(row,is_trial="YES"),dict(choice,kind="trial"),start)
            self.assertFalse(sigma_issue.calendar_expiry(start,start+32*86400))
            self.assertFalse(sigma_issue.calendar_expiry(start,start+26*86400))
            if end-start>31*86400:
                self.assertFalse(sigma_issue.calendar_expiry(start,end+1))
                self.assertFalse(sigma_issue.calendar_expiry(start,end-1))


class CustomerReadTest(unittest.TestCase):
    @patch("sigma_fsplay.http.client.HTTPSConnection")
    def test_read_only_exact_customer(self,https):
        with patch.dict(s.os.environ,SIGMA_API_TOKEN="offline"), patch.object(s,"_next",0):
            response = https.return_value.getresponse.return_value
            response.status=200
            response.read.return_value=b'{"data":{"customer":{"id":"sample_1"}}}'
            self.assertEqual(s.read_customer("sample_1"),{"id":"sample_1"})
            self.assertEqual(https.return_value.request.call_args.args,
                             ("GET","/api/reseller-api/v1/customers/sample_1"))
            self.assertRaises(ValueError,s.read_customer,"../other")
            https.return_value.request.assert_called_once()

    @patch("sigma_fsplay._send")
    def test_ambiguous_or_deleted_record_fails(self,send):
        for data in [dict(id="other"),dict(id="sample",deleted_at="yesterday")]:
            send.return_value=({"data":data},{})
            self.assertRaises(s.SigmaError,s.read_customer,"sample")
