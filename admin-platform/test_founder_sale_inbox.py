"""Offline route tests. No credentials, Firestore, payment or delivery calls."""
import ast
import os
from pathlib import Path
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch
import founder_sale_inbox as sales

FID = "a" * 64
ROOT = dict(status="active", role="super_admin", parent_id=None)
NOTICE = dict(created_at=200, category="sales", notice_kind="sales",
              environment="production", fulfillment_id=FID, body="sensitive")
SALE = dict(seller_id="merchant", event_id=FID)


class DB:
    def __init__(self, data, path=""):
        self.data, self.path = data, path
        self.id = path.split("/")[-1]
        self.exists = path in data

    def collection(self, key):
        return DB(self.data, self.path + "/" + key)

    document = collection

    def get(self, **kw):
        return self

    def to_dict(self):
        return self.data.get(self.path)

    def order_by(self, *args, **kw):
        return self

    def limit(self, n):
        return self

    def stream(self, **kw):
        return [DB(self.data, path) for path in self.data if path.rpartition("/")[0] == self.path]

    def get_all(self, refs, **kw):
        return refs + refs

    def transaction(self):
        return self

    def set(self, ref, data):
        self.data[ref.path] = data

    def update(self, ref, data):
        self.data[ref.path].update(data)


class TestFounderInbox(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, IVEPLAY_FOUNDER_SALE_INBOX="yes",
                         IVEPLAY_INBOX_PANEL_FOUNDER_ID="panel",
                         IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID="merchant")
        env.start()
        self.addCleanup(env.stop)
        self.actor = ("panel", ROOT.copy())
        self.notice = "/notification_inboxes/merchant/items/" + FID
        self.remote = DB({self.notice: NOTICE.copy(), "/accounts/merchant": ROOT.copy(),
                          "/activation_sales/" + FID: SALE.copy()})
        self.local = DB({"/notification_inboxes/panel/items/local": dict(created_at=1)})
        self.req = Obj(headers={"Authorization": "Bearer mock"},
                       get_json=lambda **kw: {"ids": self.ids})
        modules = patch.dict("sys.modules", {
            "google.cloud": Obj(firestore=Obj(transactional=lambda f: f,
                                              Query=Obj(DESCENDING="DESCENDING"))),
            "firestore_auth": Obj(session_actor=lambda *a: self.actor, AuthError=PermissionError)})
        modules.start()
        self.addCleanup(modules.stop)
        recent = patch.object(sales, "recent", side_effect=lambda s: sales.sale_items(self.remote, s))
        self.lookup = recent.start()
        self.addCleanup(recent.stop)
        # Exercise the actual nested endpoints independently of unrelated panel services.
        source = Path(__file__).with_name("firestore_panel_homologation.py")
        tree = ast.parse(source.read_text(encoding="utf8"))
        scope = dict(client=self.local, request=self.req, sales=sales,
                     jsonify=lambda **kw: Obj(headers={}, **kw))
        for fn in ast.walk(tree):
            if isinstance(fn, ast.FunctionDef) and fn.name in ("notification_inbox","notification_read"):
                fn.decorator_list = []
                exec(compile(ast.Module([fn], []), str(source), "exec"), scope)
        self.get, self.post = scope["notification_inbox"], scope["notification_read"]

    def test_prior_sale_once_and_mark_read(self):
        result = self.get()
        self.assertEqual(result.unread_recent, 2)
        self.assertEqual(len(result.items), 2)
        self.assertNotIn("sensitive", str(result.items))
        self.assertNotIn(FID, str(result.items))
        self.ids = [r["id"] for r in result.items]
        self.assertEqual(self.ids[1], "local")
        self.assertEqual(self.post().updated, 2)
        self.post()
        self.assertEqual(self.get().unread_recent, 0)
        self.assertEqual(self.remote.data[self.notice], NOTICE)
        self.assertEqual(len(self.local.data), 2)

    def test_unauthorized(self):
        for self.actor in [("other", ROOT), ("panel", dict(ROOT, role="master")),
                           ("panel", dict(ROOT, source="hosted_panel_sandbox_login"))]:
            self.get()
            self.ids = ["sale_" + FID]
            self.assertEqual(self.post()[1], 400)
        self.lookup.assert_not_called()

    def test_wrong_seller(self):
        self.remote.data["/activation_sales/" + FID]["seller_id"] = "other"
        self.assertEqual(self.get().unread_recent, 1)

    def test_sandbox(self):
        self.remote.data[self.notice]["environment"] = "sandbox"
        self.assertEqual(self.get().unread_recent, 1)

    def test_inactive(self):
        self.remote.data["/accounts/merchant"]["status"] = "blocked"
        self.assertEqual(self.get().unread_recent, 1)

    def test_disabled(self):
        del os.environ["IVEPLAY_FOUNDER_SALE_INBOX"]
        self.assertEqual(self.get().unread_recent, 1)
        self.lookup.assert_not_called()

    def test_unavailable(self):
        self.lookup.side_effect = TimeoutError
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.get().unread_recent, 1)
        self.ids = ["sale_" + FID]
        self.assertEqual(self.post()[1], 503)

    def test_forged(self):
        self.ids = ["local", "sale_" + FID]
        self.assertEqual(self.post()[1], 400)
        self.assertEqual(self.get().unread_recent, 2)

    def test_limit(self):
        for i in range(55):
            self.local.data["/notification_inboxes/panel/items/" + str(i)] = dict(created_at=i)
        self.assertEqual(self.get().unread_recent, 50)

    def test_missing_binding(self):
        del os.environ["IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID"]
        self.get()
        self.lookup.assert_not_called()

    def test_no_sale(self):
        del self.remote.data["/activation_sales/" + FID]
        self.assertEqual(self.get().unread_recent, 1)

    def test_read_status_preserved(self):
        self.remote.data[self.notice]["read"] = True
        self.assertEqual(self.get().unread_recent, 1)
        self.assertTrue(self.get().items[0]["read"])

    def test_private_only_read_does_not_need_remote(self):
        self.ids = ["local"]
        self.assertEqual(self.post().updated, 1)
        self.lookup.assert_not_called()
