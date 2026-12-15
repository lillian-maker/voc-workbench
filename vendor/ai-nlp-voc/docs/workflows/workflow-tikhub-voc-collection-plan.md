---
name: tikhub-voc-collection-plan
description: TikHub API 接入 VOC 数据采集完整方案 — 覆盖 TikTok/YouTube/Reddit/Twitter/Instagram/小红书/Lemon8 等 11 个平台，含 API 匹配矩阵、DDL、ETL 设计、执行 TODO、成本估算。2026-08-07。
title: TikHub API 接入 VOC 多平台采集完整方案
doc_type: plan
module: voc-data-engineering
status: ready-to-execute
created: 2026-08-07
---

# TikHub API 接入 VOC 多平台采集完整方案

> **TikHub API Key**：调用时由用户提供
> **TikHub OpenAPI**：`https://api.tikhub.io/openapi.json`（985 个端点，52 个平台分组）
> **关联文档**：`docs/reports/voc-platform-coverage-analysis-20260807.md`

---

## 一、TikHub 能力 × 战略平台匹配矩阵

### ✅ TikHub 完整支持（11 个平台）

| 平台 | API 分组 | VOC 质量 | 当前库中数量 | 新增价值 |
|---|---|---|---|---|
| **TikTok**（直采）| TikTok-App-V3-API / TikTok-Web-API | ⭐⭐⭐⭐⭐ | 34K(Melt间接) | 直采视频评论+搜索，**P0** |
| **YouTube 评论**（直采）| YouTube-Web-V2-API | ⭐⭐⭐⭐⭐ | 50K(Melt,无评论) | 视频评论是金矿，**P0** |
| **Reddit 扩充** | Reddit-APP-API | ⭐⭐⭐⭐⭐ | 仅 136 条 | 母婴垂类讨论最深，**P0** |
| **Instagram 评论**（直采）| Instagram-V3-API | ⭐⭐⭐⭐ | 120K(Melt帖) | 补充评论层，**P1** |
| **Twitter/X**（新接入）| Twitter-Web-API | ⭐⭐⭐ | 0（Melt删除）| 趋势+品牌声量，**P1** |
| **小红书 XHS** | Xiaohongshu-App-V2-API | ⭐⭐⭐⭐ | 0 | 中文母婴最大社区，**P1** |
| **Lemon8** | Lemon8-App-API | ⭐⭐⭐ | 0 | TikTok旗下，东南亚+美国新兴 |
| **抖音**（中文TikTok）| Douyin-App-V3/Web/Search API | ⭐⭐⭐⭐ | 0 | 中文市场 |
| **B站** | Bilibili-Web/App-API | ⭐⭐⭐ | 0 | 中文年轻用户圈 |
| **LinkedIn** | LinkedIn-Web-V2-API | ⭐⭐ | 0 | 竞品动态/B2B |
| **Threads** | Threads-Web-API | ⭐⭐⭐ | 0 | Meta旗下新社媒 |

### ❌ TikHub 不支持（需其他方案）

| 平台 | 原因 | 替代方案 |
|---|---|---|
| Amazon | TikHub 无电商评论 API | 已有直采 594K ✅ |
| Walmart / AliExpress / Lazada | 无 API | 第三方爬虫服务 / 官方开放平台 |
| Facebook | 封闭生态 | Meta Graph API（需审核）|
| Pinterest | 无 API | 已有 Meltwater 23K ✅ |
| Trustpilot | 无 API | 已有直采 37K ✅ |
| BabyCenter / Mumsnet | 无 API | 爬虫（下一阶段）|
| Shopify | 无通用 API | 品牌自有账号认证 API |
| 线下渠道 | 无 API | 问卷/NPS 系统 |

---

## 二、P0 优先级：三个最高价值平台的采集方案

### 2.1 TikTok 直采（补充 Meltwater 间接数据）

**采集目标**：母婴品牌相关视频评论 + 关键词搜索结果

