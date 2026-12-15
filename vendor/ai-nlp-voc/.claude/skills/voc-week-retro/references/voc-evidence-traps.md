# VOC 证据陷阱：案例与证据

SKILL.md 只写规则；这里写**为什么** —— 每条都附真实出处，便于判断规则何时该改。

## T1 度量宇宙自污染（能力注册表踩过五类）

出处：`docs/architecture/architecture-voc-capability-governance-layers-20260930.md` §5。

| # | 错误 | 后果 | 修法 |
|---|---|---|---|
| 1 | 注册表把自己算成消费者 | 孤儿 208→0、验证债 19→284 | 派生工件移出引用宇宙 |
| 2 | 票据汇总写进自己的输入目录 | "5 张票据全部 ID 重复" | 产出移出输入目录 + 跳过 `*.generated.json` |
| 3 | 测量依赖 git 暂存态 | 一 `git add` 就漂移 | 改用工作集口径 `--cached --others --exclude-standard` |
| 4 | 复核记录把被复核对象算成被消费 | 43 个孤儿全翻 active、37 条债 | `orphan-review-*` 加入排除 |
| 5 | 裁决文案嵌易变计数 | 加两个脚本就漂移 | 计数移入 evidence 字段 |

**共性**：凡是「关于主题的产物」被当成「主题的消费者」，或「度量方式」依赖与被度量对象
无关的状态，就会静默产生错数。五处全是被门禁或测试抓到的，不是 review 看出来的 ——
所以 guard 必须可运行。

同源另一例：`not_covered_here` 里 `provider_canary` 与 `packaged_p95_250ms`
曾被硬编码为 "blocked"，而两者后来都有了回执 → 改为**由回执实时推导**。
**人工维护的断言会被证据推翻。**

## T2 文件存在 ≠ 已接线

出处：2026-11-02 实测 + 本周会话发现。

- 每日总结 plist 在仓库里，但 `launchctl list` 无 label、
  `~/Library/LaunchAgents/` 无文件、无运行日志 → 从未生效。
- 对照：`com.momcozy.voc.monthly-evolution.plist` 确实已接线
  （在 launchctl 列表 + 本地 plist 存在）。

判据是注册态/运行态，不是 `ls`。见 `scripts/check_voc_evidence_wiring.py`。

### 选型陷阱：声明源必须是契约，不是工具

初版把 `scripts/inspection/voc_narrative_install_preview.py` 当 cron 声明源，
报 `not_wired` —— **假未接线**。该脚本按设计只输出安装文本、明确不写 `/etc`
（`workflow-voc-narrative-engine-deployment-stable.md` 边界）。
它是"生成安装指令的工具"，不是"待接线的周期任务"。

### fail-closed 的对象是"不知道"，不是"不适用"

macOS 无 `systemctl` → `not_applicable`（单列，不算失败也不算已接线）。
若一律记 `unknown`，开发机门禁永远红，反而淹没真信号。
但探针坏了 → `unknown` → **必须失败**。

## T3 版本身份：文件名会撒谎

出处：`AGENTS.md` §4.1、`docs/architecture/architecture-voc-product-capability-map-vnext.md`。

API2 运行字典的稳定键文件名是 `dim_tag_v7.4_theme_closed_set.csv`，
**内容 SHA 是 v7.6 闭集**（`8e850fea…`）。改名会破坏部署期必读名字，
所以名字保留、内容演进。按文件名判断版本必然错。

同理，`promotion.status = ready` 只表示仓库内派生化条件为真。
`requires_separate_{deployment,database_write,provider}_authorization` 均为 true。
Owner 追认是**声明**，无逐行依据（`voc-v7.6-owner-ratification.json`），
不得表述为"已完成逐簇人工核验"。

## T4 两组生产行数

出处：`AGENTS.md` §2、`configs/capabilities/voc-bi-readonly-verification-20260930.json`。

- 2026-08-10 L3 preserved：8,928,163 / 6,246,314
- 2026-09-30 L3 refreshed：2,727,377 / 2,715,624；7.12M 在 `stg_voc_full_corpus`；
  `labeled_at` 仅覆盖 2026-05-22~23

差异原因**未做推断** —— 这是刻意的：行数无法判别重建/迁移/口径。
属 Data Owner 待确认。引用任一组必须带日期与范围。

## T5 第三方 skill 的供应链判断

出处：`docs/reference/voc-external-skills-register-stable.md`、提交 `c15b153`。

`lieflat-less-ai-tone` 是 CC BY-NC 4.0（**禁止商业使用**）。本仓是公司项目，
vendor 其代码即授权冲突。处理：**只登记来源 + `.gitignore` 阻止入库**，装在本机照常用。

规则：NonCommercial、无 LICENSE、许可不明、来源不可追溯 → 只登记，不 vendor。
登记后更新登记表。

## T6 recall@K 的分母

出处：`voc-v7.6-candidate-ablation.md`。

验收门禁的 `recall@10/40/80/120 = 1.0` 分母是 **42 行共同行集**；
448 条确认金标上同口径 K=80 实为 **0.987**、K=200 才 1.000。
448 条里 **114 条（25.4%）** 期望标签已 inactive 且三张映射表均无继任者 —— 任何 K 都检索不到。

**引用 1.0 必须同时给出分母**，否则就是越级表述。

## T7 票据状态不是"完成度"

出处：`AGENTS.md` §10、handoff §7。

四态：`done-local` / `blocked-input` / `blocked-authorization` / `failed`。
`production-verified` 不是票据状态，是声明等级 —— 混用会让"本地做完"被读成"生产已验证"。
`retired` 票据不可被当作可执行（`build_capability_tickets.py:56` 修过这个 bug）。
