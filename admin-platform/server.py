"""Development API. Run behind HTTPS; see README before production."""
import os, time, sqlite3, secrets, hashlib, hmac, re, uuid
from pathlib import Path
from contextlib import contextmanager
from flask import Flask, request, jsonify, abort, Response
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 32768
DB = os.environ.get("IVEPLAY_DB", "iveplay-admin.sqlite")
APPS = {"original", "premium", "pro", "ultra_hd"}
DAY = 86400

def now(): return int(time.time())
def uid(): return uuid.uuid4().hex
def digest(s): return hashlib.sha256(s.encode()).hexdigest()

@contextmanager
def db():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        c.execute("BEGIN IMMEDIATE")
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:
        c.close()

def init():
    with sqlite3.connect(DB) as c:
        c.executescript(Path(__file__).with_name("schema.sql").read_text())
        c.execute("""CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id),
            expires_at INTEGER NOT NULL)""")
        if not c.execute("SELECT 1 FROM accounts WHERE role='super_admin'").fetchone():
            password=os.environ.get("IVEPLAY_ADMIN_PASSWORD","")
            if len(password)<16: raise RuntimeError("Set IVEPLAY_ADMIN_PASSWORD (minimum 16 characters)")
            c.execute("INSERT INTO accounts VALUES (?,?,?,?,?,?,?,?)",
                (uid(),None,os.environ.get("IVEPLAY_ADMIN_USER","admin"),generate_password_hash(password),"super_admin","active",None,now()))

def body():
    data=request.get_json(silent=True)
    if not isinstance(data,dict): abort(400)
    return data

def string(data,key,maximum=256):
    v=data.get(key)
    if not isinstance(v,str) or not v or len(v)>maximum: abort(400)
    return v

def duration(data):
    n=data.get("days")
    if type(n) is not int or not 1<=n<=3650: abort(400)
    return n*DAY

def bearer():
    value=request.headers.get("Authorization","")
    if not value.startswith("Bearer ") or len(value)>300: abort(401)
    return value[7:]

def account_active(c,a):
    seen=set()
    while a:
        if a["id"] in seen or a["status"]!="active" or (a["expires_at"] is not None and a["expires_at"]<=now()): return False
        seen.add(a["id"])
        if a["parent_id"] is None: return a["role"]=="super_admin"
        a=c.execute("SELECT * FROM accounts WHERE id=?",(a["parent_id"],)).fetchone()
    return False

def actor(c):
    a=c.execute("SELECT a.* FROM accounts a JOIN sessions s ON a.id=s.account_id WHERE s.token_hash=? AND s.expires_at>?",(digest(bearer()),now())).fetchone()
    if not a: abort(401)
    if not account_active(c,a): abort(403)
    return a

def descendants(c,a):
    return {r[0] for r in c.execute("""WITH RECURSIVE tree(id) AS (
        SELECT id FROM accounts WHERE id=? UNION SELECT a.id FROM accounts a JOIN tree t ON a.parent_id=t.id)
        SELECT id FROM tree""",(a["id"],))}

def audit(c,a,action,target):
    c.execute("INSERT INTO audit_events(actor_id,action,target_id,created_at) VALUES(?,?,?,?)",(a["id"],action,target,now()))

@app.post("/api/login")
def login():
    d=body()
    with db() as c:
        a=c.execute("SELECT * FROM accounts WHERE username=?",(string(d,"username"),)).fetchone()
        if not a or not check_password_hash(a["password_hash"],string(d,"password",512)): abort(401)
        if not account_active(c,a): abort(403)
        token=secrets.token_urlsafe(32)
        c.execute("DELETE FROM sessions WHERE expires_at<=?",(now(),))
        c.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(token),a["id"],now()+8*3600))
        return jsonify(token=token,role=a["role"],expires_in=28800)

@app.post("/api/logout")
def logout():
    with db() as c: c.execute("DELETE FROM sessions WHERE token_hash=?",(digest(bearer()),))
    return "",204

@app.get("/api/panels")
def panels():
    with db() as c:
        a=actor(c)
        ids=descendants(c,a)-{a["id"]}
        return jsonify([dict(r) for r in c.execute("SELECT id,parent_id,username,role,status,expires_at FROM accounts") if r["id"] in ids])

