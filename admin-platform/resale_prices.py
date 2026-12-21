"""Fixed monthly tariffs and per-credit quotes in centavos, independent of payments."""
MONTHLY = {"chef_master": 15000, "ultra_master": 10000, "master_revenda": 5000}


def credit_terms(role, quantity, unit=None):
    if role not in ("super_admin", "chef_master", "ultra_master"):
        raise ValueError("Invalid seller")
    if type(quantity) is not int or not 1 <= quantity <= 1_000_000:
        raise ValueError("Invalid quantity")
    founder = role == "super_admin"
    minimum = 200 if founder else 250
    if unit is None:
        unit = minimum
    if type(unit) is not int or not minimum <= unit <= 100_000_000 or (founder and unit != 200):
        raise ValueError("Invalid credit price")
    return {"unit_price_cents": unit, "total_price_cents": unit * quantity}


def validate_offer(seller, role, mode, days, price):
    if role not in MONTHLY or type(price) is not int:
        raise ValueError("Invalid offer")
    if mode == "monthly":
        if days != 30 or price != MONTHLY[role]:
            raise ValueError("Invalid monthly price or duration")
    elif mode == "credits" and days is None:
        credit_terms(seller, 1, price)
    else:
        raise ValueError("Invalid plan")
