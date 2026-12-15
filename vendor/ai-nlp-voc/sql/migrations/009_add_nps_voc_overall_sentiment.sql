-- Business-data migration 009: Add nps_voc_overall_sentiment to voc_labeled
-- This file is deliberately outside /migrations, which is reserved for the
-- isolated voc_labeling_service control-plane database (001-008).
-- 对应功能迭代：docs/product/feature-nps-voc-overall-sentiment-design.md
-- 可重复执行（幂等）；仅在业务库写入获得独立授权后执行。
-- 必须由 psql 在 autocommit 模式执行，不得包裹在 BEGIN/COMMIT 中：
-- CREATE INDEX CONCURRENTLY 不能在事务块内运行。

DO $$
BEGIN
    IF to_regclass('public.voc_labeled') IS NULL THEN
        RAISE EXCEPTION 'Required business table public.voc_labeled does not exist';
    END IF;
END $$;

ALTER TABLE public.voc_labeled
    ADD COLUMN IF NOT EXISTS nps_voc_overall_sentiment TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'voc_labeled_nps_sentiment_check'
          AND conrelid = 'public.voc_labeled'::regclass
          AND contype = 'c'
    ) THEN
        ALTER TABLE public.voc_labeled
            ADD CONSTRAINT voc_labeled_nps_sentiment_check
            CHECK (nps_voc_overall_sentiment IN (
                '强烈推荐', '喜欢', '一般', '不喜欢', '强烈不推荐'
            ) OR nps_voc_overall_sentiment IS NULL)
            NOT VALID;
    END IF;
END $$;

ALTER TABLE public.voc_labeled
    VALIDATE CONSTRAINT voc_labeled_nps_sentiment_check;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_voc_labeled_nps_sentiment
    ON public.voc_labeled (nps_voc_overall_sentiment)
    WHERE nps_voc_overall_sentiment IS NOT NULL;

SELECT
    column_name,
    data_type,
    is_nullable
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name = 'voc_labeled'
  AND column_name = 'nps_voc_overall_sentiment';
