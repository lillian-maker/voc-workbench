---
paths:
  - "configs/tag-dictionaries/**"
  - "scripts/build_voc_v7*"
  - "scripts/build_tag_*"
  - "scripts/switch_voc_*"
  - "system_data/main_dim/output/dictionaries/**"
  - "system_data/dim_registry/**"
---

# 字典与 release 边界（触碰字典/release 时加载）

## release 是身份，不是容器
`configs/tag-dictionaries/releases/**` 的既有内容**被客户端 pin 了 digest、被 manifest 引用了计数断言、被下游 receipt 记录了 SHA**。

- 新增候选包 = 🟡（记 release id + SHA）
- **修改已有 release 的任何文件 = 🔴**

理由：改一个字段，等于让所有引用它的证据失效——而失效是静默的。

判断标准：**这个文件的内容被别人的证据引用过吗？** 被引用过 → 不可改，只能新建。

## 唯一的字典权威路径
`system_data/dim_registry/current/` 是权威。`system_data/main_dim/output/dictionaries/` 是同内容**镜像**。

镜像与权威不一致时：**永远以 `dim_registry/current/` 为准，镜像由构建器同步，禁止手改镜像。**

## 构建器纪律
- 只通过确定性构建器改产物，**不手改生成文件**。
- 修改 canonical source 后用现有构建器同步；生成物不进 hand-edit。
- `--check` 通过 ≠ 生产已验证（见 `00-invariants.md` §1）。

## 字典语义约束
- `v6.5` 原始 CSV 不可变；新版本由确定性构建器派生。
- `active + low_freq` 才能进入主题候选；`inactive`、`internal`、`L0-BRD-*` 禁止进入 Provider 主题闭集。
- 品牌 / 品线 / SPU / 型号是**维度**，不是主题标签触发词。
- `K=80` 是 provisional；没有 ≥300 条确认金标且 `recall@K >= 99%` 不得 promotion。
- 任何输出必须记录 dictionary / persona / sentiment 的 release 与 SHA provenance。
