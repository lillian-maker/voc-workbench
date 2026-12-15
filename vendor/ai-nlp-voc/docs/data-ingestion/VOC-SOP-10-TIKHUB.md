---
name: voc-sop-tikhub
description: TikHub API 直采 VOC 入库 SOP。覆盖 YouTube(23)/TikTok(22)/Reddit(24)/Twitter(25)/XHS(26) 五平台，stg 表已建，ETL 脚本 30_tikhub_voc_etl.py 已就绪。
doc_type: ingestion-sop
platform: tikhub
source_id: "22-26"
status: active
created: 2026-08-09
---

# SOP-10 TikHub API 直采入库说明书

---

## 1. 平台角色定位

- **数据来源**：TikHub API（第三方 TikTok/YouTube/Reddit/Twitter 数据服务）
- **业务价值**：实时采集品牌相关内容，补充 Meltwater 覆盖不足的社媒平台直接数据
- **特点**：按关键词/账号搜索采集，成本低（按 API 调用计费）
- **ETL 脚本**：`system_data/main_dim/etl/30_tikhub_voc_etl.py`

---

## 2. 各平台 source_id 注册

| source_id | source_name | 平台 | stg 表 | API 状态 |
|---|---|---|---|---|
| 22 | tiktok_tikhub | TikTok 视频+评论 | stg_tiktok_direct_voc | 🔄 采集中（TikTok API 不稳定，404较多）|
| 23 | youtube_tikhub | YouTube 评论 | stg_youtube_comments_voc | ✅ 已采集 1,691 条 |
| 24 | reddit_tikhub | Reddit 帖子（扩充）| stg_reddit_voc | ✅ 71 条 |
| 25 | twitter_tikhub | Twitter/X 推文 | stg_twitter_voc | 🔄 采集中（~400 条）|
| 26 | xhs_tikhub | 小红书 | stg_xhs_voc | ⏳ API 地区限制暂无数据 |

---

## 3. stg 表字段结构

### stg_youtube_comments_voc（source_id=23）

| 字段 | 类型 | 说明 |
|---|---|---|
| `doc_id` | text PRIMARY KEY | ETL 内 make_doc_id('yt_cmt', comment_id) |
| `video_id` | text | YouTube 视频 ID |
| `voc_text` | text | 评论正文 |
| `author_name` | text | 评论者名称 |
| `review_date` | date | 评论日期 |
| `published_at` | timestamptz | 完整时间 |
| `language` | text | 语言代码 |
| `likes` | int | 点赞数 |
| `reply_count` | int | 回复数 |
| `search_keyword` | text | 触发该条数据的搜索关键词 |
| `source_batch` | text | 采集批次标识 |

### stg_tiktok_direct_voc（source_id=22）

| 字段 | 类型 | 说明 |
|---|---|---|
| `doc_id` | text PRIMARY KEY | make_doc_id('tt_desc', video_id) 或 make_doc_id('tt_cmt', comment_id) |
| `video_id` | text | 视频 ID |
| `video_desc` | text | 视频描述（帖子型 VOC）|
| `author_name` | text | 账号名 |
| `review_date` | date | |
| `voc_text` | text | 描述或评论正文 |
| `likes` | int | |
| `reply_count` | int | |
| `comment_id` | text | 评论 ID（评论类型时有值）|
| `is_reply` | boolean | 是否为回复 |
| `hashtag` | text | 话题标签 |
| `search_keyword` | text | |
| `source_batch` | text | |

### stg_reddit_voc（source_id=24）

| 字段 | 类型 | 说明 |
|---|---|---|
| `doc_id` | text PRIMARY KEY | make_doc_id('rd', post_id) |
| `post_id` | text | Reddit 帖子 ID |
| `subreddit` | text | |
| `post_title` | text | 帖子标题 |
| `voc_text` | text | 标题内容 |
| `author_name` | text | |
| `review_date` | date | |
| `score` | int | |
| `num_comments` | int | |
| `search_keyword` | text | |
| `flair` | text | 帖子 flair |

### stg_twitter_voc（source_id=25）

| 字段 | 类型 | 说明 |
|---|---|---|
| `doc_id` | text PRIMARY KEY | make_doc_id('tw', tweet_id) |
| `tweet_id` | text | 推文 ID |
| `author_name` | text | 显示名 |
| `author_handle` | text | @账号名 |
| `review_date` | date | |
| `voc_text` | text | 推文内容 |
| `likes` | int | |
| `retweet_count` | int | |
| `reply_count` | int | |
| `language` | text | |
| `search_keyword` | text | |

---

## 4. stg → fact_voc_raw 字段映射（通用）

