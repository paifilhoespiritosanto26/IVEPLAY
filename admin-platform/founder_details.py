"""Sanitized snapshots for the authenticated inbox and founder's paired phone."""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Sao_Paulo")
APPS = {"original":"ORIGINAL", "pro":"PRO", "premium":"PREMIUM", "ultra_hd":"ULTRA HD"}
STATUS = {"license_pix":"Licença ativa", "license_paid":"Licença ativa",
          "player_registered":"Teste do app iniciado", "stream_request":"Pedido pendente",
          "stream_paid":"Lista mensal em preparação",
          "stream_trial_ready":"Lista de teste disponível no app",
          "stream_month_ready":"Lista mensal disponível no app",
          "stream_review":"Entrega em análise"}


def snapshot(row, at, expiry=None, cents=None):
    mac = row.get("mac")
    app = row.get("app")
    if not isinstance(app,str) or not isinstance(mac,str):
        return {}
    app = app.lower().replace(" ", "_")
    mac = mac.strip().upper().replace("-",":")
    if app not in APPS or not re.fullmatch(r"(?:[A-F0-9]{2}:){5}[A-F0-9]{2}",mac):
        return {}
    return clean(dict(app=app, suffix=mac[-5:], at=at, expires_at=expiry,
                      cents=row.get("cents") if cents is None else cents,
                      trial=row.get("kind")=="trial", paid=row.get("paid") is True))


def clean(data):
    if not isinstance(data,dict):
        return {}
    app, suffix, at = (data.get(k) for k in ("app","suffix","at"))
    if (not isinstance(app,str) or app not in APPS or not isinstance(suffix,str)
            or not re.fullmatch("[A-F0-9]{2}:[A-F0-9]{2}",suffix)
            or type(at) is not int or not 0 < at < 4102444800):
        return {}
    result = dict(app=app, suffix=suffix, at=at, trial=data.get("trial") is True,
                  paid=data.get("paid") is True)
    for key, limit in (("expires_at",4102444800), ("cents",10000000)):
        value = data.get(key)
        if type(value) is int and 0 < value < limit:
            result[key] = value
    return result


def display(kind, data):
    d = clean(data)
    if not d or kind not in STATUS:
        return {}
    def stamp(value):
        return datetime.fromtimestamp(value, ZONE).strftime("%d/%m/%Y %H:%M")
    expires = stamp(d["expires_at"]) if "expires_at" in d else "a definir"
    if kind == "stream_paid":
        if not d["paid"] or d["trial"]:
            return {}
        payment = "Pix de streaming confirmado"
    elif kind in ("license_pix","license_paid"):
        payment = "Pix confirmado" if kind=="license_pix" else "Pagamento confirmado"
    elif kind in ("player_registered","stream_trial_ready") or (
            kind in ("stream_request","stream_review") and d["trial"]):
        payment = "Teste grátis"
    elif kind=="stream_month_ready" or (kind=="stream_review" and d["paid"]):
        payment = "Pagamento confirmado"
    else:
        payment = "Pagamento não confirmado"
    if "cents" in d and payment in ("Pix confirmado","Pagamento confirmado","Pix de streaming confirmado"):
        payment += " • R$ %d,%02d" % divmod(d["cents"],100)
    title = f"IVEPLAY {APPS[d['app']]} • MAC …{d['suffix']}"
    body = f"{STATUS[kind]} • {stamp(d['at'])} (Brasília) • {payment} • Vencimento {expires}"
    return dict(title=title, body=body, at=d["at"], app=APPS[d["app"]], mac_suffix=d["suffix"],
                payment=payment, expires_at=d.get("expires_at"), delivery=STATUS[kind])


def phone_event(event, detailed):
    """The 1.4.1 client accepts one restricted two-line description."""
    kind = event["kind"]
    # Chef 1.4.1 has a fixed list of titles. Use "Pix recebido" only
    # on the wire, after filtering by the actual sales subscription.
    result = dict(id=event["id"], kind="pix" if kind=="stream_paid" else kind)
    if detailed:
        view = display(kind, event.get("details"))
        if view:
            label = {"ORIGINAL":"Original", "PRO":"Pro", "PREMIUM":"Premium",
                     "ULTRA HD":"Ultra HD"}[view["app"]]
            clock = datetime.fromtimestamp(view["at"], ZONE).strftime("%H:%M")
            payment = view["payment"].replace(" • ", " ")
            expiry = (datetime.fromtimestamp(view["expires_at"], ZONE).strftime("%d/%m/%Y %H:%M")
                      if view["expires_at"] else "a definir")
            result["detail"] = (f"{label} · MAC final {view['mac_suffix']} · {clock}\n"
                                f"{payment}. {view['delivery']}. Vencimento {expiry}.")
    return result
