PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS accounts (
 id TEXT PRIMARY KEY,
 parent_id TEXT REFERENCES accounts(id),
 username TEXT NOT NULL UNIQUE COLLATE NOCASE,
 password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('super_admin','ultra_master','master_revenda')),
 status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','blocked')),
 expires_at INTEGER,
 created_at INTEGER NOT NULL,
 CHECK((role='super_admin' AND parent_id IS NULL AND expires_at IS NULL) OR (role!='super_admin' AND parent_id IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_super_admin ON accounts(role) WHERE role='super_admin';
CREATE TABLE IF NOT EXISTS installations (
 id TEXT PRIMARY KEY,
 app TEXT NOT NULL CHECK(app IN ('original','premium','pro','ultra_hd')),
 mac TEXT NOT NULL,
 key_hash TEXT NOT NULL,
 owner_id TEXT REFERENCES accounts(id),
 created_at INTEGER NOT NULL,
 trial_started_at INTEGER,
 expires_at INTEGER,
 blocked INTEGER NOT NULL DEFAULT 0 CHECK(blocked IN (0,1)),
 UNIQUE(app,mac)
);
CREATE TABLE IF NOT EXISTS plans (
 id TEXT PRIMARY KEY,
 app TEXT NOT NULL,
 label TEXT NOT NULL,
 duration_days INTEGER NOT NULL CHECK(duration_days>0),
 price_cents INTEGER NOT NULL CHECK(price_cents>0),
 enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS payments (
 id TEXT PRIMARY KEY,
 installation_id TEXT NOT NULL REFERENCES installations(id),
 plan_id TEXT NOT NULL REFERENCES plans(id),
 amount_cents INTEGER NOT NULL CHECK(amount_cents>0),
 duration_days INTEGER NOT NULL CHECK(duration_days>0),
 provider_ref TEXT UNIQUE,
 status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','paid','cancelled')),
 created_at INTEGER NOT NULL,
 confirmed_at INTEGER
);
CREATE TABLE IF NOT EXISTS audit_events (
 id INTEGER PRIMARY KEY,
 actor_id TEXT REFERENCES accounts(id),
 action TEXT NOT NULL,
 target_id TEXT NOT NULL,
 created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS config (
 key TEXT PRIMARY KEY,
 value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS accounts_parent ON accounts(parent_id);
CREATE INDEX IF NOT EXISTS installations_owner ON installations(owner_id);

CREATE TABLE IF NOT EXISTS credit_wallets (
 account_id TEXT PRIMARY KEY REFERENCES accounts(id),
 balance INTEGER NOT NULL DEFAULT 0 CHECK(balance>=0),
 unlimited_until INTEGER
);
CREATE TABLE IF NOT EXISTS credit_events (
 id TEXT PRIMARY KEY,
 actor_id TEXT NOT NULL REFERENCES accounts(id),
 source_id TEXT REFERENCES accounts(id),
 destination_id TEXT REFERENCES accounts(id),
 installation_id TEXT REFERENCES installations(id),
 quantity INTEGER NOT NULL CHECK(quantity>0),
 action TEXT NOT NULL CHECK(action IN ('transfer','activation','adjustment')),
 created_at INTEGER NOT NULL,
 UNIQUE(actor_id,id)
);
CREATE TABLE IF NOT EXISTS reseller_subscriptions (
 account_id TEXT PRIMARY KEY REFERENCES accounts(id),
 seller_id TEXT NOT NULL REFERENCES accounts(id),
 monthly_price_cents INTEGER NOT NULL CHECK(monthly_price_cents>=0),
 paid_until INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS activation_sales (
 event_id TEXT PRIMARY KEY REFERENCES credit_events(id),
 seller_id TEXT NOT NULL REFERENCES accounts(id),
 installation_id TEXT NOT NULL REFERENCES installations(id),
 sale_cents INTEGER NOT NULL CHECK(sale_cents>=0),
 cost_cents INTEGER NOT NULL CHECK(cost_cents>=0),
 created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS app_catalog (
 id TEXT PRIMARY KEY,
 name TEXT NOT NULL,
 version TEXT NOT NULL DEFAULT '',
 download_url TEXT NOT NULL DEFAULT '',
 downloader_code TEXT NOT NULL DEFAULT '',
 published INTEGER NOT NULL DEFAULT 0 CHECK(published IN (0,1)),
 updated_at INTEGER NOT NULL
);
INSERT OR IGNORE INTO app_catalog(id,name,updated_at) VALUES
 ('original','IVEPLAY ORIGINAL',0),
 ('premium','IVEPLAY PREMIUM',0),
 ('pro','IVEPLAY PRO',0),
 ('ultra_hd','IVEPLAY ULTRA HD',0);
DELETE FROM app_catalog WHERE id='cronosplay';

CREATE TABLE IF NOT EXISTS device_claim_codes (
 installation_id TEXT PRIMARY KEY REFERENCES installations(id),
 code_hash TEXT NOT NULL,
 expires_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS seller_profiles (
 account_id TEXT PRIMARY KEY REFERENCES accounts(id),
 public_id TEXT NOT NULL UNIQUE,
 display_name TEXT NOT NULL,
 annual_price_cents INTEGER NOT NULL CHECK(annual_price_cents>0),
 enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1)),
 updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS gallery_images (id TEXT PRIMARY KEY, app_id TEXT NOT NULL REFERENCES app_catalog(id), image BLOB NOT NULL);
