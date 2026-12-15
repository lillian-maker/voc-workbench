---
name: voc-sop-trustpilot
description: Trustpilot 评论 VOC 入库 SOP。source_id=2，review_id 主键，多国 xlsx 格式。
doc_type: ingestion-sop
platform: trustpilot
source_id: 2
status: active
created: 2026-08-09
---

# SOP-02 Trustpilot 评论入库说明书

---

## 1. 平台角色定位

- **数据来源**：品牌方从 Trustpilot 平台导出的评论 xlsx（含 momcozy.com、竞品域名）
- **业务价值**：高可信度的第三方评测平台，含有国家、邀请/自然两类评论，竞品对比价值高
- **AIPL 位置**：L1（忠诚层）
- **覆盖国家**：US、UK、FR（法国）、GE（德国）
- **当前状态**：39,628 行已入库，缺口 ~4,308 行

---

## 2. 数据存储位置

```
system_data/voc_data/trustpilot/
├── US-VOC/   ← 美国，含 momcozy.com 全量、竞品 Philips/BabyBreza/TommeTippee
├── UK-VOC/   ← 英国，含 momcozy 暖奶器/消毒器、竞品
├── FR-VOC/   ← 法国，含 momcozy 法语评论、babymoov/beaba 竞品
└── GE-VOC/   ← 德国，含 momcozy 德语评论、philips.de 竞品
```

---

## 3. 原始字段 → stg 表字段映射

**stg 表**：`stg_trustpilot_review`

| xlsx 字段 | stg 字段 | 类型 | 说明 |
|---|---|---|---|
| `review_id` | `review_id` | text | **业务主键**，24位十六进制，如 `69d8a5d443c81ccfe529380d` |
| `review_body` | `review_body` | text | 评论正文（VOC 核心）|
| `review_title` | `review_title` | text | 评论标题 |
| `rating` | `rating` | smallint | 1-5 |
| `published_at` | `published_at` | timestamptz | 发布时间（ISO 8601）|
| `experienced_at` | `review_date` | date | 体验日期（优先于 published_at 做为时间维度）|
| `author_name` | `author_name` | text | 匿名/真名 |
| `author_country` | `country_code` | text | 国家代码，如 `US` |
| `author_review_count` | `author_review_count` | int | 评论者总评论数（可信度参考）|
| `domain` | `business_domain` | text | 评测的网站域名，如 `momcozy.com` |
| `business_name` | `business_name` | text | 品牌名 |
| `review_type` | `review_type` | text | `Invited`/`Organic` |
| `is_invited` | `is_invited` | boolean | 是否邀请评论 |
| `has_reply` | `has_reply` | boolean | 商家是否回复 |
| `reply_text` | `reply_text` | text | 商家回复内容 |
| `review_url` | `review_url` | text | 评论链接 |
| — | `source_file` | text | 文件名 |
| — | `source_country_batch` | text | 目录来源，如 `US-VOC` |

**业务主键（唯一约束）**：
```sql
UNIQUE (review_id)
```

---

## 4. stg → fact_voc_raw 字段映射

| fact_voc_raw 字段 | 来源 | 值 |
|---|---|---|
| `source_id` | 常量 | `2` |
| `source_name` | 常量 | `'trustpilot'` |
| `source_file` | stg.source_file | |
| `voc_text` | stg.review_body | 评论正文 |
| `language_code` | 按 country 推断 | `US/UK→en`，`FR→fr`，`GE→de` |
| `review_date` | stg.review_date（experienced_at）| 体验日期 |
| `rating` | stg.rating | 1-5 |
| `spu_id` | NULL（Trustpilot 无 ASIN）| 后续通过 business_domain + keyword 关联 |
| `country_code` | stg.country_code | |
| `author_masked` | stg.author_name | |
| `source_type` | 常量 | `'review_site'` |
| `data_source` | stg.business_domain | 如 `momcozy.com` |

---

## 5. 数据质量过滤规则

1. `review_body IS NULL OR TRIM(review_body) = ''` → 跳过
2. `LENGTH(review_body) < 5` → 跳过
3. `review_id IS NULL` → 跳过（无主键行为异常数据）
4. `rating = 0` → 跳过（无效评分）

---

## 6. 缺口分析与修复（~4,308 条）

当前缺口原因：旧 ETL 可能有过滤条件过严，或跳过了部分国家批次。

**修复步骤**：
```
1. 扫描全部 xlsx 文件，提取所有 review_id
2. 对比 stg_trustpilot_review 中已有的 review_id
3. 差集 review_id 即为缺失数据
4. 对缺失数据执行入库流程
5. 预期修复后 stg 行数 ≈ 43,936
```

---

## 7. 增量更新 SOP（每季度）

```
触发条件：品牌方导出新评论 xlsx，放入对应国家目录
执行时机：每季度，或有重大产品变动后

步骤：
1. 识别新文件（文件名含新日期戳）
2. 与 stg_trustpilot_review.review_id 做差集
3. 只插入差集数据 → stg → fact_voc_raw
4. 验证行数
```

---

## 8. 竞品数据处理说明

Trustpilot 数据中包含竞品品牌（Philips、BabyBreza、TommeTippee、Babymoov 等）的评论。

- **全部入库**：竞品数据同样有价值，用于竞品分析
- **区分方式**：`business_name` 字段 ≠ 'Momcozy' 的行标记为竞品 VOC
- **打标策略**：竞品 VOC 与自有品牌 VOC 使用相同标签体系打标，在分析层按 `business_name` 区分