@app.post("/api/panels")
def create_panel():
    d=body()
    with db() as c:
        a=actor(c)
        if a["role"]=="master_revenda": abort(403)
        role=d.get("role")
        if role not in ("ultra_master","master_revenda"): abort(400)
        password=string(d,"password",512)
        if len(password)<12: abort(400)
        ident=uid()
        expiry=now()+duration(d)
        if a["expires_at"] is not None and expiry>a["expires_at"]: abort(400)
        try:
            c.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?,?,?)",(ident,a["id"],string(d,"username",80),generate_password_hash(password),role,"active",expiry,now()))
        except sqlite3.IntegrityError: abort(409)
        audit(c,a,"panel.create",ident)
        return jsonify(id=ident,expires_at=expiry),201

@app.patch("/api/panels/<ident>")
def edit_panel(ident):
    d=body()
    with db() as c:
        a=actor(c)
        if a["role"]=="master_revenda" or ident==a["id"] or ident not in descendants(c,a): abort(403)
        target=c.execute("SELECT * FROM accounts WHERE id=?",(ident,)).fetchone()
        if "status" in d:
            if d["status"] not in ("active","blocked"): abort(400)
            c.execute("UPDATE accounts SET status=? WHERE id=?",(d["status"],ident))
        if "days" in d:
            expiry=max(now(),target["expires_at"] or 0)+duration(d)
            parent=c.execute("SELECT expires_at FROM accounts WHERE id=?",(target["parent_id"],)).fetchone()
            if parent and parent["expires_at"] is not None and expiry>parent["expires_at"]: abort(400)
            c.execute("UPDATE accounts SET expires_at=? WHERE id=?",(expiry,ident))
        audit(c,a,"panel.edit",ident)
        return jsonify(ok=True)

@app.post("/api/device/register")
def register():
    d=body()
    product=string(d,"app",32)
    if product not in APPS: abort(400)
    key=string(d,"device_key",128)
    if not re.fullmatch(r"[0-9a-f]{64}",key): abort(400)
    with db() as c:
        existing=c.execute("SELECT * FROM installations WHERE app=? AND key_hash=?",(product,digest(key))).fetchone()
        if existing: return jsonify(id=existing["id"],mac=existing["mac"])
        ident=uid()
        while True:
            mac="02:"+":".join(f"{b:02X}" for b in secrets.token_bytes(5))
            if not c.execute("SELECT 1 FROM installations WHERE app=? AND mac=?",(product,mac)).fetchone(): break
        c.execute("INSERT INTO installations(id,app,mac,key_hash,created_at) VALUES(?,?,?,?,?)",(ident,product,mac,digest(key),now()))
        return jsonify(id=ident,mac=mac),201

def device(c,ident):
    r=c.execute("SELECT * FROM installations WHERE id=?",(ident,)).fetchone()
    if not r or not hmac.compare_digest(r["key_hash"],digest(bearer())): abort(401)
    return r

def license_state(r):
    return dict(mac=r["mac"],app=r["app"],active=not r["blocked"] and (r["expires_at"] or 0)>now(),
                blocked=bool(r["blocked"]),expires_at=r["expires_at"],trial_available=r["trial_started_at"] is None,server_time=now())

@app.get("/api/device/<ident>")
def status(ident):
    with db() as c: return jsonify(license_state(device(c,ident)))

@app.post("/api/device/<ident>/trial")
def trial(ident):
    with db() as c:
        r=device(c,ident)
        if r["trial_started_at"] is not None or r["blocked"] or (r["expires_at"] or 0)>now(): abort(409)
        t=now()
        c.execute("UPDATE installations SET trial_started_at=?,expires_at=? WHERE id=?",(t,t+3*DAY,ident))
        return jsonify(license_state(c.execute("SELECT * FROM installations WHERE id=?",(ident,)).fetchone()))

@app.post("/api/device/<ident>/claim-code")
def make_claim_code(ident):
    with db() as c:
        r=device(c,ident)
        if r["owner_id"] is not None or r["blocked"]: abort(409)
        code=secrets.token_urlsafe(18)
        expiry=now()+600
        c.execute("INSERT INTO device_claim_codes VALUES(?,?,?) ON CONFLICT(installation_id) DO UPDATE SET code_hash=excluded.code_hash,expires_at=excluded.expires_at",(ident,digest(code),expiry))
        return jsonify(claim_code=code,expires_at=expiry)

@app.get("/api/clients")
def clients():
    with db() as c:
        a=actor(c); ids=descendants(c,a)
        return jsonify([dict(r) for r in c.execute("SELECT id,app,mac,owner_id,expires_at,blocked FROM installations") if r["owner_id"] in ids or a["role"]=="super_admin"])

