---
name: voc-v75-1-gold-evidence-v1
description: v7.5.1 金标证据一页结论（对外可引用）。含三个口径必须同时引用的约束、金标链可复现性证明、合并目标判定方法与其留出实测精度、可引用/不可引用措辞清单与授权边界。数字全部由脚本从 release manifest 派生。
title: v7.5.1 金标证据一页结论（对外可引用）
doc_type: report
module: tag-dictionary
topic: v75-1-gold-evidence
status: draft
source: ai
created: 2026-09-24
updated: 2026-09-24
owner: engineering
---

# v7.5.1 金标证据一页结论

> 本页数字**全部由 `scripts/generate_voc_v75_1_gold_evidence_summary.py` 从 release manifest 派生**，
> 不允许手改；`--check` 已纳入门禁。

## 1. 结论速览

- 金标 **448 行**（118 确认通过 + 330 需修正），**已可复现**，且重建经**逐字节验证**。
- 全量口径下 `recall@10 = **0.9588**`、`recall@120 = **1.0**`，
  计分 **267** 个问题行（**全部**问题行）。
- `fallback_merge_accuracy = **1.0**`（180/180），已实测。
- 字典级 final（4,783 行 × 35 列）；API2 主题闭集 3,125 行。
- **promotion = `blocked`**；未部署、未写库。Provider canary `invariants 10/10, expected-tag hits 5/10 raw; comparable 9/9 (excl. 1 output-layer fallback case(s))`。

## 2. 三个口径 —— **必须同时引用，禁止单独引用**

| 口径 | 覆盖问题行 | 未覆盖（`inactive`） | recall@10 | recall@40 | recall@80 | recall@120 |
|---|---|---|---|---|---|---|
| 严格（仅 id 别名） | 133 | 134 | **1.0** | 1.0 | 1.0 | 1.0 |
| 业务样例派生映射 | 153 | 114 | 1.0 | 1.0 | 1.0 | 1.0 |
| **大模型判定（全覆盖）** | **267** | **0** | **0.9588** | **0.9963** | **1.0** | **1.0** |

> ⚠️ **`recall = 1.0` 只出现在前两个口径，而它们的分母是偏小的**：只有"期望标签已可寻址"的
> 行才被计分。一旦把 **全部 267 个问题行**纳入（第三口径），
> recall 降到 **0.9588@10 / 1.0@120**。
> 因此**任何单独出现的 `recall = 1.0` 都是误导**；引用必须与本表同现。

## 3. 金标链可复现（含逐字节证明）

- 重建器：`scripts/reconstruct_yewu_v4_corrections.py`
  —— 330 行业务裁定从**受跟踪**确认表的 `owner_note` 内联重建（330/330 行含可识别指令，无一行落入猜测）。
- **证明**：回放重建结果可**逐字节**重现
  `system_data/main_dim/output/dictionaries/dim_tag_v7.4.1_candidate.csv`
  （SHA `65fc6c4a08a63d97…`，与丢失前一致）。
- **基线复现**：重建金标在 v7.4.1 上复现原声明 ——
  recall@K=1.0、`fallback_rows=180`、
  `fallback_merge_accuracy=1.0`。

## 4. 合并目标判定方法（113 条）

v7.5 是**全局概念级**语义合并：业务样例中 **217/217** 条已知合并的目标**全部是 `L0-GEN-*` 全局标签**，
而活跃全局标签**仅 525 个** → 本质是**闭集语义分类**。

| 方法 | 留出实测准确率 |
|---|---|
| 词形/关键词启发式 | 25.2%（**不可用**，已否决）|
| **大模型闭集语义分类** | **90.9%**（20/22，留出）|

留出验证在**信任判定之前**完成；3 条此前已见答案的样本被**排除**在
90.9% 之外（否则会虚高）。
误差模式已定性：**并存近义全局标签之间的选择**（如 成分安全 vs 材质安全）——
即语义方向正确，残余风险在近义选项。
判定分置信度：high 80 /
medium 17 /
low 7。

**引用该方法结论时的义务**：必须同时声明「267 行口径依赖 113 条
大模型判定，留出实测 90.9%」—— 约 9.1% 的期望标签
可能本身映射有误，会**同时**影响 recall 的分子与分母。

## 5. 可引用 / 禁止引用

| ✅ 可引用 | ❌ 禁止 |
|---|---|
| 金标 448 行已可复现（附逐字节证明） | 单独引用 `recall = 1.0`（分母偏小） |
| `recall@10 = 0.9588`（n=267，全覆盖） | 把 `90.9%` 说成"100% 正确"或省略判定口径 |
| `fallback_merge_accuracy = 1.0`（180/180） | 把本 release 描述为 production-verified / 已部署 / 已写库 |
| promotion = blocked（未部署、未写库） | 用 id 迁移后的新 id 引用旧文档而不声明映射 |

