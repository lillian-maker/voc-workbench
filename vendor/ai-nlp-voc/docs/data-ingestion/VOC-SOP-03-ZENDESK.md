---
name: voc-sop-zendesk
description: Zendesk 客服工单 VOC 入库 SOP。Zendesk 是客服系统，不是数据来源——内部有 Amazon/Shopify/TikTok/天猫/京东等多个业务平台，须按渠道名称拆分 source_id。
doc_type: ingestion-sop
platform: zendesk
source_id: "3（旧混合）/ 30-45（按渠道拆分）"
status: pending-revision
priority: P0
created: 2026-08-09
updated: 2026-08-09
---

# SOP-03 Zendesk 客服工单入库说明书（修订版）

---

## 1. 关键认知修正

> **Zendesk 是客服系统，不是数据来源。**
>
> 真正的数据来源是 Zendesk 接收的工单所来自的**业务平台**：Amazon 退货/评论、Shopify 独立站客服、天猫/京东售后、TikTok 平台工单、沃尔玛等。
>
> 现有 `source_id=3 / source_name='zendesk_erp'` 把所有渠道混为一谈，这是错误的。

---

## 2. Zendesk 数据的三层结构

```
Zendesk 工单
│
├── VOC来源（工单类型，3种）
│   ├── 客服工单    → 工单原文在 [工单客户原文] 字段
│   ├── 商品评论    → 评论文本在 [买家评论] 字段（全部来自 Amazon）
│   └── 退货留言    → 退货理由在 [买家退货备注] 字段（全部来自 Amazon）
│
├── 渠道名称（业务平台来源，22种，这才是真正的 source）
│   ├── amazon         → 71.5%（129.3万）
│   ├── shopify        → 12.7%（22.2万，独立站）
│   ├── 线下           → 5.9%（10.3万）
│   ├── 无匹配         → 4.0%（6.9万，待排查）
│   ├── tmall          → 3.6%（6.2万，天猫）
│   ├── amazon-vc      → 1.0%（1.8万）
│   ├── jd             → 1.0%（1.7万，京东）
│   ├── walmart        → 0.2%（3,610）
│   ├── tiktok         → 0.1%（2,608）
│   └── bestbuy/mercadocbt/noon/ebay/shein/cdiscount 等
│
└── 工单来源渠道（客服接入方式，与业务平台不同）
    ├── 未知           → 68.2%（几乎全是 amazon/国内平台直联）
    ├── email          → 23.3%
    ├── instagram_dm   → 0.4%（Instagram 私信工单）
    ├── sunshine_conversations_facebook_messenger → 0.1%
    └── whatsapp/voice/web 等
```

---

## 3. 全量数据统计（18 个月，2025-01 ~ 2026-06）

| 渠道名称 | VOC来源 | 总行数 | 文本率 | 真实来源 |
|---|---|---:|---:|---|
| amazon | 退货留言 | 1,028,100 | 52.0%¹ | Amazon 买家退货备注 |
| shopify | 客服工单 | 222,410 | 100% | 独立站客服对话 |
| amazon | 客服工单 | 137,326 | 100% | Amazon 买家私信 |
| 线下 | 客服工单 | 103,282 | 100% | 线下客服工单 |
| amazon | 商品评论 | 88,505 | 99.9% | Amazon 商品评论（买家评论字段）|
| 无匹配 | 客服工单 | 69,689 | 100% | 渠道待排查 |
| tmall | 客服工单 | 62,466 | 100% | 天猫售后工单 |
| amazon-vc | 客服工单 | 17,628 | 100% | Amazon VC 渠道 |
| jd | 客服工单 | 16,740 | 100% | 京东售后 |
| walmart | 客服工单 | 3,610 | 100% | Walmart 工单 |
| tiktok | 客服工单 | 2,608 | 100% | TikTok Shop 工单 |
| bestbuy | 客服工单 | 664 | 100% | Best Buy |
| mercadocbt | 客服工单 | 515 | 100% | MercadoLibre |
| noon | 客服工单 | 312 | 100% | Noon（中东）|
| ebay | 客服工单 | 284 | 100% | eBay |

¹ Amazon 退货留言的文本率 52%，是因为 [买家退货备注] 字段约 48% 为空（买家未填写退货原因）。

---

## 4. source_id 重新设计

Zendesk 应按 `渠道名称` 拆分 source_id，不再混存：

