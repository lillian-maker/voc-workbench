---
name: voc-sop-reddit
description: Reddit VOC 入库 SOP。source_id=5（帖子）/ source_id=20（评论）。旧 JSON 批次，post+comment 两层结构。
doc_type: ingestion-sop
platform: reddit
source_id: "5 (post) / 20 (comment)"
status: pending-execution
priority: P0
created: 2026-08-09
---

# SOP-05 Reddit VOC 入库说明书（P0）

---

## 1. 平台角色定位

- **数据来源**：手动从 Reddit 采集的品牌/竞品相关帖子 JSON（Reddit API Pushshift 格式）
- **业务价值**：消费者自发讨论，信息密度极高，竞品对比（Elvie/Spectra/Medela/Willow/Lansinoh）价值突出
- **AIPL 位置**：A（认知层）
- **核心问题**：当前只入库了帖子（136 条），评论（2,021 条）全部丢失
- **覆盖品牌**：Momcozy、Elvie、Willow、Spectra、Medela、Lansinoh（竞品）+ 竞品对比帖

---

## 2. 数据存储位置

```
system_data/voc_data/reddit/
├── Momcozy/     ← 54 个 JSON，Momcozy 相关帖子
├── Elvie/       ← 14 个 JSON，Elvie 相关帖子
├── Willow/      ← 9 个 JSON，Willow 相关帖子
├── Spectra/     ← 24 个 JSON，Spectra 相关帖子
├── Medela/      ← 14 个 JSON，Medela 相关帖子
├── Lansinoh/    ← 6 个 JSON，Lansinoh 相关帖子
├── other/       ← 13 个 JSON，竞品对比帖（Elvie vs Momcozy 等）
└── reddit-entities-full.jsonl  ← 实体识别产出，不是原始 VOC
```

**总计**：136 个 JSON 文件，136 个帖子（listing[0]），2,021 条评论（listing[1]...children）

---

## 3. Reddit JSON 数据结构（Pushshift API 格式）

每个 JSON 文件包含 **一个列表，里面有 2 个 Listing 对象**：

```json
[
  {
    "kind": "Listing",
    "data": {
      "children": [
        {
          "kind": "t3",    // 帖子
          "data": {
            "id": "1ncte78",           // 6位 base36，业务主键
            "subreddit": "breastfeeding",
            "title": "What's everyone's favorite wearable pump?",
            "selftext": "I have the Momcozy M5's...",  // 帖子正文
            "author": "REDACTED",
            "created_utc": 1757448028.0,
            "permalink": "/r/breastfeeding/comments/1ncte78/...",
            "score": 5,
            "num_comments": 18
          }
        }
      ]
    }
  },
  {
    "kind": "Listing",
    "data": {
      "children": [
        {
          "kind": "t1",    // 评论
          "data": {
            "id": "ndbu9yi",           // 评论 ID，业务主键
            "body": "Eufy s1 pro gives me...",  // 评论正文
            "author": "REDACTED",
            "created_utc": 1757449644.0,
            "parent_id": "t3_1ncte78",  // 父帖 ID
            "link_id": "t3_1ncte78",
            "subreddit": "breastfeeding",
            "score": 2
          }
        }
        // ... 更多评论
      ]
    }
  }
]
```

---

## 4. stg 表设计

### 4.1 stg_reddit_post（source_id=5，已存在，确认字段）

| 字段 | 来源 | 类型 | 说明 |
|---|---|---|---|
| `reddit_post_id` | `data.id`（t3）| text PRIMARY KEY | 6位 base36 |
| `subreddit` | `data.subreddit` | text | 如 breastfeeding |
| `title` | `data.title` | text | 帖子标题 |
| `selftext` | `data.selftext` | text | 帖子正文（VOC 核心）|
| `author` | `data.author` | text | 用户名 |
| `created_utc` | `data.created_utc` | bigint | Unix 时间戳 |
| `review_date` | 由 created_utc 转换 | date | |
| `permalink` | `data.permalink` | text | 相对路径 |
| `score` | `data.score` | int | 帖子投票数 |
| `num_comments` | `data.num_comments` | int | 评论数 |
| `brand_folder` | 文件夹名 | text | Momcozy/Elvie/Willow 等 |
| `source_file` | 文件名 | text | |

### 4.2 stg_reddit_comment（source_id=20，已存在，确认字段）

| 字段 | 来源 | 类型 | 说明 |
|---|---|---|---|
| `reddit_comment_id` | `data.id`（t1）| text PRIMARY KEY | 评论唯一 ID |
| `parent_post_id` | `data.link_id` | text | 父帖 ID（格式：t3_XXXXX）|
| `parent_comment_id` | `data.parent_id` | text | 直接父节点（可能是帖或评论）|
| `subreddit` | `data.subreddit` | text | |
| `body` | `data.body` | text | 评论正文（VOC 核心）|
| `author` | `data.author` | text | |
| `created_utc` | `data.created_utc` | bigint | |
| `review_date` | 由 created_utc 转换 | date | |
| `score` | `data.score` | int | |
| `brand_folder` | 文件夹名 | text | |
| `source_file` | 文件名 | text | |

