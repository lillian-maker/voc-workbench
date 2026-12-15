---
name: voc-platform-coverage-analysis-20260807
description: 46个战略渠道平台覆盖度三层分析报告 — 原始数据/ETL/数仓三层评估矩阵，含下一步接入路线图。2026-08-07 现状快照。
title: VOC 46个战略平台覆盖度分析与接入路线图
doc_type: report
status: stable
created: 2026-08-07
---

# VOC 46个战略平台覆盖度分析与接入路线图

> **快照时间**：2026-08-07
> **数据来源**：`system_data/main_dim/raw/platform_main_voc_dim.xlsx` + 实际文件摸排 + 数据库查询
> **关联文档**：`system_data/voc_data/PLATFORM-OVERVIEW.md`

---

## 执行摘要

| 维度 | 数量 | 说明 |
|---|---|---|
| 战略规划渠道总数 | 46 | `dim_platform` 表，全渠道覆盖愿景 |
| **完整三层覆盖**（原始数据+ETL+数仓）| **11 个** | 已可驱动打标和 BI 分析 |
| 部分覆盖（仅 Meltwater 间接）| 4 个 | TikTok/YouTube/Pinterest/新闻媒体 |
| 完全未覆盖 | 31 个 | 含线下 5 个和大量电商/垂类社区平台 |

---

## 一、完整三层覆盖（11 个平台）✅

> 这 11 个平台有原始数据文件、有 ETL 脚本、有数仓 stg 表并已写入 `fact_voc_raw`。

| 平台 | 分类 | 原始数据 | ETL 脚本 | 数仓表 | 生产数据量（DB） | AIPL |
|---|---|---|---|---|---|---|
| **Amazon**（含 VC）| 电商·平台电商 | 338 个 xlsx（月度+竞品）| `13_amazon_governance.py` | `stg_amazon_review` | **594,973** | L1 |
| **Zendesk**（客服工单）| 客服工单 | 20 个 xlsx（202501~202508+）| `02_zendesk_reddit_etl.py` | `stg_zendesk_ticket` | **696,856** | L2 |
| **Trustpilot** | 测评社区 | 28 个 xlsx（FR/GE/UK/US）| `19_trustpilot_review_v2_etl.py` | `stg_trustpilot_review` | **37,628** | L1 |
| **Reddit**（竞品讨论）| 社媒·论坛 | 136 个 JSON（7 品牌）| `18_reddit_post_v2_etl.py` | `stg_reddit_comment` | **136**（小样）| A |
| **Facebook**（品牌主页）| 社媒·图文 | 4 个 xlsx/csv | `12_load_social_voc.py` | `stg_facebook_post` | **269** | L3 |
| **Instagram**（品牌主页）| 社媒·图文 | 3 个 xlsx | `12_load_social_voc.py` | `stg_instagram_post` | **535** | L3 |
| **Instagram**（Meltwater）| 社媒·图文 | Meltwater 监听 | `20_meltwater_platform_etl.py` | `stg_instagram_voc` | **120,652** | L3 |
| **TikTok**（Meltwater）| 电商·兴趣电商 | Meltwater 监听 | `20_meltwater_platform_etl.py` | `stg_tiktok_voc` | **34,006** | L1 |
| **YouTube**（Meltwater）| 社媒·视频 | Meltwater 监听 | `20_meltwater_platform_etl.py` | `stg_youtube_voc` | **50,733** | I |
| **Pinterest**（Meltwater）| 社媒·图文 | Meltwater 监听 | `20_meltwater_platform_etl.py` | `stg_pinterest_voc` | **23,553** | I |
| **新闻/博客/论坛**（Meltwater）| 媒体·新闻 | Meltwater 监听 | `20_meltwater_platform_etl.py` | `stg_news_voc` | **152,097** | A |

**合计入库**：`fact_voc_raw` 实际可用 VOC 数据约 **176 万条**（含生产 DB 的 Amazon/Zendesk/Trustpilot 主体）

