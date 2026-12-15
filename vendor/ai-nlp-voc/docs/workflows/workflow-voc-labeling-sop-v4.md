---
name: voc-labeling-workflow-sop-v4
description: VOC 自动打标全链路 SOP v4。基于 dim_tag_v6.4_final.csv 字典，输出 voc_tags + dominant_sentiment + nps_voc_overall_sentiment 三个核心字段。涵盖字典版本管理、打标节点规范、质量门禁、回滚规程。当执行新一轮全量打标、字典迭代、排查打标质量问题时使用。
doc_type: sop
module: labeling
status: superseded
created: 2026-08-10
updated: 2026-08-12
dict_version: v6.4
owner: self
superseded_by: docs/architecture/architecture-voc-product-capability-map-vnext.md
---

# VOC 自动打标全链路 SOP v4

> **已于 2026-08-12 失效**：本文绑定 v6.4，并包含 Trigger 100%、直接写库和旧 checkpoint 等不再成立的假设。不得按正文启动全量任务；v6.5.1 候选必须通过统一 manifest、逐来源 dry-run、版本化 checkpoint 和独立授权门。

> **权威字典**：`system_data/main_dim/output/dictionaries/dim_tag_v6.4_final.csv`（2346标签，34列）
> **情感极性字典**：`system_data/main_dim/output/dictionaries/dim_voc_sentiment_v1.csv`（5档）
> **核心脚本**：`system_data/main_dim/etl/11_full_labeling_pipeline.py`
> **API 配置**：`~/.paper2skills/llm_keys.json`

---

## 一、总体闭环架构

```
┌──────────────────────────────────────────────────────────────────┐
│ 输入层                                                            │
│  voc_labeled（624万行，voc_tags=[], nps_voc_overall_sentiment=NULL）│
└────────────────────┬─────────────────────────────────────────────┘
                     ↓
┌──────────────────────────────────────────────────────────────────┐
│ Node 1: 字典准备（v6.4）                                          │
│  · tag_status=active/low_freq → 进入prompt                        │
│  · tag_status=inactive/internal → 排除出prompt                    │
│  · 活跃标签 trigger 100% 覆盖（门禁验证）                          │
└────────────────────┬─────────────────────────────────────────────┘
                     ↓
┌──────────────────────────────────────────────────────────────────┐
│ Node 2: LLM 打标（11_full_labeling_pipeline.py）                  │
│  一次调用同时输出3个字段：                                         │
│  · voc_tags:                 [tag_id列表]（最多5个）              │
│  · dominant_sentiment:       正向/负向/中性                        │
│  · intent_type:              投诉/故障/口碑推荐/...                │
│  · nps_voc_overall_sentiment: 强烈推荐/喜欢/一般/不喜欢/强烈不推荐  │
└────────────────────┬─────────────────────────────────────────────┘
                     ↓
┌──────────────────────────────────────────────────────────────────┐
│ Node 3: 结果写入（voc_labeled）                                   │
│  · ON CONFLICT (voc_id) DO UPDATE（幂等）                         │
│  · checkpoint 断点续跑（.labeling_ckpt.json）                     │
└────────────────────┬─────────────────────────────────────────────┘
                     ↓
┌──────────────────────────────────────────────────────────────────┐
│ Node 4: 质量门禁（09_pipeline_qa.py）                             │
│  · 覆盖率 ≥ 85%                                                   │
│  · tag_id 合法率 = 100%                                            │
│  · nps_voc_overall_sentiment 5档枚举合法率 = 100%                  │
│  · 平均标签数 1.5~4.0                                              │
└────────────────────┬─────────────────────────────────────────────┘
                     ↓
┌──────────────────────────────────────────────────────────────────┐
│ Node 5: 质量评分（20_quality_scoring.py）                         │
│  · 11个平台 stg 表更新 quality_score/quality_grade               │
│  · 回填 voc_labeled.quality_tier                                  │
└──────────────────────────────────────────────────────────────────┘
```