@app.post("/api/clients/claim")
def claim():
    d=body()
    with db() as c:
        a=actor(c)
        r=c.execute("SELECT * FROM installations WHERE app=? AND mac=?",(string(d,"app",32),string(d,"mac",17).upper())).fetchone()
        if not r: abort(404)
        # A MAC is public; pairing requires a fresh, single-use code.
        if r["owner_id"] is not None or r["blocked"]: abort(409)
        proof=string(d,"claim_code",64)
        pair=c.execute("SELECT * FROM device_claim_codes WHERE installation_id=?",(r["id"],)).fetchone()
        if not pair or pair["expires_at"]<=now() or not hmac.compare_digest(pair["code_hash"],digest(proof)): abort(403)
        c.execute("DELETE FROM device_claim_codes WHERE installation_id=?",(r["id"],))
        c.execute("UPDATE installations SET owner_id=? WHERE id=?",(a["id"],r["id"]))
        audit(c,a,"client.claim",r["id"])
        return jsonify(id=r["id"])

@app.patch("/api/clients/<ident>")
def edit_client(ident):
    d=body()
    with db() as c:
        a=actor(c)
        r=c.execute("SELECT * FROM installations WHERE id=?",(ident,)).fetchone()
        if not r: abort(404)
        if a["role"]!="super_admin" and r["owner_id"] not in descendants(c,a): abort(403)
        if "days" in d: abort(400,"Use a rota de ativação anual")
        if "blocked" in d:
            if type(d["blocked"]) is not bool: abort(400)
            c.execute("UPDATE installations SET blocked=? WHERE id=?",(int(d["blocked"]),ident))
        audit(c,a,"client.edit",ident)
        return jsonify(ok=True)


def wallet(c, a):
    c.execute("INSERT OR IGNORE INTO credit_wallets(account_id) VALUES(?)",(a["id"],))
    return c.execute("SELECT * FROM credit_wallets WHERE account_id=?",(a["id"],)).fetchone()

def unlimited(c,a):
    if a["role"]=="super_admin": return True
    if a["role"]!="ultra_master": return False
    w=wallet(c,a)
    return (w["unlimited_until"] or 0)>now() and account_active(c,a)

def positive(d,key,maximum=1000000):
    n=d.get(key)
    if type(n) is not int or not 1<=n<=maximum: abort(400)
    return n

def money(d,key):
    n=d.get(key,0)
    if type(n) is not int or not 0<=n<=100000000: abort(400)
    return n

def event_id(d):
    v=string(d,"request_id",64)
    if not re.fullmatch(r"[a-zA-Z0-9_-]{16,64}",v): abort(400)
    return v

def debit(c,a,n):
    if unlimited(c,a): return
    wallet(c,a)
    if c.execute("UPDATE credit_wallets SET balance=balance-? WHERE account_id=? AND balance>=?",(n,a["id"],n)).rowcount!=1: abort(409,"Créditos insuficientes")

@app.get("/api/credits")
def credits():
    with db() as c:
        a=actor(c); w=wallet(c,a)
        return jsonify(balance=w["balance"],unlimited=unlimited(c,a),unlimited_until=w["unlimited_until"],activation_days=365)

@app.get("/api/credits/history")
def credit_history():
    with db() as c:
        a=actor(c)
        return jsonify([dict(r) for r in c.execute("SELECT * FROM credit_events WHERE actor_id=? OR source_id=? OR destination_id=? ORDER BY created_at DESC LIMIT 500",(a["id"],a["id"],a["id"]))])

@app.post("/api/credits/transfer")
def credit_transfer():
    d=body()
    with db() as c:
        a=actor(c)
        if a["role"]=="master_revenda": abort(403)
        target=c.execute("SELECT * FROM accounts WHERE id=?",(string(d,"target_id",64),)).fetchone()
        if not target or target["id"]==a["id"] or target["id"] not in descendants(c,a): abort(403)
        if not account_active(c,target): abort(409)
        n=positive(d,"quantity"); eid=event_id(d)
        old=c.execute("SELECT * FROM credit_events WHERE id=?",(eid,)).fetchone()
        if old:
            if old["actor_id"]!=a["id"] or old["destination_id"]!=target["id"] or old["quantity"]!=n or old["action"]!="transfer": abort(409)
            return jsonify(ok=True,replayed=True)
        debit(c,a,n); wallet(c,target)
        c.execute("UPDATE credit_wallets SET balance=balance+? WHERE account_id=?",(n,target["id"]))
        c.execute("INSERT INTO credit_events VALUES(?,?,?,?,?,?,?,?)",(eid,a["id"],a["id"],target["id"],None,n,"transfer",now()))
        audit(c,a,"credit.transfer",target["id"])
        return jsonify(ok=True)