---

## 二、有原始数据但 ETL/数仓不完整（3 个）⚠️

| 平台 | 原始数据 | 问题 | 下一步 |
|---|---|---|---|
| **TikTok 直采**（得时数据）| 1 个 xlsx（2024 年，已清洗）| 无独立 ETL，未建 `stg_tiktok_direct` 表 | 建 ETL 接入，与 Meltwater 来源合并 |
| **Facebook Group**（品牌社群）| 无专门文件，Meltwater 部分覆盖 | 无独立 stg 表区分群组 vs 主页 | 暂不单独拆分 |
| **Meta 广告数据**（`voc_data/meta/`）| 6 个 CSV（广告/粉丝数）| 这是广告指标数据，不是 VOC 评论 | 归入营销分析，不进 voc_labeled |

---

## 三、完全未覆盖（31 个平台）❌

按接入优先级分组：

### P0 — 立即可做（高价值，数据可获取）

| 平台 | 价值 | 接入路径 |
|---|---|---|
| **Shopify（品牌官网）** | 自有渠道，数据质量最高，购买+使用完整链路 | Shopify API / 导出数据 |
| **BabyCenter** | 英语母婴最大垂类社区，用户自发高质量 VOC | 爬虫/RSS/合作 |
| **Mumsnet** | 英国最大母婴社区，欧洲市场重要信号 | 爬虫/API |
| **Walmart** | 美国第二大电商，大量 Amazon 竞品评论 | Walmart API / 第三方采集 |
| **TikTok 直采完善** | 得时数据已有 1 个 xlsx，需建立稳定采集管道 | 得时数据定期采集协议 |

### P1 — 季度计划（中价值，需采集工具）

| 平台 | 价值 | 接入路径 |
|---|---|---|
| **AliExpress** | 出海东南亚/欧洲核心渠道 | AliExpress 开放平台 API |
| **Lazada + Shopee** | 东南亚最大电商双雄 | 第三方采集服务 |
| **What to Expect / The Bump** | 美国孕产期最大社区 | 爬虫/合作 |
| **Consumer Reports** | 专业测评，高权威性品牌信号 | 爬虫/API |
| **Quora** | 问答社区，调研阶段高质量 VOC | 爬虫 |
| **temu** | 新兴跨境电商，低价竞品监控 | 第三方采集 |

### P2 — 半年计划

| 平台 | 价值 | 接入路径 |
|---|---|---|
| eBay / BestBuy | 北美次级渠道 | 各自 API |
| Netmums / Peanut / Smart Parenting | 英国/亚太母婴垂类 | 爬虫 |
| noon / cdiscount / catch | 中东/法国/澳大利亚区域市场 | 第三方采集 |

### P3 — 长期研究（采集难度高或价值低）

| 平台 | 原因 |
|---|---|
| Snapchat | 内容短暂消失，API 不开放爬虫 |
| 线下 5 个渠道（母婴零售/医院/展会等）| 需要设计线下数据采集方案（问卷/NPS）|
| tmall / jd / worten / mercadocbt 等 | 区域市场，中低优先级 |

---

## 四、当前数据全景（三维视角）

### 维度1：按来源渠道（已接入 fact_voc_raw）

```
生产 DB fact_voc_raw（476万行）
├── zendesk_erp        696,856  (L2 售后)  ← Zendesk 客服工单
├── amazon             594,973  (L1 首用)  ← Amazon 评论
├── instagram_meltwater 120,652 (L3 推荐)  ← 新增(今日)
├── news_meltwater      152,097 (A  认知)  ← 新增(今日)
├── youtube_meltwater    50,733 (I  调研)  ← 新增(今日)
├── tiktok_meltwater     34,006 (L1 首用)  ← 新增(今日，AIPL已修正)
├── trustpilot           37,628 (L1 首用)
├── pinterest_meltwater  23,553 (I  调研)  ← 新增(今日)
├── facebook_meltwater    5,798 (L3 推荐)  ← 新增(今日)
├── instagram_direct        535 (L3 推荐)  ← 品牌主页
├── facebook_direct         269 (L3 推荐)  ← 品牌主页
└── reddit_posts            136 (A  认知)
```

