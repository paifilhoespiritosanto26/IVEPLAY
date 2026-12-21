"""Reverse only available units of a direct seller's own credit transfers."""
import re
import time

from firestore_permissions import can_create_panel, has_intrinsic_unlimited_credits


class CorrectionDenied(ValueError):
    pass


def require(condition):
    if not condition:
        raise CorrectionDenied("Correction unavailable")


def integer(value):
    return type(value) is int and value >= 0


def terms(row, seller, role, target):
    if (row.get("action") != "transfer" or row.get("actor_id") != seller
            or row.get("source_id") != seller or row.get("destination_id") != target):
        return None
    size, returned = row.get("quantity"), row.get("returned_quantity", 0)
    require(integer(size) and integer(returned) and returned <= size)
    debited = row.get("source_debited")
    # Legacy founder and Chef transfers never consumed a balance. An old
    # Ultra transfer may have used either plan. Never guess a refund.
    if debited is None and has_intrinsic_unlimited_credits(role):
        debited = False
    if type(debited) is not bool or size == returned:
        return None
    return size - returned, returned, debited


def apply(db, tx, seller, actor, target, data=None, now=None):
    role = actor["role"]
    require(seller != target)
    def ref(collection, key):
        return db.collection(collection).document(key)
    def read(doc):
        return doc.get(transaction=tx).to_dict() or {}
    account = read(ref("accounts", target))
    require(account.get("parent_id") == seller and can_create_panel(role, account.get("role"))
            and account.get("status") in ("active", "blocked") and not account.get("archived_at"))
    if data is not None:
        require(set(data) == {"target_id", "transfer_id", "quantity", "request_id", "returned"})
        quantity, rid, original = data["quantity"], data["request_id"], data["transfer_id"]
        require(data["target_id"] == target and integer(quantity) and 1 <= quantity <= 1000000
                and integer(data["returned"]))
        for key in (rid, original):
            require(isinstance(key, str) and re.fullmatch(r"[a-zA-Z0-9_-]{16,64}", key))
        event = ref("credit_events", "return_" + rid)
        expected = dict(action="credit_return", actor_id=seller, source_id=target,
                        destination_id=seller, quantity=quantity, transfer_id=original,
                        previous_returned=data["returned"])
        old = read(event)
        if old:
            require(all(old.get(key) == value for key, value in expected.items()))
            return dict(ok=True, replayed=True, quantity=quantity, refunded=old["refunded"])
    wallet = ref("credit_wallets", target)
    customer = read(wallet)
    balance = customer.get("balance")
    require(integer(balance) and customer.get("account_id", target) == target)
    # Assign the remaining balance to the newest incoming lots first (FIFO
    # consumption). Other sellers' lots and returned units are never selectable.
    docs = db.collection("credit_events").where("destination_id", "==", target).limit(5001)
    rows = [(doc.id, doc.to_dict()) for doc in docs.stream(transaction=tx)]
    require(len(rows) <= 5000)
    rows.sort(key=lambda pair: (pair[1].get("created_at", 0), pair[0]), reverse=True)
    available = balance
    choices = []
    for key, row in rows:
        if not available:
            break
        if row.get("action") == "credit_return":
            if row.get("refunded"):
                available -= min(available, row["quantity"])
            continue
        if row.get("action") != "transfer":
            continue
        size, returned = row.get("quantity"), row.get("returned_quantity", 0)
        require(integer(size) and integer(returned) and returned <= size)
        allotted = min(available, size - returned)
        available -= allotted
        item = terms(row, seller, role, target)
        if item and allotted:
            choices.append(dict(id=key, quantity=size, available=allotted, returned=returned,
                                created_at=row.get("created_at"), refunded=item[2]))
    if data is None:
        return {"transfers": choices}
    choice = next((x for x in choices if x["id"] == original), None)
    require(choice and choice["returned"] == data["returned"] and quantity <= choice["available"])
    refunded = choice["refunded"]
    if refunded:
        source = ref("credit_wallets", seller)
        owner = read(source)
        require(owner.get("account_id", seller) == seller and integer(owner.get("balance")))
        tx.update(source, {"balance": owner["balance"] + quantity})
    stamp = int(time.time()) if now is None else now
    tx.update(wallet, {"balance": balance - quantity})
    tx.update(ref("credit_events", original), {"returned_quantity": choice["returned"] + quantity})
    tx.create(event, dict(**expected, refunded=refunded, created_at=stamp))
    tx.create(ref("audit_events", "credit_return_" + rid),
              dict(actor_id=seller, action="credit.return", target_id=target,
                   quantity=quantity, transfer_id=original, created_at=stamp))
    notice = ref("notification_inboxes", target).collection("items").document("credit_return_" + rid)
    tx.create(notice, dict(title="Correção de créditos", category="credits", read=False,
                           push_pending=False, created_at=stamp,
                           body=f"Seu vendedor retirou {quantity} crédito(s) de um repasse anterior."))
    return dict(ok=True, quantity=quantity, refunded=refunded)
