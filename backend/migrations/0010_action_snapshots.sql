-- Migration 0010: Immutable handoff baseline snapshots for per-action effect attribution (G3 Batch 2).
-- Every handoff freezes the exact (product_id, theme_id) baseline rate, rating, sample size,
-- and representative voice IDs so post-launch attribution never drifts as new reviews arrive.

CREATE TABLE IF NOT EXISTS action_handoff_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    action_id TEXT NOT NULL UNIQUE REFERENCES action_items(action_id),
    product_id TEXT NOT NULL,
    theme_id TEXT,
    baseline_rate_pct REAL,
    baseline_avg_rating REAL,
    baseline_samples INTEGER NOT NULL DEFAULT 0 CHECK (baseline_samples >= 0),
    quote_ids_json TEXT NOT NULL DEFAULT '[]',
    confirmed_cause_note TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_action_handoff_snapshots_tenant_action
    ON action_handoff_snapshots (tenant_id, workspace_id, action_id);
