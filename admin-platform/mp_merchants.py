"""Only pre-authorized seller accounts. Never accept account IDs or tokens from a browser."""
import os
import re
from functools import partial
import mp_orders as mp


def merchant(owner, env, db=None, tx=None):
    founder = env.get("IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID")
    primary = env.get("MP_PRODUCTION_SELLER_ID")
    mp.require(founder and primary and re.fullmatch("[1-9][0-9]{0,19}", primary))
    if owner == founder:
        return primary
    mp.require(env.get("IVEPLAY_MP_RESELLER_CHECKOUT") == "yes"
               and re.fullmatch("[a-f0-9]{32}", owner))
    key = "MP_AUTHORIZED_SELLER_" + owner.upper()
    if key not in env and db is not None:
        from mp_wallet import credentials
        return credentials(db,owner,tx)[0]
    value = env.get(key, "")
    mp.require(re.fullmatch("[1-9][0-9]{0,19}", value) and value != primary
               and sum(v == value for k,v in env.items() if k.startswith("MP_AUTHORIZED_SELLER_")) == 1
               and env.get("MP_OAUTH_TOKEN_" + value, "").startswith("APP_USR-"))
    return value


def authorized_api(owner, seller, call, db=None):
    if call is not mp.api:
        return call
    if (db is not None and owner!=os.getenv("IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID")
            and "MP_AUTHORIZED_SELLER_"+owner.upper() not in os.environ):
        from mp_wallet import credentials
        mp.require(os.getenv("IVEPLAY_MP_RESELLER_CHECKOUT")=="yes")
        uid,token=credentials(db,owner)
        mp.require(uid==seller)
        return partial(mp.api,delegated=token)
    mp.require(merchant(owner, os.environ) == seller)
    if seller == os.environ["MP_PRODUCTION_SELLER_ID"]:
        return mp.api
    return partial(mp.api, token_key="MP_OAUTH_TOKEN_" + seller)


def check_owner(repo, tx, owner, seller):
    if os.getenv("IVEPLAY_MP_RESELLER_CHECKOUT") != "yes" or owner == os.getenv("IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID"):
        repo._check_billing_owner(tx, owner)
        return
    from commercial_resellers import linked_id, roots
    panel, root = roots()
    lock = repo.client.collection("system").document("super_admin").get(transaction=tx).to_dict()
    account = repo.client.collection("accounts").document(owner).get(transaction=tx).to_dict() or {}
    mp.require(merchant(owner, os.environ,repo.client,tx) == seller and panel and root and lock == {"account_id":root}
               and account.get("id") == owner and account.get("parent_id") == root
               and account.get("source") == "commercial_account_v1" and account.get("panel_root") == panel
               and linked_id(account) == owner)


def resolve_session(repo, ident, token):
    def resolve(tx):
        owner = repo._device(tx, ident, token)["owner_id"]
        seller = merchant(owner, os.environ,repo.client,tx)
        check_owner(repo, tx, owner, seller)
        return owner, seller
    owner, seller = repo._run(resolve)
    if owner != os.environ["IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID"]:
        from commercial_resellers import verify_before_reservation
        verify_before_reservation(owner)
    return seller
