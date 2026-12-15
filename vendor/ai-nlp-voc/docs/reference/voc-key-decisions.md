# Phase 5-9 关键决策共识（不可推翻）

> 从原 `CLAUDE.md` 迁出（2026-10-23）。

## Phase 5-9 关键决策共识（不可推翻）

| # | 决策 | 不可推翻的理由 |
|---|---|---|
| D-01 | 闭集为主 + 月度开集 5% | 防标签膨胀；实测 0 非法 tag_id |
| D-02 | DeepSeek 主 + Kimi 兜底 | cache hit 让成本无关 |
| D-03 | 5K 分层抽样作为全程证据 | 与 364K 偏差 0.00pp |
| D-04 | 双口径评估（A 严格 / B 人工） | 互相印证；root cause 透明 |
| D-05 | 统一 unified_labeler + 接口契约 | Phase 4 零回归 + L0-L3 可旁路 |
| D-06 | 9 项 Quality Gate + 7-check Schema | 防止单点过拟合 |
| D-07 | chunked LLM labeler | 87K asyncio.as_completed 瓶颈实测验证 |
| D-08 | 55 画像规则单源真值（JSON） | 已有业务校准 |
| **D-09** | **Method C 后处理过滤**（Phase 6 D9） | precision 0.639 → 0.896，Week 2 Gate 7/7 |
| **D-10** | **Superset B 路径作为主 BI** | 实时交互 > 静态 HTML；Phase 7 完整闭环 |
| **D-11** | **Charts/filters factory by name** | 跨 delete+recreate 鲁棒（D4 实测验证） |
| **D-12** | **Superset 6.1.0 生产环境为当前运行真相** | Phase 8 后本地 4.1.1 Docker 仅作历史复现 |
| **D-13** | **洞察故事线 v6.2 + 机会挖掘 v2.0 作为当前 BI 叙事主线** | 当前生产 29 dashboards / 145 charts / 51 datasets，其中 25 个已发布 |
| **D-14** | **生产 CSRF 默认开启** | 2026-05-31 全量 chart/dashboard API、浏览器、MAA、Vambery POST 验证通过 |
| **D-15** | **生产 Secure cookie 与凭证外置** | `SESSION_COOKIE_SECURE=True`；MAA SDK 改 HTTPS；Python 配置移除内联 DB URI/默认密码 |
| **D-16** | **RBAC/RLS 边界已验证** | Dashboard RBAC 可限制入口；部门数据隔离必须使用 RLS 或部门专用 dataset/view |
| **D-17** | **7 部门 RBAC/RLS 已落地** | `voc_viewer_base` + `voc_shared` + 7 个 `voc_dept_*` role；7 条 RLS 覆盖 14 个 `dept_owner` dataset |
| **D-18** | **生产全量 E2E 是交付前硬门禁** | 2026-06-16 已复核 145/145 chart API；25/25 published dashboard browser E2E 仍是 2026-06-02 基线 |