### 维度2：按 AIPL 节点

| AIPL | 覆盖渠道 | 数据量 |
|---|---|---|
| A（认知）| Reddit + 新闻媒体 | ~15万 |
| I（调研兴趣）| YouTube + Pinterest | ~7.4万 |
| L1（首用体验）| Amazon + Trustpilot + TikTok | ~66万 |
| L2（忠诚售后）| Zendesk | ~70万 |
| L3（推荐/UGC）| Instagram + Facebook | ~12.7万 |

### 维度3：按地理市场

| 市场 | 覆盖渠道 | 覆盖质量 |
|---|---|---|
| 北美（美国主力）| Amazon + Trustpilot + Reddit + YouTube + TikTok | ✅ 高覆盖 |
| 欧洲（英/德/法）| Trustpilot (FR/GE/UK) + Amazon | ⚠️ 中等 |
| 东南亚 | ❌ Lazada/Shopee 未接入 | ❌ 空白 |
| 中东 | ❌ Noon 未接入 | ❌ 空白 |

---

## 五、下一步计划（优先级执行路线图）

### 立即执行（本周）

1. **TikTok 直采 ETL**：将 `得时数据` 的 xlsx 建立规范 ETL，与 `stg_tiktok_voc` 合并入库
2. **Shopify 接入方案制定**：确认品牌官网 review 数据获取方式（API/导出）
3. **Walmart 接入方案制定**：确认 Walmart Seller API 可用性

### 短期（1个月内）

4. **BabyCenter 爬虫**：英语母婴最大垂类，VOC 质量极高
5. **Mumsnet 爬虫**：英国市场补充
6. **Reddit 规模扩充**：当前仅 136 条，需要系统性采集更多 subreddit 数据

### 中期（1-3个月）

7. AliExpress / Lazada / Shopee 东南亚市场接入
8. Quora / Consumer Reports 调研渠道接入

### 数据总量提升预测

| 里程碑 | 预计新增 | 累计 fact_voc_raw |
|---|---|---|
| 当前（本次 Meltwater 拆分完成）| — | ~176万 |
| + TikTok 直采 + Shopify + Walmart | +~50万 | ~226万 |
| + BabyCenter + Mumsnet + Reddit 扩充 | +~30万 | ~256万 |
| + 东南亚电商 (Lazada/Shopee/AliExpress) | +~100万 | ~356万 |

---

## 附：46个平台完整状态清单

