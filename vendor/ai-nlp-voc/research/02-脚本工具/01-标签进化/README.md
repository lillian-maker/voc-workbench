---
title: 标签进化脚本目录说明
doc_type: knowledge
module: voc-nlp
topic: label-evolution-scripts
status: stable
created: 2026-04-24
updated: 2026-06-03
owner: self
source: human+ai
---

# 01-标签进化 — 规则层、AI 打标、字典进化与 Superset ETL

本目录最初承载 Phase 1-3 规则时代的 VOC 萃取与标签字典重构，后续扩展为 Phase 5-7 的 L0/L2/L3、Method C、周报输入、Superset ETL 和本地 BI factory。Phase 8-9 的生产修复与 RBAC/RLS 主要发生在服务器 Superset 元数据层，本目录只保留可复现的本地脚本资产。

## 当前状态（2026-05-31）

| 维度 | 当前值 |
|---|---|
| 当前最新本地数仓标签字典 | `../../../system_data/main_dim/output/dictionaries/dim_tag_v6.2_final.csv` |
| Phase 5/6 历史 LLM 字典 | `../../04-输出结果/01-字典版本/tag_dictionary_v4.1.xlsx` |
| 当前 ETL 主源 | `../../04-输出结果/unified_labeling/phase6_d9_filtered.jsonl`（canonical 路径，大文件本地可缺省） |
| 当前生产 BI | Superset 6.1.0，28 dashboards / 145 charts / 51 datasets，其中 25 个 dashboard 已发布 |
| 当前权限终态 | Phase 9 RBAC/RLS 已落地，等待 SSO 身份源接入 |
| 本目录定位 | 本地脚本、历史复现、ETL、标签进化和诊断输入 |

## 当前有效入口

当前自动打标治理规则见：

[workflow-voc-auto-labeling-governance-stable.md](/docs/workflows/workflow-voc-auto-labeling-governance-stable.md)

当前生产链路只认以下主路径：

```text
system_data/main_dim/output/dictionaries/dim_tag_v6.2_final.csv
  -> 当前本地数仓标签字典基线
  -> 如沿用 Phase 5/6 LLM 历史能力，再显式引用 tag_dictionary_v4.1.xlsx
  -> Phase 5 LLM / unified labeler
  -> Phase 6 confidence rebalance / multilingual merge / Method C
  -> phase6_d9_filtered.jsonl
  -> etl_to_postgres.py
  -> voc_bi PostgreSQL
  -> Superset 6.1.0 production
```

`../../04-输出结果/unified_labeling/phase6_d9_filtered.jsonl` 是当前 ETL canonical 主源。`../../04-输出结果/labeling-latest/` 和 `../03-批量打标/batch_labeling.py` 属历史规则打标资产，不能作为当前生产入口。

## 当前关键脚本

| 脚本 | 阶段 | 作用 |
|---|---|---|
| `phase5_unified_labeler.py` | Phase 5 | L0/L1/L2/L3 统一出口，保留 Phase 4 兼容契约 |
| `merge_phase4_phase5_llm.py` | Phase 5 | 合并 Phase 4 规则结果与 Phase 5 LLM 标签 |
| `absa_extractor.py` | Phase 5 | L2 ABSA 三元组抽取 |
| `persona_tag_labeler.py` | Phase 5 | 55 原子画像规则匹配 |
| `proxy_nps_labeler.py` | 跨目录依赖 | 位于 `../05-NPS管道/`，提供 NPS 三法投票 |
| `confidence_rebalancer.py` | Phase 6 | 离线 confidence 重赋 |
| `merge_multilingual_labels.py` | Phase 6 | 多语言重打合并 |
| `label_filter_kimi.py` | Phase 6 | Method C 后处理过滤，产出 `phase6_d9_filtered.jsonl` |
| `tag_dictionary_v38_generator.py` | Phase 5/6 | v3.8 字典生成 |
| `tag_dictionary_v39_generator.py` | Phase 5/6 | v3.9 字典生成 |
| `tag_dictionary_v40_generator.py` | Phase 6 | v4.0 字典生成 |
| `v41_dict_fixer.py` | Phase 6 | v4.1 字典修复 |
| `agrs_summarizer.py` | Phase 5/6 | AGRS 周报摘要输入 |
| `maa_strategy_generator.py` | Phase 5/6 | MAA 行动建议输入 |
| `etl_to_postgres.py` | Phase 7 | 当前主源导入 `voc_bi` PostgreSQL |
| `docker/superset_bootstrap.py` | Phase 7 | 本地 Superset database / dataset bootstrap |
| `docker/superset_charts_factory.py` | Phase 7 | 本地 charts / dashboards factory |
| `docker/superset_filters_factory.py` | Phase 7 | 本地 native filters factory |
| `bi_dashboard_generator.py` | Phase 6 | 离线 HTML 看板，已被 Superset B 路径替代 |

