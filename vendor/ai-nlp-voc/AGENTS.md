# VOC 项目 AI Agent 工作契约

> 最后核验：2026-08-16  
> 适用范围：全仓库；子目录若有更具体的 `AGENTS.md`，以就近文件优先。  
> 当前人工状态 SSOT：`docs/architecture/architecture-voc-project-current-state-stable.md`

## 1. 必读顺序

开始任何任务前依次读取：

1. `AGENTS.md`
2. `docs/DOC-STANDARD.md`
3. `docs/INDEX.md`
4. `docs/architecture/architecture-voc-project-current-state-stable.md`
5. `docs/architecture/architecture-voc-product-capability-map-vnext.md`
6. `docs/workflows/workflow-voc-vnext-opencode-handoff.md`
7. 涉及数据工程时再读 `system_data/CLAUDE.md`
8. 存在 `.codex/context-pack.md` 时读取；不存在则跳过

数字、平台、版本、发布状态和完成声明必须回到上述 SSOT 或机器合同核验，不能凭记忆填写。

## 2. 事实边界

| 证据层 | 当前可表达内容 | 禁止扩大为 |
|---|---|---|
| L3 preserved | 2026-08-10 生产只读快照：`fact_voc_raw=8,928,163`、`voc_labeled=6,246,314`、已打标 42.9%、NPS 100%、Persona 1.5% | 2026-08-16 实时生产状态 |
| L3 refreshed（部分，2026-09-30） | `voc_bi` **只读**核对：`fact_voc_raw=2,727,377`、`voc_labeled=2,715,624`（98.7% 带非空标签）、`dim_tag_v6=3,146`，15 个物化视图均有数据；`voc_labeled.labeled_at` 仅覆盖 2026-05-22~23 一个窗口 | ⓘ **与上一行 892 万/624 万不一致，原因未经推断**；7.12M 量级语料在 `stg_voc_full_corpus`，需数据 Owner 确认口径 |
| L2 local/CI | 当前 checkout、字典 SHA、fixture/mock、fake-provider、Playbook、commit-bound CI receipt | 真实 Provider 质量、生产吞吐、已部署或已写库 |
| L1 local discovery | 本机/仓库配置存在性与 ACK G0 参数检查 | 公司云资源不存在或集群不可达 |
| pending/blocked | 缺少当前只读 DSN、金标、公司 ACK 参数、镜像 digest 或独立授权 | 已验收、已豁免或 production-ready |

结论必须明确区分：已确认事实、合理推断、未验证假设。设计合同不等于运行证据，公网可达不等于业务发布验收通过。

## 3. 当前产品形态速查

