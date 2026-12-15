---
name: voc-nlp-readme
description: VOC NLP 项目根入口，说明当前产品能力、证据边界、服务、数据链与开发导航。
title: VOC NLP — 客户声音智能分析系统
doc_type: readme
module: voc-nlp
status: stable
created: 2026-05-08
updated: 2026-12-14
owner: self
---

# VOC NLP — 客户声音智能分析系统

VOC NLP 将多来源客户声音转为标签、Persona、NPS、SPU-VSI 和 BI 洞察，并通过
异步 API1、同步 API2 与批处理候选链交付。

> 当前生产数字只以
> `docs/architecture/architecture-voc-project-current-state-stable.md` 为准。
> 本 README 混合三层证据：生产行数是 2026-08-10 L3 preserved snapshot（未重新
> 查询生产）；字典与 release 口径是 2026-09-30 的 L2 字典级 final，行数列数
> 于 2026-12-14 按 manifest 与 CSV 实测复核；ACK/部署状态仍未推进。

## 当前状态

| 维度 | 当前事实 | 证据 |
|---|---|---|
| raw | `fact_voc_raw=8,928,163`，11 个来源 | 2026-08-10 生产只读快照 |
| labeled | `voc_labeled=6,246,314`，`voc_tags` 覆盖 42.9% | 2026-08-10 生产只读快照 |
| NPS | 五档字段覆盖 100% | 2026-08-10 生产只读快照 |
| Persona | 约 9.4 万行，覆盖 1.5% | 2026-08-10 生产只读快照 |
| 标签字典 | v7.6 final：4,783 行 × 35 列，非 inactive 2,603，SHA `03aee975…` | L2 字典级 final（2026-09-30 Owner 追认） |
| API2 运行字典 | 主题闭集 2,583 = 2,581 归因 + 2 兜底桶，SHA `8e850fea…` | L2，`promotion=ready`，生产未部署 |
| API1 运行投影 | `voc-v7.6-yewu-feedback-candidate`（evaluation） | L2 本地合同，生产未部署 |
| BI | 30 dashboards / 151 charts / 53 datasets / 26 published | 2026-08-10 快照 |
| ACK 发布 | 双服务、三个入口候选与 G0 checker 已生成 | G0 blocked，未部署 |

`fact_voc_raw` / `voc_labeled` 两行是 2026-08-10 快照。2026-09-30 的
`voc_bi` 只读核对得到 2,727,377 / 2,715,624，**与该快照不一致且差异原因未经
推断**（7.12M 量级语料在 `stg_voc_full_corpus`），需数据 Owner 定口径，见
`configs/capabilities/voc-bi-readonly-verification-20260930.json`。

当前没有新的只读 DSN/SSH 查询凭证，生产默认 release、运行镜像和 Superset
实时数量均待新的 L3 证据确认。

## 产品能力图谱

```mermaid
flowchart LR
  A["11 来源 VOC"] --> B["raw / cleaned / staging / fact"]
  B --> C["全量打标候选"]
  D["v7.6 字典"] --> E["v7.6 release 集"]
  F["Persona v1"] --> E
  G["Sentiment v1"] --> E
  E --> H["API1 异步评估"]
  E --> I["API2 同步标签 / NPS"]
  E --> C
  B --> J["SPU-VSI"]
  B --> K["Superset / 洞察"]
  C --> L["质量 / Gold / Promotion"]
  H --> M["Playbook / ACK"]
  I --> M
  L -. "blocked" .-> M
```

完整状态、脆弱点和优先级：

- `docs/architecture/architecture-voc-product-capability-map-vnext.md`
- `docs/workflows/workflow-voc-vnext-opencode-handoff.md`

## 标签与 release

### 当前基线

```text
system_data/main_dim/output/dictionaries/dim_tag_v7.6_final.csv
  4,783 rows × 35 cols        SHA256 03aee975…
  455 active + 2,146 low_freq + 2 internal = 2,603 非 inactive
  2,180 inactive
```

API2 运行闭集（`nature_counts`：1,622 problem + 961 positive_theme）：

```text
deploy/voc-nps-service/dictionaries/dim_tag_v7.4_theme_closed_set.csv
  2,583 行 = 2,581 归因标签 + 2 全局兜底桶      SHA256 8e850fea…
  ↑ 文件名是稳定运行键，内容自 2026-09-30 起为 v7.6 final
release 身份：`voc-v7.6-api-theme-closed-set`（运行时 candidate 合同）
              `voc-v7.6-api-theme-closed-set-final`（字典级 final）
```

三处 release 目录：`configs/tag-dictionaries/releases/` 下的 `voc-v7.6-final`
（含 `api1/dictionary-release.json` 即 API1 投影）、`voc-v7.6-api-theme-closed-set`
与 `voc-v7.6-api-theme-closed-set-final`。累积映射
`configs/tag-dictionaries/mappings/tag_merge_mapping_v7.5_to_v7.6.csv`（2,817 行）。

K 仍为 provisional：`candidate_k_options = [40, 80, 120]`、`provisional_k = 80`、
`selected_k = null`，策略写明「K=80 provisional until gold>=300」。

`promotion.status = ready` 且 `blockers = []`，但这个 `ready` 只表示**仓库内
派生化条件为真**：它由 Owner 2026-09-30 的声明结案，intake 表答案列当时为空，
169 簇逐簇确认、1,434 条历史合并目标、D76-12-09、C1 20 簇人工抽检四项**并未
逐项完成**。manifest 同时保留三个 true 的独立授权位：
`requires_separate_{provider,database_write,deployment}_authorization`。
v7.6 Provider canary 为 10 例 10/10 不变量通过，属运行正确性门禁，
expected-tag 命中（原始 4/10、按 id 迁移归一 8/10）是独立质量信号，10 例不足以
支撑质量结论。

