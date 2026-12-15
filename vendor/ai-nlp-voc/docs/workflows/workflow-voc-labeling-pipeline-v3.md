---
name: voc-labeling-pipeline-v3
description: VOC 自动打标全链路工作流设计文档 v3。涵盖 6 个节点的输入/输出字段、参数配置、节点加固方案、API 保障、已知问题修复记录。当需要执行、排查或改进打标流程时使用。
doc_type: workflow
module: labeling
status: superseded
created: 2026-08-09
updated: 2026-08-12
owner: self
superseded_by: docs/architecture/architecture-voc-product-capability-map-vnext.md
---

# VOC 自动打标全链路工作流 v3

> **已于 2026-08-12 失效**：本文的 v6.3、Provider 可用性、密钥路径和 `master_corpus` 状态不是当前执行事实。当前版本边界见字典版本文档和 vNext 能力图谱；正文仅作历史设计参考。

> **权威字典**：`system_data/main_dim/output/dictionaries/dim_tag_v6.3_final_v2.csv`（2346标签，32列）
> **API 配置**：`~/.paper2skills/llm_keys.json`
> **当前状态**：DeepSeek ✅ 可用；Kimi ❌ 账户余额不足（2026-08-09），需充值

---

## 一、全链路架构

```
fact_voc_raw (892万行)
       ↓ Node 1: quality_scoring (20_quality_scoring.py)
stg_{platform}.quality_score / quality_grade
       ↓ Node 2: voc_labeled ETL (08_etl_voc_labeled.py)
voc_labeled (624万行, AIPL 已分配)
       ↓ Node 3: full_labeling_pipeline (11_full_labeling_pipeline.py)
voc_labeled.voc_tags / dominant_sentiment / intent_type (LLM 打标)
       ↓ Node 4: pipeline_qa (09_pipeline_qa.py)
label_qa_registry (覆盖率 / tag合法率 / 平均标签数)
       ↓ Node 5: persona_labeler (07_persona_labeler.py)
voc_labeled.persona_tags
       ↓ Node 6: quality_monitor (17_tag_quality_monitor.py)
tag_monthly_volume / 异常告警
```

---

## 二、各节点规格

### Node 1 — quality_scoring（质量评分）

**脚本**：`system_data/main_dim/etl/20_quality_scoring.py`

**输入**：11 个 stg 表（无需参数）

**输出字段**：
| 字段 | 类型 | 说明 |
|---|---|---|
| `quality_score` | float 0~1 | 四维加权分（来源权威性/文本长度/元数据完整性/情感信号）|
| `quality_grade` | char(1) | A≥0.70 / B≥0.40 / C≥0.15 / D<0.15 |

**覆盖平台**（2026-08-09 新增）：
amazon / zendesk_erp / meltwater / trustpilot / reddit / facebook / instagram / **tiktok** / **youtube** / **twitter** / **community**

**运行**：`python 20_quality_scoring.py`（约 3 分钟）
**运行 verify**：`python 20_quality_scoring.py --verify`

**节点加固**：
- 每个 UPDATE 包裹 `try/except`，表不存在时 SKIP 而非崩溃
- `\?` SQL 转义警告已知，不影响执行

---

### Node 2 — voc_labeled ETL（AIPL 分配）

**脚本**：`system_data/main_dim/etl/08_etl_voc_labeled.py`

**输入**：`fact_voc_raw`（流式游标，支持 900万行不 OOM）

**关键参数**：
| 参数 | 默认 | 说明 |
|---|---|---|
| `--limit` | 10000 | 读取行数上限，全量用 9000000 |
| `--commit_every` | 2000 | 每批提交行数 |

**AIPL 映射**（v3 新增）：
| source_name | AIPL | 说明 |
|---|---|---|
| amazon / trustpilot | L1 | 电商评论 |
| zendesk_erp / zendesk | L2 | 客服工单 |
| meltwater / tiktok / youtube / twitter / community | I | 社媒内容 |
| reddit | A | 讨论社区 |
| facebook / instagram | L3 | 品牌社媒 |

