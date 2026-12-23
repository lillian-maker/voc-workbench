-- Migration 0014: Persist Workspace L1-L4 Expert Data Authorization Toggles
CREATE TABLE IF NOT EXISTS workspace_expert_auth (
    tenant_id TEXT NOT NULL,
    workspace_id TEXT NOT NULL,
    l1_summary INTEGER NOT NULL DEFAULT 1,
    l2_quotes_metrics INTEGER NOT NULL DEFAULT 1,
    l3_product_matrix INTEGER NOT NULL DEFAULT 1,
    l4_auto_effect_sync INTEGER NOT NULL DEFAULT 1,
    updated_by TEXT,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (tenant_id, workspace_id)
);
