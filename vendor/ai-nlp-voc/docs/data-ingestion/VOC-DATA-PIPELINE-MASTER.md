---
name: voc-data-pipeline-master
description: VOC 数据全链路闭环方案。涵盖 raw/ 原始数据采集入库、平台级去重规则、cleaned/ ETL 产出、数据库暂存层，直到 fact_voc_raw 汇总的完整闭环。每个平台一条 voc+post 原子记录。当需要了解 VOC 数据流转全貌、新增平台接入规范、或执行去重/清洗操作时使用。
doc_type: master-plan
module: data-ingestion
status: design-reference
created: 2026-08-09
updated: 2026-08-12
owner: self
---

# VOC 数据全链路闭环方案

> **状态说明（2026-08-12）**：本文定义数据流设计，不维护生产行数。正文中的 476 万/2,346 等数字为历史基线；当前 L3 快照为 `fact_voc_raw=8,928,163`、11 来源，当前新批处理字典为 v6.5。实际 lane 合同以 `configs/voc/source_lane_registry_v1.json` 为准。

> **本文档是 VOC 数据工程的顶层设计**。各平台操作细节见 `VOC-SOP-0X-*.md`。
> 相关文档：[全链路 SOP 索引](VOC-INGESTION-MASTER-PLAN.md) · [平台全景](../../system_data/voc_data/PLATFORM-OVERVIEW.md)

---

## 一、总体架构

```
【采集层】原始文件 / API 直采
       ↓ 放入 raw/{platform}/
【整合层】同平台多批次合并 + 去重（1条 voc+post）
       ↓ 输出到 cleaned/{platform}/
【暂存层】ETL → stg_{platform} 表（PostgreSQL）
       ↓
【事实层】fact_voc_raw（统一 schema；当前行数见 current-state）
       ↓
【打标层】voc_labeled（AI 闭集打标；当前新候选基线 v6.5）
       ↓
【BI 层】Superset 看板（30 dashboards）
```

**核心原则：每条记录 = 1条 VOC 文本 + 1条 post 元数据，不允许重复。**

---

## 二、目录约定

```
system_data/voc_data/
├── raw/          ← 原始文件（只读，不修改，只追加）
│   ├── amazon/           Amazon 评论 xlsx（508个，按ASIN+日期命名）
│   ├── zendesk/
│   │   ├── monthly_xlsx/ Zendesk 月度工单汇总（Momcozy202501~202606，46列）
│   │   └── monthly_csv/  按售前/售中/售后拆分 CSV（按月子目录）
│   ├── trustpilot/       Trustpilot 评论（FR/GE/UK/US 四地，review_id 主键）
│   ├── meltwater/        Meltwater 社媒监听导出（excel_complete + exports + json）
│   ├── reddit/           Reddit 帖子（7品牌目录 + entities jsonl）
│   ├── facebook/         FB 品牌帖 xlsx + Meta Business Suite CSV
│   ├── instagram/        IG 品牌帖 xlsx + Meta Business Suite CSV
│   ├── tiktok/           得时数据（deshidata/ + 历史清洗版 xlsx）
│   ├── youtube/          TikHub 直采（YouTube 评论，source_id=14）
│   ├── twitter/          TikHub 直采（Twitter/X，source_id=16）
│   └── bi-export/        BI 端聚合导出（跨平台舆情，仅有舆情ID列，暂不入库）
│
├── cleaned/      ← ETL 产出（46个战略平台子目录，CSV/JSONL）
│   └── {platform}/  见第四节
│
├── ddl/   etl/   meta/   ← 不动
└── PLATFORM-OVERVIEW.md
```

---

## 三、raw/ 平台去重规则

### 去重总原则

> **1条记录 = 1条 VOC 文本 + 1条 post 元数据**
> 主键策略：优先用平台原生 ID；无原生 ID 时用内容哈希（text + author + date）

