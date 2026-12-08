"""Read-only wallet access in the disposable emulator. No real funds."""
import time
from google.cloud import firestore
import firestore_auth as auth
from firestore_permissions import FOUNDER
from firestore_wallet_simulation import _guard, FOUNDER as FEE_WALLET

def wallet_summary(client, token):
    _guard(client)
    @firestore.transactional
    def read(tx):
        ident, actor = auth.session_actor(client, tx, token, int(time.time()))
        wallet_id = FEE_WALLET if actor["role"] == FOUNDER else ident
        row = auth.ref(client, "sim_wallets", wallet_id).get(transaction=tx).to_dict() or {}
        return {"available_cents": row.get("available", 0),
                "reserved_cents": row.get("reserved", 0),
                "withdrawal_fee_basis_points": 0 if actor["role"] == FOUNDER else 300,
                "currency": "BRL", "mode": "simulation",
                "real_withdrawals_enabled": False}
    return read(client.transaction())

def wallet_history(client, token):
    _guard(client)
    @firestore.transactional
    def read(tx):
        ident, actor = auth.session_actor(client, tx, token, int(time.time()))
        founder = actor["role"] == FOUNDER
        wallet = auth.ref(client, "sim_wallets", FEE_WALLET if founder else ident)
        entries = []
        collections = ["sale_entries", "withdrawals"] + (["fee_entries"] if founder else [])
        for name in collections:
            query = wallet.collection(name).order_by("created_at", direction=firestore.Query.DESCENDING).limit(100)
            for doc in query.stream(transaction=tx):
                row = doc.to_dict()
                if name == "fee_entries":
                    entries.append({"kind":"fee","amount_cents":row["amount"],"created_at":row["created_at"]})
                elif name == "sale_entries":
                    if row.get("seller_id") != ident or row.get("kind") not in ("panel_sale", "mac_sale", "credit_sale", "subscription_sale") or row.get("mode") != "simulation":
                        continue
                    entries.append({"kind":row["kind"],"amount_cents":row["amount"],"created_at":row["created_at"]})
                else:
                    entries.append({"kind":"withdrawal","gross_cents":row["gross"],"net_cents":row["net"],
                                    "fee_cents":row["fee"],"status":row["status"],"created_at":row["created_at"]})
        entries.sort(key=lambda row: row["created_at"], reverse=True)
        return {"mode":"simulation","entries":entries[:100]}
    return read(client.transaction())

def request_withdrawal(client, token, request_id, cents):
    """Reserve simulated funds only, using the authenticated seller identity."""
    from firestore_wallet_simulation import reserve_in_transaction
    _guard(client)
    @firestore.transactional
    def apply(tx):
        ident, actor = auth.session_actor(client, tx, token, int(time.time()))
        wallet_id = FEE_WALLET if actor["role"] == FOUNDER else ident
        result = reserve_in_transaction(client, tx, wallet_id, request_id, cents)
        return {"mode":"simulation", "request_id":request_id, **result,
                "real_withdrawals_enabled":False}
    return apply(client.transaction())