| # | 平台 | 分类 | 原始数据 | ETL | 数仓表 | 优先级 |
|---|---|---|---|---|---|---|
| 1 | Amazon（含VC）| 电商 | ✅ 338文件 | ✅ | ✅ stg_amazon_review | 已完成 |
| 2 | Trustpilot | 测评 | ✅ 28文件 | ✅ | ✅ stg_trustpilot_review | 已完成 |
| 3 | Zendesk | 客服 | ✅ 20文件 | ✅ | ✅ stg_zendesk_ticket | 已完成 |
| 4 | Reddit | 社媒 | ✅ 136JSON | ✅ | ✅ stg_reddit_comment | 已完成（量少需扩充）|
| 5 | Facebook | 社媒 | ✅ 4文件 | ✅ | ✅ stg_facebook_post/voc | 已完成 |
| 6 | Instagram | 社媒 | ✅ 双来源 | ✅ | ✅ stg_instagram_post/voc | 已完成 |
| 7 | TikTok（Meltwater）| 社媒 | ✅ | ✅ | ✅ stg_tiktok_voc | 已完成（直采P0）|
| 8 | YouTube（Meltwater）| 社媒 | ✅ | ✅ | ✅ stg_youtube_voc | 已完成（直采P1）|
| 9 | Pinterest（Meltwater）| 社媒 | ✅ | ✅ | ✅ stg_pinterest_voc | 已完成（直采P1）|
| 10 | 新闻/博客/论坛 | 媒体 | ✅ | ✅ | ✅ stg_news_voc | 已完成 |
| 11 | TikTok 直采 | 电商 | ⚠️ 1个xlsx | ❌ | ❌ | P0 |
| 12 | Shopify（品牌官网）| 独立站 | ❌ | ❌ | ❌ | P0 |
| 13 | BabyCenter | 垂类 | ❌ | ❌ | ❌ | P0 |
| 14 | Mumsnet | 垂类 | ❌ | ❌ | ❌ | P0 |
| 15 | Walmart | 电商 | ❌ | ❌ | ❌ | P1 |
| 16 | AliExpress | 电商 | ❌ | ❌ | ❌ | P1 |
| 17 | Lazada | 电商 | ❌ | ❌ | ❌ | P1 |
| 18 | Shopee | 电商 | ❌ | ❌ | ❌ | P1 |
| 19 | What to Expect | 垂类 | ❌ | ❌ | ❌ | P1 |
| 20 | The Bump | 垂类 | ❌ | ❌ | ❌ | P1 |
| 21 | Consumer Reports | 测评 | ❌ | ❌ | ❌ | P1 |
| 22 | Quora | 社媒 | ❌ | ❌ | ❌ | P1 |
| 23 | temu | 电商 | ❌ | ❌ | ❌ | P1 |
| 24 | eBay | 电商 | ❌ | ❌ | ❌ | P2 |
| 25 | BestBuy | 电商 | ❌ | ❌ | ❌ | P2 |
| 26 | Netmums | 垂类 | ❌ | ❌ | ❌ | P2 |
| 27 | Peanut | 垂类 | ❌ | ❌ | ❌ | P2 |
| 28 | Smart Parenting | 垂类 | ❌ | ❌ | ❌ | P2 |
| 29 | HealthyChildren | 垂类 | ❌ | ❌ | ❌ | P2 |
| 30 | theAsianparent | 垂类 | ❌ | ❌ | ❌ | P2 |
| 31 | PriceRunner | 测评 | ❌ | ❌ | ❌ | P2 |
| 32 | noon | 电商(中东) | ❌ | ❌ | ❌ | P2 |
| 33 | cdiscount | 电商(法国) | ❌ | ❌ | ❌ | P2 |
| 34 | catch | 电商(澳洲) | ❌ | ❌ | ❌ | P2 |
| 35 | mercadocbt | 电商(拉美) | ❌ | ❌ | ❌ | P2 |
| 36 | worten | 电商(葡萄牙) | ❌ | ❌ | ❌ | P2 |
| 37 | Facebook Groups | 社媒 | ❌ | ❌ | ❌ | P2（Meltwater部分覆盖）|
| 38 | YouTube Shorts | 社媒 | ⚠️ Meltwater | ⚠️ | ⚠️ | P2 |
| 39 | Snapchat | 社媒 | ❌ | ❌ | ❌ | P3（采集难）|
| 40 | jd（中国）| 电商 | ❌ | ❌ | ❌ | P3（非出海重点）|
| 41 | tmall（中国）| 电商 | ❌ | ❌ | ❌ | P3（非出海重点）|
| 42 | shein | 独立站 | ❌ | ❌ | ❌ | P3 |
| 43 | medical | 独立站 | ❌ | ❌ | ❌ | P3（B2B）|
| 44 | 母婴零售店 | 线下 | ❌ | ❌ | ❌ | P3（采集方式待定）|
| 45 | 综合商超/展会/医院 | 线下 | ❌ | ❌ | ❌ | P3 |
| 46 | 线下（综合）| 线下 | ❌ | ❌ | ❌ | P3 |
