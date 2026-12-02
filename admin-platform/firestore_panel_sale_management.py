"""Seller-scoped order management, emulator only."""
import time
from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter
from firestore_auth import session_actor
from firestore_wallet_simulation import _guard

def list_seller_orders(client, token):
    _guard(client)
    @firestore.transactional
    def read(tx):
        now=int(time.time())
        ident,actor=session_actor(client,tx,token,now)
        rows=[]
        query=client.collection("sim_panel_sale_orders").where(filter=FieldFilter("seller_id","==",ident)).order_by("created_at",direction=firestore.Query.DESCENDING).limit(101)
        for doc in query.stream(transaction=tx):
            row=doc.to_dict()
            if row.get("seller_id")!=ident or row.get("payment_enabled") is not False:
                continue
            status=row.get("status")
            if status=="paid_simulation":
                status={"pending_email":"pending_email_simulation","active_simulation":"active_simulation"}.get(row.get("fulfillment_status"),status)
            elif row.get("expires_at",0)<=now:
                status="expired_simulation"
            rows.append({"order_id":doc.id,"role":row["role"],"plan":row["mode"],"days":row["days"],
                         "amount_cents":row["price_cents"],"currency":"BRL","status":status,
                         "created_at":row["created_at"],"expires_at":row["expires_at"],
                         "wallet_credited":row.get("wallet_credited") is True})
        return {"mode":"simulation","payment_enabled":False,"orders":rows[:100],"truncated":len(rows)>100}
    return read(client.transaction())
