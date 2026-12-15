# Reddit VOC — 品牌舆情监测与 AI 数据分析系统

为 Momcozy 品牌提供 Reddit 社区的用户声音（Voice of Customer）全链路监测：从每日数据自动采集、AI 翻译分析，到多周期业务报告生成与多渠道分发，形成可追溯、可复算的产品决策数据基础。

---

## 解决什么问题

品牌在海外 Reddit 社区每天产生大量用户讨论——产品体验、竞品对比、购买决策。这些讨论分散在上万条帖子中，人工跟踪成本极高，且容易遗漏关键信号。

本系统将这一过程自动化、结构化：

- **自动采集**：每日定时抓取 Momcozy 及相关竞品在 Reddit 的帖子与评论
- **AI 翻译与分析**：DeepSeek 驱动的中文翻译 + 语义分析，将英文讨论转化为可读的业务洞察
- **多周期报告**：日报 / 周报 / 月报自动生成，覆盖品牌健康、竞品动态、用户画像、产品反馈
- **可信分发**：多门禁校验链，确保每条推送给业务方的数据都经过翻译质量、跨页一致性、数字口径的验证

---

## 核心能力

### 数据采集
- 每日 07:00（北京时间）定时触发，抓取指定子版块的最新帖子与评论
- 支持品牌关键词 + 竞品关键词的复合召回策略
- 历史数据回填与增量更新

### AI 翻译与分析
- DeepSeek 大模型驱动，标题 / 正文 / 评论全量中文翻译
- 受保护实体（品牌名、型号、数字）的占位符保护机制，确保翻译不篡改关键信息
- 独立语义复核门禁：翻译失败或语义不一致时，整份报告阻断，不回退到低质量替代方案

### 报告生成
| 报告类型 | 周期 | 核心指标 |
|---|---|---|
| 日报 | 每日 | 新增帖子数、评论数、品牌提及、情感倾向、高亮帖子 |
| 周报 | 每周 | 周趋势、同环比、品牌健康四维度评分、竞品排名 |
| 月报 | 每月 | 月度总结、产品线分析、用户画像分布、关键发现 |

### 分发与通知
- 飞书 / 钉钉双通道推送，支持 primary + secondary 独立幂等发送
- 推送失败自动红卡告警，30 分钟内通知
- 部分送达状态可追踪，禁止自动重复发送

### 质量保障
- **四层门禁**：翻译质量 → 语义一致性 → 数字口径 → 发布完整性，任一失败即阻断
- **原子发布**：失败构建对线上零字节改动，不产生混合代际的脏数据
- **跨页一致性**：仪表盘各页面展示的同一指标数字可追溯、可复算
- **失败可见**：定时任务异常时，红色告警卡片点名失败步骤，页面不静默展示旧结论

---

## 技术架构

```
Reddit API / Apify          DeepSeek API             飞书 / 钉钉
      │                         │                       │
      ▼                         ▼                       ▲
┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────────────────┐
│ 数据采集  │──▶│ AI 翻译   │──▶│ 报告生成  │──▶│ 多通道分发         │
│ Collector │   │ Pipeline │   │ Reporter │   │ Distributor      │
└──────────┘   └──────────┘   └──────────┘   └──────────────────┘
      │              │               │                  │
      ▼              ▼               ▼                  ▼
┌─────────────────────────────────────────────────────────────────┐
│                        门禁与校验层 (Gate & Validation)           │
│  翻译门禁 │ 语义门禁 │ 数字口径门禁 │ 发布前置检查 │ 新鲜度监控    │
└─────────────────────────────────────────────────────────────────┘
      │
      ▼
┌─────────────────────────────────────────────────────────────────┐
│                    数据存储 (SQLite + JSON + 静态站点)            │
└─────────────────────────────────────────────────────────────────┘
```

- **后端**：Python 3.12，模块化 CLI 命令，SQLite 数据存储
- **前端**：React + TypeScript，静态站点发布
- **部署**：腾讯云 + Docker + Nginx
- **调度**：launchd 定时任务（北京时间 07:00 采集 / 08:00 报告）
- **测试**：pytest（后端）+ vitest（前端），provider-free 离线测试全覆盖

---

## 文档索引

| 文档 | 说明 |
|---|---|
| [`PROJECT_STATUS.md`](PROJECT_STATUS.md) | 当前项目状态与执行交接（证据截止 2026-08-25） |
| [`docs/v2/GOAL.md`](docs/v2/GOAL.md) | V2.0 目标定义：北极星、11 项 KPI 记分卡、闭环定义 |
| [`docs/v2/V2-PLAN.md`](docs/v2/V2-PLAN.md) | V2.0 执行方案：五波推进、六车道问题分布、105 张票据 |
| [`docs/v2/TICKETS.md`](docs/v2/TICKETS.md) | 完整票据清单与状态跟踪 |
| [`docs/history/README-202607.md`](docs/history/README-202607.md) | 2026-07 历史运维记录（采集、翻译、部署、backfill 详情） |

---

## 快速开始

### 环境要求

- Python 3.12+
- Node.js 18+
- SQLite 3

### 运行全部测试

```bash
.venv/bin/python -m pytest -q
```

### 本地日报流程（dry-run，无外部调用）

```bash
REDDIT_VOC_RUN_ID=local_acceptance \
REDDIT_VOC_DATABASE_PATH=data/reddit_voc_local_acceptance.sqlite3 \
REDDIT_VOC_OUTPUT_DIR=outputs \
REDDIT_VOC_LOG_DIR=logs \
scripts/run_local_daily_dry_run.sh
```

### 查看运行状态

```bash
PYTHONPATH=src python3 -m reddit_voc.cli status-summary \
  --database data/reddit_voc_local_acceptance.sqlite3 \
  --run-id local_acceptance
```

---

## 环境变量

生产运行需要以下环境变量（不得写入仓库文件）：

| 变量 | 用途 |
|---|---|
| `TIKHUB_API_KEY` | TikHub Reddit API 密钥 |
| `REDDIT_VOC_ENABLE_TIKHUB=1` | 启用 TikHub 采集 |
| `REDDIT_VOC_TRANSLATION_MODE=deepseek` | 启用 DeepSeek 翻译 |
| `REDDIT_VOC_ENABLE_DEEPSEEK_TRANSLATION=1` | DeepSeek 调用开关 |
| `REDDIT_VOC_ENABLE_DINGTALK_LIVE_SEND=1` | 钉钉发送开关 |
| `DINGTALK_WEBHOOK_URL` | 钉钉机器人 Webhook |
| `REDDIT_VOC_ENV_FILE` | 指向生产环境变量文件路径 |

所有密钥文件建议存放于 `~/.reddit-voc/secrets/`，权限 `600`。

---

## License

Private. All rights reserved.