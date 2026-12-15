# vendor/ 第三方参考资料说明

本目录收录 5 个仓库中对“客户声音工作台”有用的内容。五个仓库均来自 GitHub 用户 zjgulai，所有者已授权复制有用内容。文件保持源仓库中的相对路径，仅供参考与数据导入，不参与工作台的构建、测试或 CI：

- 前端 `frontend/tsconfig.json` 只包含 `frontend/src`，不会编译本目录下的 `.ts/.tsx`。
- 后端 CI 只在 `backend/tests` 中发现测试；本目录下没有 `test*.py` / `conftest.py`。
- 源仓库中的 `package.json` 已改名为 `package.json.ref`，避免被 npm 或 CI 识别。
- 大部分 Python 脚本按源仓库目录结构写死了相对路径（例如 `PROJ_ROOT/data/delivery/tables`），直接运行前需要调整路径；建议只借用其中的规则与映射。

## 1. lute_voc_insight_center

- 来源：https://github.com/zjgulai/lute_voc_insight_center
- 克隆时提交：`ca087e8`
- 内容：母婴跨境 VOC 数据产品（40 国 × 10 品线，TOP20 深挖，TOP10 平台入口）。
- 许可证：见 `lute_voc_insight_center/LICENSE`。

| 复制的路径 | 内容 | 工作台用途 |
|---|---|---|
| `tools/collect/*.py`、`tools/collect/README.md` | P0–P4 采集流水线：Amazon 1–2 星 URL 生成、社区/Reddit/YouTube/竞品 DTC URL 生成、Trustpilot/DTC/Okendo 解析入库、评论结构化、SEG 画像匹配、质量打分与审核工作单、四维汇总回卷；`competitor_registry.py` 竞品品牌注册表 | B4 适配器 |
| `tools/collect/input/_sample_batch.json` | 评论批次 JSON 样例（结构化字段） | B4 适配器（字段映射） |
| `tools/collect/output/*.csv`、`*.txt`（不含日志） | 生成的采集 URL 清单、质量报告、审核队列样例 | B4 适配器（采集入口样例） |
| `tools/cleaning/*.py` | 清洗规则：国家名→ISO、品线/平台类型/品牌标准化映射、痛点细分正则规则、DTC 垃圾数据修复 | B4 适配器（清洗与去重）、主题体系 |
| `tools/analysis/*.py` | 品线洞察生成（吸奶器、喂养电器） | 主题体系 / 分析方法 |
| `tools/export_viz_json.py`、`tools/validate_viz_dataset.py` | CSV → 看板 JSON 导出与校验 | 参考 |
| `data/delivery/tables/*.csv`（不含 `dim_voc_negative_extract.csv`） | 国家×品线配置、TOP10 平台入口、P1 搜索手册、区域 cluster 策略、价格敏感度、国家×品线画像、客群矩阵、信息源质量分层、TOP20 国家洞察、VOC 汇总 | 模板 2 数据 |
| `data/delivery/TOP20二次升级试点_工作簿/*.xlsx` | TOP20 二次升级试点工作簿（US/UK、DE/FR/AU） | 模板 2 数据 |
| `reports/*.md` | 品线洞察报告样例 | 报告结构样例 |
| `app/dashboard/backend/` | FastAPI 看板后端：国家、洞察、机会、研究缺口、ETL、QA 服务 | 参考（后端服务拆分思路） |
| `app/dashboard/frontend/`（不含 lock 与大 JSON） | Next.js 看板页面与图表组件（热力矩阵、知识图谱、加权词云、负面 VOC、平台、TOP20 等） | 参考（图表组件思路，不并入 `frontend/src`） |
| `app/dashboard/frontend/public/data/` 中的 `viz_country_insight.json`、`viz_opportunity.json`、`insight_*.json` | 国家洞察与机会数据（JSON） | 模板 2 数据 |

未复制：

