---
name: voc-week-retro
description: Run the VOC weekly retrospective — establish the real time window, run the six VOC gates live, inventory unfinished work against the handoff/ticket ids, and write a dated retro file. Use when the user asks 回顾/复盘本周会话任务, 盘点未完成, 沉淀坑点转化为 skill 或脚本, or 给出下一批执行方案 for ai_nlp_voc.
---

# VOC Weekly Retro

## 先用通用流程，别重写它

流程骨架复用用户级 `week-retro-loop`（定窗口 → 跑活门禁 → 挖会话 → 落成 guard →
盘未完成 → 写 artifact → 记忆闭环）。本文件**只写 VOC 特有的真源与门禁**，
不复制通用流程 —— 两份流程会漂移，正如本仓库两份状态 SSOT 已经漂移。

## 硬规则（都是本仓库付过代价的）

1. **`git diff` 的日期是最后一次提交的日期，不是改动的日期。**
   2026-11-02 实测：82 个 tracked diff 里只有 **3 个**属于本周，
   52 个 mtime 是 2026-08-11、22 个是 2026-08-22。必须交叉验证：
   ```bash
   git log --since="<week-start>" --date=short --pretty=format:'%h|%ad|%s'
   git diff --name-only | while read -r f; do [ -f "$f" ] && stat -f '%Sm' -t '%Y-%m-%d' "$f"; done | sort | uniq -c
   ```
   mtime 落在窗口外的，是**未提交存量**，不是本周产出。

2. **计数一律取当场输出，不抄散文。**
   本仓库 AGENTS/handoff/治理报告里的能力计数（`agent_callable 305`、
   `script 414`、`orphan 36`）全部已过期。唯一可信来源：
   `python3 scripts/build_capability_registry.py --report`。

3. **六条硬门禁，逐条记退出码**（本轮 2026-11-02 全绿基线）：
   ```bash
   python3 scripts/build_capability_registry.py --check      # objects_total=430, orphans=24, debt=0
   python3 scripts/build_capability_tickets.py --check       # 7 票据
   python3 scripts/build_protected_asset_inventory.py --check # 8 项
   python3 scripts/check_voc_vnext_document_consistency.py   # 仅校验 v6.5.1/2026-08-10 历史合同
   python3 scripts/sync_voc_current_state_json.py --check
   python3 scripts/check_ai_baseline.py                      # PASS
   ```

4. **文件存在 ≠ 已接线。** 凡声称"周期运行/已启用"，必须给注册态证据。
   用 `python3 scripts/check_voc_evidence_wiring.py --check`。
   它区分 `wired` / `not_wired` / `unknown` / `not_applicable`；
   后两者语义不同：unknown 让门禁失败（fail-closed），not_applicable 只是本机判不了。

5. **不按文件名判字典版本。** API2 稳定键文件名是
   `dim_tag_v7.4_theme_closed_set.csv`，内容 SHA 是 **v7.6** 闭集。
   身份判据永远是 `manifest.assets.*.canonical_path + SHA256`。

6. **`promotion.status = ready` 不等于生产完成。** 它只表示仓库内派生化条件为真；
   `requires_separate_{deployment,database_write,provider}_authorization` 均为 true。
   `done-local` 不得说成已发布/已部署。

7. **生产行数两种口径并存，都须带日期。** 2026-08-10 快照 8,928,163 / 6,246,314；
   2026-09-30 只读回执 2,727,377 / 2,715,624。差异原因**未推断**，属 Data Owner 待确认。

8. **dirty worktree 先划 ownership。** 写入前 `git status --short --branch`；
   本仓库长期存在他人未提交改动，`docs/INDEX.md` 只能 hunk 级追加，整文件 stage 会越界。
   改 canonical source 后用既有构建器同步，不手改生成物。

## 未完成盘点的权威来源

依次读：`docs/workflows/workflow-voc-vnext-opencode-handoff.md`（TODO 与 ID）、
`AGENTS.md`（§3 产品形态、§11 待完成）、`configs/tickets/*.json`（机器票据）、
registry counts。

**发现无 ID 的事项，要么补 ID 要么丢弃 —— 不许漂浮。**
注意：`configs/tickets/` 当前全是 done-local/retired，
它**不是**剩余任务清单；真正在跑的 TODO 在 handoff 里。

## 沉淀成 guard，而不是 prose

| 坑的形状 | guard 形状 |
|---|---|
| 某声明需要实测数字 | 打印数字并附命令的脚本 |
| 声明可能被夸大 | 对仓库文档的 lint 规则 |
| 顺序有关 | 写进契约的依赖说明 |
| 需要"真接线"证据 | `check_voc_evidence_wiring.py` |

新增 `scripts/*.py` 必须：`configs/capabilities/capability-overlay.json` 显式声明
（`EFFECTS` 是闭集，非法值直接构建失败）→ `--build` → `--check` 双绿 → 确认孤儿数不增。
失败路径要写负面测试证明它真的会失败。

## 落点

- 复盘文件：`docs/reviews/voc-week-retro-<YYYYMMDD>.md`，frontmatter 按
  `docs/DOC-STANDARD.md` §12，含「跳过/未核」段。
- `docs/INDEX.md` 附录 A 追加一行（**hunk 级**）。
- 记忆闭环：`nmem m add "<结论 + 指向复盘文件>" -t "VOC 周报复盘 <YYYYMMDD>" -i 0.8`
  （`voc-agent` 空间）。不写会漂移的计数，只写指针。

## 细节

VOC 陷阱的完整案例与证据见 **`references/voc-evidence-traps.md`**。
