# 客户声音工作台 · 真实上线数据需求文档

> 本文档依据工作台现有数据库结构（[0001_cr01_to_cr14.sql](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/migrations/0001_cr01_to_cr14.sql)、[0005_connector_b4.sql](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/migrations/0005_connector_b4.sql)、[0009_collection_jobs.sql](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/migrations/0009_collection_jobs.sql)）、数据集注册表（[dataset_registry.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/core/dataset_registry.py)）、平台适配器（[adapters.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/connectors/adapters.py)）、隐私脱敏引擎（[pii.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/core/pii.py)）与模型门禁工具（[golden_eval.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/nlp/golden_eval.py)）编写，所有字段名与阈值均与现行代码一一对应。【实证】

---

## 1. 文档定位与上线里程碑

本工作台的前端页面骨架、数据口径计算、脱敏双检与交互闭环均已完成封板。距离真实上线，当前需要把演示数据（WarmSprout）替换为**真实业务数据**，并让真实打标模型通过准入门禁。

为兼顾「尽快用本地真实数据跑起来」与「正式对外完整上线」，数据准备分为两个里程碑：

- **里程碑 A（测试环境 / 对内试点上线）**：备齐 **P0-门禁数据（246 条 60 主题金标）** + **P0-底座数据（1 本品 + 3–10 竞品档案与公开评论）** + 1 把大模型打标密钥（环境变量注入）。即可完整替代演示数据，跑通总览、商品排行、1+10 竞品对比矩阵、单品详情、智能查数、效果回看及 `#1/#3/#4/#7` 四类核心报告。
- **里程碑 B（正式对外全量上线）**：补齐 **P1 私有经营闭环数据**（订单/退货、客服工单/买家消息、运营补充表）、**P2 扩展场景数据**（物流理赔、社媒、问答与 Listing 文案、广告搜索词、AI 搜索可见性）以及**持续自动同步机制**（保证数据 48 小时内持续新鲜，不触发过期告警）。

---

## 2. 全局数据需求总览（4 档优先级）

### 2.1 数据集分级与解锁总表

| 优先级 | 编号 | 数据名称 | 系统代码状态 | 缺失时界面表现 | 补齐后解锁的核心能力 |
|---|---|---|---|---|---|
| **P0-门禁** | `A7` | 60 核心主题分层金标集（246 条） | 评测与审批链已就绪（默认 fail-closed，未过门禁拒绝写入可计数标签） | 真实模型无法写 `is_countable=1`（统计计数开关） | 解锁真实大模型线上打标，让全站真实数据自动产出可计数主题占比与 P0 安全预警 |
| **P0-底座** | `产品库` | 监测商品档案（1 本品 + 3–10 竞品） | 建档接口与表已就绪 | 新用户空态 / 演示商品 | 建立本品与竞品对照关系、站点归属与健康分排行基准 |
| **P0-底座** | `D01/D02/D03/D11` | 公开商品评论（Amazon / Walmart / 独立站） | 批量入库接口与独立站适配器已就绪；DIH 自动采集待接通 | 显示「未接入」引导，不出 0 | 解锁总览风险/机会、健康分、估算 NPS、1+10 矩阵、原话明细库、智能查数、报告 `#1/#3/#4` |
| **P1-闭环** | `D09/D10` | 店铺订单汇总与退货明细/退货原因 | Amazon CSV 上传与 Shopify 只读适配器已就绪；Amazon SP-API 待审批 | 退货率不计入健康分；无退货原因交叉验证 | 解锁真实退货占比（健康分 20% 权重）、退货与评论交叉核验、报告 `#7` 完整归因 |
| **P1-闭环** | `D18/D17/D16` | 客服工单（Zendesk/eDesk）、买家消息、卖家反馈 | Zendesk/eDesk/邮件中继/D16 CSV 均已就绪 | 私有渠道无数据；无法提前捕获客诉 | 在公开差评爆发前提前触发 P0 安全预警；点亮客服视角「全部私有渠道」；补齐自家售前问答 |
| **P1-闭环** | `D27/D14/D23/D24` | 卖家运营补充 CSV（批次/问卷 NPS/能力标签/成本） | 4 种 CSV 校验与解析器已就绪 | 按默认时滞估算批次、按星级估算 NPS、不显损失金额 | 解锁生产批次异常归因、真实问卷校准 NPS、新品能力匹配、退货损失金额测算 |
| **P2-扩展** | `物流理赔` | 仓储履约时效、承运商轨迹与破损理赔明细 | 已预留 `fulfillment` 数据域与前端展示位 | 总览第 3 区、单品 Tab 4 标「未接入」 | 点亮总览「物流与包装破损」、单品站点与物流通道矩阵、报告 `#7` 物流归因 |
| **P2-扩展** | `D06` | 站外社媒公开讨论（Reddit / TikTok / YouTube / Instagram） | 消费接口已就绪；DIH 5 个 Reddit 端点待放通 | 报告 `#6` 处于「需先接入数据源」锁态 | 解锁报告 `#6 《品牌心智与社媒舆情月报》` 与站外品牌联想分析 |
| **P2-扩展** | `D08 + Listing` | 商品页买家问答（Q&A）与本品当前 Listing 文案 | 测试期竞品 Q&A 暂不采【已确认】；自家问答先走 D18 工单 | 总览「站内问答」标「未接入」；报告 `#5` 标「部分维度待接入」 | 点亮总览「站内问答与售前顾虑」、Listing 过度承诺检测、报告 `#5` 完整版 |
| **P2-扩展** | `D13/D26` | 站内广告搜索词与投放转化（Amazon Ads / AD-Growth） | 适配器与 `ad_search_term_rows` 表已就绪 | 连接页「广告搜索词」基石卡标「未接入」 | 点亮连接页 4/4 核心声源；对照「高花费低转化搜索词」与评论痛点 |
| **P2-扩展** | `D34` | AI 搜索可见性采样（30 问 × 4 平台 × 3 次） | 统计引擎、三表结构与报告 `#8` 已就绪 | 总览「AI 搜索可见度」标「未接入」；报告 `#8` 锁态 | 解锁报告 `#8 《AI 搜索可见性报告》`（可按指示放到正式上线前再接【已确认】） |

