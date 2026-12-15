-- ETL Upsert Pattern for voc_labeled (replaces destructive TRUNCATE)
-- Run AFTER staging validation passes

-- Step 1: Create staging table
-- CREATE TABLE voc_labeled_staging (LIKE voc_labeled INCLUDING ALL);

-- Step 2: Import into staging (via etl_to_postgres.py --target voc_labeled_staging)

-- Step 3: Validate staging counts
-- SELECT 'staging', COUNT(*) FROM voc_labeled_staging
-- UNION ALL
-- SELECT 'production', COUNT(*) FROM voc_labeled;

-- Step 4: Upsert from staging to production
-- INSERT INTO voc_labeled
-- SELECT * FROM voc_labeled_staging
-- ON CONFLICT (voc_id) DO UPDATE SET
--   voc_tags = EXCLUDED.voc_tags,
--   persona_tags = EXCLUDED.persona_tags,
--   dominant_sentiment = EXCLUDED.dominant_sentiment,
--   aipl_node = EXCLUDED.aipl_node,
--   quality_score = EXCLUDED.quality_score,
--   quality_tier = EXCLUDED.quality_tier,
--   labeled_at = EXCLUDED.labeled_at,
--   snapshot_id = EXCLUDED.snapshot_id;

-- Step 5: Drop staging
-- DROP TABLE voc_labeled_staging;

-- Rollback (before Step 4): just drop staging table
-- Rollback (after Step 4): DELETE FROM voc_labeled WHERE snapshot_id = '<staging_id>';
