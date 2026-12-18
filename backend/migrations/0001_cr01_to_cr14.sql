-- Customer Voice Workbench (VOC) Migration 0001: CR-01 through CR-14
-- Standard ANSI/PostgreSQL-compatible DDL that executes cleanly on SQLite 3.24+ and PostgreSQL 12+.
-- Idempotent: safe to re-run without dropping existing data.

-- ============================================================================
-- 1. Tenants & Users (Multi-tenant core)
-- ============================================================================

CREATE TABLE IF NOT EXISTS tenants (
    tenant_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    name TEXT NOT NULL,
    subscription_tier TEXT NOT NULL DEFAULT 'starter'
        CHECK (subscription_tier IN ('starter', 'growth', 'enterprise')),
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'suspended', 'deleted')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    email_hash TEXT NOT NULL,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'operator', 'viewer', 'internal_ops')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_users_tenant_workspace
    ON users (tenant_id, workspace_id);

-- ============================================================================
-- 2. Monitored Products (CR-06: 1 own + 10 competitor slots)
-- ============================================================================

CREATE TABLE IF NOT EXISTS monitored_products (
    product_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    parent_own_product_id TEXT REFERENCES monitored_products(product_id),
    slot_index INTEGER NOT NULL DEFAULT 0 CHECK (slot_index BETWEEN 0 AND 10),
    is_own_product INTEGER NOT NULL DEFAULT 0 CHECK (is_own_product IN (0, 1)),
    platform TEXT NOT NULL,
    site TEXT NOT NULL,
    country_code TEXT NOT NULL,
    external_sku_or_asin TEXT NOT NULL,
    title TEXT NOT NULL,
    category TEXT,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'archived')),
    last_synced_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (
        (is_own_product = 1 AND slot_index = 0)
        OR (is_own_product = 0 AND slot_index BETWEEN 1 AND 10)
    )
);

CREATE INDEX IF NOT EXISTS idx_monitored_products_tenant
    ON monitored_products (tenant_id, workspace_id, is_own_product);

-- ============================================================================
-- 3. Global Public Raw Cache (CR-06: Global read-only, 24h TTL, NO tenant_id)
-- ============================================================================

CREATE TABLE IF NOT EXISTS public_raw_cache (
    cache_key TEXT PRIMARY KEY,
    platform TEXT NOT NULL,
    site TEXT NOT NULL,
    external_id TEXT NOT NULL,
    source_domain TEXT NOT NULL CHECK (source_domain IN ('review', 'qa', 'ai_visibility', 'social')),
    payload_redacted_json TEXT NOT NULL,
    fetched_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP NOT NULL,
    etag TEXT
);

CREATE INDEX IF NOT EXISTS idx_public_raw_cache_expires
    ON public_raw_cache (expires_at);

-- ============================================================================
-- 4. OAuth Connections (CR-08: Tenant-scoped, KMS encrypted token ref)
-- ============================================================================