**关键接口**：
```
搜索层（找到相关视频）：
  GET /api/v1/tiktok/app/v3/fetch_video_search_result
    params: keyword, region, count(20), sort_type(0=相关,1=最多like)

评论层（深挖用户 VOC）：
  GET /api/v1/tiktok/app/v3/fetch_post_comments
    params: aweme_id(视频ID), count, cursor

话题层（行业关键词下的帖子）：
  GET /api/v1/tiktok/app/v3/fetch_hashtag_search_result
    params: keyword, count

TikTok Shop（产品评论）：
  GET /api/v1/tiktok/shop/web/fetch_search_products_list_v2
    params: search_word, region
  GET /api/v1/tiktok/shop/web/fetch_product_reviews
    params: product_id, cursor
```

**采集关键词**：breast pump / bottle warmer / baby sterilizer / nursing bra / momcozy / wearable pump / spectra pump / elvie pump

**AIPL 归类**：L1（产品使用评论）+ L3（用户分享推荐）

---

### 2.2 YouTube 评论直采（高质量长篇 VOC）

**为什么是 P0**：YouTube 评论比 Meltwater 的监听数据深 10 倍，用户会写详细的开箱体验（200-500字），是最接近"真实用户评价"的非结构化 VOC。

**关键接口**：
```
搜索层（找到相关视频）：
  GET /api/v1/youtube/web_v2/get_general_search_v2
    params: keyword, type=video, upload_date, duration

评论层（主力 VOC 来源）：
  GET /api/v1/youtube/web_v2/get_video_comments
    params: video_id, sort_by(top/new), continuation_token

字幕层（视频内容）：
  GET /api/v1/youtube/web_v2/get_video_captions
    params: video_id, language_code=en
```

**采集目标频道**：产品评测频道（Lucie's List/The Baby Cubby/消毒器/吸奶器评测类）
**AIPL 归类**：I（视频本身，调研兴趣）+ L1（评论，首用体验）

---

### 2.3 Reddit 大规模扩充

**当前仅 136 条，目标 5 万+**

**关键接口**：
```
版块帖子（高精度）：
  GET /api/v1/reddit/app/fetch_subreddit_feed
    params: subreddit_name, sort(hot/new/top), after

评论（深层 VOC）：
  GET /api/v1/reddit/app/fetch_post_comments
    params: post_id, sort_type(confidence/top/new)

关键词搜索（跨版块）：
  GET /api/v1/reddit/app/fetch_dynamic_search
    params: query, search_type=post, sort=top, time_range=year
```

**目标 Subreddit 清单**：
```
母婴专属（高质量）：
  r/ExclusivelyPumping   (74K members，吸奶器最大社区)
  r/breastfeeding        (338K members)
  r/NewParents           (342K members)
  r/BabyBumps            (514K members)
  r/beyondthebump        (1.3M members)
  r/FormulaFeeders       (47K members)
  r/Mommit               (140K members)
  r/newborns             (75K members)
  r/pregnant             (272K members)
  r/daddit               (850K members)
  r/Parenting            (4.6M members)
  r/babywearing          (52K members)

竞品监控：
  r/momcozyofficial
  u/elvie_pump
```

**AIPL 归类**：A（品牌认知）+ I（产品调研/对比）

---

## 三、P1 优先级：Instagram/Twitter/小红书

### 3.1 Instagram 评论补充

现有 Meltwater 帖子 120K，但**缺少评论层**。用 TikHub 对已知帖子补采评论。

```
GET /api/v1/instagram/v3/get_post_comments
  params: shortcode(从帖子URL提取), next_min_id

GET /api/v1/instagram/v3/get_hashtag_feed
  params: hashtag_name(breastfeeding/momcozy/nursingbra...)
```

### 3.2 Twitter/X 新接入

```
GET /api/v1/twitter/web/fetch_search_timeline
  params: keyword, search_type=Latest

GET /api/v1/twitter/web/fetch_post_comments
  params: tweet_id, cursor
```

### 3.3 小红书 XHS（非战略平台，但高价值补充）

```
GET /api/v1/xiaohongshu/app_v2/get_search_notes
  params: keyword, sort_type, note_type

GET /api/v1/xiaohongshu/app_v2/get_note_comments
  params: note_id, cursor
```

