---
name: voc-labeling-spec-v2
description: VOC 自动打标全链路说明书 v2 — 基于真实系统数据（7 个数据平台，476 万行 fact_voc_raw，271 万行 voc_labeled），覆盖完整打标架构、字段说明、质量门禁。面向业务和领导的阶段性汇报。2026-08-07 重写版本，修正了 v1 的数据源错误。
title: VOC 自动打标全链路说明书 v2
doc_type: spec
module: voc-auto-labeling
topic: labeling-spec
status: superseded
created: 2026-08-07
updated: 2026-08-12
owner: self
source: human+ai
audience: business-leader
data_source_verified: system_data/CLAUDE.md
dictionary_source: system_data/main_dim/output/dictionaries/dim_tag_v6.3_final_v2.csv
superseded_by: docs/architecture/architecture-voc-product-capability-map-vnext.md
---

# VOC 自动打标全链路说明书 v2

> **已于 2026-08-12 失效**：本文的 7 平台、476 万、98.7% 和 v6.3 是历史快照，不可作为当前执行输入。当前数字见 current-state，候选执行合同见 vNext 能力图谱。正文保留用于历史追溯。

> **说明**：本文档基于 `system_data/CLAUDE.md`（截至 2026-05-23）和生产字典 `dim_tag_v6.3_final_v2.csv` 撰写，所有数据均有来源文件印证。
> **导航**：完整文档地图见 `docs/INDEX.md`，文档管理规范见 `docs/DOC-STANDARD.md`。

---

## 执行摘要

| 问题 | 答案 | 来源 |
|---|---|---|
| 数据来源有几个平台？ | **7 个**（Amazon / Zendesk / Trustpilot / Meltwater / Reddit / Facebook / Instagram）| `system_data/CLAUDE.md` |
| 全量数据有多少？ | `fact_voc_raw` 共 **476 万行** | 同上 |
| 已打标多少？ | `voc_labeled` **271 万行（98.7%）** | 同上 |
| 标签字典有多少标签？ | **2,346 个**（生产 manifest 有 3,146 个）| `dim_tag_v6.3_final_v2.csv` |
| 打标精度怎么样？ | 加权精度 0.79（SHARD 002-006 drift judge）| `architecture-voc-project-current-state-stable.md` |
| 汇报在哪里？ | `presentation/dist/nlp-voc-report-standalone.html` | — |

---

## 第一章：数据来源（7 个平台，真实全景）

### 1.1 各平台数据概况

| 平台 | 数据库表 | 行数 | AIPL 节点 | 特点 |
|---|---|---|---|---|
| **Amazon（含竞品）** | `stg_amazon_review` | 594,973 | L1（首用体验）| 有 ASIN 精确对应 SPU，评分 1-5 星 |
| **Zendesk（客服工单）** | `stg_zendesk_ticket` | 696,856 | L2（忠诚/售后）| 月度文件，含大量结构化工单字段，SPU 桥接 78.6% |
| **Trustpilot** | `stg_trustpilot_review` | 37,628 | L1（首用体验）| 品牌综合评价，修复后从 2K 扩展到 37.6K |
| **Meltwater（社媒监听）**| `stg_meltwater_voc` | 75,291 | I（兴趣调研）| 覆盖 TikTok/Instagram/Reddit/YouTube/X 等 12 个社媒平台 |
| **Reddit** | `stg_reddit_post` | 136 | A（认知种草）| UGC 自发讨论，Post 粒度 |
| **Facebook** | `stg_facebook_post` | 269 | L3（推荐/UGC）| 品牌主页内容 |
| **Instagram** | `stg_instagram_post` | 535 | L3（推荐/UGC）| 品牌主页内容 |
| **汇总** | `fact_voc_raw` | **4,760,014** | — | 7 信源去重合并 |
| **已打标** | `voc_labeled` | **2,715,624** | — | 98.7% 已打标（2,679,573 条 tagged）|

### 1.2 数据质量分层

打标前每条 VOC 记录经过质量评分（`voc_quality_score()`），分 A/B/C/D 四档：

| 等级 | 行数 | 处理方式 |
|---|---|---|
| A（高价值）| 548,487 | 优先打标 |
| B（常规）| 658,673 | 正常打标 |
| C（低质量）| 4,298 | 打标但降低置信度权重 |
| D（噪声）| 不进 LLM | 自动过滤，不送 LLM |
| NULL（待评分）| 919,912 | 打标时自动评分 |

