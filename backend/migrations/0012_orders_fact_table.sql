-- PRD v1.2 Migration 0012: Physical separation of textless order logs (`orders`) from buyer `voices`.
-- Order IDs are stored strictly as one-way per-tenant hashes (`order_id_hash`); zero plaintext order IDs.

CREATE TABLE IF NOT EXISTS orders (
    order_row_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    workspace_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    upload_id TEXT,
    order_id_hash TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT 'amazon',
    site TEXT NOT NULL DEFAULT 'US',
    country_code TEXT NOT NULL DEFAULT 'US',
    order_status TEXT NOT NULL DEFAULT 'Shipped',
    ordered_at TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id) ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES monitored_products(product_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_orders_tenant_ws_prod
    ON orders(tenant_id, workspace_id, product_id, ordered_at);

CREATE INDEX IF NOT EXISTS idx_orders_upload
    ON orders(tenant_id, workspace_id, upload_id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_tenant_ws_hash
    ON orders(tenant_id, workspace_id, order_id_hash);
