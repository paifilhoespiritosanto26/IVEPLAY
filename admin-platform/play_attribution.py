"""Play attribution pilot. No HTTP mount, payment API or live license writes.

Only trusted server code supplies product inventory, package IDs, verified
purchase data and merchant mappings. Referrer strings are untrusted hints.
"""
from dataclasses import dataclass
import re
from urllib.parse import urlencode, parse_qsl

APPS = ("original", "pro", "premium", "ultra_hd")


def require(ok):
    if not ok:
        raise ValueError("Attribution or purchase requires verification")


def play_link(app, packages, code):
    require(app in APPS and re.fullmatch(r"IVE-[0-9A-F]{16}", code))
    package = packages[app]
    require(re.fullmatch(r"[a-zA-Z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+",package))
    require(list(packages.values()).count(package)==1)
    referrer=urlencode({"ive_app":app,"ive_ref":code})
    return "https://play.google.com/store/apps/details?"+urlencode({"id":package,"referrer":referrer})


def referral(app, raw, direct_code):
    # Never treat missing data, unsupported Play services or a broken link
    # as an organic install. Allow recovery by entering the seller code.
    require(app in APPS and type(raw) is str and 0<len(raw)<=1024)
    pairs=parse_qsl(raw,keep_blank_values=True,strict_parsing=True,max_num_fields=16,errors="strict")
    fields=dict(pairs)
    require(len(fields)==len(pairs))
    if fields=={"utm_source":"google-play","utm_medium":"organic"}:
        code=direct_code
    else:
        require(set(fields)=={"ive_app","ive_ref"} and fields["ive_app"]==app)
        code=fields["ive_ref"]
    require(type(code) is str and re.fullmatch(r"IVE-[0-9A-F]{16}",code))
    return code


def register_in_demo(db, app, device_key, hint, raw, direct_code):
    from firestore_devices import register
    import os
    require(db.project.startswith("demo-") and os.getenv("FIRESTORE_EMULATOR_HOST"))
    code=referral(app,raw,direct_code)
    # Existing key returns its original MAC. Never reassign an installation.
    return register(db,app,device_key,referral_code=code,registration_hint=hint)


@dataclass(frozen=True)
class Order:
    id: str
    installation: str
    app: str
    package: str
    mac: str
    seller: str
    merchant: str
    provider: str
    product: str
    cents: int


@dataclass(frozen=True)
class VerifiedPurchase:
    # Construct ONLY from the provider's authenticated server lookup.
    payment: str
    order: str
    provider: str
    merchant: str
    package: str
    product: str
    currency: str
    cents: int
    status: str


def merchant_lookup(founder, verified_accounts):
    """Build from server-verified, active seller connections, never a request."""
    accounts=dict(verified_accounts)
    require(founder and accounts.get(founder))
    def lookup(seller):
        merchant=accounts.get(seller)
        require(merchant and list(accounts.values()).count(merchant)==1)
        return merchant
    return lookup


def check_installation(row, app, account_for):
    require(app in APPS and row["app"]==app and row.get("owner_id") and row.get("referral_code"))
    require(not any(row.get(k) for k in ("retired","archived_at","blocked","recovery_pending")))
    require(row.get("license_kind")!="founder_permanent")
    # This lookup must reject disabled sellers, shared credentials, or
    # missing payout onboarding. No default founder merchant.
    merchant=account_for(row["owner_id"])
    require(type(merchant) is str and merchant.strip())
    return merchant


def new_order(row, packages, provider, product, cents, account_for):
    import secrets
    require(type(cents) is int and cents>0 and provider and product)
    merchant=check_installation(row,row["app"],account_for)
    return Order(secrets.token_hex(16),row["id"],row["app"],packages[row["app"]],
                 row["mac"],row["owner_id"],merchant,provider,product,cents)


def verify_and_apply(order, purchase, row, account_for, commit_once):
    require(isinstance(purchase,VerifiedPurchase) and purchase.payment)
    require(purchase.status=="PAID" and purchase.currency=="BRL" and type(purchase.cents) is int)
    require((purchase.order,purchase.provider,purchase.merchant,purchase.package,purchase.product,purchase.cents)
            ==(order.id,order.provider,order.merchant,order.package,order.product,order.cents))
    require((row["id"],row["mac"],row["owner_id"])==(order.installation,order.mac,order.seller))
    require(check_installation(row,order.app,account_for)==order.merchant)
    # Caller must atomically recheck the binding, consume the unique order
    # and payment, and apply the existing plan/credit rules exactly once.
    return commit_once(order,(purchase.provider,purchase.payment))
