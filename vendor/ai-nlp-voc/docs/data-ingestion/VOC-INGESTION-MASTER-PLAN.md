---
name: voc-ingestion-master-plan
description: VOC 全量数据入库总方案。所有平台的 source_id 注册表、主键设计、入库顺序、目标行数。在任何平台 SOP 之前必读。
doc_type: ingestion-plan
status: historical-plan
created: 2026-08-09
updated: 2026-08-12
owner: data-engineering
superseded_by: configs/voc/source_lane_registry_v1.json
---

# VOC 全量数据入库总方案

> **证据校正（2026-08-12）**：正文缺口表是 2026-08-09 历史审计，不能代替当前生产快照。当前生产总量沿用 2026-08-10 L3 current-state；本地物理路径、required/optional/derived/legacy 边界以 source-lane registry 为机器合同。本文件保留 source_id 设计参考，不授权执行入库。

> **本文件是数据入库的唯一权威总方案。**
> 每个平台的详细 SOP 在同目录下的独立文件中。
> **不动代码原则**：本方案只定义"做什么"和"怎么做"，不包含可执行代码。

---

## 一、当前数据缺口一览（审计基准：2026-08-09）

| 平台 | 原始数据行数 | 已入库行数 | 缺口 | 优先级 |
|---|---:|---:|---:|---|
| Amazon 评论 | ~560,000（xlsx） | 1,192,000¹ | 需审计去重 | P1 |
| Zendesk 工单 | ~700,000（月度CSV） | 4,048,166¹ | 需补 2026-07/08 | P1 |
| Trustpilot | 43,936 | 39,628 | 4,308 | P2 |
| Meltwater（全量） | **558,031**（去重后） | **75,282** | **482,749** | **P0** |
| Reddit 帖子（旧批次） | 136 | 136 | 0 | ✅ |
| Reddit 评论（旧批次） | **2,021** | **0** | **2,021** | **P0** |
| Facebook 品牌帖 | 18,030 | 269 | 17,761 | P1 |
| Instagram 品牌帖 | 3,673 | 533 | 3,140 | P1 |
| TikTok 得时评论 | 11,499 | 0 | 11,499 | P1 |
| 舆情工单 | 4,132 | 0 | 4,132 | P1 |
| Zendesk 2026-07 | ~100,000（估）| 0 | ~100,000 | P1 |
| Zendesk 2026-08 | ~100,000（估）| 0 | ~100,000 | P1 |
| TikHub YouTube | 1,691（采集中） | 0 | 1,691 | P2 |
| TikHub TikTok | ~500（采集中） | 0 | ~500 | P2 |
| TikHub Reddit | 71 | 0 | 71 | P2 |
| TikHub Twitter | ~400（采集中） | 0 | ~400 | P2 |

¹ 已入库行数 > 原始 xlsx 行数，原因：xlsx 是阶段性导出，数据库含历史多批次累积；本次审计以 DB 行数为准，不补录已在库的部分。

---

## 二、source_id 注册表（权威定义）

**所有平台都必须在此注册 source_id，不允许未注册 source_id 写入 fact_voc_raw。**

### 现有 source_id（1-7，原始 ETL）

| source_id | source_name | 平台含义 | stg 表 | 数据特征 |
|---|---|---|---|---|
| 1 | amazon | Amazon US 评论（含 VC）| stg_amazon_review | ASIN 主键，有星级评分 |
| 2 | trustpilot | Trustpilot 多国评论 | stg_trustpilot_review | review_id 主键，有网站域名 |
| 3 | zendesk_erp | **旧混合数据（禁止新增）**，Zendesk 是客服系统不是来源，应按渠道名称拆分到 30-38 | stg_zendesk_ticket | 工单号主键（历史 4,048,166 条保留）|
| 4 | meltwater | Meltwater 聚合（旧，待废弃） | stg_meltwater_voc | id 主键，混合多平台 |
| 5 | reddit | Reddit 帖子（旧 JSON 批次）| stg_reddit_post | reddit_id 主键，t3 类型 |
| 6 | facebook | Facebook 品牌主页帖子 | stg_facebook_post | Post ID 主键 |
| 7 | instagram | Instagram 品牌主页帖子 | stg_instagram_post | Post ID 主键 |

### 新增 source_id（8-29，本次规划）

**Meltwater 子平台拆分（8-19）：**

