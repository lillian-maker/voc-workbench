---
name: voc-sop-yuqing
description: 舆情工单 VOC 入库 SOP。source_id=27，xlsx 格式，4,132 条待入库，含来源 URL 和平台信息。
doc_type: ingestion-sop
platform: yuqing
source_id: 27
status: pending-execution
priority: P1
created: 2026-08-09
---

# SOP-09 舆情工单入库说明书

---

## 1. 平台角色定位

- **数据来源**：品牌方从舆情监控平台（第三方）导出的舆情数据
- **业务价值**：品牌声誉管理视角的 VOC，已有人工分类（舆情分类/产品分类/问题类别），含跨平台来源（Reddit/YouTube/Facebook/Blog等）
- **AIPL 位置**：A（认知层）+ I（兴趣层）
- **特殊价值**：有人工标注的`舆情等级`（P1/P2/P3）和`问题类别`，可作为打标 Ground Truth 补充
- **当前缺口**：4,132 条完全未入库

---

## 2. 数据存储位置

```
system_data/voc_data/add_voc_data/yuqinggongdan/
└── 舆情数据_20260807200144569.xlsx   ← 4,132 行
```

---

## 3. 原始字段（21列）

| xlsx 字段 | 说明 |
|---|---|
| `舆情ID` | **业务主键**，格式：`1785896400000_H5F6gTL-CZDMDGPvPPiW9Rwe9rUA` |
| `舆情链接` | 原始内容链接（VOC 来源 URL）|
| `舆情分类` | 社媒/新闻/博客等 |
| `标题` | 内容标题（**VOC 文本之一**）|
| `内容概要` | AI 摘要（**VOC 文本之一**，非原文）|
| `产品分类` | 涉及的产品类别 |
| `问题类别` | 问题分类 |
| `内容类型` | Forum Post Reply / Video Comment / Blog Post 等 |
| `相关性` | 相关/未提及/其他 |
| `浏览量` | 浏览数 |
| `浏览量环比` | 浏览量变化率 |
| `转赞评数量` | 互动总量 |
| `情感描述` | 正面/负面/中立 |
| `舆情等级` | P1/P2/P3（P1 最高风险）|
| `来源` | Reddit / YouTube / Facebook 等 |
| `国家` | 国家（可空）|
| `作者` | 作者（可空）|
| `粉丝数量` | 作者粉丝数 |
| `发布时间` | 内容发布时间 |
| `处理状态` | 未创建工单/已处理等 |

**重要说明**：`内容概要` 是**AI 摘要，不是原文**。理想情况下应通过 `舆情链接` 抓取原文，但在没有原文的情况下，摘要也有打标价值（标注时需标记为 AI 摘要）。

---

## 4. stg 表设计（新建）

**stg 表**：`stg_yuqing_voc`（需新建）

```sql
CREATE TABLE stg_yuqing_voc (
    yuqing_id       text PRIMARY KEY,           -- 舆情ID，业务主键
    source_url      text,                       -- 舆情链接
    yuqing_category text,                       -- 舆情分类
    title           text,                       -- 标题
    content_summary text,                       -- 内容概要（AI摘要）
    product_category text,                     -- 产品分类
    issue_category  text,                       -- 问题类别
    content_type    text,                       -- 内容类型
    relevance       text,                       -- 相关性
    views_count     int,                        -- 浏览量
    engagement_count int,                       -- 转赞评数量
    sentiment_manual text,                      -- 情感描述（人工）
    priority_level  text,                       -- 舆情等级 P1/P2/P3
    source_platform text,                       -- 来源平台（Reddit/YouTube等）
    country_code    text,                       -- 国家
    author_name     text,                       -- 作者
    follower_count  bigint,                     -- 粉丝数
    review_date     date,                       -- 发布时间（date 部分）
    published_at    timestamptz,                -- 完整发布时间
    handle_status   text,                       -- 处理状态
    source_file     text,                       -- 文件名
    ingested_at     timestamptz DEFAULT now()
);
```

---

## 5. stg → fact_voc_raw 字段映射

**VOC 文本策略**：
- 优先用 `title`（如果有意义且 > 10 字符）
- 合并 `title + '\n' + content_summary`

| fact_voc_raw 字段 | 来源 | 值 |
|---|---|---|
| `source_id` | 常量 | `27` |
| `source_name` | 常量 | `'yuqing'` |
| `voc_text` | COALESCE(title,'') + '\n' + COALESCE(content_summary,'') | |
| `language_code` | 自动检测或按来源 | 多语言，用 langdetect |
| `review_date` | stg.review_date | |
| `author_masked` | stg.author_name | |
| `source_type` | 按 content_type 映射 | Forum Post→social_post, Video Comment→social, Blog Post→social_post |
| `data_source` | stg.source_platform | 如 Reddit/YouTube |
| `source_payload` | JSON | `{yuqing_id, priority_level, sentiment_manual, product_category, issue_category, source_url, relevance}` |

---

## 6. 数据质量过滤规则

1. `title IS NULL AND content_summary IS NULL` → 跳过
2. `相关性 = '未提及'` → 考虑跳过（与品牌无关），或保留但标记
3. `review_date IS NULL` → 跳过
4. `舆情ID IS NULL` → 跳过

**语言过滤**：舆情数据可能含中/英/法/德多语言内容，全部保留，通过 language_code 区分。

---

## 7. 来源平台 → source_payload 中的 data_source 映射

```python
YUQING_SOURCE_MAP = {
    'Reddit': 'reddit.com',
    'YouTube': 'youtube.com',
    'Facebook': 'facebook.com',
    'Twitter': 'x.com',
    'TikTok': 'tiktok.com',
    'Instagram': 'instagram.com',
    '博客': 'blog',
    '新闻': 'news',
    '论坛': 'forum',
}
```

---

## 8. 入库步骤（全量）

```
步骤 1：读取 舆情数据_20260807200144569.xlsx（4,132 行）
步骤 2：解析 发布时间（格式 YYYY-MM-DD HH:MM:SS）
步骤 3：拼接 voc_text = title + '\n' + content_summary
步骤 4：INSERT INTO stg_yuqing_voc ... ON CONFLICT (yuqing_id) DO NOTHING
步骤 5：INSERT INTO fact_voc_raw (source_id=27, ...)
        ON CONFLICT DO NOTHING
步骤 6：验证
  SELECT count(*) FROM fact_voc_raw WHERE source_id=27;
  -- 预期：~4,100+ 条（扣除空文本行）
```

---

## 9. Ground Truth 利用

舆情工单的 `问题类别` + `舆情等级` + `情感描述` 可直接导入 `voc_golden` 表：

```sql
-- 高优先级舆情（P1）作为 Ground Truth
INSERT INTO voc_golden (voc_id, manual_label, confidence)
SELECT f.voc_id, s.issue_category, 0.9
FROM fact_voc_raw f
JOIN stg_yuqing_voc s ON f.data_source = s.source_url
WHERE s.priority_level = 'P1'
  AND s.issue_category IS NOT NULL;
```

---

## 10. 增量更新 SOP（月度）

```
触发条件：舆情平台月度导出，文件命名：舆情数据_{YYYYMMDD}{随机ID}.xlsx
步骤：
1. 新文件放入 yuqinggongdan/ 目录
2. ON CONFLICT (yuqing_id) DO NOTHING 自动去重
3. 验证新增行数
```
