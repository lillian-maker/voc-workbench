# Sage VOC 工作台设计规范

> 本文件是工作台前端全部页面、通用基础组件、抽屉与弹窗的唯一视觉与交互设计依据（Single Source of Truth），底层继承 Stitch `sage_web_new` 品牌基因，并叠加高频 B2B 数据工作台的「去框减噪（De-boxing）」与多视口无裁切铁律。
> 全部令牌同步落盘于 `frontend/src/styles/sage-tokens.css`，任何业务页面严禁硬编码散碎色值、字号、圆角或粗描边。

---

## 1. 底层设计令牌（Design Tokens）

### 1.1 色彩令牌（`frontend/src/styles/sage-tokens.css`）

#### 品牌钢蓝（Brand Steel Blue）
- `--primary: #396397`（主焦点操作按钮、激活复选框、焦点环）
- `--primary-hover: #2F5585`（主按钮悬停态）
- `--primary-active: #284A74`（主按钮按压态）
- `--sage-steel-deep: #2B4C78`（选中导航文字、分段选中文字、次按钮悬停深字）
- `--primary-soft: #EFF5FA`（导航激活底、下拉选中底、轻钢蓝底）
- `--sage-steel-soft: rgba(57, 99, 151, 0.10)`（专家协作轻量提示底）

#### 中性画布与表面（Surfaces）
- `--canvas: #F6F8FB`（全局页面冷灰画布）
- `--surface: #FFFFFF`（主卡片、顶栏、筛选卡、KPI 卡、下拉浮层瓷白底）
- `--surface-subtle: #F7F9FC`（原话内衬浅底、交接条目内衬浅底）
- `--track: #EEF2F6`（分段控件轨道底、中性徽标底、Ghost 按钮悬停底）

#### 文字层级（Typography Ink）
- 主文字 `--foreground: #17202B`（页面标题、卡片标题、KPI 大数、次按钮主文字）
- 正文 `--foreground-body: #334155`（原话阅读正文、复选框标签）
- 说明 `--muted-foreground: #4D5966`（页头副标题、KPI 标题与副文案、专家归属说明）
- 未选控件 `--ink-inactive: #475569`（未选中分段项、未激活顶栏导航项）
- 次级辅助 / 图标 `--ink-secondary-muted: #64748B`（分子分母小字、下拉箭头图标）
- 弱元信息 `--ink-weak: #94A3B8`（输入框占位符、极弱辅助提示）

#### 语义状态（高克制，拒绝高饱和荧光色块）
- **正向 / 较好 / 已交接（Verified）**：字色 `--signal-verified: #32598A`，无框浅底 `--signal-verified-bg: #EBF2F9`
- **P0 安全 / 较差（Risk）**：字色 `--signal-risk: #8D3937`，无框浅底 `--signal-risk-bg: rgba(141, 57, 55, 0.09)`，P0 外卡轻描边 `rgba(141, 57, 55, 0.20)`（KPI 安全卡 `rgba(141, 57, 55, 0.22)`）
- **过期提醒（浅琥珀 Amber）**：字色 `--signal-stale: #8A5A12`，无框浅底 `--signal-stale-bg: #FDF8EE`

#### 描边规范（严格回收 `#B9C5D2`）
- `--border-search-input: #B9C5D2`：**仅限用于文本搜索输入框**（严禁用于次按钮或下拉触发器）
- `--border-card: 1px solid rgba(15, 23, 42, 0.08)`：外卡片默认描边（筛选卡、KPI 卡、下拉菜单浮层）
- `--border-risk-card: 1px solid rgba(15, 23, 42, 0.07)`：主风险/机会大卡片普通外框（P0 大卡片为 `1px solid rgba(141, 57, 55, 0.20)`）
- `--border-control-trigger: 1px solid rgba(15, 23, 42, 0.12)`：次按钮（`SageButton secondary`）与自定义下拉触发器（`SageSelect`）描边
- `--border-divider: 1px solid #E1E6EB`：顶栏底边与数据带竖向发丝分隔线

---

### 1.2 字体、字阶、圆角与六级阴影

