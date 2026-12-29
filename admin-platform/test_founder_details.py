import unittest
from founder_details import snapshot, display
from founder_android import append


class Details(unittest.TestCase):
    def setUp(self):
        self.at = 1800000000
        self.row = dict(app="Ultra HD", mac="02:AB:CD:EF:12:34", name="secret", token="secret")

    def test_license(self):
        data = snapshot(self.row,self.at,self.at+86400,500)
        event = display("license_pix",data)
        self.assertEqual(event["title"],"IVEPLAY ULTRA HD • MAC …12:34")
        self.assertIn("Pix confirmado • R$ 5,00",event["body"])
        self.assertIn("15/01/2027 05:00",event["body"])
        self.assertIn("16/01/2027 05:00",event["body"])
        self.assertNotIn("Pix",display("license_paid",data)["payment"])
        self.assertNotIn("Lista",event["delivery"])

    def test_stream(self):
        data = snapshot(dict(self.row,paid=True,cents=2500),self.at,self.at+86400)
        event = display("stream_month_ready",data)
        self.assertIn("25,00",event["payment"])
        self.assertIn("disponível",event["delivery"])
        self.assertNotIn("Licença",str(event))
        self.assertIn("análise",display("stream_review",data)["delivery"])
        self.assertIn("não confirmado",display("stream_request",data)["payment"])
        for kind in ("player_registered","stream_trial_ready"):
            self.assertEqual(display(kind,data)["payment"],"Teste grátis")

    def test_privacy_and_legacy(self):
        data = snapshot(self.row,self.at)
        data.update(self.row, app="original")
        item = append({}, "player_registered", self.at, data)[0]
        for value in ("secret",self.row["mac"]):
            self.assertNotIn(value,str(item))
            self.assertNotIn(value,str(display(item["kind"],data)))
        self.assertEqual(display("test",data),{})
        self.assertEqual(display("license_paid",None),{})
        for key in ("app","suffix","at"):
            self.assertEqual(display("license_pix",dict(data,**{key:"secret"})),{})
        self.assertNotIn("details",append({},"test",self.at)[0])

    def test_android_141_format_and_size(self):
        import json
        import re
        from founder_details import APPS, STATUS, phone_event
        pattern = re.compile(r"(Original|Pro|Premium|Ultra HD) · MAC final [0-9A-F]{2}:[0-9A-F]{2} · [0-9]{2}:[0-9]{2}\n[A-Za-zÀ-ÿ0-9$ .,/:]+")
        for app in APPS:
            for kind in STATUS:
                info = snapshot(dict(self.row,app=app,paid=True),self.at,self.at+86400,9999999)
                row = dict(id="a"*32,kind=kind,details=info)
                item = phone_event(row,True)
                self.assertTrue(pattern.fullmatch(item["detail"]),item)
                self.assertLessEqual(len(item["detail"]),190)
                self.assertLess(len(json.dumps(dict(events=[item]*96))),64000)
                self.assertEqual(set(phone_event(row,False)),{"kind","id"})