- `tools/collect/output/raw_trustpilot/`、`tools/collect/output/raw_dtc/`：原始评论抓取文本，包含评论者昵称等个人信息。
- `data/delivery/tables/dim_voc_negative_extract.csv`（约 19 MB）、`data/delivery/viz_opportunity_internal.json` 与 `app/dashboard/frontend/public/data/viz_opportunity_internal.json`（约 17 MB）、`viz_dataset.json`（约 18 MB）：超过 2 MB。需要负面明细时请回源仓库读取。
- `tools/cleaning/output/*_log.txt`、`tools/collect/output/*_log.txt`：运行日志。
- `tools/test_backend.py`、`tools/milestone5_check.py`：源项目自测脚本，且文件名会被测试发现规则匹配。
- `app/dashboard/frontend/package-lock.json`、`.github/workflows/`、`.gitignore`：lock 文件与 CI 配置。

## 2. VOC

- 来源：https://github.com/zjgulai/VOC
- 克隆时提交：`33ebaf5`
- 内容：Momcozy 喂养电器 E2E 洞察报告工作区（六源交叉验证：Amazon VOC、Meta 社媒、Meltwater、经营数据、市场研究、竞品 VOC）。

| 复制的路径 | 内容 | 工作台用途 |
|---|---|---|
| `AGENTS.md`、`html_report/AGENTS.md` | 报告写作规范（每模块结论句、禁用模糊措辞、`【推断：需XX数据验证】` 标注、ECharts 防溢出规范、配色） | 主题体系 / 报告规范 |
| `html_report/*.md` | 叙事逻辑（E2E V3 终版、洞察链路）、六源整合与矛盾确认清单、Meltwater 对比、社媒 VOC 深度分析、全品类扩展版分析、综合洞察报告 | 分析方法、报告结构样例 |
| `html_report/VOC喂养电器E2E洞察报告_V5.html` | 主报告 V5（34 sections，ECharts） | 报告结构样例 |
| `html_report/VOC用户需求深潜与痛点机会报告.html`、`VOC竞品格局与用户口碑分析报告.html`、`VOC产品机会挖掘与企划方案报告.html` | 分专题报告 | 报告结构样例 |
| `html_report/report_data.json` | 报告图表数据源样例 | 参考 |
| `docs/methodology.html`、`docs/strategy.html`、`docs/index.html` | 工作流方法论、策略页、报告库首页 | 分析方法 |
| `docs/reports/stage*.html` | 分阶段报告（竞品、用户需求、机会、产品定义、网站 SEO、六视图视频） | 报告结构样例 |
| `docs/订单数据验证需求清单.md` | 订单数据验证需求 | 参考（数据需求清单） |

未复制：

- `docs/reports/imgs/*.jpg`、`docs/reports/video-product-demo.mp4`：图片与视频。
- `docs/reports/e2e-v5.html`：与 `html_report/` 中的 V5 重复。
- `html_report/` 中的 V3、V4、全链路深度分析、合并版、超级产品定义、六视图视频方案、网站 SEO 方案等历史或非 VOC 主题版本：与已复制内容重复度高。
- `html_report/temp_body.html`、`temp_header.html`、`_echarts_test.html`：临时文件与测试页。
- `memory_chat/MEMORY.md`：Agent 会话记忆，内容为项目过程记录，不是可复用资料。
- `script/`（`build_site.py`、`strip_emoji.py`）：站点构建与去 emoji 小工具，与工作台无关。
- `docs/product.html`、`docs/execution.html`：产品与落地执行页，与 VOC 分析关系较弱。

## 3. VOC_world_lute

- 来源：https://github.com/zjgulai/VOC_world_lute
- 克隆时提交：`192123a`
- 内容：面向目的国 VOC 舆情分析的 React + TS 可视化站点（国家画像、TOP20 国家、区域 cluster、平台入口、P1 搜索清单）。

