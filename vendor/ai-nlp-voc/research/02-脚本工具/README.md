---
title: 脚本工具目录说明
doc_type: knowledge
module: voc-nlp
topic: research-scripts
status: stable
created: 2026-04-24
updated: 2026-06-03
owner: self
source: human+ai
---

# 02-脚本工具 — VOC 标签、LLM、ETL 与诊断脚本

本目录存放 VOC 项目的可复用脚本。当前脚本层已经不只是 Phase 1-3 规则打标，实际覆盖 Phase 1-9 的标签进化、LLM 打标、质量门禁、NPS、Superset ETL、本地 BI factory 与诊断工具。

## 当前状态（2026-06-03）

| 维度 | 当前值 |
|---|---|
| 当前主打标出口 | `01-标签进化/phase5_unified_labeler.py` |
| 当前生产 ETL 输入 | `../04-输出结果/unified_labeling/phase6_d9_filtered.jsonl`（canonical 路径，大文件本地可缺省） |
| 当前最新本地数仓标签字典 | `../../system_data/main_dim/output/dictionaries/dim_tag_v6.2_final.csv` |
| 当前生产标签闭集 | `../../configs/tag-dictionaries/production-dim-tag-v6-manifest-stable-20260601.csv` + 生产 `dim_tag_v6` |
| 历史 LLM 脚本字典 | `../04-输出结果/01-字典版本/tag_dictionary_v4.1.xlsx` |
| 当前 BI 路径 | 生产 Superset 6.1.0；本地 factory 仅用于 Phase 7 历史复现 |
| 当前质量门禁 | `07-LLM引擎/quality_gate.py` + `06-诊断工具/phase5_schema_validator.py` |
| 下一步脚本治理 | 将 RBAC/RLS、chart API、dashboard API、Vambery、MAA smoke 从 `tmp/debug/` 转正为巡检脚本 |

## 子目录

| 子目录 | 当前定位 | 状态 |
|---|---|---|
| `01-标签进化/` | 规则层、字典进化、ABSA、画像、Method C、Superset ETL 与本地 BI factory | 活跃维护 |
| `02-数据采样/` | Reddit / Trustpilot / Zendesk / Momcozy 采样脚本 | 稳定 |
| `03-批量打标/` | 批量打标入口与早期自动优化循环 | 历史保留 |
| `04-数据处理/` | 品线矩阵、品牌关键词、多语言关键词、字典扩展 | 稳定 |
| `05-NPS管道/` | Proxy NPS、产品线分类、NPS 看板与导出 | 稳定 |
| `06-诊断工具/` | schema validator、monitor、spot check、BI spec validator、覆盖率诊断 | 活跃维护 |
| `07-LLM引擎/` | DeepSeek/Kimi 客户端、闭集打标、金标、共识、评估、质量门禁 | 活跃维护 |

## 当前关键脚本

| 脚本 | 作用 |
|---|---|
| `01-标签进化/phase5_unified_labeler.py` | L0/L1/L2/L3 统一打标出口，保持 Phase 4 兼容契约 |
| `01-标签进化/label_filter_kimi.py` | Phase 6 D9 Method C 后处理过滤，产出当前主源 |
| `01-标签进化/etl_to_postgres.py` | `phase6_d9_filtered.jsonl` → `voc_bi` PostgreSQL |
| `01-标签进化/docker/superset_bootstrap.py` | 本地 Superset 数据库与 dataset bootstrap |
| `01-标签进化/docker/superset_charts_factory.py` | 本地 Phase 7 chart/dashboard factory |
| `01-标签进化/docker/superset_filters_factory.py` | 本地 Phase 7 native filter factory |
| `01-标签进化/v41_dict_fixer.py` | v4.1 字典修复 |
| `01-标签进化/absa_extractor.py` | L2 ABSA 三元组抽取 |
| `01-标签进化/persona_tag_labeler.py` | 55 原子画像规则匹配 |
| `01-标签进化/agrs_summarizer.py` | AGRS 评论摘要，周报输入 |
| `01-标签进化/maa_strategy_generator.py` | MAA 行动建议，周报输入 |
| `07-LLM引擎/llm_client.py` | DeepSeek + Kimi 双引擎封装 |
| `07-LLM引擎/llm_labeler_chunked.py` | 大批量 chunk 化闭集打标 |
| `07-LLM引擎/quality_gate.py` | Week 1 / Week 2 质量门禁 |
| `06-诊断工具/phase5_schema_validator.py` | Phase 5 7-check schema validator |
| `06-诊断工具/bi_spec_validator.py` | BI 规格校验 |

## 运行约束

- 不改 `phase5_unified_labeler.label_single_record()` 签名；这是 Phase 4 兼容契约。
- Kimi 并发保持 1，不把 RPM 限制问题转成失败重试风暴。
- 大批量 LLM 任务使用 `llm_labeler_chunked.py`，不要直接堆 `asyncio.as_completed`。
- Superset 生产终态以服务器 `/opt/voc-superset/` 和线上元数据为准；本目录 `docker/` 是 Phase 7 本地复现路径。
- 一次性巡检脚本先放项目根 `tmp/debug/`；稳定后再迁入 `06-诊断工具/` 或项目根 `scripts/`。

## 常用命令

运行 ETL 或 Gate 前，先确认大型 `jsonl` 已从备份恢复或重新生成；该类文件默认不进入 git。

```bash
# LLM smoke
python research/02-脚本工具/07-LLM引擎/llm_client.py --smoke-test

# Phase 5 unified labeler self-test
python research/02-脚本工具/01-标签进化/phase5_unified_labeler.py --self-test

# ETL 到 PostgreSQL
# 默认拒绝破坏性重载；确认备份和回滚路径后才使用 --replace
python research/02-脚本工具/01-标签进化/etl_to_postgres.py \
  --input research/04-输出结果/unified_labeling/phase6_d9_filtered.jsonl \
  --dict research/04-输出结果/01-字典版本/tag_dictionary_v4.1.xlsx \
  --replace
# 如已有验收字典 hash，再追加：--manifest-hash <expected_dict_sha256>

# Week 2 Gate
python research/02-脚本工具/07-LLM引擎/quality_gate.py --gate week2 \
  --pred research/04-输出结果/unified_labeling/phase6_d9_filtered.jsonl \
  --golden research/03-数据资产/golden_set_human149.jsonl
```

## 历史边界

Phase 1-3 的 `unify_voc_input.py`、`quality_filter.py`、`transcribe_v33_labels.py`、`incremental_labeling.py`、`zero_label_extractor.py`、`gap_detector.py`、`general_tag_labeler.py` 等脚本仍是规则时代审计证据和 L0 基线来源，但不再代表当前产品终态。当前产品状态以 Phase 6 D9 主源、v4.1 字典、生产 Superset 6.1.0、Phase 9 RBAC/RLS 为准。
