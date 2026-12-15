---
name: voc-sop-facebook
description: Facebook 品牌主页帖子 VOC 入库 SOP。source_id=6（旧残缺）/ source_id=28（全量补录）。xlsx/csv 格式。
doc_type: ingestion-sop
platform: facebook
source_id: "6 (旧残缺) / 28 (全量)"
status: pending-execution
priority: P1
created: 2026-08-09
---

# SOP-06 Facebook 品牌主页帖子入库说明书

---

## 1. 平台角色定位

- **数据来源**：Facebook 品牌主页后台导出的帖子数据（含视频、图文帖）
- **业务价值**：品牌官方 Facebook 发帖的用户互动数据（评论数/分享/反应），反映品牌内容触达与粉丝声量
- **AIPL 位置**：I（兴趣层）
- **当前缺口**：269 条已入库（source_id=6），原始文件含 18,030 条，缺口 17,761 条
- **注意**：Facebook 数据是品牌**自营帖子**的统计数据，不含用户个人帖子或评论正文（仅含 `Data comment` 汇总字段）

---

## 2. 数据存储位置

```
system_data/voc_data/raw/facebook/
├── 2025_FB帖子.xlsx   ← 16,683 行（最大文件）
├── 2025_FB视频.xlsx   ← 264 行
├── 2026_FB帖子.csv    ← 915 行
└── 2026_FB视频.xlsx   ← 168 行
```

**总行数**：18,030 条

---

## 3. 原始字段说明

**重要说明**：Facebook 帖子数据与其他平台 VOC 有本质区别：
- **不含用户评论正文**（仅有 `Comments` 数量统计）
- **不含用户反馈文本**（仅有 `Reactions` 数量）
- 主要文本字段：`Title`（帖子标题）和 `Description`（帖子描述）

这意味着 **Facebook 品牌帖的 `voc_text` 是品牌发布的内容，不是用户生成的 VOC**。

**入库策略**：品牌帖内容本身有价值（了解品牌宣传重点、用户关注产品），全量入库，在打标时使用特殊标注。

---

## 4. 原始字段 → stg 表字段映射

**stg 表**：`stg_facebook_post`（已存在，确认字段）

| xlsx/csv 字段 | stg 字段 | 类型 | 说明 |
|---|---|---|---|
| `Post ID` | `post_id` | text PRIMARY KEY | **业务主键**，数字字符串，18位 |
| `Page ID` | `page_id` | text | Facebook 主页 ID |
| `Page name` | `page_name` | text | 主页名称 |
| `Title` | `post_title` | text | 帖子标题（VOC 文本来源之一）|
| `Description` | `post_description` | text | 帖子描述（VOC 文本来源之一）|
| `Caption type` | `caption_type` | text | 字幕类型 |
| `Publish time` | `published_at` | timestamptz | 发布时间（格式：MM/DD/YYYY HH:MM）|
| `Date` | `review_date` | date | 日期（格式：MM/DD/YYYY）|
| `Post type` | `post_type` | text | Photos/Video/Status |
| `Permalink` | `post_url` | text | 帖子链接 |
| `Reactions` | `reactions_count` | int | 反应数 |
| `Comments` | `comments_count` | int | 评论数（数量，非正文）|
| `Shares` | `shares_count` | int | 分享数 |
| `Data comment` | `data_comment` | text | 备注（通常为空）|
| — | `source_file` | text | 文件名 |

**业务主键（唯一约束）**：
```sql
UNIQUE (post_id)
```

---

## 5. stg → fact_voc_raw 字段映射

| fact_voc_raw 字段 | 来源 | 值 |
|---|---|---|
| `source_id` | 常量 | `28`（全量新入）|
| `source_name` | 常量 | `'facebook_brand'` |
| `source_file` | stg.source_file | |
| `voc_text` | COALESCE(post_title, '') + ' ' + COALESCE(post_description, '') | 品牌帖内容 |
| `language_code` | 常量 | `'en'`（Momcozy 主要英文运营）|
| `review_date` | stg.review_date | |
| `author_masked` | stg.page_name | 品牌主页名（非个人用户）|
| `source_type` | 常量 | `'social_post'` |
| `data_source` | 常量 | `'facebook.com'` |
| `source_payload` | JSON | `{post_type, reactions, comments_count, shares}` |

---

## 6. 数据质量过滤规则

1. `post_title IS NULL AND post_description IS NULL` → 跳过（无内容帖子）
2. `LENGTH(TRIM(COALESCE(post_title,'') || ' ' || COALESCE(post_description,''))) < 5` → 跳过
3. `published_at IS NULL AND Date IS NULL` → 跳过
4. `post_id IS NULL` → 跳过

**日期解析注意**：Facebook 导出的 `Publish time` 格式为 `MM/DD/YYYY HH:MM`，`Date` 格式为 `MM/DD/YYYY`，需手动解析（不是标准 ISO 格式）。

---

## 7. 入库步骤（全量）

```
步骤 1：读取 4 个文件
  - 2025_FB帖子.xlsx（16,683 行）
  - 2025_FB视频.xlsx（264 行）
  - 2026_FB帖子.csv（915 行）
  - 2026_FB视频.xlsx（168 行）

步骤 2：统一日期格式
  published_at: 解析 "MM/DD/YYYY HH:MM" → timestamptz
  review_date:  解析 "MM/DD/YYYY" → date
  (2026_FB帖子.csv 中 Date 字段可能已是其他格式，需检查)

步骤 3：拼接 voc_text
  voc_text = TRIM(COALESCE(Title,'') + ' ' + COALESCE(Description,''))

步骤 4：INSERT INTO stg_facebook_post ... ON CONFLICT (post_id) DO NOTHING

步骤 5：INSERT INTO fact_voc_raw (source_id=28, ...) 
  SELECT ... FROM stg_facebook_post WHERE post_id NOT IN (已在库)
  ON CONFLICT DO NOTHING

步骤 6：验证
  SELECT count(*) FROM fact_voc_raw WHERE source_id=28;
  -- 预期：~18,030 条
```

---

## 8. 增量更新 SOP（每月）

```
触发条件：每月导出新帖子数据
步骤：
1. 新文件命名规范：voc_data/raw/facebook/YYYY_FB帖子.xlsx 或 YYYY_FB视频.xlsx
2. INSERT ON CONFLICT (post_id) DO NOTHING（自动去重）
3. 验证新增行数
```

---

## 9. 与 Meltwater Facebook（source_id=14）的关系

| 维度 | source_id=28（本 SOP）| source_id=14（Meltwater）|
|---|---|---|
| 数据来源 | 品牌自有后台导出 | Meltwater API 监听 |
| 内容类型 | 品牌发帖内容 | 可能含转发/提及内容 |
| 评论正文 | ❌ 无用户评论正文 | ✅ 部分含用户帖 |
| 覆盖范围 | 仅 Momcozy 官方主页 | 所有提及 Momcozy 的公开内容 |
| 互动数据 | ✅ 详细（反应/评论数/分享）| 部分有 |

两者独立存储，分析时可合并作为 Facebook 渠道整体观察。
