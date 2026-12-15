---
title: 标签字典字段完整性指南
description: 如何确保新增标签的所有字段完整
version: 1.0
created: 2026-08-20
---

# 标签字典字段完整性指南

## 📋 规范要求

**所有新增标签必须满足**：
1. 所有 34 个字段不为 NULL
2. 33 个字段不为空（`trigger_must_not_have` 可为空字符串）
3. 枚举字段取值在合法范围内
4. `sentiment` 和 `proxy_nps_role` 保持一致
5. 必须字段存在且有值

---

## 🛠️ 推荐工具

### 1. 使用 V2 脚本（推荐）

**脚本**：`scripts/apply_llm_draft_tags_from_review_v2.py`

**特点**：
- ✅ 自动四阶段字段补全
- ✅ 内置字段完整性验证
- ✅ 干运行模式预览

**使用方式**：
```bash
# 预览（推荐先运行）
python scripts/apply_llm_draft_tags_from_review_v2.py

# 应用
python scripts/apply_llm_draft_tags_from_review_v2.py --apply
```

### 2. 使用独立补全脚本

**脚本**：`scripts/backfill_dim_tag_empty_fields.py`

**适用场景**：已有字典需要补全空值

**使用方式**：
```bash
# 分阶段补全
python scripts/backfill_dim_tag_empty_fields.py --phase p0 --dry-run
python scripts/backfill_dim_tag_empty_fields.py --phase p0 --apply

# 或一次性补全所有
python scripts/backfill_dim_tag_empty_fields.py --phase all --apply
```

---

## 🔍 验证方法

### 本地验证

```bash
# 运行字段完整性测试
PYTHONPATH=.:src .venv/bin/pytest tests/test_dim_tag_field_completeness.py -v
```

**测试覆盖**：
- ✅ 无 NULL 值
- ✅ 无空值（特殊字段除外）
- ✅ 必须字段存在
- ✅ 枚举字段合法
- ✅ 逻辑一致性

### CI 自动验证

CI 会自动运行上述测试，如果失败会阻止合并。

---

## 📝 字段补全规则

### P0：确定性映射

| 字段 | 映射规则 | 示例 |
|---|---|---|
| `dept_owner` | `theme` → 部门 | 产品体验 → 产品部 |
| `aipl_node` | `theme` → AIPL | 产品体验 → Purchase |
| `proxy_nps_role` | `sentiment` → NPS | positive → promoter |
| `sentiment_intensity` | 关键词 → 强度 | "很好" → high |
| `risk_level` | 关键词 → 风险 | "质量" → high |
| `default_priority` | `sentiment` + `risk_level` | negative + high → P0 |

### P1：元数据映射

| 字段 | 映射规则 | 示例 |
|---|---|---|
| `product_line` | `spu_id` 查询 | SPU000123 → 母婴产品 |
| `voc_category` | `theme` + `name_cn` | 产品体验 + 质量 → 产品质量 |
| `problem_type` | `theme` → 问题类型 | 产品体验 → 质量问题 |
| `intent_type` | `sentiment` → 意图 | negative → 抱怨 |
| `sat_indicator_code` | `theme` + hash | PROD_1234 |
| `sat_indicator_name` | `name_cn` 派生 | 包装破损 → 包装完整度 |
| `diagnosis_topic` | `theme` + "诊断" | 产品体验诊断 |
| `keywords_en` | `trigger_must_have` 翻译 | 包装\|破损 → packaging,damage |
| `name_en` | `name_cn` 翻译 | 包装破损 → packaging_damage |
| `consumer_phrases` | `trigger_must_have` 提取 | ["包装烂了", "箱子坏了"] |

### P2：模板生成

| 字段 | 生成方法 | 示例 |
|---|---|---|
| `definition` | 模板："当用户提到[触发词]时使用" | 当用户提到包装破损时使用 |
| `consumer_card` | 模板："关于[name_cn]的反馈" | 关于包装破损的反馈 |
| `business_impact` | 模板：影响{dept}的{指标}，优先级{P} | 影响产品部的包装完整度，优先级P1 |
| `story_lines` | JSON 模板 | ["用户反馈", "收到工单", "待处理"] |
| `strategy_package` | JSON 模板 | {"name": "优化策略", "desc": "改进措施"} |
| `biz_action` | JSON 模板 | ["通知产品部", "创建工单"] |
| `trigger_must_have` | `name_cn` 提取关键词 | 包装\|破损\|损坏 |
| `trigger_negative_example` | 模板："不是[name_cn]" | 不是包装破损 |

### P3：兜底策略

| 字段 | 处理方式 |
|---|---|
| `trigger_must_not_have` | 空字符串（允许为空） |

---

## ⚠️ 常见错误

### 错误 1：忘记补全新增标签

**症状**：CI 测试失败，报告字段为空

**原因**：使用了旧版 `apply_llm_draft_tags_from_review.py`

**解决**：改用 `apply_llm_draft_tags_from_review_v2.py`

### 错误 2：枚举字段取值非法

**症状**：CI 测试失败，报告枚举值非法

**原因**：手动填写了不在枚举范围内的值

**解决**：参考枚举表，使用合法值：
- `sentiment`: positive, negative, neutral, 正向, 负向, 中性
- `tag_status`: active, low_freq, inactive, internal
- `tag_scope`: L0-通用, L1-品线专属, L2-品类专属, L2-SPU专属
- `proxy_nps_role`: promoter, detractor, passive, neutral

### 错误 3：sentiment 和 proxy_nps_role 不一致

**症状**：CI 测试失败，报告一致性检查失败

**原因**：手动修改了字段但没有同步更新

**解决**：
- `positive/正向` 必须 → `promoter`
- `negative/负向` 必须 → `detractor`
- `neutral/中性` 允许任何值（业务定义）

---

## 🔧 故障排查

### 检查字段完整性

```bash
python scripts/analyze_dim_tag_field_completeness_v2.py
```

### 质量抽样

```bash
python scripts/sample_backfilled_quality.py
```

### 修复特定字段

> ⚠️ **原有两个修复脚本已于 2026-09-30 归档**，不再位于 `scripts/`：
> `fix_proxy_nps_role_inconsistency.py` 与 `fix_trigger_must_not_have.py`。
>
> 原因（实测）：两者均无 `argparse`、无备份、无 `--dry-run`，**任何调用都会立即就地重写**
> `system_data/dim_registry/current/dim_tag_v6.7_final.csv`（当前注册表字典）。
> 归档而非加守卫，是因为加参数会改变本文记录的命令。
>
> 归档位置：`archive/scripts/retired-unguarded-mutators-20260930/`（含 MANIFEST 与摘要）。
> 如确需再次使用，请先自行备份，或先为该脚本补上 `--dry-run` / `--apply` 守卫。
>
> 仍可用且有守卫的方式：`backfill_dim_tag_empty_fields.py`（`--dry-run` 预览、`--apply` 写入、自动备份）。

---

## 📚 相关文档

- [字段定义与补全方案](../drafts/dim-tag-field-definition-and-backfill-plan.md)
- [字段补全完成报告](../tmp/dim-tag-backfill-completion-report-20260820.md)
- [CI 测试说明](../tests/test_dim_tag_field_completeness.py)

---

**更新时间**：2026-08-20  
**维护者**：Data Team
