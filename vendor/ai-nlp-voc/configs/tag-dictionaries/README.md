---
title: 标签字典合同目录（configs/tag-dictionaries）
doc_type: readme
module: tag-dictionary
status: current
created: 2026-08-21
updated: 2026-08-21
owner: self
source: ai
---

# configs/tag-dictionaries/ — 标签字典合同与 release 清单

> 本目录存放**字典合同/策略/manifest**，不存放字典 CSV 本体（除生产 manifest 快照）。

## 目录结构

```
configs/tag-dictionaries/
├── README.md                       # 本文件
├── releases/                       # release 子目录（机器合同 + 证据）
│   ├── voc-v6.5.1-unified-candidate-1/   # API2 主题闭集 754（在用）
│   ├── voc-v7.2-rc-candidate/            # ✅ v7.2 final（2026-08-21）
│   ├── voc-v7.4-yewu-feedback-candidate/ # 候选：业务反馈 448 行落地（tag_nature 列，未切默认）
│   ├── voc-v7.4-api-theme-closed-set/    # API2 主题闭集候选（741）
│   ├── voc-v7.4-final/                   # ✅ v7.4 final（批处理/SPU 运行默认）
│   ├── voc-v7.4-api-theme-closed-set-final/ # ✅ v7.4 API2 主题闭集 final
│   └── 已归档（2026-09-03）：voc-v6.5.2-yewu-feedback-candidate、voc-v7.0-beta-unified、voc-v7.1-hierarchy-candidate → archive/dictionaries/releases-20260903/
├── production-dim-tag-v6-manifest-stable-20260601.csv   # 历史生产快照（不可移动资产）
├── production-dim-tag-v6-manifest-stable-20260806.csv   # 本地候选快照（待 L3 回查）
├── production-dim-tag-v6-manifest-20260609-complete.csv # 候选完整版
├── batch-to-production-mapping-contract-v1/v2-*.json    # batch→production 映射合同
├── tag_v66_to_v70_mapping.json / theme_v66_to_v70_mapping.json  # v7 层级归并映射
└── spu-vsi-*.json / SPU-VSI-v1-标签字典契约.md           # SPU-VSI 策略（脚本硬编码路径）
```

## 权威字典位置（非本目录）

| 场景 | 路径 |
|---|---|
| **API2 运行默认** | `deploy/voc-nps-service/dictionaries/dim_tag_v7.4_theme_closed_set.csv` —— **文件名是稳定运行键，内容为 v7.6 闭集**（实测 SHA256 `8e850fea…`，与 `main_dim/…/dim_tag_v7.6_theme_closed_set.csv` 逐字节相同）；运行身份以 `deploy/voc-nps-service/release-manifest.json` 的 `release_id` 为准 |
| **批处理/SPU 运行默认** | `system_data/main_dim/output/dictionaries/dim_tag_v7.4.1_final.csv`（release `voc-v7.4.1-final`，SPU-scoped K=10） |
| **v7.6 final（已切本地候选包）** | `system_data/main_dim/output/dictionaries/dim_tag_v7.6_final.csv`（release `voc-v7.6-final`；promotion `ready`，但生产未部署） |
| v6.6（历史不可变基线） | `system_data/dim_registry/current/dim_tag_v6.6_final.csv` —— **不再是最新权威**，仅供历史引用 |
| v7.2 final（历史存档） | `system_data/main_dim/output/dictionaries/dim_tag_v7.2_final.csv` |
| API2 主题闭集 754（历史） | `releases/voc-v6.5.1-unified-candidate-1/` |
| 历史脚本兼容 | `system_data/main_dim/output/dictionaries/dim_tag_v6.3_final_v2.csv` |

> 权威口径以 `AGENTS.md` §4.1 场景级事实源表为准；本表只做导航，冲突时以 §4.1 与 manifest 为准。

## 待完成

- [ ] 生产 manifest 快照（20260806）待新 L3 只读回查后确认是否仍为生产闭集。
- [ ] ACK G0 公司参数（见 `playbooks/ack-migration-deployment/`）。
