# 联调确认回执：验收合同 6 项修复完成与 3 项联调口径拍板

> **目标对象**：周健（ZJ）及 DIH / 数据侧 Owner
> **工作台现状说明**：客户声音工作台自身功能、页面、安全隔离与离线回归已实现、待接真实采集与打标服务验收；本回执逐项确认贵方回执中的 6 项合同修复与业务拍板结论。

---

## 1. 一页拍板结论（LL 已确认）

1. **TODO 1（打标模型 & 246 条金标）**：
   - 确认走 **路径 A**：由工作台 / LL 侧自备独立测试用 DeepSeek / Kimi 账号并配置模型商侧账号消费限额，**不要求贵方外发生产 Key，也不要求贵方新增 OpenAI 兼容层**。【已确认】
   - 贵方提出的 **6 项验收合同缺陷已在我方全部修复、补齐回归单测并完成 Serving 门禁接线**（明细见 §2）。请在复核无异议后冻结验收合同，并启动 **246 条 60 主题分层金标** 正式标注（5–8 个工作日）与本周承诺的 **API1/API2 合同摘要 + 合成 fixture + 金标 schema/规程/自检断言清单**。
2. **TODO 2（公开采集 DIH & 买家问答 D08）**：
   - **D08 竞品页买家问答**：采纳贵方建议，**测试期竞品页 Q&A 暂不采集**，仅用自家客服工单（D18）+ 购前评论做问答缺口分析。【已确认】
   - **4 类公开源与耗时限流**：接受贵方顺序——先收 DIH Owner「2 个工作日内四源能力状态表」，再发起一次**单 ASIN 受控实测**获取真实耗时与限流回执，不凭常量做承诺。
   - **我方消费链已补齐骨架**：已新增租户隔离表 `collection_jobs` 与入库消费接口 `GET /api/v1/workbench/collections/jobs`、`POST /api/v1/workbench/collections/ingest`（含 PII 脱敏双检与幂等去重），拿到 DIH 实测回执即可直接消费入库。
3. **TODO 3（AD-Growth 广告数据）**：
   - 书面接受贵方 **降级方案 A**：测试期先收 **0.5–1 人日「七字段差距表」+ 一次性、单店、明确窗口的脱敏快照**（附 manifest：店铺/窗口/粒度/文件 SHA/接收主体），工作台侧独立承担消费隔离与再脱敏；按日多租户管线不纳入本轮验收，后续按需另立项或走卖家 CSV 上传。【已确认】
4. **数据边界与公开仓库（§5）**：
   - 仓库可见性当前暂不变动（LL 拍板「暂不」），后续如调整可见性或清理 `vendor/ai-nlp-voc` 保留范围将另行同步。
   - 已在 `docs/engineering/A7_金标基线.md` 显式补齐源提交 SHA（`a103c8e6853b522ce62047c4212df16ed1f5f0ae`）、逐文件 SHA-256 及剔除全部 `data_source == 'zendesk'` 行（500→435、168→125）的派生过滤规则（注：`vendor/README.md` 此前已有记录，本次同步写入 A7 基线文档确保可复现）。

---

## 2. 贵方 §3 六项验收合同修复对照表（已全部落地）