---

## 二、字典版本规范（v6.4 变更清单）

### v6.4 vs v6.3 差异

| 变更 | 内容 | 影响 |
|---|---|---|
| 新增 `tag_status` 列 | active/inactive/low_freq/internal | prompt 排除 1581 个无效标签，减少噪音 |
| 新增 `sentiment_intensity` 列 | 5档情感强度（strong_promoter→strong_detractor）| 规则聚合 nps_voc_overall_sentiment 的输入 |
| 补全 93 个高频标签 trigger | trigger_must_have/not_have/floor/neg_example | 打标精度提升，边界更清晰 |
| L0-GEN-175/199 改为 internal | 「未知」「尚未明确问题」排出 prompt | 消除 7.3万+2万 次噪音命中 |

### prompt 中实际包含的标签数

```
tag_status=active   → 539 个（核心）
tag_status=low_freq → 226 个（备用，LLM 可选）
tag_status=internal → 不进prompt（仅内部使用）
tag_status=inactive → 不进prompt（零频，保留字典不删）

prompt 实际标签数: 765 个（active + low_freq）
分层截取规则（token 预算 ~1000 个标签）:
  L0-通用 全量（约 403 个）
  L1-品线专属 全量（约 160 个）
  L2-品类专属 前 200 个（按 tag_id 排序）
  L2-SPU专属 剩余配额（约 237 个）
```

### 字典路径规范

| 文件 | 路径 | 用途 |
|---|---|---|
| **当前权威字典** | `system_data/main_dim/output/dictionaries/dim_tag_v6.4_final.csv` | 打标、QA、规则聚合 |
| 情感极性字典 | `system_data/main_dim/output/dictionaries/dim_voc_sentiment_v1.csv` | nps 规则兜底 |
| v6.3历史版本 | `dim_tag_v6.3_final_v2.csv` | 对比参考 |

---

## 三、打标输入/输出字段完整规范

### 3.1 LLM 输入（每条 VOC）

| 字段 | 来源 | 说明 |
|---|---|---|
| `voc_id` | `voc_labeled.voc_id` | 主键，用于写回 |
| `voc_text` | `voc_labeled.voc_text` | 评论正文（去除 length<10 的条目）|
| `source_name` | `voc_labeled.source_name` | 平台来源，写入 prompt 上下文 |
| `tag_list` | 从 v6.4 字典构建 | active+low_freq 标签，分层截取最多1000个 |

### 3.2 LLM 输出（每条 VOC）

| 字段 | 类型 | 说明 | 校验规则 |
|---|---|---|---|
| `tags` | list[str] | tag_id 列表，0-5个 | 必须全部在 tag_dict_cache 中 |
| `sentiment` | str | 正向/负向/中性 | 3档枚举 |
| `intent` | str | 投诉/故障/产品咨询/改进建议/口碑推荐/竞品对比/售后跟进/物流查询 | 8档枚举 |
| `nps_overall` | str | 强烈推荐/喜欢/一般/不喜欢/强烈不推荐 | 5档枚举，非法值置空 |

### 3.3 写入 voc_labeled 的字段

| 字段 | 写入值 | 说明 |
|---|---|---|
| `voc_tags` | `json.dumps(tag_ids)` | JSONB 数组 |
| `dominant_sentiment` | `sentiment` | 3档 |
| `intent_type` | `intent` | 8档 |
| `nps_voc_overall_sentiment` | `nps_overall` or NULL | 5档，空串写 NULL |
| `snapshot_id` | `v6.4-{YYYYMMDD-HHMMSS}` | 版本追踪 |
| `labeled_at` | `NOW()` | 打标时间 |

### 3.4 nps_voc_overall_sentiment 5档定义