| 复制的路径 | 内容 | 工作台用途 |
|---|---|---|
| `src/data/generated/*.ts`、`src/data/vocData*.ts` | 由 Excel 生成的国家、平台、客群、品线、总览静态数据 | 模板 2 数据 |
| `src/types/index.ts` | 上述数据的 TS 类型定义 | 模板 2 数据（字段结构） |
| `scripts/excel_to_vocdata.py`、`scripts/excel_field_mapping.md` | Excel → TS 同步脚本与中文列名 → 英文字段映射 | 模板 2 数据、B4 适配器（字段映射） |
| `src/sections/*.tsx` | 国家、TOP20、Cluster、平台入口、P1 搜索、信息源质量、客群、品线、总览页面 | 参考（报告页面结构） |
| `src/components/insights/*.tsx`、`src/lib/insightText.ts` | 热力矩阵、知识图谱、加权词云、洞察说明卡 | 参考（图表组件思路） |
| `src/App.tsx`、`src/components/Sidebar.tsx` | 页面组织与导航 | 参考 |
| `package.json.ref` | 原 `package.json`（依赖清单参考：Recharts、Radix UI 等） | 参考 |

未复制：

- `src/components/ui/`：shadcn/ui 通用组件模板，无业务内容。
- `package-lock.json`、`components.json`、`eslint.config.js`、`postcss.config.js`、`tailwind.config.js`、`tsconfig*.json`、`vite.config.ts`、`index.html`、`src/main.tsx`、`src/index.css`、`src/App.css`、`src/hooks/`、`src/lib/utils.ts`、`info.md`、`.github/`：构建配置、lock 文件与脚手架文件。

## 4. Reddit_VOC

- 来源：https://github.com/zjgulai/Reddit_VOC
- 克隆时提交：`5b48fbe`
- 内容：Momcozy Reddit 品牌舆情监测系统（采集 → 清洗去重 → 翻译 → 打标 → 指标 → 画像 → 日/周/月报）。后端为 Python 包 `src/reddit_voc/`。
- 复制方式：本地只读克隆，137 个文件。

