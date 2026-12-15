# 明确禁止（NEVER）

> 从原 `CLAUDE.md` 迁出。这些是已付代价学到的，不是猜测。



- ❌ 重写 Phase 4 规则层（[phase4_unified_labeler.py](research/02-脚本工具/01-标签进化/phase4_unified_labeler.py)）：免费打底，无收益
- ❌ **在生产打标链路上**替换 DeepSeek 主引擎：cache hit 98% 让成本几乎为零
  （注意范围：此条约束 **VOC 打标服务**。新增的 Agent 产品是独立系统，
   可以用合规海外模型通道——但不代表可以顺手改打标服务的 provider。
   两者边界见 `docs/architecture/mas-coding-roles-and-boundaries.md`）
- ❌ 修改 system prompt 不做 cache 影响评估：会一次性 miss
- ❌ 删除 `phase6_d9_filtered.jsonl`：Phase 7 ETL 主源，下游 Superset 全依赖
- ❌ 删除 `phase5_intermediate_merged.jsonl`：6 个脚本默认输入 + symlink 目标
- ❌ 删除 `dim_tag.atomic_indicator_id`：腾讯云生产 L3 视图依赖
- ❌ 用 inline `style` 给 Mermaid 节点着色：违反 Lute 全局规范，必须 `classDef`
- ❌ 改 `phase5_unified_labeler.label_single_record` 签名：会破坏 Phase 4 兼容契约
- ❌ 修改 Superset chart params 不同步 `query_context`：会导致 dashboard 报错
- ❌ 在 Superset 6.1.x 中继续套用 4.1.1 的 pie/table 参数口径