| 档位 | 值 | 核心触发信号 |
|---|---|---|
| 5 | 强烈推荐 | highly recommend / absolutely love / best purchase / must have / life saver |
| 4 | 喜欢 | works well / happy with / satisfied / really like / solid |
| 3 | 一般 | **排除法**：不满足其他四档任何条件 |
| 2 | 不喜欢 | disappointed / has issues / not great / not what I expected |
| 1 | 强烈不推荐 | waste of money / do not buy / returned / hated / horrible / trash |

---

## 四、打标参数配置

### 4.1 API 配置（`~/.paper2skills/llm_keys.json`）

| 参数 | 值 | 说明 |
|---|---|---|
| 主力模型 | `deepseek-v4-flash` | 推理模型，thinking 自动开启 |
| max_tokens | **16000** | reasoning ~4000 + output ~500，必须留足 |
| temperature | 0.2 | DeepSeek；Kimi 推理模型用 1 |
| Fallback 链路 | DeepSeek → Kimi kimi-k3 → DeepSeek-pro | 三级保障 |
| Kimi temperature | 1（推理模型）/ 0.2（非推理）| kimi-k3/k2.5/thinking 用 1 |

### 4.2 运行参数

```bash
# 推荐参数
python system_data/main_dim/etl/11_full_labeling_pipeline.py \
    --limit 6500000 \    # 覆盖全量（624万+新增）
    --chunk 50           # 每批50条（保证 token 不超限）

# 测试参数（跑前先测）
python system_data/main_dim/etl/11_full_labeling_pipeline.py \
    --limit 500 \
    --chunk 10
```

### 4.3 Checkpoint 机制

```
文件路径: system_data/main_dim/output/.labeling_ckpt.json
内容:     已完成的 voc_id 集合
作用:     中断后自动跳过已打标记录
重置方法: 删除 .labeling_ckpt.json（慎用，会重打所有）
注意:     checkpoint 中的 voc_id 来自旧打标批次，
          全量重打前应先删除 checkpoint
```

---

## 五、全量重打标前置条件（Node 0）

在执行 `11_full_labeling_pipeline.py --limit 6500000` 之前，必须满足：

### 5.1 字典门禁

```bash
python3 -c "
import csv
from collections import Counter

f = 'system_data/main_dim/output/dictionaries/dim_tag_v6.4_final.csv'
with open(f, encoding='utf-8-sig') as fh:
    rows = list(csv.DictReader(fh))

active = [r for r in rows if r['tag_status'] in ('active','low_freq')]
no_trigger = [r for r in active if not r.get('trigger_must_have','').strip()]

assert len(no_trigger) == 0, f'活跃标签存在无trigger: {len(no_trigger)} 个'
print(f'✅ 活跃标签 {len(active)} 个，trigger 100% 覆盖')
print(f'✅ inactive {sum(1 for r in rows if r[\"tag_status\"]==\"inactive\")} 个（排除出prompt）')
"
```

### 5.2 DB 门禁

```bash
docker exec ai_video_pg psql -U voc_bi -d voc_bi -c "
-- 验证新列存在
SELECT column_name FROM information_schema.columns
WHERE table_name='voc_labeled' AND column_name='nps_voc_overall_sentiment';
-- 查待打标量
SELECT COUNT(*) as to_label FROM voc_labeled WHERE voc_tags = '[]';
"
```

### 5.3 Checkpoint 清理

```bash
# 确认需要全量重打（而非续打）后执行
rm system_data/main_dim/output/.labeling_ckpt.json
echo "checkpoint 已清除，将从头全量打标"
```

### 5.4 API 连通性测试

```bash
source .venv/bin/activate
python3 -c "
import asyncio, json
from pathlib import Path
from openai import AsyncOpenAI

keys = json.loads((Path.home()/'.paper2skills/llm_keys.json').read_text())
ds = keys['deepseek']
client = AsyncOpenAI(api_key=ds['api_key'], base_url=ds['base_url'], timeout=15)

async def test():
    resp = await client.chat.completions.create(
        model=ds['default_model'],
        messages=[{'role':'user','content':'Reply: OK'}],
        max_tokens=100,
    )
    print(f'DeepSeek: ✅ {resp.model} finish={resp.choices[0].finish_reason}')
asyncio.run(test())
"
```

