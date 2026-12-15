---
title: VOC v6.5.1 金标双标、隐私复核与 Promotion 操作规程
doc_type: workflow
module: voc-labeling-quality
status: draft
source: ai
created: 2026-08-12
updated: 2026-08-12
owner: self
release_id: voc-v6.5.1-unified-candidate-1
evidence_grade: L2-local-candidate
---

# VOC v6.5.1 金标双标、隐私复核与 Promotion 操作规程

> **执行状态（2026-08-12）**：业务隐私人工复核和后续双标支线按当前决定暂停。本 SOP 与已有本地候选包保留，不继续收集 Excel；暂停不等于通过、豁免或 promotion 授权。

## 1. 目标与边界

本规程用于将历史人工/共识资产转换为可审计的 v6.5.1 金标候选，并在人工双标、隐私复核、仲裁和 v6.4 baseline 对比均完成后，计算 `recall@K` 与 P0 recall。

当前只证明 L2 本地候选能力：

- 不调用 DeepSeek/Kimi 或任何其他 Provider。
- 不读写生产数据库，不操作 Superset。
- 不构建 Docker，不修改 ACK/公网服务。
- 不把历史 `TAG_*` 标签自动映射或冒充为 v6.5.1 `tag_id`。
- 未完成人工环节时，校验结论必须为 `blocked`。

## 2. 当前冻结包

执行：

```bash
PYTHONPATH=src .venv/bin/python \
  scripts/build_voc_v651_gold_annotation_candidate.py
```

检查确定性漂移：

```bash
PYTHONPATH=src .venv/bin/python \
  scripts/build_voc_v651_gold_annotation_candidate.py --check
```

生成目录：

```text
research/03-数据资产/voc_v651_gold_annotation_candidate/
├── manifest.json
├── annotation-contract.json
├── annotation-batch-001.jsonl
├── annotator-a-response.template.jsonl
├── annotator-b-response.template.jsonl
├── privacy-review.template.jsonl
├── adjudication-response.template.jsonl
├── v64-baseline-comparison.template.json
└── promotion-readiness.json
```

当前候选包的可核验事实：

| 项目 | 结果 | 证据边界 |
|---|---:|---|
| 历史文件物理行 | 1,168 | 三份文件的合计，不等于独立样本 |
| 按原文 SHA256 去重后 | 500 | 500 与 consensus 完全重合，human149 实为 168 行且是其子集 |
| 冻结候选 | 360 | 按来源、长度、否定语义确定性轮询抽样 |
| 结构化 PII 遮罩行 | 18 | email/phone/Luhn 支付卡等规则的 L2 本地结果 |
| 遮罩后结构化 PII 残留 | 0 | 不代表姓名、地址等非结构化隐私已清零 |
| 已完成人工金标 | 0 | 当前文件只是空模板，不得称为金标 |

`annotation-batch-001.jsonl` 含结构化 PII 遮罩后的审阅文本，因此在人工隐私通过前必须保持本地分发，禁止上传外部平台或随候选镜像发布。

### 2.1 人工交接预备（当前已执行）

先生成本地隐私复核交接包：

```bash
PYTHONPATH=src .venv/bin/python \
  scripts/prepare_voc_v651_human_annotation_handoff.py
```

输出位于 `research/03-数据资产/voc_v651_gold_annotation_handoff/`，包含：

- 6 个隐私复核 work unit，每个 60 行；
- 754 个 eligible 标签的闭集参考目录；
- 空的真实人员分配模板；
- `allowed-with-label / human_gate_status=blocked / external_send=false` 交接 manifest。

候选、交接和后续盲标目录均被 `.gitignore` 强制排除。这是隐私隔离门禁，不得使用 `git add -f` 绕过。

当前只允许 Owner 在公司内部受控存储中复制 `assignments.template.json`，填入：

```text
owner_id
annotator_a_id
annotator_b_id
privacy_reviewer_id
adjudicator_id
scope_acknowledged=true
internal_distribution_authorized=true
distribution_status=approved_not_sent
```

Owner 需要明确确认“内部受控存储”的实际位置和访问权限；当前未提供这些真实人员/通道信息，因此本地工具没有进行任何发送。

### 2.2 隐私结果后释放 A/B 盲标包

将 6 份已完成的 privacy response 和已批准的 assignment 文件传入：

```bash
PYTHONPATH=src .venv/bin/python \
  scripts/release_voc_v651_blind_annotation_packets.py \
  --assignment /absolute/internal/path/assignments.completed.json \
  --privacy-response /absolute/internal/path/PRIV-001.response.jsonl \
  --privacy-response /absolute/internal/path/PRIV-002.response.jsonl \
  --privacy-response /absolute/internal/path/PRIV-003.response.jsonl \
  --privacy-response /absolute/internal/path/PRIV-004.response.jsonl \
  --privacy-response /absolute/internal/path/PRIV-005.response.jsonl \
  --privacy-response /absolute/internal/path/PRIV-006.response.jsonl
```

该工具会校验 360 行隐私决策、角色独立性和 Owner 的内部分发授权；通过后只在本地生成 A/B 分离、顺序不同的盲标包，不会自动上传或发送。排除后少于 300 行时必须停止。

本轮实际预检因五个真实角色 ID 未分配而返回退出码 2，A/B 盲标包未生成、未发送。

