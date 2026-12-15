---
title: 标签字典 release 目录
doc_type: readme
module: tag-dictionary
status: current
created: 2026-08-21
updated: 2026-08-21
owner: self
source: ai
---

# configs/tag-dictionaries/releases/ — 标签字典 release 清单

> 每个子目录 = 一个 release 候选/发布的机器合同（manifest + 证据文件）。
> 字典 CSV 本体在 `system_data/main_dim/output/dictionaries/`。

| Release | 状态 | 说明 |
|---|---|---|
| `voc-v6.5.1-unified-candidate-1` | 候选（API1/API2 三资产统一） | 754 主题标签 + Persona/NPS provenance；API2 主题闭集来源 |
| `voc-v7.2-rc-candidate` | ✅ **final**（2026-08-21） | 4,816 行，全字段非空；SPU-scoped K=10；批处理/SPU 场景 |
| `voc-v7.4-yewu-feedback-candidate` | **批处理/SPU 运行默认（2026-08-31 切换）** | 业务反馈 448 行落地；4,781 行 × 35 列（tag_nature）；SPU-scoped K=10；praise 候选层排除 |
| `voc-v7.4-api-theme-closed-set` | **API2 运行默认（2026-08-31 切换，candidate）** | 741 主题闭集 = 705 problem + 36 praise；13 缺失按 D3 剔除；739 eligible |
| `voc-v7.4-final` | ✅ **final（2026-09-01，字典级）** | 4,781 行 × 35 列；金标 448、recall@10=1.0、P0 recall@5=1.0；生产部署仍 blocked |
| `voc-v7.4-api-theme-closed-set-final` | ✅ **final（2026-09-01，字典级）** | 741 主题闭集；同上门禁；生产部署仍 blocked |
| `voc-v7.5-final` | ✅ **final（2026-09-11，字典级）** | v7.4.1 final 闭集上全局概念级语义合并；闭集 3,981 → 3,126（-855）；金标 448 recall@10/40/80/120=1.0、P0 recall@5=1.0（6/6）；merge-map 915 行；生产部署仍 blocked |

> 已归档（2026-09-03）：`voc-v6.5.2-yewu-feedback-candidate`、`voc-v7.0-beta-unified`、`voc-v7.1-hierarchy-candidate` → `archive/dictionaries/releases-20260903/`。

## 规则

- manifest 由对应构建器生成，不手改生成物。**可靠性分级**：
  - 可复现（构建器在库）：`scripts/generate_voc_v7_4_release_manifest.py`、`scripts/generate_voc_v6_5_2_release_manifest.py`
  - **不可按文档复现**：`voc-v7.1-hierarchy-candidate` 与 `voc-v7.2-rc-candidate` 的 manifest 由 `tmp/` 下的一次性脚本生成（`build_v7x_hierarchy_candidate.py`、`build_v72_rc_candidate.py`），该目录按 `AGENTS.md` §6 属可丢弃区，两文件已不存在且无 git 历史。这两份 manifest 只作历史凭据，**不得声称可按文档重建**。
  - 若需要重建这两个 release，需先补档构建器到 `scripts/` 并加 `--check`，否则视为不可复现。
- 任何输出必须记录 dictionary/persona/sentiment release 和 SHA provenance。
- 生产发布需 Provider canary + ACK G0/G1/G2 独立授权。
