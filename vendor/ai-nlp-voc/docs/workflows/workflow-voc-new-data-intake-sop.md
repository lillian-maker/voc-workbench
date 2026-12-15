---
name: voc-new-data-intake-sop
description: VOC 新增数据接入 SOP — 覆盖新批次数据（已有平台新数据）和新平台接入两个场景。明确文件放置、治理检查、ETL 执行、验证、备份的完整步骤。每次接入新数据前必读。
title: VOC 新增数据接入 SOP
doc_type: workflow
module: voc-data-engineering
status: stable
created: 2026-08-07
updated: 2026-08-07
owner: self
---

# VOC 新增数据接入 SOP

> **每次接入新数据前必读**。覆盖两个场景：  
> A. 已有平台的新批次数据（如 Zendesk 新月份工单、Amazon 新品评论）  
> B. 全新平台接入（如 TikTok 完整接入、得时数据等新来源）

---

## 一、数据来源全景（当前已接入 8 个平台）

> **口径区分（易混）**：本表按**平台**计数，当前 8 个（Amazon / Zendesk / Trustpilot / Meltwater /
> Reddit / Facebook / Instagram / TikTok）。这与全量打标的 **11 个来源分区**不是同一套口径——
> 后者是 ETL 分区，含渠道映射与 checkpoint，见 `AGENTS.md` §3 全量打标行。
> 两者不可互相替代，也不要求数字相等。

| 平台 | 数据类型 | 更新频率 | 负责人工步骤 | ETL 脚本 |
|---|---|---|---|---|
| Amazon | 商品评论 xlsx | 按需（月度/季度）| 下载 xlsx 放入 `voc_data/amazon/` | `etl/13_amazon_governance.py` |
| Zendesk | 客服工单 xlsx | 月度（Momcozy202501.xlsx 格式）| 月末下载放入 `voc_data/raw/zendesk/monthly_xlsx/` | `voc_data/etl/02_zendesk_reddit_etl.py` |
| Trustpilot | 品牌评价 xlsx | 按需 | 下载放入 `voc_data/trustpilot/{国家}-VOC/` | `etl/19_trustpilot_review_v2_etl.py` |
| Meltwater | 社媒监听导出 xlsx | 按需（季度）| 导出放入 `voc_data/meltwater/exports/` | `etl/15_meltwater_governance.py` |
| Reddit | 竞品/品牌讨论 json | 按需 | API 采集放入 `voc_data/reddit/{品牌}/` | `etl/18_reddit_post_v2_etl.py` |
| Facebook | 品牌帖子 xlsx | 按需 | 从 Meta Business Suite 导出 | `etl/12_load_social_voc.py` |
| Instagram | 品牌帖子 xlsx | 按需 | 同上 | 同上 |
| **TikTok** | 评论 xlsx（得时数据）| 暂无稳定周期 | 联系得时数据，放入 `voc_data/raw/tiktok/` | **待建** |

---

## 场景 A：已有平台新批次数据

### A1. 放置文件

```
新文件 → system_data/voc_data/{platform}/
（如不确定归属，先放 voc_data/add_voc_data/ 暂存）
```

**命名约定**：
- Zendesk：`Momcozy{YYYY}{MM}.xlsx`（如 `Momcozy202508.xlsx`）
- Amazon：保持下载时原始文件名（含 ASIN 或品类+日期）
- Trustpilot：`{品牌}-{品类}-{YYYY-MM-DD} {HH_MM_SS}.xlsx`

### A2. 检查文件格式

```bash
# 检查 xlsx 列名是否符合该平台 GOVERNANCE.md 中的字段规范
# 例如 Zendesk 必须有：工单号、工单客户原文、买家退货备注、买家评论...
python3 -c "
import pandas as pd
df = pd.read_excel('system_data/voc_data/raw/zendesk/monthly_xlsx/Momcozy202508.xlsx', nrows=5)
print(df.columns.tolist())
"
```

如果列名不匹配，先对照 GOVERNANCE.md 确认格式变更，再修改 ETL 脚本。

### A3. 执行增量 ETL

```bash
# 先 dry-run 确认
bash system_data/voc_data/etl/run_incremental_etl.sh --dry_run

# 确认无误后 live 执行
bash system_data/voc_data/etl/run_incremental_etl.sh
```

对于 Meltwater / Facebook / Instagram，使用对应专属脚本：

```bash
python3 system_data/main_dim/etl/15_meltwater_governance.py
python3 system_data/main_dim/etl/12_load_social_voc.py
```

### A4. 验证入库

```bash
# 检查 fact_voc_raw 行数增加
docker exec ai_video_pg psql -U voc_bi -d voc_bi -c "
SELECT source_name, COUNT(*) as cnt, MAX(review_date) as latest
FROM fact_voc_raw
GROUP BY source_name
ORDER BY source_name;
"

# 确认新数据 latest 日期已更新
# 确认没有重复（主键冲突会报错，ETL 脚本有幂等保护）
```

### A5. 触发重新打标

新数据入库后，需要对新增的 `fact_voc_raw` 记录执行打标：

```bash
# 查看零标签记录数（新增数据）
python3 system_data/main_dim/etl/08_etl_voc_labeled.py --incremental

# 对零标签记录执行 LLM 打标
python3 system_data/main_dim/etl/11_full_labeling_pipeline.py \
  --source-filter new_only \
  --limit 50000 \
  --chunk 500
```

### A6. 更新备份

```bash
# 参考 system_data/backups/ 备份规范，每次大批量新数据入库后备份
# 见 §三 备份机制
```