| 能力域 | 当前状态 | 证据边界 |
|---|---|---|
| 标签字典 | v6.5 不可变基线：2,354 标签；**v7.4.1 final：4,783 标签（35 列，praise 退役，兜底桶 L0-GEN-235/236）**；**`voc-v7.4.1-api-theme-closed-set-final`：3,983 全量 problem 闭集（3,983 problem + 2 兜底桶，覆盖 171 个品类）**；**v7.6 final：`dim_tag_v7.6_final.csv`（4,783 × 35，SHA `03aee975…`，非 inactive 3,145→2,603）+ API2 闭集 `dim_tag_v7.6_theme_closed_set.csv`（2,583）**；旧 v7.4 final（4,781 行）与 741 闭集保留存档 | v7.4.1 与主题闭集为 L2 字典级 final（2026-09-07，方案 A）；**v7.6 final 为 Owner 追认的 L2 字典级 final（2026-09-30，T1 归并 169 簇 + T3 品牌出库；C1–C7 机器口径全通过；promotion `ready`（0 项 blocker），已切本地候选包运行默认）**；`ready` 只表示仓库内派生化条件为真，**不等于已发布/已部署**——生产部署、DB 写入与 Provider 调用各自仍需独立授权（manifest 三个 `requires_separate_*_authorization` 字段均为 true） |
| API1 | 异步任务、租户、鉴权、持久队列、质量和审计；v6.4 evaluation 与 v6.5.1 side-by-side bundle；批处理/SPU 侧已切 v7.5.1 full；**本地运行投影已切 v7.5.1（2026-09-24）；`default_strategy_path()` 仍指向 v7.4 配置（未授权改）** | 公网部署未变；未在公司 ACK 部署 |
| API2 | 同步 NPS/标签/Persona；DeepSeek 单路；并发 4；429/503 fail-closed；统一 release headers；**运行字典已切 v7.6 主题闭集（2,583 = 2,581 归因标签 + 2 兜底桶；`positive_theme` 保持归因资格；空标签正/负情感兜底归并；品牌 entity 行退出 NPS 聚合）**；K=80 provisional | 真实 Provider 延迟、成本和质量未大规模验证；**v7.6 canary 已跑（10 例 10/10 不变量通过；expected-tag 原始命中 4/10、按 id 迁移归一 8/10，属独立质量信号不作 promotion 条件，10 例不足以支撑质量结论）**；金标 448 口径不可复现（见方案 §15） |
| 全量打标 | 11 来源分区、checkpoint/staging v2、三资产 provenance、fake-provider 失败矩阵；**策略与身份已切 v7.5.1（SPU-scoped K=10，空标签兜底归并；`configs/voc/full-labeling-v7.5.1-candidate.json`）** | 未读生产 DB、未调用 Provider、未写 staging/生产表 |
| Persona/NPS | 82 个 Persona 闭集、五档 NPS 与 provenance 已进入候选合同 | 生产 Persona 覆盖仍沿用 2026-08-10 的 1.5% 快照 |
| SPU-VSI | 去标识化离线回放、分区续跑、质量诊断和本地封装入口存在 | 163.2 万行证据为合成基准；真实双窗口回放 blocked |
| BI | 2026-08-10 快照：30 dashboards、151 charts、53 datasets、26 published | 本轮未刷新 Superset 实时状态 |
| ACK 发布 | 双服务、三个入口的候选 manifest、G0 模板、canary/receipt 模板已生成；ACK manifest 已绑定 v7.4 切换后 playbook | G0 blocked；未 push ACR、未调集群 API、未部署 |

完整能力图谱和剩余任务以 `architecture-voc-product-capability-map-vnext.md` 与 OpenCode 交接文档为准。

## 4. 字典与 release 规则

### 4.1 当前场景级事实源

