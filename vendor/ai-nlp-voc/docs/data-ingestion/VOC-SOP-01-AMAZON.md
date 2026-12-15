---
name: voc-sop-amazon
description: Amazon 评论 VOC 入库 SOP。source_id=1，主键 review_id，xlsx 格式，月度增量。
doc_type: ingestion-sop
platform: amazon
source_id: 1
status: active
created: 2026-08-09
---

# SOP-01 Amazon 评论入库说明书

---

## 1. 平台角色定位

- **数据来源**：品牌方从亚马逊后台或第三方工具（SGCS）导出的 ASIN 评论 xlsx
- **业务价值**：最高质量的消费者购后 VOC，有评分、ASIN 关联、购买验证标记
- **AIPL 位置**：L1（忠诚层 — 已购买并留评）
- **当前状态**：1,192,000 行已入库（多批次累积），增量处理为主

---

## 2. 数据存储位置

```
system_data/voc_data/amazon/*.xlsx
```

**两类文件，只处理第一类：**

| 类型 | 识别方式 | 处理 |
|---|---|---|
| 评论正文文件 | 列名含 `Content`（中文）或 `review_body` 列 | ✅ 入库 |
| 关键词聚合分析表 | 列名为 `Tag/Mentions/Percent` 或 `Keywords/Total mentions` | ❌ 跳过，这是分析产出，不是原始 VOC |

---

## 3. 原始字段 → stg 表字段映射

**stg 表**：`stg_amazon_review`

| xlsx 字段 | stg 字段 | 类型 | 说明 |
|---|---|---|---|
| `Asin` | `asin` | text | ASIN 编号 |
| `Title` | `review_title` | text | 评论标题（中文原文）|
| `English Title` | `review_title_en` | text | 英文标题（可空）|
| `Content` | `review_body` | text | 评论正文（VOC 核心字段）|
| `English Content` | `review_body_en` | text | 英文正文（可空）|
| `Verified Purchase` | `verified_purchase` | boolean | `Y`→true，其余→false |
| `Model` | `model_raw` | text | 型号原文 |
| `Rating` | `rating` | smallint | 1-5 星 |
| `Helpful` | `helpful_votes` | int | 有用票数 |
| `Reviews URL` | `review_url` | text | 含 review_id |
| `Author` | `author_name` | text | 评论者名称 |
| `Nation` | `country_code` | text | `us`→`US` 等，统一大写 |
| `Date` | `review_date` | date | 评论日期 |
| — | `source_file` | text | 文件名（basename）|
| — | `ingested_at` | timestamptz | 入库时间 now() |

**业务主键（唯一约束）**：
```sql
UNIQUE (asin, author_name, review_date)
-- 更优方案（如 Review URL 存在）：从 Reviews URL 提取 review_id
-- 格式：https://www.amazon.com/gp/customer-reviews/R37XXXXX
-- review_id = URL 中 /customer-reviews/ 后的部分
```

---

## 4. stg → fact_voc_raw 字段映射

| fact_voc_raw 字段 | 来源 | 值 |
|---|---|---|
| `source_id` | 常量 | `1` |
| `source_name` | 常量 | `'amazon'` |
| `source_file` | stg.source_file | 文件名 |
| `voc_text` | stg.review_body | 评论正文（非空过滤）|
| `language_code` | 推断 | `'en'`（英文站），多国站按 nation 字段推断 |
| `review_date` | stg.review_date | 评论日期 |
| `rating` | stg.rating | 1-5 |
| `asin` | stg.asin | ASIN |
| `spu_code_raw` | stg.model_raw | 原始型号 |
| `nation_raw` | stg.country_code | 国家 |
| `author_masked` | stg.author_name | 不脱敏（无个人信息风险）|
| `source_type` | 常量 | `'ecom_review'` |
| `data_source` | 常量 | `'amazon_export'` |

**去重规则**：`ON CONFLICT (asin, review_date) DO NOTHING`（基于 fact 表的业务主键逻辑）

---

## 5. 数据质量过滤规则

执行入库前，stg 层过滤以下行：

1. `review_body IS NULL OR TRIM(review_body) = ''` → 跳过（无文本无法打标）
2. `LENGTH(review_body) < 5` → 跳过（过短无意义）
3. `review_date IS NULL` → 跳过（fact 表 NOT NULL 约束）
4. `asin IS NULL OR TRIM(asin) = ''` → 跳过（无 ASIN 无法关联产品）

---

## 6. 入库步骤（全量/首次）

```
1. 扫描 voc_data/amazon/*.xlsx，识别含 'Content' 列的文件
2. 对每个文件：
   a. 读取全部行
   b. 过滤：去掉 Content 为空、太短的行
   c. 提取 review_id（从 Reviews URL 字段解析，格式：R[A-Z0-9]{10,}）
   d. INSERT INTO stg_amazon_review ... ON CONFLICT (asin, review_date) DO NOTHING
3. INSERT INTO fact_voc_raw (...) SELECT ... FROM stg_amazon_review
   WHERE voc_id NOT IN (SELECT stg_id FROM fact_voc_raw WHERE source_id=1)
4. 验证：SELECT count(*) FROM fact_voc_raw WHERE source_id=1
```

---

## 7. 增量更新 SOP（每月）

```
触发条件：新 xlsx 文件放入 voc_data/amazon/
执行时机：每月月初，产品数据刷新后

步骤：
1. 识别新文件（按文件名日期或 ingestion_watermark 表记录）
2. 只处理新文件中的行（按 review_date > 上次水位线）
3. INSERT INTO stg_amazon_review ... ON CONFLICT DO NOTHING
4. INSERT INTO fact_voc_raw ... ON CONFLICT DO NOTHING
5. 更新 ingestion_watermark 表：source='amazon', watermark=now()
6. 验证：新增行数 > 0，无异常
```

**水位线字段**：`ingestion_watermark` 表中 `source='amazon'` 行的 `last_ingested_at`

---

## 8. 关键注意事项

1. **文件类型鉴别**：入库前必须检查 xlsx 列名，只处理含 `Content` 字段的文件
2. **多国评论**：`Nation` 字段值包含 `us`, `uk`, `de`, `fr`, `jp` 等，统一大写后存 `country_code`
3. **型号字段复杂**：`Model` 字段格式如 `Color:TitaniumPattern Name:Thermometer`，存为 `spu_code_raw` 原始值，SPU 关联通过 `dim_asin_spu` 表后续补全
4. **重复批次**：同一 ASIN 的评论可能在多个 xlsx 中出现，stg 层唯一约束是防重第一道防线
5. **中英双语**：部分文件含中文评论和英文翻译两列，优先用英文（`English Content`），为空则用原始 `Content`
