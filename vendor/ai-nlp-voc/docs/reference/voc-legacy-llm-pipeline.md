# Phase 5-7 LLM 引擎与脚本速查（历史）

> 从原 `CLAUDE.md` 迁出（2026-10-23）。
> **这些是历史复现路径**，当前打标走 `src/voc_labeling_service` 与 `deploy/voc-labeling-service/`。

## 关键脚本速查（Phase 5-7 全集）

### 07-LLM 引擎（Phase 5 D1-D8 全部）

| 脚本 | 引入 | 作用 |
|---|---|---|
| [llm_client.py](research/02-脚本工具/07-LLM引擎/llm_client.py) | D1 | DeepSeek + Kimi 双引擎封装，指数退避、并发信号量、smoke-test |
| [tag_dict_loader.py](research/02-脚本工具/07-LLM引擎/tag_dict_loader.py) | D2 | 字典紧凑化（v3.9 → v4.1），lru_cache 复用 |
| [llm_labeler.py](research/02-脚本工具/07-LLM引擎/llm_labeler.py) | D2 | LLM 闭集多标签打标 |
| [llm_labeler_chunked.py](research/02-脚本工具/07-LLM引擎/llm_labeler_chunked.py) | **D8** | 大批量 chunk 化跑 87K（解 asyncio 瓶颈） |
| [stratified_sampler.py](research/02-脚本工具/07-LLM引擎/stratified_sampler.py) | D1 | 5K 分层抽样 |
| [golden_set_sampler.py](research/02-脚本工具/07-LLM引擎/golden_set_sampler.py) | D3 | 500 条金标抽样 |
| [consensus_prefill.py](research/02-脚本工具/07-LLM引擎/consensus_prefill.py) | D3 | 双 LLM 共识合并 |
| [human_annotation_cli.py](research/02-脚本工具/07-LLM引擎/human_annotation_cli.py) | D3 | 人工仲裁 CLI |
| [evaluation_suite.py](research/02-脚本工具/07-LLM引擎/evaluation_suite.py) | D3 | 三方评估（P4 vs DS vs 金标） |
| [llm_consensus.py](research/02-脚本工具/07-LLM引擎/llm_consensus.py) | D4 | DS + Kimi 共识 |
| [quality_gate.py](research/02-脚本工具/07-LLM引擎/quality_gate.py) | D5 | 9 项红线 + Week 2 Gate |

### 标签进化 / 画像 / NPS

| 脚本 | 引入 | 作用 |
|---|---|---|
| [absa_extractor.py](research/02-脚本工具/01-标签进化/absa_extractor.py) | Phase 5 D4 | LLM 抽 ABSA 三元组 |
| [persona_tag_labeler.py](research/02-脚本工具/01-标签进化/persona_tag_labeler.py) | Phase 5 D6 | 55 原子画像规则匹配 |
| [phase5_unified_labeler.py](research/02-脚本工具/01-标签进化/phase5_unified_labeler.py) | Phase 5 D7 | merge / stream / self-test 统一打标器 |
| [merge_phase4_phase5_llm.py](research/02-脚本工具/01-标签进化/merge_phase4_phase5_llm.py) | Phase 5 D7 | 输出 phase5_intermediate_merged.jsonl |
| [confidence_rebalancer.py](research/02-脚本工具/01-标签进化/confidence_rebalancer.py) | Phase 6 D3 | F5 离线 confidence 重赋 |
| [merge_multilingual_labels.py](research/02-脚本工具/01-标签进化/merge_multilingual_labels.py) | Phase 6 D4 | F4 多语言重打合并 |
| [label_filter_kimi.py](research/02-脚本工具/01-标签进化/label_filter_kimi.py) | **Phase 6 D9** | Method C 后处理过滤（precision 0.896） |
| [agrs_summarizer.py](research/02-脚本工具/01-标签进化/agrs_summarizer.py) | Phase 5 D11 | AGRS 评论摘要（周报输入） |
| [maa_strategy_generator.py](research/02-脚本工具/01-标签进化/maa_strategy_generator.py) | Phase 5 D11 | MAA 行动建议（周报输入） |
| [proxy_nps_labeler.py](research/02-脚本工具/05-NPS管道/proxy_nps_labeler.py) | Phase 5 D5 | NPS 三法投票 |

### 诊断工具（Phase 5-7）

| 脚本 | 引入 | 作用 |
|---|---|---|
| [phase5_schema_validator.py](research/02-脚本工具/06-诊断工具/phase5_schema_validator.py) | Phase 5 D7 | 7-check schema |
| [llm_labeling_monitor.py](research/02-脚本工具/06-诊断工具/llm_labeling_monitor.py) | Phase 5 D8 | 实时滑窗监控三红线 |
| [dual_coverage_calculator.py](research/02-脚本工具/06-诊断工具/dual_coverage_calculator.py) | **Phase 5 D10** | 双覆盖率（原始 + 业务有效） |
| [llm_output_spot_check.py](research/02-脚本工具/06-诊断工具/llm_output_spot_check.py) | Phase 6 D7 | LLM 输出抽样质量评估 |
| [bi_spec_validator.py](research/02-脚本工具/06-诊断工具/bi_spec_validator.py) | Phase 6 | BI 看板规格校验 |

### Phase 6 BI 看板（C 路径）

| 脚本 | 作用 |
|---|---|
| [bi_dashboard_generator.py](research/02-脚本工具/01-标签进化/bi_dashboard_generator.py) | 离线渲染单文件 HTML 看板（被 Phase 7 替代，输出移至归档） |

