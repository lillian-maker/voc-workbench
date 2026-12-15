# v7.6 交付矩阵：2 服务 × 3 迭代版本的 API + Playbook

> 自动生成，请勿手改。生成器：`scripts/run_voc_v76_acceptance.py --build`。

| 迭代 | 服务 | 字典资产 | release / 合同 | Playbook 内路径 | 状态 |
|---|---|---|---|---|---|
| 迭代 1 · v7.5.1 | API1 voc_labeling_service | `system_data/main_dim/output/dictionaries/dim_tag_v7.5.1_final.csv` (4783 行, `3fcdc64a6966…`) | `voc-v7.5.1-final` + `api1/dictionary-release.json` + `configs/voc/full-labeling-v7.5.1-candidate.json` | `playbooks/api-1-voc-labeling-service/dictionaries/dim_tag_v7.5.1_candidate.csv` | done-local；**当前运行默认**（字典钉已切、deploy 已切） |
| 迭代 1 · v7.5.1 | API2 voc_nps_service | `system_data/main_dim/output/dictionaries/dim_tag_v7.5.1_theme_closed_set.csv` (3125 行, `a79bc7a7af5f…`) | `voc-v7.5.1-api-theme-closed-set-final`（运行时合同 `voc-v7.5.1-api-theme-closed-set`） | `playbooks/api-2-voc-nps-service/deploy/voc-nps-service/dictionaries/dim_tag_v7.4_theme_closed_set.csv`（稳定运行键，内容为 v7.5.1） | done-local；**当前运行默认** |
| 迭代 2 · v7.6-rc | API1 voc_labeling_service | `dim_tag_v7.6-rc_candidate.csv` (4783 行, `03aee9756bd9…`) | `voc-v7.6-rc-candidate` + `api1/dictionary-release.json` (`14754cb87b2c…`) + `configs/voc/full-labeling-v7.6-rc-candidate.json` | `playbooks/api-1-voc-labeling-service/dictionaries/dim_tag_v7.6-rc_candidate.csv` (+ `playbooks/api-1-voc-labeling-service/configs/voc/full-labeling-v7.6-rc-candidate.json`) | candidate / promotion `blocked` (1 blockers) |
| 迭代 2 · v7.6-rc | API2 voc_nps_service | `dim_tag_v7.6-rc_theme_closed_set.csv` (2583 行, `8e850fea747a…`) | `voc-v7.6-rc-api-theme-closed-set-candidate` | `playbooks/api-2-voc-nps-service/deploy/voc-nps-service/dictionaries/dim_tag_v7.6-rc_theme_closed_set.csv` | candidate / promotion `blocked` (1 blockers) |
| 迭代 3 · v7.6 final | API1 voc_labeling_service | `dim_tag_v7.6_final.csv` (4783 行, `03aee9756bd9…`) | `voc-v7.6-final` + `api1/dictionary-release.json` (`7d7b9b048acb…`) + `configs/voc/full-labeling-v7.6-final.json` | `playbooks/api-1-voc-labeling-service/dictionaries/dim_tag_v7.6_final.csv` (+ `playbooks/api-1-voc-labeling-service/configs/voc/full-labeling-v7.6-final.json`) | final / promotion `ready` (0 blockers) |
| 迭代 3 · v7.6 final | API2 voc_nps_service | `dim_tag_v7.6_theme_closed_set.csv` (2583 行, `8e850fea747a…`) | `voc-v7.6-api-theme-closed-set-final` | `playbooks/api-2-voc-nps-service/deploy/voc-nps-service/dictionaries/dim_tag_v7.6_theme_closed_set.csv` | final / promotion `ready` (0 blockers) |

## 打包与运行关系

- **Playbook 打包**：`api_of_voc_playbooks.zip`，由 `scripts/build_voc_api_playbooks.py` 生成。两个服务各只有一个 Playbook 目录，三个版本的字典**并列**其中；API2 的 `dim_tag_v7.4_theme_closed_set.csv` 是**稳定运行键**，切换版本 = 改运行键内容 + 改 manifest，属显式可评审动作（而不是静默覆盖）。
- **每个 release 目录自包含**：`release-manifest.json` + `README.md` + `dictionaries/<字典副本>` + `evidence/`（回执 + `index.json`）+ API1 侧 `api1/dictionary-release.json`。避免再次出现「证据只在 gitignored `tmp/`」的链式丢失。
- **运行默认未切换**：`deploy/` 仍是 v7.5.1（API1 投影 `voc-v7.5.1-yewu-feedback-candidate`；API2 运行键内容为 v7.5.1 闭集）；Playbook 字典钉同样保持 v7.5.1。

## 业务交付文件（Excel）

- 完整版 v7.6 final 标签字典（xlsx）：`configs/tag-dictionaries/releases/voc-v7.6-final/dim_tag_v7.6_final.xlsx`（SHA256 `f53e49ee792493e07ca47c4d210dfbb5ea1f43bdbe30ea362582a39110e05b1c`，2713104 B）
- 本地同名副本：`system_data/main_dim/output/dictionaries/dim_tag_v7.6_final.xlsx`
- 构建器：`scripts/build_voc_v76_dictionary_xlsx.py`（`--build` / `--check`）
- 工作表：
  - `README` — 26 行 × 2 列
  - `acceptance_c1_c7` — 8 行 × 4 列
  - `changes_vs_v7.5.1` — 711 行 × 22 列
  - `merge_mapping` — 2817 行 × 5 列
  - `tag_dictionary` — 4783 行 × 35 列

## 未交付 / 未完成项（诚实清单）

- C1 任务书要求的 20 簇**人工抽检结论待填**（抽样表已生成，结论列留空）。
- promotion blockers 见 `c1-c7.json` 的 `promotion.blockers`：逐簇确认、v7.6 canary、R3 极性裁定、L1 id 前缀约定、34 条 L2→L0 提升复核、1,436 条历史合并目标恢复、打包态 P95。
- 未部署、未切流、未写库、未调用 Provider。
