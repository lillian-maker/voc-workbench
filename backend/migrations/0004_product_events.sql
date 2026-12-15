-- ============================================================================
-- 0004: Product analytics events (PRD 11.2). Properties are whitelisted and PII-free.
-- ============================================================================

CREATE TABLE IF NOT EXISTS product_events (
    event_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    user_role TEXT NOT NULL,
    event_name TEXT NOT NULL,
    origin TEXT NOT NULL CHECK (origin IN ('client', 'server')),
    props_json TEXT NOT NULL DEFAULT '{}',
    occurred_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_product_events_name
    ON product_events (tenant_id, workspace_id, event_name, occurred_at);