---

## 四、数仓设计

### 新建 stg 表（7张）

```sql
-- TikTok 直采（区别于 Meltwater 来源的 stg_tiktok_voc）
stg_tiktok_direct_voc    — TikHub 直采，AIPL=L1/L3

-- YouTube 评论（区别于 Meltwater 视频元数据）
stg_youtube_comments_voc — TikHub 直采，AIPL=L1（评论者使用体验）

-- Reddit 扩充（区别于现有小样 stg_reddit_comment）
stg_reddit_voc           — TikHub 大规模直采，AIPL=A/I

-- Twitter/X 新接入
stg_twitter_voc          — TikHub 直采，AIPL=A/I

-- 小红书
stg_xhs_voc              — TikHub 直采，AIPL=L1/L3，中文

-- Lemon8
stg_lemon8_voc           — TikHub 直采，AIPL=L1

-- Instagram 评论补充（注意区别于 stg_instagram_voc 帖子层）
stg_instagram_comments_voc — TikHub 直采评论，AIPL=L3
```

### fact_voc_raw 新 source_id

```
source_id=13  tiktok_tikhub        (直采视频评论+搜索)
source_id=14  youtube_tikhub       (直采视频评论)
source_id=15  reddit_tikhub        (大规模扩充)
source_id=16  twitter_tikhub       (新接入)
source_id=17  xhs_tikhub           (小红书)
source_id=18  lemon8_tikhub        (Lemon8)
source_id=19  instagram_comments_tikhub (评论层补充)
```

---

## 五、成本估算

### TikHub 定价结构

- 基础单价：通常 **$0.001/次**（1000次=$1）
- 每页约 20-50 条记录
- 阶梯折扣：量大时有折扣

### 各平台采集成本估算（首批）

| 平台 | 目标量 | 需要 API 次数 | 成本 |
|---|---|---|---|
| TikTok 评论（10个关键词×100视频×50评论）| ~50,000 条 | ~1,000 次搜索 + 1,000 次评论 = 2,000 次 | **$2** |
| YouTube 评论（50个视频×200评论）| ~10,000 条 | ~500 次 | **$0.5** |
| Reddit（10个版块×100帖×30评论）| ~30,000 条 | ~1,000 次 + 1,000 次 = 2,000 次 | **$2** |
| Twitter/X（关键词搜索）| ~10,000 条 | ~500 次 | **$0.5** |
| 小红书（关键词搜索+评论）| ~20,000 条 | ~1,000 次 | **$1** |
| Instagram 评论补充 | ~30,000 条 | ~1,500 次 | **$1.5** |
| **合计（首批）** | **~150,000 条** | **~8,500 次** | **~$7.5** |

### 持续采集成本（每月）

- 每月采集 1 次 / 平台
- 月度增量约 50,000 条
- 月均成本：**~$3-5/月**

---

## 六、执行 TODO（分阶段，原子化）

### Phase A：环境准备（Day 1）

**A-01** 获取并验证 TikHub API Key
```python
curl -H "Authorization: Bearer {TIKHUB_API_KEY}" \
  https://api.tikhub.io/api/v1/tikhub/user/get_user_info
# 验证余额 / 计划类型 / 每日限额
```

**A-02** 建立 TikHub API 客户端封装
- 路径：`system_data/main_dim/etl/lib/tikhub_client.py`
- 功能：封装 rate limiting / retry / pagination / auth

**A-03** 建立 7 张 stg 表 DDL
- 路径：`system_data/main_dim/ddl/21_tikhub_platforms_ddl.sql`

---

### Phase B：P0 - Reddit 大规模扩充（Day 2-3，最高 ROI）

**B-01** 编写 `21_reddit_tikhub_etl.py`
- 输入：目标 subreddit 列表（13个）+ 关键词列表
- 接口：fetch_subreddit_feed + fetch_post_comments + fetch_dynamic_search
- 输出：stg_reddit_voc

**B-02** 执行 Reddit 采集（目标 3 万条）
```bash
python system_data/main_dim/etl/21_reddit_tikhub_etl.py \
  --api-key {KEY} --target 30000
```

