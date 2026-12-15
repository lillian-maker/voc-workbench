---
name: meltwater-sub-platform-etl-plan
description: Meltwater 子平台独立 ETL 拆分方案 — 将 stg_meltwater_voc 混合表拆分为6个子平台独立表（Instagram/TikTok/YouTube/Pinterest/Facebook/新闻媒体），同时针对 Reddit 和 Twitter/X 数据质量问题制定补采路线。面向工程师和数据负责人。
title: Meltwater 子平台独立 ETL 完整方案
doc_type: plan
module: voc-data-engineering
topic: meltwater-sub-platform-etl
status: ready-to-execute
created: 2026-08-07
updated: 2026-08-07
owner: self
---

# Meltwater 子平台独立 ETL 完整方案

---

## 一、背景：为什么现在是混合表？

`stg_meltwater_voc`（75,291行）把 Instagram/TikTok/YouTube/Reddit/Twitter/Pinterest/新闻 **全部混在一张表**。  
原因很简单：最初是把 Meltwater 当成一个整体数据源，没有意识到里面包含了功能差异极大的子平台。

这导致了三个问题：
1. **分析失真**：Instagram 帖文（100% 有正文）和 Twitter（90% 无内容）混在一起，质量指标被拉平
2. **无法独立门禁**：Reddit 和 Twitter 的大量无效记录（账号已删/帖子已删）混入打标，产生噪声标签
3. **AIPL 错误归类**：TikTok 评论是 L1（使用体验），但现在全部归 I（调研兴趣）——这是错的

---

## 二、数据现状：基于真实分析的子平台全景

> **数据来源**：`system_data/voc_data/meltwater/Meltwater_*.xlsx`（223,415 行原始数据）

| 子平台 | 原始行数 | 有效VOC行数 | 有效率 | 正确AIPL | 决策 |
|---|---|---|---|---|---|
| **Instagram** | 55,736 | 55,731 | **100%** | L3（UGC推荐）| ✅ 独立建表 |
| **TikTok** | 15,718 | 15,718 | **100%** | L1/L3（使用体验+推荐）| ✅ 独立建表 |
| **YouTube** | 18,287 | 18,286 | **100%** | I/L1（调研+体验）| ✅ 独立建表 |
| **Pinterest** | 8,751 | 8,751 | **100%** | I（调研兴趣）| ✅ 独立建表 |
| **Facebook** | 380 | 374 | **98%** | L3（品牌互动）| ✅ 合入现有 stg_facebook_post |
| **新闻媒体** | 58,942 | 58,171 | **99%** | A（认知）| ✅ 独立建表（已过滤噪声）|
| Reddit（Meltwater）| 20,006 | 4 | **0%** | A/I | ❌ 丢弃+补采（已有直采 ETL）|
| Twitter/X | 40,043 | 813 | **2%** | A/I | ❌ 丢弃（API 限制导致正文缺失）|
| Blog/Forum | 5,248 | 5,248 | **100%** | I | ⚠️ 保留在通用表 |

**关键结论**：
- **Instagram/TikTok/YouTube/Pinterest** 质量优秀，值得独立建表做精细分析
- **Reddit 在 Meltwater 中几乎无效**（帖子被删/账号不存在），但我们有独立 Reddit 直采 ETL，不需要 Meltwater 这份
- **Twitter/X 在 Meltwater 中文本缺失率 90%**，Meltwater 无法爬取推文正文（API 限制），低优先级

---

## 三、目标架构：拆分后的表结构

### 现有（Before）
```
stg_meltwater_voc（75,291行，全平台混合）
```

### 目标（After）
```
stg_instagram_meltwater   （~55,000行，纯 Instagram 社媒帖子）
stg_tiktok_meltwater      （~15,700行，纯 TikTok 视频/评论）
stg_youtube_meltwater     （~18,300行，YouTube 视频/讨论）
stg_pinterest_meltwater   （~8,750行，Pinterest 图文）
stg_news_voc              （~58,000行，母婴相关新闻，过滤噪声后）
stg_meltwater_voc         （保留，存放 Blog/Forum/Other 等长尾）

+ Facebook 数据合入现有 stg_facebook_post（~370行增量）
```

### 为什么保留 stg_meltwater_voc？

Blog/Forum/Other 类型（~5,000行）价值中等，维持现有表即可，无需再拆。

---

## 四、执行 TODO（原子化，可独立验收）

### 阶段 A：数据库建表 + 拆分 SQL（Day 1）

