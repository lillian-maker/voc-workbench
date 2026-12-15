# vendor/ 第三方参考资料说明

本目录收录 3 个只读克隆仓库中对“客户声音工作台”有用的内容。三个仓库均来自 GitHub 用户 zjgulai，所有者已授权复制有用内容。文件保持源仓库中的相对路径，仅供参考与数据导入，不参与工作台的构建、测试或 CI：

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

## 安全扫描与脱敏

复制前对所有候选文件扫描了以下模式：`api_key` / `token` / `secret` / `password` / `cookie` / `authorization` 赋值、`AKIA` AWS 密钥、`sk-` 密钥、`ghp_` 等 GitHub token、私钥与 `.pem`/`ssh -i`、邮箱、手机号、IPv4 地址、含用户名的本机绝对路径，以及 `u/` 与 `@` 用户名、CSV 中的作者/昵称列。

结果与处理：

| 文件 | 发现 | 处理 |
|---|---|---|
| `VOC/AGENTS.md` | 部署服务器 IP、SSH 私钥文件的本机路径、服务器登录用户、独立部署域名、服务器目录路径 | 复制后将这些值替换为 `REDACTED`（共 10 处） |
| `lute_voc_insight_center/app/dashboard/frontend/public/data/viz_opportunity.json` | 评论原文中引用的 4 处品牌客服邮箱 | 复制后将邮箱本地部分替换为 `REDACTED`（保留域名） |
| `lute_voc_insight_center/app/dashboard/backend/.env.example` | 外部采集服务 API key 变量名 | 值本来为空，原样保留 |
| `tools/collect/output/raw_trustpilot/`、`raw_dtc/` | 原始评论含评论者昵称 | 不复制 |

其余命中均为误报：Python 装饰器（`@router`、`@lru_cache`）、CSS at-rule（`@media`、`@keyframes`）、npm 作用域包名、品牌官方社媒账号（如 `@momcozy`、`@medela`）。未发现真实 API key、token、手机号或 `.env` 文件。复制的 CSV 表头中没有作者、昵称、邮箱、电话列；`voc_summary_persona_flat.csv` 中的“典型原文摘要”为匿名评论摘录。

## 规模

约 7.8 MB，共 208 个文件（含本 README）。