| source_id | source_name | 平台含义 | 来源域名特征 | stg 表（新建）|
|---|---|---|---|---|
| 8 | meltwater_instagram | Meltwater 采集的 Instagram | instagram.com | stg_meltwater_instagram |
| 9 | meltwater_twitter | Meltwater 采集的 Twitter/X | x.com, twitter.com | stg_meltwater_twitter |
| 10 | meltwater_reddit | Meltwater 采集的 Reddit | reddit.com | stg_meltwater_reddit |
| 11 | meltwater_youtube | Meltwater 采集的 YouTube | youtube.com | stg_meltwater_youtube |
| 12 | meltwater_tiktok | Meltwater 采集的 TikTok | tiktok.com | stg_meltwater_tiktok |
| 13 | meltwater_pinterest | Meltwater 采集的 Pinterest | pinterest.com | stg_meltwater_pinterest |
| 14 | meltwater_facebook | Meltwater 采集的 Facebook | facebook.com | stg_meltwater_facebook |
| 15 | meltwater_news | Meltwater 采集的新闻/媒体 | type=online news | stg_meltwater_news |
| 16 | meltwater_blog | Meltwater 采集的博客 | type=blog | stg_meltwater_blog |
| 17 | meltwater_forum | Meltwater 采集的论坛（含 BabyCenter 等）| type=forum | stg_meltwater_forum |
| 18 | meltwater_review | Meltwater 采集的评测站 | type=reviews | stg_meltwater_review |
| 19 | meltwater_other | Meltwater 其余 | 其余 | stg_meltwater_other |

> **注意**：source_id 4 (meltwater 原始混合) 保留不删，历史数据不迁移，新入库全走 8-19。

**Reddit 评论（20）：**

| source_id | source_name | 平台含义 | stg 表 |
|---|---|---|---|
| 20 | reddit_comment | Reddit 评论（旧 JSON 批次，t1 类型）| stg_reddit_comment（已存在）|

**TikTok 直采（21-22）：**

| source_id | source_name | 平台含义 | stg 表 |
|---|---|---|---|
| 21 | tiktok_deshi | TikTok 得时平台采集的品牌评论 | stg_tiktok_deshi_voc（新建）|
| 22 | tiktok_tikhub | TikHub API 直采 TikTok | stg_tiktok_direct_voc（已建）|

**TikHub 其他平台（23-26）：**

| source_id | source_name | 平台含义 | stg 表 |
|---|---|---|---|
| 23 | youtube_tikhub | TikHub API 直采 YouTube 评论 | stg_youtube_comments_voc（已建）|
| 24 | reddit_tikhub | TikHub API 扩充采集 Reddit | stg_reddit_voc（已建）|
| 25 | twitter_tikhub | TikHub API 直采 Twitter/X | stg_twitter_voc（已建）|
| 26 | xhs_tikhub | TikHub API 采集小红书 | stg_xhs_voc（已建）|

**运营/舆情数据（27-29）：**

| source_id | source_name | 平台含义 | stg 表 |
|---|---|---|---|
| 27 | yuqing | 舆情监控工单（品牌声誉管理平台）| stg_yuqing_voc（新建）|
| 28 | facebook_brand | Facebook 品牌主页（全量，补录旧 source_id=6）| stg_facebook_post（复用）|
| 29 | instagram_brand | Instagram 品牌主页（全量，补录旧 source_id=7）| stg_instagram_post（复用）|

> **28/29 说明**：source_id 6/7 只入库了 1% 的数据，为区分历史残缺数据，全量补入使用新 source_id 28/29，之后分析时合并 6+28 为 Facebook、7+29 为 Instagram。

**Zendesk 按渠道拆分（30-38）：**

> Zendesk 是**客服系统**，不是数据来源。工单来自多个业务平台，必须按 `渠道名称` 字段拆分。
> source_id=3 旧混合数据（4,048,166 条）保留不动，新增量全走 30-38。

| source_id | source_name | 渠道名称字段值 | 真实业务来源 | 数据量（全量估算）|
|---|---|---|---|---|
| 30 | zendesk_amazon | amazon + amazon-vc | Amazon 买家（退货留言/客服工单/商品评论）| ~128万 |
| 31 | zendesk_shopify | shopify | Momcozy 独立站客服对话 | ~22万 |
| 32 | zendesk_tmall | tmall | 天猫售后工单 | ~6.2万 |
| 33 | zendesk_jd | jd | 京东售后工单 | ~1.7万 |
| 34 | zendesk_tiktok | tiktok | TikTok Shop 工单 | ~2,608 |
| 35 | zendesk_walmart | walmart | Walmart 工单 | ~3,610 |
| 36 | zendesk_offline | 线下 | 线下客服工单 | ~10万 |
| 37 | zendesk_other | bestbuy/noon/ebay/shein/cdiscount 等 | 其他电商平台 | ~2,000 |
| 38 | zendesk_unknown | 无匹配 | 渠道待排查 | ~6.9万 |

---

## 三、fact_voc_raw 主键与去重规则

### 现有主键

```sql
PRIMARY KEY (voc_id, review_date)
```

`voc_id` 是自增序列，**不是业务主键**。业务去重依赖 `ON CONFLICT DO NOTHING` + stg 层的业务主键。