#### 字体与等宽数字
- 字体栈：`Inter, "PingFang SC", "Noto Sans SC", -apple-system, BlinkMacSystemFont, sans-serif`
- 字重仅允许：`400 / 500 / 600 / 700`
- **全站所有数字（KPI、百分比、分子分母、星级、排名、表格数值、时间戳）强制启用 `font-variant-numeric: tabular-nums`**

#### 7 档标准字阶（严禁散碎非标字号）
| 层级 | 字号 | 字重 | 行高 | 典型场景 |
| --- | --- | --- | --- | --- |
| 页面标题 | `20px` | `600` | `1.30` | 工作台一级页面主标题 |
| KPI 大数 | `24px` | `700` | `1.20` | KPI 卡片核心指标大字（卡片内数据带主比率用 `20px/700/1.20`） |
| 区块 / 卡片主标题 | `16px` | `600` | `1.38` | 风险/机会卡片主题名、一级区块标题 |
| 导航 / 正文 | `14px` | `500–600` | `1.50–1.60` | 顶栏主导航（大屏）、主操作按钮 |
| 原话阅读 | `14px` | `400` | `1.62` | 原话内衬块正文阅读 |
| 控件 / 说明 | `13px` | `400–500` | `1.50` | 分段控件、自定义下拉、次按钮、复选框标签、副标题、专家归属 |
| 元信息 / 徽标 | `12px` | `400–500` | `1.35` | 无框徽标（`line-height: 18px`）、分子分母、次级参考口径 |

#### 6 档有限圆角
- `6px (--radius-xs)`：无框徽标（`SageBadge`）、轻芯片标签
- `8px (--radius-sm)`：标准按钮（`SageButton`）、搜索输入框、自定义下拉触发器与菜单项（`SageSelect`）、顶栏导航项、分段选项
- `10px (--radius-md)`：原话内衬浅底块、回看列表内衬行
- `12px (--radius-lg)`：分段轨道（`SageSegmentedControl`）、筛选卡片、KPI 指标卡片、下拉菜单浮层
- `16px (--radius-xl)`：主风险卡片、主机会卡片、底部回看主卡、抽屉与弹窗主体
- `9999px (--radius-full)`：**仅限**状态圆点与头像（**严禁标准操作按钮使用 `rounded-full`**）

#### 6 级弥散阴影
- `--shadow-xs: 0 1px 2px rgba(15, 23, 42, 0.03)`
- `--shadow-sm: 0 2px 6px rgba(15, 23, 42, 0.03)`
- `--shadow-selected: 0 1px 3px rgba(15, 23, 42, 0.10)`
- `--shadow-card: 0 1px 2px rgba(15, 23, 42, 0.03), 0 12px 32px -8px rgba(15, 23, 42, 0.06)`
- `--shadow-window: 0 1px 2px rgba(15, 23, 42, 0.03), 0 18px 40px -14px rgba(15, 23, 42, 0.10)`
- `--shadow-button: 0 6px 18px -6px rgba(7, 41, 79, 0.34)`

---

### 1.3 工作台「去框减噪（De-boxing）」四大铁律

1. **全站所有 Badge（徽标）零描边**：强制 `border: none`（计算样式 `borderTopWidth === '0px'`），仅以无框柔和浅底与语义字色区分层级。
2. **所有内联次级动作零边框零底色**：`[展开全文]`、`[收起]`、`[立即更新（不扣费）]` 等内联动作一律使用 `SageButton inline-link`（`border: none; background: transparent; padding: 0`），以纯文字钢蓝或深琥珀呈现。
3. **原话内衬块零描边**：强制 `border: none`，仅使用纯浅底 `#F7F9FC` + `border-radius: 10px` + `padding: 14px 16px`。
4. **主风险/机会卡片内部彻底去盒化**：严禁在卡片内部嵌套灰色边框指标盒、严禁横贯卡片的 `<hr>` 或上下分割横线、严禁任何 `3px / 4px` 粗左竖条。

---

## 2. 五大统一基础组件规范（`frontend/src/components/ui/`）

