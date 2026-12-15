---
title: VOC 自动打标质量与洞察评估工作流
doc_type: workflow
module: voc-auto-labeling
topic: labeling-quality-evaluation
status: stable
created: 2026-06-04
updated: 2026-06-04
owner: self
source: human+ai
---

# VOC 自动打标质量与洞察评估工作流

## 1. 定位

本工作流用于评估 `voc_labeled` 打标结果是否能够支撑指标计算、洞察故事线和 Superset 看板消费。

它不是重新打标流程，也不是生产发布授权。默认输出证据等级为 `L1-local-read-only`；只有通过生产 SSH/SQL 只读复核后，才能升级为 `L3-production-read-only`。

## 2. 当前输入

| 输入 | 当前路径 | 作用 |
|---|---|---|
| VOC 打标事实备份 | `system_data/backups/2026-05-23/voc_labeled_20260523.tsv.gz` | 全量只读评估对象 |
| 本地最新字典 | `system_data/main_dim/output/dictionaries/dim_tag_v6.2_final.csv` | 洞察字段、指标映射、业务属性评估 |
| 生产闭集 manifest | `configs/tag-dictionaries/production-dim-tag-v6-manifest-stable-20260601.csv` | orphan / invalid tag 校验 |
| 标签-指标映射 | `system_data/main_dim/output/reports/indicator_tag_mapping.csv` | L3 指标可用性 |
| 指标-故事线矩阵 | `system_data/main_dim/governance/indicator_storyline_matrix.csv` | L4 故事线可靠性 |
| tracked 规范化故事线矩阵 | `configs/auto-labeling/voc-indicator-storyline-matrix-normalized-stable.csv` | `system_data` 缺失时的可追溯 fallback |
| 指标注册表 | `configs/auto-labeling/voc-indicator-registry-stable.csv` | 统一 canonical indicator id |

## 3. 六层 Gate

| Gate | 检查内容 | 阻断条件 |
|---|---|---|
| L0 数据完整性 | 行数、ID、日期、source、country、AIPL、sentiment、quality_tier | ID 重复、日期大量非法、关键值域不可解释 |
| L1 标签质量 | 覆盖率、空标签、非法 tag、orphan、标签熵、Top 标签集中度、长尾覆盖 | tag 解析失败、invalid tag、orphan tag |
| L2 字典质量 | v6.2 / 生产 manifest 差异、字段完整性、未使用标签、生产扩展标签映射 | 生产闭集字段缺失影响部门/风险/指标消费 |
| L3 指标可用性 | mapped tags、used tags、mentions、records、source coverage、外部依赖 | 有映射但 0 命中，或故事线指标没有可解释来源 |
| L4 故事线可靠性 | schema、S01-S37、触发条件、优先级、部门、SLA | 矩阵错列、无效故事线、无效部门路由 |
| L5 Superset 消费一致性 | 生产 SQL 指标 ID、dataset/chart 链路、E2E 结果 | 指标 ID 与注册表不可对齐，或看板回归失败 |

## 4. 执行命令

```bash
python3 scripts/voc_labeling_quality_evaluator.py
```

默认输出：

```text
tmp/outputs/voc-labeling-quality-evaluation-*.json
tmp/outputs/voc-labeling-quality-evaluation-*.md
```

发布前严格模式：

```bash
python3 scripts/voc_labeling_quality_evaluator.py --fail-on-block
```

抽样调试：

```bash
python3 scripts/voc_labeling_quality_evaluator.py --max-records 10000
```

泛化标签下钻审计：

```bash
python3 scripts/voc_generic_tag_drilldown_audit.py
```

默认输出：

```text
tmp/outputs/voc-generic-tag-drilldown-audit-*.json
tmp/outputs/voc-generic-tag-drilldown-audit-*.md
```

该审计使用：

```text
configs/auto-labeling/voc-generic-tag-specificity-policy-stable.csv
```

它只判断现有泛化标签是否已经有具体标签共现、同维度候选池是否足够，以及哪些样本应进入二次下钻队列；不直接修改打标结果。

## 5. 发布接入规则

每次新自动打标输出进入 ETL 前，必须先生成 evaluation ledger。

模板：

```text
configs/auto-labeling/voc-labeling-evaluation-ledger-template-stable.csv
```

当前本地只读基线：

```text
configs/auto-labeling/voc-labeling-evaluation-ledger-baseline-stable-20260604.csv
```

该基线来自本地 `voc_labeled_20260523.tsv.gz` 全量扫描，不包含生产 SSH/SQL live verification，也未运行 Superset chart API 或 dashboard E2E。

泛化标签下钻审计基线：

```text
configs/auto-labeling/voc-generic-tag-drilldown-audit-baseline-stable-20260604.csv
```

该基线来自同一份本地只读 VOC 备份，定位 Top 50 标签集中度中可通过二次下钻治理的部分。2026-06-04 全量审计结果显示，策略内 12 个泛化标签贡献 Top 50 标签命中的 `54.1255%`，贡献全量标签命中的 `48.0857%`，12 个标签全部为 `warn`。

第一批处置对象：

- `L0-GEN-009`、`L0-GEN-099`：正向总结标签过度替代具体体验标签，优先通过二次 prompt 强制抽取功能、场景、SPU、复购/推荐原因。
- `L0-GEN-065`、`L0-GEN-051`、`L0-GEN-016`、`L0-SVC-014`：负向故障/缺陷标签仍有大量具体故障候选池，优先下钻到失效模式、部件、品线和 SPU。
- `L0-SVC-024`、`L0-SVC-021`、`L0-SVC-010`：当前候选池为 0，不能只调 prompt，必须补齐订单、物流、客服断点专属字典后再重新评估。

最小记录字段：

- VOC 输入路径、hash、行数、已打标行数。
- 字典 manifest、hash、行数。
- invalid tag、orphan tag、coverage、tag entropy、Top 50 集中度。
- indicator pass/warn/block 数。
- storyline malformed row 数和 missing story IDs。
- Superset chart API、dashboard E2E 和 row limit 结果。
- 报告 JSON/Markdown 路径和 rollback reference。

## 6. 处置优先级

1. 先修复 `block` gate，不允许用看板可打开替代质量通过。
2. 再处理 `warn` gate，按字典、指标、故事线、Superset 四类拆分。
3. 新字典或新打标结果只进入 staging；生产 `dim_tag_v6` 禁止覆盖式替换。
4. 生产状态必须通过只读 SQL、chart API、dashboard E2E 同时复核。

## 7. 当前已知问题

- 2026-06-04 本地只读基线：`2,715,624` 行，已打标 `2,679,570` 行，coverage `98.6723%`，orphan `0`。
- 标签命中高度头部化，Top 50 标签贡献 `88.8412%` 命中；本地 v6.2 有 `1,579` 个标签未在该备份中使用。
- 泛化标签下钻审计显示，12 个策略内泛化标签贡献 Top 50 命中的 `54.1255%`，其中 `L0-GEN-009`、`L0-GEN-099`、`L0-GEN-065`、`L0-SVC-014` 是第一批治理对象。
- `meltwater` 覆盖率低于 80%，需要单独复核清洗、语言、source 与标签策略。
- `country_code` 缺失率 `95.0751%`，影响国家维度洞察。
- AIPL 原始值存在 `I `、`A ` 尾随空格；情感字段存在空值、`负面`、`混合`、`严重` 等非标准值。
- 生产 manifest 多出的扩展标签缺少完整指标映射，需要单独治理。