## 6. promotion 状态与未通过项（promotion = `blocked`）

blockers 由 `derive_blockers()` 从证据**计算**得出（非硬编码）：

| blocker | 含义 |
|---|---|
| `api2_runtime_dictionary_not_switched:voc-v7.6-api-theme-closed-set` | API2 运行字典未切到本 release |

### 6.4 Provider canary（真实 DeepSeek 调用）

| 指标 | 值 | 含义 |
|---|---|---|
| 不变量门禁 | **10/10** | 输出合法（标签 nature、退役 praise、兜底桶规则、未知 id）|
| 期望标签命中（原口径） | **5/10** | 拿 intake 的**旧 id** 直接比对 |
| 期望标签命中（按 D7=A 迁移 id 后） | **8/10** | 剔除旧 id 假阴性后 |
| 期望标签命中（可比·**单标签严格**） | **8/9** | 可比用例、未采纳多标签声明 |
| **期望标签命中（可比·含多标签声明）** | **9/9** | **当前生效口径**（Owner 选择 1）|

其中 **3 条为旧 id 假阴性**（业务 intake 持 R3 重签前的 id，模型实际返回的是迁移后的新 id）：

| 源 | intake 旧 id | 迁移后 | 模型返回 |
|---|---|---|---|
| `p0_intake` | `L2S-003016-001` | **`L1-003016-001`** | `L1-003016-001, L0-GEN-013` |
| `p0_intake` | `L2S-000168-002` | **`L1-000168-002`** | `L0-GEN-013, L1-000168-002` |
| `p0_intake` | `L2S-000168-002` | **`L1-000168-002`** | `L0-GEN-013, L1-000168-002` |

另有 1 条**不可比**：期望是**输出层兜底桶**（由输出层产生，非 provider 输出可比），已从可比口径排除 —— gold 评估器对同类行同样不计入 recall：

- `gold_448` canary 比对的是 `L0-GEN-009`，真实期望 `L0-GEN-235`，模型返回 `L2S-SPU000440-010`

另外，Owner 选定「**多标签任一命中**」口径：凡**显式声明**了可接受集合的用例，集合中任一命中即计命中。当前声明 1 条：

| 用例 | 期望 | 声明的可接受集合 | 声明人 | 结果 |
|---|---|---|---|---|
| #1 | `L2S-003016-001` | `L1-003016-001`, `L2-GEN-043` | owner | 命中 |

> ⚠️ **可接受集合必须逐条显式声明**，**不得**推广为「接受模型任何输出」——否则任何用例都不会失配，指标即空洞化。未声明的用例一律维持单标签严格口径。

模型 `deepseek-v4-flash`，日期 `2026-09-25`，receipt `configs/tag-dictionaries/releases/voc-v7.5.1-final/evidence/provider-canary-receipt.json`。

> ⚠️ **两个指标不可混用**：`passed` 只表示不变量门禁通过，**不等于命中率**。未命中的用例：
>


### 6.1 C7 规模口径变更（Owner 决定，**原口径仍未达标**）

| 项 | 值 |
|---|---|
| 任务书原口径（非 inactive 全量） | **3145** ＞ 2900，**差 245** → **未达标** |
| 现行口径（概念级：L0-通用, L1-品类通用） | **882** ≤ 2900 → 达标 |
| 被排除的行数 | 2263（含 L2-SPU专属 1,581）|

Owner 于 2026-09-24 决定把 C7 收口到**概念级**：
C7 的意图是控制**概念**规模，而原口径把 1,581 条 `L2-SPU专属`（属 SKU 覆盖，非概念泛滥）计入了概念规模。

> ⚠️ **原口径（任务书）差距 245 条仍然存在**，已作为 **v7.6-rc forward target** 记录
> （`status: unmet`）。口径变更**不等于**原指标达成 —— 禁止声称「原 C7 口径已达标」。

### 6.2 promotion 两条硬条件（AGENTS §4.2 / 计划书 §659）

promotion 需**同时**满足：①**不少于 300 条经确认金标**；② **`recall@K >= 99%`**（K=80 provisional）。

| 条件 | 现状 | 结论 |
|---|---|---|
| ① 经确认金标 ≥ 300 | **448** 条 | ✅ 已满足 |
| ② `recall@80 ≥ 99%` | **1.0**（267/267） | ✅ 已满足 |

→ **条件②已满足**：经 9 条 Owner 修正后（all-misses-resolved），`recall@80` 由 0.9663 提升至 1.0。修正记录见 `configs/tag-dictionaries/mappings/llm-merge-judgment-corrections.csv`（保留原始判定，不覆盖）。
>
> ⚠️ 但 **`recall@10 = 0.9588 < 99%`**：K=80 为 provisional；若日后把 K 下调到 10，条件②将再次不满足，需另行评估。