---

## 场景 B：全新平台接入

接入全新平台（如 TikTok 完整接入、得时数据、新社媒平台）需要更多前期工作。

### B1. 创建平台目录和治理文档

```bash
mkdir -p system_data/voc_data/{new_platform}/

# 创建 GOVERNANCE.md（参考 zendesk/GOVERNANCE.md 格式）
# 必须包含：
# - 数据源概览（行数/字段数/时间范围）
# - 字段映射规则（原始字段 → 目标字段）
# - voc_text 组装规则（哪几个字段拼接成打标输入）
# - 主键设计（防重复）
# - SPU 桥接方式
# - AIPL 节点分配规则
```

### B2. 创建数据库表 DDL

```sql
-- 参考 system_data/main_dim/ddl/08_zendesk_ticket_v2_ddl.sql 格式
-- 创建 stg_{platform}_post 表
-- 字段必须包含：voc_text / review_date / source_name / brand_id / aipl_node / quality_tier
```

### B3. 编写 ETL 脚本

```bash
# 新建 system_data/main_dim/etl/XX_{platform}_governance.py
# 参考 15_meltwater_governance.py 或 19_trustpilot_review_v2_etl.py
```

### B4. 接入 fact_voc_raw 管道

修改 `system_data/voc_data/etl/03_stg_to_fact_voc_raw.py`，添加新平台的 INSERT 语句。

### B5. 更新文档

- 更新 `system_data/CLAUDE.md` 的平台列表和关键表速查
- 更新 `system_data/README.md` 的目录地图
- 更新 `docs/architecture/architecture-voc-labeling-logic-and-methods-current-stable.md` 的平台与来源相关表述
  （旧 `workflow-voc-labeling-spec-v2.md` 已于 2026-08-12 superseded，不再维护）
- 更新 `docs/INDEX.md` 的数据工程章节

---

## 三、备份机制

### 当前状态

- 只有一次全量备份：`system_data/backups/2026-05-23/`（Phase 8 打标完成后）
- **没有自动备份机制**（需要手动触发）

### 备份执行（每次大批量数据变更后）

```bash
# 创建带日期的备份目录
BACKUP_DATE=$(date +%Y-%m-%d)
mkdir -p system_data/backups/$BACKUP_DATE

# 导出核心表（按 backups/2026-05-23/README.md 格式）
# 1. 小表（字典、维度）：SQL INSERT 格式
docker exec ai_video_pg pg_dump -U voc_bi -d voc_bi -t dim_tag_v6 --data-only > \
  system_data/backups/$BACKUP_DATE/dim_tag_v6_$BACKUP_DATE.sql

# 2. 大表（fact_voc_raw / voc_labeled）：TSV gzip 格式
docker exec ai_video_pg psql -U voc_bi -d voc_bi -c \
  "\copy fact_voc_raw TO STDOUT WITH (FORMAT csv, DELIMITER E'\t', HEADER true)" | \
  gzip > system_data/backups/$BACKUP_DATE/fact_voc_raw_$BACKUP_DATE.tsv.gz

# 3. 生成 SHA256 校验文件
cd system_data/backups/$BACKUP_DATE && shasum -a 256 * > SHA256SUMS
```

### 备份触发时机

| 触发条件 | 备份内容 |
|---|---|
| 新批次数据入库后（新增 > 10 万行）| fact_voc_raw 全量 |
| 重新全量打标完成后 | voc_labeled 全量 |
| 字典发生大幅变更（新增 > 100 个标签）| dim_tag_v6 全量 |
| 每月月末 | 全库快照（所有核心表）|

---

## 四、常见问题

### Q1：新数据格式跟以前不一样怎么办？

先查对应平台的 `GOVERNANCE.md` 确认原始字段规范。如果格式有变，需要更新 GOVERNANCE.md 和 ETL 脚本，再执行入库。**不要直接强行入库格式不匹配的数据**。

### Q2：重复数据怎么处理？

所有 ETL 脚本使用 `INSERT ... ON CONFLICT DO NOTHING` 策略，基于主键（ticket_id / asin+date / review_id）自动跳过重复。执行前可用 `--dry_run` 检查冲突数量。

### Q3：多语言数据怎么处理？

- 英文：直接送 LLM 打标
- 非英文（德/法/西）：先翻译（ETL 脚本内有 LLM 翻译步骤），再打标
- 纯中文/日文：当前字典不覆盖，建议标注 `aipl_node=null` 跳过打标

### Q4：新平台数据怎么确定 AIPL 节点？

参考 `system_data/CLAUDE.md` 中的 AIPL 分配表。原则：
- 产品评论（购买后使用体验）→ L1
- 客服工单（售后/退换）→ L2
- 社媒讨论（自发分享/推荐）→ L3
- 社媒监听（搜索/对比/调研）→ I
- 品牌种草内容 → A

---

## 相关文档

| 文档 | 链接 |
|---|---|
| 数据工程权威指南 | `system_data/CLAUDE.md` |
| 各平台治理方案 | `system_data/voc_data/{platform}/GOVERNANCE.md` |
| 打标逻辑与技术方法总览 | `docs/architecture/architecture-voc-labeling-logic-and-methods-current-stable.md` |
| 打标完整说明书（历史，已 superseded） | `docs/workflows/workflow-voc-labeling-spec-v2.md` |
| 打标治理工作流 | `docs/workflows/workflow-voc-auto-labeling-governance-stable.md` |
| 数仓恢复 SOP | `system_data/backups/2026-05-23/README.md`（参考格式）|
