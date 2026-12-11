"""Activation checkout must be present, safe and explicitly non-payment in staging."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "admin-platform/static/activation-checkout.html"
JS = ROOT / "admin-platform/static/activation-checkout.js"
SURFACE = ROOT / "admin-platform/firestore_device_surface.py"

class CheckoutStaticContractTests(unittest.TestCase):
    def test_checkout_assets_exist(self):
        self.assertTrue(HTML.is_file())
        self.assertTrue(JS.is_file())
        self.assertGreater(HTML.stat().st_size, 200)
        self.assertGreater(JS.stat().st_size, 200)

    def test_checkout_html_has_plan_prices_and_script(self):
        page = HTML.read_text(encoding="utf-8")
        for marker in ('src="/activation-checkout.js"', 'value="3"', 'value="6"',
                       'value="12"', 'R$ 5,00', 'R$ 10,00', 'R$ 20,00'):
            with self.subTest(marker=marker):
                self.assertIn(marker, page)

    def test_checkout_does_not_claim_real_pix(self):
        page = HTML.read_text(encoding="utf-8")
        self.assertIn('PIX — indisponível', page)
        self.assertIn('Nenhuma cobrança foi emitida', page)
        self.assertIn('button disabled', page)

    def test_backend_serves_checkout_and_script(self):
        source = SURFACE.read_text(encoding="utf-8")
        self.assertIn('@app.get("/activation-checkout")', source)
        self.assertIn('@app.get("/activation-checkout.js")', source)
        self.assertIn('"activation-checkout.html"', source)
        self.assertIn('"activation-checkout.js"', source)

if __name__ == "__main__":
    unittest.main()