**输出字段**（写入 `voc_labeled`）：
`voc_id, voc_text, source_name, source_type, review_date, rating, aipl_node, language_code, country_code, spu_id, brand_id, engagement_score`

**运行**：`python 08_etl_voc_labeled.py --limit 9000000 --commit_every 3000`

---

### Node 3 — full_labeling_pipeline（LLM 闭集打标）

**脚本**：`system_data/main_dim/etl/11_full_labeling_pipeline.py`

**输入**：`voc_labeled`（`voc_tags='[]'` 且 `quality_tier != 'D'` 且 `length > 10`）

**关键参数**：
| 参数 | 默认 | 说明 |
|---|---|---|
| `--limit` | 100000 | 单次打标上限 |
| `--chunk` | 500 | 每批 VOC 数（送 LLM 的批大小）|
| `CONCURRENT` | 20 | DeepSeek 并发数 |

**标签字典分层策略**（v3 修复 L0/L1 被挤出问题）：
```
L0-通用     全部纳入 (~403个) — 必须
L1-品线专属  全部纳入 (~160个) — 必须
L2-品类专属  配额 200个
L2-SPU专属  剩余配额 ~237个
总计 prompt 中约 1000 个标签
```

**API 配置**（`~/.paper2skills/llm_keys.json`）：
| 项 | 值 |
|---|---|
| 主力模型 | `deepseek-v4-flash`（读取 `default_model`）|
| fallback 1 | Kimi `kimi-k3`（账户余额不足时跳过）|
| fallback 2 | `deepseek-v4-pro`（Kimi 不可用时自动切换）|
| max_tokens | **16000**（reasoning ~4000 + output ~500, 需留足空间）|
| 重试次数 | 3 |

**输出字段**（更新 `voc_labeled`）：
`voc_tags (JSONB), persona_tags, dominant_sentiment, intent_type, snapshot_id, labeled_at`

**checkpoint**：`system_data/main_dim/output/.labeling_ckpt.json`（断点续跑，存已完成 voc_id 集合）

**运行示例**：
```bash
# 测试 1000 条
python 11_full_labeling_pipeline.py --limit 1000 --chunk 50

# 全量（不要同时跑）
python 11_full_labeling_pipeline.py --limit 6000000 --chunk 500
```

---

### Node 4 — pipeline_qa（QA 验证）

**脚本**：`system_data/main_dim/etl/09_pipeline_qa.py`

**输入**：`master_corpus`（金标样本，当前为空，需要人工填充）

**⚠️ 当前状态**：`master_corpus` 表为空，需先录入金标样本才能运行 QA。

**QA 指标**（写入 `label_qa_registry`）：
| 指标 | 说明 | 目标阈值 |
|---|---|---|
| `coverage` | 有效打标率（有 tag 的比例）| ≥ 85% |
| `valid_tag_rate` | tag_id 全部合法的比例 | = 100% |
| `avg_tags_per_voc` | 平均每条标签数 | 1.5~4.0 |

**运行**：`python 09_pipeline_qa.py`（默认 500 条）

---

### Node 5 — persona_labeler（画像标签）

**脚本**：`system_data/main_dim/etl/07_persona_labeler.py`
**依赖**：Node 3 完成后执行
**字典**：`dim_persona_v1.csv`（82个画像标签）
**输出**：`voc_labeled.persona_tags`

---

### Node 6 — quality_monitor（质量监控）

**脚本**：`system_data/main_dim/etl/17_tag_quality_monitor.py`
**输出**：`tag_monthly_volume`，异常波动告警

---

## 三、API 保障方案

### 当前状态（2026-08-09 更新）

| API | 模型 | 状态 | 备注 |
|---|---|---|---|
| DeepSeek | `deepseek-v4-flash` | ✅ 可用 | 主力，reasoning ~4000 tokens，temperature=0.2 |
| DeepSeek | `deepseek-v4-pro` | ✅ 可用 | 三级 fallback |
| Kimi | `kimi-k3` | ✅ 可用 | **推理模型，temperature 必须为 1** |
| Kimi | `moonshot-v1-auto` | ✅ 可用 | Kimi 二级 fallback，temperature=0.2 |