| 场景 | 必须使用 |
|---|---|
| **API2 运行默认（2026-09-30 已切 v7.6 final）** | `deploy/voc-nps-service/dictionaries/dim_tag_v7.4_theme_closed_set.csv`（**文件名是稳定运行键，内容为 v7.6 final**：2,583 = 2,581 归因标签 + 2 兜底桶）+ release `voc-v7.6-api-theme-closed-set-final`（运行时 candidate 合同 `voc-v7.6-api-theme-closed-set`，注册表已含该 id 与 2,581 期望值；K=80 provisional）。回切见 `scripts/switch_voc_api2_runtime_v76.py` 与 git 历史 |
| **批处理/SPU 运行默认（2026-09-07 方案 A 字典级 final）** | `system_data/main_dim/output/dictionaries/dim_tag_v7.4.1_final.csv` + release `voc-v7.4.1-final`（4,783 行 × 35 列，SPU-scoped K=10；praise 退役，兜底桶 L0-GEN-235/236） |
| **v7.6 final（2026-09-30 Owner 追认，**已切本地候选包运行默认**；生产部署仍 blocked）** | 批处理/SPU `dim_tag_v7.6_final.csv` + release `voc-v7.6-final`（非 inactive 2,603；与 v7.6-rc 逐字节一致）；API2 `dim_tag_v7.6_theme_closed_set.csv` + release `voc-v7.6-api-theme-closed-set-final`（2,583）；映射 `configs/tag-dictionaries/mappings/tag_merge_mapping_v7.5_to_v7.6.csv`（2,817 行）；**promotion `ready`（0 项 blocker，2026-09-30）**：169 簇逐簇确认、1,434 条历史合并目标（按 retire_no_target 接受）、D76-12-09、C1 20 簇抽检均以 **Owner 声明**结案（`voc-v7.6-owner-ratification.json`，**无逐行依据**）；v7.6 Provider canary 已实跑 10/10 不变量通过；**生产未部署、未发布**（ACK blockers 5 项）；消融一轮见 `configs/tag-dictionaries/mappings/v76-merge-candidate-v1/voc-v7.6-candidate-ablation.md`（K=20/40/80 不可区分；`keywords_en` 主导；114 条金标期望已无继任者 = 106 praise 退役（设计已定）+ 8 problem 退役（待业务裁定，入口 `configs/tag-dictionaries/mappings/v76-void-expectation-intake/void-expectation-intake.csv`）；门禁 recall=1.0 的分母是 42 行） |
| v7.2/v7.3 final（历史存档） | `system_data/dim_registry/current/dim_tag_v7.3_final.csv`（4,816 行，SHA `3d8e3178…`）；v7.2 manifest `configs/tag-dictionaries/releases/voc-v7.2-rc-candidate/release-manifest.json` |
| v6.5.1 统一候选（保留） | `configs/tag-dictionaries/releases/voc-v6.5.1-unified-candidate-1/release-manifest.json`（754 主题闭集，API1 playbook 历史基线） |
| API1 现有 evaluation | `external_service_v1_candidate`（v6.4 派生），不得静默覆盖 |
| **API1 本地默认（2026-09-07 切 v7.4.1）** | `deploy/voc-labeling-service/config/dictionary-release.json` + release `voc-v7.4.1-yewu-feedback-candidate`（4,783 行，evaluation） |
| Persona | `dim_persona_v1.csv` + release ID/SHA provenance |
| NPS | `dim_voc_sentiment_v1.csv` + release ID/SHA provenance |
| 历史脚本兼容 | `dim_tag_v6.3_final_v2.csv`，仅限明确未迁移脚本 |
| 当前生产闭集 | 新的 L3 生产只读证据；仓库 dated manifest 仅是保留快照 |

### 4.2 强制约束

- 不修改 v6.5 原始 CSV；v6.5.1 由确定性构建器派生。
- `active + low_freq` 才能进入主题候选；`inactive`、`internal` 和 `L0-BRD-*` 禁止进入 Provider 主题标签闭集。
- 品牌、品线、SPU、型号是维度，不是主题标签触发词。
- K=80 是 provisional；没有不少于 300 条经确认金标与 `recall@K >= 99%` 证据时不得 promotion。
- 任何输出必须记录 dictionary/persona/sentiment release 和 SHA provenance。

## 5. 授权与副作用门禁

默认允许：

- 读仓库、运行纯本地测试、lint、静态检查和确定性构建器 `--check`；
- 使用 fixture、mock、fake-provider 和去标识化合成输入；
- 生成本地候选、dry-run、manifest、文档和不含秘密的模板；
- 做明确授权范围内的只读检查，并记录 `authorization_present`、`connection_reachable`、`query_executed` 三类证据。

没有本次独立授权时禁止：

- 调用 DeepSeek/Kimi 等真实 Provider；
- 读取或写入生产数据库、清 checkpoint、执行全量打标或 Persona 回填；
- 修改 Superset、生产 manifest、线上镜像、Nginx、ACR 或 ACK workload；
- 执行镜像 push、server-side dry-run、部署、切流、回滚或对外发送；
- 读取、打印、提交 `.env`、token、密码、私钥、DSN、客户原文或 PII。

“继续下一门禁”只授权被明确命名的门禁，不自动包含 commit、push、Provider、DB、ACK 或生产动作。

## 6. 工作区与文件治理

