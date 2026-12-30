"""Commercial MAC credit holds and debits. All reads/writes use the caller's transaction."""
import hashlib
from firestore_permissions import ROLES, has_intrinsic_unlimited_credits
from mp_orders import require


def wallet(repo, tx, owner, now):
    account = repo.client.collection("accounts").document(owner).get(transaction=tx).to_dict() or {}
    ref = repo.client.collection("credit_wallets").document(owner)
    credits = ref.get(transaction=tx).to_dict() or {}
    balance, holds = credits.get("balance"), credits.get("mp_reserved", 0)
    until = credits.get("unlimited_until")
    role = account.get("role")
    require(account.get("id") == owner and account.get("status") == "active" and role in ROLES
            and credits.get("account_id") == owner and type(balance) is int
            and type(holds) is int and 0 <= holds <= balance
            and (until is None or type(until) is int and until >= 0))
    expiry = account.get("expires_at")
    require(expiry is None or type(expiry) is int and expiry > now)
    unlimited = has_intrinsic_unlimited_credits(role,account)
    if not unlimited:
        if account.get("mode") == "monthly":
            require(until == expiry and until is not None and until > now)
            unlimited = True
        else:
            require(account.get("mode") == "credits" and not until)
    return ref, balance, holds, 0 if unlimited else 1


def hold(repo, tx, binding, now):
    ref, balance, holds, cost = wallet(repo, tx, binding["seller_id"], now)
    if cost:
        require(balance > holds)
        tx.update(ref, {"mp_reserved": holds + 1})
    return cost


def release(repo, tx, row):
    if row.get("held_credits") == 1:
        owner = row["binding"]["seller_id"]
        ref = repo.client.collection("credit_wallets").document(owner)
        data = ref.get(transaction=tx).to_dict() or {}
        held = data.get("mp_reserved")
        require(data.get("account_id") == owner and type(held) is int and held > 0)
        tx.update(ref, {"mp_reserved": held - 1})


def commit(repo, tx, row, payment, now, expiry, days, cents):
    owner = row["binding"]["seller_id"]
    ref, balance, holds, cost = wallet(repo, tx, owner, now)
    held = row.get("held_credits", 0)
    require(type(held) is int and held in (0, 1) and holds >= held)
    require(balance - holds + held >= cost)
    event_id = hashlib.sha256(("mp-mac:" + payment).encode()).hexdigest()
    if held or cost:
        tx.update(ref, {"balance": balance - cost, "mp_reserved": holds - held})
    tx.create(repo.client.collection("credit_events").document(event_id), dict(
        action="activation", actor_id=owner, source_id=owner, provider="mercadopago",
        installation_id=row["binding"]["installation_id"], payment_id=payment,
        order_id=row["oid"], quantity=cost, balance_before=balance, balance_after=balance-cost,
        unlimited=not cost, created_at=now, expires_at=expiry, sale_cents=cents,
        plan_months=row["months"], duration_days=days))
    return {"credits_debited": cost, "credit_event_id": event_id}