---

## 六、质量门禁（Node 4）

打标完成后运行，任一不过 → 停止，不进入下一 Node。

### 6.1 基础统计门禁

```sql
-- 覆盖率门禁（>= 85%）
SELECT
    COUNT(*) as total,
    COUNT(*) FILTER (WHERE voc_tags != '[]') as tagged,
    ROUND(COUNT(*) FILTER (WHERE voc_tags != '[]') * 100.0 / COUNT(*), 1) as coverage_pct
FROM voc_labeled;
-- 期望: coverage_pct >= 85.0

-- nps 枚举合法率（= 100%）
SELECT nps_voc_overall_sentiment, COUNT(*)
FROM voc_labeled
WHERE nps_voc_overall_sentiment IS NOT NULL
GROUP BY nps_voc_overall_sentiment;
-- 期望: 只出现 5 个合法值
```

### 6.2 标签合法性门禁

```python
# 检查是否有非字典 tag_id
import csv, json, psycopg2
valid_ids = {r['tag_id'] for r in csv.DictReader(
    open('system_data/main_dim/output/dictionaries/dim_tag_v6.4_final.csv', encoding='utf-8-sig')
)}
conn = psycopg2.connect(...)
cur  = conn.cursor()
cur.execute("SELECT jsonb_array_elements_text(voc_tags) as tag_id FROM voc_labeled WHERE voc_tags != '[]'")
invalid = {r[0] for r in cur.fetchall()} - valid_ids
assert len(invalid) == 0, f'非法 tag_id: {invalid}'
```

### 6.3 nps 分布合理性门禁

```sql
SELECT nps_voc_overall_sentiment,
       COUNT(*) as cnt,
       ROUND(COUNT(*)*100.0/SUM(COUNT(*)) OVER(), 1) as pct
FROM voc_labeled
WHERE nps_voc_overall_sentiment IS NOT NULL
GROUP BY nps_voc_overall_sentiment
ORDER BY cnt DESC;
```

期望分布参考（宽松阈值，用于预警）：

| 档位 | 期望占比 | 预警阈值 |
|---|---|---|
| 强烈推荐 | 20~40% | <10% 或 >60% 时预警 |
| 喜欢 | 5~20% | <2% 时预警 |
| 一般 | 10~40% | >50% 时检查空标签覆盖率 |
| 不喜欢 | 10~25% | <5% 时预警 |
| 强烈不推荐 | 3~10% | <1% 时预警 |

---

## 七、已知问题与处置规则

### 7.1 「一般」占比偏高

**根因**：`voc_tags=[]` 的 VOC 被规则兜底为「一般」。

**处置**：
- 触发全量打标（Node 2）后，LLM 直接输出 `nps_overall`，不依赖规则聚合
- 打标后「一般」占比应显著下降（预期 < 30%）

**过渡期（打标前）**：
```python
# 空标签 VOC 的临时兜底规则（按 Rating）
def temp_nps_for_empty_tags(rating):
    if not rating: return '一般'
    r = round(float(rating))
    return {5:'强烈推荐', 4:'喜欢', 3:'一般', 2:'不喜欢', 1:'强烈不推荐'}.get(r, '一般')
```

### 7.2 DeepSeek 输出截断（finish_reason=length）

**根因**：reasoning token 占满 max_tokens。

**处置**：
- 确保 max_tokens=16000（当前已设置）
- 每批 chunk ≤ 50 条（过多导致输出过长）
- 监控 `finish_reason`，截断批次自动降到 chunk=20 重试

### 7.3 Kimi 余额不足

**处置**：
- 充值后自动恢复（配置已更新）
- Fallback 链路：DeepSeek-pro 接管
- 当前状态：kimi-k3 ✅ 可用