### 1.3 产品数据桥接

| 数据资产 | 规模 | 说明 |
|---|---|---|
| ASIN 产品数据 | 9,259 ASINs 已导入 | ASIN→SPU 桥接，覆盖率 97.8% |
| SPU 主数据 | `dim_asin_spu`（10,610 条）| Amazon 产品型号精确映射 |
| 社媒实体映射 | `dim_social_entity_map`（1,501 条）| 解决无 ASIN 的社媒数据品线/品类定位 |
| 用户桥接 | `dim_customer`（734K）+ `user_journey_bridge`（141 万，52.7% 覆盖）| 跨平台用户识别 |

---

## 第二章：打标前过滤规则

### 2.1 D 级自动过滤（不进 LLM）

`voc_quality_score()` 评分 D 级的记录直接跳过 LLM 打标，节约成本并避免噪声进入结果：

| D 级判定条件 | 说明 |
|---|---|
| 极短文本（< 3 个有效词）| 信息量不足以支撑语义标签 |
| 纯数字/符号 | 无语义内容 |
| 高度重复的模板回复 | 如 Zendesk 的 "Conversation with Web User XXXX" |
| 疑似刷评（重复文本 + 异常评分）| `_is_suspicious = True` |

### 2.2 平台专项过滤

| 平台 | 过滤规则 | 原因 |
|---|---|---|
| Zendesk | 空内容工单（"Conversation with Web User"）| 系统自动生成的会话头，无实质内容 |
| Meltwater | 新闻域名黑名单过滤 | 新闻报道不是用户真实声音 |
| Reddit/Facebook/Instagram | 极短帖子（< 5 词）| UGC 文本噪声过滤 |

### 2.3 置信度过滤（LLM 输出后）

LLM 打完标后，置信度 < 0.5 的标签不输出；进入 BI 看板的标签还须 ≥ 0.75（Method C 门禁）。

---

## 第三章：标签字典（2,346 个标签）

### 3.1 字典规模与分层

> **权威来源**：`system_data/main_dim/output/dictionaries/dim_tag_v6.3_final_v2.csv`

```
总标签数：2,346
生产 manifest 标签数：3,146（含品牌标签和历史扩展标签）

四层分类：
L0-通用（403个）    → 适用所有平台/产品
L1-品线专属（160个）→ 6 个品线（吸奶器/内衣服饰/喂养电器/智能母婴电器/母婴综合护理/家居家纺）
L2-品类专属（558个）→ 12 个品类（文胸/吸奶器/消毒器/温度计...）
L2-SPU专属（1,225个）→ 具体产品型号（M5/M9/BS03...）
```

### 3.2 LLM 打标时的候选池构建

关键设计：**LLM 不直接面对全部 2,346 个标签**。打标时根据每条 VOC 的产品实体信息动态构建候选池：

```
打标参数（11_full_labeling_pipeline.py）：
  提示词中标签数量：~1,000 个
  = L0(403) + L1(160) 全量
  + L2(200) + L2S(237) 基于 SPU 桥接动态选入
  D 级过滤：打标前自动排除
  并发数：20 路（DeepSeek）
```

### 3.3 AIPL 旅程与平台的对应关系

| 平台 | AIPL 节点 | 解读 |
|---|---|---|
| Amazon | L1 | 购买后使用体验反馈 |
| Zendesk | L2 | 售后/客服/退换货诉求 |
| Trustpilot | L1 | 品牌综合使用体验 |
| Meltwater | I | 社媒讨论，反映用户调研兴趣阶段 |
| Reddit | A | 社区自发分享，品牌认知阶段 |
| Facebook/Instagram | L3 | 品牌主页互动，忠诚推荐阶段 |

### 3.4 动态优先级与风险等级

字典中每个标签带有 **动态优先级**（P0-P3）和 **风险等级**：

| 优先级 | 数量 | 含义 |
|---|---|---|
| P0 | 13（字典）/ 76（系统）| 安全/高危信号，任何命中即刻响应 |
| P1 | 2,005（字典）/ 367（系统）| 主力标签，全量监控 |
| P2 | 328（字典）/ 1,873（系统）| 长尾补充标签 |

> 注：字典中优先级和系统动态优先级数量不同，系统动态优先级是基于当前命中频率实时调整的。

---

## 第四章：打标工作流（完整链路）

