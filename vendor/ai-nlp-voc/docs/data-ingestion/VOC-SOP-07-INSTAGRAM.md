---
name: voc-sop-instagram
description: Instagram 品牌主页帖子 VOC 入库 SOP。source_id=7（旧残缺）/ source_id=29（全量补录）。xlsx/csv 格式。
doc_type: ingestion-sop
platform: instagram
source_id: "7 (旧残缺) / 29 (全量)"
status: pending-execution
priority: P1
created: 2026-08-09
---

# SOP-07 Instagram 品牌主页帖子入库说明书

---

## 1. 平台角色定位

- **数据来源**：Instagram 品牌主页后台导出的帖子 + Story 数据
- **业务价值**：品牌主图文/视频的粉丝互动数据（点赞/评论数/保存数），是母婴品牌最重要的社媒渠道之一
- **AIPL 位置**：I（兴趣层）
- **当前缺口**：533 条已入库（source_id=7），原始文件含 3,673 条，缺口 3,140 条
- **文件类型**：包含帖子（image/video）和 Story 两类，Story 无持久评论功能，区分处理

---

## 2. 数据存储位置

```
system_data/voc_data/raw/instagram/
├── 2025_IG帖子.xlsx   ← 425 行（帖子，含 Description 文本）
├── 2025_IGstory.xlsx  ← 1,290 行（Story，无描述文本，只有互动数）
├── 2026_IG帖子.csv    ← 1,128 行（帖子）
└── 2026_IGstory.xlsx  ← 830 行（Story）
```

**总行数**：3,673 条（帖子 1,553 + Story 2,120）

---

## 3. 两类文件的字段差异

### 帖子文件（2025_IG帖子.xlsx / 2026_IG帖子.csv）

| 字段 | 说明 |
|---|---|
| `Post ID` | **业务主键**，17位数字 |
| `Account ID` | 账号 ID |
| `Account username` | 用户名，如 `momcozy` |
| `Account name` | 显示名，如 `Momcozy` |
| `Description` | 帖子描述/正文（**VOC 文本来源**）|
| `Publish time` | 发布时间（MM/DD/YYYY HH:MM）|
| `Permalink` | 帖子链接 |
| `Post type` | IG image / IG video / IG carousel |
| `Date` | 日期（通常为 `Lifetime`，用 Publish time）|
| `Views` / `Reach` / `Likes` / `Comments` / `Shares` / `Saves` | 互动指标 |

### Story 文件（2025_IGstory.xlsx / 2026_IGstory.xlsx）

Story 数据仅有互动指标，**无描述文本**，`Description` 字段为空。

| 字段 | 说明 |
|---|---|
| `Post ID` | **业务主键** |
| `Post type` | IG story |
| `Publish time` | 发布时间 |
| `Views` / `Reach` / `Replies` 等 | 互动指标（无 Description）|

---

## 4. 原始字段 → stg 表字段映射

**stg 表**：`stg_instagram_post`（已存在，确认字段）

| 字段 | stg 字段 | 类型 | 说明 |
|---|---|---|---|
| `Post ID` | `post_id` | text PRIMARY KEY | **业务主键** |
| `Account username` | `account_username` | text | |
| `Account name` | `account_name` | text | |
| `Description` | `caption` | text | 帖子正文（VOC 文本）|
| `Publish time` | `published_at` | timestamptz | 解析 MM/DD/YYYY HH:MM |
| `Permalink` | `post_url` | text | |
| `Post type` | `post_type` | text | IG image/video/story |
| `Views` | `views_count` | int | |
| `Reach` | `reach_count` | int | |
| `Likes` | `likes_count` | int | |
| `Comments` | `comments_count` | int | |
| `Shares` | `shares_count` | int | |
| `Saves` | `saves_count` | int | |
| — | `source_file` | text | 文件名 |

---

## 5. stg → fact_voc_raw 字段映射

| fact_voc_raw 字段 | 来源 | 值 |
|---|---|---|
| `source_id` | 常量 | `29` |
| `source_name` | 常量 | `'instagram_brand'` |
| `voc_text` | stg.caption | 帖子描述文本 |
| `language_code` | 常量 | `'en'` |
| `review_date` | stg.published_at::date | |
| `author_masked` | stg.account_username | 品牌账号名 |
| `source_type` | 常量 | `'social_post'` |
| `data_source` | 常量 | `'instagram.com'` |
| `source_payload` | JSON | `{post_type, likes, comments_count, shares, saves, reach}` |

---

## 6. 数据质量过滤规则

**帖子（IG image/video）**：
1. `caption IS NULL OR TRIM(caption) = ''` → 跳过（无描述的纯图片帖不打标）
2. `LENGTH(caption) < 5` → 跳过
3. `post_id IS NULL` → 跳过

**Story**：
- Story 通常无描述文本，大部分行会被过滤
- **保留**：`caption IS NOT NULL AND LENGTH(caption) > 5` 的 Story（有文字描述的）
- **跳过**：纯互动数据 Story（只有数字，无文本）

---

## 7. 入库步骤（全量）

```
步骤 1：合并 4 个文件（帖子 + Story，xlsx + csv）
步骤 2：统一日期解析（MM/DD/YYYY HH:MM → timestamptz）
步骤 3：过滤 caption 为空的行（主要是 Story 行）
步骤 4：INSERT INTO stg_instagram_post ... ON CONFLICT (post_id) DO NOTHING
步骤 5：INSERT INTO fact_voc_raw (source_id=29) ... ON CONFLICT DO NOTHING
步骤 6：验证
  SELECT count(*) FROM fact_voc_raw WHERE source_id=29;
  -- 预期：~1,500-1,800 条（含描述文本的帖子，大部分 Story 被过滤）
```

---

## 8. 增量更新 SOP（每月）

```
触发条件：每月导出新帖子数据
步骤：
1. 新文件命名：voc_data/raw/instagram/YYYY_IG帖子.xlsx
2. ON CONFLICT (post_id) DO NOTHING（自动去重）
3. 验证新增行数
```

---

## 9. 关键注意事项

1. **Story 大量过滤**：2,120 条 Story 中，大部分无文本描述，实际入库数量约为帖子文件总量的 40-60%
2. **Meltwater Instagram vs 本 SOP**：Meltwater（source_id=8）抓取的是公网所有提及 Momcozy 的 Instagram 内容（含用户帖），本 SOP（source_id=29）只有品牌官方主页发帖，两者互补
3. **无用户评论正文**：与 Facebook 同样的限制，品牌后台导出不含每条用户评论的正文，只有数量统计