### 2.2 8 类标准报告 × 数据源就绪矩阵

系统在 `GET /api/v1/workbench/reports/templates`（[server.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/api/server.py#L1495-L1570)）按真实入库数据自动判定每类报告的可生成状态：【实证】

| 编号 | 报告名称 | 所属分组 | 必需数据源（缺失即阻断生成） | 增强数据源（缺失则标「部分维度待接入」或声明局限） |
|---|---|---|---|---|
| **#1** | 新品机会清单 | 找机会 | `D01–D03` 公开评论（本品 + 竞品） | `D23` 商品能力标签、`D06` 社媒 |
| **#2** | 站点进入与品类扩张报告 | 找机会 | 多站点公开评论（如 US/DE/JP） | 扩站本地声量与季节趋势历史数据 |
| **#3** | 月度 NPS 与竞品对标报告 | 盯竞品与口碑 | 公开评论（本品 + ≥ 3 款竞品） | `D14` 问卷 NPS 锚点（无则走星级估算并带强免责声明） |
| **#4** | 竞品动态与情绪周报 | 盯竞品与口碑 | 公开评论（本品 + 竞品，含近 21 天连续周次） | 私有渠道工单/退货（用于补充预警） |
| **#5** | 卖点矩阵与 Listing 优化包 | 促转化 | 公开评论（分站点好评与竞品差评） | `D08` 站内商品问答（Q&A）+ 当前 Listing 文案 |
| **#6** | 品牌心智与社媒舆情月报 | 促转化 | `D06` Reddit / TikTok / YouTube / Instagram 社媒讨论 | 公开评论（用于对照站内外心智差） |
| **#7** | 质量事件与经营月度复盘 | 控风险与复盘 | 公开评论 + 私有退货/工单（`D10/D18`） | `D27` 生产批次表 + 仓储履约/破损理赔明细 |
| **#8** | AI 搜索可见性报告 | 控风险与复盘 | `D34` AI 搜索可见性采样（`ai_visibility_runs` ≥ 1 轮） | 历史多期采样（用于两期显著性检验） |

---

## 3. P0-门禁数据详解：60 核心主题分层金标集（246 条）

### 3.1 为什么必须准备新金标

- 工作台实行**“规则兜底标签永不计入统计”**硬红线（数据库约束 `CHECK (label_method <> 'rule' OR is_countable = 0)`）。
- 打标路由器默认 **fail-closed**（无通过门禁的真实模型回执时直接拒写计数标签，绝不静默降级）。
- 上游历史金标 `golden_set_human149.jsonl`（125 条）使用的是旧母婴 `TAG_*` 体系，既不在 60 个跨品类主题闭集内，也缺少 `first_theme`（首要主题）与双人仲裁前独立标注列，无法通过准入验收。【实证】

### 3.2 金标文件格式与逐字段规范（JSONL）

文件编码 `UTF-8`，每行一条完整 JSON 对象，禁止空行混入非法文本：

| 字段名 | 类型 | 必填 | 允许值与校验规则（[golden_eval.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/nlp/golden_eval.py#L135-L210)） | 说明 |
|---|---|---|---|---|
| `review_id` | string | **必填** | 全文件唯一，不可重复，不可含连续 11 位手机号样数字 | 单条样本唯一编号，建议前缀 `gold_` |
| `text` | string | **必填** | 非空字符串，**必须已完成个人信息脱敏** | 买家真实原话（评论/退货原因/脱敏工单） |
| `language` | string | **必填** | ISO 语言代码，如 `en` / `de` / `ja` / `fr` / `zh` | 原文语种 |
| `golden_overall_sentiment` | string | **必填** | 严格枚举：`positive` / `neutral` / `negative` | 人工仲裁后的整条情感极性 |
| `golden_proxy_nps` | string | **必填** | 严格枚举：`promoter` / `passive` / `detractor` | 人工仲裁后的推荐意愿分层 |
| `golden_first_theme` | string | **必填** | 必须是 [themes_60_core.json](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/nlp/themes_60_core.json) 中的合法 `theme_id`（如 `THM-PQ-01`） | 人工仲裁后的**首要核心主题**（须包含在 `golden_labels` 内） |
| `golden_labels` | string[] | **必填** | 非空数组，每项须在 60 主题闭集内，且包含 `golden_first_theme` | 人工仲裁后的全部适用主题标签（允许 1–3 个） |
| `annotator_a_first_theme` | string | **必填** | 60 主题闭集内合法 `theme_id` | 标注员 A **独立盲标（仲裁前）**的首要主题 |
| `annotator_b_first_theme` | string | **必填** | 60 主题闭集内合法 `theme_id` | 标注员 B **独立盲标（仲裁前）**的首要主题 |
| `source_domain` | string | 选填 | `review` / `return` / `service_ticket` / `buyer_message` | 建议填写，用于按渠道复核误差分布 |
| `category` | string | 选填 | 如 `母婴喂养` / `小家电` / `家居户外` | 建议填写，验证跨品类泛化能力 |

**标准单行 JSONL 示例**：

```json
{"review_id":"gold_0001","text":"Charged overnight and the USB-C port became too hot to touch.","language":"en","source_domain":"review","category":"母婴喂养","golden_overall_sentiment":"negative","golden_proxy_nps":"detractor","golden_first_theme":"THM-PQ-01","golden_labels":["THM-PQ-01","THM-PQ-07"],"annotator_a_first_theme":"THM-PQ-01","annotator_b_first_theme":"THM-PQ-01"}
```

### 3.3 样本抽样建议与三层准入门禁

1. **总样本量**：**≥ 246 条**，建议覆盖 6 大主题域、5 个 P0 安全合规主题以及主要销售语种（英语为主，含德/日/法等小语种样本）。
2. **重点必验主题支持量**：核心高频主题（如电气过热、功能故障、密封渗漏、电池续航、物流破损、客服响应等）建议单主题金标样本 **≥ 30 条**；不足 30 条的主题在报告中会被显式标为 `unverified`（未验证），不冒充通过。
3. **三层量化门禁（全分母不缩减，模型超时/空返回均按答错计）**：
   - **层 1（整体首要主题说中率）**：`≥ 0.80`（低于 `0.60` 直接一票否决），且模型有效响应覆盖率 `≥ 0.90`。
   - **层 2（双人标注一致性）**：基于仲裁前 `annotator_a_first_theme` 与 `annotator_b_first_theme` 计算的 Cohen's κ（两人独立判断一致度指标，剔除随机碰巧一致的影响）`≥ 0.61`。
   - **层 3（逐主题精确率下界）**：必验主题或样本量 ≥ 30 的主题，精确率的 Wilson 95% 置信下界（考虑样本量后的保守准确率底线）`≥ 0.70`；零预测必验主题直接判不通过。
4. **一键验收命令**：

```bash
export DEEPSEEK_API_KEY="仅在独立安全环境导出，勿入库"
python3 -m backend.nlp.golden_eval <本地246条金标.jsonl> \
  --provider deepseek --api-key-env DEEPSEEK_API_KEY \
  --tags-trusted --strict-closed-set --prd-gate \
  --min-tag-support 30 --timeout 20 --max-budget-usd 2.0 \
  --out artifacts/a7_deepseek_receipt.json
```

通过后，后端配置 `VOC_REAL_TAGGER_ENABLED=true` 与 `VOC_TAGGER_GATE_RECEIPT=artifacts/a7_deepseek_receipt.json`，即可在服务层指纹校验一致后自动写入 `is_countable=1` 真实标签（[serving.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/nlp/serving.py)）。

---

## 4. P0-底座数据详解：商品档案与公开评论

### 4.1 监测商品档案（`monitored_products` 表）

每个监测组由 **1 款本品 + 3 至 10 款同品类竞品** 组成（支持同一工作区追加多个本品）：

| 字段名 | 类型 | 必填 | 约束与示例 |
|---|---|---|---|
| `external_sku_or_asin` | string | **必填** | 平台商品编码，如 Amazon ASIN `B0XXXXXXXX` 或独立站 SKU（同一商品在评论、订单、退货、工单中必须使用同一编码关联） |
| `title` | string | **必填** | 商品展示名称（卖家可读简称，建议 30 字内） |
| `is_own_product` | int | **必填** | `1` = 本品（`slot_index = 0`）；`0` = 竞品（`slot_index` 取 `1..10`） |
| `platform` | string | **必填** | `amazon` / `shopify` / `walmart` / `tiktok` |
| `site` | string | **必填** | 站点域名，如 `amazon.com` / `amazon.de` / `amazon.co.jp` / `brand.myshopify.com` |
| `country_code` | string | **必填** | 两位国家码：`US` / `DE` / `JP` / `UK` / `FR` / `CA` 等 |
| `category` | string | **必填** | 所属品类，如 `母婴喂养` / `便携家电` |

> **关键约束**：至少配置 **3 款有效竞品**，系统才会计算「竞品中位基准」（少于 3 款竞品时，总览与 1+10 矩阵不展示竞品中位数，避免极值失真）。【实证】

### 4.2 公开商品评论（`D01` Amazon / `D02` Walmart / `D03`&`D11` 独立站）

工作台已内置租户隔离批量入库接口 `POST /api/v1/workbench/collections/ingest`（[onboarding.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/connectors/onboarding.py#L277-L420)），本地真实评论清洗成 JSON 后可直接调用该接口入库，自动执行脱敏双检与去重。

#### 字段规范

| 字段名 | 类型 | 必填 | 规则与说明 |
|---|---|---|---|
| `sku` 或 `asin`（或 `product_id`） | string | **必填** | 必须命中当前工作区 `monitored_products` 中的本品或竞品 |
| `external_review_id`（或 `review_id`） | string | **强烈建议** | 平台原始评论 ID，用于幂等去重（重复导入不重复计数） |
| `text`（或 `content`） | string | **必填** | 评论正文（建议将 `title + " " + body` 拼接），严禁含真实买家姓名/邮箱/电话 |
| `rating` | number | **必填** | `1.0` 至 `5.0` 浮点或整数星级（用于平均星级、健康分与星级估算 NPS） |
| `occurred_at` | string | **必填** | ISO 日期或时间格式，如 `YYYY-MM-DD` 或 `YYYY-MM-DDTHH:MM:SSZ`（用于 12 周趋势与近 21 天环比） |
| `country_code` | string | **必填** | 两位国家码（`US` / `DE` / `JP` 等），驱动站点筛选与多语种分布 |
| `language`（或 `source_lang`） | string | **必填** | 语种码（`en` / `de` / `ja` / `fr` / `es` / `zh` 等） |
| `platform` | string | 选填 | 默认继承商品平台，可选 `amazon` / `walmart` / `shopify` |
| `site` | string | 选填 | 默认继承商品站点，如 `amazon.com` |
| `is_vine` | boolean | 选填 | `true` / `false`，是否 Amazon Vine 赠品评价；前端默认勾选排除 Vine，建议如实提供 |
| `translated_zh` | string | 选填 | 如本地已有中文译文可直接传入，展示时标注 `[机器翻译]`；未传时可后续批量补齐 |
| `source_domain` | string | 选填 | 公开评论固定填 `review` |

#### 样本量与时间分布门槛（由系统门禁硬编码决定）

| 维度 | 硬底线（低于则降级/阻断） | 上线推荐值 | 对应规则出处 |
|---|---|---|---|
| **单本品可计数样本** | `< 5` 条报告自检硬阻断；`< 10` 条总览发现不出比例、仅显条数 | **≥ 30–100 条/本品**（过 X1 推荐底线 30 条，95% 置信区间更收敛） | [sound_base.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/analytics/sound_base.py#L326-L345)、[workspace_views.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/analytics/workspace_views.py#L30) |
| **单款竞品样本** | 单个主题单元格 `< 3` 条降级显示「样本不足」不出比例 | **≥ 15–30 条/竞品**，10 款竞品合计 **≥ 150–300 条** | [workspace_views.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/analytics/workspace_views.py#L28) |
| **时间跨度与连续性** | 连续断档 `> 7 天` 触发 X4 软降级告警 | 覆盖 **近 90–180 天** 连续周次（保证 12 周走势与近 21 天环比均有样本） | [sound_base.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/analytics/sound_base.py#L402-L421) |
| **重复 / 水军比例** | `> 15%` 软降级，`> 35%` 硬阻断 | 入库前完成基础去重，重复率 `< 5%` | [sound_base.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/analytics/sound_base.py#L378-L400) |

#### 批量入库报文示例（`POST /api/v1/workbench/collections/ingest`）

```json
{
  "items": [
    {
      "asin": "B0XXXXXXXX",
      "external_review_id": "rev_amz_0001",
      "platform": "amazon",
      "site": "amazon.com",
      "country_code": "US",
      "language": "en",
      "rating": 1,
      "is_vine": false,
      "occurred_at": "YYYY-MM-DD",
      "text": "The silicone seal started leaking after three weeks of daily use.",
      "translated_zh": "日常使用三周后，硅胶密封圈开始漏水。"
    }
  ]
}
```

---

## 5. P1-经营闭环数据详解：订单/退货、工单/消息与运营表

以下 3 类数据均为**本品私有数据**（竞品无需也不应提供）。后端解析与 CSV 通道已全部就绪，单次 CSV 上传上限 **2 MB**（超 2 MB 可分片上传或走服务端脚本直导）。

### 5.1 Amazon 过渡期 CSV 与 Shopify 订单/退货（`D09` / `D10` / `D16`）

连接页「上传数据文件」已支持直接上传这 3 类报表（[adapters.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/connectors/adapters.py#L253-L257)），**列名不区分大小写，但必须精确匹配以下英文表头**：

| 数据集代码 | 业务名称 | 必填列名（缺一即报 `missing_columns`） | 推荐可选列 | 说明与校验规则 |
|---|---|---|---|---|
| **D09** | Amazon 订单报告 | `amazon-order-id`, `purchase-date`, `sku`, `order-status` | `quantity`, `item-price`, `sales-channel` | 关联本品 SKU；`sku` 必须已在 `monitored_products` 中建档 |
| **D10** | Amazon 退货报告 | `order-id`, `return-date`, `sku`, `reason` | `customer-comments`, `status`, `disposition` | `reason` + `customer-comments` 拼接成退货原话入库，直接参与商品健康分退货率计算（20% 权重） |
| **D16** | Amazon 卖家反馈（Seller Feedback） | `order-id`, `date`, `rating`, `comments` | `sku`（强烈建议补齐，单本品工作区可自动归属） | `rating` 必须在 `1`–`5` 之间；入库归为 `buyer_message` 域 |

> **自动隐私剔除**：即使卖家从 Amazon 后台直接导出原表，系统也会在解析第一刻自动丢弃全部 18 类隐私列（`buyer-email`, `buyer-name`, `buyer-phone-number`, `recipient-name`, `ship-address-1/2/3`, `ship-postal-code`, `customer_name/email/phone`, `rater-email` 等），并在上传记录中透明展示已剥离列名。【实证】

### 5.2 自家客服工单与买家消息（`D18` Zendesk / eDesk / `D17` Amazon 买家消息）

| 数据源 | 接入方式 | 必填字段 | 关键业务规则 |
|---|---|---|---|
| **D18 Zendesk 客服工单** | 只读 OAuth（scope 仅 `read`）或离线脱敏 JSON/CSV 导入 | `id`（工单 ID）、`sku`（关联本品）、`subject` + `description`（买家问题描述）、`created_at`、`country_code`/`language`；可选 `tags` 或 `is_pre_purchase_qa` | 当 `tags` 含 `pre_purchase` / `pre-purchase` / `pre_sales` / `presales` / `qa` / `d18` 时，自动归类为**售前问答**，直接支撑问答缺口分析；**严禁导入客服/内部员工回复，只保留买家原话** |
| **D18/D17 eDesk 来信** | 只读 API 令牌直连（免 SP-API 审批） | 同上，系统自动按 `connector_records` 的单向哈希关联多轮对话，不存原始工单号与联系人 | 同上，仅采集买家侧消息 |
| **D17 Amazon 买家消息** | 租户专属邮件中继转发（`mail_relay_routes`） | 卖家中心通知转发即可，系统自动剥离买家邮箱、订单号与附件链接 | 需完成部署与收信域名配置（`F3`）后开启自动收信 |

> **重要提醒**：私有渠道工单/退货记录通常**无星级**（`rating = null`），前端与后端已完整兼容无星级展示，**导入时请保留为空，切勿伪造 1 星或 3 星**。【实证】

### 5.3 卖家内部运营补充表（4 张可选 CSV，已内置解析器）

对应连接页上传通道与 [adapters.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/connectors/adapters.py#L434-L439)：

| 数据集代码 | 表名 | 必填列名 | 可选列 | 解锁的分析能力 |
|---|---|---|---|---|
| **D27** | 生产/入仓批次表 | `batch_id`, `sku`, `production_date`, `factory_name`, `quantity`（正整数） | `defect_rate`, `warehouse` | 按生产批次计算相对风险率（RR ≥ 2、p < 0.01 且事件 ≥ 5 触发批次异常预警），锁定问题批次而非全线排查 |
| **D14** | 问卷 NPS 表 | `response_id`, `sku`, `nps_score`（`0`–`10` 整数）, `comment`, `submitted_at` | `country_code`, `language` | `9–10` 推荐者 / `7–8` 被动者 / `0–6` 贬损者；用于校准星级估算 NPS 偏差 |
| **D23** | 商品能力/卖点标签表 | `sku`, `capability_tag`, `category` | `spec_value` | 用于新品机会匹配（结合自家研发/供应链能力排序）与 Listing 卖点差距分析 |
| **D24** | 单品与售后成本表 | `sku`, `unit_cost`（≥ 0）, `currency`（如 `USD`）, `effective_date` | `return_handling_cost`, `warranty_cost` | 将退货/差评问题折算为财务损失估算，辅助老板视角排优先级 |

---

## 6. P2-扩展场景数据详解（按需补齐，有哪项点亮哪项）

以下 5 类数据缺失时，系统严格标为「未接入」并隐藏伪造数字，不影响里程碑 A 上线；如需全量点亮总览第 3 区、连接页 4/4 基石与全部 8 类报告，需按以下规范准备：

### 6.1 仓储履约与承运商物流追踪 / 破损理赔（解锁物流矩阵与报告 `#7` 完整版）

- **数据域**：`fulfillment`
- **需求字段**：`order_id`（脱敏/哈希关联）、`sku`、`site`、`country_code`、`fulfillment_channel`（FBA / FBM / 3PL 海外仓）、`carrier`（承运商）、`shipped_at`、`delivered_at`、`delivery_delay_days`（超时天数）、`issue_type`（破损 / 漏发 / 错发 / 丢件 / 延误）、`claim_amount`（可选理赔额）。
- **最小可用量**：建议覆盖近 90 天至少 2 个履约通道或 2 个站点、异常履约样本 ≥ 20 条，才能按「站点 × 渠道」产出有意义的破损率与时效矩阵。

### 6.2 站外社媒公开讨论（`D06`，解锁报告 `#6 《品牌心智与社媒舆情月报》`）

- **支持平台**：`reddit`、`tiktok`、`youtube`、`instagram`（工作台代码识别上述 4 个平台名自动点亮报告 `#6` 就绪态，见 [server.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/api/server.py#L1490)）。【实证】
- **需求字段**：`platform`、`external_review_id`（帖子或评论 ID）、`sku`（关联本品或竞品）、`text`（标题 + 正文/高赞评论，已去作者用户名如 `u/xxx`）、`occurred_at`、`language`、`country_code`、`source_domain="review"`（或后续独立 `social` 映射）。
- **最小可用量**：建议本品 + 竞品合计 ≥ 30 条近 90–180 天真实讨论。

### 6.3 商品页问答 Q&A（`D08`）与当前 Listing 文案（解锁总览问答卡与报告 `#5` 完整版）

- **Q&A 字段（`source_domain="qa"`）**：`qa_id`、`asin/sku`、`question_text`（买家提问）、`answer_text`（可选，空表示未答）、`is_answered`（`true/false`）、`occurred_at`、`country_code`、`language`。
- **当前 Listing 文案（用于卖点缺口与过度承诺检测）**：`asin/sku`、`country_code`、`title`（当前标题）、`bullet_points`（五点描述数组）、`a_plus_text`（A+ 页面核心文案）。
- **口径说明**：【已确认】测试期竞品页 Q&A 暂不强求采集，自家售前高频提问可先由 `D18` 客服工单（标为 `pre_purchase`）覆盖；补齐 `D08` 后报告 `#5` 将从「部分维度待接入」升级为「数据就绪 · 可生成」。

### 6.4 站内广告搜索词报表（`D13` / `D26`，点亮连接页「广告搜索词」基石）

对应数据库 `ad_search_term_rows` 表（[0005_connector_b4.sql](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/migrations/0005_connector_b4.sql#L95-L126)），与买家声量分开存储：

- **必填字段**：`ad_product`（`SPONSORED_PRODUCTS` / `SPONSORED_BRANDS`）、`report_date`、`campaign_id`、`ad_group_id`、`search_term`（买家搜索词，入库脱敏并存哈希）、`impressions`（曝光）、`clicks`（点击）、`cost`（花费）、`purchases`（订单数）、`sales`（销售额）、`units_sold`（销量）、`currency`。
- **归因口径**：商品推广（SP）默认 7 天归因窗，品牌推广（SB）默认 14 天归因窗。
- **获取路径**：正式走 Amazon Ads API（待 B3 审批）或 AD-Growth 管线；测试期接受单店脱敏快照 CSV 导入。【已确认】

### 6.5 AI 搜索可见性采样数据（`D34`，解锁总览 AI 可见度卡与报告 `#8`）

对应 `ai_visibility_prompts`、`ai_visibility_runs`、`ai_visibility_answers` 三张表（[0001_cr01_to_cr14.sql](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/migrations/0001_cr01_to_cr14.sql#L332-L370)）：

- **采样矩阵**：针对品类的 **30 条冻结固定提问**（`buying` 选购 / `pain_point` 痛点 / `comparison` 对比各 10 条）× **4 大平台**（`chatgpt` / `perplexity` / `gemini` / `google_ai_overview`）× **每问独立采样 3 次**（`run_number = 1..3`，≥ 2/3 多数决）= **单期 360 条原始回答**。
- **回答表必填字段**：`prompt_id`、`product_id`、`platform`、`run_number`、`raw_answer_redacted`（完整原始回答文本）、`citation_urls_json`（引用 URL 列表）、`brand_mentioned`（是否提及品牌 `0/1`）、`brand_cited`（是否引用官网/商品页链接 `0/1`）。
- **排期状态**：按你此前指示，该项可放在正式对外上线前接入；本地若已有离线跑测结果，也可直接导入表内解锁报告 `#8`。【已确认】

---

## 7. 数据质量门禁（X1–X6）与诚实显示规则

所有真实数据入库并生成报告时，必须通过代码内置的 6 项自动数据自检（[sound_base.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/analytics/sound_base.py#L318-L460)）：【实证】

| 检查项 | 含义（通俗说明） | 软降级阈值（打警示标、放宽区间） | 硬阻断阈值（拒绝生成报告且不扣费） |
|---|---|---|---|
| **X1 样本底线** | 参与计算的最小有效条数 | `< 30` 条（提示样本偏小、区间较宽） | `< 5` 条（样本过少，不允许出报告） |
| **X2 来源/语种偏斜** | 单一渠道或单一语种占比过高 | 多源/多语种场景下单一占比 `> 85%` | — |
| **X3 重复/水军突增** | 重复文本或刷评集中度 | `> 15%` | `> 35%` |
| **X4 时间断档** | 采样时间窗内缺失连续记录的天数 | 最大断档 `> 7 天` | — |
| **X5 规则兜底污染** | 未经模型/人工核验的规则标签混入计数 | — | `> 0%`（严格零容忍） |
| **X6 跨页数值一致** | 报告、总览、商品页同一指标偏差 | — | 偏差 `> 0.0001` 直接回滚发布 |

**界面诚实显示规则（不可违背）**：
1. 未接入的数据源永远显示「未接入」，不显示 `0` 或 `0%`。
2. 本品总可计数样本 `< 10` 条时，总览发现只显示条数与原话，不出百分比；竞品矩阵单格 `< 3` 条时降级为「样本不足」（但 **P0 安全隐患豁免限制，单条即置顶报警**）。
3. 数据距离最近一次同步超过 **48 小时** 时，工作台自动展示数据过期告警条并标注滞后渠道。

---

## 8. 个人信息脱敏与安全红线（PII-First 双检）

任何真实数据在入库前与出接口前均强制执行**两道防线**（[pii.py](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/core/pii.py)）：【实证】

1. **字段黑名单硬剥离**：嵌套 JSON 中只要出现以下 9 个键名（不区分大小写），入库前一律删除：`author`、`author_name`、`buyer_name`、`customer_name`、`email`、`phone`、`address`、`shipping_address`、`reviewer_id`。
2. **正文 6 类敏感信息正则替换**：
   - 网页/附件链接 → `[附件链接]`
   - 电子邮箱 → `[邮箱]`
   - Amazon 订单号（`3-7-7` 位格式） → `[订单号]`
   - 国际/中国/北美/法国电话号码 → `[电话]`
   - 中/英/法文街道详细地址 → `[地址]`
   - 中/英/法文称呼与落款人名 → `[姓名]`
3. **自建 ID 避坑规范**：为本地数据生成 `review_id` / `voice_id` 时，**避免生成以 `13`–`19` 开头的 11 位纯数字或紧邻非字母边界的 11 位数字**，防止被中国手机号脱敏规则误判拦截；统一采用字母与下划线前缀（例如 `rev_us_00001`、`zd_ticket_0042`）。【实证】
4. **代码仓与密钥红线**：
   - 严禁把未脱敏的原始客服工单、订单表、买家消息表放进 Git 仓库。
   - 严禁把任何大模型 API Key 或平台令牌写入代码、CSV、Markdown 或命令行前缀；只能通过环境变量注入。

---

## 9. 你本地真实数据的 3 步快速落地指引

为了最快把工作台切换为你的真实品牌数据，建议按以下 3 步推进：【建议】

### 第 1 步：快速盘点你本地现有文件（只需告诉我以下 6 项，勿贴原始隐私正文）

1. **品牌与品类**：有哪些真实品牌/品类？挑哪 **1 个主力品牌（1 本品 + 3–10 竞品）** 做首个上线样板？
2. **文件清单与格式**：有哪些文件（CSV / XLSX / JSON / JSONL / SQLite）？每个文件大概多少行？
3. **来源覆盖**：分别来自哪些渠道（Amazon 评论 / Walmart / 独立站 / Amazon 订单与退货 / Zendesk 工单 / Reddit 社媒 / 广告搜索词 / Q&A）？
4. **字段表头**：每个文件有哪些列名（贴表头一行即可）？是否含 `rating`、发布日期、`ASIN/SKU`、站点/语种、`is_vine`？
5. **时间跨度**：覆盖哪段时间（是否连续覆盖最近 90–180 天）？
6. **现有标注情况**：是否已有人工标注的情感、主题或 NPS？标注体系是什么（是否需要映射到 60 主题）？

### 第 2 步：双轨并进导入测试环境

- **轨道 1（真实数据灌库）**：我为你写一个一次性脱敏导入脚本（放本地临时目录，绝不入库隐私数据），将你选定的 1 个真实品牌（1 本品 + 3–10 竞品 + 公开评论 + 私有退货/工单）按本文档规范脱敏清洗后，写入工作台测试库。
- **轨道 2（过 A7 真实打标门禁）**：从你本地真实多品类数据里分层抽样 246 条做 60 主题双人盲标，用你提供环境变量的大模型（DeepSeek / Kimi）实跑 `golden_eval.py` 拿到通过回执，再一键给已灌入的真实品牌数据跑全量真实打标。

### 第 3 步：真实数据上线验收清单（9 项全过即可对外切换）

- [ ] 246 条 60 主题金标通过三层门禁（命中率 ≥ 80%、κ ≥ 0.61、必验主题下界 ≥ 0.70）并生成匹配指纹的回执。
- [ ] `monitored_products` 至少含 1 款真实本品 + ≥ 3 款真实竞品（推荐 1+10）。
- [ ] 本品可计数有效样本 ≥ 30 条，覆盖近 90–180 天，无 > 7 天断档。
- [ ] 全量入库数据通过 `assert_zero_pii` 脱敏双检（0 条 PII 泄露）。
- [ ] 全库 `label_results` 满足规则兜底标签 `is_countable = 0`（X5 自检 0 污染）。
- [ ] 总览、商品排行、1+10 矩阵、单品 4 页签、查数、效果回看、核心报告 7 处指标数值 100% 一致。
- [ ] P0 安全原话（如有）在总览、1+10 矩阵、单品 Tab 1 与查数页均强制置顶第 1 位。
- [ ] 未接入数据源对应的扩展卡与报告（如 `#6/#8`）诚实显示「未接入 / 需先接入数据源」，零伪造数值。
- [ ] 持续增量同步通道（DIH 或定期同步/上传排程）就绪，保证数据新鲜度 ≤ 48 小时。

---

## 附录：60 个跨品类核心主题目录（v7.5.1 速查表）

供准备 246 条金标或核对本地已有标签映射时直接查阅（共 6 大域 60 主题，其中 **5 个标粗 `P0` 主题** 触发全站安全与合规强制置顶；完整中英文定义见 [themes_60_core.json](file:///Users/ll/Documents/Sage/VOC工作台/voc-workbench/backend/nlp/themes_60_core.json)）：【实证】

### 1. 产品品质与安全（Product Quality & Safety，12 项）

| 主题 ID | 风险等级 | 中文主题名 |
|---|---|---|
| **`THM-PQ-01`** | **P0** | **电气与过热安全隐患** |
| **`THM-PQ-02`** | **P0** | **物理伤害与尖锐风险** |
| **`THM-PQ-03`** | **P0** | **异味与有害化学残留** |
| `THM-PQ-04` | P1 | 开箱即损与无法开机 |
| `THM-PQ-05` | P1 | 核心功能失效与故障 |
| `THM-PQ-06` | P1 | 耐用性与早期磨损 |
| `THM-PQ-07` | P1 | 电池续航与充电异常 |
| `THM-PQ-08` | P2 | 做工瑕疵与外观缺陷 |
| `THM-PQ-09` | P2 | 材质廉价与手感不佳 |
| `THM-PQ-10` | P1 | 密封渗漏与防水失效 |
| `THM-PQ-11` | P2 | 运行噪音与异常震动 |
| `THM-PQ-12` | P1 | 批次一致性与品控波动 |

### 2. 易用性与设计（Usability & Design，10 项）

| 主题 ID | 风险等级 | 中文主题名 |
|---|---|---|
| `THM-UD-01` | P2 | 安装与初次设置困难 |
| `THM-UD-02` | P3 | 说明书不清晰或缺失 |
| `THM-UD-03` | P2 | 人体工学与使用舒适度 |
| `THM-UD-04` | P2 | 交互控件与界面易用性 |
| `THM-UD-05` | P1 | App与连接稳定性问题 |
| `THM-UD-06` | P2 | 尺寸与适配兼容性问题 |
| `THM-UD-07` | P3 | 清洁与日常维护不便 |
| `THM-UD-08` | P3 | 便携性与收纳设计 |
| `THM-UD-09` | P3 | 工业设计与外观审美 |
| `THM-UD-10` | P3 | 配件完整性与扩展需求 |

### 3. 价值与定价（Value & Pricing，8 项）

| 主题 ID | 风险等级 | 中文主题名 |
|---|---|---|
| `THM-VP-01` | P2 | 整体性价比评价 |
| `THM-VP-02` | P2 | 价格波动与买贵不满 |
| `THM-VP-03` | P2 | 促销优惠与折扣码问题 |
| `THM-VP-04` | P2 | 耗材与后续使用成本 |
| `THM-VP-05` | P1 | 订阅付费与隐性收费 |
| `THM-VP-06` | P2 | 运费关税与结算费用 |
| `THM-VP-07` | P3 | 竞品价格对比劣势 |
| `THM-VP-08` | P3 | 套装组合与规格定价 |

### 4. 物流与包装（Logistics & Packaging，10 项）

| 主题 ID | 风险等级 | 中文主题名 |
|---|---|---|
| `THM-LP-01` | P2 | 配送延迟与时效超期 |
| `THM-LP-02` | P1 | 包裹丢失或未收到货 |
| `THM-LP-03` | P1 | 运输破损与包装防护不足 |
| `THM-LP-04` | P1 | 错发商品与SKU混淆 |
| `THM-LP-05` | P1 | 少发漏发与配件缺失 |
| `THM-LP-06` | P1 | 疑似二手退货重新发货 |
| `THM-LP-07` | P2 | 物流轨迹缺失与信息不透明 |
| `THM-LP-08` | P3 | 开箱体验与礼盒包装质感 |
| `THM-LP-09` | P2 | 缺货断货与预售等待 |
| `THM-LP-10` | P3 | 承运商派送服务问题 |

### 5. 客服与质保（Customer Service & Warranty，10 项）

| 主题 ID | 风险等级 | 中文主题名 |
|---|---|---|
| `THM-CS-01` | P1 | 客服响应速度慢或失联 |
| `THM-CS-02` | P2 | 客服态度与专业度问题 |
| `THM-CS-03` | P1 | 退货流程繁琐与门槛高 |
| `THM-CS-04` | P1 | 退款延迟或金额争议 |
| `THM-CS-05` | P1 | 质保兑现与保修争议 |
| `THM-CS-06` | P2 | 换货与补发履约效率 |
| `THM-CS-07` | P2 | 售前咨询响应与选型指导 |
| `THM-CS-08` | P2 | 订单修改与取消处理 |
| `THM-CS-09` | P2 | 故障排查与技术支持质量 |
| `THM-CS-10` | P3 | 优质售后与主动关怀表扬 |

### 6. 营销与预期差（Marketing & Expectation Gap，10 项）

| 主题 ID | 风险等级 | 中文主题名 |
|---|---|---|
| `THM-ME-01` | P1 | 详情页描述与实物不符 |
| `THM-ME-02` | P2 | 主图色差与视觉误导 |
| `THM-ME-03` | P1 | 参数虚标与性能夸大 |
| `THM-ME-04` | P2 | 尺码表与规格标注不准 |
| `THM-ME-05` | P2 | 适用场景与限制说明不足 |
| `THM-ME-06` | P2 | 套装内容物清单歧义 |
| **`THM-ME-07`** | **P0** | **正品疑虑与品牌信任度** |
| `THM-ME-08` | P2 | 社媒达人种草落差 |
| **`THM-ME-09`** | **P0** | **合规认证与宣称真实性** |
| `THM-ME-10` | P3 | 超预期惊喜与口碑推荐 |
