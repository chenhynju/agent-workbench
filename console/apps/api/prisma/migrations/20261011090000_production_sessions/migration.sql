ALTER TABLE sys_user ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0;
CREATE TABLE auth_login_limit (key TEXT PRIMARY KEY, count INTEGER NOT NULL, expires_at TIMESTAMPTZ NOT NULL);
CREATE INDEX ix_login_limit_expiry ON auth_login_limit(expires_at);
