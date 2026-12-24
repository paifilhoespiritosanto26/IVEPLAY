"""Read-only Mercado Pago deployment check. Never creates orders or changes routing."""
import json
import os
import re
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class RejectRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch_profile(token):
    request = Request("https://api.mercadopago.com/users/me", method="GET",
                      headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
    opener = build_opener(ProxyHandler({}), RejectRedirect())
    with opener.open(request, timeout=6) as response:
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            return None
        return json.loads(response.read(131072))


def check(env, read=fetch_profile):
    token = env.get("MP_PRODUCTION_ACCESS_TOKEN", "")
    expected = env.get("MP_PRODUCTION_SELLER_ID", "")
    if not token or token.startswith("TEST-") or any(c.isspace() for c in token):
        return "invalid_configuration"
    if not re.fullmatch(r"[1-9][0-9]{0,19}", expected):
        return "seller_id_required"
    try:
        profile = read(token)
        if not isinstance(profile, dict) or not isinstance(profile.get("tags"), list):
            return "invalid_profile"
        if "test_user" in profile["tags"] or profile.get("site_id") != "MLB":
            return "ineligible_profile"
        if str(profile.get("id")) != expected:
            return "seller_mismatch"
        return "account_matched"
    except HTTPError as error:
        return "access_denied" if error.code in (401, 403) else "unavailable"
    except Exception:
        return "unavailable"


if __name__ == "__main__":
    status = check(os.environ)
    print("IVEPLAY MP account check", status)
    raise SystemExit(0 if status == "account_matched" else 1)
