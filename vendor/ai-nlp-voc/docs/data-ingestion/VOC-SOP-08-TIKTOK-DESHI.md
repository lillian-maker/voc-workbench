---
name: voc-sop-tiktok-deshi
description: TikTok 得时平台采集的品牌视频评论 VOC 入库 SOP。source_id=21，xlsx 格式，11,499 条待入库。
doc_type: ingestion-sop
platform: tiktok-deshi
source_id: 21
status: pending-execution
priority: P1
created: 2026-08-09
---

# SOP-08 TikTok 得时数据入库说明书

---

## 1. 平台角色定位

- **数据来源**：得时数据平台（第三方 TikTok 数据服务商）采集的 Momcozy 品牌相关 TikTok 视频评论
- **业务价值**：TikTok Z世代消费者的真实评论，是母婴品牌 TikTok 营销效果反馈的核心来源
- **AIPL 位置**：I（兴趣层）+ L1（部分购后评论）
- **当前缺口**：11,499 条，完全未入库
- **时间范围**：2024-03-12 ~ 2024-03-21（首批）

---

## 2. 数据存储位置

```
system_data/voc_data/add_voc_data/得时数据/
├── data/
│   └── momcozy_recent_operational_data_comment1002.xlsx   ← 1,001 行
├── Product/
│   ├── momcozy_recent_operational_data_comment1001.xlsx   ← 1,000 行
│   └── momcozy_recent_operational_data_comment05071256.xlsx ← 1,255 行
├── Product1/
│   ├── momcozy_recent_operational_data_comment0425927.xlsx  ← 926 行
│   └── momcozy_recent_operational_data_comment0507394.xlsx  ← 393 行
├── Product2/
│   ├── momcozy_recent_operational_data_comment04250395.xlsx ← 394 行
│   └── momcozy_recent_operational_data_comment0507749.xlsx  ← 748 行（估）
├── Product3/
│   ├── momcozy_recent_operational_data_comment04251000.xlsx ← 999 行
│   └── momcozy_recent_operational_data_comment0507995.xlsx  ← 994 行
├── Product4/
│   ├── momcozy_recent_operational_data_comment04251038.xlsx ← 1,037 行
│   └── momcozy_recent_operational_data_comment05071033.xlsx ← 1,032 行
├── Product5/
│   ├── momcozy_recent_operational_data_comment04251074.xlsx ← 1,073 行
│   └── momcozy_recent_operational_data_comment05071080.xlsx ← 1,079 行
└── RND/
    └── momcozy_recent_operational_data_comment569.xlsx      ← 568 行

总计：14 个文件，~11,499 行
```

---

## 3. 原始字段

所有 xlsx 文件结构完全一致（6列）：

| xlsx 字段 | 说明 |
|---|---|
| `平台` | 平台名称（值全为 `tiktok`）|
| `账号uid` | 被评论的 TikTok 账号（品牌账号）|
| `视频链接` | 视频 URL，格式：`https://www.tiktok.com/@{uid}/video/{video_id}` |
| `评论内容` | **VOC 核心字段**：用户评论文本 |
| `评论账号` | 评论者 TikTok ID |
| `评论账号昵称` | 评论者昵称 |
| `评论点赞量` | 该评论获得的点赞数 |
| `评论时间` | 评论发布时间（格式：YYYY-MM-DD HH:MM:SS）|

---

## 4. 主键设计

**问题**：得时数据没有评论原生 ID（TikTok 评论 ID），无法直接使用平台唯一 ID。

**主键策略**：
```python
business_key = md5(video_url + '|' + 评论账号 + '|' + str(评论时间))
```

或更健壮的方案：
```python
# 从视频链接提取 video_id
video_id = video_url.split('/video/')[-1].split('?')[0]
# 业务主键 = video_id + 评论账号 + 评论时间
business_key = f"{video_id}|{评论账号}|{str(评论时间)}"
doc_id = 'deshi_' + hashlib.md5(business_key.encode()).hexdigest()[:16]
```

---

## 5. stg 表设计（新建）

