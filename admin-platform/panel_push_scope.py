"""Account-scoped push consent. This never creates or extends a login."""
import firestore_auth as auth

SELLERS = frozenset(("chef_master","ultra_master","master_revenda"))


def authorized(db, tx, uid, actor, now):
    root = (auth.ref(db,"system","super_admin").get(transaction=tx).to_dict() or {}).get("account_id")
    if actor.get("role") == "super_admin":
        return bool(root and root == uid and not actor.get("parent_id"))
    if not root or actor.get("role") not in SELLERS or not actor.get("parent_id"):
        return False
    try:
        chain = auth.account_chain(db,tx,uid,now)
    except auth.AuthError:
        return False
    return (root in chain and chain[root].get("role")=="super_admin"
            and chain[uid].get("role")==actor["role"]
            and not any(a.get("source")=="hosted_panel_sandbox_login" for a in chain.values()))


def seller(db,tx,token,now):
    uid,actor = auth.session_actor(db,tx,token,now)
    if actor.get("role") not in SELLERS or not authorized(db,tx,uid,actor,now):
        raise auth.AuthError("Forbidden")
    return uid