CREATE TABLE IF NOT EXISTS oauth_connections (
    connection_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    shop_account_id TEXT NOT NULL,
    kms_token_ref TEXT NOT NULL,
    refresh_lock_token TEXT,
    scopes_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'connected'
        CHECK (status IN ('connected', 'expired', 'revoked', 'pending_review', 'disconnected')),
    disconnect_policy TEXT NOT NULL DEFAULT 'retain_redacted'
        CHECK (disconnect_policy IN ('retain_redacted', 'purge_all')),
    last_refreshed_at TIMESTAMP,
    disconnected_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_oauth_connections_tenant
    ON oauth_connections (tenant_id, workspace_id, platform);

-- ============================================================================
-- 5. Voices & Evidences (CR-01 / CR-11: All 8 domains + PII-first fields)
-- ============================================================================

CREATE TABLE IF NOT EXISTS voices (
    voice_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    product_id TEXT NOT NULL REFERENCES monitored_products(product_id),
    source_domain TEXT NOT NULL CHECK (
        source_domain IN (
            'review', 'order', 'return', 'buyer_message',
            'service_ticket', 'fulfillment', 'ai_visibility', 'qa', 'social'
        )
    ),
    platform TEXT NOT NULL,
    site TEXT NOT NULL,
    country_code TEXT NOT NULL,
    source_lang TEXT NOT NULL DEFAULT 'en',
    locale TEXT NOT NULL DEFAULT 'en-US',
    occurred_at TIMESTAMP NOT NULL,
    rating REAL,
    is_own_product INTEGER NOT NULL DEFAULT 0 CHECK (is_own_product IN (0, 1)),
    is_vine INTEGER NOT NULL DEFAULT 0 CHECK (is_vine IN (0, 1)),
    journey_node TEXT,
    content_redacted TEXT NOT NULL,
    translated_zh TEXT,
    translated_en TEXT,
    pii_redacted_at TIMESTAMP NOT NULL,
    pii_findings_count INTEGER NOT NULL DEFAULT 0 CHECK (pii_findings_count >= 0),
    dedup_hash TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_voices_tenant_product
    ON voices (tenant_id, workspace_id, product_id, source_domain);

CREATE TABLE IF NOT EXISTS evidences (
    evidence_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    voice_id TEXT NOT NULL REFERENCES voices(voice_id),
    product_id TEXT NOT NULL REFERENCES monitored_products(product_id),
    source_domain TEXT NOT NULL CHECK (
        source_domain IN (
            'review', 'order', 'return', 'buyer_message',
            'service_ticket', 'fulfillment', 'ai_visibility', 'qa', 'social'
        )
    ),
    source_platform TEXT NOT NULL,
    source_url TEXT,
    fetched_at TIMESTAMP NOT NULL,
    source_lang TEXT NOT NULL DEFAULT 'en',
    locale TEXT NOT NULL DEFAULT 'en-US',
    is_own_product INTEGER NOT NULL DEFAULT 0 CHECK (is_own_product IN (0, 1)),
    content_redacted TEXT NOT NULL,
    translated_zh TEXT,
    translated_en TEXT,
    pii_redacted_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_evidences_tenant_voice
    ON evidences (tenant_id, workspace_id, voice_id);

-- ============================================================================
-- 6. Theme Trees & Subcluster Versions (CR-11: Dual-layer + N5 frozen centroids)
-- ============================================================================

CREATE TABLE IF NOT EXISTS theme_trees (
    theme_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    layer TEXT NOT NULL CHECK (layer IN ('core', 'explore', 'certified')),
    parent_id TEXT REFERENCES theme_trees(theme_id),
    name_cn TEXT NOT NULL,
    name_en TEXT NOT NULL,
    definition TEXT NOT NULL,
    dept_owner TEXT NOT NULL,
    risk_level TEXT NOT NULL DEFAULT 'P2' CHECK (risk_level IN ('P0', 'P1', 'P2', 'P3')),
    gate_status TEXT NOT NULL DEFAULT 'draft'
        CHECK (gate_status IN ('draft', 'passed', 'failed', 'deprecated')),
    confidence_floor REAL NOT NULL DEFAULT 0.70
        CHECK (confidence_floor >= 0.0 AND confidence_floor <= 1.0),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_theme_trees_tenant_layer
    ON theme_trees (tenant_id, workspace_id, layer);

CREATE TABLE IF NOT EXISTS subcluster_versions (
    subcluster_version_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    theme_id TEXT NOT NULL REFERENCES theme_trees(theme_id),
    subcluster_id TEXT NOT NULL,
    subcluster_version TEXT NOT NULL,
    label_cn TEXT NOT NULL,
    label_en TEXT NOT NULL,
    centroid_vector_json TEXT NOT NULL,
    frozen_quarter TEXT NOT NULL,
    is_frozen INTEGER NOT NULL DEFAULT 1 CHECK (is_frozen IN (0, 1)),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_subcluster_versions_tenant_theme
    ON subcluster_versions (tenant_id, workspace_id, theme_id, frozen_quarter);

-- ============================================================================
-- 7. Label Results (CR-04 / CR-11: 'rule' is NEVER countable!)
-- ============================================================================

CREATE TABLE IF NOT EXISTS label_results (
    label_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    voice_id TEXT NOT NULL REFERENCES voices(voice_id),
    theme_id TEXT NOT NULL REFERENCES theme_trees(theme_id),
    subcluster_id TEXT,
    subcluster_version TEXT,
    sentiment TEXT NOT NULL CHECK (sentiment IN ('positive', 'neutral', 'negative', 'mixed')),
    intensity INTEGER NOT NULL DEFAULT 1 CHECK (intensity BETWEEN 1 AND 5),
    intent TEXT,
    persona TEXT,
    confidence REAL NOT NULL CHECK (confidence >= 0.0 AND confidence <= 1.0),
    label_method TEXT NOT NULL CHECK (label_method IN ('model', 'human', 'rule')),
    is_countable INTEGER NOT NULL DEFAULT 1 CHECK (is_countable IN (0, 1)),
    model_version TEXT,
    api_route TEXT CHECK (api_route IN ('API1', 'API2', 'HUMAN', 'RULE')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (label_method <> 'rule' OR is_countable = 0)
);

CREATE INDEX IF NOT EXISTS idx_label_results_tenant_voice
    ON label_results (tenant_id, workspace_id, voice_id, theme_id);

-- ============================================================================
-- 8. Metric Snapshots (CR-11: 5-tuple decoupled from raw quotes)
-- ============================================================================

CREATE TABLE IF NOT EXISTS metric_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    object_id TEXT NOT NULL,
    time_window TEXT NOT NULL,
    value REAL NOT NULL,
    numerator REAL NOT NULL,
    denominator REAL NOT NULL CHECK (denominator >= 0.0),
    ci_low REAL NOT NULL,
    ci_high REAL NOT NULL,
    caliber TEXT NOT NULL,
    param_version TEXT NOT NULL,
    computed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_metric_snapshots_tenant_lookup
    ON metric_snapshots (tenant_id, workspace_id, metric_name, object_id, time_window);

-- ============================================================================
-- 9. Tracked Claims (CR-09: N3 continuous tracking, tier caps 10/30/100)
-- ============================================================================

CREATE TABLE IF NOT EXISTS tracked_claims (
    tracked_claim_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    claim_id TEXT NOT NULL,
    object_id TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    tier_cap INTEGER NOT NULL CHECK (tier_cap IN (10, 30, 100)),
    baseline_value REAL NOT NULL,
    latest_value REAL,
    alert_threshold_delta REAL NOT NULL DEFAULT 0.05,
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'triggered', 'paused', 'archived')),
    last_checked_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_tracked_claims_tenant
    ON tracked_claims (tenant_id, workspace_id, status);

-- ============================================================================
-- 10. Action Items (CR-10: 3-in-1 risk/improve/logistics/action)
-- ============================================================================

CREATE TABLE IF NOT EXISTS action_items (
    action_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    item_type TEXT NOT NULL CHECK (item_type IN ('risk', 'improve', 'logistics', 'action')),
    severity TEXT NOT NULL CHECK (severity IN ('P0', 'P1', 'P2', 'P3')),
    product_id TEXT NOT NULL REFERENCES monitored_products(product_id),
    theme_id TEXT REFERENCES theme_trees(theme_id),
    app_task_id TEXT UNIQUE,
    title TEXT NOT NULL,
    sla_due_at TIMESTAMP,
    launched_at TIMESTAMP,
    eval_method TEXT,
    effect_delta REAL,
    retest_schedule TEXT,
    reopen_count INTEGER NOT NULL DEFAULT 0 CHECK (reopen_count >= 0),
    is_relapsed INTEGER NOT NULL DEFAULT 0 CHECK (is_relapsed IN (0, 1)),
    status TEXT NOT NULL DEFAULT 'pending_handoff' CHECK (
        status IN (
            'pending_handoff', 'app_in_progress', 'launched_waiting',
            'improved', 'ineffective', 'uncertain', 'closed', 'relapsed'
        )
    ),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_action_items_tenant_status
    ON action_items (tenant_id, workspace_id, status, severity);

-- ============================================================================
-- 11. AI Visibility (CR-12: N10 30 frozen prompts x 4 platforms x 3 runs)
-- ============================================================================

CREATE TABLE IF NOT EXISTS ai_visibility_prompts (
    prompt_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    category TEXT NOT NULL CHECK (category IN ('buying', 'pain_point', 'comparison')),
    prompt_index INTEGER NOT NULL CHECK (prompt_index BETWEEN 1 AND 30),
    prompt_text TEXT NOT NULL,
    locale TEXT NOT NULL DEFAULT 'en-US',
    is_frozen INTEGER NOT NULL DEFAULT 1 CHECK (is_frozen IN (0, 1)),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ai_visibility_runs (
    run_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    product_id TEXT NOT NULL REFERENCES monitored_products(product_id),
    prompt_id TEXT NOT NULL REFERENCES ai_visibility_prompts(prompt_id),
    platform TEXT NOT NULL CHECK (
        platform IN ('chatgpt', 'perplexity', 'gemini', 'google_ai_overview')
    ),
    run_number INTEGER NOT NULL CHECK (run_number BETWEEN 1 AND 3),
    status TEXT NOT NULL DEFAULT 'completed'
        CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    started_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ai_visibility_answers (
    answer_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    run_id TEXT NOT NULL REFERENCES ai_visibility_runs(run_id),
    raw_answer_redacted TEXT NOT NULL,
    citation_urls_json TEXT NOT NULL DEFAULT '[]',
    brand_mentioned INTEGER NOT NULL DEFAULT 0 CHECK (brand_mentioned IN (0, 1)),
    brand_cited INTEGER NOT NULL DEFAULT 0 CHECK (brand_cited IN (0, 1)),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_ai_visibility_runs_tenant
    ON ai_visibility_runs (tenant_id, workspace_id, product_id, platform);

-- ============================================================================
-- 12. Expert Grants & Immutable Audit Logs (CR-13)
-- ============================================================================

CREATE TABLE IF NOT EXISTS expert_grants (
    grant_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    expert_id TEXT NOT NULL,
    level INTEGER NOT NULL CHECK (level BETWEEN 1 AND 4),
    decision_scope TEXT NOT NULL
        CHECK (decision_scope IN ('once', 'task', 'workspace', 'product', 'theme')),
    scope_ref_id TEXT NOT NULL,
    granted_by TEXT NOT NULL,
    granted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revoked_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_expert_grants_tenant_expert
    ON expert_grants (tenant_id, workspace_id, expert_id);

CREATE TABLE IF NOT EXISTS audit_logs (
    audit_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    workspace_id TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    actor_type TEXT NOT NULL CHECK (actor_type IN ('user', 'expert', 'system')),
    action TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id TEXT,
    grant_id TEXT,
    status TEXT NOT NULL CHECK (status IN ('allowed', 'denied', 'error')),
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_tenant_time
    ON audit_logs (tenant_id, workspace_id, created_at);

-- ============================================================================
-- 13. Claim Registry, Reports & App Artifact Pointers (CR-02/CR-03/CR-14)
-- ============================================================================

CREATE TABLE IF NOT EXISTS claim_registry (
    claim_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    snapshot_id TEXT REFERENCES metric_snapshots(snapshot_id),
    metric_name TEXT NOT NULL,
    object_id TEXT NOT NULL,
    time_window TEXT NOT NULL,
    value REAL NOT NULL,
    numerator REAL NOT NULL,
    denominator REAL NOT NULL CHECK (denominator >= 0.0),
    ci_low REAL NOT NULL,
    ci_high REAL NOT NULL,
    caliber TEXT NOT NULL,
    param_version TEXT NOT NULL,
    registered_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_claim_registry_tenant
    ON claim_registry (tenant_id, workspace_id, metric_name, object_id);

CREATE TABLE IF NOT EXISTS reports (
    report_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    template_code INTEGER NOT NULL CHECK (template_code BETWEEN 1 AND 8),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    title TEXT NOT NULL,
    claim_ids_json TEXT NOT NULL DEFAULT '[]',
    body_json TEXT NOT NULL DEFAULT '{}',
    nps_estimate_disclaimer TEXT,
    param_version TEXT NOT NULL,
    publish_status TEXT NOT NULL DEFAULT 'draft'
        CHECK (publish_status IN ('draft', 'published', 'failed', 'superseded')),
    app_artifact_pointer_id TEXT,
    published_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_reports_tenant_template
    ON reports (tenant_id, workspace_id, template_code, publish_status);

CREATE TABLE IF NOT EXISTS app_artifact_pointers (
    pointer_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    report_id TEXT NOT NULL REFERENCES reports(report_id),
    template_code INTEGER NOT NULL CHECK (template_code BETWEEN 1 AND 8),
    version INTEGER NOT NULL CHECK (version >= 1),
    param_version TEXT NOT NULL,
    synced_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================================
-- 14. Cost Ledger, Daily Query Quota, Price Catalog & Scheduled Builds (CR-05/CR-14)
-- ============================================================================

CREATE TABLE IF NOT EXISTS cost_ledger (
    ledger_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    job_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    cache_hit INTEGER NOT NULL DEFAULT 0 CHECK (cache_hit IN (0, 1)),
    cost_usd REAL NOT NULL DEFAULT 0.0 CHECK (cost_usd >= 0.0),
    budget_limit_usd REAL NOT NULL DEFAULT 10.0 CHECK (budget_limit_usd >= 0.0),
    circuit_breaker_tripped INTEGER NOT NULL DEFAULT 0 CHECK (circuit_breaker_tripped IN (0, 1)),
    credits_charged INTEGER NOT NULL DEFAULT 0 CHECK (credits_charged >= 0),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_cost_ledger_tenant
    ON cost_ledger (tenant_id, workspace_id, created_at);

CREATE TABLE IF NOT EXISTS query_quota_daily (
    quota_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    quota_date TEXT NOT NULL,
    query_count INTEGER NOT NULL DEFAULT 0 CHECK (query_count >= 0),
    daily_limit INTEGER NOT NULL DEFAULT 100 CHECK (daily_limit > 0),
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (tenant_id, workspace_id, quota_date)
);

CREATE TABLE IF NOT EXISTS price_catalog (
    sku_code TEXT PRIMARY KEY,
    item_category TEXT NOT NULL CHECK (item_category IN ('report', 'monitoring_tier', 'addon')),
    display_name TEXT NOT NULL,
    credits_price INTEGER NOT NULL DEFAULT 0 CHECK (credits_price >= 0),
    usd_cost_cap REAL NOT NULL DEFAULT 5.0 CHECK (usd_cost_cap >= 0.0),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS scheduled_builds (
    build_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    job_name TEXT NOT NULL,
    scheduled_at TIMESTAMP NOT NULL,
    completed_at TIMESTAMP,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'running', 'completed', 'failed', 'overdue')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_scheduled_builds_tenant_status
    ON scheduled_builds (tenant_id, workspace_id, status, scheduled_at);

-- Default internal launch price catalog (0 credits during internal launch, CR-05)
INSERT INTO price_catalog (sku_code, item_category, display_name, credits_price, usd_cost_cap)
VALUES
    ('report_template_1', 'report', 'New Product Opportunity List', 0, 5.0),
    ('report_template_2', 'report', 'Site Entry & Category Expansion Report', 0, 6.0),
    ('report_template_3', 'report', 'Monthly NPS & Competitor Benchmark Report', 0, 5.0),
    ('report_template_4', 'report', 'Competitor Dynamics & Sentiment Weekly', 0, 3.0),
    ('report_template_5', 'report', 'Selling Point Matrix & Listing Pack', 0, 4.0),
    ('report_template_6', 'report', 'Brand Mindshare & Social Sentiment Monthly', 0, 6.0),
    ('report_template_7', 'report', 'Quality Incident & Operations Monthly Review', 0, 5.0),
    ('report_template_8', 'report', 'AI Search Visibility Report (N10)', 0, 12.0)
ON CONFLICT (sku_code) DO NOTHING;
