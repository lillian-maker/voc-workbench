---
paths:
  - "system_data/main_dim/etl/**"
  - "src/voc_source_lanes/**"
  - "scripts/*logistics*"
  - "scripts/generate_*"
  - "scripts/validate_*"
  - "scripts/record_*"
---

# 数据管道边界（触碰 ETL / source lane 时加载）

## 角色边界
pipeline-agent：**不碰字典，不碰服务**。只消费 release。

数据管道的 schema 变更与后端耦合极高（改 schema 一切跟着改），因此它是**串行的关键路径**，不是可并行的独立单元。

## 数据源与事实
- 生产已入仓来源、物理 lane、derived/legacy lane 的映射以 `configs/voc/source_lane_registry_v1.json` 为准。
- Meltwater 是聚合工具，可覆盖多个社媒子平台，**不能和物理来源数简单相加**。
- `fact_voc_raw` / `voc_labeled` 的行数**有两种口径且差异未经推断**（见 `AGENTS.md` §2 L3 refreshed 行）。不得把任一数字写成当前事实，需数据 Owner 确认。

## 本目录大量脚本的性质
`scripts/generate_*` / `validate_*` / `record_*` 是**证据生成与门禁链**，不是业务逻辑。
修改它们等于修改证据的产生方式——这类改动必须：
1. 说明改变了哪条证据的语义
2. 检查是否有既有 receipt 因此失效
3. 在 `DECISIONS_PENDING.md` 登记