兼容边界：

- v6.4 `external_service_v1_candidate`：API1 历史 evaluation 兼容 release，可直接 pin；
- v6.5.1 `voc-v6.5.1-unified-candidate-1`（754 主题闭集）：API1 playbook 历史基线；
- v7.4 / v7.4.1 / v7.5.1：曾为运行默认的存档版本，保留以便回切；
- v6.3：仅供明确未迁移的历史脚本；
- dated production manifest：保留快照，不能冒充今日生产闭集。

## 服务形态

### API1 — `voc_labeling_service`

- 异步 label job 和 single-review job；
- input registration、状态、结果、质量；
- 租户隔离、鉴权、幂等、审计；
- 持久队列、leased worker、checkpoint、重启恢复；
- 本地运行投影已切 v7.6 bundle（`voc-v7.6-yewu-feedback-candidate`），
  旧 `external_service_v1_candidate` 保留可直接 pin。

主要入口：

```text
src/voc_labeling_service/
deploy/voc-labeling-service/
playbooks/api-1-voc-labeling-service/
```

### API2 — `voc_nps_service`

- `POST /v1/nps-label` 同步输出品牌、SPU、NPS、标签和 Persona；
- DeepSeek 单路，单 Uvicorn worker，全局并发 4；
- 第 5 个并发请求 429；Provider 无法提供合法结果时 503；
- PII 调用前拒绝、标签闭集与最多 5 个标签；
- dictionary/persona/sentiment release headers 与 NPS provenance；
- 成功响应体保持兼容。

主要入口：

```text
src/voc_nps_service/
deploy/voc-nps-service/
playbooks/api-2-voc-nps-service/
```

真实 Provider 延迟、成本和质量未验证，匿名公网 Beta 的持续串行滥用与预算风险
仍然存在。

## 批处理、Persona、NPS 与 SPU-VSI

- 全量打标候选已实现 11 来源分区、scope filter、keyset query、
  `voc.full-labeling-checkpoint.v2` 和不可变 staged artifact；
- fake-provider 已覆盖 11 来源 × 2 条合成输入、并发 4 和 7 类失败关闭；
- Persona 闭集 82，NPS 闭集 5，逐行记录 provenance；
- 写入计划保持 `commit_authorized=false`，未读生产 DB、未调用真实模型、未写库；
- SPU-VSI 具备去标识化离线/分区续跑和质量诊断；163.2 万行结果是合成基准，
  真实双窗口回放仍 blocked。

## 交付与测试

提交 `0fec5671fc513666dc176b45dc464c60f12dc037` 的 v2 CI receipt 绑定双
Playbook manifest，并以 in-process fake client 执行 100 个打包态完整 API2
样本，P95 为 7.47ms。该证据等级仍是 L2 fixture/dry-run，所有 Provider、DB、
Registry、ACK 和生产副作用均为 false。

2026-12-14 当前 checkout 的全仓安全本地基线（`uv run` 自动建 `.venv`，
pytest 在 `dev` extra 里所以必须带 `--extra dev`；直接写 `.venv/bin/pytest`
在未 bootstrap 的克隆上会失败）：

```bash
PYTHONPATH=.:src uv run --extra dev pytest -q --safe-local-only
```

结果：2,173 passed / 0 failed，耗时 287.15 秒（含 v7.6 运行身份门禁的 10 个测试）。
该结果证明当前 checkout 的
safe-local lane 全绿；`uv run python scripts/check_voc_local_delivery_contract.py` 仍因
必要路径未进入或不同于 Git `HEAD` 而失败关闭，因此不能扩大为 clean checkout
已可复现。

## 仓库结构

```text
src/          API1、API2、worker、质量、SPU-VSI
scripts/      构建、迁移、审计、门禁与运维入口
tests/        单元、合同、集成与证据门禁
migrations/   API1 control-plane 001–008
sql/          业务库 SQL；真实执行需独立授权
deploy/       服务部署配置
configs/      release、source lane、质量与机器入口合同
system_data/  原始/ETL/字典/维度数据；大部分被 gitignore
docs/         正式文档 SSOT
playbooks/    双 API 与 ACK 可交付包
research/     历史实验与兼容资产
archive/      历史归档
drafts/       工作台，不是当前事实源
tmp/          临时产物
```

## 快速导航

| 需要 | 入口 |
|---|---|
| AI Agent 开始工作 | `AGENTS.md` |
| 文档规范 | `docs/DOC-STANDARD.md` |
| 全文档地图 | `docs/INDEX.md` |
| 当前生产快照/阻塞 | `docs/architecture/architecture-voc-project-current-state-stable.md` |
| 当前能力图谱 | `docs/architecture/architecture-voc-product-capability-map-vnext.md` |
| 标签版本关系 | `docs/architecture/architecture-voc-tag-dictionary-version-current-stable.md` |
| 项目线入口 | `docs/architecture/entrypoints-voc-nlp-project-20260730.md` |
| OpenCode 继续开发 | `docs/workflows/workflow-voc-vnext-opencode-handoff.md` |
| ACK 双服务三入口 SOP | `playbooks/ack-migration-deployment/README.md` |
| Gold/Promotion | `docs/workflows/workflow-voc-v651-gold-annotation-and-promotion.md` |
| 数据工程导航 | `system_data/CLAUDE.md` |

## 默认安全边界

纯本地读取、静态检查、fixture/mock/fake-provider 和确定性 `--check` 可执行。
以下动作必须分别获得明确授权：真实 Provider、生产 DB read/write、Superset、
ACR push、ACK API、部署、切流、回滚、commit 和 push。

`done-local`、CI green、public 200、dry-run 或 candidate manifest 都不能写成
`production-verified`。