@app.post("/api/subscriptions/<ident>")
def grant_subscription(ident):
    # Manual confirmed commercial grant, only by the platform owner.
    # Automatic Pix renewal must use a verified provider payment in a future endpoint.
    d=body()
    with db() as c:
        a=actor(c)
        if a["role"]!="super_admin": abort(403)
        target=c.execute("SELECT * FROM accounts WHERE id=? AND role='ultra_master'",(ident,)).fetchone()
        if not target or target["parent_id"]!=a["id"]: abort(403)
        eid=event_id(d)
        existing=c.execute("SELECT * FROM credit_events WHERE id=?",(eid,)).fetchone()
        if existing:
            if existing["actor_id"]!=a["id"] or existing["destination_id"]!=ident or existing["action"]!="adjustment": abort(409)
            return jsonify(ok=True,replayed=True)
        w=wallet(c,target)
        price=money(d,"monthly_price_cents")
        expiry=max(now(),w["unlimited_until"] or 0)+30*DAY
        c.execute("UPDATE credit_wallets SET unlimited_until=? WHERE account_id=?",(expiry,ident))
        c.execute("UPDATE accounts SET expires_at=MAX(COALESCE(expires_at,0),?) WHERE id=?",(expiry,ident))
        c.execute("INSERT INTO reseller_subscriptions VALUES(?,?,?,?) ON CONFLICT(account_id) DO UPDATE SET monthly_price_cents=excluded.monthly_price_cents,paid_until=excluded.paid_until",(ident,a["id"],price,expiry))
        c.execute("INSERT INTO credit_events VALUES(?,?,?,?,?,?,?,?)",(eid,a["id"],None,ident,None,1,"adjustment",now()))
        audit(c,a,"subscription.manual_grant",ident)
        return jsonify(ok=True,unlimited_until=expiry)

@app.post("/api/clients/<ident>/activate")
def activate_annual(ident):
    d=body()
    with db() as c:
        a=actor(c)
        r=c.execute("SELECT * FROM installations WHERE id=?",(ident,)).fetchone()
        if not r: abort(404)
        if a["role"]!="super_admin" and r["owner_id"]!=a["id"]: abort(403)
        if r["blocked"]: abort(409,"Dispositivo bloqueado")
        eid=event_id(d); sale=money(d,"sale_cents"); cost=money(d,"cost_cents")
        old=c.execute("SELECT * FROM credit_events WHERE id=?",(eid,)).fetchone()
        if old:
            if old["actor_id"]!=a["id"] or old["installation_id"]!=ident or old["action"]!="activation": abort(409)
            return jsonify(ok=True,replayed=True)
        debit(c,a,1)
        expiry=max(now(),r["expires_at"] or 0)+365*DAY
        c.execute("UPDATE installations SET expires_at=?,trial_started_at=COALESCE(trial_started_at,?) WHERE id=?",(expiry,now(),ident))
        c.execute("INSERT INTO credit_events VALUES(?,?,?,?,?,?,?,?)",(eid,a["id"],a["id"],None,ident,1,"activation",now()))
        c.execute("INSERT INTO activation_sales VALUES(?,?,?,?,?,?)",(eid,a["id"],ident,sale,cost,now()))
        audit(c,a,"client.annual_activation",ident)
        return jsonify(ok=True,expires_at=expiry)

@app.get("/api/finance")
def finance():
    with db() as c:
        a=actor(c)
        totals=c.execute("SELECT COUNT(*) AS activations, COALESCE(SUM(sale_cents),0) AS revenue_cents, COALESCE(SUM(cost_cents),0) AS cost_cents FROM activation_sales WHERE seller_id=?",(a["id"],)).fetchone()
        out=dict(totals); out["gross_margin_cents"]=out["revenue_cents"]-out["cost_cents"]
        out["manual_values"]=True
        return jsonify(out)



@app.get("/api/storefront")
def storefront_self():
    with db() as c:
        a=actor(c)
        row=c.execute("SELECT * FROM seller_profiles WHERE account_id=?",(a["id"],)).fetchone()
        return jsonify(dict(row) if row else None)