**A-01：建立 stg_instagram_meltwater 表**
```sql
CREATE TABLE IF NOT EXISTS stg_instagram_meltwater (
    doc_id          TEXT PRIMARY KEY,
    category        TEXT NOT NULL,           -- 暖奶器/吸奶器/消毒器
    published_at    TIMESTAMPTZ NOT NULL,
    review_date     DATE NOT NULL,
    url             TEXT,
    content_type    TEXT,                    -- social post / repost / video
    author_name     TEXT,
    author_handle   TEXT,
    voc_text        TEXT NOT NULL,           -- 组装后正文（100% 有值）
    hashtags        TEXT,
    sentiment       TEXT,                    -- 正向/负向/中性
    language        TEXT,
    country_code    CHAR(2),
    engagement_total REAL,                   -- 互动量（点赞+评论+分享）
    spu_id          TEXT,                    -- SPU 桥接
    voc_category    TEXT,
    is_own_brand    BOOLEAN,
    aipl_node       TEXT DEFAULT 'L3',       -- 正确：L3（分享/推荐）
    quality_tier    TEXT,                    -- A/B/C/D 质量评级
    loaded_at       TIMESTAMPTZ DEFAULT NOW()
);
-- 索引
CREATE INDEX IF NOT EXISTS idx_igm_date     ON stg_instagram_meltwater(review_date);
CREATE INDEX IF NOT EXISTS idx_igm_spu      ON stg_instagram_meltwater(spu_id);
CREATE INDEX IF NOT EXISTS idx_igm_sentiment ON stg_instagram_meltwater(sentiment);
COMMENT ON TABLE stg_instagram_meltwater IS 'Instagram VOC（来自Meltwater监听），~55K行，100% 有效正文，AIPL=L3';
```

**A-02：建立 stg_tiktok_meltwater 表**（结构同上，注意 aipl_node）
```sql
-- 结构与 stg_instagram_meltwater 相同，修改：
-- aipl_node TEXT DEFAULT 'L1'  -- TikTok 主要是使用体验/开箱评测
-- COMMENT：'TikTok VOC（来自Meltwater监听），~15.7K行，100% 有效正文，AIPL=L1'
```

**A-03：建立 stg_youtube_meltwater 表**（aipl_node = 'I'，评测类）

**A-04：建立 stg_pinterest_meltwater 表**（aipl_node = 'I'，调研兴趣）

**A-05：建立 stg_news_voc 表**（aipl_node = 'A'，品牌认知）
```sql
CREATE TABLE IF NOT EXISTS stg_news_voc (
    doc_id          TEXT PRIMARY KEY,
    category        TEXT NOT NULL,
    published_at    TIMESTAMPTZ NOT NULL,
    review_date     DATE NOT NULL,
    url             TEXT,
    source_name     TEXT,                    -- 媒体名称（Yahoo/NewsBreak等）
    source_domain   TEXT,
    voc_text        TEXT,                    -- 命中句子（新闻核心内容）
    sentiment       TEXT,
    language        TEXT,
    country_code    CHAR(2),
    product_keywords_matched TEXT[],         -- 命中的产品关键词
    aipl_node       TEXT DEFAULT 'A',        -- 认知阶段
    is_noise_filtered BOOLEAN DEFAULT FALSE, -- 是否经过噪声过滤
    loaded_at       TIMESTAMPTZ DEFAULT NOW()
);
```

---

### 阶段 B：ETL 拆分脚本（Day 2-3）

**B-01：编写 `16_meltwater_platform_splitter.py`**

核心逻辑：
```python
PLATFORM_RULES = {
    'instagram': {
        'domain_contains': ['instagram.com'],
        'target_table': 'stg_instagram_meltwater',
        'aipl_node': 'L3',
        'min_valid_text_rate': 0.99,  # 质量门禁：99%必须有文本
    },
    'tiktok': {
        'domain_contains': ['tiktok.com'],
        'target_table': 'stg_tiktok_meltwater',
        'aipl_node': 'L1',
        'min_valid_text_rate': 0.99,
    },
    'youtube': {
        'domain_contains': ['youtube.com'],
        'target_table': 'stg_youtube_meltwater',
        'aipl_node': 'I',
        'min_valid_text_rate': 0.99,
    },
    'pinterest': {
        'domain_contains': ['pinterest.com', 'pin.it'],
        'target_table': 'stg_pinterest_meltwater',
        'aipl_node': 'I',
        'min_valid_text_rate': 0.99,
    },
    'news': {
        'content_type_contains': ['news article'],
        'domain_not_in': NOISE_DOMAINS,  # 已有黑名单
        'target_table': 'stg_news_voc',
        'aipl_node': 'A',
        'require_product_kw': True,      # 必须含产品关键词
    },
    'facebook': {
        'domain_contains': ['facebook.com'],
        'target_table': 'stg_facebook_post',  # 合入现有表
        'aipl_node': 'L3',
    },
    # Reddit/Twitter：直接丢弃（Meltwater中无效）
    'drop_reddit': {'domain_contains': ['reddit.com'], 'action': 'drop'},
    'drop_twitter': {'domain_contains': ['twitter.com', 'x.com'], 'action': 'drop'},
}
```