| 复制的路径 | 内容 | 工作台用途 |
|---|---|---|
| `src/reddit_voc/models.py`、`adapters.py`、`collector.py`、`apify_collector.py`、`archive_collector.py`、`tikhub.py`、`permalink.py`、`raw_artifacts.py`、`comment_refresh.py`、`comment_repair.py`、`content_entity.py`、`storage.py`、`time_window.py`、`rates.py`、`search_config.py`、`exporter.py` | Reddit 采集适配器（RSS/JSON、Apify、TikHub、归档）、帖子与评论数据模型、permalink 规范化去重、sqlite 存储、时间窗口与速率 | B4 适配器（字段映射、清洗去重） |
| `src/reddit_voc/keywords.py`、`analyzer.py`、`brands.py`、`brand_binding.py`、`product_entity_resolution.py`、`product_tag_context.py`、`tag_dictionary.py`、`reddit_semantic_predicates.py`、`intent_slots.py` | 关键词与品牌识别、产品实体解析、标签字典加载与语义谓词打标规则 | 打标 / 主题模型 |
| `src/reddit_voc/translation_pipeline.py`、`deepseek_client.py` | DeepSeek 翻译与语义校验流水线（密钥从环境变量读取） | 打标（LLM 调用参考） |
| `src/reddit_voc/v3_*.py`（voc_facts、atomic_facts、closed_set_facts、indicators、persona_inference、storylines、content_integrity、canonical_identity、canonical_fusion、metric_eligibility、periodized_metrics、brand_health、reporting_periods、casebook）、`site_aggregates.py` | V3 事实层：原子事实、闭集信号、指标计算与资格判定、画像推断、故事线、品牌健康度、分期统计、案例库 | 分析方法、主题体系 |
| `src/reddit_voc/daily_report.py`、`report_contracts.py`、`golden_answers.py`、`agents/` | 日报生成、报告契约、金标答案校验、多 Agent（竞品雷达、内容侦察、研发 VOC） | 报告结构、评测 |
| `config/brands.json`、`keywords.yaml`、`subreddits.yaml`、`translation_terms.json`、`source_selection/`、`source-batch/`、`backfill/momcozy-search-profile-v2-candidate-20260714.json` | 品牌、关键词、Subreddit 清单与检索配置 | B4 适配器（采集入口） |
| `config/tagging/reddit-semantic-predicates-v1/v2.json`、`config/analytics/reddit-voc-*-v1.json`、`config/personas/`、`config/product_entities/` | 语义谓词打标规则、指标注册表、指标资格、闭集信号、内容完整性规则、画像人群、产品实体台账 | 打标 / 主题模型 |
| `config/prompts/deepseek-*.txt` | 翻译与语义校验提示词 | 提示词 |
| `config/schemas/reddit-voc-source-manifest-v1.schema.json` | 数据源清单 JSON Schema | B4 适配器 |
| `dim_tag_v6.3_final.csv` | 标签字典 v6.3（tag_id、中英文名、定义、AIPL 节点、主题、情感、Proxy NPS 角色、关键词、品线等） | 主题体系 / 打标 |
| `data/reference/reddit-voc-v3/` | 画像维表、指标注册表、指标×标签映射、指标×故事线矩阵、VOC 洞察故事线 | 主题体系、分析方法 |
| `quality/*.json` | Echo Agent 金标问答集与用例、周期报告海报金标 | 金标 / 评测集 |
| `docs/analysis/reddit-tag-semantic-audit-20260714/`、`reddit-tag-repair-20260714/`、`reddit-tag-repair-v2-20260714/` | 标签语义审计抽样、人工评审决策与修复报告 | 金标 / 评测集 |
| `docs/prd/DATA-MODEL-v1.md`、`STORAGE-MODEL.md`、`docs/adr/ADR-003`、`ADR-004`、`docs/workflows/`（2 篇）、`docs/reddit-voc-*.md`（5 篇） | 数据模型、存储模型、双通道采集、统一事实层、采集融合流程、数据契约、关键词与 Subreddit 扩展方案、产品方案 | 分析方法、B4 适配器 |
| `docs/superpowers/specs/`（3 篇） | 证据画像、真实报告、V2 报告总览/案例/画像设计 | 报告结构样例 |
| `ref/product/*.md`、`ref/UI/REDDIT_FIELD_MAPPING.md`、`ref/UI/momcozy-reddit-workbench/design/PRD_v2.md`、`ref/wct/`（3 篇） | 舆情分析方法文章、报告分析方案、Reddit 字段映射、工作台 PRD | 分析方法、B4 适配器（字段映射） |
| `ref/UI/momcozy-reddit-workbench/test-fixtures/public-data-20260723/files/data/reddit-voc/` 中的 `current/{daily,weekly,monthly}.json`、`report-index.json`、`manifest.json`、`insights.json`、`quarter-insights.json`、`personas.json`、`casebook.json`、`brand-health.json`、`aggregates-public.json`、`tag-dictionary-public.json` | 公开版日/周/月报、洞察、季度洞察、画像、案例库、品牌健康度与公开标签字典 JSON | 报告结构样例 |
| `tests/fixtures/reddit_*.{xml,json}` | Reddit RSS / listing / thread JSON 小样本（作者为 `sample-author` 等占位值） | B4 适配器（字段映射） |
| `README.md`、`Reddit_VOC_Monitoring_Plan.md`、`analysis-reddit-voc-flow-first-principles-draft-20260707.md` | 项目说明、监测方案、流程第一性原理分析 | 分析方法 |

未复制：

