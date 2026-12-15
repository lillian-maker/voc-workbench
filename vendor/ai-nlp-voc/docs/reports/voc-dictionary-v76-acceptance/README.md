# VOC 标签字典 v7.6 final 验收报告（业务任务书 C1–C7）

> 自动生成，请勿手改。生成器：`scripts/run_voc_v76_acceptance.py`（`--build` / `--check`）。所有数字均由回执插值，无手抄。

## 0 结论速览

- 字典：`system_data/main_dim/output/dictionaries/dim_tag_v7.6_final.csv` — 4783 行 × 35 列，SHA256 `03aee9756bd9e0e967d9aae3646ac58b4857784d6f17703cc9cf1639f099d982`（非 inactive 2603）
- 与 v7.6-rc 候选**逐字节一致**：`True`（迭代 3 未再改字典，仅 Owner 追认）
- 机器门禁：**全部通过**；结构门禁 `ok=True`，`failures=[]`
- 人工抽检（任务书 C1 要求 20 簇）：**owner-confirmed-no-per-row-verdicts**（抽样表见 `configs/tag-dictionaries/mappings/v76-merge-candidate-v1/voc-v7.6-c1-spot-check-sample.csv`）
- promotion：`ready`，0 项 blocker
- **不声称已发布 / 已部署 / 已通过生产验收**；deploy 运行默认仍为 v7.5.1。

## 1 C1–C7 逐条结果

| 门禁 | 任务书要求 | 实测 | 判定 |
|---|---|---|---|
| **C1 语义唯一** | 关键词族聚类 + 人工抽检 20 簇，每簇非 inactive = 1 | 机器归一同名重复 **0**、精确同名 0；抽样 20 簇中 19/20 簇恰好 1 条存活；人工结论待填 20 条 | ✅ 机器通过 / ⏳ 人工抽检待填 |
| **C2 兜底唯一** | 「正面反馈」「负面反馈」各恰 1 条 active | 正面 1（L0-GEN-235）；负面 1（L0-GEN-236） | ✅ |
| **C3 属性自洽** | 正向 & problem = 0；前缀与 scope 矛盾 = 0 | 正向&problem **0**；非 inactive 硬矛盾 **0**（伪 L0 0、scope 族 0）；inactive advisory 256 | ✅ |
| **C4 合并完整** | 源 inactive 率 100%；映射行数与 inactive 数一致 | inactive **2180**，映射对 **2318**；未映射 inactive **0**；源未退役 **0**；目标缺失 **0** | ✅ |
| **C5 竞品归零** | 竞品品牌 problem 标签 = 0 | `L0-BRD-*` 18 条（`tag_nature=entity`），其中 problem **0**；名称近似 advisory 4 条待人工分诊 | ✅ |
| **C6 回归保护** | 未命中标签 35 列与 v7.5 diff 为空 | 命中集合 **854** 条；集合内变更 711；**集合外变更 0**；未解释丢失 0 | ✅ |
| **C7 规模校验** | 非 inactive ≤ 2,900 | 任务书原口径 **2603**（gap 0）；概念级口径 787（L0-通用,L1-品类通用） | ✅ |

### 1.1 口径说明（必须与数字同时引用）

- **C1_semantic_uniqueness**：机器口径已归零；任务书要求的 20 簇人工抽检已生成确定性抽样表。本次人工部分以 **Owner 声明**结案（未提供逐行结论），因此状态记为 owner-confirmed-no-per-row-verdicts —— 引用时必须说明「无逐行依据」，不得表述为已完成逐簇人工核验。
- **C3_attribute_consistency**：advisory_inactive_mismatch_rows 全为已退役行：任务书 T2.2 把修复范围限定在「非 inactive」，故这些行有意不修，作为口径残余挂账。
- **C5_competitor_zero**：name-substring matches outside L0-BRD-*; expected to include legitimate competitor-comparison themes — human triage required, not an automatic failure
- **C7_scale**：v7.5.1 时任务书原口径差 245（3,145）；v7.6 归并后原口径为 2603，**原口径已达标**，无需再借用 §27 的概念级口径。

## 2 C1 人工抽检样本（20 簇，结论列留空）

