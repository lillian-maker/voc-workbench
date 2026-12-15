# VOC 标签字典 v7.6 —— 最终交付

> 自动生成，请勿手改。构建器：`scripts/run_voc_v76_acceptance.py --build`。
> `promotion.status = ready`；blockers = 0。

## 1. 结论

- 业务 C1–C7 **机器口径全部通过**（`all_checks_pass = True`）。
- 本地候选包运行字典已切 v7.6 final；**生产未部署、未写库、未发布**。
- `promotion.status = ready` 只表示仓库内派生化条件为真，
  **不等于已发布、已部署或通过生产验收**（见第 5 节）。

## 2. 交付物

| 交付物 | 路径 | SHA256 | 状态 |
|---|---|---|---|
| 完整标签字典（4,783 × 35） | `system_data/main_dim/output/dictionaries/dim_tag_v7.6_final.csv` | `03aee9756bd9e0e967d9aae3646ac58b4857784d6f17703cc9cf1639f099d982` | L2 字典级 final |
| API2 运行闭集（2,583） | `system_data/main_dim/output/dictionaries/dim_tag_v7.6_theme_closed_set.csv` | `8e850fea747a6c06569aa3b73d7f884c41ebfe5685cfa118da1508f6c29a6304` | 已切为运行默认 |
| 业务 Excel（5 表） | `configs/tag-dictionaries/releases/voc-v7.6-final/dim_tag_v7.6_final.xlsx` | `f53e49ee792493e07ca47c4d210dfbb5ea1f43bdbe30ea362582a39110e05b1c` | 可交付业务评审 |
| 迁移映射（2,817 行） | `configs/tag-dictionaries/mappings/tag_merge_mapping_v7.5_to_v7.6.csv` | `2b14c40143844f6b73e754c99eaa81a7f4c0371caa096af828f02e6ac1b59efb` | 1,434 行按 Owner 确认结案 |
| 双服务 Playbook + 打包件 | `api_of_voc_playbooks.zip` | `4b9e3243e6ac8f63003a4210916ef0002aaba1116d25c87253e92395b156e875` | 含 3 迭代 side-by-side |
| 验收报告 | `docs/reports/voc-dictionary-v76-acceptance/`（本页 / README / c1-c7.json / DELIVERY-MATRIX.md） | — | 机器口径全通过 |
| ACK 三入口候选 | `playbooks/ack-migration-deployment/artifacts/voc-v7.6-ack-candidate-manifest.json` | `e76bade4e628aa06cc3712731671c24b82541c023242e045aa873aa0df83be3c` | **blocked（未部署）** |

## 3. 证据

| 证据 | 结果 | 位置 |
|---|---|---|
| Provider canary（真实调用） | **10/10 不变量通过**；expected-tag 原始 4/10、按 id 迁移归一 8/10 | `releases/voc-v7.6-final/evidence/provider-canary-receipt.json` |
| 打包态 API2 P95 | **10.849 ms**（上限 250.0 ms，100 样本，in-process fake） | `mappings/v76-merge-candidate-v1/voc-v7.6-api2-packed-p95-receipt.json` |
| C1 人工部分 | `owner-confirmed-no-per-row-verdicts`（逐行结论 20 条为空） | `c1-c7.json` |
| 结构门禁 C1–C7 | `ok`，failures = 0 | `mappings/v76-merge-candidate-v1/voc-v7.6-structure-check.json` |
| 候选选择器消融（检索覆盖） | K=80 召回 0.987（分母 153 条）；`keywords_en` 置空 −0.183，`names`/`definition` 归零；闭集=全量字典 | `mappings/v76-merge-candidate-v1/voc-v7.6-candidate-ablation.md` |
| 变更对账 | 711 行 = 542 退役 + 138 换号 + 31 字段，与 C6 门禁逐项一致 | Excel `changes_vs_v7.5.1` 表 |

## 4. Owner 确认与裁定（2026-09-30）

记录：`configs/tag-dictionaries/mappings/v76-merge-candidate-v1/voc-v7.6-owner-ratification.json`
（解释：`OWNER-DECISIONS-20260930.md`）。**全部为声明式确认，未提供逐行依据。**