> ⚠️ **「新补几条金标」不会改善条件②** —— 补金标只会**扩大分母**，需新行本身被正确召回才有帮助。

### 6.5 金标 vs canary：两个口径测**不同环节**（不可统一）

金标 recall 的命中判定是 `expected_tags[0] in selected_ids[:k]` —— **集合成员**（检索候选覆盖），
**不是** provider 是否返回、**不是**是否排第 1。

| 口径 | 回答的问题 | 当前值 |
|---|---|---|
| **金标 recall** | 检索候选集**是否覆盖**期望标签 | `@80 = 1.0` |
| **canary** | provider **是否选中**期望标签（精确输出）| 可比 **9/9**（含声明）|

**多标签口径对金标毫无影响**：`plural 期望 = 0`
⇒ ANY 与 ALL 等价，已实测而非推断。

若误把 canary 的**精确输出**口径套到金标上，上限仅 **186/267
= 0.6966** —— 那惩罚的是「存在竞争力强的同分标签」，属**字典规模**属性，不是质量问题。

### 6.6 排序集中度（属**质量**信号，非 recall 信号）

期望标签未排第 1 的行：**81/267**。
rank-1 胜出最集中的标签：

| 标签 | scope | rank-1 次数 | 占全部问题行 |
|---|---|---|---|
| `L0-GEN-461` 使用简单 | L0-通用 | 25 | 0.094 |
| `L0-GEN-002` 易清洗 | L0-通用 | 11 | 0.041 |
| `L0-GEN-248` 收纳空间大 | L0-通用 | 7 | 0.026 |
| `L0-GEN-107` 售后解决满意 | L0-通用 | 6 | 0.022 |
| `L2S-000587-004` 线材耐用结实 | L2-SPU专属 | 6 | 0.022 |
| `L0-GEN-454` 材质亲肤品质好 | L0-通用 | 6 | 0.022 |
| `L0-GEN-441` 加热效果好 | L0-通用 | 6 | 0.022 |
| `L0-GEN-006` 安装简单 | L0-通用 | 5 | 0.019 |

> **排序只影响「模型会选哪个」**（因而影响 canary 精确输出），
> **不影响金标 recall**（集合成员不受顺序影响）。
> 未见单一标签主导（最高 0.094 < 0.10）；最集中者为 `L0-GEN-461 使用简单`。
> 逐行清单：`tmp/outputs/gold-outranked-review.csv`。

### 6.3 113 条判定的确认状态：**`partial-owner-review:9-corrected/104-pending`**

判定由大模型产出，**脚本不得代为确认**：只有人类填写
`configs/tag-dictionaries/mappings/llm-merge-judgments-review.csv` 的 `decision` 列，状态才会改变。当前
已填 0/113，其中 **0 条直接牵涉上述失配**，
该表已把这 11 条排在最前。

> 说明：此前该列表为硬编码，同时存在两个方向的错误 ——
> 3 项已解决却仍列为 blocker（金标链已可复现、fallback 已可测、API2 运行字典已切换），
> 而真正未达标的 **C7 scale 却漏列**。现已改为从证据派生，每条 blocker 都对应一个当前为假的条件。

- **未执行**：数据库读写、ACK/ACR 部署、Superset（均需独立授权）。
- **K 值**：全量/批处理为 **K=10**（SPU-scoped）；
  API2 主题闭集为 **K=80 provisional**（`selected_k` 未定）。
  两者 promotion 条件均未满足。
- 运行字典已本地切换（deploy / Playbook），但**未部署到真实环境**。

## 7. 出处

| 项 | 路径 | SHA256（前 16 位） |
|---|---|---|
| 全量字典 | `system_data/main_dim/output/dictionaries/dim_tag_v7.5.1_final.csv` | `3fcdc64a6966bfbd…` |
| API2 主题闭集 | `system_data/main_dim/output/dictionaries/dim_tag_v7.5.1_theme_closed_set.csv` | `a79bc7a7af5f7938…` |
| 全量 release manifest | `configs/tag-dictionaries/releases/voc-v7.5.1-final/release-manifest.json` | `8c249d922758b91e…` |
| 判定数据（含留出验证） | `configs/tag-dictionaries/mappings/llm-merge-judgments-v75.json` | `fdffacc63d9b8b5b…` |
| 判定结果（113 行） | `configs/tag-dictionaries/mappings/yewu-v75-merge-map-llm-determined.csv` | `381d5a1285b73b44…` |

完整推导与逐条证据见 `docs/workflows/workflow-voc-dictionary-v76-tuning-execution-plan.md`。
