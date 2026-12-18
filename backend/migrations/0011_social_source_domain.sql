-- Migration 0011: Widen source_domain CHECK constraints on public_raw_cache, voices, and evidences
-- to include 'social' (aligning with onboarding.ingest_collection_batch and D06 Reddit ingestion).
-- Uses SQLite's 12-step table-rebuild procedure with foreign_keys disabled during swap so existing
-- rows and child foreign-key tables (evidences, label_results, connector_records) remain intact.

PRAGMA foreign_keys = OFF;

BEGIN TRANSACTION;

DROP TABLE IF EXISTS public_raw_cache_new_0011;
CREATE TABLE public_raw_cache_new_0011 (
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

INSERT INTO public_raw_cache_new_0011 (
    cache_key, platform, site, external_id, source_domain,
    payload_redacted_json, fetched_at, expires_at, etag
)
SELECT
    cache_key, platform, site, external_id, source_domain,
    payload_redacted_json, fetched_at, expires_at, etag
FROM public_raw_cache;

DROP TABLE public_raw_cache;
ALTER TABLE public_raw_cache_new_0011 RENAME TO public_raw_cache;

CREATE INDEX IF NOT EXISTS idx_public_raw_cache_expires
    ON public_raw_cache (expires_at);

DROP TABLE IF EXISTS voices_new_0011;
CREATE TABLE voices_new_0011 (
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

INSERT INTO voices_new_0011 (
    voice_id, tenant_id, workspace_id, product_id, source_domain,
    platform, site, country_code, source_lang, locale,
    occurred_at, rating, is_own_product, is_vine, journey_node,
    content_redacted, translated_zh, translated_en,
    pii_redacted_at, pii_findings_count, dedup_hash, created_at
)
SELECT
    voice_id, tenant_id, workspace_id, product_id, source_domain,
    platform, site, country_code, source_lang, locale,
    occurred_at, rating, is_own_product, is_vine, journey_node,
    content_redacted, translated_zh, translated_en,
    pii_redacted_at, pii_findings_count, dedup_hash, created_at
FROM voices;

DROP TABLE voices;
ALTER TABLE voices_new_0011 RENAME TO voices;

CREATE INDEX IF NOT EXISTS idx_voices_tenant_product
    ON voices (tenant_id, workspace_id, product_id, source_domain);

DROP TABLE IF EXISTS evidences_new_0011;
CREATE TABLE evidences_new_0011 (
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

INSERT INTO evidences_new_0011 (
    evidence_id, tenant_id, workspace_id, voice_id, product_id,
    source_domain, source_platform, source_url, fetched_at,
    source_lang, locale, is_own_product, content_redacted,
    translated_zh, translated_en, pii_redacted_at, created_at
)
SELECT
    evidence_id, tenant_id, workspace_id, voice_id, product_id,
    source_domain, source_platform, source_url, fetched_at,
    source_lang, locale, is_own_product, content_redacted,
    translated_zh, translated_en, pii_redacted_at, created_at
FROM evidences;

DROP TABLE evidences;
ALTER TABLE evidences_new_0011 RENAME TO evidences;

CREATE INDEX IF NOT EXISTS idx_evidences_tenant_voice
    ON evidences (tenant_id, workspace_id, voice_id);

COMMIT;

PRAGMA foreign_keys = ON;