## 脚本状态边界

| 状态 | 脚本或目录 | 当前处理 |
|---|---|---|
| current | `phase5_unified_labeler.py`、`merge_phase4_phase5_llm.py`、`confidence_rebalancer.py`、`merge_multilingual_labels.py`、`label_filter_kimi.py`、`etl_to_postgres.py` | 当前自动打标和 ETL 主链路 |
| current | `../07-LLM引擎/llm_labeler.py`、`../07-LLM引擎/llm_labeler_chunked.py`、`../07-LLM引擎/tag_dict_loader.py` | 当前 LLM 闭集打标工具 |
| current | `../06-诊断工具/phase5_schema_validator.py`、`../06-诊断工具/llm_labeling_monitor.py`、`../06-诊断工具/llm_output_spot_check.py`、`../06-诊断工具/dual_coverage_calculator.py` | 当前质量诊断和 gate 工具 |
| current | `../../../system_data/main_dim/output/dictionaries/dim_tag_v6.2_final.csv` | 当前最新本地数仓标签字典 |
| historical | `tag_dictionary_v38_generator.py`、`tag_dictionary_v39_generator.py`、`tag_dictionary_v40_generator.py`、`v41_dict_fixer.py`、`../../04-输出结果/01-字典版本/tag_dictionary_v4.1.xlsx` | Phase 5/6 字典演进历史与追溯工具，按需使用 |
| historical | `docker/` Superset 4.1.1 factory | Phase 7 本地复现，不代表生产 Superset 6.1.0 全量元数据 |
| deprecated | `../03-批量打标/batch_labeling.py` | v3.3.1 规则时代批量打标入口，不用于当前生产链路 |
| deprecated | `../../04-输出结果/labeling-latest/` | 历史输出目录，不作为当前 ETL 主源 |

## 当前主流程

```text
system_data v6.2 字典
  ↓
生产 manifest 对账
  ↓
Phase 5 unified labeler
  ↓
Phase 6 confidence rebalance / multilingual merge / Method C
  ↓
phase6_d9_filtered.jsonl
  ↓
etl_to_postgres.py
  ↓
voc_bi PostgreSQL
  ↓
Superset 生产看板
```

生产 Superset 当前有 25 个 dashboard、124 个 chart、51 个 dataset。线上 chart 参数、`query_context`、Dashboard RBAC、RLS 规则和 CSRF/secure cookie 配置不由本目录 factory 单独表达，必须以服务器元数据和生产诊断文档为准。

## 本地 Superset 复现路径

| 文件 | 用途 |
|---|---|
| `docker/docker-compose.superset.yml` | Phase 7 本地 Superset 4.1.1 编排 |
| `docker/superset_config.py` | 本地 Superset 配置 |
| `docker/superset_bootstrap.py` | 注册数据库与 dataset |
| `docker/superset_charts_factory.py` | 生成 Phase 7 charts / dashboards |
| `docker/superset_filters_factory.py` | 生成 native filters |
| `sql/voc_bi_schema.sql` | `voc_bi` schema |
| `sql/voc_bi_views.sql` | Phase 7 SQL views |

