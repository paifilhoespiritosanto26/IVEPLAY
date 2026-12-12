"""Read-only checks for the connected PRO build. Never register or create orders."""
import json
from urllib.request import HTTPRedirectHandler, build_opener

HOST = "https://iveplay-painel-homologacao.onrender.com"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def check(opener):
    for path, types in (
        ("/api/device/portal-config", {"application/json"}),
        ("/activation-preview", {"text/html"}),
        ("/activation-checkout", {"text/html"}),
        ("/activation-checkout.js", {"application/javascript", "text/javascript"}),
    ):
        with opener.open(HOST + path, timeout=20) as response:
            if response.status != 200 or response.headers.get_content_type() not in types:
                raise RuntimeError("Invalid response for " + path)
            body = response.read(16384)
            if not body.strip():
                raise RuntimeError("Empty response for " + path)
            if path == "/api/device/portal-config":
                config = json.loads(body)
                if (config.get("portal_url") != HOST + "/activation-preview"
                        or config.get("registration_only_enabled") is not True
                        or config.get("app_check_registration_required") is not True
                        or config.get("customer_recovery_enabled") is not False):
                    raise RuntimeError("Same-host registration and App Check required")


if __name__ == "__main__":
    check(build_opener(NoRedirect()))