1. **`SageSelect`**：
   - 严禁渲染原生 HTML `<select>`；采用 `<button type="button" aria-haspopup="listbox">` 触发器 + `<div role="listbox">` 定位浮层，支持点击外部关闭、`Escape` 关闭及上下方向键/回车键盘选择。
   - 触发器：`height: 34px`、`padding: 0 10px 0 12px`、`border-radius: 8px`、`background: #FFFFFF`、`border: 1px solid rgba(15, 23, 42, 0.12)`、`box-shadow: var(--shadow-xs)`、`13px/500 #17202B`，右侧 `14px #64748B` 细线箭头（展开旋转 `180deg`）；不在外部堆叠裸前缀标签。
   - 浮层菜单：`background: #FFFFFF`、`border-radius: 12px`、`padding: 4px`、`border: 1px solid rgba(15, 23, 42, 0.08)`、`box-shadow: var(--shadow-window)`；选项 `height: 34px`、`border-radius: 8px`，悬停 `#F6F8FB`，选中 `#EFF5FA` + `#2B4C78` + `600` + 右侧勾选图标。
2. **`SageCheckbox`**：
   - 原生 `<input type="checkbox">` 使用 `sr-only` 视觉隐藏（宽高 `<= 1px`），渲染 `16×16px`、`border-radius: 5px` 自定义视觉框：未选 `#FFFFFF` + `1px solid rgba(15, 23, 42, 0.22)`，选中 `#396397` + 白色细线条 SVG 对勾，搭配 `13px/500 #334155` 文案与键盘焦点环。
3. **`SageBadge`**：
   - `border: none`、`border-radius: 6px`、`padding: 2px 8px`、`12px/500`、`line-height: 18px`、`white-space: nowrap`；语义变体限定为 `risk`、`verified`、`neutral`、`amber`。
4. **`SageButton`**：
   - `primary`：`36px` 高、`0 16px` 内边距、`8px` 圆角、无描边、`#396397` 底、`#FFFFFF` 字、`shadow-button`，悬停 `#2F5585`，按压 `#284A74 + scale(0.985)`。
   - `secondary`：`34–36px` 高、`0 14px` 内边距、`8px` 圆角、`#FFFFFF` 底、`1px solid rgba(15, 23, 42, 0.12)` 描边、`shadow-xs`、`#17202B` 字，悬停 `#F8FAFC` + `rgba(57, 99, 151, 0.30)` 描边 + `#2B4C78` 字。
   - `ghost`：透明无框，悬停 `#EEF2F6`。
   - `inline-link`：无框透明纯文字动作（`border: none; background: transparent; padding: 0; 13px/500`）。
5. **`SageSegmentedControl`**：
   - 轨道：`background: #EEF2F6`、`padding: 4px`、`border-radius: 12px`、`border: 1px solid rgba(15, 23, 42, 0.06)`。
   - 选项：`height: 30–32px`、`padding: 0 12px`、`border-radius: 8px`、`13px`；未选 `#475569 / 500`，选中 `#FFFFFF / #2B4C78 / 600 / var(--shadow-selected)`。

---

## 3. 全局顶栏与总览页标杆版式规范

### 3.1 全局顶栏（`56px` 全宽自适应，`760px–1440px` 零丢项）
- 高度固定 `56px`、白底 `#FFFFFF`、`border-bottom: 1px solid #E1E6EB`，居中容器 `max-width: 1260px`（`≥1180px` 左右内边距 `32px`，`<1180px` 收紧至 `20px`）。
- 左侧品牌（`flex-shrink: 0`）：`≥1180px` 显示完整品牌名，`<1180px` 自动切换紧凑短名。
- 中间 5 项主导航（`总览 / 商品 / 查数 / 效果回看 / 报告`）：无外轨道，单项 `36px` 高、`8px` 圆角、`flex-shrink: 0`、`white-space: nowrap`（`≥1180px` 左右内边距 `12px / 14px` 字，`<1180px` 收紧至 `8px / 13px` 字），激活态 `#EFF5FA + #2B4C78 + 600`。
- 右侧操作区：`[数据源与设置]` 采用 `SageButton secondary`（`<1180px` 精简为 `数据源`）；`[Sage App 专家]` 采用轻钢蓝浅底 + 绿点指示灯 + `8px` 圆角（`<1180px` 精简为 `专家 (N)`）。