| # | 贵方要求 | 我方修复位置与实证结果 |
| --- | --- | --- |
| **1** | **主题层不再对失败调用缩减分母，并修正单测** | `backend/nlp/golden_eval.py`（`_tag_scores` / `evaluate`）：凡带主题金标的行全部保留在召回与 `exact_match` 分母，失败预测按空集计且 `exact_match` 计 0，精确率分母仍用预测实例数，新增顶层 `coverage` 门禁（默认 ≥ 0.90）。`backend/tests/test_golden_eval.py` 已修正原单测并直接固化贵方 **246 行复算用例**（3×82、每类 67 对 + 15 失败 → 主题召回精确为 `0.8171`，绝不虚报 `1.0`）。 |
| **2** | **显式必验主题集、最低支持量对齐 30、零预测不静默消失** | `backend/nlp/golden_eval.py`：默认 `min_tag_support` 从 `5` 调整为 `30`（对齐 PRD 8.1）；支持 `--required-themes` 必验主题集；必验或金标 ≥ `min_tag_support` 但模型 0 预测的主题显式标记 `gate_status = "failed_zero_prediction"` 并判不通过；样本不足 30 的非必验主题显式标记 `gate_status = "unverified"` 并列入 `unverified_tags`，绝不静默消失。 |
| **3** | **CLI 总体裁决、非零退出码与严格输入校验** | `backend/nlp/golden_eval.py`：新增 `GoldValidationError` 拒绝空文件、重复 `review_id`、非法 `sentiment`/`proxy_nps` 枚举、及 `--strict-closed-set`/`--prd-gate` 下的 60 闭集外标签；输出顶层 `passed` 与 `failure_reasons`，校验错退出码 `2`，门禁未过退出码 `1`，通过退出码 `0`。补齐全部 6 个回归边界单测（空文件、重复 ID、目录外标签、非法枚举、全失败、零主题预测）。 |
| **4** | **补齐 PRD 8.1 两个未测指标（首要主题说中率 & 双人仲裁前 κ）** | `backend/nlp/golden_eval.py` 与 `backend/nlp/openai_predictor.py`：`GoldItem` 与模型提示词/解析新增 `first_theme`（`golden_first_theme`）与双人仲裁前独立判断 `annotator_a` / `annotator_b`；独立计算 `first_theme` 整体说中率（≥ 0.80 通过、< 0.60 标记 `vetoed=true`）与 `inter_annotator` 仲裁前 Cohen κ（≥ 0.61）；新增独立 `prd_three_layer_gate` 区块，缺字段时报告 `incomplete_gold_schema` 且 `passed=false`，绝不把情感/NPS 伪装成 PRD 三层通过。 |
| **5** | **移除关键词冒充模型计数，并完成评测与 Serving 独立审批绑定** | `backend/nlp/tagger_router.py`：**彻底删除** `_default_model_scorer` 关键词打分器，无真实 scorer 时默认 fail-closed 抛 `ModelScorerNotConfiguredError`。新增 `backend/nlp/serving.py` 与管理员接口 `POST /api/v1/workbench/tagging/run`：复用同一套 `OpenAICompatiblePredictor` 与 60 主题目录，必须同时满足独立审批开关 `VOC_REAL_TAGGER_ENABLED=true` + 通过 `prd_three_layer_gate` 且 5 项指纹（`provider`/`model`/`prompt_sha256`/`catalog_version`/`catalog_sha256`）完全一致的评测回执，才允许写 `is_countable=1`，不由评测脚本自动授予。 |
| **6** | **修正预算停止口径、自定义单价、`--out` 建目录与密钥命令示例** | `backend/nlp/openai_predictor.py`：明确 `budget_guard_mode = "stop_before_next_call_after_cap"`（超预算后下一次请求前停止，叠加模型商后台限额），支持 `--input-usd-per-1m`/`--output-usd-per-1m` 并在未显式传单价时标 `pricing_is_estimated=true`。`golden_eval.py` 自动创建 `--out` 父目录。所有文档命令已改用 `--api-key-env <变量名>`，零密钥出现在命令行前缀。 |

### 另 3 处同步清理（§3.7）
- **金标 Provenance**：已写入 `docs/engineering/A7_金标基线.md`（源提交 `a103c8e6`、两份金标及 `themes_60_core.json` 的完整 SHA-256、剔除 Zendesk 行规则）。
- **数据集统一注册表**：新增 `backend/core/dataset_registry.py`（及接口 `GET /api/v1/workbench/datasets`），将 D01–D34 规范数据集编号、归属系统、真实消费者模块、状态与历史别名收口到唯一注册表，并与看板任务编号（如任务 D13/D15/D16）明确区分；单测强制校验零重复 ID 且所有消费者模块真实存在。
- **就绪态表述**：已将联调文档统一修正为「已实现、待接真实服务验收」。

---

## 3. 请贵方下一步确认与排期

请周健侧与 DIH Owner 复核本回执与最新提交后，推进以下 4 项交付：
1. **本周交付（无需额外授权）**：
   - API1 / API2 裁剪式合同摘要 + 全合成 fixture；
   - AD-Growth 七字段差距表 + 一次性单店脱敏快照交付清单说明；
   - 246 条金标的 **schema（含 `golden_first_theme`、`annotator_a_first_theme`、`annotator_b_first_theme`、`golden_labels`）、分层抽样规则、双人标注规程与交付自检断言清单**。
2. **DIH Owner（2 个工作日内）**：
   - 输出 4 类公开源逐项能力状态表，并约定 **单 ASIN 受控实测** 窗口以产出耗时与限流实测回执。
3. **246 条 60 主题分层金标正式启动（合同冻结后 5–8 个工作日）**：
   - 按双人独立标注 + 脱敏出口链 + 人工隐私复核签署交付；我方收到后立即用自备测试模型账号跑 `--strict-closed-set --prd-gate` 出具正式门禁回执。
