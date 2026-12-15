-- C-05: tag_feedback 表 + 相关视图 (Phase 8)
-- 在 voc_bi database 中执行
-- psql -h localhost -U superset -d voc_bi -f tag_feedback_schema.sql

-- 1. 反馈主表
CREATE TABLE IF NOT EXISTS tag_feedback (
    feedback_id   SERIAL PRIMARY KEY,
    review_id     VARCHAR(120) NOT NULL,
    tag_id        VARCHAR(60)  NOT NULL,
    feedback_type VARCHAR(20)  NOT NULL
                  CHECK (feedback_type IN ('wrong','useful','missing','unclear')),
    dept          VARCHAR(80),
    annotator     VARCHAR(80),
    feedback_date TIMESTAMP    NOT NULL DEFAULT NOW(),
    comment       TEXT,
    data_source   VARCHAR(60),
    tag_cn        VARCHAR(120)
);

CREATE INDEX IF NOT EXISTS idx_tf_tag_id        ON tag_feedback (tag_id);
CREATE INDEX IF NOT EXISTS idx_tf_feedback_type ON tag_feedback (feedback_type);
CREATE INDEX IF NOT EXISTS idx_tf_dept          ON tag_feedback (dept);
CREATE INDEX IF NOT EXISTS idx_tf_date          ON tag_feedback (feedback_date);

-- 2. 低有效性标签视图（wrong_rate ≥ 20%，≥5条反馈）
CREATE OR REPLACE VIEW v_low_validity_tags AS
SELECT
    tag_id,
    MAX(tag_cn)                                                         AS tag_cn,
    COUNT(*)                                                            AS total_feedback,
    COUNT(*) FILTER (WHERE feedback_type = 'wrong')                     AS wrong_count,
    COUNT(*) FILTER (WHERE feedback_type = 'useful')                    AS useful_count,
    COUNT(*) FILTER (WHERE feedback_type = 'missing')                   AS missing_count,
    COUNT(*) FILTER (WHERE feedback_type = 'unclear')                   AS unclear_count,
    ROUND(
        COUNT(*) FILTER (WHERE feedback_type = 'wrong')::NUMERIC
        / NULLIF(COUNT(*), 0) * 100, 1
    )                                                                   AS wrong_rate_pct,
    MAX(feedback_date)                                                  AS last_feedback_at
FROM tag_feedback
GROUP BY tag_id
HAVING COUNT(*) >= 5
ORDER BY wrong_rate_pct DESC;

-- 3. 部门反馈汇总视图
CREATE OR REPLACE VIEW v_dept_feedback_summary AS
SELECT
    dept,
    COUNT(DISTINCT review_id)                                          AS reviewed_records,
    COUNT(*)                                                           AS total_feedback,
    COUNT(*) FILTER (WHERE feedback_type = 'wrong')                    AS wrong_count,
    COUNT(*) FILTER (WHERE feedback_type = 'useful')                   AS useful_count,
    ROUND(
        COUNT(*) FILTER (WHERE feedback_type = 'wrong')::NUMERIC
        / NULLIF(COUNT(*), 0) * 100, 1
    )                                                                  AS wrong_rate_pct,
    MAX(feedback_date)                                                 AS last_feedback_at
FROM tag_feedback
GROUP BY dept
ORDER BY total_feedback DESC;

-- 4. 月度标签健康视图（月度演进触发依据）
CREATE OR REPLACE VIEW v_monthly_tag_health AS
SELECT
    DATE_TRUNC('month', feedback_date)                                 AS month,
    tag_id,
    MAX(tag_cn)                                                        AS tag_cn,
    COUNT(*)                                                           AS total_feedback,
    ROUND(
        COUNT(*) FILTER (WHERE feedback_type = 'wrong')::NUMERIC
        / NULLIF(COUNT(*), 0) * 100, 1
    )                                                                  AS wrong_rate_pct,
    CASE
        WHEN ROUND(COUNT(*) FILTER (WHERE feedback_type='wrong')::NUMERIC
             / NULLIF(COUNT(*),0)*100,1) >= 30 THEN '需字典Review'
        WHEN ROUND(COUNT(*) FILTER (WHERE feedback_type='wrong')::NUMERIC
             / NULLIF(COUNT(*),0)*100,1) >= 20 THEN '需关注'
        ELSE '正常'
    END                                                                AS health_status
FROM tag_feedback
GROUP BY DATE_TRUNC('month', feedback_date), tag_id
HAVING COUNT(*) >= 3
ORDER BY month DESC, wrong_rate_pct DESC;

-- 5. 验证写入
INSERT INTO tag_feedback (review_id, tag_id, feedback_type, dept, annotator, comment, tag_cn)
VALUES ('SETUP_TEST_001', 'TAG_SETUP_TEST', 'useful', '系统初始化', 'system', 'Phase 8 表结构验证', '测试标签')
ON CONFLICT DO NOTHING;

SELECT 'tag_feedback OK, rows: ' || COUNT(*) FROM tag_feedback;
SELECT 'v_low_validity_tags OK, rows: ' || COUNT(*) FROM v_low_validity_tags;