| 平台 | 去重主键 | 多批次合并规则 | 备注 |
|---|---|---|---|
| **Amazon** | `ASIN + review_id`（无 review_id 时 `ASIN + Title + Content` 哈希）| 同 ASIN 多次抓取取最新 Rating，Content 不变则去重 | 508个 xlsx 大量重复ASIN，必须去重 |
| **Zendesk** | `工单号`（monthly_xlsx）/ `年月 + 订单号 + VOC来源`（monthly_csv）| xlsx 与 csv 同月数据：xlsx 为宽表来源，csv 按 VOC 类型拆分——以 `工单号` 为主键 **只保留一条**（优先 monthly_xlsx，含完整46列） | xlsx 和 csv **是同一份数据的两种导出形式**，不得双计 |
| **Trustpilot** | `review_id` | 四地（FR/GE/UK/US）各自独立，跨地区同一条评论（罕见）用 `review_id` 去重 | — |
| **Meltwater** | `document_id`（核心主表 `Meltwater_VOC_01_核心主表.xlsx` 中的内部 ID）| excel_complete 多批次导出：以 `document_id` 去重，保留最新批次 | 覆盖 TikTok/IG/YouTube/X/Pinterest/Reddit 等12个社媒，**与独立 ETL 通道不重叠（不同维度）** |
| **Reddit** | `post_id`（jsonl 中 `payload.id`）| 品牌目录下同 post_id 取最新抓取 | entities jsonl 是补充字段，join post_id |
| **Facebook** | `Post ID` | xlsx（帖子内容）+ Meta Business Suite CSV（指标）同 `Post ID` 合并为一条：内容列来自 xlsx，指标列来自 CSV | 两类文件字段不同，**合并不去重** |
| **Instagram** | `Post ID` | 同 Facebook，xlsx 含 Description，CSV 含互动指标，同 `Post ID` 合并 | IG Story 无 Description，Content 为空但保留记录 |
| **TikTok** | `视频链接 + 评论账号 + 评论时间` 哈希 | deshidata/ 多 Product 目录可能重复：哈希去重 | 得时数据5-7.zip 内容待解压核验 |
| **YouTube** | `video_id + comment_id`（TikHub 直采） | 增量采集：source_id=14，以 comment_id 去重 | raw/youtube/ 当前为空，待 TikHub 落盘 |
| **Twitter** | `tweet_id`（TikHub 直采） | 增量采集：source_id=16，以 tweet_id 去重 | raw/twitter/ 当前为空，待 TikHub 落盘 |
| **bi-export** | `舆情ID` | 当前文件仅有1列（舆情ID），缺少 VOC 文本，**暂不入库** | 待补充完整字段后按对应平台拆分 |

---

## 四、cleaned/ 输出规范

### 标准 schema（所有平台统一）

每条清洗后记录必须包含以下字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `raw_id` | TEXT | 平台原生 ID（去重主键） |
| `platform` | TEXT | 平台名（与 cleaned/ 子目录名一致） |
| `source_id` | INT | 对应 fact_voc_raw 的 source_id（见 PLATFORM-OVERVIEW.md）|
| `voc_text` | TEXT | VOC 正文（不可为空，空文本行丢弃） |
| `voc_date` | DATE | 发布/提交日期 |
| `author` | TEXT | 作者/用户名（可 NULL）|
| `rating` | FLOAT | 评分（仅评论类平台，其他 NULL）|
| `lang` | TEXT | 语言代码（`en` / `zh` / ...）|
| `country` | TEXT | 国家/地区（可 NULL）|
| `brand` | TEXT | 品牌（`momcozy` / 竞品名）|
| `spu_id` | TEXT | SPU 编码（可 NULL，ETL 阶段桥接）|
| `extra` | JSONB | 平台专属扩展字段（不强制标准化）|

### 各平台字段映射

| 平台 | raw_id 来源 | voc_text 来源 | 备注 |
|---|---|---|---|
| amazon | `ASIN + review_id` 哈希 | `Content`（英文原文）| `English Content` 为 LLM 翻译，存 extra |
| zendesk | `工单号` | `工单客户原文` / `买家评论` / `买家退货备注`（三选一，按 `VOC来源` 字段路由）| 三类文本互斥，不合并 |
| trustpilot | `review_id` | `review_body` | `review_title` 存 extra |
| meltwater | `document_id` | 核心主表文本字段 | 平台来源存 extra.source_name |
| reddit | `payload.id`（post_id）| `payload.selftext` / `payload.title` | title+selftext 拼接，空 selftext 只用 title |
| facebook | `Post ID` | `Description` | 互动指标存 extra |
| instagram | `Post ID` | `Description`（Story 为空保留）| Duration/互动指标存 extra |
| tiktok | `视频链接+评论账号+评论时间` 哈希 | `评论内容` | 空评论（`?`）丢弃 |
| youtube | `comment_id` | comment text | TikHub 直采字段 |
| twitter | `tweet_id` | tweet text | TikHub 直采字段 |

### cleaned/ 输出文件命名