- `ref/UI/.../comments-public.json`（约 35 MB）、`posts-public.json`（约 8 MB）、`persona-atomic-facts.jsonl`（约 23 MB）、`persona-tags.json`（约 6 MB）：超过 2 MB，且是帖子/评论级明细。
- `ref/UI/.../history/` 下 40 个历史日/周/月报 JSON：与 `current/` 结构相同。
- `docs/analysis/momcozy-historical-collection-audit-20260714/`（3210 个文件）及其他分析目录：历史回填审计回执，体量大，复用价值低。
- `dim_tag_v6.3_candidate.csv`：与 final 同为 1.8 MB 的候选版本。
- `src/reddit_voc/` 中的发布、回滚、回填、飞书/钉钉投递、CLI 模块（`release_*`、`backfill_*`、`feishu_*`、`dingtalk.py`、`cli.py` 等）与 `scripts/`、`prod-engine/`、`webapp/`、`tools/`：运维与发布流水线，与工作台无关。
- `tests/test_*.py`、`tests/agents/`：测试文件。
- `config/systemd/`、`launchd/`、`production/`、`ci/`、`*-lock.json`、`report/*.env.example`、`.env.example`、`.github/`、`.kiro/`、`.codex/`、`.claude/`、`.omc/`、`uv.lock`：部署配置、锁文件、Agent 过程记录。
- `ref/UI/` 中的截图 PNG、`momcozy-reddit-workbench/src/`、`package-lock.json`、`ref/wct/` 其余 Reddit 营销运营文章、`reports/`（项目成果与日报）、`docs/v2/`、`docs/superpowers/plans/`：图片、前端源码、与 VOC 分析无关或为过程文档。

## 5. ai-nlp-voc

- 来源：https://github.com/zjgulai/ai-nlp-voc
- 复制时提交：`a103c8e`（完整 SHA `a103c8e6853b522ce62047c4212df16ed1f5f0ae`）
- 内容：母婴 VOC 自动打标平台（多源评论 → 标签字典 v6–v7.6 → LLM 打标 → 金标评测 → Proxy NPS / SPU-VSI 评分 → Superset 看板）。
- 复制方式：`git clone`（含 `--filter=blob:none --depth 1`，以及 `http.version=HTTP/1.1`）连续失败（`Error in the HTTP2 framing layer`、`Empty reply from server`），仓库总体积约 1 GB。改用 `gh api repos/zjgulai/ai-nlp-voc/git/trees/<sha>?recursive=1` 获取文件清单，再用 `gh api .../contents/<path>?ref=<sha>` 逐个下载所选的 354 个文件。本地没有该仓库的克隆。

