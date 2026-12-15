-- ============================================================================
-- 0006: Sage account single sign-on sessions (D13)
-- ============================================================================

CREATE TABLE IF NOT EXISTS auth_sessions (
    session_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    role TEXT NOT NULL,
    token_sha256 TEXT NOT NULL UNIQUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TEXT NOT NULL,
    revoked_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_auth_sessions_user
    ON auth_sessions (tenant_id, workspace_id, user_id);

-- One-time launch tickets: a replayed ticket id is rejected. Not tenant data, so not tenant scoped.
CREATE TABLE IF NOT EXISTS sso_ticket_uses (
    jti TEXT PRIMARY KEY,
    used_at TEXT NOT NULL
);
