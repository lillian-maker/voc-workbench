# voc-v7.6-final

> 自动生成，请勿手改。构建器：`scripts/build_voc_v76_release_set.py`（`--build` / `--check`）。

| 项 | 值 |
|---|---|
| release_id | `voc-v7.6-final` |
| status | `final` |
| iteration | `iteration-3`（v7.6-rc） |
| 证据等级 | `L2-local-owner-ratified-iteration-3` |
| 字典 | `dim_tag_v7.6_final.csv` — 4783 行，SHA256 `03aee9756bd9e0e9…` |
| 归因 eligible | 2581 |
| promotion | `ready`（0 项 blocker） |
| 创建日期 | 2026-09-30 |

## 边界

- 本 release 由 **Owner 追认**（2026-09-30）产出；逐簇业务确认、R3 极性裁定、
  L1 id 前缀约定与 v7.6 Provider canary **均未完成**，见 manifest 的
  `owner_ratification` 与 `promotion.blockers`。
- 本 release **不切换运行默认**：`deploy/` 仍为 v7.5.1；出现新 release 不等于已部署。
- 未提交 DB 写入、未调用 Provider、未部署。

## 证据

`evidence/index.json` 记录了 19 个随附回执的文件名与 SHA256，以及复现命令。