| 复制的路径 | 内容 | 工作台用途 |
|---|---|---|
| `tests/service/fixtures/voc_dictionary_v76_evaluation_source.csv` | 标签字典 v7.6 精简版（约 4785 个标签：tag_id、中英文名、定义、关键词、生命周期、合并去向、作用域）；完整版超过 2 MB 未复制 | 主题体系 / 打标 |
| `configs/tag-dictionaries/production-dim-tag-v6-manifest-stable-20260806.csv` | 生产标签字典 v6（3163 个标签，含品牌提及标签、AIPL、主题、情感、风险等级、品线） | 主题体系 / 打标 |
| `configs/tag-dictionaries/README.md`、`SPU-VSI-v1-标签字典契约.md`、`spu-vsi-*-policy-v1.json`、`theme_v66_to_v70_mapping.json`、`releases/README.md`、`releases/voc-v7.6-final/`（README、release-manifest、evidence 中的 gold-alias、hit-set、sample-conformance、index）、`releases/voc-v7.5.1-final/evidence/gold-*.json` | 字典契约、版本发布清单、主题映射、金标评测结果与别名映射 | 主题体系、评测 |
| `deploy/voc-nps-service/dictionaries/dim_voc_sentiment_v1.csv`、`dim_brand.csv`、`dim_persona_v1.csv`、`README.md` | 5 级情感字典（含触发词、排除信号）、品牌维表（8328 个品牌）、画像维表 | 情感模型、B4 适配器（品牌标准化） |
| `research/03-数据资产/golden_set_500_consensus.jsonl`、`golden_set_human149.jsonl` 及两个 `*.summary.json` | 金标集：DeepSeek/Kimi 双模型共识金标（435 条）与人工复核金标（125 条），含原文、模型预测、金标标签、整体情感、Proxy NPS、分歧原因 | 金标 / 评测集 |
| `drafts/yewu-gold-review-sheet-v3-confirmed.csv` | 业务方确认的标签金标评审表（448 个标签，合成文本、期望标签与 NPS、裁决意见） | 金标 / 评测集 |
| `research/04-输出结果/03-审计报告/phase5_eval_*`、`phase6_d6_golden_consensus.md` | 打标结果在 v0、人工、共识金标上的评测报告 | 评测 |
| `src/voc_dictionary/`（含 `pii.py`、`sentiment.py`）、`src/prompt_enhancer/`、`src/voc_nps_service/`（core、contracts、api）、`src/voc_source_lanes/meltwater/` | 字典候选选择、PII 处理、情感规则、提示词增强（字段选择、分层加载、token 预算）、Proxy NPS 打标服务、Meltwater 源门禁与金/银标 | 打标模型、提示词、PII 处理 |
| `src/voc_labeling_service/`（contracts、quality、ports、ingest 中的 normalizer/parsers/pii_policy、worker 中的 normalizer/pipeline/provider_adapter、spu_vsi 中的 scoring/aggregation/quality_diagnostics） | 打标服务的输入输出契约、质量门禁、输入解析与 PII 策略、打标流水线、SPU-VSI 评分 | 打标模型、B4 适配器 |
| `research/02-脚本工具/`（01-标签进化 至 07-LLM引擎，仅 `.py`、`.md`、`sql/`） | 通用标签打标器、ABSA、负面缺陷挖掘、主动学习、NPS 校准、品线分类、LLM 打标/共识/质量门禁、金标抽样与人工标注 CLI、评测套件、诊断工具 | 打标模型、评测 |
| `research/01-设计文档/`（README、02 工作流设计、03 自动打标调研、04 NPS 校准方法、10 用户画像整合、11 数据采集需求、12 工作台设计参考、15 VOC 方法学参考） | 统一标签树、指标-标签矩阵、自动打标调研、NPS 校准、画像与 AIPL、数据采集需求、工作台功能差距分析、SGCS 标签设计与质量标准 | 分析方法、主题体系 |
| `knowledge/skill-cards/`（45 篇） | VOC/NLP 方法卡片（ABSA、Kano、NPS 驱动、主动学习、弱监督、社媒采集手册等） | 分析方法 |
| `docs/data-ingestion/` | 数据接入总方案与 10 个数据源 SOP（Amazon、Trustpilot、Zendesk、Meltwater、Reddit、Facebook、Instagram、TikTok、舆情、TikHub） | B4 适配器（字段映射、清洗） |
| `docs/architecture/architecture-voc-labeling-logic-and-methods-current-stable.md`、`architecture-voc-tag-dictionary-version-current-stable.md`、`docs/workflows/`（8 篇）、`docs/product/`（2 篇）、`docs/reference/`（2 篇）、`docs/reports/`（字典诊断、平台覆盖、金标证据、v7.6 验收）、`docs/tag-field-completeness-guide.md`、`docs/superpowers/plans/2026-07-13-voc-labeling-rest-api/`（API 契约、字典发布与质量、安全隐私、OpenAPI 草案、调用指南） | 打标逻辑与方法、字典版本、打标 SOP/规范、质量评测流程、新数据接入 SOP、TikHub/Meltwater 采集方案、金标标注流程、打标 API 设计 | 分析方法、打标模型 |
| `configs/auto-labeling/`、`configs/voc/`、`configs/voc-labeling-service/*.yaml` | 打标评测台账模板、泛化标签特异性策略、指标注册表、全量打标配置、数据源通道映射、平台分类 | 打标、B4 适配器 |
| `.claude/rules/*.md`、`.claude/skills/voc-week-retro/` | 打标与字典的不变量规则、VOC 证据陷阱 | 分析方法 |
| `README.md`、`AGENTS.md`、`CONTEXT.md`、`pyproject.toml`、`sql/etl_upsert_voc_labeled.sql`、`sql/migrations/009_add_nps_voc_overall_sentiment.sql` | 项目说明、依赖参考、打标结果入库 SQL | 参考 |