### 3.2 总览页呼吸感与三层去框卡片骨骼
- 页面容器：`max-width: 1260px` 居中，上下内边距 `24px–28px`，主区块间距统一 **`28px`**，同区卡片垂直间距 **`16px`**。
- 首屏两层顶区：
  - **第 1 层（融合页头行）**：左侧单行紧凑 `20px/600` 标题 + `13px #4D5966` 元信息副标题；右侧轻量问数输入框（唯一使用 `1px solid #B9C5D2` 描边、`36px` 高、`8px` 圆角）+ `SageButton primary` `[查数]` + `SageButton secondary` `[新增监测]`。
  - **第 2 层（极简双行筛选卡片）**：`12px` 圆角白卡（`padding: 12px 16px`、`1px solid rgba(15, 23, 42, 0.08)`、`shadow-xs`）；第 1 行左 `SageSegmentedControl` 五角色 + `1px #E1E6EB` 竖线 + 3 个无外前缀 `SageSelect`；第 2 行（`margin-top: 10px`，无横线分割）左 `SageCheckbox`（排除 Vine），右单层无框浅琥珀过期提示（配无框内联 `立即更新（不扣费）`）+ `SageButton secondary`（`扩展能力`）。
- KPI 指标网格：`≥1024px` 强制单行 4 列（`gap: 16px`），`<1024px`（含 `800px`）自动切换紧凑 `2×2`（`gap: 12px`、`padding: 14px 16px`）；卡片 `12px` 圆角 + `shadow-sm` + `24px/700 tabular-nums`。
- 风险与机会大卡片（3 层去框骨骼）：
  - 外容器：`#FFFFFF`、`16px` 圆角、`padding: 20px 24px`、`shadow-card`、普通卡 `1px solid rgba(15, 23, 42, 0.07)` / P0 卡 `1px solid rgba(141, 57, 55, 0.20)`。
  - **第 1 层（顶部融合行）**：左 `SageBadge` + `16px/600` 标题 + 无框状态徽标；右完整不截断专家归属文字 + `8px` 操作按钮（未交接 `primary`，已交接 `secondary`）。
  - **第 2 层（无框通栏数据带）**：`margin-top: 14px`，无底色无外框，以 `1px solid #E1E6EB` 短竖线分隔 `20px/700` 主比率、分子分母、竞品中位、竞品差值 + 无框 `SageBadge` 及全渠道参考。
  - **第 3 层（无框浅底原话块）**：`margin-top: 14px`，纯浅底 `#F7F9FC`、`border: none`、`10px` 圆角、`padding: 14px 16px`、`14px/1.62 #334155` 正文 + 无框 `inline-link` `[展开全文]`。

---

## 4. 自动化样式门禁（Playwright 10 条硬断言）

每次涉及页面视觉与结构提交前，必须在 `800×800`、`1280×800`、`1440×900` 三档视口实跑并通过以下 10 项机器断言：
1. 页面零原生 `<select>`（`querySelectorAll('select').length === 0`）；
2. 页面零可见原生复选框（原生 `<input type="checkbox">` 均 `sr-only` 且宽高 `<= 1px`）；
3. 顶栏 5 项主导航在三档视口下 100% 落入视口内且单行不折行（`height <= 42px`）；
4. 三档视口零横向滚动溢出（`scrollWidth <= innerWidth`）；
5. 页面全部徽标计算样式 `borderTopWidth === '0px'`；
6. 核心操作按钮 `borderRadius === '8px'`（零圆药丸），全部次按钮描边均不使用 `#B9C5D2`；
7. `[展开全文]` 与 `[立即更新（不扣费）]` 计算样式 `borderTopWidth === '0px'`；
8. 风险卡片内部 0 处 `>= 3px` 左竖条、0 处嵌套灰框指标盒、0 处横分割线，专家全称零截断；
9. KPI 网格在 `≥1024px` 实测 4 列、在 `800px` 实测 2 列；
10. `SageSelect` 浮层交互与 5 角色切换全部正常渲染，全程 `0` Console Error、核心统计口径与本地时间戳零回退。
