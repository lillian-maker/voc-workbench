---
name: voc-sop-meltwater
description: Meltwater 全量 VOC 入库 SOP。558,031 条待入库，按 source.domain 路由到 source_id 8-19，拆分为 12 个子平台 stg 表。
doc_type: ingestion-sop
platform: meltwater
source_id: "8-19"
status: pending-execution
priority: P0
created: 2026-08-09
---

# SOP-04 Meltwater 全量入库说明书（P0 最高优先级）

---

## 1. 平台角色定位

- **数据来源**：Meltwater 社媒监听平台导出的 JSON 批次文件
- **业务价值**：覆盖 Instagram/Twitter/Reddit/YouTube/TikTok/Pinterest/新闻/博客等 12 个子平台的社媒声量，是目前最大的未入库数据集
- **AIPL 位置**：I（兴趣层）为主，部分 A（认知层）
- **核心问题**：当前全部 75,282 条混合存储为 `source_name='meltwater'`，子平台信息丢失
- **当前缺口**：558,031 条待入库（现有 75,282 混合数据不迁移，新批次全走子平台路由）

---

## 2. 数据存储位置

```
system_data/voc_data/meltwater/
├── exports_20260520/           ← 2026-05 原始批次（4个 JSON）
│   ├── pump_core_3months.json     86,911 条
│   ├── warmer_3months.json        119,112 条
│   ├── sterilizer_3months.json    16,789 条
│   └── pump_secondary_3months.json（含子集）
├── exports/
│   ├── backfill_20260101_20260220_pump_secondary/
│   │   └── 吸奶器_batch1_17860010_*.json   （backfill 批次）
│   └── round_20260604_backfill_20260101_20260221/
│       ├── 暖奶器_batch1_17774638_*.json   79,768 条
│       └── 吸奶器_batch1_17774723_*.json   43,708 条
└── exports2608/                ← 2026-08 最新批次（~150+ 个分片 JSON）
    ├── 吸奶器_18512801_*.json      约 1,000-3,000 条/文件
    ├── 暖奶器_batch1_*.json        64,787 条
    ├── 奶瓶清洗器_*.json
    ├── 消毒器_*.json
    ├── 通用母婴_*.json
    ├── Willow_*.json
    └── Elvie_*.json

总去重记录数：558,031（按 Meltwater id 字段去重）
```

---

## 3. Meltwater JSON 数据结构

每个 JSON 文件顶层结构：

```json
{
  "documents": [
    {
      "id": "MzFPnD2vuwq0RcoRuXuPcAzs4Sk",   // Meltwater 内部 ID（业务主键）
      "external_id": null,                      // 平台原始 ID（部分平台有）
      "url": "https://ie.pinterest.com/pin/...",
      "published_date": "2026-03-10T15:31:35.000Z",
      "content": {
        "body": "评论/帖子正文",
        "title": "标题",
        "hashtags": ["tag1", "tag2"]
      },
      "source": {
        "domain": "pinterest.com",              // 🔑 平台路由依据
        "id": "social:pinterest",
        "type": "social network",               // social network / online news / blog / forum / reviews
        "name": "Pinterest"
      },
      "author": {
        "handle": "momcozy",
        "name": "Momcozy",
        "profile_url": "..."
      },
      "enrichments": {
        "language_code": "en",
        "sentiment": "positive",
        "keyphrases": ["..."],
        "named_entities": [...]
      },
      "metrics": {
        "engagement": {
          "likes": null,
          "comments": null,
          "shares": 1,
          "total": 1
        }
      }
    }
  ],
  "request": { "count": 86911, "status": "FINISHED" }
}
```

---

## 4. 子平台路由规则（domain → source_id）

```python
DOMAIN_TO_SOURCE_ID = {
    # 主流社媒
    "instagram.com":   8,   # meltwater_instagram
    "twitter.com":     9,   # meltwater_twitter
    "x.com":           9,   # meltwater_twitter（同平台）
    "reddit.com":      10,  # meltwater_reddit
    "youtube.com":     11,  # meltwater_youtube
    "tiktok.com":      12,  # meltwater_tiktok
    "pinterest.com":   13,  # meltwater_pinterest
    "facebook.com":    14,  # meltwater_facebook
}

# source.type 路由（domain 匹配不到时使用）
TYPE_TO_SOURCE_ID = {
    "online news":     15,  # meltwater_news
    "blog":            16,  # meltwater_blog
    "forum":           17,  # meltwater_forum
    "reviews":         18,  # meltwater_review
    # 其余全部归入 other
    "_default":        19,  # meltwater_other
}
```

**路由逻辑（优先级）**：
1. 先检查 `source.domain` 是否在 DOMAIN_TO_SOURCE_ID
2. 未匹配则检查 `source.type`
3. 两者都未匹配 → `source_id=19`（meltwater_other）

---

## 5. stg 表设计（11 张新建表，共同结构）

以 `stg_meltwater_instagram` 为例，其余 10 张结构相同，只有表名和注释不同：

```sql
CREATE TABLE stg_meltwater_instagram (
    meltwater_id    text PRIMARY KEY,          -- Meltwater id 字段
    external_id     text,                       -- 平台原始 ID（部分有）
    url             text NOT NULL,              -- 帖子/评论链接
    published_date  timestamptz NOT NULL,       -- 发布时间
    review_date     date GENERATED ALWAYS AS (published_date::date) STORED,
    voc_text        text NOT NULL,              -- content.body（主文本）
    voc_title       text,                       -- content.title（标题）
    hashtags        text[],                     -- content.hashtags
    language_code   text,                       -- enrichments.language_code
    sentiment_mw    text,                       -- enrichments.sentiment（Meltwater 预测）
    author_handle   text,                       -- author.handle
    author_name     text,                       -- author.name
    likes           int,                        -- metrics.engagement.likes
    comments_count  int,                        -- metrics.engagement.comments
    shares          int,                        -- metrics.engagement.shares
    source_domain   text,                       -- source.domain
    source_type     text,                       -- source.type
    search_topic    text,                       -- 从文件名推断（吸奶器/暖奶器等）
    batch_file      text,                       -- 源文件名
    ingested_at     timestamptz DEFAULT now()
);
```