| source_id | source_name | 渠道名称 | VOC含义 | 数据量 |
|---|---|---|---|---|
| 30 | zendesk_amazon | amazon + amazon-vc | Amazon 客服工单+退货留言+商品评论 | ~128万 |
| 31 | zendesk_shopify | shopify | 独立站客服工单 | ~22万 |
| 32 | zendesk_tmall | tmall | 天猫售后工单 | ~6.2万 |
| 33 | zendesk_jd | jd | 京东售后工单 | ~1.7万 |
| 34 | zendesk_tiktok | tiktok | TikTok Shop 工单 | ~2,608 |
| 35 | zendesk_walmart | walmart | Walmart 工单 | ~3,610 |
| 36 | zendesk_offline | 线下 | 线下客服 | ~10万 |
| 37 | zendesk_other | bestbuy/mercadocbt/noon/ebay/shein 等 | 其他电商平台 | ~2,000 |
| 38 | zendesk_unknown | 无匹配 | 渠道待排查 | ~6.9万 |

> **source_id=3 旧数据保留不动**，新增量全走 30-38。

---

## 5. 文本字段规则（三种 VOC来源对应不同字段）

| VOC来源 | 主文本字段 | 存在的渠道 | 备注 |
|---|---|---|---|
| 客服工单 | `工单客户原文` | 所有渠道 | 客服对话原文，100% 有文本 |
| 商品评论 | `买家评论` | **仅 amazon** | Amazon 商品评论文本（非工单，是评论导入）|
| 退货留言 | `买家退货备注` | **仅 amazon** | 退货原因，52% 有文本，短文本多 |

**重要：三种 VOC来源的文本字段互斥，同一行只会有一个字段有值。**

```python
def get_voc_text(row):
    voc_type = row['VOC来源']
    if voc_type == '客服工单':
        return row['工单客户原文']         # 主客服对话
    elif voc_type == '商品评论':
        return row['买家评论']             # Amazon 商品评论
    elif voc_type == '退货留言':
        return row['买家退货备注']         # 退货备注
    return None
```

---

## 6. stg 表设计（单一 stg 表，按渠道路由到不同 source_id）

**stg 表**：`stg_zendesk_ticket`（已存在，沿用，新增 `channel_source_id` 路由列）

新增路由规则（ETL 执行时计算）：

```python
CHANNEL_TO_SOURCE_ID = {
    'amazon':     30,
    'amazon-vc':  30,   # 与 amazon 合并
    'shopify':    31,
    'tmall':      32,
    'jd':         33,
    'tiktok':     34,
    'walmart':    35,
    '线下':       36,
    '无匹配':     38,
}

def get_source_id(channel):
    if channel in CHANNEL_TO_SOURCE_ID:
        return CHANNEL_TO_SOURCE_ID[channel]
    return 37  # zendesk_other
```

---

## 7. stg → fact_voc_raw 字段映射

| fact_voc_raw 字段 | 来源 | 值 |
|---|---|---|
| `source_id` | CHANNEL_TO_SOURCE_ID[渠道名称] | 30-38 |
| `source_name` | 按 source_id | `'zendesk_amazon'` 等 |
| `source_file` | stg.source_file | |
| `stg_id` | stg.ticket_id（工单号）| |
| `voc_text` | get_voc_text(row)（见§5）| 三字段互斥取值 |
| `language_code` | 按 国家 字段推断 | US→en, DE→de, FR→fr, JP→ja, CN→zh |
| `review_date` | stg.review_date（VOC产生日期）| |
| `rating` | stg.rating（0→NULL）| 有星级的行才填 |
| `spu_id` | stg.spu_id（SPU编码）| Zendesk 唯一直接有 SPU 的平台 |
| `country_code` | stg.country_code（国家）| |
| `source_type` | 按 VOC来源 映射 | 客服工单→`cs_ticket`，商品评论→`ecom_review`，退货留言→`return_note` |
| `data_source` | stg.channel_name（渠道名称）| 如 `amazon`, `shopify` |
| `source_payload` | JSON | `{voc_type, sales_stage, tag_l1/l2/l3, classification_cn, 工单来源渠道}` |

---

## 8. 数据质量过滤规则

**通用**：
1. `get_voc_text(row) IS NULL` → 跳过
2. `TRIM(voc_text) = ''` → 跳过
3. `LENGTH(voc_text) < 5` → 跳过（退货留言中很多单词短语如 `Large`，可保留）
4. `review_date IS NULL` → 跳过
5. `ticket_id IS NULL OR ticket_id == 0` → 跳过

**退货留言专项**（amazon 退货留言 52% 有文本）：
- `买家退货备注` 常见模式：`Defective|Weak suction`（管道分隔符格式），保留原样入库
- 仅字段为 `Changed Mind|None` 等无信息内容，仍入库（sales_stage 等元数据有价值）