### 4.1 端到端流水线

```
原始 VOC 数据（7 平台，476 万行）
    │
    ▼ 【数据治理层】各平台 stg_→ 统一 schema
    │   ETL 13-20 号脚本（字段规范化/去重/翻译/SPU 桥接）
    │
    ▼ 【汇总层】fact_voc_raw（476 万行）
    │   voc_data/etl/03_stg_to_fact_voc_raw.py
    │
    ▼ 【质量评分层】voc_quality_score()（四维差异化评分）
    │   etl/20_quality_scoring.py
    │   → 标记 A/B/C/D 等级；D 级不入 LLM
    │
    ▼ 【voc_labeled 重建层】etl/08_etl_voc_labeled.py
    │   7 信源，AIPL 节点正确，透传实体字段
    │
    ▼ 【全量 LLM 闭集打标层】etl/11_full_labeling_pipeline.py
    │   DeepSeek 20 路并发，每批 500 条，checkpoint 续跑
    │   prompt：~1,000 个候选标签（L0+L1+L2动态选）
    │   输出：tag_id + confidence + evidence（原文片段）
    │           + overall_sentiment + proxy_nps
    │
    ▼ 【ABSA 增强层】etl/07_persona_labeler.py（部分执行）
    │   方面情感三元组 + 55 个用户画像原子标签
    │
    ▼ 【质量门禁】etl/09_pipeline_qa.py
    │   七层自检（覆盖率/空标签/非法 tag/orphan/标签熵）
    │
    ▼ 生产 voc_labeled（2,715,624 行，98.7% 已打标）
    │
    ▼ Superset 30 dashboards / 151 charts / 53 datasets
```

### 4.2 打标技术参数

| 参数 | 值 |
|---|---|
| LLM 主力引擎 | DeepSeek（20 路并发）|
| 兜底引擎 | Kimi |
| 并发数 | 20 |
| 每批大小 | 500 条 |
| 单批最大输出 token | 8,000 |
| 断点续跑 | `.labeling_ckpt.json`，中断后自动续跑 |
| 预估耗时（全量 210 万条）| 3-5 小时 |
| JSON 解析 | 三层容错（primary → fallback → Kimi）|
| D 级过滤 | 打标前自动排除，不计入 LLM 成本 |

---

## 第五章：打标输出字段

### 5.1 voc_labeled 核心字段

| 字段 | 类型 | 说明 |
|---|---|---|
| `review_id` | string | 唯一标识符 |
| `source_name` | string | 数据平台（amazon/zendesk_erp/trustpilot/meltwater/reddit/facebook/instagram）|
| `voc_text` | text | 评论正文（处理后）|
| `language` | string | 语言（en/de/fr/es 等）|
| `quality_tier` | string | 质量等级（A/B/C/D）|
| `aipl_node` | string | AIPL 旅程节点（按平台固定或推断）|
| `product_line` | string | 品线（通过 ASIN/SPU 桥接）|
| `voc_category` | string | 品类 |
| `spu_id` | string | SPU 编码（Amazon ASIN 或品线编号）|
| `overall_sentiment` | string | 整体情感（positive/negative/neutral）|
| `proxy_nps` | string | 代理 NPS（promoter/passive/detractor）|

### 5.2 标签字段（每条记录 1-N 个标签）

| 字段 | 类型 | 说明 |
|---|---|---|
| `labels` | JSONB 数组 | 标签列表 |
| `labels[].tag_id` | string | 标签 ID（如 `L0-GEN-003`）|
| `labels[].confidence` | float | 置信度（0-1）|
| `labels[].evidence` | string | 原文支撑片段（≤ 80 字符）|
| `labels[].sentiment_preset` | string | 该标签的情感极性 |
| `n_tags` | int | 打上的有效标签数 |

### 5.3 标签质量字段

| 字段 | 说明 |
|---|---|
| `label_source` | 标签来源（llm_deepseek / llm_kimi / rule_based）|
| `_quality_score` | 记录质量综合分 |
| `_is_suspicious` | 是否疑似刷评 |

---

## 第六章：质量评估与门禁

### 6.1 打标精度（截至 2026-07 生产实测）

| 评估对象 | 方法 | 结果 | 来源 |
|---|---|---|---|
| SHARD 002-006 加权精度 | Drift judge 判官 | 0.789881（加权）| `architecture-voc-project-current-state-stable.md` |
| 调整后上限精度 | Remediation impact audit | 0.880848（exact false-only 上限）| 同上 |
| context_blocker_policy_v3 精度 | 策略回放 | 0.86437（加权）| 同上 |