### Fallback 链路（三层保障）

```
DeepSeek v4-flash
    ↓ 余额不足/429
Kimi kimi-k3
    ↓ Kimi 也余额不足/429
DeepSeek v4-pro（自动切换）
    ↓ 全部失败
返回空标签 [([], '中性', '')] 记录并继续
```

### 关键修复记录

| 问题 | 根因 | 修复 |
|---|---|---|
| DeepSeek 打标返回空 | `deepseek-v4-flash` 是 thinking 模型，reasoning≈4000 token 吃掉所有 max_tokens=8000 的空间，导致输出为空 | max_tokens 升级到 **16000** |
| `deepseek-chat` 模型名不存在 | 旧代码硬编码旧模型名 | 改为从 `llm_keys.json` 读取 `default_model` |
| Kimi fallback 无法处理余额不足 | 余额不足时 raise 到上层但上层没有处理 | 新增三层 fallback，Kimi 429 时自动切 deepseek-v4-pro |
| 09_qa 绝对路径不可移植 | 硬编码 `/Users/REDACTED/...` | 改为相对路径 `Path(__file__).resolve().parents[3]` |
| 09_qa prompt 只用 L2-SPU | 错误的 scope_order，只收集 L2-SPU 标签 | 与主管道统一：L0全量+L1全量+L2前200+L2S剩余 |
| 20_quality_scoring 表名错误 | `stg_zendesk_ticket` 不存在（已改名为 `stg_zendesk_erp`）| 修正表名 |
| 新平台无质量评分 | TikTok/YouTube/Twitter/Community 是新增平台 | 新增 4 个平台的质量评分规则 |

---

## 四、字典对应关系

| 字典文件 | 标签数 | 用途 |
|---|---|---|
| `dim_tag_v6.3_final_v2.csv` | 2346 | **权威字典**，所有打标和 QA 必须用此版本 |
| `dim_tag_v6.2_final.csv` | 旧版 | 历史对比用，不可用于新打标 |

**v6.3 新增字段**：
`trigger_must_have`, `trigger_must_not_have`, `trigger_confidence_floor`, `trigger_negative_example`
（P0/P1 标签 2018 个，100% 覆盖 Trigger Conditions）

---

## 五、快速运行指南

```bash
cd /Users/REDACTED/project/ai_nlp_voc
source .venv/bin/activate

# Step 1: 质量评分（约3分钟）
python system_data/main_dim/etl/20_quality_scoring.py

# Step 2: fact_voc_raw → voc_labeled（约15分钟）
python system_data/main_dim/etl/08_etl_voc_labeled.py --limit 9000000

# Step 3: 小批量测试打标（先测试，再全量）
python system_data/main_dim/etl/11_full_labeling_pipeline.py --limit 1000 --chunk 50

# Step 4: 全量打标（624万条，预计 8~12小时）
# python system_data/main_dim/etl/11_full_labeling_pipeline.py --limit 6000000 --chunk 500

# Step 5: QA（需先填充 master_corpus）
# python system_data/main_dim/etl/09_pipeline_qa.py
```

---

## 六、待办事项（节点加固）

| 优先级 | 任务 |
|---|---|
| P0 | 填充 `master_corpus` 金标样本（推荐从 voc_labeled 人工抽样100条标注）|
| P1 | Node 3 增加 `finish_reason=length` 检测：发现截断自动用更小的 chunk 重试 |
| P1 | 运行 `20_quality_scoring.py` 对现有 stg 表全量评分，回填 `quality_tier` |
| P2 | 09_qa 支持从 voc_labeled 抽样做无金标 QA（当 master_corpus 为空时降级运行）|
| P2 | 打标结果写回 `fact_voc_raw.source_payload` 的 `voc_tags` 字段，供下游 BI 直查 |
