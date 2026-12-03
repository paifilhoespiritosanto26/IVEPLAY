"""Private, bounded support history prototype. No external AI calls."""
import time
from google.cloud import firestore
import firestore_auth as auth

MAX_MESSAGES = 40
TOPICS = {
    "mac": "Em Clientes / MAC, vincule o dispositivo e confira as ações disponíveis.",
    "creditos": "Consulte o saldo na Visão geral e o Histórico de créditos.",
    "apps": "Use os links oficiais publicados na Central de aplicativos.",
    "seguranca": "Use Segurança da conta para alterar senha ou encerrar sessões.",
    "revendas": "Em Revendedores, cadastre apenas os níveis permitidos pela sua conta.",
}

def history(client, token):
    @firestore.transactional
    def read(tx):
        ident,_ = auth.session_actor(client,tx,token,int(time.time()))
        row = auth.ref(client,"support_message_history",ident).get(transaction=tx).to_dict() or {}
        return {"messages":row.get("messages",[])}
    return read(client.transaction())

def add_topic(client, token, topic):
    # Store only predefined topics, never free-form secrets or customer data.
    if not isinstance(topic,str) or topic not in TOPICS:
        raise ValueError("Unknown support topic")
    @firestore.transactional
    def write(tx):
        now=int(time.time())
        ident,actor=auth.session_actor(client,tx,token,now)
        if topic=="revendas" and actor["role"] not in ("super_admin","chef_master","ultra_master"):
            raise auth.AuthError("Forbidden")
        doc=auth.ref(client,"support_message_history",ident)
        row=doc.get(transaction=tx).to_dict() or {}
        messages=(row.get("messages",[])+[{"topic":topic,"answer":TOPICS[topic],"created_at":now}])[-MAX_MESSAGES:]
        tx.set(doc,{"messages":messages})
        return {"messages":messages}
    return write(client.transaction())

def clear_history(client, token):
    @firestore.transactional
    def clear(tx):
        ident,_=auth.session_actor(client,tx,token,int(time.time()))
        tx.delete(auth.ref(client,"support_message_history",ident))
        return {"messages":[]}
    return clear(client.transaction())