| 项 | 规模 | 处置 |
|---|---|---|
| r3_polarity_conflict_rulings_pending | 65 | 采用交付的幸存者极性；不逐簇指定替代极性、不拆分。7 个 P0 少数派极性簇记为已知风险 |
| promoted_to_general_unreviewed | 34 | 保留 L2 专属 -> L0-通用 + total 的提升 |
| l1_id_prefix_convention_pending | 31 | 保留现有合并与改名，scope 维持原样；L1 id 前缀约定仍未建立，但已明示不阻塞 C1–C7 |
| f27_iteration1_field_edits_lost | 31 | 以 v7.5 口径为准（当前 v7.6 final 内容为准），不合回迭代 1 字段，不产出 v7.6.1 |
| per_cluster_confirmation_pending | 169 | Owner 层级的逐簇确认声明。本记录不代填任何逐簇结论；逐簇差异清单仍在 v76-owner-review-pack/（答案列保持为空，构建器强制校验）。 |
| legacy_merge_targets_pending_lost_v75_map | 1434 | 把「待补目标」的 pending 状态改为已决定状态 retire_no_target：累积映射中这 1,434 行的 reason 由 legacy_inactive_target_pending_* 改为 legacy_inactive_retire_no_target_owner_confirmed_20260930，target 保持为空。不伪造任何目标 id；若日后恢复 v7.5 的 915 行映射，应重新开启该项。 |
| d76_12_09_pure_generic_positive_retirement_pending | — | 接受已交付的退役状态；未新增逐条语义结论。 |
| c1_20_cluster_human_spot_check | 20 | C1 人工部分按 Owner 确认结案；抽样表 4 个结论列仍为空，因此认证状态记为 owner-confirmed-no-per-row-verdicts，不记为 human-confirmed。 |

## 5. 仍未完成 / 需独立授权

- **部署**：ACK G0 环境参数、镜像 digest、发布窗口与回滚 Owner 均未提供；
  ACK 候选 blockers = `ack_environment_parameters_missing`, `immutable_image_digests_missing`, `cutover_window_and_rollback_owner_unassigned`, `deployment_and_cutover_not_authorized`, `provider_canary_for_v76_ran_but_no_production_canary_authorization`。
- **生产 canary / 切流 / 生产 DB 写入**：需独立授权，本轮未做。
- **逐行人工依据**：169 簇逐簇确认、1,434 条合并目标、C1 20 簇抽检均以 Owner 声明结案，
  `per_row_answers_supplied = false`；如需逐行留痕，四张待填表仍在 `v76-owner-review-pack/`。
- **K=80 仍为 provisional**（`selected_k=null`）；消融显示 K=20/40/80 在本口径下不可区分，
  且金标侧有 **114 条期望**指向 v7.6 已 inactive 且三张映射表均无继任者的标签：其中 **106 条是 praise 退役**（去向已由方案 A 规定为兜底桶，只需回写金标），**8 条是 problem 退役**（无幸存者、无兜底规则，必须业务逐行裁定）。裁定入口：`configs/tag-dictionaries/mappings/v76-void-expectation-intake/void-expectation-intake.csv`。
- 验收门禁的 `recall = 1.0` 只建立在 42 行共同行集上，引用时必须带上该分母（见消融报告第 5 节）。
- **F27**：31 行迭代 1 触发词/关键词差异按「以 v7.5 口径为准」结案。

## 6. 复现

```bash
PYTHONPATH=.:src python3 scripts/build_voc_v76_release_set.py --build
PYTHONPATH=.:src python3 scripts/switch_voc_api2_runtime_v76.py --write-deploy --confirm-deploy-switch
PYTHONPATH=.:src python3 scripts/build_voc_api_playbooks.py
PYTHONPATH=.:src python3 scripts/build_voc_v76_ack_candidate.py --build
PYTHONPATH=.:src python3 scripts/build_voc_api_playbooks.py
PYTHONPATH=.:src python3 scripts/run_voc_v76_acceptance.py --build   # 生成 c1-c7.json
PYTHONPATH=.:src python3 scripts/build_voc_v76_dictionary_xlsx.py --build
PYTHONPATH=.:src python3 scripts/run_voc_v76_acceptance.py --build   # 交付矩阵与末页吸收上游摘要
```