### Phase 7 Superset BI（B 路径，本地历史复现）

| 脚本 | 作用 |
|---|---|
| [docker-compose.superset.yml](research/02-脚本工具/01-标签进化/docker/docker-compose.superset.yml) | Superset 4.1.1 Docker 编排 |
| [superset_bootstrap.py](research/02-脚本工具/01-标签进化/docker/superset_bootstrap.py) | voc_bi 数据库注册 + 6 datasets |
| [superset_charts_factory.py](research/02-脚本工具/01-标签进化/docker/superset_charts_factory.py) | 12 charts + 8 dashboards 自动化（idempotent by name） |
| [superset_filters_factory.py](research/02-脚本工具/01-标签进化/docker/superset_filters_factory.py) | 10 native filters 自动化（按 chart_name 查找 ID） |
| [etl_to_postgres.py](research/02-脚本工具/01-标签进化/etl_to_postgres.py) | phase6_d9_filtered.jsonl → voc_bi（37s 导入 364K） |

## 工作流约束（**重要**）

### LLM 引擎使用规则

1. **闭集严格性**：Phase 5/6 历史 LLM 输出 tag_id ∈ 当次声明的 LLM 字典闭集；进入生产前必须再对齐 `system_data` v6.2 与生产 manifest，orphan tag 必须为 0。
2. **Cache hit 是成本关键**：DeepSeek prompt cache 让 system prompt 复用。**修改 system prompt 须在字典升级时统一做**。
3. **Kimi 并发=1**：RPM 200 限速。绝不要把 Kimi 并发设到 >1。
4. **大批量 chunk 化**：>2000 条不要直接 `asyncio.as_completed`，用 [llm_labeler_chunked.py](research/02-脚本工具/07-LLM引擎/llm_labeler_chunked.py)。

### 评估与质量门禁

1. **Week 1 Gate 9 项红线**：D7 已 9/9 PASS（口径 B）。
2. **Week 2 Gate 7 项红线**：D9 已 7/7 PASS（Method C 后处理过滤后）。
3. **双口径评估**：金标自动共识（A）会有 drop-tag artifact；严格人工真值（B）才是 ground truth。
4. **5K 子集是全程证据基础**：覆盖率 0.00pp 偏差，可外推全量 364K。

### Phase 4 兼容契约（不可违反）

`phase5_unified_labeler.label_single_record()` 必须保持：
```python
def label_single_record(record, phase4_label_fn=None, llm_label_fn=None, persona_label_fn=None) \
    -> tuple[list[dict], list[dict], dict]:
    """Phase 4 返回 (new, all)；Phase 5 追加 meta 作第三元素。"""
```

**Phase 4 文件零改动**。`phase4_unified_labeler.py` 不动，新版仅作为 `phase4_label_fn` 钩子注入。这是 D7 self-test 32/32 PASS 的前提。

### Superset BI 约束（生产 / Superset 6.1.x）

1. **`voc_bi` Postgres + 37 张表/视图不可随意改结构**：所有 Superset dataset / chart / dashboard 依赖这些 SQL 视图。
2. **`slices.params` + `slices.query_context` 是生产 chart 配置源**：修改 145 个 chart 配置时必须同步维护二者。
3. **Table viz aggregate 模式必须设置 `groupby`**：从 `columns` 复制，否则 Superset 6.1.x 只返回 1 行汇总。
4. **Pie viz 用 `metric` 单数对象，不用 `metrics` 数组**：并使用 `columns` 替代旧 `groupby`。
5. **Dashboard layout 必须包含完整层级**：`ROOT_ID → GRID_ID → ROW-N → COL-N → CHART-N`；缺 `ROOT_ID` 会导致 PUT dashboard API 500。
6. **新建 chart 必须设置 `query_context`**：否则 dashboard 报 `Chart has no query context saved`。
7. **缓存修复后清 Redis**：`docker exec voc_superset_redis redis-cli FLUSHDB`。
8. **生产元数据健康基线**：`query_context` 缺失、旧 datasource 字符串、table 缺 `query_mode`、pie 旧 `metrics[]`、非法 `P4W`、不支持 viz_type 均应为 0。
9. **生产 CSRF 已开启**：所有 unsafe API 请求必须先取 `/api/v1/security/csrf_token/`，并带 `X-CSRFToken` 与 `Referer`。
10. **Secure cookie 下内部 SDK 必须走 HTTPS**：`maa_report` 默认使用 `https://voc.lute-tlz-dddd.top`，不要回退到 `http://localhost:8088`，否则 SQL Lab / Vambery POST 会丢失 CSRF session cookie。
11. **生产凭证不得内联在 Python 配置/SDK 中**：Superset meta DB URI 读取 `DATABASE_URL` / `SQLALCHEMY_DATABASE_URI`，MAA SDK 密码读取 `SUPERSET_PASSWORD`，VOC BI URI 从环境派生。
12. **部门权限不能只靠 Dashboard RBAC**：dashboard role 只限制入口，chart data 仍可改写同 dashboard datasource 查询；7 部门隔离必须配套 RLS 或部门专用 dataset/view。
13. **部门用户角色组合固定为三段式**：业务用户必须拥有 `voc_viewer_base` + `voc_shared` + 一个或多个 `voc_dept_*` role；不要把 `Alpha`、`Gamma`、`sql_lab` 分配给业务用户。