### 各平台业务主键（stg 层唯一约束）

| source_name | stg 表业务主键 | 主键字段来源 | 全局唯一性保障 |
|---|---|---|---|
| amazon | `asin + author + date` | Reviews URL 中提取 review_id 更好 | reviews_url 含 review_id，优先用 |
| zendesk_amazon（30） | `ticket_id` | CSV 工单号字段 | Zendesk 工单系统唯一 |
| zendesk_shopify（31）| `ticket_id` | 同上 | 同上 |
| zendesk_tmall（32-38）| `ticket_id` | 同上 | 同上 |
| trustpilot | `review_id` | xlsx review_id 字段（24位hex）| Trustpilot 平台保证唯一 |
| meltwater_* | `id`（Meltwater 内部 ID）| JSON `id` 字段（base62）| Meltwater 平台保证唯一 |
| reddit（帖子）| `reddit_id` | JSON `data.id`（6位base36，如 1ncte78）| reddit.com/r/sub/comments/{id}/ |
| reddit_comment | `reddit_comment_id` | JSON `data.id`（同帖子 id 字段）| 配合 parent_id 保证唯一 |
| facebook | `post_id` | xlsx `Post ID`（数字，18位）| Facebook 平台保证唯一 |
| instagram | `post_id` | xlsx `Post ID`（数字，17位）| Instagram 平台保证唯一 |
| tiktok_deshi | `video_url + 评论账号 + 评论时间` | xlsx 三字段组合 | 无原生 ID，组合唯一 |
| youtube_tikhub | `doc_id` | TikHub 生成的 doc_id | ETL 内 make_doc_id() 保证 |
| twitter_tikhub | `doc_id` / `tweet_id` | TikHub tweet_id 字段 | Twitter 平台保证唯一 |
| yuqing | `舆情ID` | xlsx 舆情ID 字段 | 舆情平台保证唯一 |

---

## 四、入库执行顺序（严格遵守）

```
Step 0: 数据库约束更新
  - 扩展 source_id CHECK 约束到 (1, 29)
  - 新建 Meltwater 子平台 stg 表（11张）
  - 新建 stg_tiktok_deshi_voc
  - 新建 stg_yuqing_voc
  - 更新 dim_platform 表注册新平台

Step 1: Meltwater 全量入库（最大缺口，P0）
  - 从 558,031 条 JSON 中按 domain 路由到 source_id 8-19
  - 预计写入 fact_voc_raw：~482,749 条（扣除已入库的 75,282 条混合数据）
  - SOP 文件：VOC-SOP-04-MELTWATER.md

Step 2: Reddit 评论补入（P0）
  - 从旧 JSON 批次提取 t1 类型 children
  - 预计写入 fact_voc_raw：~2,021 条
  - SOP 文件：VOC-SOP-05-REDDIT.md

Step 3: Facebook 全量（P1）
  - 从 xlsx 文件入库 stg_facebook_post → fact_voc_raw
  - 预计写入：~18,030 条（含旧 source_id=6 的 269 条会 ON CONFLICT 跳过或迁移）
  - SOP 文件：VOC-SOP-06-FACEBOOK.md

Step 4: Instagram 全量（P1）
  - 从 xlsx 文件入库 stg_instagram_post → fact_voc_raw
  - 预计写入：~3,673 条
  - SOP 文件：VOC-SOP-07-INSTAGRAM.md

Step 5: TikTok 得时全量（P1）
  - 从 add_voc_data/得时数据/ xlsx 文件入库
  - 新建 stg_tiktok_deshi_voc → fact_voc_raw
  - 预计写入：~11,499 条
  - SOP 文件：VOC-SOP-08-TIKTOK-DESHI.md

Step 6: 舆情工单（P1）
  - 从 add_voc_data/yuqinggongdan/ xlsx 文件入库
  - 新建 stg_yuqing_voc → fact_voc_raw
  - 预计写入：~4,132 条
  - SOP 文件：VOC-SOP-09-YUQING.md

Step 7: Zendesk 增量（2026-07/08）+ 渠道路由修正（P1）
  - 按渠道名称路由到 source_id 30-38（不再用 source_id=3）
  - 2026-07/08 两个月预计写入：~200,000 条
  - SOP 文件：VOC-SOP-03-ZENDESK.md

Step 8: TikHub stg → fact_voc_raw（P2）
  - 执行 22_tikhub_fact_voc_raw_insert.sql
  - 预计写入：~2,700 条
  - SOP 文件：VOC-SOP-10-TIKHUB.md

Step 9: Trustpilot 缺口修复（P2）
  - 检查过滤规则，补入 ~4,308 条
  - SOP 文件：VOC-SOP-02-TRUSTPILOT.md
```

---