## 3. 角色分工

| 角色 | 输入 | 输出 | 强制约束 |
|---|---|---|---|
| 标注员 A | 冻结文本 + v6.5.1 闭集 | A 答卷 | 不可查看 B/历史标签 |
| 标注员 B | 冻结文本 + v6.5.1 闭集 | B 答卷 | 不可查看 A/历史标签 |
| 隐私复核员 | 冻结文本 | `pass/exclude` | 姓名、地址、订单号等非结构化标识必须人工判断 |
| 仲裁员 | A/B 结果 + 隐私结果 | 最终 v6.5.1 tag_ids | 所有拟晋级行都要有仲裁结论 |
| 发布 Owner | 聚合校验报告 | promotion 决策 | 不得以本地 eligible 代替 Provider/部署授权 |

A 与 B 在同一样本上的 `annotator_id` 必须不同。如果不能实现工具级盲标，至少使用独立文件和分离权限。

## 4. 标注合同

### 4.1 A/B 答卷

复制对应 template 到新文件，禁止直接改写 builder 的模板。每行必填：

- `sample_id`：不可增删或重复。
- `annotator_role`：分别为 `A` / `B`。
- `annotator_id`：真实可追责的内部 ID。
- `tag_ids`：0–5 个，必须属于 754 个 v6.5.1 eligible 闭集，不得重复。
- `no_applicable_tag`：无可用标签时必须为 `true`；已填标签时必须为 `false`。

品牌、品线、SPU 和型号是维度，不得填入主题标签；`L0-BRD-*`、inactive 与 internal 标签会被校验器拒绝。

### 4.2 隐私复核

- `status=pass`：未发现可识别个人/账户的残留信息。
- `status=exclude`：样本不适合进入金标，必须填 `reason_code`。
- 不允许人工复核员直接在冻结文本上“边看边改”；需要重遮罩时，应生成新 batch ID 和新 SHA。
- 隐私复核员不得是同一行的 A/B 标注员；仲裁员也不得是该行的 A/B 标注员。隐私复核与仲裁可由同一名第三方复核人员承担。

### 4.3 仲裁

- `agree`：A/B 一致且仲裁员确认。
- `adjudicated`：A/B 不一致，仲裁员给出最终闭集标签。
- `exclude`：因隐私、无效文本或无法判定而排除，必须填 `notes`。

`disposition=agree` 时必须满足 `A.tag_ids = B.tag_ids = adjudication.tag_ids`；否则必须使用 `adjudicated` 并由仲裁员确定最终结果。

## 5. 校验与晋级

准备四份独立答卷和 v6.4 baseline 对比报告后执行：

```bash
PYTHONPATH=src .venv/bin/python \
  scripts/validate_voc_v651_gold_annotation_promotion.py \
  --annotator-a /absolute/path/annotator-a.jsonl \
  --annotator-b /absolute/path/annotator-b.jsonl \
  --privacy-review /absolute/path/privacy-review.jsonl \
  --adjudication /absolute/path/adjudication.jsonl \
  --baseline-report /absolute/path/v64-baseline-comparison.json \
  --output /absolute/path/promotion-readiness.json
```

校验器只输出聚合证据，不回显审阅文本或 PII 命中值。默认在 `blocked` 时返回退出码 2；`--allow-blocked` 仅供本地查看报告，不改变门禁结论。

v6.4 baseline 报告从 `v64-baseline-comparison.template.json` 复制，必须使用 `voc.v651-v64-baseline-comparison.v1` schema，同时绑定本次 `release_id`、`batch_id` 和最终 `adjudication_sha256`。`metrics` 每行要填 `metric_id`、`v64_value`、`candidate_value` 与 `higher_is_better`，数值使用 0–1 比例。校验器会重算最大回归百分点；仅手写 `status=pass` 或手写一个与逐指标不一致的回归值，都会被 fail closed 拒绝。

Promotion 必须同时满足：

1. A/B 各完成 360 行，且同一行不是同一标注员。
2. 360 行均完成隐私复核和仲裁，排除后有效行不少于 300。
3. 标签闭集合法率 100%，每行最多 5 个。
4. 在 K=40/80/120 中，取首个同时满足整体 recall ≥ 99% 和 P0 recall ≥ 95% 的 K。
5. v6.4 核心质量指标最大回归不超过 2 个百分点。
6. 结构化 PII 残留为 0，人工非结构化隐私复核完成。

当前空模板必然返回下列阻断：

```text
annotation_a_incomplete
annotation_b_incomplete
annotator_independence_not_proven
privacy_review_incomplete
adjudication_incomplete
eligible_adjudicated_rows_below_300
candidate_recall_at_k_not_proven
p0_recall_not_proven
v64_baseline_regression_not_proven
```

## 6. 交付与发布门禁

即使本校验器返回 `eligible`，也只表示“金标与本地候选召回门禁已满足”。下列动作仍要求独立授权和单独凭证：

- 真实 DeepSeek canary。
- 生产数据库写入或全量重打标。
- ACR 镜像 push、ACK workload 替换、Nginx/Ingress 变更。
- 将 `v6.5.1-candidate` 替换为 production release。

对外回执必须分开写明：金标候选状态、Provider canary 状态、数据写入状态和部署状态，不得合并为“v6.5.1 已上线”。