**stg 表**：`stg_tiktok_deshi_voc`（需新建）

```sql
CREATE TABLE stg_tiktok_deshi_voc (
    doc_id          text PRIMARY KEY,           -- 计算主键（见上方规则）
    video_id        text NOT NULL,              -- 从视频链接提取
    video_url       text NOT NULL,              -- 完整视频链接
    brand_account   text,                       -- 被评论的品牌账号（账号uid）
    voc_text        text NOT NULL,              -- 评论内容
    author_id       text,                       -- 评论账号
    author_name     text,                       -- 评论账号昵称
    likes_count     int,                        -- 评论点赞量
    review_date     date NOT NULL,              -- 评论时间（只保留日期部分）
    published_at    timestamptz,                -- 完整评论时间
    source_folder   text,                       -- 文件夹名（Product/Product1/RND 等）
    source_file     text,                       -- 文件名
    ingested_at     timestamptz DEFAULT now()
);
```

---

## 6. stg → fact_voc_raw 字段映射

| fact_voc_raw 字段 | 来源 | 值 |
|---|---|---|
| `source_id` | 常量 | `21` |
| `source_name` | 常量 | `'tiktok_deshi'` |
| `source_file` | stg.source_file | |
| `voc_text` | stg.voc_text | 评论内容 |
| `language_code` | 自动检测 | 英文评论用 `'en'`，中文用 `'zh'`（通过 langdetect）|
| `review_date` | stg.review_date | |
| `author_masked` | stg.author_name | 昵称（非真实姓名）|
| `source_type` | 常量 | `'social'` |
| `data_source` | 常量 | `'tiktok.com'` |
| `source_payload` | JSON | `{video_id, brand_account, likes_count, author_id}` |

---

## 7. 数据质量过滤规则

1. `评论内容 IS NULL OR TRIM(评论内容) = ''` → 跳过
2. `LENGTH(TRIM(评论内容)) < 3` → 跳过（单词/表情）
3. `评论时间 IS NULL` → 跳过
4. `视频链接` 无法提取 video_id → 跳过或记录异常

**语言识别**：得时数据可能含少量中文评论（中国用户在 TikTok 上的英文品牌视频下留言），保留中文评论（不过滤），用 `language_code='zh'` 标记。

---

## 8. 入库步骤（全量）

```
步骤 1：扫描所有 14 个 xlsx 文件
步骤 2：对每行：
  a. 提取 video_id（从视频链接）
  b. 计算 doc_id = 'deshi_' + md5(video_id + '|' + 评论账号 + '|' + str(评论时间))[:16]
  c. 过滤空评论
步骤 3：INSERT INTO stg_tiktok_deshi_voc ... ON CONFLICT (doc_id) DO NOTHING
步骤 4：INSERT INTO fact_voc_raw (source_id=21, ...) 
        SELECT ... FROM stg_tiktok_deshi_voc
        ON CONFLICT DO NOTHING
步骤 5：验证
  SELECT count(*) FROM fact_voc_raw WHERE source_id=21;
  -- 预期：~11,000+ 条
```

---

## 9. 增量更新 SOP（按需）

```
触发条件：品牌方从得时平台导出新批次数据，放入 add_voc_data/得时数据/

步骤：
1. 新文件放入对应目录（Product6/ 或新建 Product{N}/）
2. 计算 doc_id，ON CONFLICT DO NOTHING 防重
3. 验证新增行数 > 0
```

---

## 10. 关键注意事项

1. **无原生评论 ID**：得时数据不提供 TikTok 评论 ID，必须用组合哈希作为代理主键
2. **与 TikHub TikTok（source_id=22）的关系**：source_id=22 是 TikHub API 直采（包含视频描述+搜索评论），source_id=21 是得时平台品牌视频评论（2024年数据）。两者时间范围不同，内容互补
3. **语言多样性**：虽然是 TikTok，但评论主要是英文（品牌定位美国市场），少量含中文
4. **品牌账号信息**：`账号uid` 字段记录了被评论的 Momcozy 账号，用于区分不同账号（官方主账号、产品线子账号等）
