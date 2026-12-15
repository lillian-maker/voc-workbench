-- ============================================================================
-- 0002: Report data appeals (P6: appeal within 72 hours of report delivery)
-- ============================================================================

CREATE TABLE IF NOT EXISTS report_appeals (
    appeal_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    report_id TEXT NOT NULL REFERENCES reports(report_id),
    reason_redacted TEXT NOT NULL CHECK (length(trim(reason_redacted)) > 0),
    status TEXT NOT NULL DEFAULT 'submitted'
        CHECK (status IN ('submitted', 'accepted', 'rejected', 'resolved')),
    submitted_by TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_report_appeals_report
    ON report_appeals (tenant_id, workspace_id, report_id);