质量验收在脚本内嵌：
```python
def validate_split_result(platform_name, target_table, expected_min_rows, expected_text_rate):
    """每个平台拆分完成后立即验证"""
    actual_rows = db_query(f"SELECT COUNT(*) FROM {target_table}")
    text_rate = db_query(f"SELECT COUNT(*) * 1.0 / NULLIF(COUNT(*),0) FROM {target_table} WHERE voc_text IS NOT NULL")
    assert actual_rows >= expected_min_rows, f"{platform_name}: 行数不足"
    assert text_rate >= expected_text_rate, f"{platform_name}: 文本率低于预期"
```

**B-02：更新 `03_stg_to_fact_voc_raw.py` 接入新表**

在现有的 7 个 stg 表 UNION 逻辑中，新增：
```python
NEW_STG_TABLES = [
    ('stg_instagram_meltwater', 'instagram_meltwater', 'L3'),
    ('stg_tiktok_meltwater',    'tiktok_meltwater',    'L1'),
    ('stg_youtube_meltwater',   'youtube_meltwater',   'I'),
    ('stg_pinterest_meltwater', 'pinterest_meltwater', 'I'),
    ('stg_news_voc',            'news_media',           'A'),
]
# 注意：原有 stg_meltwater_voc 改为只存 Blog/Forum/Other，继续保留
```

---

### 阶段 C：数据质量验收（Day 4）

**C-01：行数验收**

| 目标表 | 预期行数 | 允许误差 |
|---|---|---|
| stg_instagram_meltwater | ≥ 55,000 | ±500 |
| stg_tiktok_meltwater | ≥ 15,000 | ±200 |
| stg_youtube_meltwater | ≥ 18,000 | ±200 |
| stg_pinterest_meltwater | ≥ 8,500 | ±200 |
| stg_news_voc | ≥ 55,000（过滤后）| ±2,000 |
| stg_meltwater_voc（Blog/Forum/Other）| ≥ 4,000 | ±500 |

**C-02：文本率验收**（各表 voc_text 非空率）
- Instagram/TikTok/YouTube/Pinterest：≥ 99%
- 新闻媒体：≥ 95%（含命中句子）

**C-03：AIPL 节点验收**
```sql
SELECT source_name, aipl_node, COUNT(*) 
FROM fact_voc_raw 
WHERE source_name IN ('instagram_meltwater','tiktok_meltwater','youtube_meltwater','pinterest_meltwater')
GROUP BY 1,2;
-- 期望：每个平台只有一个对应的 aipl_node
```

**C-04：与原 stg_meltwater_voc 的行数连续性检查**
```sql
-- 原有 75,291 行应该被完全分配，无遗漏
SELECT 
    (SELECT COUNT(*) FROM stg_meltwater_voc)           AS remaining,
    (SELECT COUNT(*) FROM stg_instagram_meltwater)     AS instagram,
    (SELECT COUNT(*) FROM stg_tiktok_meltwater)        AS tiktok,
    (SELECT COUNT(*) FROM stg_youtube_meltwater)       AS youtube,
    (SELECT COUNT(*) FROM stg_pinterest_meltwater)     AS pinterest,
    (SELECT COUNT(*) FROM stg_news_voc)                AS news,
    -- 合计应 ≈ 原始 223,415 * 治理留存率
    75291 AS original_total;
```

**C-05：重打标需求分析**
- 原来 `stg_meltwater_voc` 中的 Instagram/TikTok/YouTube/Pinterest 记录在 `voc_labeled` 里的 aipl_node 是 'I'
- 拆分后这些记录需要在 `voc_labeled` 中更新 aipl_node（Instagram→L3，TikTok→L1/L3，YouTube→I）
- **这需要一次增量 ETL 更新，而不是全量重打标**