**11 张 stg 表**：
- `stg_meltwater_instagram`（source_id=8）
- `stg_meltwater_twitter`（source_id=9）
- `stg_meltwater_reddit`（source_id=10）
- `stg_meltwater_youtube`（source_id=11）
- `stg_meltwater_tiktok`（source_id=12）
- `stg_meltwater_pinterest`（source_id=13）
- `stg_meltwater_facebook`（source_id=14）
- `stg_meltwater_news`（source_id=15）
- `stg_meltwater_blog`（source_id=16）
- `stg_meltwater_forum`（source_id=17）
- `stg_meltwater_review`（source_id=18）
- `stg_meltwater_other`（source_id=19）

---

## 6. stg → fact_voc_raw 字段映射（所有 Meltwater 子平台通用）

| fact_voc_raw 字段 | 来源 | 值 |
|---|---|---|
| `source_id` | 按路由规则 | 8-19 |
| `source_name` | 按 source_id | 如 `'meltwater_instagram'` |
| `source_file` | stg.batch_file | JSON 文件名 |
| `voc_text` | stg.voc_text | content.body（核心文本）|
| `voc_text_secondary` | stg.voc_title | content.title（辅助标题）|
| `language_code` | stg.language_code | enrichments.language_code |
| `review_date` | stg.review_date | published_date 转 date |
| `author_masked` | stg.author_handle | 社媒 handle（非敏感）|
| `source_type` | 常量 | `'social'`（新闻用 `'social_post'`）|
| `data_source` | stg.source_domain | 如 `instagram.com` |
| `source_payload` | JSON 序列化 | 存 sentiment/keyphrases/engagement |

---

## 7. 数据质量过滤规则

1. `content.body IS NULL OR TRIM(content.body) = ''` → 跳过
2. `LENGTH(content.body) < 10` → 跳过（极短内容无打标价值）
3. `published_date IS NULL` → 跳过
4. `enrichments.language_code NOT IN ('en','fr','de','es','ja','zh')` → 标记但仍入库（不过滤，语言字段记录即可）
5. 广告内容过滤（可选）：`content.body LIKE '%sponsored%'` 或 Meltwater 标记 `custom.funded_content_status IS NOT NULL`

---

## 8. 入库步骤（全量）

```
步骤 1：DDL - 建立 12 张 stg_meltwater_* 表

步骤 2：扫描所有 JSON 文件
  - exports_20260520/*.json
  - exports/backfill_*/*.json  
  - exports/round_*/*.json
  - exports2608/*.json
  总文件数：~140 个

步骤 3：逐文件处理
  for each json_file:
    for each document in json_file["documents"]:
      1. 提取 id（业务主键）
      2. 过滤空文本
      3. 按 domain/type 路由到目标 stg 表
      4. INSERT INTO stg_meltwater_{platform} ... ON CONFLICT (meltwater_id) DO NOTHING

步骤 4：从 stg 批量写入 fact_voc_raw
  for source_id in range(8, 20):
    INSERT INTO fact_voc_raw (...) 
    SELECT ... FROM stg_meltwater_{platform}
    WHERE meltwater_id NOT IN (已入库记录)
    ON CONFLICT DO NOTHING

步骤 5：验证
  SELECT source_id, source_name, count(*) 
  FROM fact_voc_raw 
  WHERE source_id BETWEEN 8 AND 19 
  GROUP BY source_id, source_name;
  
  -- 预期：
  -- source_id=8  (instagram): ~119,000
  -- source_id=9  (twitter):   ~106,000
  -- source_id=10 (reddit):    ~62,900
  -- source_id=11 (youtube):   ~50,700
  -- source_id=12 (tiktok):    ~34,000
  -- source_id=13 (pinterest): ~23,600
  -- source_id=15 (news):      ~139,000
  -- ...
```

---

## 9. 增量更新 SOP（按需/月度）

```
触发条件：Meltwater 新导出 JSON 批次放入 exports2608/ 或新目录

步骤：
1. 新建目录（如 exports2609/）放入新 JSON 文件
2. 扫描新目录中的 JSON 文件
3. 按 meltwater_id 去重（stg 表 ON CONFLICT DO NOTHING）
4. 只有新 id 才插入 stg → fact_voc_raw
5. 记录本次入库的 batch 目录名到 ingestion_watermark
```

**Meltwater 批次重叠说明**：
- 不同批次文件（如 backfill 和 main batch）可能包含相同 meltwater_id
- stg 层 PRIMARY KEY (meltwater_id) 保证去重，无需担心重复入库

---

## 10. 关键注意事项

1. **最大数据集**：558,031 条是本次入库最大单一来源，建议分批处理（每批 50,000 条）
2. **语言多样性**：Meltwater 数据含英/法/德/西/日文，language_code 来自 enrichments 字段，质量较好
3. **情感预判**：Meltwater 已有 sentiment（positive/neutral/negative），存入 source_payload，打标时可作为辅助参考，但不能替代 VOC 标签打标
4. **竞品内容**：search_topic 字段（从文件名提取如 `Elvie`/`Willow`）标记竞品专题，全部入库
5. **历史 source_id=4 不动**：已有 75,282 条 meltwater 混合数据保留原样，不迁移到子平台 source_id