@app.put("/api/storefront")
def storefront_save():
    d=body()
    with db() as c:
        a=actor(c)
        name=string(d,"display_name",100).strip()
        price=positive(d,"annual_price_cents",10000000)
        enabled=d.get("enabled",False)
        if not name or type(enabled) is not bool: abort(400)
        c.execute("""INSERT INTO seller_profiles VALUES(?,?,?,?,?,?)
          ON CONFLICT(account_id) DO UPDATE SET display_name=excluded.display_name,
          annual_price_cents=excluded.annual_price_cents,enabled=excluded.enabled,updated_at=excluded.updated_at""",
          (a["id"],secrets.token_urlsafe(18),name,price,int(enabled),now()))
        audit(c,a,"storefront.update",a["id"])
        return jsonify(dict(c.execute("SELECT * FROM seller_profiles WHERE account_id=?",(a["id"],)).fetchone()))

@app.get("/api/storefront/<public_id>")
def storefront_public(public_id):
    with db() as c:
        row=c.execute("SELECT * FROM seller_profiles WHERE public_id=? AND enabled=1",(public_id,)).fetchone()
        if not row: abort(404)
        a=c.execute("SELECT * FROM accounts WHERE id=?",(row["account_id"],)).fetchone()
        if not account_active(c,a): abort(404)
        return jsonify(display_name=row["display_name"],annual_price_cents=row["annual_price_cents"],duration_days=365,payment_available=False)

@app.get("/venda/<public_id>")
def storefront_page(public_id):
    response=app.send_static_file("storefront.html")
    response.headers["Cache-Control"]="no-store"
    return response

def catalog_item(c,r):
    import json
    item=dict(r)
    saved=c.execute("SELECT value FROM config WHERE key=?",("gallery:"+r["id"],)).fetchone()
    item["gallery"]=json.loads(saved["value"]) if saved else [
        {"url":"/static/screenshots/"+r["id"]+"/"+f+".png","label":label}
        for f,label in [("inicio","Tela inicial"),("ao-vivo","TV ao vivo"),("filmes","Filmes"),("series","Séries")]
        if r["id"] in APPS and Path(app.static_folder,"screenshots",r["id"],f+".png").is_file()
    ]
    return item

@app.get("/api/gallery/image/<ident>")
def gallery_image(ident):
    if not re.fullmatch(r"[0-9a-f]{32}",ident): abort(404)
    with db() as c:
        row=c.execute("SELECT image FROM gallery_images WHERE id=?",(ident,)).fetchone()
        if not row: abort(404)
        return Response(row["image"],mimetype="image/webp",headers={"Cache-Control":"public, max-age=31536000, immutable","X-Content-Type-Options":"nosniff"})

@app.post("/api/admin/apps/<ident>/gallery/upload")
def upload_gallery(ident):
    from PIL import Image, ImageOps, UnidentifiedImageError
    from io import BytesIO
    request.max_content_length=8*1024*1024
    with db() as c:
        a=actor(c)
        if a["role"]!="super_admin": abort(403)
        if not c.execute("SELECT 1 FROM app_catalog WHERE id=?",(ident,)).fetchone(): abort(404)
    f=request.files.get("image")
    if not f: abort(400)
    try:
        with Image.open(f.stream) as im:
            if im.format not in ("JPEG","PNG","WEBP") or im.width*im.height>16000000: abort(400)
            im=ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((1920,1080))
            out=BytesIO()
            im.save(out,format="WEBP",quality=88)
    except (OSError, ValueError, Image.DecompressionBombError): abort(400)
    key=uid()
    with db() as c:
        a=actor(c)
        if a["role"]!="super_admin": abort(403)
        c.execute("INSERT INTO gallery_images VALUES(?,?,?)",(key,ident,out.getvalue()))
        audit(c,a,"app.gallery.upload",ident)
    return jsonify(url="/api/gallery/image/"+key),201

@app.put("/api/admin/apps/<ident>/gallery")
def update_gallery(ident):
    import json
    from urllib.parse import urlsplit
    d=body()
    with db() as c:
        a=actor(c)
        if a["role"]!="super_admin": abort(403)
        if not c.execute("SELECT 1 FROM app_catalog WHERE id=?",(ident,)).fetchone(): abort(404)
        items=d.get("gallery")
        if not isinstance(items,list) or len(items)>4: abort(400)
        clean=[]
        for item in items:
            if not isinstance(item,dict): abort(400)
            url=string(item,"url",2048)
            label=string(item,"label",80)
            if any(ord(ch)<33 or ord(ch)==127 for ch in url) or chr(92) in url: abort(400)
            local=re.fullmatch(r"/static/screenshots/[a-z0-9_-]+/[a-z0-9_-]+[.](png|webp|jpg)",url)
            if re.fullmatch(r"/api/gallery/image/[0-9a-f]{32}",url):
                if not c.execute("SELECT 1 FROM gallery_images WHERE id=? AND app_id=?",(url.rsplit("/",1)[1],ident)).fetchone(): abort(400)
            elif local:
                if not Path(app.static_folder,url.removeprefix("/static/")).is_file(): abort(400)
            else:
                try:
                    u=urlsplit(url)
                    if u.scheme!="https" or not u.hostname or u.username or u.password or u.fragment or u.port not in (None,443): abort(400)
                except ValueError: abort(400)
            clean.append({"url":url,"label":label})
        c.execute("INSERT INTO config(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",("gallery:"+ident,json.dumps(clean)))
        audit(c,a,"app.gallery.update",ident)
        return jsonify(ok=True)

