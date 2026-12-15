---
name: voc-ingestion-ddl-checklist
description: 执行全量入库前必须完成的数据库 DDL 变更清单。包括 source_id 约束扩展、新 stg 表建立、dim_platform 注册。
doc_type: ingestion-ddl
status: pending-execution
priority: P0
created: 2026-08-09
---

# DDL 变更清单（入库前执行）

> **执行顺序严格按照以下编号，不可乱序。**
> 所有 SQL 在执行前确认 Docker 容器 `ai_video_pg` 运行中。

---

## Step 0.1：扩展 source_id CHECK 约束

**背景**：当前约束已在恢复过程中被 DROP，需重建并扩展范围。

```sql
-- 验证当前状态（应该没有约束）
SELECT conname FROM pg_constraint 
WHERE conrelid = 'fact_voc_raw'::regclass AND conname LIKE '%source_id%';

-- 新建扩展约束（覆盖 1-38）
ALTER TABLE fact_voc_raw 
ADD CONSTRAINT fact_voc_raw_source_id_check 
CHECK (source_id BETWEEN 1 AND 38);

-- 同时恢复 source_name NOT NULL
ALTER TABLE fact_voc_raw ALTER COLUMN source_id SET NOT NULL;
```

---

## Step 0.2：注册新平台到 dim_platform 表

```sql
-- 查看 dim_platform 当前结构
SELECT * FROM dim_platform LIMIT 1;

-- 如果 dim_platform 有 platform_id 列，则注册：
-- （根据实际列结构调整）
INSERT INTO dim_platform (platform_id, platform_name, category_l1, category_l2, status)
VALUES
  ('meltwater_instagram', 'Meltwater - Instagram', '社媒', 'Instagram', 'active'),
  ('meltwater_twitter',   'Meltwater - Twitter/X', '社媒', 'Twitter',   'active'),
  ('meltwater_reddit',    'Meltwater - Reddit',    '社媒', 'Reddit',    'active'),
  ('meltwater_youtube',   'Meltwater - YouTube',   '视频', 'YouTube',   'active'),
  ('meltwater_tiktok',    'Meltwater - TikTok',    '视频', 'TikTok',    'active'),
  ('meltwater_pinterest', 'Meltwater - Pinterest', '社媒', 'Pinterest', 'active'),
  ('meltwater_facebook',  'Meltwater - Facebook',  '社媒', 'Facebook',  'active'),
  ('meltwater_news',      'Meltwater - 新闻媒体',  '媒体', '新闻',      'active'),
  ('meltwater_blog',      'Meltwater - 博客',      '媒体', '博客',      'active'),
  ('meltwater_forum',     'Meltwater - 论坛',      '社媒', '论坛',      'active'),
  ('meltwater_review',    'Meltwater - 评测站',    '评测', '评测站',    'active'),
  ('meltwater_other',     'Meltwater - 其他',      '其他', '其他',      'active'),
  ('reddit_comment',      'Reddit - 评论',         '社媒', 'Reddit',    'active'),
  ('tiktok_deshi',        'TikTok - 得时平台',     '视频', 'TikTok',    'active'),
  ('tiktok_tikhub',       'TikTok - TikHub直采',   '视频', 'TikTok',    'active'),
  ('youtube_tikhub',      'YouTube - TikHub直采',  '视频', 'YouTube',   'active'),
  ('reddit_tikhub',       'Reddit - TikHub直采',   '社媒', 'Reddit',    'active'),
  ('twitter_tikhub',      'Twitter - TikHub直采',  '社媒', 'Twitter',   'active'),
  ('xhs_tikhub',          '小红书 - TikHub直采',   '社媒', '小红书',    'pending'),
  ('yuqing',              '舆情监控平台',           '舆情', '舆情工单',  'active'),
  ('facebook_brand',      'Facebook - 品牌主页',    '社媒', 'Facebook',  'active'),
  ('instagram_brand',     'Instagram - 品牌主页',   '社媒', 'Instagram', 'active'),
  -- Zendesk 按渠道拆分（Zendesk 是客服系统，真实来源是各业务平台）
  ('zendesk_amazon',      'Zendesk - Amazon工单',   '电商', 'Amazon',    'active'),
  ('zendesk_shopify',     'Zendesk - 独立站',       '电商', 'Shopify',   'active'),
  ('zendesk_tmall',       'Zendesk - 天猫',         '电商', '天猫',      'active'),
  ('zendesk_jd',          'Zendesk - 京东',         '电商', '京东',      'active'),
  ('zendesk_tiktok',      'Zendesk - TikTok Shop',  '电商', 'TikTok',    'active'),
  ('zendesk_walmart',     'Zendesk - Walmart',      '电商', 'Walmart',   'active'),
  ('zendesk_offline',     'Zendesk - 线下',         '线下', '线下',      'active'),
  ('zendesk_other',       'Zendesk - 其他电商',     '电商', '其他',      'active'),
  ('zendesk_unknown',     'Zendesk - 渠道待排查',   '电商', '未知',      'review')
ON CONFLICT DO NOTHING;
```