**B-03** 验收：行数 ≥ 25,000，文本率 ≥ 95%，subreddit 覆盖 ≥ 10 个

**B-04** 写入 fact_voc_raw（source_id=15）

---

### Phase C：P0 - YouTube 评论直采（Day 3-4）

**C-01** 编写 `22_youtube_tikhub_etl.py`
- 输入：关键词列表（breast pump / bottle warmer 等）
- 流程：搜索视频 → 过滤（时长>5min，评论数>50）→ 采集评论
- 接口：get_general_search_v2 + get_video_comments
- 输出：stg_youtube_comments_voc

**C-02** 执行 YouTube 评论采集（目标 1 万条）

**C-03** 验收：平均文本长度 > 50 字，语言分布合理

**C-04** 写入 fact_voc_raw（source_id=14）

---

### Phase D：P0 - TikTok 直采（Day 4-5）

**D-01** 编写 `23_tiktok_tikhub_etl.py`
- 输入：关键词（英文+区域）
- 流程：搜索视频 → 采集评论
- 接口：fetch_video_search_result + fetch_post_comments
- 输出：stg_tiktok_direct_voc（区别于 stg_tiktok_voc）

**D-02** 执行 TikTok 采集（目标 5 万条）

**D-03** 验收：来源分布（US/UK/DE/AU），情感分布合理

**D-04** 写入 fact_voc_raw（source_id=13）

---

### Phase E：P1 - Twitter/小红书/Instagram评论（Day 6-8）

**E-01** `24_twitter_tikhub_etl.py` + stg_twitter_voc
**E-02** `25_xhs_tikhub_etl.py` + stg_xhs_voc
**E-03** `26_instagram_comments_tikhub_etl.py` + stg_instagram_comments_voc

---

### Phase F：Lemon8（Day 9，补充东南亚）

**F-01** `27_lemon8_tikhub_etl.py` + stg_lemon8_voc

---

### Phase G：打标 + 文档更新（Day 10）

**G-01** 对新增约 15 万条运行 `11_full_labeling_pipeline.py`
**G-02** 更新 `system_data/voc_data/PLATFORM-OVERVIEW.md`
**G-03** 更新 `docs/reports/voc-platform-coverage-analysis-*.md`
**G-04** 更新 `system_data/CLAUDE.md` 平台表
**G-05** 更新 `docs/INDEX.md`

---

## 七、数据质量门禁标准

| 指标 | 阈值 | 说明 |
|---|---|---|
| 文本非空率 | ≥ 90% | 剔除纯表情/极短文本 |
| 文本平均长度 | ≥ 20 字 | TikTok 评论最短，YouTube 最长 |
| 重复率 | ≤ 20% | doc_id 主键保证唯一 |
| 语言覆盖 | en ≥ 60% | 按 language_code 统计 |
| 情感覆盖率 | ≥ 70% | TikHub 提供基础情感 |

---

## 附：关键词配置（采集时使用）

```python
KEYWORDS_EN = [
    # 产品类
    "breast pump review", "wearable breast pump", "bottle warmer",
    "baby bottle sterilizer", "nursing bra", "momcozy pump",
    "momcozy review", "spectra pump vs momcozy", "elvie vs momcozy",
    # 需求类
    "breastfeeding pump", "exclusively pumping", "baby bottle cleaning",
    "breast milk storage", "pumping at work", "silent breast pump",
    # 问题类
    "breast pump not working", "low milk output pump", "bottle warmer overheating",
]

SUBREDDITS_TARGET = [
    "ExclusivelyPumping", "breastfeeding", "NewParents", "BabyBumps",
    "beyondthebump", "FormulaFeeders", "Mommit", "newborns",
    "pregnant", "daddit", "Parenting", "babywearing", "momcozyofficial",
]

HASHTAGS_TIKTOK = [
    "breastpump", "momcozy", "wearablepump", "nursingmom",
    "bottlewarmer", "newborncare", "pumpmom", "exclusivelypumping",
]
```