| # | group | 概念键 | 极性 | 成员数 | 存活数 | 幸存者 | scope | 已标记复核 |
|---|---|---|---|---|---|---|---|---|
| 1 | `G-RULE-0001` | 功能失效 | 负向 | 78 | 0 | `L0-GEN-025` 按键故障 | L0-通用 | 是 |
| 2 | `G-RULE-0131` | 安全性担忧 | 负向 | 2 | 1 | `L2S-SPU000198-007` 产品安全性担忧 | L2-SPU专属 | 否 |
| 3 | `G-RULE-0261` | 发票与凭证 | 中性 | 1 | 1 | `L2S-SPU000727-007` 发票与凭证 | L2-SPU专属 | 否 |
| 4 | `G-RULE-0391` | 文胸款式对比 | 中性 | 1 | 1 | `L2-BRA-004` 文胸款式对比 | L2-品类专属 | 否 |
| 5 | `G-RULE-0521` | 订单管理-发票需求 | 中性 | 1 | 1 | `L2S-SPU000440-011` 订单管理-发票需求 | L2-SPU专属 | 否 |
| 6 | `G-RULE-0651` | 产后塑形需求 | 正向 | 1 | 1 | `L2-BRA-007` 产后塑形需求 | L2-品类专属 | 否 |
| 7 | `G-RULE-0781` | 双摄像头分屏 | 正向 | 1 | 1 | `L2S-SPU_EXT_B0DSZXGHDK-003` 双摄像头分屏 | L2-SPU专属 | 否 |
| 8 | `G-RULE-0911` | 孕期适用 | 正向 | 1 | 1 | `L0-GEN-490` 孕期适用 | L0-通用 | 否 |
| 9 | `G-RULE-1041` | 支撑性良 | 正向 | 1 | 1 | `L2-SPU_EXT_B0873BV82F-004` 支撑性良好 | L2-品类专属 | 否 |
| 10 | `G-RULE-1171` | 湿巾不连抽 | 正向 | 1 | 1 | `L2-WIPE-002` 湿巾不连抽 | L2-品类专属 | 否 |
| 11 | `G-RULE-1301` | 蓝牙功能 | 正向 | 1 | 1 | `L2S-SPU_EXT_B0DFWJ7J35-010` 蓝牙功能 | L2-SPU专属 | 否 |
| 12 | `G-RULE-1431` | 镜头防刮花 | 正向 | 1 | 1 | `L2S-000585-001` 镜头防刮花 | L2-SPU专属 | 否 |
| 13 | `G-RULE-1561` | 两个泵都显示为同一侧 | 负向 | 1 | 1 | `L2-PUMP-015` 两个泵都显示为同一侧 | L2-品类专属 | 否 |
| 14 | `G-RULE-1691` | 包装不合理 | 负向 | 1 | 1 | `L1-HOME-001` 包装不合理 | L1-品类通用 | 否 |
| 15 | `G-RULE-1821` | 套装搭配不兼容 | 负向 | 1 | 1 | `L2S-009567-003` 套装搭配不兼容 | L2-SPU专属 | 否 |
| 16 | `G-RULE-1951` | 手柄过短 | 负向 | 1 | 1 | `L2S-SPU_EXT_B0BRT7LTVQ-003` 手柄过短 | L2-SPU专属 | 否 |
| 17 | `G-RULE-2081` | 枕头过大过厚 | 负向 | 1 | 1 | `L2S-SPU_EXT_B011U1LIK8-002` 枕头过大过厚 | L2-SPU专属 | 否 |
| 18 | `G-RULE-2211` | 电源适配器 | 负向 | 1 | 1 | `L2S-SPU_EXT_B07HKPXKCD-013` 电源适配器 | L2-SPU专属 | 否 |
| 19 | `G-RULE-2341` | 触控按键敏 | 负向 | 1 | 1 | `L2S-SPU_EXT_B0DD3G4463-006` 触控按键敏感 | L2-SPU专属 | 否 |
| 20 | `G-RULE-2471` | 遮阳 | 负向 | 1 | 1 | `L2S-SPU_EXT_B07RGLBX41-007` 遮阳效果差 | L2-SPU专属 | 否 |

> `human_verdict_same_concept` / `human_verdict_canonical_name_ok` / `reviewer` / `owner_note` 四列由脚本生成为空。**未经人工填写，C1 的人工部分不算完成。**

## 3 promotion blockers（未通过项）


## 4 授权与边界

- Owner 追认（2026-09-30）：169 个同义簇按提案合并，并授权产出 v7.6-rc / v7.6 final release 与双服务 Playbook。**追认的是产出发布物，不是逐簇语义已确认。**
- 未执行：DB 读写、Provider 调用（v7.6 canary）、ACK/ACR 推送、部署与切流、Superset 变更。
- `deploy/` 运行默认仍为 v7.5.1；出现新 release 不等于已部署。

## 5 复现命令

```bash
PYTHONPATH=.:src python3 scripts/run_voc_v76_iteration2_gate.py --check
PYTHONPATH=.:src python3 scripts/build_voc_v76_release_set.py --check
PYTHONPATH=.:src python3 scripts/check_dim_tag_v76_structure.py \
  --dictionary system_data/main_dim/output/dictionaries/dim_tag_v7.6_final.csv \
  --baseline system_data/main_dim/output/dictionaries/dim_tag_v7.5.1_final.csv \
  --hit-set configs/tag-dictionaries/mappings/v76-merge-candidate-v1/voc-v7.6-rc-hit-set.json \
  --apply-hit-set-renames \
  --merge-mapping configs/tag-dictionaries/mappings/tag_merge_mapping_v7.5.1_to_v7.6-rc.csv \
  --scale-max 2900 --scale-scopes "L0-通用,L1-品类通用"
PYTHONPATH=.:src python3 scripts/run_voc_v76_acceptance.py --check
PYTHONPATH=.:src python3 scripts/build_voc_api_playbooks.py --check
PYTHONPATH=.:src python3 scripts/build_voc_v76_ack_candidate.py --check
```
