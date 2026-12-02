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