未复制：

- `configs/tag-dictionaries/releases/voc-v7.6-final/dictionaries/dim_tag_v7.6_final.csv`（约 7.4 MB）、`dim_tag_v7.6_theme_closed_set.csv`（约 4.4 MB）、`api1/dictionary-release.json`（约 2.3 MB）、`dim_tag_v7.6_final.xlsx`（约 2.6 MB）及各候选版本字典、`mappings/` 中大于 2 MB 的合并候选：超过 2 MB。已用 `voc_dictionary_v76_evaluation_source.csv` 代替。
- `research/03-数据资产/` 中 `amazon-competitor/`、`momcozy/`、`third-party/` 等原始评论数据（约 200 MB）、`golden_set_500.jsonl`（与共识版重复且无金标）、`golden_500_nps_*.jsonl`、`golden_set_500_disagreement_queue.jsonl`、`golden_set_500_kimi_pred.jsonl`：原始数据或中间产物。
- `research/00-归档资料`、`research/04-输出结果`（除评测报告）、`knowledge/papers*`（PDF，约 80 MB）、`presentation/`、`drafts/prototypes/`、`archive/`：归档、论文、演示与原型。
- `deploy/`（除词典）、`migrations/`、`src/voc_labeling_service/` 中的 runtime、jobs、ops、security、Postgres/S3 存储模块：Postgres、MinIO、腾讯云部署相关，与工作台的 sqlite 架构不符。
- `tests/`（除 1 个字典 CSV）、`research/02-脚本工具/07-LLM引擎/tests/`：测试文件。
- `configs/voc-narrative/*.env`、`configs/voc-notifications/*.env.template`、`deploy/voc-nps-service/secrets/`、`requirements.lock`、`uv.lock`：环境变量模板、密钥目录、锁文件。
- `docs/business/*.xlsx`（含 2.9 MB 品线共识版）、`configs/capabilities/`、`configs/tickets/`、`.codex/`、`.claude/skills/gitnexus`、`mas-*`：业务工作簿、内部能力台账与 Agent 工具。
## 安全扫描与脱敏

复制前对所有候选文件扫描了以下模式：`api_key` / `token` / `secret` / `password` / `cookie` / `authorization` 赋值、`AKIA` AWS 密钥、`sk-` 密钥、`ghp_` 等 GitHub token、私钥与 `.pem`/`ssh -i`、邮箱、手机号、IPv4 地址、含用户名的本机绝对路径，以及 `u/` 与 `@` 用户名、CSV 中的作者/昵称列。

结果与处理：