---

## Step 0.3：新建 Meltwater 子平台 stg 表（12 张）

以下为统一模板，实际执行时替换 `{platform}` 和注释：

```sql
-- 示例：stg_meltwater_instagram
CREATE TABLE IF NOT EXISTS stg_meltwater_instagram (
    meltwater_id     text PRIMARY KEY,
    external_id      text,
    url              text NOT NULL,
    published_date   timestamptz NOT NULL,
    review_date      date,
    voc_text         text NOT NULL,
    voc_title        text,
    hashtags         text[],
    language_code    text,
    sentiment_mw     text,
    author_handle    text,
    author_name      text,
    likes            int,
    comments_count   int,
    shares           int,
    source_domain    text,
    source_type      text,
    search_topic     text,
    batch_file       text,
    ingested_at      timestamptz DEFAULT now()
);

-- 对以下 11 张表执行相同 DDL：
-- stg_meltwater_twitter
-- stg_meltwater_reddit
-- stg_meltwater_youtube
-- stg_meltwater_tiktok
-- stg_meltwater_pinterest
-- stg_meltwater_facebook
-- stg_meltwater_news
-- stg_meltwater_blog
-- stg_meltwater_forum
-- stg_meltwater_review
-- stg_meltwater_other
```

---

## Step 0.4：新建 stg_tiktok_deshi_voc

```sql
CREATE TABLE IF NOT EXISTS stg_tiktok_deshi_voc (
    doc_id          text PRIMARY KEY,
    video_id        text NOT NULL,
    video_url       text NOT NULL,
    brand_account   text,
    voc_text        text NOT NULL,
    author_id       text,
    author_name     text,
    likes_count     int,
    review_date     date NOT NULL,
    published_at    timestamptz,
    source_folder   text,
    source_file     text,
    ingested_at     timestamptz DEFAULT now()
);
```

---

## Step 0.5：新建 stg_yuqing_voc

```sql
CREATE TABLE IF NOT EXISTS stg_yuqing_voc (
    yuqing_id        text PRIMARY KEY,
    source_url       text,
    yuqing_category  text,
    title            text,
    content_summary  text,
    product_category text,
    issue_category   text,
    content_type     text,
    relevance        text,
    views_count      int,
    engagement_count int,
    sentiment_manual text,
    priority_level   text,
    source_platform  text,
    country_code     text,
    author_name      text,
    follower_count   bigint,
    review_date      date,
    published_at     timestamptz,
    handle_status    text,
    source_file      text,
    ingested_at      timestamptz DEFAULT now()
);
```

---

## Step 0.6：验证 DDL 执行结果

```sql
-- 确认约束
SELECT conname, pg_get_constraintdef(oid) 
FROM pg_constraint 
WHERE conrelid = 'fact_voc_raw'::regclass;

-- 确认新 stg 表存在
SELECT tablename FROM pg_tables 
WHERE schemaname='public' AND tablename LIKE 'stg_meltwater_%'
ORDER BY tablename;

-- 确认 stg_tiktok_deshi_voc 和 stg_yuqing_voc 存在
SELECT tablename FROM pg_tables 
WHERE tablename IN ('stg_tiktok_deshi_voc', 'stg_yuqing_voc');

-- 确认 dim_platform 注册
SELECT count(*) FROM dim_platform;
```

---

## 执行前检查清单

```
□ Docker 容器 ai_video_pg 运行状态：docker ps | grep ai_video_pg
□ 连接测试：PGPASSWORD=REDACTED psql -h localhost -p 5432 -U voc_bi -d voc_bi -c "SELECT 1"
□ 当前 fact_voc_raw 行数记录（执行前）：SELECT count(*) FROM fact_voc_raw;
□ Step 0.1 ~ 0.6 全部执行成功
□ 开始 SOP-04（Meltwater）入库
```