---

## 八、回滚规程

### 8.1 打标结果回滚（snapshot_id 粒度）

```sql
-- 查看当前批次
SELECT snapshot_id, COUNT(*) FROM voc_labeled
WHERE snapshot_id LIKE 'v6.4-%'
GROUP BY snapshot_id ORDER BY snapshot_id DESC;

-- 回滚指定 snapshot（慎用）
UPDATE voc_labeled
SET voc_tags = '[]',
    dominant_sentiment = NULL,
    intent_type = NULL,
    nps_voc_overall_sentiment = NULL,
    snapshot_id = NULL,
    labeled_at = NULL
WHERE snapshot_id = 'v6.4-20260810-XXXXXX';
```

### 8.2 字典回滚

```bash
# 恢复 v6.3 字典
cp system_data/main_dim/output/dictionaries/dim_tag_v6.3_final_v2.csv \
   system_data/main_dim/output/dictionaries/dim_tag_v6.4_final.csv

# 注意：回滚字典不影响已写入的 voc_tags，只影响下次打标
```

---

## 九、执行顺序速查

```bash
# 全量打标前置检查
cd /Users/REDACTED/project/ai_nlp_voc && source .venv/bin/activate

# Step 0: 字典门禁
python3 -c "..."  # 见 §5.1

# Step 1: DB 门禁
docker exec ai_video_pg psql -U voc_bi -d voc_bi -c "..."  # 见 §5.2

# Step 2: 清除 checkpoint（全量重打时）
rm system_data/main_dim/output/.labeling_ckpt.json

# Step 3: API 连通性测试
python3 -c "..."  # 见 §5.4

# Step 4: 小批量测试（先跑100条验证）
python system_data/main_dim/etl/11_full_labeling_pipeline.py --limit 100 --chunk 10

# Step 5: 验证测试结果
docker exec ai_video_pg psql -U voc_bi -d voc_bi -c "
    SELECT nps_voc_overall_sentiment, COUNT(*) FROM voc_labeled
    WHERE snapshot_id IS NOT NULL GROUP BY 1;"

# Step 6: 全量打标（授权后执行）
# nohup python system_data/main_dim/etl/11_full_labeling_pipeline.py \
#     --limit 6500000 --chunk 50 > /tmp/labeling.log 2>&1 &

# Step 7: 质量门禁
python system_data/main_dim/etl/09_pipeline_qa.py

# Step 8: 质量评分
python system_data/main_dim/etl/20_quality_scoring.py
```

---

## 十、文档关联

| 文档 | 路径 | 关系 |
|---|---|---|
| 情感极性字典设计 | `docs/product/feature-nps-voc-overall-sentiment-design.md` | nps 字段设计原理 |
| API 打标 SOP | `docs/superpowers/plans/.../VOC-API-DEV-TEST-DEPLOY-SOP.md` | 公网 REST API 发布流程 |
| 打标管道 v3 | `docs/workflows/workflow-voc-labeling-pipeline-v3.md` | 技术实现细节 |
| 字典 v6.4 | `system_data/main_dim/output/dictionaries/dim_tag_v6.4_final.csv` | 当前权威字典 |
| 情感极性字典 | `system_data/main_dim/output/dictionaries/dim_voc_sentiment_v1.csv` | 5档情感规则 |
| Business Migration 009 | `sql/migrations/009_add_nps_voc_overall_sentiment.sql` | 与 API1 control-plane 迁移隔离；独立授权后执行 |
| 规则聚合函数 | `src/voc_nps_service/core/sentiment.py` | tracked 兜底规则实现 |
| 全量 provider 状态机 | `src/voc_labeling_service/worker/full_labeling_provider.py` | mock 可测；闭集去重、最多 5 标签、prompt 前 PII mask |
| 单元测试 | `tests/test_compute_nps_overall_sentiment.py` | 16/16 通过 |