| 文件 | 发现 | 处理 |
|---|---|---|
| `VOC/AGENTS.md` | 部署服务器 IP、SSH 私钥文件的本机路径、服务器登录用户、独立部署域名、服务器目录路径 | 复制后将这些值替换为 `REDACTED`（共 10 处） |
| `lute_voc_insight_center/app/dashboard/frontend/public/data/viz_opportunity.json` | 评论原文中引用的 4 处品牌客服邮箱 | 复制后将邮箱本地部分替换为 `REDACTED`（保留域名） |
| `lute_voc_insight_center/app/dashboard/backend/.env.example` | 外部采集服务 API key 变量名 | 值本来为空，原样保留 |
| `tools/collect/output/raw_trustpilot/`、`raw_dtc/` | 原始评论含评论者昵称 | 不复制 |
| `Reddit_VOC/Reddit_VOC_Monitoring_Plan.md` | 钉钉机器人 webhook 的 `access_token` 值、含本机用户名的绝对路径 | 复制后替换为 `REDACTED`（2 处） |
| `Reddit_VOC/docs/reddit-voc-keyword-subreddit-expansion-plan-20260707.md` | 含本机用户名的绝对路径 | 用户名替换为 `REDACTED`（12 处） |
| `Reddit_VOC/ref/UI/REDDIT_FIELD_MAPPING.md` | 字段映射示例中的 2 个 Reddit 用户名 | 替换为 `u/REDACTED` |
| `Reddit_VOC/tests/fixtures/reddit_thread_browser_json.json` | `author` 字段 | 值本来为 `sample-author` 等占位符，原样保留 |
| `Reddit_VOC/src/reddit_voc/*collector.py`、`tikhub.py`、`deepseek_client.py`、`agents/llm_adapter.py` | API key 参数 | 均从环境变量读取，无硬编码值，原样保留 |
| `ai-nlp-voc/knowledge/skill-cards/Skill-VOC-Social-Media-Collection-Playbook.md` | 数据库明文密码、内网 IP、服务器用户目录、示例 `author` 值，另有 1 处疑似密钥 | 暂不入库：提交前密钥扫描拦截，待负责人确认后替换占位符再提交 |
| `ai-nlp-voc/docs/data-ingestion/VOC-SOP-05-REDDIT.md` | 示例 JSON 中的 2 个 Reddit 用户名（`author`） | 替换为 `REDACTED` |
| `ai-nlp-voc/docs/workflows/workflow-voc-labeling-pipeline-v3.md`、`workflow-voc-labeling-sop-v4.md`、`docs/reports/voc-dictionary-v76-acceptance/OWNER-DECISIONS-20260930.md`、`docs/superpowers/plans/2026-07-13-voc-labeling-rest-api/09-api-calling-guide.md` | 含本机用户名的绝对路径 | 用户名替换为 `REDACTED`（5 处） |
| `ai-nlp-voc/docs/data-ingestion/VOC-SOP-10-TIKHUB.md`、`VOC-DDL-CHECKLIST.md` | 数据库连接命令中的明文密码 | 替换为 `PGPASSWORD=REDACTED`（2 处） |
| `ai-nlp-voc/research/03-数据资产/golden_set_500_consensus.jsonl`、`golden_set_human149.jsonl` | Zendesk 客服工单原文（含客户姓名、邮箱、订单号、电话） | 删除全部 Zendesk 行（500→435、168→125）；其余行中的邮箱、电话样式数字、`u/` 用户名替换为 `REDACTED` |
| `ai-nlp-voc/configs/voc-labeling-service/security-policy.yaml`、`docs/superpowers/plans/2026-07-13-voc-labeling-rest-api/*.md`、`docs/workflows/workflow-tikhub-voc-collection-plan.md` | `Bearer` / `api_key` 字样 | 均为占位符（如 `$API_TOKEN`、`<api-key>`）或字段名，原样保留 |
其余命中均为误报：Python 装饰器（`@router`、`@lru_cache`）、CSS at-rule（`@media`、`@keyframes`）、npm 作用域包名、品牌官方社媒账号（如 `@momcozy`、`@medela`）。未发现真实 API key、token、手机号或 `.env` 文件。复制的 CSV 表头中没有作者、昵称、邮箱、电话列；`voc_summary_persona_flat.csv` 中的“典型原文摘要”为匿名评论摘录。

## 规模

约 22 MB，共 699 个文件（含本 README）。其中前 3 个仓库 208 个文件；Reddit_VOC 137 个、ai-nlp-voc 354 个。
