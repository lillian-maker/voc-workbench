---
title: VOC 标签字典版本关系当前架构
doc_type: architecture
module: voc-auto-labeling
topic: tag-dictionary-version-current
status: stable
created: 2026-06-03
updated: 2026-09-01
owner: self
source: human+ai
evidence_grade: L3-preserved-production-read-only-snapshot-plus-L2-local
---

# VOC 标签字典版本关系当前架构

> 本文区分“本地最新字典”“API/批处理 release”“历史兼容字典”和“生产 manifest”。截至 2026-09-01 没有新的生产只读连接，因此任何本地 manifest 都不能被写成当前生产闭集。

## 1. 当前结论

- `system_data/dim_registry/current/dim_tag_v6.6_final.csv` 是新批处理和 API2 的当前不可变基线（2,840 行）；`main_dim/output/dictionaries/dim_tag_v6.6_final.csv` 为同内容镜像，不再独立维护。
- `system_data/main_dim/output/dictionaries/dim_tag_v7.1_candidate.csv` 是 2026-08-20 层级治理候选（7,635 行，Promotion blocked）；v6.7（16,453 行）与 v7.0_beta（904 行）分别为 SPU 膨胀与过删诊断版，均不直接使用。
- `dim_tag_v6.3_final_v2.csv` 仅保留给尚未迁移的历史脚本；不得再描述为全项目唯一最新字典。
- **2026-09-01 字典级 final**：`voc-v7.4-final`（`dim_tag_v7.4_final.csv`，4,781 行 × 35 列，SHA256 `f202aee1…`）是批处理/SPU 运行默认；`voc-v7.4-api-theme-closed-set-final`（`dim_tag_v7.4_theme_closed_set.csv`，741 主题闭集，SHA256 `264ea8dd…`）是 API2 运行默认。两者 manifest `status=final`、promotion `approved`，但生产部署与 DB 写入仍 blocked，K=80 仍 provisional。
- API1 当前 evaluation release 是 v6.4 派生的 2,381 行独立 release；它不是 v6.5，也不能被静默覆盖。
- **2026-09-01 API1 本地切换**：API1 本地默认 evaluation release 切为 `voc-v7.4-yewu-feedback-candidate`（`deploy/voc-labeling-service/config/dictionary-release.json`，4,781 行，manifest SHA256 `7e1de084…`）；公网部署未变，v6.4 release 保留显式选择。
- vNext 从 v6.5 派生 `voc-v6.5.1-unified-candidate-1`，通过 release manifest 消费；原 v6.5 CSV 保持不变。
- production manifest 只有在新的 L3 生产只读回查后才能确认。`20260601`、`20260609`、`20260806` 都是本地保留资产，不因文件名中的 `stable` 自动获得“当前生产”身份。

## 2. 资产与职责

| 资产 | 本地规模/身份 | 当前职责 | 证据边界 |
|---|---:|---|---|
| `system_data/dim_registry/current/dim_tag_v6.6_final.csv` | 2,840 行、34 列、SHA256 `385cf82f85f09c211109f8a490ca8302dd265e52897065990f0bf470e27445d4` | v6.6 基线（`main_dim` 同内容镜像已归档 2026-09-03） | L2 文件核验；L3 快照仍为 2026-08-10 的 2,354 行口径 |
| `dim_persona_v1.csv` | 82 行 | Persona v1 基线 | L2 文件核验 |
| `dim_voc_sentiment_v1.csv` | 5 行 | NPS 五档基线 | L2 文件核验 |
| `dim_tag_v6.4_final.csv` | 2,354 行 | API1 evaluation release 的历史 base（已归档 2026-09-03） | L2 本地资产 |
| `dim_tag_v6.3_final_v2.csv` | 2,346 行 | 历史脚本兼容 | L2 本地资产 |
| `production-...20260601.csv` | 3,146 unique tag_id | 2026-06-01 保留的生产闭集快照 | 不是 2026-08-16 实时生产证明 |
| `production-...20260806.csv` | 3,163 unique tag_id | 2026-08-06 本地候选/保留快照 | 未经当前 L3 回查，不得升格 |
| API1 `external_service_v1_candidate` | 2,381 行 | 现有 v6.4 evaluation release | 保持兼容，不被 vNext 覆盖 |
| `voc-v6.5.1-unified-candidate-1` | 754 个非品牌候选标签；manifest SHA256 `858825d8609bb1f4a6f204e0ff46fd745b09e78b6afc3e264b3e3db4c9ce9bff` | API1/API2/批处理统一候选 release | L2 已生成并可复建；Promotion 仍 blocked，不能称生产 release |
| `dim_tag_v7.1_candidate.csv` | 4,562 行；L0 749 / L1 235 / L2品类 1,068 / L2-SPU 2,510 | 2026-08-20 层级治理候选（已归档 2026-09-03） | L2 candidate；Promotion blocked（缺人工确认金标；LLM 候选金标非人工确认）|
| `system_data/dim_registry/current/dim_tag_v6.7_final.csv` | 16,453 行 | SPU 草稿膨胀诊断版（同名冗余 10,533 行）；v7 谱系构建 base 保留 | 已诊断，不直接使用 |
| `dim_tag_v7.0_beta.csv` | 904 行 | 过度去重诊断版（SPU 专属 118，覆盖不足）（已归档 2026-09-03） | 已诊断，不直接使用 |
| `dim_tag_v7.4_final.csv` | 4,781 行、35 列、SHA256 `f202aee1408556e83024d68880b8a0e79784b25d5ee746c15becdab2fa507748` | **批处理/SPU 运行默认（`voc-v7.4-final`，2026-09-01 字典级 final）** | L2 manifest `status=final`；生产部署/DB 写入 blocked |
| `dim_tag_v7.4_theme_closed_set.csv` | 741 行（739 eligible）、35 列、SHA256 `264ea8dd85cf8e83b9c412f6953de8a222cc996dacbd7cf0d51c3a2d3d9f00d9` | **API2 运行默认（`voc-v7.4-api-theme-closed-set-final`，2026-09-01 字典级 final）**；K=80 provisional | L2 manifest `status=final`；生产部署 blocked |