该复现路径用于历史验证和本地重建，不代表 Phase 8-9 生产 Superset 6.1.0 的全部元数据状态。

## 历史基线（Phase 1-3）

以下脚本和指标属于规则时代基线，仍可用于追溯，但不再作为当前产品状态汇报。

| 阶段 | 脚本 | 历史结果 |
|---|---|---|
| Phase 1 | `unify_voc_input.py`、`quality_filter.py`、`transcribe_v33_labels.py`、`incremental_labeling.py`、`infer_product_line.py` | 统一 364,569 条 VOC，规则覆盖率 41.9% |
| Phase 2 | `zero_label_extractor.py`、`gap_detector.py`、`candidate_tag_filter.py`、`active_learning_audit.py`、`alchemist_label_generator.py`、`tag_dictionary_updater.py`、`v3_field_mapper.py`、`dictionary_validator.py` | 逆向缺口、ALCHEmist 规则、v3.x 字典更新 |
| Phase 3 | `general_tag_labeler.py`、`final_audit.py`、`final_summary.py` | v3.7 历史字典，规则时代覆盖率 78.97% |

## 运行约束

- 不修改 `phase4_unified_labeler.py`；Phase 4 规则层是免费打底和兼容基线。
- 不修改 `phase5_unified_labeler.label_single_record()` 返回契约。
- 不删除 `phase6_d9_filtered.jsonl`、`phase5_intermediate_merged.jsonl` 或相关 symlink。
- 自动打标、ETL 和生产导入前必须绑定标签字典 manifest，并确认 orphan tag 预测为 0。
- 新打标结果必须先走 staging 校验，再进入生产 `voc_bi` 和 Superset 回归。
- 修改 Superset chart 参数时必须同步维护 `slices.params` 与 `slices.query_context`；生产修复优先在服务器元数据层验证。
- 本地 factory 按名称幂等生成，适合重建 Phase 7，不适合直接覆盖生产 Phase 9 元数据。

## 常用命令

运行依赖 `unified_labeling/*.jsonl` 的命令前，先确认大文件已从备份恢复或重新生成；该目录可能在干净 checkout 中不存在。

```bash
# Phase 5 unified labeler self-test
python research/02-脚本工具/01-标签进化/phase5_unified_labeler.py --self-test

# Method C 后处理过滤
python research/02-脚本工具/01-标签进化/label_filter_kimi.py \
  --input research/04-输出结果/unified_labeling/phase6_d5_final.jsonl \
  --output research/04-输出结果/unified_labeling/phase6_d9_filtered.jsonl

# ETL 到 PostgreSQL
# 默认拒绝破坏性重载；确认备份和回滚路径后才使用 --replace
python research/02-脚本工具/01-标签进化/etl_to_postgres.py \
  --input research/04-输出结果/unified_labeling/phase6_d9_filtered.jsonl \
  --dict research/04-输出结果/01-字典版本/tag_dictionary_v4.1.xlsx \
  --replace
# 如已有验收字典 hash，再追加：--manifest-hash <expected_dict_sha256>

# 本地 Phase 7 Superset 重建
cd research/02-脚本工具/01-标签进化/docker
python3 superset_bootstrap.py
python3 superset_charts_factory.py
python3 superset_filters_factory.py
```

## 下一步脚本治理

1. 将已验证的 RBAC/RLS smoke 转为正式巡检脚本。
2. 将 124 chart API、25 dashboard API、关键浏览器 smoke、Vambery、MAA 检查组合成发布后回归命令。
3. 稳定后迁入 `../06-诊断工具/` 或项目根 `scripts/`，不长期保留在 `tmp/debug/`。
4. 为巡检脚本补充最小 README 和失败处置说明，避免只靠一次性会话记忆维护生产。