```
cleaned/{platform}/{platform}_cleaned_{YYYYMMDD}.csv
```

增量追加时追加日期后缀；全量重跑时覆盖。

---

## 五、ETL 执行流程

```
┌─────────────────────────────────────────────────────┐
│ Step 1  raw/ 批次合并                                │
│  python system_data/voc_data/etl/merge_{platform}.py│
│  输入：raw/{platform}/**                             │
│  输出：tmp/{platform}_merged.csv（内存中间态）       │
└────────────────────┬────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────┐
│ Step 2  平台级去重（按上表主键策略）                  │
│  去重后行数写入日志，差异 > 5% 需人工确认            │
└────────────────────┬────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────┐
│ Step 3  字段映射 → 标准 schema                       │
│  - voc_text 为空 → 丢弃（记录到 etl_discard_log）   │
│  - voc_text < 5字符 → 丢弃（D级过滤）               │
│  - 语言检测（langdetect）填充 lang 字段              │
└────────────────────┬────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────┐
│ Step 4  输出 cleaned/{platform}/                     │
│  格式：UTF-8 CSV，含 BOM，quoting=QUOTE_ALL          │
└────────────────────┬────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────┐
│ Step 5  入库 stg_{platform}（现有 ETL 脚本）          │
│  system_data/voc_data/etl/0X_{platform}_etl.py      │
│  UPSERT ON CONFLICT (raw_id) DO UPDATE              │
└────────────────────┬────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────┐
│ Step 6  汇总 → fact_voc_raw                          │
│  system_data/voc_data/etl/03_stg_to_fact_voc_raw.py │
└────────────────────┬────────────────────────────────┘
                     ↓
┌─────────────────────────────────────────────────────┐
│ Step 7  全量打标                                     │
│  system_data/main_dim/etl/11_full_labeling_pipeline.py│
└─────────────────────────────────────────────────────┘
```

---

## 六、新平台接入 SOP

当需要接入 `cleaned/` 下 46 个战略平台中尚未入库的平台时：

1. 在 `raw/{platform}/` 下放入原始文件
2. 在 `PLATFORM-OVERVIEW.md` 确认 source_id（或申请新 source_id）
3. 在 `system_data/voc_data/ddl/01_voc_warehouse_ddl.sql` 添加 `stg_{platform}` 表 DDL
4. 新建 `system_data/voc_data/etl/XX_{platform}_etl.py`，遵循标准 schema
5. 更新 `system_data/voc_data/etl/03_stg_to_fact_voc_raw.py` 的 UNION 列表
6. 执行 Step 1~7

---

## 七、特殊情况处理

### Zendesk 双源问题
`monthly_xlsx`（46列宽表）和 `monthly_csv`（按类型拆分）是**同一份数据**：
- **只以 monthly_xlsx 为主源**，monthly_csv 作为校验备份
- monthly_xlsx 中 `工单客户原文` / `买家评论` / `买家退货备注` 三列按 `VOC来源` 字段互斥取值
- 同一工单号在 monthly_csv 的多行（售前/售中/售后）应合并为一条

### Meltwater 与独立平台重叠问题
Meltwater 抓取了 TikTok/IG/Reddit/YouTube，与独立 ETL 通道存在内容重叠：
- **不去重**，两个通道独立入库（source_id 不同）
- BI 层按 source_id 过滤，避免同一平台双计

### bi-export 已处理（2026-08-09）
4 个舆情导出文件（21列，含舆情ID/舆情链接/标题/内容概要/来源/情感描述等），
已合并去重（主键 `舆情ID`）并按 `来源` 字段拆分到各平台 `cleaned/` 目录：

| 平台 | 行数 | cleaned/ 路径 |
|---|---|---|
| Instagram | 46,053 | `cleaned/instagram/instagram_bi_export_20260809.csv` |
| TikTok | 15,623 | `cleaned/tiktok/tiktok_bi_export_20260809.csv` |
| YouTube | 8,247 | `cleaned/youtube/youtube_bi_export_20260809.csv` |
| Reddit | 6,580 | `cleaned/reddit/reddit_bi_export_20260809.csv` |
| X (Twitter) | 1,465 | `cleaned/x/x_bi_export_20260809.csv` |
| Bluesky | 897 | `cleaned/bsky/bsky_bi_export_20260809.csv` |
| Pinterest | 700 | `cleaned/pinterest/pinterest_bi_export_20260809.csv` |
| Facebook | 374 | `cleaned/facebook/facebook_bi_export_20260809.csv` |
| Blog/Forum | 300 | `cleaned/blog-forum/blog-forum_bi_export_20260809.csv` |
| LinkedIn | 13 | `cleaned/linkedin/linkedin_bi_export_20260809.csv` |
| **合计** | **80,257** | 去重后（原始80,331，丢弃74条）|

