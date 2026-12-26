from html.parser import HTMLParser
from pathlib import Path
import subprocess
import unittest
from urllib.parse import urlparse, parse_qs

STATIC = Path(__file__).parent / "static"


class SupportLink(HTMLParser):
    def handle_starttag(self, tag, attrs):
        if tag == "a" and dict(attrs).get("id") == "support-whatsapp":
            self.attrs = dict(attrs)


class SupportTests(unittest.TestCase):
    def test_public_links_are_fixed_and_exclude_customer_data(self):
        for filename, topic in (("commercial-activation.html", "a ativação por MAC"),
                                ("streaming.html", "a lista de streaming")):
            with self.subTest(page=filename):
                page = SupportLink()
                page.feed((STATIC/filename).read_text(encoding="utf-8"))
                self.assertEqual(page.attrs["referrerpolicy"], "no-referrer")
                url = urlparse(page.attrs["href"])
                self.assertEqual((url.scheme, url.netloc, url.path, url.fragment),
                                 ("https", "wa.me", "/5527981023984", ""))
                self.assertEqual(parse_qs(url.query),
                                 {"text": [f"Olá! Preciso de ajuda com {topic} do IVEPLAY."]})

    def test_recipient_or_chooser(self):
        script = (STATIC/"admin-ui.js").read_text(encoding="utf-8")
        helpers = script[script.index("function whatsappNumber("):script.index("async function copy(")]
        subprocess.run(["node","-e",helpers+r"""
const assert = require('node:assert/strict');
function element(){return {style:{}};}
Object.defineProperty(globalThis,"navigator",{value:{userAgent:"Android; wv)"}});
assert.equal(whatsappNumber("(27) 98102-3984"),"5527981023984");
assert.equal(whatsappNumber("+55 27 98102-3984"),"5527981023984");
assert.equal(whatsappNumber("5527981023984"),"5527981023984");
assert.equal(whatsappNumber("+1 202 555 0100"),"12025550100");
assert.equal(whatsappNumber("01234"),"");
assert.equal(whatsappNumber("27981023984?text=outro"),"");
const invite = "https://local.test/streaming#pedido=" + "a".repeat(43);
const link = whatsappSaleLink(invite,"Olá!");
const url = new URL(link.href);
assert.equal(url.origin+url.pathname,"https://wa.me/");
assert.equal(link.target,"_self");
assert.equal(url.searchParams.get("text"),"Olá! "+invite);
const support = whatsappSaleLink("","Olá!","27981023984");
assert.equal(support.href,"https://wa.me/5527981023984?text=Ol%C3%A1!");
"""],check=True)
