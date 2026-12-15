# voc_source_lanes — VOC 数据来源线治理

## 一句话定位

将外部来源（Meltwater 等）转换为可治理 VOC 输入，负责 schema 规范化、来源身份验证、隐私过滤和可追溯性。独立于打标服务，不直接写入生产数据库。

## 当前实现

| 模块 | 平台 | 职责 |
|---|---|---|
| `meltwater/` | Meltwater 社媒监听 | 从 Meltwater API 导出的社媒数据治理 |
| `meltwater/gold.py` | — | Gold 层数据（已验证、已清洗）|
| `meltwater/silver.py` | — | Silver 层数据（原始解析）|
| `meltwater/source_gate.py` | — | 来源准入门禁 |
| `meltwater/evidence_review.py` | — | 证据评审 |

## 七个数据平台总览

| 平台 | 数据库表 | 治理脚本位置 |
|---|---|---|
| Amazon | `stg_amazon_review`（594K）| `system_data/main_dim/etl/13_amazon_governance.py` |
| Zendesk | `stg_zendesk_ticket`（697K）| `system_data/voc_data/raw/zendesk/` |
| Trustpilot | `stg_trustpilot_review`（38K）| `system_data/main_dim/etl/19_trustpilot_review_v2_etl.py` |
| Meltwater | `stg_meltwater_voc`（75K）| `system_data/main_dim/etl/15_meltwater_governance.py` |
| Reddit | `stg_reddit_post`（136）| `system_data/main_dim/etl/18_reddit_post_v2_etl.py` |
| Facebook | `stg_facebook_post`（269）| `system_data/main_dim/etl/12_load_social_voc.py` |
| Instagram | `stg_instagram_post`（535）| 同上 |

## 相关文档

- 数据工程权威指南：`system_data/CLAUDE.md`
- 打标逻辑与技术方法总览：`docs/architecture/architecture-voc-labeling-logic-and-methods-current-stable.md`
