-- ============================================================================
-- 0007: Workspace onboarding preferences & collection trigger state (D15)
-- ============================================================================

CREATE TABLE IF NOT EXISTS workspace_onboarding (
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    own_product_id TEXT REFERENCES monitored_products(product_id),
    primary_goal TEXT NOT NULL DEFAULT 'safety_rating'
        CHECK (primary_goal IN ('safety_rating', 'returns_service', 'competitor_selling_points', 'effect_review')),
    default_role TEXT NOT NULL DEFAULT '老板',
    collection_status TEXT NOT NULL DEFAULT 'queued_pending_b6',
    collection_note TEXT,
    completed_at TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (tenant_id, workspace_id)
);