## 五、全量入库完成后预期数据量

| source_id | source_name（组） | 预期行数 | 备注 |
|---|---|---:|---|
| 1 | amazon | 1,192,000 | stg_amazon_review |
| 2 | trustpilot | ~43,936 | 多国评论 |
| 3 | zendesk_erp | 4,048,166 | **旧混合，冻结不增加** |
| 4 | meltwater（历史混合）| 75,282 | **旧混合，冻结不增加** |
| 5 | reddit | 136 | 帖子（旧批次）|
| 6 | facebook（旧残缺）| 269 | 冻结 |
| 7 | instagram（旧残缺）| 533 | 冻结 |
| 8-19 | meltwater 子平台 | ~482,749 | 按 domain 路由 |
| 20 | reddit_comment | ~2,021 | 旧 JSON 评论 |
| 21 | tiktok_deshi | ~11,499 | 得时平台 |
| 22 | tiktok_tikhub | ~500 | TikHub 直采 |
| 23 | youtube_tikhub | ~1,691 | TikHub 直采 |
| 24 | reddit_tikhub | ~71 | TikHub 直采 |
| 25 | twitter_tikhub | ~400 | TikHub 直采 |
| 26 | xhs_tikhub | 0（API 受限）| 待接入 |
| 27 | yuqing | ~4,132 | 舆情工单 |
| 28 | facebook_brand | ~18,030 | 品牌主页全量 |
| 29 | instagram_brand | ~3,673 | 品牌主页全量 |
| 30 | zendesk_amazon | ~1,280,000 | Amazon 退货/工单/评论（含 2026-07/08 增量）|
| 31 | zendesk_shopify | ~220,000 | 独立站客服 |
| 32 | zendesk_tmall | ~62,000 | 天猫 |
| 33 | zendesk_jd | ~17,000 | 京东 |
| 34 | zendesk_tiktok | ~2,600 | TikTok Shop |
| 35 | zendesk_walmart | ~3,600 | Walmart |
| 36 | zendesk_offline | ~103,000 | 线下 |
| 37 | zendesk_other | ~2,000 | 其他电商平台 |
| 38 | zendesk_unknown | ~69,000 | 渠道待排查 |
| **合计** | | **≈ 7,643,055** | 含旧混合 |
| **其中新增量** | | **≈ 2,087,041** | 不含 source_id 3/4/5/6/7 旧混合 |

---

## 六、增量更新节奏（入库后日常运维）

| 平台 | 更新频率 | 触发方式 | 增量识别方法 |
|---|---|---|---|
| Amazon | 每月 | 新 xlsx 文件放入 voc_data/amazon/ | 按 (ASIN + author + Date) 去重 |
| Zendesk | 每月初 | 新月度 CSV 放入 zendesk_raw/YYYYMM/ | 按工单号去重 |
| Trustpilot | 每季度 | 新 xlsx 放入对应国家目录 | 按 review_id 去重 |
| Meltwater | 每月/按需 | 新 JSON 批次放入 exports2608/ 或新目录 | 按 Meltwater id 字段去重 |
| Reddit | 按需（手动采集）| 新 JSON 放入对应品牌目录 | 按 reddit_id 去重 |
| Facebook | 每月 | 新 xlsx/csv 放入 voc_data/raw/facebook/ | 按 Post ID 去重 |
| Instagram | 每月 | 新 xlsx/csv 放入 voc_data/raw/instagram/ | 按 Post ID 去重 |
| TikTok 得时 | 按需 | 新 xlsx 放入 add_voc_data/得时数据/ | 按 (video_url + 评论账号 + 评论时间) 去重 |
| TikHub | 按需（API 采集）| 跑 30_tikhub_voc_etl.py | 按 doc_id 去重（ON CONFLICT） |
| 舆情工单 | 每月 | 新 xlsx 放入 yuqinggongdan/ | 按舆情ID 去重 |

---

## 七、注意事项

1. **不迁移旧数据**：source_id 4（meltwater 混合）和 source_id 5/6/7 的旧数据保留原样，不删除、不迁移。
2. **打标前提**：全部 Step 0-7 完成后，验证行数达到目标，才可开始自动化打标。
3. **Amazon xlsx 分类问题**：`voc_data/amazon/` 中存在两类文件：(a) 含评论正文的标准格式（19列含 Content 字段），(b) 关键词聚合分析表（不含正文）。只入库 (a) 类文件。
4. **Meltwater 排重策略**：同一 Meltwater `id` 可能在多个批次文件中重复（历史 backfill 与新批次重叠），必须在 stg 层用 `id` 做唯一约束。
5. **review_date 强制规则**：所有平台都必须有 review_date（发布时间），不允许 NULL。Meltwater 用 published_date，得时数据用评论时间，舆情工单用发布时间。
