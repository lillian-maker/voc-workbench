---
name: voc-dictionary-v76-owner-decisions-20260930
description: v7.6 字典交付的 Owner 裁定记录（2026-09-30），逐项说明「裁定通过」的技术含义、绑定工件摘要，以及裁定未覆盖、仍待输入的部分。
title: v7.6 字典交付 — Owner 裁定记录（2026-09-30）
doc_type: decision-record
module: voc-nlp
status: draft
source: ai
created: 2026-09-30
updated: 2026-09-30
owner: self
---

# v7.6 字典交付 — Owner 裁定记录（2026-09-30）

> **本文由 AI 记录并解释，Owner 尚未签署。** `status: draft`。
> 决策来源：Owner 在本会话中声明「裁定全部通过」，针对的是
> `configs/tag-dictionaries/mappings/v76-owner-review-pack/` 的四张待填表
> 与方案 §47 的未完成项清单。
>
> **重要口径说明**：四张表的答案列在裁定下达时**全部为空**（构建器强制校验为空，
> SHA 见下）。因此「裁定通过」在技术上只能解释为**确认已交付的机械口径**，
> 不能解释为「逐行答案已给出」。本文不代替 Owner 填写任何一行答案。

## 1. 裁定绑定工件（SHA256）

| 工件 | SHA256 | 行数 |
|---|---|---|
| `v76-owner-review-pack/r3-polarity-conflicts-review.csv` | `c00f7996bd2eb456ee71f967ee257f2a2bd4e0acb2d853053f78db9fbcc44bb8` | 65（P0 7） |
| `v76-owner-review-pack/scope-promotions-review.csv` | `5559905a58299f415cf62b9cd9be42fdab033b7f2003157b999f46f1cee9f707` | 34 |
| `v76-owner-review-pack/l1-line-scoped-review.csv` | `8e5db1771480fb9a61abaf3fda165e9f869af43264f1cb7394e77f26bdd894e5` | 31 |
| `v76-owner-review-pack/legacy-merge-target-intake.csv` | `7a4e0fd1e87cd2b2a621c056e0accd334b099ab3977325341bdc3308d4c93c10` | 1,434 |
| `tag_merge_mapping_v7.5_to_v7.6.csv` | `b1bcd836fc37a20f757eac41928b5ba884259c8ec7012ebb7a52f7bd5e5f7e8a` | 2,817 |
| `releases/voc-v7.6-final/dim_tag_v7.6_final.xlsx` | `f3076b22325268a9a80550f2353cb16307ea7ce3bc3c0163f86af13d1b0a227f` | 5 表 |
| `voc-v7.6-c1-spot-check-sample.csv` | `a4f84e77c22c40c60acbfa4dd52c4bc8f992c940c6d491f57a49e03ce580b3d0` | 20（结论列留空） |

## 2. 裁定通过 → 按已交付口径执行（无需重建字典）

| # | 事项 | 裁定的技术含义 | 对字典的影响 |
|---|---|---|---|
| 1 | 65 簇 R3 极性冲突 | 按交付的机械口径执行：**采用幸存者极性**，不逐簇指定替代极性、不拆分为两条标签。其中 7 簇（`priority=P0`）幸存者极性为少数派，已记录为已知风险（`survivor_polarity_is_minority=yes`） | 无 |
| 2 | 34 条 L2→L0 提升 | 保留 L2 专属 → `L0-通用` + `total` 的提升 | 无 |
| 3 | 31 个单品行线簇 | 保留现有合并与改名，`scope` 维持原样（`UNCHANGED (L1 needs an id convention)`）；**L1 id 前缀约定仍未建立**，不阻塞 C1–C7 机器口径 | 无 |
| 4 | F27：31 行触发词/关键词差异 | 以 **v7.5 口径为准**，即当前 v7.6 final 内容即为准；**不把迭代 1 的字段变化合回**，不产出 v7.6.1 | 无（即保持现状） |

> 第 4 项是本记录中唯一需要推导的一项：F27 提出时给的是「合回」或「以 v7.5 为准」两个方向。
> 已交付的 `dim_tag_v7.6_final.csv` 与 v7.5 逐列一致，故「通过（不改动）」对应为「以 v7.5 为准」。
> 若 Owner 实为要求合回迭代 1 字段，请划改本文并触发 v7.6.1 候选构建（会改变字典 SHA 与全部 release）。

## 3. 裁定**未**覆盖、仍待输入的部分（不得据本文推进）

| 事项 | 状态 | 原因 |
|---|---|---|
| 1,434 条历史合并目标逐行答案 | `blocked-input` | 裁定下达时该表 **1,434 行答案列全空**；「裁定通过」无法凭空产生 1,434 个目标 id。不得推断为 `retire_no_target`，也不得据此重跑金标 fallback 通道 |
| 169 簇**逐簇**语义确认 | `blocked-input` | Owner 追认（§已记录）≠ 逐簇确认；这是数据输入，不是裁定 |
| C1 任务书要求的 20 簇人工抽检结论 | `blocked-input` | 抽样表 4 个结论列仍为空；`certification_complete` 保持 false |
| v7.6 Provider canary | `blocked-authorization` + `blocked-input` | 需真实 Provider 授权**与**凭据注入路径（无凭据无法执行） |
| ACK G0 / 镜像 digest / 部署切流 / 切 `deploy/` 运行默认 | `blocked-authorization` | 公司参数 + 独立授权 |

**结论边界**：本次裁定把 4 项「只差一次表态」的决策收敛为「按已交付口径执行」，
但 **不能**把 `promotion` 从 `blocked` 改为通过，也不能宣称 v7.6 已发布/已部署/已通过生产验收。
`deploy/` 运行默认仍是 v7.5.1。

## 4. 本裁定同时关闭的门禁

- **D76-13-15 打包态 API2 P95**：`done-local`。用 Owner 提供的仓库外 venv
  （`/Users/REDACTED/.local/share/voc-canary-venv`）实测 **p95 = 11.538 ms**（上限 250 ms，
  100 样本，in-process fake，无网络/无 DB/无 Provider 调用）。回执：
  `configs/tag-dictionaries/mappings/v76-merge-candidate-v1/voc-v7.6-api2-packed-p95-receipt.json`。
  被测对象是**当前随包发布**的运行字典（`voc-v7.5.1-api-theme-closed-set`），
  **不是** v7.6 闭集切换后的延迟。

## 5. 签署区（Owner 填写）

| 字段 | 值 |
|---|---|
| Owner 签署 | |
| 签署日期 | |
| 对第 2 节第 1 项的逐簇补充（可留空） | |
| 对 F27 方向的最终确认（以 v7.5 为准 / 合回迭代 1） | |
