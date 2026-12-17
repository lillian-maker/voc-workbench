-- Public collection job queue & ingestion receipt table (tenant-scoped, idempotent).
-- Bridges onboarding triggers and DIH/controlled-test batch ingestion into redacted `voices`.

CREATE TABLE IF NOT EXISTS collection_jobs (
    job_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    source_system TEXT NOT NULL DEFAULT 'dih',
    product_ids_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'queued_pending_dih'
        CHECK (status IN ('queued_pending_dih', 'submitted', 'running', 'completed', 'failed')),
    ingested_count INTEGER NOT NULL DEFAULT 0 CHECK (ingested_count >= 0),
    duplicate_skipped_count INTEGER NOT NULL DEFAULT 0 CHECK (duplicate_skipped_count >= 0),
    pii_rejected_count INTEGER NOT NULL DEFAULT 0 CHECK (pii_rejected_count >= 0),
    error_message TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_collection_jobs_tenant_status
    ON collection_jobs (tenant_id, workspace_id, status, created_at);