执行脚本：`system_data/main_dim/ddl/22_tikhub_fact_voc_raw_insert.sql`

```sql
-- YouTube（source_id=23）
INSERT INTO fact_voc_raw (source_id, source_name, source_file, voc_text, 
                          language_code, review_date, source_type, author_masked)
SELECT 23, 'youtube_tikhub', 'tikhub_api_direct',
       voc_text, language, review_date,
       'social', COALESCE(author_name, 'anonymous')
FROM stg_youtube_comments_voc
WHERE voc_text IS NOT NULL AND LENGTH(TRIM(voc_text)) > 5
ON CONFLICT DO NOTHING;

-- TikTok（source_id=22）
INSERT INTO fact_voc_raw (source_id, source_name, source_file, voc_text,
                          language_code, review_date, source_type, author_masked)
SELECT 22, 'tiktok_tikhub', 'tikhub_api_direct',
       voc_text, 'en', review_date,
       'social_post', COALESCE(author_name, 'anonymous')
FROM stg_tiktok_direct_voc
WHERE voc_text IS NOT NULL AND LENGTH(TRIM(voc_text)) > 5
ON CONFLICT DO NOTHING;

-- Reddit TikHub（source_id=24）
INSERT INTO fact_voc_raw (...)
SELECT 24, 'reddit_tikhub', 'tikhub_api_direct',
       voc_text, 'en', review_date, 'social_post', author_name
FROM stg_reddit_voc WHERE voc_text IS NOT NULL ...
ON CONFLICT DO NOTHING;

-- Twitter（source_id=25）
INSERT INTO fact_voc_raw (...)
SELECT 25, 'twitter_tikhub', 'tikhub_api_direct',
       voc_text, language, review_date, 'social_post',
       COALESCE(author_handle, 'anonymous')
FROM stg_twitter_voc WHERE voc_text IS NOT NULL ...
ON CONFLICT DO NOTHING;
```

---

## 5. ETL 采集步骤（当前状态：ETL 仍在运行）

```
当前状态（2026-08-09 17:xx）：
- YouTube：✅ 已采集 1,691 条（ETL 已完成）
- TikTok：🔄 采集中（API 不稳定）
- Reddit：✅ 71 条（已完成）
- Twitter：🔄 采集中（~400 条）

等待 ETL 完成后执行：
1. 检查进程：ps aux | grep 30_tikhub
2. 查看日志：tail -20 /tmp/tikhub_*.log
3. 确认 stg 表有数据：
   SELECT count(*) FROM stg_youtube_comments_voc;
   SELECT count(*) FROM stg_tiktok_direct_voc;
   SELECT count(*) FROM stg_reddit_voc;
   SELECT count(*) FROM stg_twitter_voc;
4. 执行 INSERT SQL：
   PGPASSWORD=REDACTED psql -h localhost -p 5432 -U voc_bi -d voc_bi \
     -f system_data/main_dim/ddl/22_tikhub_fact_voc_raw_insert.sql
5. 验证：
   SELECT source_id, source_name, count(*) 
   FROM fact_voc_raw WHERE source_id BETWEEN 22 AND 26 
   GROUP BY source_id, source_name;
```

---

## 6. 增量更新 SOP（按需采集）

```
触发条件：每月或有新关键词/账号需要补充采集

步骤：
1. 确认 Docker 容器 ai_video_pg 运行中
2. 在 30_tikhub_voc_etl.py 的 KEYWORDS_EN 中添加新关键词（如有）
3. 执行：
   cd system_data/main_dim/etl
   nohup python3 30_tikhub_voc_etl.py --platform all --limit 50000 \
     > /tmp/tikhub_etl_$(date +%Y%m%d).log 2>&1 &
4. ETL 完成后执行 22_tikhub_fact_voc_raw_insert.sql
5. ON CONFLICT DO NOTHING 保证幂等性
```

---

## 7. 关键注意事项

1. **TikTok API 不稳定**：TikHub 的 TikTok API 频繁返回 404，建议分批采集，每次失败自动重试
2. **YouTube 关键词覆盖**：当前搜索关键词聚焦在吸奶器品牌词，可扩展到竞品词（Elvie/Spectra/Willow）
3. **小红书暂跳过**：stg_xhs_voc 已建表（source_id=26），但 TikHub XHS API 因地区限制无法在本地运行，可考虑部署到有中国区访问权限的服务器上再采集
4. **与 Meltwater 重叠**：TikHub 采集的 Instagram/YouTube/Reddit 数据与 Meltwater 来源可能有重叠，stg 层 doc_id 不同（不同来源），不会直接冲突，但分析时需注意去重