## 3. v6.5 本地事实

| 指标 | 数值 |
|---|---:|
| 总标签 | 2,354 |
| active | 545 |
| low_freq | 227 |
| active + low_freq | 772 |
| inactive | 1,580 |
| internal | 2 |
| API 主题标签闭集 | 754（772 减去 18 个 `L0-BRD-*`）|
| `keywords_en` 均值 | 11.95 |
| `consumer_phrases` 均值 | 24.62 |
| trigger must-have 覆盖 | 718/772（93.0%）|
| trigger must-not 覆盖 | 702/772（90.9%）|
| trigger confidence-floor 覆盖 | 772/772（100%）|
| trigger negative-example 覆盖 | 718/772（93.0%）|

活跃集合仍有 13 组中文重名和 21 组英文重名。重名不等于可自动合并；release 必须以 `tag_id + tag_scope + category` 唯一寻址，并生成碰撞报告。

v6.3 到 v6.5 新增 8 个 ID：3 个竞品、3 个使用场景、2 个用户人群标签。它们缺少部分 `consumer_card/story_lines/strategy_package/biz_action/problem_type` 字段；v6.5.1 只能补充有依据的内容，无法证明的字段必须记录豁免，不得臆造。

## 4. 场景级事实源

| 场景 | 必须使用 | 禁止动作 |
|---|---|---|
| 批处理/SPU 运行默认 | `dim_tag_v7.4_final.csv` + release `voc-v7.4-final`（SPU-scoped K=10，tag_nature 排除 praise） | 回退 v7.2/v7.3 或忽略 `tag_nature` 过滤 |
| API2 运行默认 | `dim_tag_v7.4_theme_closed_set.csv` + release `voc-v7.4-api-theme-closed-set-final`（741 闭集，739 eligible） | 把 36 个 praise 放回候选；K=80 未证明前升格 |
| API1 现有 evaluation | `external_service_v1_candidate` | 用 v6.5/v7.4 文件覆盖同一 release_id |
| **API1 本地默认（2026-09-01 切换）** | `deploy/voc-labeling-service/config/dictionary-release.json` + release `voc-v7.4-yewu-feedback-candidate` | 未经回归直接改公网默认；忽略 evaluation 状态 |
| API1 vNext | 新的并行 v6.5.1 release_id | 在没有回归和 mapping 的情况下切默认 release |
| 品牌/SPU | 维度识别资产 | 把 `L0-BRD-*` 放进主题标签 Provider 候选 |
| NPS | `dim_voc_sentiment_v1.csv` + release provenance | Prompt 硬编码五档后声称已消费字典 |
| Persona | `dim_persona_v1.csv` + release provenance | 只传名称且不记录版本 |
| 生产闭集校验 | 当前生产 `dim_tag_v6` 的新 L3 只读快照 | 把任一本地 dated manifest 宣称为今日生产 |

## 5. v6.5.1 release manifest 最小合同

manifest 必须冻结以下字段：

