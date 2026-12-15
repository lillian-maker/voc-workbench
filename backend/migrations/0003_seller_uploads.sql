-- ============================================================================
-- 0003: Seller CSV uploads (approval-period Amazon exports and seller tables)
-- ============================================================================

CREATE TABLE IF NOT EXISTS seller_uploads (
    upload_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    dataset_code TEXT NOT NULL,
    filename_redacted TEXT NOT NULL,
    accepted_rows INTEGER NOT NULL DEFAULT 0 CHECK (accepted_rows >= 0),
    rejected_rows INTEGER NOT NULL DEFAULT 0 CHECK (rejected_rows >= 0),
    stripped_columns_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'imported' CHECK (status IN ('imported', 'withdrawn')),
    uploaded_by TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    withdrawn_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_seller_uploads_tenant
    ON seller_uploads (tenant_id, workspace_id, dataset_code);

CREATE TABLE IF NOT EXISTS seller_table_rows (
    row_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    upload_id TEXT NOT NULL REFERENCES seller_uploads(upload_id),
    dataset_code TEXT NOT NULL,
    sku TEXT,
    payload_json TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_seller_table_rows_upload
    ON seller_table_rows (tenant_id, workspace_id, upload_id);
