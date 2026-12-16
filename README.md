# VOC 工作台（客户声音工作台 / Customer Voice Workbench）

Sage 的客户声音工作台：持续采集与计算买家声音，分层呈现重点，钻取到原话与分子分母，出 8 类标准报告，并把结论一键交给 Sage App 的专家执行，再回看口碑效果。

产品边界：Sage App 是主产品；工作台只做“持续算 / 看与钻 / 喂数与验效”。不做聊天、草稿、审批，搜索只做智能查数。

## 目录

| 路径 | 内容 |
| --- | --- |
| `backend/` | Python 3.9 标准库实现的 API、数据库迁移、脱敏、发布门禁、权限、打标路由、分析与报告引擎 |
| `frontend/` | React 18 + Vite 前端，5 个一级导航、8 个页面 |
| `docs/` | PRD、重做方案、线框图、接口选型与入口补丁方案、任务看板 |

## 本地运行

```bash
# 后端（首次启动自动建库并写入虚拟演示数据）
cd backend && python3 run_server.py        # http://127.0.0.1:8787

# 前端（/api 代理到 8787）
cd frontend && npm install && npm run dev  # http://localhost:5173
```

开发令牌只用于本机：`sage_internal_dev_token`。

## 测试

```bash
cd backend && python3 -m unittest discover -s tests -p 'test*.py'
cd frontend && npm run build && npm run check:words
```

`check:words` 检查卖家界面不出现内部编号与禁用词。

无障碍与界面状态（需先启动后端与 `npx vite --port 5179 --strictPort`，并安装 Python Playwright 与 Chromium）：

```bash
cd frontend && npm run check:contrast          # 配色对比度按 WCAG AA 计算
python3 frontend/scripts/a11y_check.py         # axe-core 扫描、键盘与焦点、目标尺寸、十种界面状态
```

## 进度

见 [docs/BACKLOG.md](docs/BACKLOG.md) 与仓库 Issues。