- 写入前先执行 `git status --short --branch`。
- 当前仓库可能包含其他任务的 dirty/untracked 变更；不得覆盖、还原、格式化或顺手提交。
- 除非用户明确授权，不 stage、commit、push、merge 或创建 tag。
- 修改 canonical source 后用现有构建器同步 Playbook/生成物；不手改生成文件。
- 正式文档遵循 `docs/DOC-STANDARD.md`；新建 AI 文档必须含 frontmatter、`source: ai`、`status: draft`。
- 当前状态 JSON 只能由 `scripts/sync_voc_current_state_json.py` 从 Markdown SSOT 生成。
- 一次性产物写入 `tmp/`，草稿写入 `drafts/`，历史证据写入项目既有 `archive/`/receipt 路径；不在根目录发明新目录。

## 7. 实施与验证

- 先搜索现有实现、调用点、配置和测试，再决定新增或复用。
- 修改函数、类或方法前，必须执行 GitNexus upstream impact；HIGH/CRITICAL 先报告再改。
- 不通过删除、跳过或放宽测试制造通过；命令环境错误与代码失败分开记录。
- 完成前至少执行变更相关测试、`git diff --check` 和文档/生成物一致性检查。
- 提交前必须执行 GitNexus `detect_changes(compare main)`，只允许预期能力域进入范围。
- 代码修改后运行 `graphify update .`；只改文档时记录图谱未产生代码符号变化。
- 完成声明必须附新鲜命令证据；输出被截断时缩小范围重取。

推荐的文档门禁（`uv run` 会自动建 `.venv`；pytest 在 `dev` extra 里，必须带 `--extra dev`）：

```bash
# 当前运行身份（v7.6）——只读 tracked 输入，干净 checkout 可复现
PYTHONPATH=.:src uv run python scripts/check_voc_v76_runtime_consistency.py
# v6.5.1 统一候选历史证据链（依赖未入库的 playbooks/，只在已构建的机器上可跑）
PYTHONPATH=.:src uv run python scripts/check_voc_vnext_document_consistency.py
PYTHONPATH=.:src uv run python scripts/sync_voc_current_state_json.py --check
PYTHONPATH=.:src uv run --extra dev pytest -q \
  tests/test_voc_vnext_document_consistency.py \
  tests/test_sync_voc_current_state_json.py
```

## 8. Graphify 与 GitNexus

本项目已有 `graphify-out/` 和 GitNexus 索引。

- 架构/代码问题优先执行 `graphify query "<问题>"`；关系追踪使用 `graphify path`，概念聚焦使用 `graphify explain`。
- 陌生能力优先用 GitNexus `query` 找执行流，再用 `context` 看具体符号。
- 编辑符号前用 `impact(direction=upstream)`；提交前用 `detect_changes(scope=compare, base_ref=main)`。
- 图谱结果用于缩小检查范围，不等于正确性、测试通过或部署证明。

## 9. 不可移动或不可冒充的资产

- `system_data/main_dim/output/dictionaries/dim_tag_v6.3_final_v2.csv`
- `research/02-脚本工具/`
- `research/03-数据资产/*.jsonl`
- `research/04-输出结果/03-审计报告/`
- `research/04-输出结果/unified_labeling/phase6_d9_filtered.jsonl`
- `research/01-设计文档/02-工作流设计/persona_tags_55.json`
- `configs/tag-dictionaries/production-dim-tag-v6-manifest-stable-20260601.csv`
- `voc_bi` 生产数据库及 Superset 依赖对象

这些路径可在明确任务中读取或兼容使用，但不得擅自移动、删除、重命名，也不得把历史资产描述为当前生产 release。

## 10. OpenCode 续作契约

OpenCode 接手前必须读取 `docs/workflows/workflow-voc-vnext-opencode-handoff.md`，每次只领取一个 TODO ID，并按其输入、允许副作用、验收命令和停止条件执行。

任何 TODO 进入以下状态之一后停止并回写证据：

