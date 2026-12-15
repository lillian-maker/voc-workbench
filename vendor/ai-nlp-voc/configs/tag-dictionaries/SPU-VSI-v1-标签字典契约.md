# SPU-VSI v1 标签字典契约

本契约冻结 SPU-VSI v1 的标签级评分字段与全局评分政策。它是 v6.5 候选映射的输入，不代表 v6.5 已发布或当前生产字典已切换。

## 三层边界

1. 标签字典保存稳定概念与评分边界：是否纳入、SPU归因、问题家族、极性政策、影响默认值/下限和关键门禁。
2. 全局评分政策保存统一算法：置信度门槛、问题家族去重、饱和归一化和关键负向保护。
3. 单条VOC结果保存运行时判断：原文证据、实际极性、实际影响等级、置信度和最终分数。

标签字典不得保存某条VOC的最终标签分或模型置信度。

## P0 枚举

| 字段 | 枚举/约束 | 含义 |
|---|---|---|
| `vsi_eligibility` | `include / exclude / conditional` | 是否进入SPU-VSI |
| `spu_attribution_policy` | `direct / conditional / non_product` | 是否可直接归因到产品 |
| `issue_family_id` | `F_`开头的大写稳定ID | 同一VOC内的问题家族去重键 |
| `polarity_policy` | `contextual / fixed_positive / fixed_negative` | 极性由原文判断或由概念固定 |
| `impact_default` | `1 / 3 / 5` | 轻微、明显、严重的受控先验 |
| `impact_floor` | `1 / 3 / 5 / null` | 关键概念允许的最低影响等级 |
| `critical_gate` | `none / safety / core_unusable` | 防止严重负向被正向标签抵消 |
| `evidence_rule_id` | `EVID_*_Vn` | 计分所需的原文证据规则 |
| `exclusion_route` | `product / service / logistics / channel / other` | 排除后进入的运营分析通道 |

## 关键条件约束

- `include` 必须使用 `direct` 归因，并填写问题家族、极性政策、影响默认值和证据规则。
- `conditional` 必须使用 `conditional` 归因，并额外填写归因证据规则。
- `non_product` 必须 `exclude`；所有排除标签必须填写 `exclusion_route`，且不得携带计分强度或关键门禁。
- `safety` 与 `core_unusable` 必须直接归因到SPU、固定负向、`impact_default=5`、`impact_floor=5`。
- `impact_default` 不得低于 `impact_floor`。

## 冻结的全局政策

- 标签置信度门槛：`0.80`。
- 影响等级：仅允许 `1、3、5`。
- 问题家族去重：`max_abs`。
- 单条VOC归一化：`100 × tanh(family_sum / 5)`。
- 安全或核心不可用门禁：最终记录分不得高于 `-60`。
- 无法归因到SPU的标签：不进入SPU-VSI，保留到对应运营分析通道。

机器可执行合同位于：

- `src/voc_labeling_service/contracts/spu_vsi.py`
- `configs/tag-dictionaries/spu-vsi-scoring-policy-v1.json`

## 当前边界

本阶段不批量修改 v6.4/v6.4.1 标签行，不改变 `tag_id`，不更新稳定生产清单，也不启用正式SPU排名。下一阶段应针对2,116条active标签生成带来源和置信度的v6.5候选映射。