### 6.2 当前阻塞项（Gate 未通过原因）

```
当前唯一活跃下一步：review_unresolved_scope_source_lineage
- category/spu_id scope 字段：200/200 PK 均为 unresolved（0 resolved）
- 阻断原因：实体路由层尚未激活 L2-SPU 标签的完整候选池
- 解除条件：申请新的、限定 source-lineage 的 category/SPU read-only 授权
```

### 6.3 六层质量 Gate

| Gate | 说明 | 阈值 |
|---|---|---|
| L0 数据完整性 | 行数/ID/日期/source/AIPL 合法 | 无重复 ID，关键值域可解释 |
| L1 标签质量 | 覆盖率/非法 tag/orphan | orphan = 0 |
| L2 字典质量 | v6.3 vs 生产 manifest 差异 | 生产闭集字段全覆盖 |
| L3 指标可用性 | 标签→指标映射命中 | 有映射且命中 > 0 |
| L4 故事线可靠性 | 37 条故事线触发条件合法 | 无无效部门路由 |
| L5 Superset 消费一致性 | 看板回归 | 151 个 chart 200 OK |

---

## 第七章：标签字典 Trigger Conditions（Phase 8 新增）

Phase 8 为全部 2,018 个 P0/P1 标签新增了触发条件字段，解决 LLM 过度推断问题：

| 字段 | 含义 |
|---|---|
| `trigger_must_have` | 原文中必须有的明确证据（不可推断）|
| `trigger_must_not_have` | 容易误打的情形描述 |
| `trigger_confidence_floor` | 该标签最低可接受置信度（均值 0.786）|
| `trigger_negative_example` | 典型反例（英文句子 + 不打此标签的原因）|

覆盖率：P0/P1 标签 **100%**（2,018/2,018），对抗性测试 10/10 通过。

---

## 第八章：下一步（关键阻塞与优化路径）

### 8.1 当前阻塞（不执行）

| 阻塞 | 类型 | 解除条件 |
|---|---|---|
| `scope_source_lineage_unresolved` | 数据债 | 新的 source-lineage read-only 授权 |
| `production_backflow_contract` | 设计债 | 设计 batch→production upsert 合同 |
| `52_batch_only_tags_owner_disposition` | 决策债 | owner 填写 review packet |
| `shard007_holdout_validation` | 数据债 | drift adjudication 完成后激活 |

### 8.2 可执行（已就绪）

| 动作 | 工具/路径 | 预期效果 |
|---|---|---|
| Zendesk 空内容前置过滤 | `research/02-脚本工具/04-数据处理/zendesk_prefilter.py` | 降低无效打标，节约 LLM 成本 |
| 建立 Superset 标签反馈表 | `research/02-脚本工具/01-标签进化/sql/tag_feedback_schema.sql` | 业务方可标记无效标签 |
| Ground Truth 标注抽样 | `research/02-脚本工具/02-数据采样/sample_for_annotation.py` | 扩充高质量训练数据 |
| 分层 Spot Check | `research/02-脚本工具/06-诊断工具/layered_spot_check.py` | 16 维度精度矩阵评估 |

---

## 附录：关键文件路径速查

| 类别 | 路径 |
|---|---|
| 数据工程权威指南 | `system_data/CLAUDE.md` |
| 当前生产字典 | `system_data/main_dim/output/dictionaries/dim_tag_v6.3_final_v2.csv` |
| 生产 manifest | `configs/tag-dictionaries/production-dim-tag-v6-manifest-stable-20260601.csv` |
| 全量打标脚本 | `system_data/main_dim/etl/11_full_labeling_pipeline.py` |
| ETL 汇总脚本 | `system_data/main_dim/etl/08_etl_voc_labeled.py` |
| 质量评分脚本 | `system_data/main_dim/etl/20_quality_scoring.py` |
| 打标治理工作流 | `docs/workflows/workflow-voc-auto-labeling-governance-stable.md` |
| 项目当前状态 | `docs/architecture/architecture-voc-project-current-state-stable.md` |
| 主汇报 HTML | `presentation/dist/nlp-voc-report-standalone.html` |
| 文档全地图 | `docs/INDEX.md` |