- `done-local`：本地实现与指定门禁通过；
- `blocked-input`：缺公司参数、金标、只读 DSN 或 Owner 证据；
- `blocked-authorization`：需要 Provider、DB、ACR、ACK 或生产动作授权；
- `failed`：验收失败，保留复现命令和根因，不继续叠加 patch。

不得把 `done-local` 自动升级为已发布、已部署或生产完成。

## 11. v7.2 final 与待完成任务（2026-08-21 更新）

### 11.1 v7.2 final 事实

- 字典 CSV：`system_data/main_dim/output/dictionaries/dim_tag_v7.2_final.csv`
  - 4,816 行 × 34 列，**全字段非空**，tag_id 唯一，SHA256 `0be99e40…`
  - 分层：L0 785 / L1 235 / L2 品类 1,286 / L2-SPU 2,510
- manifest：`configs/tag-dictionaries/releases/voc-v7.2-rc-candidate/release-manifest.json`（`status=final`，Owner 2026-08-21 授权）
- 消费口径（Owner 方案 A）：
  - 批处理/SPU 范围场景用 v7.2 final，候选按 `spu_id` 范围过滤，K∈{5,10,15}，`selected_k=10`
  - API2 主题闭集继续用 `voc-v6.5.1-unified-candidate-1` 的 754 主题标签（全局 K∈{40,80,120}）
- 门禁：金标 300/300、签核 42/42、v6.4 结构基线 0.0pp、SPU-scoped recall@10=99.2%、P0 recall@5=100%（12 实例小样本）、Provider canary 本地 10/10

### 11.2 待完成任务（blocked-input / blocked-authorization）

| ID | 任务 | 状态 | 缺少输入/授权 |
|---|---|---|---|
| V72-01 | ACK G0 校验 | `blocked-input` | 公司 ACK/ACR/VPC/RDS/SLS/TLS/rollback_owner 参数、镜像 digest、发布窗口 |
| V72-02 | Provider canary（生产口径） | `blocked-authorization` | 生产部署后的真实 canary 授权（本地 canary 已 10/10 通过） |
| V72-03 | 生产部署与切流 | `blocked-authorization` | ACR push、ACK workload 替换、三入口验收、回滚 Owner |
| V72-04 | SPU 主数据补全 | `blocked-input` | `dim_spu_enriched` 仅覆盖字典 674 个唯一 spu_id 中的 178 个（26.4%） |
| V72-05 | P0 金标补充 | `blocked-input` | L2S-003016-001 / L2S-000168-002 / L0-COMP-001 无确认实例（当前 12 实例/3 标签） |
| V72-06 | 历史字典归档治理 | 待执行 | v5/v6.0-v6.4/v7.0_alpha 等历史文件归档，禁止新任务引用 |
| V76-GOV-01 | 能力治理四层（注册表/门禁/票据/子代理） | `done-local` | 能力对象数见注册表 `counts.objects_total`（脚本 `counts.script_total` + 声明式 `counts.non_script_total`）；26 项门禁全绿；`agent_callable 305`（需授权的 51 个一律排除）；孤儿 24（全部带复核结论）；归档 10 个脚本（8 零引用 + 2 无守卫就地改写）；详见 `docs/architecture/architecture-voc-capability-governance-layers-20260930.md` |
| V76-GOV-02 | `voc_bi` 口径确认 | `blocked-input` | 公开表 2.7M vs 2026-08-10 快照 8.9M/6.2M 的差异原因；行数无法判别，需数据 Owner；证据 `configs/capabilities/voc-bi-readonly-verification-20260930.json` |
| V76-GOV-03 | 生产真实流量质量观察（非 canary） | `blocked-authorization` | 需独立授权 |

### 11.3 字典目录 README 索引（2026-08-21 新增）

- `system_data/dim_registry/README.md`、`current/README.md`、`archive/README.md`
- `system_data/main_dim/output/dictionaries/README.md`（版本清单）
- `configs/tag-dictionaries/README.md`、`releases/README.md` 及各 release 子目录 README
- `playbooks/dictionaries/README.md`