**商品评论专项**：
- 商品评论（`VOC来源=商品评论`）全部来自 Amazon，文本在 `买家评论` 字段
- 这些本质上是 Amazon 评论在 Zendesk 内的映射，与 `stg_amazon_review` 可能有重叠
- 处理策略：全量入库（source_id=30），打标时在分析层面识别重叠

---

## 9. Amazon 渠道内部再分类

Amazon 渠道下有三种 VOC，打标价值差异显著：

| VOC类型 | 行数 | 文本质量 | 打标价值 | source_type |
|---|---|---|---|---|
| 商品评论 | 88,505 | ⭐⭐⭐⭐⭐ | 高（有意愿留评的用户）| `ecom_review` |
| 客服工单 | 137,326 | ⭐⭐⭐⭐ | 高（明确问题诉求）| `cs_ticket` |
| 退货留言 | 1,028,100 | ⭐⭐ | 中（部分是管道分隔的标签式文本，部分是自由文本）| `return_note` |

---

## 10. 入库步骤（全量 + 增量）

### 全量补入旧数据（source_id=3 → 30-38 重新路由）

**决策**：不迁移旧数据（source_id=3 的 4,048,166 条保留原样），只在新增量入库时使用新 source_id。

如需分析层面修正，用视图：
```sql
-- 分析视图：统一新旧 zendesk 数据
CREATE OR REPLACE VIEW v_zendesk_voc AS
SELECT *, 
  CASE 
    WHEN source_id = 3 THEN 'zendesk_mixed_legacy'
    WHEN source_id BETWEEN 30 AND 38 THEN source_name
  END AS channel_name_display
FROM fact_voc_raw
WHERE source_id = 3 OR source_id BETWEEN 30 AND 38;
```

### 增量入库（2026-07 / 2026-08 补录）

```
步骤 1：读取 zendesk_raw/202507/*_sales_stage_all.csv
步骤 2：计算 channel_source_id = CHANNEL_TO_SOURCE_ID[渠道名称]
步骤 3：计算 voc_text = get_voc_text(row)
步骤 4：过滤空文本行
步骤 5：INSERT INTO stg_zendesk_ticket ... ON CONFLICT (ticket_id) DO NOTHING
步骤 6：INSERT INTO fact_voc_raw (source_id=channel_source_id, ...)
        ON CONFLICT DO NOTHING
步骤 7：验证
  SELECT source_id, source_name, count(*) 
  FROM fact_voc_raw WHERE source_id BETWEEN 30 AND 38 
  GROUP BY source_id, source_name;
```

---

## 11. 增量更新 SOP（月度）

```
触发条件：每月新月度 CSV 放入 zendesk_raw/YYYYMM/
执行时机：每月 5 日前

步骤：
1. 确认 zendesk_raw/YYYYMM/Momcozy{YYYYMM}_voc_sales_stage_all.csv 存在
2. 验证列名（必须含：工单号, VOC来源, 渠道名称, VOC产生日期）
3. 按渠道路由到 source_id 30-38
4. INSERT ON CONFLICT (ticket_id) DO NOTHING
5. 更新 ingestion_watermark：source='zendesk', watermark=YYYYMM
6. 预期新增：约 50,000-130,000 条/月（月份间差异大）
```

---

## 12. 关键注意事项

1. **渠道名称是真实来源**：`渠道名称` 字段才代表数据的真实业务来源，不是 `VOC来源`（那是工单类型）
2. **工单来源渠道 ≠ 渠道名称**：`工单来源渠道` 是客服接入方式（email/IM/电话），不是平台来源；`instagram_dm` 的工单实际上渠道名称可能是 `shopify`（独立站用户通过 Instagram DM 联系客服）
3. **商品评论与 Amazon stg 重叠**：`VOC来源=商品评论` 的 88,505 条是 Amazon 评论在 Zendesk 的镜像，与 `stg_amazon_review` 数据有重叠风险，建议打标前做去重分析
4. **退货留言占 58%**：退货留言是最大的单一工单类型（1,028,100 条），但文本质量低，许多只是 `Large`、`Changed Mind` 等标准选项；不要因为量大而高估 Zendesk 的 VOC 价值
5. **SPU 覆盖**：Zendesk 是目前**唯一直接有 SPU 编码**的平台，在事实表里 `spu_id` 直接填充，无需 LLM 二次关联
6. **无匹配渠道**（69,689 条）：这部分渠道信息缺失，建议从工单原文或 ASIN 推断业务来源，暂归 source_id=38