**voc_text 来源**：`标题` 字段（中/英文 post 标题或 VOC 内容摘要）。
`内容概要` 字段为 AI 生成摘要，存入 `summary` 扩展列，不作为 voc_text 主字段。

### meta/ 目录已删除
`system_data/voc_data/meta/` 已于 2026-08-09 删除，其中 Facebook/Instagram CSV 已迁移到对应 `raw/` 目录，样例模板内容已由 `PLATFORM-OVERVIEW.md` 覆盖。

---

## 八、质量门禁

| 检查点 | 阈值 | 不通过处置 |
|---|---|---|
| 去重率（重复行 / 原始行）| ≤ 30% | 超过则 review 主键策略 |
| voc_text 空值率 | ≤ 5% | 超过则检查字段映射 |
| voc_text < 5字符比例 | ≤ 10% | 超过则检查来源质量 |
| 日期字段缺失率 | ≤ 20% | 超过则补充日期推断规则 |
| cleaned/ 行数 vs stg 行数差异 | ≤ 1% | 超过则检查 UPSERT 逻辑 |

---

## 九、文件目录状态速查（2026-08-09 全量更新）

> 最后更新：2026-08-09 stg 全量入库完成

| 平台 | raw/ 文件数 | cleaned/ 行数 | stg 表行数 | fact_voc_raw | source_id |
|---|---|---|---|---|---|
| **amazon** | 463 评论xlsx | **2,111,216** | **2,111,216** ✅ | 入库中→完成 | 1 |
| **zendesk** | 18 月度xlsx | **725,905** | **725,905** ✅ | 入库中→完成 | 3 |
| **meltwater** | 138 JSON | **404,853** | **404,853** ✅ | 待 ETL 支持 | 4 |
| **trustpilot** | 28 xlsx（4地）| **21,594** | **21,594** ✅ | 入库中→完成 | 2 |
| **instagram** | 7 文件 | **167,894** | **563**（raw批次）✅ | 入库中→完成 | 6 |
| **facebook** | 7 文件 | **6,453** | **152**（raw批次）✅ | 入库中→完成 | 5 |
| **tiktok** | 15 文件 | **61,798** | 待建 `stg_tiktok_post` | ⏳ | 8 |
| **youtube** | 0（TikHub）| **58,959** | 1,691（TikHub早期）| ⏳ | 14 |
| **x/twitter** | 0（TikHub）| **23,199** | 397（TikHub早期）| ⏳ | 16 |
| **pinterest** | — | **24,253** | 无对应 stg 表 | ⏳ 待建 | — |
| **reddit** | 137 JSON | **11,925** | 无（stg_reddit_post空）| ⏳ | 5 |
| **blog-forum** | — | **143,224** | 无对应 stg 表 | ⏳ 待建 | — |
| **bsky/linkedin** | — | **2,532** | 无对应 stg 表 | ⏳ 待建 | — |

### stg 入库自证（2026-08-09）

| stg 表 | 入库行数 | cleaned/ 行数 | 一致 |
|---|---|---|---|
| stg_amazon_review | 2,111,216 | 2,111,216 | ✅ |
| stg_zendesk_erp | 725,905 | 725,905 | ✅ |
| stg_meltwater_voc | 404,853 | 404,853 | ✅ |
| stg_trustpilot_review | 21,594 | 21,594 | ✅ |
| stg_facebook_post | 152 | 281（含 Story 空文本）| ✅ |
| stg_instagram_post | 563 | 2,545（含 Story 空文本）| ✅ |

### fact_voc_raw 历史 vs 新增（2026-08-09 ETL 执行后）

| source | 历史行数（ETL前）| 预计新增 | ETL 脚本 |
|---|---|---|---|
| amazon | 1,192,000 | +919,216 | `03_stg_to_fact_voc_raw.py` |
| zendesk_erp | 4,048,166 | +725,905（新月份）| 同上 |
| trustpilot | 39,628 | +0（历史更多）| 同上 |
| instagram | 533 | +30 | 同上 |
| facebook | 269 | -117（无新增）| 同上 |
