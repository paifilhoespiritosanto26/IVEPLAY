"""Offline Checkout Pro Orders preview. Never send this draft to a payment API."""
import os

PLANS = {3: 500, 6: 1000, 12: 2000}
APPS = {"original": "ORIGINAL", "pro": "PRO", "premium": "PREMIUM", "ultra_hd": "ULTRA HD"}


def enabled():
    return os.environ.get("IVEPLAY_MP_MAC_PREVIEW") == "yes"


def estimate_pix(net):
    """Reference rate only. Round provider fee to the nearest cent, half up."""
    gross = (net * 10000 + 4950) // 9901
    fee = (gross * 99 + 5000) // 10000
    if gross - fee != net:
        raise ValueError("Invalid fee estimate")
    return {"total_cents": gross, "fee_cents": fee}


def build_draft(app, months):
    if not isinstance(app, str) or app not in APPS or type(months) is not int or months not in PLANS:
        raise ValueError("Invalid preview")
    amount = f"{PLANS[months] // 100}.00"
    return {
        "type": "online", "processing_mode": "manual", "total_amount": amount,
        "items": [{"title": f"IVEPLAY {APPS[app]} TESTE - {months} meses",
                   "quantity": 1, "unit_price": amount}],
    }


def preview(repo, ident, key, months, now):
    from mac_license_transition_preflight import MacTransitionError
    if not enabled() or type(months) is not int or months not in PLANS:
        raise MacTransitionError("Preview unavailable")

    def read(tx):
        device = repo._device(tx, ident, key)
        repo._seller(tx, device, now)
        app = device.get("app")
        if not isinstance(app, str) or app not in APPS:
            raise MacTransitionError("Unknown app")
        item = build_draft(app, months)["items"][0]
        return dict(app=app, provider="mercadopago", mode="preview", title=item["title"],
                    plan_months=months, amount_cents=PLANS[months], currency="BRL",
                    pix_estimates={str(m): estimate_pix(c) for m, c in PLANS.items()},
                    access_granted=False, charge_created=False)

    return repo._run(read)
