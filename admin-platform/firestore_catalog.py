"""Central application catalog, emulator pilot. Downloader codes supplied by founder."""
import re
import time
import uuid
from urllib.parse import urlsplit
from google.cloud import firestore
from firestore_auth import ref, session_actor, AuthError
from firestore_permissions import FOUNDER

def save_app(client,token,ident,data):
    if not isinstance(ident,str) or not re.fullmatch(r"[a-z][a-z0-9_-]{1,63}",ident) or "cronosplay" in ident:
        raise ValueError("Invalid app identifier")
    name=data.get("name")
    version=data.get("version","")
    code=data.get("downloader_code","")
    url=data.get("download_url","")
    published=data.get("published",False)
    if not isinstance(name,str) or not 1<=len(name.strip())<=100 or "cronosplay" in name.casefold():
        raise ValueError("Invalid name")
    if not isinstance(version,str) or len(version)>40 or type(published) is not bool:
        raise ValueError("Invalid metadata")
    if not isinstance(code,str) or (code and not re.fullmatch(r"[0-9]{4,12}",code)):
        raise ValueError("Invalid Downloader code")
    if not isinstance(url,str) or len(url)>2048 or any(c.isspace() or ord(c)<32 for c in url):
        raise ValueError("Invalid URL")
    if url:
        u=urlsplit(url)
        if u.scheme!="https" or not u.hostname or u.username or u.password or u.fragment:
            raise ValueError("HTTPS URL required")
    from app_downloads import DEFAULTS
    builtin = DEFAULTS.get(ident, {})
    if published and (not url or (not code and url != builtin.get("download_url"))):
        raise ValueError("Published app requires URL and official Downloader code")
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        actor_id,actor=session_actor(client,tx,token,t)
        if actor["role"]!=FOUNDER:
            raise AuthError("Founder only")
        doc=ref(client,"app_catalog",ident)
        old=doc.get(transaction=tx).to_dict() or {}
        row=dict(id=ident,name=name.strip(),version=version,download_url=url,downloader_code=code,published=published,updated_at=t,gallery=old.get("gallery",[]))
        tx.set(doc,row)
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),dict(actor_id=actor_id,action="catalog.save",target_id=ident,created_at=t))
        return row
    return apply(client.transaction())

def list_apps(client,token,admin=False,*,releases=False):
    t=int(time.time())
    @firestore.transactional
    def read(tx):
        _,actor=session_actor(client,tx,token,t)
        if admin and actor["role"]!=FOUNDER:
            raise AuthError("Founder only")
        rows=[]
        for doc in client.collection("app_catalog").limit(501).stream(transaction=tx):
            row=doc.to_dict()
            if releases or admin or row.get("published") is True:
                rows.append({k:row.get(k) for k in ("id","name","version","download_url","downloader_code","published","gallery")})
        if len(rows)>500:
            raise ValueError("Catalog limit exceeded")
        if releases:
            from app_downloads import catalog_defaults
            rows = catalog_defaults(rows,admin)
        return sorted(rows,key=lambda r:r["name"].casefold())
    return read(client.transaction())
