"""Read-only demonstration receipt; never a bank or tax receipt."""
import re
from google.cloud import firestore
from firestore_auth import AuthError, ref, digest
from firestore_wallet_simulation import _guard
from firestore_panel_sale_confirmation import valid_panel_payment_evidence

def purchase_receipt(client, offer_id, request_id):
    _guard(client)
    if not isinstance(offer_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}",offer_id):
        raise ValueError("Invalid offer")
    if not isinstance(request_id,str) or not re.fullmatch(r"[a-f0-9]{32}",request_id):
        raise ValueError("Invalid request")
    order_id=digest("panel-sale:"+offer_id+":"+request_id)
    charge_id=digest("sim-panel-charge:"+order_id)
    @firestore.transactional
    def read(tx):
        order=ref(client,"sim_panel_sale_orders",order_id).get(transaction=tx).to_dict()
        charge=ref(client,"sim_panel_sale_charges",charge_id).get(transaction=tx).to_dict()
        if not order or not charge or order.get("offer_id")!=offer_id or order.get("charge_id")!=charge_id or charge.get("order_id")!=order_id or order.get("seller_id")!=charge.get("seller_id") or order.get("price_cents")!=charge.get("amount_cents") or order.get("currency")!="BRL" or charge.get("currency")!="BRL" or order.get("payment_enabled") is not False or charge.get("payment_enabled") is not False or order.get("status")!="paid_simulation" or charge.get("status")!="paid_simulation":
            raise AuthError("Receipt unavailable")
        fulfillment=ref(client,"sim_panel_sale_fulfillments",order_id).get(transaction=tx).to_dict()
        if not fulfillment or fulfillment.get("order_id")!=order_id or fulfillment.get("account_id")!=order.get("account_id") or fulfillment.get("payment_enabled") is not False:
            raise AuthError("Receipt unavailable")
        event=ref(client,"sim_panel_sale_payment_events",fulfillment["event_id_hash"]).get(transaction=tx).to_dict()
        if not event or not valid_panel_payment_evidence(client,tx,order,event) or event.get("order_id")!=order_id or event.get("charge_id")!=charge_id or event.get("amount_cents")!=order["price_cents"] or event.get("currency")!="BRL":
            raise AuthError("Receipt unavailable")
        return {"receipt_id":digest("sim-panel-receipt:"+order_id),"order_id":order_id,
                "role":order["role"],"mode":order["mode"],"days":order["days"],
                "amount_cents":order["price_cents"],"currency":"BRL","paid_at":charge["paid_at"],
                "status":"active_simulation" if fulfillment.get("status")=="active_simulation" else "pending_email_simulation","payment_enabled":False,
                "notice":"DEMONSTRAÇÃO — sem valor bancário ou fiscal. Nenhum pagamento real."}
    return read(client.transaction())