## 12. v7.4.1 方案 A 基线（2026-09-07 字典级 final，本地未发布）

- 决策：严格按 `drafts/yewu-gold-review-sheet-v3-confirmed.csv` 执行物理合并退役（方案 A：输出层兜底归并 + 新建全局 L0-GEN 桶）。
- API2 运行默认：`voc-v7.4.1-api-theme-closed-set-final`（3,983 = 3,981 problem + 2 兜底桶（覆盖 171 个品类）；K=80 provisional；运行时 candidate 合同 `voc-v7.4.1-api-theme-closed-set`）。
- 批处理/SPU 运行默认：`voc-v7.4.1-final`（4,783 行 × 35 列；SPU-scoped K=10）。
- 148 个 positive_praise + 26 个 negative_praise 标签退役（`tag_status=inactive`）；5 个「应改为 rename 保留具体标签」行修复为 problem + 具体名。
- 输出层兜底：主题候选为空且整体情感为正/负时写入 `L0-GEN-235 正面反馈` / `L0-GEN-236 负面反馈`；「一般」保持 fail-closed。
- 金标 448、recall@10/40/80/120=1.0、fallback_merge_accuracy=1.0、P0 recall@5=1.0（6/6）。
- 证据：构建器 `scripts/build_voc_v74_1_from_confirmed.py`、`scripts/build_voc_v74_1_release_manifests.py` --check 通过；定向测试与 safe-local 见交接文档。
- Provider canary 未重跑（空标签兜底行为变化需独立授权）；未 commit、未 push；生产部署与 DB 写入仍 blocked；K=80 仍 provisional；上述 final 为 L2 字典级证据，不等于 `production-verified`。

### 12.1 v7.4 旧基线（2026-08-31 切换；2026-09-01 字典级 final，已由 v7.4.1 取代）

- API2 运行默认曾为 `voc-v7.4-api-theme-closed-set-final`（741 主题闭集 = 705 problem + 36 praise；13 缺失按 D3 剔除）；批处理/SPU 曾为 `voc-v7.4-final`（4,781 行）。两版本保留存档，不再作为运行默认。
- 旧金标/公网 canary receipt 保留于 `playbooks/ack-migration-deployment/artifacts/`，不替代 v7.4.1 行为。

## 13. 能力治理四层（2026-09-30 落地，续作入口）

| 层 | 位置 | 作用 |
|---|---|---|
| L2 能力注册表 | `configs/capabilities/capability-registry.json` + `capability-overlay.json` | 对象数见 `counts.objects_total`；每个对象的 `entrypoint`/`effects`/`verification`/`authorization`；**事实靠扫描，语义靠声明** |
| L2 渲染图 | `docs/architecture/capability-map-v2.md` | 由注册表生成，禁手改 |
| L3 门禁 | `scripts/build_capability_registry.py --check`、`build_protected_asset_inventory.py --check` | 硬门禁失败关闭；验证债记录但不阻断构建 |
| L4 票据 | `configs/tickets/*.json` + `build_capability_tickets.py --check` | 票据**不能**授予能力做不到的事；`run_ticket_acceptance.py` 执行声明的验收命令 |
| L5 子代理 | `agents/*.md` | 只读审计 / 按票据执行；`agent_callable=false` 或需授权的能力**必须拒绝并说明** |
| 受保护资产 | `configs/capabilities/protected-assets.json` | AGENTS.md §9 的「不可移动」由摘要基线机械校验（变化即硬失败） |
| 孤儿与归档 | `orphan-review-20260930.json`、`archive/scripts/` | 零引用是「不可发现」的证据，**不是**「已死」的证据；归档必须给出取证结果 |

续作时先跑：`python3 scripts/build_capability_registry.py --check` 与
`python3 scripts/run_ticket_acceptance.py`（会把所有 done-local 票据的验收命令重跑一遍）。
