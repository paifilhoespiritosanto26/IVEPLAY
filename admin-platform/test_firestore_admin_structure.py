"""Static admin structure regression checks; not browser tests."""
import re
import unittest
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from firestore_permissions import CHILD_ROLES, ROLES, FOUNDER

class AdminMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=[]
        self.elements={}
        self.nav=[]
        self.in_nav=False
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
            self.elements[a["id"]]=a
        if tag=="nav" and a.get("id")=="quickNav":
            self.in_nav=True
        if tag=="a" and self.in_nav:
            self.nav.append(a)
    def handle_endtag(self,tag):
        if tag=="nav":
            self.in_nav=False

class AdminStructureTests(unittest.TestCase):
    def setUp(self):
        static=Path(__file__).resolve().parent/"static"
        self.markup=AdminMarkup()
        self.markup.feed((static/"admin.html").read_text(encoding="utf-8"))
        self.js=(static/"admin-ui.js").read_text(encoding="utf-8")
    def test_unique_ids_and_primary_navigation(self):
        self.assertEqual([k for k,v in Counter(self.markup.ids).items() if v>1],[])
        targets=[a["href"] for a in self.markup.nav]
        self.assertEqual(len(targets),len(set(targets)))
        for target in targets:
            self.assertTrue(target.startswith("#"))
            self.assertIn(target[1:],self.markup.ids)
        # Wallet is now an approved independent navigation page for every role.
        self.assertIn("#walletSection",targets)
        wallet=next(a for a in self.markup.nav if a["href"]=="#walletSection")
        self.assertNotIn("data-roles",wallet)
        self.assertIn('walletSection:["walletSection"]',self.js)
        self.assertIn("Para conectar o Mercado Pago, é necessário um painel comercial vinculado.", self.js)
        self.assertIn("Conectar Mercado Pago", self.js)
        self.assertIn("connect.disabled=!info.available",self.js)
        self.assertIn("Desvincular conta",self.js)
        self.assertIn('if(role!=="super_admin"||!token)return;', self.js)
        self.assertIn('if(!active()||submitting||!check.checked||!password.value)return;', self.js)
        self.assertIn("submitting=true;send.disabled=close.disabled=true", self.js)
        self.assertNotIn("#panelSalesSection",targets)
        self.assertIn("#financeSection",targets)
        self.assertIn("#salesSection",targets)
        self.assertIn("#settingsSection",targets)
    def test_menu_roles_match_sections(self):
        sellers={r for r in ROLES if CHILD_ROLES[r]}
        for target,expected in (("resellers",sellers),("transfers",sellers),("panelCustomers",sellers)):
            nav=next(a for a in self.markup.nav if a["href"]=="#"+target)
            self.assertEqual(set(nav["data-roles"].split()),expected)
            self.assertEqual(set(self.markup.elements[target]["data-roles"].split()),expected)
        self.assertEqual(self.markup.elements["operationsSection"]["data-roles"],FOUNDER)
    def test_renewal_only_in_customer_card(self):
        self.assertNotIn("#subscriptions", [a["href"] for a in self.markup.nav])
        for ident in ("subscriptions","subscriptionForm","ultras"):
            self.assertNotIn(ident,self.markup.elements)
        self.assertIn('action("Renovar mensalidade"',self.js)
        self.assertIn('expected_expiry:p.expires_at',self.js)
    def test_creation_map_matches_server(self):
        match=re.search(r"const panelSaleRoles=\{([^}]+)\};",self.js)
        self.assertIsNotNone(match)
        mapping={k:set(re.findall(r'"([^"]+)"',v)) for k,v in re.findall(r"(\w+):\[([^\]]*)\]",match.group(1))}
        self.assertEqual(mapping,CHILD_ROLES)
    def test_unique_top_level_function_names(self):
        names=re.findall(r"^(?:async )?function (\w+)\(",self.js,re.M)
        self.assertEqual([k for k,v in Counter(names).items() if v>1],[])
    def test_literal_dom_references_exist(self):
        refs=set(re.findall(r'\$\("([^"]+)"\)',self.js))
        dynamic_ids = {"setupRecoveryEmail", "panelPixSales", "mobileNotificationSettings", "notificationBell", "panelCustomerInviteShortcut", "walletDestinations"}
        for ident in dynamic_ids:
            self.assertRegex(self.js, r'\.id\s*=\s*"' + re.escape(ident) + r'"')
            self.assertIn('$("' + ident + '")?.remove()', self.js)
        # The founder invitation controls are created and cleared as a group.
        invite_ids = {"founderInviteResult", "founderInviteButton"}
        for ident in invite_ids:
            self.assertRegex(self.js, r'\.id\s*=\s*"' + re.escape(ident) + r'"')
        self.assertIn('$("founderInvite").replaceChildren()', self.js)
        self.assertIn("box.append(element", self.js)
        dynamic_ids |= invite_ids
        self.assertFalse(dynamic_ids & set(self.markup.ids))
        self.assertEqual(refs-set(self.markup.ids)-dynamic_ids,set())

    def test_internal_help_message_structure(self):
        for ident in ("helpBubble", "helpWindow", "helpMessages", "helpForm",
                      "helpQuestion", "helpClose", "founderHelpOpen"):
            self.assertIn(ident, self.markup.ids)
        self.assertEqual(self.markup.elements["helpBubble"]["aria-controls"], "helpWindow")
        self.assertEqual(self.markup.elements["helpBubble"]["aria-expanded"], "false")
        self.assertIn("hidden", self.markup.elements["helpWindow"])
        self.assertEqual(self.markup.elements["helpMessages"]["role"], "log")
        self.assertEqual(self.markup.elements["foguetinhoSection"]["data-roles"], FOUNDER)
        self.assertNotIn("data-roles", self.markup.elements["helpBubble"])
        html=(Path(__file__).resolve().parent/"static"/"admin.html").read_text(encoding="utf-8")
        self.assertNotIn("chatgpt.com", html.lower())

    def test_help_session_lifecycle_wiring(self):
        # Static checks; actual interaction still requires browser testing.
        reset = re.search(r"function reset\(\)\{([^\n]*)", self.js)
        self.assertIsNotNone(reset)
        self.assertIn("closePanelHelp();", reset.group(1))
        self.assertIn("clearNotificationInbox();", reset.group(1))
        self.assertLess(reset.group(1).index("closePanelHelp();"), reset.group(1).index('token=""'))
        self.assertIn("role=out.role;generation++;closePanelHelp();", self.js)
        self.assertIn('$("helpMessages").replaceChildren()', self.js)
        self.assertIn('else closePanelHelp();', self.js)
        self.assertIn('foguetinhoContext=[];foguetinhoChatBusy=false;foguetinhoConsent=false;', self.js)
        self.assertIn('helpChatEpoch++;', self.js)
        self.assertIn('if(!token||!Object.hasOwn(titles,role)', self.js)
        self.assertIn('helpGuides.filter(g=>!g.roles||g.roles.includes(role))', self.js)

    def test_install_worker_scope_and_no_cache(self):
        root=Path(__file__).resolve().parent
        install=(root/"static"/"panel-install.js").read_text(encoding="utf-8")
        worker=(root/"static"/"panel-worker.js").read_text(encoding="utf-8")
        api=(root/"firestore_api_pilot.py").read_text(encoding="utf-8")
        self.assertIn('register("/static/panel-worker.js",{scope:"/admin"})',install)
        self.assertIn('response.headers["Service-Worker-Allowed"]="/admin"',api)
        self.assertNotIn("caches.",worker)
        self.assertIn("fetch(event.request)",worker)
