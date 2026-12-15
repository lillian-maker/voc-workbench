# Dictionary Release and Quality Policy

## 1. 目标

第三方服务必须把“字典版本”和“标签质量”作为同一个 release gate 管理，不能只返回一组 tag_id。

每次 job 必须绑定：

~~~text
dictionary_release_id
manifest_sha256
dictionary_schema_version
policy_version
policy_hash
prompt_version
model_route_id
input_sha256
input_row_count
~~~

## 2. 当前字典事实

| 资产 | 数量 | 服务含义 |
|---|---:|---|
| system_data v6.2 batch base | 2,346 | 当前本地 batch base |
| business overlay | 35 | draft，不能默认对外 |
| batch combined | 2,381 | 当前 batch contract |
| production manifest | 3,146 | 生产闭集事实源 |
| batch base 与 production 交集 | 约 2,329 | 可作为 candidate release 的审阅起点 |

当前 batch-only 约 52 个，其中 base-only 17 个、draft overlay 35 个。它们不能在没有 mapping/deprecation 和 owner approval 的情况下直接对外。

## 3. Release 生命周期

~~~text
draft
  -> diff_reviewed
  -> mapping_reviewed
  -> quality_validated
  -> evaluation
  -> approved
  -> active
  -> deprecated
  -> retired
~~~

状态迁移必须记录 actor、时间、输入 manifest hash、差异报告和审批证据。

## 4. 推荐的外部 release

### external_service_v1_candidate

用途：evaluation-only。

规则：

- 只包含经过审阅的 batch/production 交集；
- batch-only 标签默认 quarantine；
- 35-row draft overlay 默认 quarantine；
- 允许 provider labeling，但不允许 production backflow；
- 必须有独立 200-row holdout 和人工复核结果。

### external_service_v1_full

用途：未来 production profile。

规则：

- 以生产 3,146 闭集为目标；
- 完成 batch → production mapping；
- 完成 deprecation replacement；
- 完成 candidate recall、scope、跨来源和语言 holdout；
- 完成安全、隐私、成本和故障演练。

## 5. 字典对外可见性

### 默认可见

~~~text
tag_id
canonical_tag_id
display_name
short_definition
scope
locale
status
deprecated_to
release_id
manifest_sha256
~~~

### 默认不可见

~~~text
keywords
negative blockers
candidate scoring internals
dept_owner
risk policy internals
KPI ids
storyline ids
provider prompt
provider routing rules
~~~

如客户只需要显示标签名称，提供 dictionary projection；服务内部继续使用完整的受保护 contract。

## 6. 质量门禁

### L0 输入完整性

- 文件可读取；
- schema 可解析；
- client_row_id 唯一；
- text 非空；
- 文件 hash 与 registration 一致；
- row count 可解释。

### L1 输出合同

- JSON schema 通过；
- 每行有明确 status；
- provider error 不转换为 no-label；
- labels 数量不超过策略上限。

### L2 字典一致性

- invalid_tag_count = 0；
- orphan_tag_count = 0；
- tag_id 属于 pinned release；
- deprecated tag 有 canonical replacement 或明确拒绝。

### L3 证据和置信度

- confidence 在 0 到 1；
- confidence 低于阈值进入 review；
- evidence 是原文连续片段、hash 或合法 offset；
- evidence 不匹配则丢弃该 label；
- 无证据时不生成高风险标签。

### L4 业务质量

- 第三方 gold holdout；
- 按 source、language、category、product line 分层；
- weighted 和 macro precision 同时报告；
- raw coverage、accepted coverage、manual-review rate 分开报告；
- scope unresolved 不被包装成已解析。

### L5 运行质量

- p50/p95 latency；
- provider error rate；
- retry 次数；
- cost per submitted row；
- cost per accepted row；
- checkpoint resume 成功率；
- webhook 或 result download 成功率。

## 6.1 Task 7 本地实现边界（2026-07-14）

- `evaluate_row_result` 对脱敏后的 `RowExecutionResult` 再执行 pinned release、release-owned canonical mapping、confidence 和 evidence gate；invalid/orphan、canonical mapping 冲突均阻断，低置信、evidence 缺失或空 evidence reference 进入人工复核；
- `build_quality_report` 聚合 schema、invalid/orphan、raw/accepted coverage、manual review、provider error、evidence validation 和成本字段；重复 `service_row_id` fail closed，空结果集为 blocked；
- `raw_coverage` 指脱敏结构化结果在 Task 7 gate 前的覆盖，不是 raw provider response coverage；raw provider response 仍不持久化；
- `can_activate_profile` 返回全部缺失证据。evaluation 是唯一 enabled profile；production 即使提供完整测试 evidence 也仍由 `profile_disabled` 总开关阻断；
- `configs/voc-labeling-service/release-profiles.yaml` 是与代码策略一致的静态审阅合同，尚未实现 runtime loader、持久化 activation ledger 或 operator write API；
- 本阶段没有运行独立 holdout、没有改变 dictionary release 状态，也没有 provider、网络监听、数据库、staging 或 production 副作用。

## 7. Production profile 的前置条件

以下条件全部满足后才能开放 production profile：

1. external_service_v1_full 已 approved；
2. mapping/deprecation contract 完整；
3. invalid/orphan 保持 0；
4. 独立 holdout 达到产品批准阈值；
5. 当前 drift remediation 已通过复核；
6. scope source-lineage 不再 unresolved；
7. PII、provider、区域和 retention policy 完成审计；
8. tenant isolation 和越权测试通过；
9. 预算、限流、断点和故障恢复演练通过；
10. rollback、结果冻结和审计查询可用。
