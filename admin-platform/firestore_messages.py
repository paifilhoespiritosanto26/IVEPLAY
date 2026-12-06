"""Private direct parent/child messages; no access to unrelated accounts."""
import time
import uuid
import re
from google.cloud import firestore
import firestore_auth as auth

def conversation(client, token, peer, message=None):
    if not isinstance(peer,str) or not re.fullmatch(r"[0-9a-f]{32}",peer):
        raise ValueError("Invalid recipient")
    if message is not None:
        if not isinstance(message,str) or not 1<=len(message.strip())<=1000:
            raise ValueError("Invalid message")
        message=message.strip()
    now=int(time.time())
    ident=uuid.uuid4().hex
    @firestore.transactional
    def apply(tx):
        actor_id,actor=auth.session_actor(client,tx,token,now)
        if actor_id==peer:
            raise auth.AuthError("Invalid recipient")
        other=auth.account_chain(client,tx,peer,now)[peer]
        if actor.get("parent_id")!=peer and other.get("parent_id")!=actor_id:
            raise auth.AuthError("Forbidden conversation")
        key="_".join(sorted((actor_id,peer)))
        messages=client.collection("panel_conversations").document(key).collection("messages")
        if message is not None:
            tx.create(messages.document(ident),{"sender_id":actor_id,"text":message,"created_at":now})
            return {"id":ident,"ok":True}
        rows=messages.order_by("created_at",direction=firestore.Query.DESCENDING).limit(100).stream(transaction=tx)
        return {"peer":peer,"messages":[{"id":row.id,"mine":row.get("sender_id")==actor_id,"text":row.get("text"),"created_at":row.get("created_at")} for row in rows][::-1]}
    return apply(client.transaction())

def contacts(client, token):
    now=int(time.time())
    @firestore.transactional
    def apply(tx):
        actor_id,actor=auth.session_actor(client,tx,token,now)
        results=[]
        parent=actor.get("parent_id")
        if parent:
            row=auth.account_chain(client,tx,parent,now)[parent]
            results.append({"id":parent,"username":row["username"],"role":row["role"]})
        rows=client.collection("accounts").where(filter=firestore.FieldFilter("parent_id","==",actor_id)).limit(500).stream(transaction=tx)
        for doc in rows:
            row=doc.to_dict()
            if row.get("status")!="active" or (row.get("expires_at") is not None and row["expires_at"]<=now):
                continue
            if not auth.valid_parent(actor["role"],row["role"]):
                continue
            results.append({"id":doc.id,"username":row["username"],"role":row["role"]})
        return {"contacts":results}
    return apply(client.transaction())