---

## 5. VOC 文本规则

**帖子（t3）**：
```
voc_text = title + '\n' + selftext
（title 通常是完整问题，selftext 是补充描述）
```

**评论（t1）**：
```
voc_text = body
（每条评论独立为一个 VOC 文本单元）
```

**过滤规则**：
- `selftext == '[removed]'` → 跳过（帖子已被删除）
- `body == '[deleted]'` → 跳过（评论已被删除）
- `author IN ('AutoModerator', 'BotModerator')` → 跳过（机器人）
- `LENGTH(voc_text) < 10` → 跳过

---

## 6. stg → fact_voc_raw 字段映射

### 帖子（source_id=5）

| fact_voc_raw 字段 | 来源 | 值 |
|---|---|---|
| `source_id` | 常量 | `5` |
| `source_name` | 常量 | `'reddit'` |
| `voc_text` | title + '\n' + selftext | |
| `language_code` | 常量 | `'en'`（均为英文）|
| `review_date` | 由 created_utc 转换 | `to_timestamp(created_utc)::date` |
| `author_masked` | stg.author | Reddit 用户名（不含真实身份）|
| `source_type` | 常量 | `'social_post'` |
| `data_source` | 常量 | `'reddit.com'` |
| `source_payload` | JSON | `{subreddit, score, num_comments, brand_folder}` |

### 评论（source_id=20）

| fact_voc_raw 字段 | 来源 | 值 |
|---|---|---|
| `source_id` | 常量 | `20` |
| `source_name` | 常量 | `'reddit_comment'` |
| `voc_text` | stg.body | |
| `language_code` | 常量 | `'en'` |
| `review_date` | 由 created_utc 转换 | |
| `author_masked` | stg.author | |
| `source_type` | 常量 | `'social'` |
| `data_source` | 常量 | `'reddit.com'` |
| `spu_code_raw` | stg.parent_post_id | 存帖子 ID，便于关联上下文 |

---

## 7. 入库步骤（全量）

```
步骤 1：遍历所有 JSON 文件
  for each json_file in reddit/**/*.json (排除 reddit-entities-full.jsonl):

步骤 2：解析 Listing 结构
  data = json.load(file)
  # data 是一个列表，最多 2 个 Listing
  for listing in data:
    children = listing['data']['children']
    for child in children:
      kind = child['kind']
      item = child['data']

步骤 3：按 kind 路由
  if kind == 't3':  # 帖子
    跳过 selftext == '[removed]' 的行
    INSERT INTO stg_reddit_post ... ON CONFLICT (reddit_post_id) DO NOTHING
  elif kind == 't1':  # 评论
    跳过 body == '[deleted]' 或 body IS NULL 的行
    跳过 author IN ('AutoModerator', ...) 的行
    INSERT INTO stg_reddit_comment ... ON CONFLICT (reddit_comment_id) DO NOTHING

步骤 4：stg → fact_voc_raw
  -- 帖子
  INSERT INTO fact_voc_raw (...) 
  SELECT ... FROM stg_reddit_post 
  WHERE reddit_post_id NOT IN (SELECT stg_id::text FROM fact_voc_raw WHERE source_id=5)
  ON CONFLICT DO NOTHING

  -- 评论（P0 新增）
  INSERT INTO fact_voc_raw (...)
  SELECT ... FROM stg_reddit_comment
  ON CONFLICT DO NOTHING

步骤 5：验证
  SELECT source_id, count(*) FROM fact_voc_raw WHERE source_id IN (5, 20) GROUP BY source_id;
  -- 预期：source_id=5: 136, source_id=20: ~2,021
```

---

## 8. 增量更新 SOP（手动按需）

```
触发条件：品牌方手动采集新 Reddit 帖子 JSON，放入对应品牌目录

步骤：
1. 新 JSON 文件放入 voc_data/reddit/{Brand}/
2. 重新扫描该目录（增量：按文件名或 reddit_post_id 去重）
3. ON CONFLICT DO NOTHING 保证幂等性
4. 建议每季度采集一次新帖（关注 Momcozy 相关 subreddit：
   r/breastfeeding, r/ExclusivelyPumping, r/beyondthebump, r/mommit）
```

---

## 9. 关键注意事项

1. **评论是主要价值**：2,021 条评论中包含大量消费者真实体验和竞品比较，是 Reddit 数据核心
2. **品牌文件夹**：`brand_folder` 字段记录文件所在目录（Momcozy/Elvie 等），便于竞品分类
3. **时间戳转换**：`created_utc` 是 Unix 时间戳（浮点数），转换：`datetime.fromtimestamp(created_utc, UTC)`
4. **评论深度**：当前 JSON 只有一层评论（第二个 Listing 的 children），不含嵌套子评论
5. **TikHub Reddit**：`stg_reddit_voc`（source_id=24）是 TikHub 采集的新批次，与旧 JSON 批次（source_id=5/20）独立，不重叠