- `release_id`、`schema_version`、`status=candidate`、基线版本与基线 SHA256；
- tag/persona/sentiment 资产相对路径、SHA256、行数；
- 标签状态过滤和 `L0-BRD-*` 维度排除规则；
- eligible tag_id 闭集、碰撞报告与字段豁免报告的 SHA256；
- candidate selector 版本、Prompt schema 版本和经评测选择的 K；
- fake-provider 门禁的来源数、并发、性能阈值与失败关闭矩阵；
- API1 兼容 release、API2 响应兼容说明；
- 证据等级、禁止动作和 promotion gates。

manifest 不包含 Provider key、数据库密码、生产 DSN 或客户原文。

当前 manifest 位于 `configs/tag-dictionaries/releases/voc-v6.5.1-unified-candidate-1/release-manifest.json`。它同时冻结 754 个 eligible tag_id、12 组中文重名、21 组英文重名、8 个新标签业务字段豁免和 70 个 Trigger 豁免。现有人工/共识资产没有可直接用于 v6.5.1 的合法 tag_id，因此 `selected_k=null`、`provisional_k=80`，Promotion 按合同保持 blocked。

## 6. 迁移路径

```text
immutable v6.5 CSV
  -> deterministic audit
  -> governed v6.5.1 candidate assets
  -> shared release manifest
  -> API1 side-by-side release + API2/batch consumers
  -> local fixture/fake-provider gates
  -> separate authorized canary
  -> separate L3/L4 production promotion
```

任何阶段失败，都回到上一不可变 release；不修改 v6.5 原件、不改写旧 API1 release、不写生产数据库。

## 7. 当前未决事实

- 2026-09-01 的生产 `dim_tag_v6` 实际 hash、行数和默认 release。
- `20260806` manifest 是否曾被正式 promotion。
- 生产 API1/API2 当前镜像与字典 SHA 是否仍和本地候选一致。

这些项目只有新的 L3 只读证据或 L4 授权发布凭证才能关闭。

## 8. v7.4.1 → v7.6 版本链（2026-09-30 更新）

```
v6.5 不可变基线（2,354）
   └── v7.4.1 final（4,783 行；API2 闭集 3,983；批处理/SPU 运行默认）
          └── v7.5 final（4,783 行；非 inactive 3,148）   【仓库已有，继承基线】
                 ├── v7.5.1   「结构修复」T2 + D1/A3 positive_theme + D3-b entity
                 │             字典 SHA 3fcdc64a…；闭集 3,125；**已切运行默认（2026-09-24）**
                 └── v7.6-rc  「全库同义簇归并」T1：169 簇 / 542 条成员退役 / 138 换发
                        │        字典 SHA 03aee975…；闭集 2,583；非 inactive 2,603
                        └── v7.6 final  「T3 品牌收口 + C1–C7 验收交付」
                                  字典 SHA 03aee975…（与 rc **逐字节一致**；迭代 3 未再改字典）
                                  闭集 SHA 8e850fea…；promotion `blocked`（生产）；**本地候选包运行默认已切**
```

| 版本 | 字典 | 行数 | 非 inactive | 归因 eligible | 闭集 | 状态 |
|---|---|---|---|---|---|---|
| v7.4.1 | `dim_tag_v7.4.1_final.csv` | 4,783 | 4,003 | 3,981 | 3,983 | L2 字典级 final（运行默认，批处理/SPU） |
| v7.5.1 | `dim_tag_v7.5.1_final.csv` | 4,783 | 3,145 | 3,123 | 3,125 | L2 字典级 final（2026-09-24~09-30 曾为 API2 运行默认，现保留以便回切） |
| v7.6-rc | `dim_tag_v7.6-rc_candidate.csv` | 4,783 | 2,603 | 2,581 | 2,583 | L2 candidate（Owner 追认后承接为 final） |
| **v7.6 final** | `dim_tag_v7.6_final.csv` | 4,783 | **2,603** | **2,581** | **2,583** | L2 字典级 final（Owner 追认；**2026-09-30 起为 API2 本地候选包运行默认**） |

**替换禁忌**：
- v7.6 final 与 v7.6-rc **标签内容相同**，不得描述成「迭代 3 又改了字典」；差异只在 Owner 追认与 release 身份。
- v7.6 的 `deploy/` 运行默认**未切换**；Playbook 内三版本 side-by-side，切换是显式动作。
- `promotion` 为 `blocked`：逐簇业务确认、v7.6 Provider canary、R3 极性裁定、L1 id 前缀约定、
  34 条 L2→L0 提升复核、1,434 条历史合并目标恢复、打包态 P95 均未完成。
- 直接替换会让历史 `voc_tags`、BI 视图与业务 P0 intake 的旧 id 失去解释锚点；
  必须消费 `configs/tag-dictionaries/mappings/tag_merge_mapping_v7.5_to_v7.6.csv`（**2,817 行**；v7.5.1 中存在而 v7.6 缺失的 138 个 id 全部可解析）。