@app.get("/api/apps")
def app_catalog():
    with db() as c:
        return jsonify([catalog_item(c,r) for r in c.execute("SELECT * FROM app_catalog WHERE published=1 ORDER BY name")])

@app.get("/api/admin/apps")
def admin_app_catalog():
    with db() as c:
        a=actor(c)
        if a["role"]!="super_admin": abort(403)
        return jsonify([catalog_item(c,r) for r in c.execute("SELECT * FROM app_catalog ORDER BY name")])

@app.put("/api/admin/apps/<ident>")
def update_app_catalog(ident):
    from urllib.parse import urlsplit
    d=body()
    with db() as c:
        a=actor(c)
        if a["role"]!="super_admin": abort(403)
        if not re.fullmatch(r"[a-z][a-z0-9_-]{1,63}",ident): abort(400)
        name=string(d,"name",100)
        version=d.get("version","")
        url=d.get("download_url","")
        code=d.get("downloader_code","")
        published=d.get("published",False)
        if not isinstance(version,str) or len(version)>40: abort(400)
        if not isinstance(url,str) or len(url)>2048: abort(400)
        if url:
            parsed=urlsplit(url)
            if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password: abort(400)
        if not isinstance(code,str) or (code and not re.fullmatch(r"[0-9]{4,12}",code)): abort(400)
        if type(published) is not bool or (published and not url): abort(400)
        c.execute("""INSERT INTO app_catalog VALUES(?,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET name=excluded.name,version=excluded.version,
            download_url=excluded.download_url,downloader_code=excluded.downloader_code,
            published=excluded.published,updated_at=excluded.updated_at""",
            (ident,name,version,url,code,int(published),now()))
        audit(c,a,"app.catalog.update",ident)
        return jsonify(ok=True)

@app.get("/api/config")
def config():
    with db() as c:
        row=c.execute("SELECT value FROM config WHERE key='portal_url'").fetchone()
        # Deployment metadata is trusted; never derive the public URL from request Host.
        default_url=os.environ.get("IVEPLAY_PORTAL_URL") or os.environ.get("RENDER_EXTERNAL_URL","")
        from urllib.parse import urlsplit
        try:
            parsed=urlsplit(default_url)
            if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.port not in (None,443):
                default_url=""
        except ValueError:
            default_url=""
        response=jsonify(portal_url=row["value"] if row else default_url.rstrip("/"))
        response.headers["Cache-Control"]="no-store"
        return response

@app.put("/api/admin/config")
def update_config():
    from urllib.parse import urlsplit
    d=body()
    with db() as c:
        a=actor(c)
        if a["role"]!="super_admin": abort(403)
        value=string(d,"portal_url",2048).strip()
        if any(ord(ch)<33 or ord(ch)==127 for ch in value) or "\\" in value: abort(400)
        try:
            parsed=urlsplit(value)
            if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment: abort(400)
            if parsed.port not in (None,443): abort(400)
        except ValueError: abort(400)
        value=value.rstrip("/")
        c.execute("INSERT INTO config(key,value) VALUES('portal_url',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(value,))
        audit(c,a,"config.portal.update","portal_url")
        return jsonify(portal_url=value)

@app.get("/")
def portal_page():
    response=app.send_static_file("portal.html")
    response.headers["Cache-Control"]="no-store"
    return response

@app.get("/admin")
def admin_page():
    response=app.send_static_file("admin.html")
    response.headers["Cache-Control"]="no-store"
    response.headers["X-Frame-Options"]="DENY"
    return response

@app.get("/health")
def health(): return jsonify(ok=True)

if __name__=="__main__":
    init()
    app.run(host="127.0.0.1",port=8000)
