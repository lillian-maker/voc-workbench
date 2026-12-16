-- ============================================================================
-- 0005: Connector provenance, sync cursors, encrypted credentials, mail-relay
--       routes, and Amazon Ads search-term rows (B4: Amazon buyer-message relay,
--       Amazon Ads, eDesk).
-- ============================================================================

-- Links each connector-ingested voice to the connection that produced it, so a
-- "delete all data" disconnect removes exactly that connection's records and a
-- re-sync updates instead of duplicating. external_ref_hash is a keyed hash: raw
-- ticket ids, message ids, and order ids never land here.
CREATE TABLE IF NOT EXISTS connector_records (
    record_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    connection_id TEXT NOT NULL REFERENCES oauth_connections(connection_id),
    connector TEXT NOT NULL,
    stream TEXT NOT NULL,
    external_ref_hash TEXT NOT NULL,
    -- Keyed hashes that link turns of one conversation (relay buyer alias, eDesk ticket)
    -- and a message to its order, without keeping the alias or the order number.
    thread_ref_hash TEXT,
    order_ref_hash TEXT,
    voice_id TEXT NOT NULL REFERENCES voices(voice_id),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (tenant_id, connection_id, stream, external_ref_hash)
);

CREATE INDEX IF NOT EXISTS idx_connector_records_conn
    ON connector_records (tenant_id, workspace_id, connection_id);

CREATE TABLE IF NOT EXISTS connector_sync_state (
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    connection_id TEXT NOT NULL REFERENCES oauth_connections(connection_id),
    stream TEXT NOT NULL,
    cursor_value TEXT,
    last_synced_at TIMESTAMP,
    PRIMARY KEY (tenant_id, connection_id, stream)
);

-- Tokens are stored only as KMS envelopes; oauth_connections.kms_token_ref points here.
CREATE TABLE IF NOT EXISTS connector_credentials (
    connection_id TEXT PRIMARY KEY REFERENCES oauth_connections(connection_id),
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    encrypted_access_token TEXT NOT NULL,
    encrypted_refresh_token TEXT,
    expires_at REAL NOT NULL,
    scopes_json TEXT NOT NULL DEFAULT '[]',
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Pre-authentication routing index for inbound relay mail: the envelope
-- recipient carries an HMAC-signed route token, and this is the only lookup
-- that runs before the tenant is known.
CREATE TABLE IF NOT EXISTS mail_relay_routes (
    route_token TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    connection_id TEXT NOT NULL REFERENCES oauth_connections(connection_id),
    region TEXT NOT NULL CHECK (region IN ('na', 'eu', 'fe')),
    inbound_address TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked')),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    revoked_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_mail_relay_routes_conn
    ON mail_relay_routes (tenant_id, connection_id);

CREATE TABLE IF NOT EXISTS ad_report_jobs (
    report_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    connection_id TEXT NOT NULL REFERENCES oauth_connections(connection_id),
    profile_id TEXT NOT NULL,
    report_type TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'completed', 'failed', 'cancelled')),
    poll_attempts INTEGER NOT NULL DEFAULT 0 CHECK (poll_attempts >= 0),
    failure_reason TEXT,
    rows_loaded INTEGER NOT NULL DEFAULT 0 CHECK (rows_loaded >= 0),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_ad_report_jobs_conn
    ON ad_report_jobs (tenant_id, workspace_id, connection_id, status);

-- Advertising search terms are shopper queries plus spend/conversion metrics,
-- not buyer voices, so they live in a structured table rather than voices.
CREATE TABLE IF NOT EXISTS ad_search_term_rows (
    row_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id),
    workspace_id TEXT NOT NULL,
    connection_id TEXT NOT NULL REFERENCES oauth_connections(connection_id),
    profile_id TEXT NOT NULL,
    report_id TEXT NOT NULL,
    ad_product TEXT NOT NULL,
    report_date TEXT NOT NULL,
    campaign_id TEXT NOT NULL,
    campaign_name TEXT,
    ad_group_id TEXT NOT NULL,
    ad_group_name TEXT,
    keyword_id TEXT NOT NULL DEFAULT '',
    keyword_text TEXT,
    match_type TEXT,
    targeting TEXT,
    search_term_redacted TEXT NOT NULL,
    search_term_hash TEXT NOT NULL,
    impressions INTEGER NOT NULL DEFAULT 0 CHECK (impressions >= 0),
    clicks INTEGER NOT NULL DEFAULT 0 CHECK (clicks >= 0),
    cost REAL NOT NULL DEFAULT 0,
    -- Sponsored Products attribute over 7 days, Sponsored Brands over 14.
    purchases INTEGER NOT NULL DEFAULT 0,
    sales REAL NOT NULL DEFAULT 0,
    units_sold INTEGER NOT NULL DEFAULT 0,
    attribution_window_days INTEGER NOT NULL DEFAULT 7,
    currency TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (tenant_id, connection_id, ad_product, report_date, campaign_id, ad_group_id, keyword_id, search_term_hash)
);

CREATE INDEX IF NOT EXISTS idx_ad_search_term_rows_term
    ON ad_search_term_rows (tenant_id, workspace_id, search_term_hash, report_date);