```sql
-- 更新现有 voc_labeled 中来自 Meltwater 的记录的 aipl_node
UPDATE voc_labeled SET aipl_node = 'L3'
WHERE source_name = 'meltwater' 
AND voc_id IN (
    SELECT voc_id FROM voc_labeled WHERE voc_text IS NOT NULL 
    -- 后续通过 stg_instagram_meltwater 关联更新
);
```

---

### 阶段 D：Reddit 和 Twitter/X 补采方案（独立 Phase，非本次）

**结论：Meltwater 的 Reddit/Twitter 数据不可用，原因是平台限制而非治理问题。**

| 平台 | Meltwater 问题 | 替代方案 | 优先级 |
|---|---|---|---|
| Reddit | 帖子已删/账号已删，文本缺失率 99.9%（真实情况，非Meltwater问题）| 已有独立 Reddit 直采 ETL（`stg_reddit_post`）✅ | 不需要补 |
| Twitter/X | Meltwater 无法爬取推文正文（Twitter API 2023 年已限制）| 使用 Twitter v2 API（付费，$100/月），或 Apify 第三方采集 | 低优先级 |

---

### 阶段 E：更新文档（Day 5）

**E-01：更新 `system_data/voc_data/PLATFORM-OVERVIEW.md`**
- 更新 ETL 状态：Instagram/TikTok/YouTube/Pinterest 标记为"已拆分独立表"
- 更新行数

**E-02：更新 `system_data/CLAUDE.md`**
- 在"关键表速查"中新增 5 个子平台表

**E-03：更新 `docs/INDEX.md` 数据工程章节**

**E-04：更新 `docs/workflows/workflow-voc-new-data-intake-sop.md`**
- Meltwater 新数据接入后的拆分步骤

---

## 五、为什么可以做（可行性分析）

### 技术可行性

| 条件 | 状态 |
|---|---|
| 原始数据中已有 `source_name`/`source_domain` 平台标识字段 | ✅ 100% 有值 |
| Instagram/TikTok/YouTube/Pinterest 文本质量 100% | ✅ 直接可用 |
| 现有 ETL 脚本（15_meltwater_governance.py）可改造 | ✅ 架构清晰 |
| 数据库已有 PostgreSQL 连接 | ✅ 运行中 |
| 现有 fact_voc_raw 管道支持新增 stg 表 | ✅ UNION 扩展 |

### 数据量预估（拆分后新增到 fact_voc_raw）

| 子平台 | 有效行数 | 去重后预估 | 注 |
|---|---|---|---|
| Instagram | 55,731 | ~45,000 | 有一定重复 |
| TikTok | 15,718 | ~14,000 | |
| YouTube | 18,286 | ~16,000 | |
| Pinterest | 8,751 | ~8,000 | |
| 新闻媒体 | 58,171 | ~40,000 | 噪声过滤后 |
| **新增合计** | — | **~123,000** | `fact_voc_raw` 从 476万 → ~488万 |

### 打标成本预估

```
新增 ~123,000 条记录 × DeepSeek 打标
  = 123,000 / 500（每批）× $0.0003/批
  ≈ $0.07（极低）
  
时间：123,000 / 500 = 246批 / 20并发 ≈ 12分钟
```

---

## 六、风险与约束

| 风险 | 等级 | 处理方式 |
|---|---|---|
| 原 `stg_meltwater_voc` 被 Superset 直接引用 | 中 | 先检查 `configs/superset/superset-dataset-chart-matrix-*.csv`，如有引用改为 JOIN 新表 |
| AIPL 节点更新影响现有 BI 指标 | 中 | 先在 staging 验证，新增字段不改旧字段 |
| 新增 ~12万条打标成本 | 低 | 约 $0.07，可忽略 |
| Twitter/X 90% 无文本，丢弃后丢失数据 | 低 | 这些记录本就无法打标，丢弃合理 |

---

## 七、关联文档

- 原始数据：`system_data/voc_data/meltwater/Meltwater_*.xlsx`
- 现有 ETL：`system_data/main_dim/etl/15_meltwater_governance.py`
- 平台全景：`system_data/voc_data/PLATFORM-OVERVIEW.md`
- 数据接入 SOP：`docs/workflows/workflow-voc-new-data-intake-sop.md`
- 数据工程指南：`system_data/CLAUDE.md`
