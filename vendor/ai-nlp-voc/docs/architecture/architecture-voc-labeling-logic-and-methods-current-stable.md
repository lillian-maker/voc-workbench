---
title: VOC 标签打标逻辑与技术方法总览
doc_type: architecture
module: voc-auto-labeling
topic: labeling-logic-and-methods
status: stable
created: 2026-10-31
updated: 2026-10-31
owner: self
source: ai
audience: business+engineering
evidence_grade: L2-local-plus-L3-preserved-snapshot
promotion_note: 2026-10-31 Owner 授权转正；事实仍按文内证据层标注，转正不改变任何数字的证据强度
supersedes: archive/projects/report02/01_VOC方案设计/02_标签治理与宽表/15_VOC标签打标逻辑与技术方法总览.md
---

# VOC 标签打标逻辑与技术方法总览

> **本文件是重建，不是改版。**
> 被取代的 v1.0（2026-04-16）描述的是 Kimi API、5 字段 62 枚举、465 个 VOC 标签、三源合成 32 字段宽表。
> 当前系统是 4,783 标签 × 35 列字典、11 来源分区、API1/API2 双服务。旧文的结论已整体失效。
>
> 仓库里 `workflow-voc-labeling-spec-v2.md`、`pipeline-v3.md`、`sop-v4.md` 三份打标文档均于 2026-08-12
> 标为 `superseded`，统一指向能力图谱——但能力图谱是**工程状态图**，不解释"标签为什么这样打"。
> 本文补的就是这个空档。

---

## 怎么读这份文档

| 你是 | 读什么 | 跳过什么 |
|---|---|---|
| 业务 / 产品 / 运营 | 第 0 节 + Part I（第 1–8 节） | Part II 的实现细节 |
| 技术 / 工程 / 数据 | 第 0 节 + Part I 第 2–5 节 + Part II（第 9–15 节） | 第 6–8 节的业务叙事 |
| 要判断"能不能对外说" | Part III（第 16–20 节） | 前两部分 |

全文每个能力都标**落地状态**，只有三种：

| 标记 | 含义 | 判据 |
|---|---|---|
| `【已上线】` | 生产 BI 或公网服务正在跑 | 有 SQL 视图/物化视图/服务代码在工作链路上 |
| `【离线已有】` | 仓库里有资产，但没有进入生产链路 | 文件存在、生产 schema 没有该列 |
| `【仅设计】` | 只在设计文档里，无代码无 SQL | 全仓 grep 无实现 |

**证据强度**沿用仓库口径：L2 = 本地/CI/回执/代码合同；L3-preserved = 2026-08-10 生产只读快照；
L3-refreshed = 2026-09-30 只读核对；`pending` = 缺输入或授权。**本地校验不等于生产已验证。**

---

## 第 0 节：先对齐四个"同名不同物"

这套系统最容易出的错，是把同名但不同层的东西当成一个。下面四组必须先分清，否则后面全是误读。

#### 0.1 "故事线"有四套

| # | 资产 | 落地状态 | 规模 | 在哪 |
|---|---|---|---|---|
| A | 生产 BI 的 L0–L5 看板导航 | `【已上线】` | L0 总导航 / L1 总览 / L2 七部门 cockpit / L3 深度诊断 / L4 I1–I10 洞察 / L5 机会挖掘 | `docs/product/product-superset-dashboard-chart-optimization-roadmap-stable.md:69-76` |
| B | 37 条洞察故事线 S01–S37 | `【离线已有】` | 6 段式叙事 + SRAC 评分 + 证据强度 | `system_data/main_dim/governance/13_voc_insight_storylines.md`（**被 `.gitignore` 排除，未入版本控制**） |
| C | 字典 `story_lines` 列的 27 个问题簇 | `【离线已有】` | 去模板后 27 个值，"核心体验问题"占 60.7% | `dim_tag_v7.6_final.csv` 第 26 列 |
| D | 旧版 4 条诊断专题 | `【离线已有】` | 承诺偏差 435 行 / 信任恢复 121 行 / 国家×SKU Gap 49 行 / 证据不足 **0 行** | `dim_tag_v7.6_final.csv` 的 `diagnosis_topic` |

**判据**：生产 BI 只消费 `biz_action` 和 `strategy_pkg` 两个叙事字段，且来自旧表 `dim_tag`；
`story_lines`、`diagnosis_topic`、`business_impact`、`consumer_card`、`problem_type`
在生产 `dim_tag_v6`（21 列）里**一个都没有**。所以"标签→故事线→看板"这条链，当前只完成了"标签→部门/主题/情感→看板"。

#### 0.2 "AIPL"有三层，取值不同

| 层 | 字段 | 实际取值 | 进 BI |
|---|---|---|---|
| 来源级 | `voc_labeled.aipl_node` | A / I / L1 / L2 / L3（无 P） | 是 |
| 标签级 | `dim_tag_v6.aipl_node` | A / I / P / L1 / L2（无 P1/P2/L3） | 是 |
| 画像先验 | `dim_persona_v1.aip_likelihood` | A / I / P1 / P2 / L1 / L2 / L3（完整七节点） | 否 |

完整七节点只存在于**画像先验**和设计文档里。拿"七节点"描述当前字典是错的：
v7.3 执行过 `P1→P`、`P2→P`、`Purchase→A`（394 条），见 `scripts/generate_dim_tag_v7_3_final.py:31-35`。

#### 0.3 "NPS"有两套口径

| 口径 | 字段 | 算法 | 进 BI |
|---|---|---|---|
| 五档 NPS | `nps_voc_overall_sentiment` | 标签强度聚合优先（`tag_rule_v1`），Provider 直出兜底（`provider_direct`） | **仓库 SQL 零引用** |
| 三档代理 | `dominant_sentiment` | `BM-1-ProxyNPS = (正向−负向)/总数×100` | 是，生产物化视图 |

这两套不能互相替代：五档能区分"喜欢"和"强烈推荐"，三档只能区分正/负/中。
API2 返回五档；生产看板的"Proxy NPS"是三档。**看板上的 NPS 不等于接口返回的 NPS。**

#### 0.4 "指标"有三套体系，且 BM 编号撞车

| 体系 | 落地状态 | 内容 |
|---|---|---|
| 生产物化指标 | `【已上线】` | `SAT-<aipl_node>` 节点分 + `BM-1-ProxyNPS` / `BM-2-Coverage` / `BM-3-NegRate`，周粒度 |
| 业务指标目录 | `【离线已有】` | 8 个指标域、33 个指标（BM 5 / MK 3 / SL 3 / PD 6 / SC 4 / CS 4 / CL 4 / OQ 4） |
| 42 个 SAT 原子指标 | `【仅设计】` | 当前字典实际只有 **28 个 `SAT_*` 码**，缺 14 个设计码 |
| 画像 × AIPL 42 格矩阵（252 指标位） | `【仅设计】` | 代码中无 `PersonaAIPLMatrixBuilder` |
| 11 个画像指标（渗透率/组合熵/共现密度…） | `【仅设计】` | SQL 零引用 |

**BM 编号在两套体系里含义不同**，这是最容易引错的地方：

| 编号 | 业务指标目录里的含义 | 生产物化视图里的含义 |
|---|---|---|
| BM-1 | VOC_NPS_adjusted（加权） | ProxyNPS（未加权） |
| BM-2 | 广告信任指数 ATI | **Coverage 打标覆盖率** |
| BM-3 | 信息透明度 ITI | **NegRate 负向率** |

引用时必须写全称（`BM-2-Coverage`），只写 BM-2 会产生歧义。

---

## Part I — 业务视角：这套系统回答什么问题

### 1. 一页读懂

#### 1.1 一条 VOC 的完整旅程

```mermaid
flowchart LR
  S["11 个数据来源<br/>892 万条 raw"] --> T["清洗入仓<br/>voc_labeled"]
  T --> C["规则选出候选标签<br/>K=10 / K=80"]
  C --> L["LLM 在候选内选标签<br/>最多 5 个"]
  L --> V["闭集校验<br/>不合法即丢弃"]
  V --> O["输出<br/>voc_tags / 情感 / NPS / Persona"]
  O --> M["指标聚合<br/>SAT-节点 + BM-1/2/3"]
  M --> A["部门健康度<br/>action_score"]
  A --> Q["派单队列<br/>P0/P1/P2/P3"]
  Q --> B["Superset 看板"]

  classDef biz fill:#e8f0fe,stroke:#4285f4,color:#000
  classDef tech fill:#fce8e6,stroke:#ea4335,color:#000
  classDef out fill:#e6f4ea,stroke:#34a853,color:#000
  class S,T biz
  class C,L,V tech
  class O,M,A,Q,B out
```

一句话：**先把客户声音拆成"在说什么"（标签），再看"谁在说"（画像）、"说得有多重"（情感/NPS），最后按部门派单。**

#### 1.2 三个口径数字（记住这三个就够用）

| 数字 | 值 | 证据层 |
|---|---|---|
| 标签字典规模 | 4,783 行 × 35 列；其中非 inactive 2,603 | L2（`dim_tag_v7.6_final.csv`，SHA `03aee975…`） |
| 数据来源 | 11 个 | 2026-08-10 L3 快照 |
| 候选标签数 | 批处理 K=10（SPU 范围）/ API2 K=80（主题闭集） | L2（release manifest） |

#### 1.3 业务能问的三个问题，以及系统能不能答

| 业务问题 | 系统怎么答 | 能不能答 |
|---|---|---|
| 这个月哪个问题在恶化？ | `mv_dept_health_daily.neg_rate` 周环比 → `action_level` | 能 |
| 是哪类用户在抱怨？ | `persona_tags` × `voc_tags` → `v_persona_neg_rate_diff` | 能，但 Persona 覆盖只有 1.5%（2026-08-10 快照），样本很薄 |
| 这事值多少钱？ | 无闭环口径 | **不能**。仓库自己把"缺乏业务价值量化闭环"列为 GAP-12 |

---

### 2. 标签体系怎么读

一条 VOC 被打了标签，标签本身长什么样？这部分决定业务能不能读懂看板。

#### 2.1 35 列，六个功能层

| 层 | 列 | 回答的问题 |
|---|---|---|
| 身份层（4） | `tag_id` `name_cn` `name_en` `definition` | 这个标签是谁、边界在哪 |
| 分类层（9） | `aipl_node` `theme` `tag_scope` `product_line` `voc_category` `spu_id` `tag_nature` `problem_type` `intent_type` | 它属于哪个阶段、哪个品类 |
| 情感层（3） | `sentiment` `proxy_nps_role` `sentiment_intensity` | 它带什么情绪、多强 |
| 触发层（6） | `keywords_en` `consumer_phrases` `trigger_must_have` `trigger_must_not_have` `trigger_confidence_floor` `trigger_negative_example` | LLM 凭什么把它打上 |
| 治理层（5） | `tag_status` `dept_owner` `default_priority` `risk_level` `source_type` | 谁负责、多紧急、能不能用 |
| 业务映射层（8） | `sat_indicator_code` `sat_indicator_name` `diagnosis_topic` `consumer_card` `business_impact` `story_lines` `strategy_package` `biz_action` | 它会流向哪个指标、哪条故事线、哪个动作 |

**业务只需要记住三点**：
1. `aipl_node` 决定它挂在旅程哪一段；
2. `dept_owner` 决定它派给谁；
3. `sentiment_intensity` 决定它对 NPS 的贡献是加分还是扣分。

#### 2.2 四级 scope：为什么不是"一张大表全塞进去"

| scope | 行数 | 含义 | 什么时候用 |
|---|---:|---|---|
| `L0-通用` | 917 | 所有品类通用（物流、客服、品牌认知） | 所有来源都用 |
| `L1-品类通用` | 210 | 品线内通用（吸奶器这一类） | 有品类上下文的来源 |
| `L2-品类专属` | 1,203 | 具体品类（餐椅、洗瓶器） | 有品类上下文的来源 |
| `L2-SPU专属` | 2,453 | 具体型号（M5、S12） | 只有知道 SPU 时才用 |

**这就是为什么候选标签要"按来源和 SPU 过滤"**：给一条社媒帖子塞 2,453 个型号专属标签，
既浪费 token 又制造误判。全量打标的每来源策略见第 14 节。

#### 2.3 `tag_nature`：决定一个标签能不能参与归因

| 值 | 行数 | 能不能作为主题标签被选中 | 能不能参与 NPS 聚合 |
|---|---:|---|---|
| `problem` | 2,593 | 能 | 能 |
| `positive_theme` | 1,998 | 能 | 能 |
| `positive_praise` | 148 | 否（v7.4.1 起退役） | 否 |
| `negative_praise` | 26 | 否 | 否 |
| `entity` | 18 | 否（品牌，是维度不是主题） | 否 |

**为什么退役 praise**：泛泛的好评/差评（"很好用""垃圾"）不指向具体问题，
留下来只会让"核心体验问题"这类大簇继续膨胀。改为在输出层兜底归并（见 2.4）。

#### 2.4 四个状态 + 两个兜底桶

| `tag_status` | 行数 | 含义 |
|---|---:|---|
| `active` | 455 | 正常可用 |
| `low_freq` | 2,146 | 低频但保留，LLM 可选 |
| `inactive` | 2,180 | 零频归档，不删（删了历史 `voc_tags` 就失去解释锚点） |
| `internal` | 2 | 内部用（`L0-GEN-175` / `L0-GEN-199`），排出 prompt |

`inactive` 保留不是技术懒惰，是**历史可解释性要求**：已打标数据里的 tag_id 必须仍能查到定义。

**兜底桶规则**（`src/voc_nps_service/core/labeler.py:322-344`）：

| 条件 | 结果 |
|---|---|
| 主题候选为空 + 整体情感为"强烈推荐/喜欢" | `L0-GEN-235 正面反馈` |
| 主题候选为空 + 整体情感为"不喜欢/强烈不推荐" | `L0-GEN-236 负面反馈` |
| 主题候选为空 + 整体情感为"一般" | **不兜底，fail-closed**（API2 返回 503） |

"一般"不兜底是刻意的：没有主题又没有明确情绪的评价，硬塞一个兜底桶等于伪造信号。

---

### 3. 三层 AIPL：为什么同一个词有三个值

这是最容易被外部读者质疑的地方，必须讲清。

| 层 | 谁在用 | 取值 | 覆盖 |
|---|---|---|---|
| 来源级 `voc_labeled.aipl_node` | BI 的"这条评论属于哪个阶段" | A/I/L1/L2/L3 | 按来源固定（Amazon/Trustpilot→L1，Zendesk→L2，社媒→I，Reddit→A） |
| 标签级 `dim_tag_v6.aipl_node` | BI 的"这个标签属于哪个阶段" | A/I/P/L1/L2 | L2 2,260 / L1 2,007 / P 284 / A 120 / I 112 |
| 画像先验 `aip_likelihood` | 画像候选打分 | A/I/P1/P2/L1/L2/L3 | 82/82 行全有 |

**为什么压缩成五值**：v7.3 把 `P1`/`P2` 合并成 `P`，把 `Purchase` 归到 `A`。
原因是标签级的 P1/P2 无法从文本可靠区分——一条评论说"买了"，你分不清是首次还是复购。

**覆盖厚薄的真实情况**（按行数）：

| 节点 | 标签数 | 占比 | 数据量（2026-08-10） |
|---|---:|---:|---|
| L2 售后/服务 | 2,260 | 47.3% | 477 万（zendesk） |
| L1 使用体验 | 2,007 | 42.0% | 337 万（amazon + trustpilot） |
| P 购买 | 284 | 5.9% | 无来源直接对应 |
| A 认知 | 120 | 2.5% | 1.1 万（reddit） |
| I 兴趣 | 112 | 2.3% | 77.6 万（社媒） |

**结论**：系统在"使用体验"和"售后服务"两段非常厚，在"购买决策"和"品牌认知"两段很薄。
这是数据来源决定的，不是字典设计的缺陷。

---

### 4. 用户画像 Persona：82 条原子特征，不是 82 类人

#### 4.1 它到底是什么

`dim_persona_v1.csv`：**82 行 × 11 列 × 7 个维度 × 20 个子维度**。

| 维度 | 条数 | 子维度示例 |
|---|---:|---|
| WHO 身份角色 | 12 | 家庭角色、设备经验、育儿阶段 |
| WHY 需求动机 | 13 | 核心痛点、深层需求、医疗需求 |
| WHAT 功能偏好 | 13 | 功能关注、品质关注、价格敏感 |
| WHEN 使用场景 | 12 | 时间场景、空间场景、特殊场景 |
| HOW 行为方式 | 16 | 使用深度、决策风格、信息获取、渠道偏好 |
| EMOTION 情感价值 | 13 | 情感驱动、价值观、品牌态度 |
| TECH 技术接受 | 3 | 技术接受度 |

**关键认知**：这 82 条是**可共现的原子特征**，不是互相排斥的人群分类。
一条评论可以同时是"新手父母"+"静音需求者"+"夜间护理者"。把它当"82 类人"去报数，结论必然是错的。

#### 4.2 怎么判出来

```
文本 → 关键词规则初筛（命中数排序，最多 20 个候选）
     → LLM 在候选内选 1 个，或返回 null
     → 不在候选集合内的一律按 null 处理
```

`select_persona_candidates()` `src/voc_nps_service/core/loaders.py:291-304`；
LLM 解析校验 `labeler.py:299-309`。

**边界**：API2 是严格闭集（只能从候选里选）；离线 `07_persona_labeler.py` 允许 LLM 补充规则没命中的画像——
两条路径的严格程度不同，不要混用。

#### 4.3 覆盖率：1.5% 是快照，不是现状

| 事实 | 值 | 证据 |
|---|---|---|
| `persona_tags` 填充率 | 9.4 万 / 624.6 万 ≈ **1.5%** | 2026-08-10 L3 只读快照 |
| 2026-09-30 只读核对 | **未包含 persona 字段** | `configs/capabilities/voc-bi-readonly-verification-20260930.json` |
| 历史审计口径 0.49% | 已废弃 | `docs/product/adversarial-audit-2026-08-10.md:136` |

**所以今天说"画像覆盖 1.5%"时，必须带 2026-08-10 这个日期。**

#### 4.4 55 → 82 的演进

| | 55 版 | 82 版 |
|---|---|---|
| 形态 | `research/01-设计文档/02-工作流设计/persona_tags_55.json`（受保护资产） | `dim_registry/current/dim_persona_v1.csv` |
| ID | `P-L2-01` … `P-L2-55` | `PER-WHO-001` … |
| 维度 | 6 维 + LANGUAGE 3 条 | 7 维（删 LANGUAGE，加 TECH） |
| 字段 | `tag_id/dimension/sub_dimension/tag_en/tag_cn/keywords/weight` | 新增 `semantic_pattern/confidence_rules/aip_likelihood/lifecycle_stage/hit_rate_tier` |

**没有 55→82 的逐条映射表**（全仓检索无结果）。只能说"扩展后继"，不能说"逐条对应"。

**已知漂移**：`system_data/main_dim/ddl/01_master_data_ddl.sql:168-181` 里 `dim_persona` 仍写 55 行 / `P-L2-*`，
与权威 82 行 CSV 不一致；`01_load_master_data.py` 仍从 55 JSON 装载。这是未收口的技术债。

---

### 5. 两层 NPS：五档和三档各管什么

#### 5.1 五档 NPS（服务侧）

五档：`强烈推荐 / 喜欢 / 一般 / 不喜欢 / 强烈不推荐`（`dim_voc_sentiment_v1.csv`）。

**算法：标签强度均值 + 强信号优先**（`src/voc_dictionary/sentiment.py:44-91`）

| 步骤 | 规则 |
|---|---|
| 1 | 没有标签 → "一般" |
| 2 | 跳过不在字典的 tag_id |
| 3 | 跳过 `tag_nature ∈ {positive_praise, negative_praise, entity}` |
| 4 | 按 `name_cn` 去重（避免同义标签重复计分） |
| 5 | 有强负向标签：均值 ≤ −1.0 → 强烈不推荐，否则 → 不喜欢 |
| 6 | 有强正向标签：均值 ≥ 1.5 → 强烈推荐，否则 → 喜欢 |
| 7 | 无极端标签：按均值 0.5 / −0.5 / −1.5 分档 |

强度映射：`strong_promoter=+2 / mild_promoter=+1 / neutral=0 / mild_detractor=−1 / strong_detractor=−2`。

**provenance 分支**（`sentiment.py:94-111`）：

| 条件 | provenance |
|---|---|
| 标签强度集合非空且全部合法 | `tag_rule_v1`（规则优先） |
| 否则 Provider 值合法 | `provider_direct` |
| 两者都不成立 | 抛 `nps_source_missing`，fail-closed |

API2 通过响应头 `X-NPS-Provenance` 暴露这个值，不放进成功响应体。

#### 5.2 三档 Proxy NPS（BI 侧）

`BM-1-ProxyNPS = (正向 − 负向) / 总数 × 100`，基于 `dominant_sentiment`（正向/负向/中性）。

`v_review_overview` 还把三档映射成 promoter / passive / detractor。

#### 5.3 为什么两者不能互换

| 场景 | 用五档 | 用三档 |
|---|---|---|
| 判断一条评论有多推荐 | ✅ 能区分"喜欢"和"强烈推荐" | ❌ 只能分正/负/中 |
| 看板做周趋势 | ❌ 仓库 SQL 不引用该字段 | ✅ 物化视图每天算 |
| 和业务方对齐"NPS 多少" | 要说明是五档口径 | 要说明是代理口径 |

**一句话**：五档是**标签级的精细判断**，三档是**看板级的可聚合口径**。对外报数必须说清用哪个。

---

### 6. 指标体系：已落地的和只在设计里的

#### 6.1 已落地：4 个原子指标 + 一条派单链

`mv_atomic_indicators_v1`（`sql/superset-voc-materialized-views-stable.sql:176-218`）产出：

| 指标 | 公式 | 粒度 |
|---|---|---|
| `SAT-<aipl_node>` | `(正向 + 0.5×中性) / 总数 × 100` | 周 × AIPL 节点 |
| `BM-1-ProxyNPS` | `(正向 − 负向) / 总数 × 100` | 周 |
| `BM-2-Coverage` | `已打标 / 总数 × 100` | 周 |
| `BM-3-NegRate` | `负向 / 总数 × 100` | 周 |

**派单链**：

```
mv_dept_health_daily（部门 × 标签 × 周 × 来源 × 国家）
  action_score = 优先级权重(P0=100/P1=50/其他=10) + neg_rate×100
  ↓
mv_action_queue_enhanced
  neg_rate > 50% → P0-紧急
  neg_rate > 30% → P1-高优
  neg_rate > 15% → P2-关注
  其他          → P3-观察
```

**这是当前系统真正的"经营闭环"**：哪个部门的哪个问题负向率超阈值，就进队列、定优先级。

#### 6.2 只在设计里：42 SAT / 42 格矩阵 / 11 画像指标

| 设计件 | 设计原意 | 现状 |
|---|---|---|
| 42 个 SAT 原子指标 | 按 A 6 / I 6 / P1 5 / P2 7 / L1 7 / L2 6 / L3 5 分布 | 字典只有 **28 个 `SAT_*` 码**；缺 GAP_01、SAT_A_04/05/06、SAT_I_03/04/05/06 等 14 个 |
| 画像 × AIPL 42 格矩阵 | 6 维画像 × 7 节点，每格 6 指标 = 252 个指标位 | 无 `PersonaAIPLMatrixBuilder`，无 SQL |
| 11 个画像指标 | 渗透率、组合熵、共现密度、画像-节点分布等 | SQL 零引用 |
| 三层洞察引擎 | 监控层 / 分析层 / 决策层 | 无实现 |

**为什么这些没落地**：42 格矩阵要求画像覆盖率足够高，而当前只有 1.5%。
在 1.5% 的样本上做 6×7 交叉，绝大多数格子样本量为 0。**先有画像，才有矩阵。**

另有一套**业务指标目录**（8 域 33 指标）与 37 条故事线、43 条触发规则配套，
属于"离线已有"而非"仅设计"——结构见第 7 节。

#### 6.3 字典里的指标码要注意

`sat_indicator_code` 列有 2,204 个不同值，但只有 **28 个是真正的 `SAT_*` 码**（2,354 行），
其余是 2,093 个 `OTHR_*` 占位码 + 82 个 `LOGI_*` + 1 个 `BRND_*`。

**不要把 2,204 当成"2,204 个指标"**。占位码是历史遗留，需要治理。

另外 `sat_indicator_name` 与 code 不是 1:1：整列 2,550 个不同 name 对 2,204 个 code；
只看 28 个 SAT 码，name 也有 142 个不同值（如 `SAT_I_02` 一条码对应 25 个不同名字）。
这说明字段名从未做过归一。

---

### 7. 经营与洞察故事线：九条业务链路 × 37 条故事线

#### 7.1 四套资产的分工

四者的差别见第 0.1 节，这里只补一句判断标准：
**看板 L0–L5 是"读者路径"，37 条故事线是"分析方法"，字典 `story_lines` 是"标签聚类"，`diagnosis_topic` 是"历史专题"。**
四者可以并存，但不能互相指代。

#### 7.2 结构：8 个指标域 × 9 条业务链路 × 37 条故事线

仓库里有一套完整的业务价值骨架，分三层：

| 层 | 资产 | 落地状态 | 规模 |
|---|---|---|---|
| 指标层 | `10_voc_analysis_dimension_catalog.md` | `【离线已有】` | 8 个指标域、**33 个指标** |
| 叙事层 | `13_voc_insight_storylines.md` | `【离线已有】` | 9 条业务链路、**37 条故事线** |
| 触发层 | `indicator_storyline_matrix.csv` | `【离线已有】`（**受控副本已入仓**） | **43 条规则**：9 条 P0 + 34 条 P1 |

> 指标目录开篇自称"28 指标"，但表格实际有 33 行（BM 5 / MK 3 / SL 3 / PD 6 / SC 4 / CS 4 / CL 4 / OQ 4）。
> 这是文档自身漂移，以表格为准。

**指标域与业务链路是一一对应的**：BM 对品牌与市场、MK 对营销与获客、SL 对销售与转化、
PD 对产品与研发、SC 对供应链与物流、CS 对客服与售后、CL 对客户体验与忠诚、OQ 对运营与质量。
第九条"反直觉洞察"没有对应指标域——它靠人工发现，不靠阈值触发。

#### 7.3 九条业务链路，逐条看

| 业务链路 | 指标 | 故事线 | 代表触发条件 | 主责部门 |
|---|---|---|---|---|
| 品牌与市场 | BM-1 VOC_NPS_adjusted / BM-2 ATI / BM-3 ITI / BM-4 CEG / BM-5 SLI | S01 北极星崩塌、S02 广告信任危机、S03 搜索信息黑洞、S04 竞品情感失守、S05 社媒负面先兆 | NPS < 30 或周环比 > 10pp（P0）；广告信任 < 60 | 品牌市场中心 |
| 营销与获客 | MK-1 SCI / MK-2 PPD / MK-3 PFR | S06 种草转化率低迷、S07 价格感知崩塌、S08 促销承诺不兑现 | 种草转化信心 < 40 | 电商运营部 |
| 销售与转化 | SL-1 PMF / SL-2 PAI / SL-3 ICL | S09 购买动机转化瓶颈、S10 促销信任危机、S11 库存-投诉螺旋 | 依指标阈值 | 电商运营部 / 仓储物流部 |
| 产品与研发 | PD-1 PLH / PD-2 TUI / PD-3 SPH / PD-4 DA / PD-5 SPC / PD-6 QVC | S12 品线健康度恶化、S13 标签紧急度风暴、S14 SPU 问题热力爆发、S15 产品衰退加速、S16 策略包修复无效、S17 品质波动异常 | 品线健康度、品质波动系数越界 | 产品中心 |
| 供应链与物流 | SC-1 LSS / SC-2 CLCR / SC-3 PCR / SC-4 LTD | S18 物流满意度滑坡、S19 跨境物流投诉激增、S20 包装投诉集中爆发、S21 物流时效系统性偏差 | 物流满意度、投诉率越界 | 仓储物流部 |
| 客服与售后 | CS-1 CSS / CS-2 RPI / CS-3 EUR / CS-4 TRR | S22 客服体验恶化、S23 退换货痛苦加剧、S24 投诉持续升级、S25 信任恢复失败 | 客服满意度、投诉升级率越界 | 全球客服中心 |
| 客户体验与忠诚 | CL-1 RWI / CL-2 RSS / CL-3 NMPI / CL-4 CAS | S26 推荐意愿不足、S27 复购信号消失、S28 新手妈妈流失加剧、S29 高价值用户沉默 | 推荐意愿、复购信号越界 | 品牌市场中心 / 电商运营部 |
| 运营与质量 | OQ-1 P0R / OQ-2 SSR / OQ-3 DSR / OQ-4 REE | S30 P0 触发率飙升、S31 安全问题信号、S32 部门 SLA 不达标、S33 风险暴露度超限 | P0 触发率、安全信号率越界 | 品质管理中心 |
| 反直觉洞察 | 无阈值触发 | S34 竞品迁移链断裂、S35 二手转让原因映射、S36 用户 DIY 维修信号、S37 价格-期望错配陷阱 | 人工发现 | 品牌市场中心 / 产品中心 / 电商运营部 |

**这张表就是"按业务价值梳理"的答案**：每条链路都有指标、有故事线、有阈值、有主责部门、有 SLA。
43 条规则的 SLA 分布：24h 5 条（S05/S13/S30/S31）、72h 9 条、168h 25 条、336h 4 条。
37 条故事线的完整清单（业务链路 / 触发指标 / 主责部门 / 对应字典簇 / 策略包）见**附录 F**。

#### 7.4 单条故事线怎么讲：六段式

37 条共用一套叙事框架（`13_voc_insight_storylines.md` 第一节）：

| 段 | 回答 | 关键产出 |
|---|---|---|
| 1. 信号发现 What | 数据发现什么异常 | 触发指标 + 当前值 + 基准对比 + **SRAC 四维评分**（Severity / Reach / Actionability / Confidence） |
| 2. 根因归因 Why | 为什么发生 | Top-3 根因标签 + 情感分布 + 平台/国家/SPU 细分 + **证据强度** + Top-3 消费者原话（带 review_id） |
| 2.5 反直觉洞察 Wait | 什么和直觉相反 | 直觉认知 → 反直觉发现 → 深层机制 → 高后果信号 |
| 3. 影响评估 So What | 影响多大 | 用户规模 / revenue at risk / NPS 拖累 / 竞品迁移信号 |
| 4. 行动建议 Now What | 做什么 | `strategy_package` + `dept_owner` + 优先级 + 修复周期 + **预期指标变化** |
| 5. 持续监控 How | 怎么跟踪 | 监控指标 + 频率 + 预警阈值 + 下次复盘 |

**第 2.5 段是这套方法的核心主张**：最有价值的信号往往不在高频词里，而在
"高证据强度、强迁移意图、强机制解释"的少数样本里。

证据强度四级：`★` 主观抱怨 → `★★` 多用户共识 → `★★★` 带实物拆解/图片 → `★★★★` 可复现实验。

#### 7.5 触发矩阵：从指标异常到部门动作

`indicator_storyline_matrix.csv`（43 行，受控副本在 `configs/auto-labeling/`，两份 SHA 一致 `c017e7f3…`）：

| 字段 | 作用 |
|---|---|
| `indicator_code` + `threshold_op` + `threshold_value` | 什么条件算异常 |
| `storyline_trigger` | 命中哪条故事线 |
| `trigger_priority` | P0 / P1 |
| `auto_notify_dept` | 通知哪个部门 |
| `sla_hours` | 多久内必须响应 |
| `escalation_storyline` | 升级到哪条故事线 |

示例（S01 北极星崩塌）：

| 条件 | 优先级 | 部门 | SLA |
|---|---|---|---|
| `BM-1 < 30` | P0 | 品牌市场中心 | 72h |
| `BM-1 周环比 > 10pp` | P0 | 品牌市场中心 | 72h |

**这是设计与生产之间唯一"已经写成机器可读"的一环**——但它没有被任何生产调度器读取。

#### 7.6 与当前字典的覆盖关系

37 条故事线通过 `story_lines` 字段关联到字典的问题簇。实际覆盖率（本次只读统计）：

| 项 | 数值 |
|---|---:|
| 故事线引用的簇 | 19 个 |
| 其中字典存在 | 16 个 |
| 引用但字典不存在 | 3 个（价格锚点偏差、可维修性信号、竞品迁移叙事） |
| 字典有但无故事线覆盖的簇 | 11 个 |
| 未覆盖簇涉及行数 | 286 行（占去模板后 2,346 行的 12.2%） |

**结论**：覆盖不是全的。3 个簇是"故事线有、标签没有"，11 个簇是"标签有、故事线没有"。
两边都需要治理，但不是同一个问题。

#### 7.7 旧版 4 条诊断专题的存续状态

| 旧版故事线 | 当前 `diagnosis_topic` | 行数 | 状态 |
|---|---|---:|---|
| 承诺偏差 | `专题2:承诺偏差诊断` | 435 | 保留，对应 S08/S10 |
| 信任恢复 | `专题3:信任恢复与效率` | 121 | 保留，对应 S25 |
| 国家 × SKU Gap 聚类 | `专题4:国家×SKU的Gap聚类` | 49 | 保留 |
| 证据不足导致备选集失败 | — | **0** | **丢失**，37 条里也没有对应项 |
| （新增）AIPL 全节点扫描 | `专题1:AIPL全节点健康度扫描` | 1,495 | 新增，替代第 4 条 |

#### 7.8 生产看板的 L0–L5 是阅读路径

| 层 | 内容 | 给谁看 |
|---|---|---|
| L0 总导航 | 业务地图、角色入口 | 所有人 |
| L1 全局总览 | Top 风险、Top 机会 | 管理层 |
| L2 部门 cockpit | 7 个部门 | 部门负责人 |
| L3 深度诊断 | 健康度、产品、服务、品牌、行动队列 | 分析师 |
| L4 洞察专题 | I1 标签共现 / I2 AIPL 时序 / I3 跨品线 / I4 平台偏差 / I5 画像 / I6 地理 / I7 竞品 / I8 预测 / I9 因果 / I10 自动叙事 | 专题分析 |
| L5 机会挖掘 | 品牌·品线·SPU 四象限 | 策略 |

它和 37 条故事线**不是同一层**：L0–L5 是"从哪进、往哪钻"，37 条是"钻进去之后怎么讲"。

#### 7.9 设计 vs 实现：三处对不上

| 项 | 设计口径 | 实现口径 |
|---|---|---|
| BM-1 | `Σ(promoter×w) − Σ(detractor×w) / Σ(all×w_max)`（加权） | `(正向 − 负向) / 总数 × 100`（未加权） |
| BM-2 | 广告信任指数 ATI | **已被占用为 `BM-2-Coverage`** |
| BM-3 | 信息透明度 ITI | **已被占用为 `BM-3-NegRate`** |
| 指标总数 | 33 个业务指标 | `mv_atomic_indicators_v1` 只产出 SAT-节点 + 3 个系统指标 |

**BM-2/BM-3 是编号冲突，不是同名同义**：设计里的 BM-2 是广告信任指数，
实现里的 BM-2 是打标覆盖率。引用时必须写全称（`BM-2-Coverage`），不能只写 BM-2。

33 个业务指标里，只有 BM-1 在实现中有对应物（且公式不同），其余 32 个没有 SQL。
`voc-indicator-registry-stable.csv` 的 43 行里也只有 4 行标注了 `superset_dataset`。

#### 7.10 一条完整叙事，走得到第几步

以"核心体验问题"为例，把第 6 节的指标串起来，对照六段式：

| 段 | 能不能自动走 | 靠什么 |
|---|---|---|
| 1 信号发现 | ✅ | `mv_dept_health_daily.neg_rate` + `action_score` |
| 2 根因归因 | ⚠️ 部分 | 能下钻标签与画像；**证据强度、消费者原话没有自动产出** |
| 2.5 反直觉洞察 | ❌ | 无实现，全靠人工 |
| 3 影响评估 | ❌ | `revenue_at_risk` 零实现（GAP-12） |
| 4 行动建议 | ⚠️ 部分 | 有 `dept_owner` / `action_level`；无 `strategy_package` 执行与预期值 |
| 5 持续监控 | ⚠️ 部分 | 有 `neg_rate` 趋势；**没有行动前后的对比追踪** |

**六段里只有第一段能全自动。** 这是当前系统与"37 条故事线方法论"之间的真实距离——
方法在，数据有一部分，自动化链路没接上。

---

### 8. 业务能做什么、不能做什么

#### 8.1 能做的

| 能力 | 依赖 | 前提 |
|---|---|---|
| 定位问题集中在哪个部门/标签 | `dept_owner` + `neg_rate` | 标签有 `dept_owner`（生产 21 列里有） |
| 看趋势与预警 | `mv_dept_trend`、`node_dynamic_threshold` | 周粒度，历史 84–182 天窗口 |
| 分平台/国家对比 | `v_platform_tag_neg_rate`、`country_tag_diff` | 有 country 字段 |
| 找共现关系 | `tag_cooccurrence_v1` | 存在"反直觉共现"专题 |
| 看画像差异 | `v_persona_neg_rate_diff` | **样本很薄，1.5% 覆盖** |

#### 8.2 不能做的（必须明说）

| 不能做 | 原因 | 证据 |
|---|---|---|
| 算"这件事值多少钱" | `revenue_at_risk` 全仓零实现 | GAP-12，`14_voc_value_chain_gap_analysis.md:383-401` |
| 追踪行动效果 | 周报只有目标值（如"下降 30%"），无实际变化追踪 | 同上 GAP-12 |
| 按故事线驱动看板 | `story_lines`/`diagnosis_topic` 未进生产 `dim_tag_v6` | 生产表 21 列 |
| 声称 Persona 覆盖率 | 只有 2026-08-10 的 1.5% 快照 | 2026-09-30 只读核对未含该字段 |
| 用七节点描述标签 | 当前字典是五值 | 第 0.2 节 |

#### 8.3 覆盖盲区（2026-08-10 快照）

| 平台 | 打标覆盖率 | 说明 |
|---|---:|---|
| zendesk_erp | 66.2% | 主力来源 |
| trustpilot | 64.0% | 较好 |
| amazon | 36.0% | 待全量打标 |
| meltwater | 9.3% | 低 |
| community/youtube/tiktok/twitter | ~0% | 基本未覆盖 |

社媒近乎零覆盖意味着：**"兴趣阶段"和"品牌认知阶段"的洞察目前基本是空的**，
尽管字典在这两段有 232 个标签。

---

## Part II — 设计视角：标签是怎么打出来的

### 9. 总体架构：四段式

```mermaid
flowchart TD
  A["输入文本"] --> B["① 规则候选<br/>keywords / consumer_phrases / scope 过滤"]
  B -->|无候选| X["不调 LLM<br/>直接 NEEDS_REVIEW"]
  B -->|有候选| C["② LLM 精修<br/>只能从候选里选"]
  C --> D["③ 闭集校验<br/>不在 release 闭集即丢弃"]
  D --> E["④ 兜底归并<br/>空主题 + 正/负情感 → 兜底桶"]
  E --> F["输出"]

  classDef rule fill:#e8f0fe,stroke:#4285f4,color:#000
  classDef llm fill:#fce8e6,stroke:#ea4335,color:#000
  classDef chk fill:#e6f4ea,stroke:#34a853,color:#000
  class B,X rule
  class C llm
  class D,E chk
```

**为什么不让 LLM 直接看全量字典**：
- token 成本：4,783 个标签的卡片塞不进上下文；
- 精度：候选越少，模型越不容易选错；
- 可解释：候选是规则给的，能回答"为什么这个标签被考虑过"。

**三处实现共享这个模式，参数不同**（第 12 节）。

---

### 10. 候选选择与 K 值

#### 10.1 K 是什么

K = 送进 prompt 的候选标签数量。

| 场景 | K 选项 | 当前值 | 状态 |
|---|---|---|---|
| API2 主题闭集 | 40 / 80 / 120 | **80** | `provisional_k=80`，`selected_k=null` |
| 批处理 / SPU | 5 / 10 / 15 | **10** | `selected_k=10` |

K=80 是 provisional，含义是：**在拿到 ≥300 条人工确认金标且 `recall@K ≥ 99%` 之前，不得升格。**

#### 10.2 为什么 K 值不能随便调

2026-09-30 的消融实验（`configs/tag-dictionaries/mappings/v76-merge-candidate-v1/voc-v7.6-candidate-ablation.md`）：

| 实验 | 结果 |
|---|---|
| K=5 → 10 → 20 → 40 → 80 → 120 → 200 | 0.967 → 0.980 → 0.987 → 0.987 → 0.987 → 0.993 → 1.000 |
| `keywords_en` 置空 | **−18.3pp**（唯一主导字段） |
| `consumer_phrases` 置空 | −2.6pp |
| `names` / `definition` 置空 | 0 |
| 闭集 vs 全量字典作候选池 | 都是 0.987，不可区分 |

**结论**：K=20/40/80 在本口径下不可区分；决定 recall 的是 `keywords_en` 的质量，不是候选数量。

#### 10.3 每来源的 scope 策略（全量打标）

`configs/voc/full-labeling-v7.6-final.json`：

| 来源 | chunk | 可用 scope |
|---|---:|---|
| amazon | 50 | L0 + L1 + L2 + L2-SPU |
| trustpilot | 50 | L0 + L1 + L2 + L2-SPU |
| reddit | 50 | L0 + L1 + L2 + L2-SPU |
| zendesk | 20 | L0 + L1 |
| facebook | 50 | L0 + L1 |
| meltwater / community / youtube / tiktok / twitter / instagram | 100 | 仅 L0 |

**逻辑**：只有带品类/SPU 上下文的来源才给专属标签；社媒只有文本，只给通用标签。

---

### 11. Prompt 契约与输出校验

#### 11.1 系统契约是硬编码的

API1 的 `FIXED_SYSTEM_CONTRACT`（`src/voc_labeling_service/worker/provider_adapter.py:15-23`）
用 `_fixed_contract_only` 强制不可替换——调用方不能改系统提示。

候选卡片只传四个字段：`tag_id / display_name / short_definition / matched_keywords`
（`worker/models.py:13-18`）。**不传完整字典**。

#### 11.2 输出校验有四道

| 校验 | 规则 | 失败处理 |
|---|---|---|
| 结构 | 必须恰好含 `labels / semantic_summary / needs_manual_review` | 多余字段打 flag |
| 闭集 | `tag_id` 必须同时在候选集 **和** release 闭集 | 丢弃，打 `tag_not_in_candidate_set` |
| 置信度 | 有限、∈[0,1]、≥ `confidence_floor` | 丢弃 |
| 证据 | `evidence_span` 必须能在原文找到 | 丢弃 |

去重后最多 5 个标签（`contracts/output.py:57-64`）。

#### 11.3 质量门禁再做一次闭集检查

`quality/report.py:77-119`：
`invalid_tag`（不在 release）、`orphan_tag`（canonical 映射不一致）——
任一存在即整批 `BLOCKED`。

**这是双重保险**：normalizer 丢一次，quality gate 再查一次。因为闭集泄漏的代价是历史数据不可解释。

---

### 12. 三条运行路径

| 维度 | API1 异步 | API2 同步 | 全量批处理 |
|---|---|---|---|
| 入口 | `POST /v1/review-label-jobs`、`POST /v1/label-jobs` | `POST /v1/nps-label` | `full_labeling_candidate.py` + fake gate |
| 响应 | 202 + job_id | 同步返回 | 无（产出 staging artifact） |
| 并发 | 4 worker replica × claim 1；job 内行串行 | 全局 4，第 5 个 429 | 11 来源分区，fake gate 并发 4 |
| 超时 | Provider 90s | Provider 90s，总 100s | 按 chunk |
| 重试 | 队列指数退避（5s→300s，最多 3 次）；durable 模式 `max_provider_attempts=1` | `max_attempts=2` | Provider 链 Kimi → DeepSeek flash → DeepSeek pro |
| 预算 | 单 job $0.02，`max_rows=20` | 无显式预算 | 无 |
| 落库 | 结果快照不可变，按 `service_row_id` 去重 | 不落库 | staging 表，`commit_authorized=False` |
| release header | `X-Schema-Version` / `X-Service-Release` / `X-Request-ID`；字典在请求体 | 6 个 header + `X-NPS-Provenance` | 无 |
| 候选范围 | 单 review 仅 L0 通用；批量可按 category/SPU | 主题闭集 2,581 | 按来源 scope |

**三条路径的候选规则不同，这是最容易踩的坑**：
同一段文本走 API2 和走批处理，可能得到不同标签——因为 K 值、scope 和候选池都不一样。

---

### 13. 字典构建与 release

#### 13.1 确定性构建链

```
canonical CSV
  → 构建器（Python，纯函数）
  → release manifest（含三资产 SHA）
  → --check 逐字节比对
```

`build_voc_v76_release_set.py --check` 会重新在内存渲染全部产物，与磁盘逐字节比较，
缺失或不同返回 1（`:1230-1237`、`:1267-1287`）。

**校验对象**：final/rc 全量 CSV、主题闭集、累计映射、两个 batch config、
API1 source/overlay/manifest、每个 release 的 manifest/README/evidence。

#### 13.2 三资产 SHA 是 release 的身份

每个 release manifest 必须绑定三份字典的 release id + SHA256：
`tag_dictionary` / `persona_dictionary` / `sentiment_dictionary`（`src/voc_dictionary/release.py:266-272`）。

判据：**三个消费者必须报告相同的 release 和 SHA**，否则 promotion 不成立。

#### 13.3 v7.4.1 → v7.5.1 → v7.6 的派生链

| 版本 | 做了什么 | 关键变化 |
|---|---|---|
| v7.4.1 | 方案 A：物理合并退役 | praise 退役；新增兜底桶 235/236；35 列定型 |
| v7.5.1 | 结构修复 | T2 结构 + A3 `positive_theme` 1,998 + D3-b `entity` 18；非 inactive 3,145 |
| v7.6 | 同义簇归并 + 品牌出库 | 169 簇 / 542 条成员退役 / 138 个 `L0-GEN` 换发；非 inactive 2,603 |

**v7.6-rc 与 v7.6 final 内容逐字节一致**，差异只在 Owner 追认与 release 身份。

映射表：`tag_merge_mapping_v7.5_to_v7.6.csv`（2,817 行），覆盖守卫保证 v7.5.1 中存在而 v7.6 缺失的 138 个 id 全部可解析。

#### 13.4 当前运行默认（三处口径不一致）

| 位置 | 写的默认 |
|---|---|
| SSOT 路径表 | API1 = v7.4.1，批处理 = v7.4.1 |
| AGENTS §3 | API1 本地投影 = v7.5.1 |
| 实际运行配置 | API1 = `voc-v7.6-yewu-feedback-candidate`；API2 = v7.6 主题闭集 |
| 代码 | `default_strategy_path()` 已切 v7.6；`CandidateRunIdentity` 仍钉 v7.4 |

**正确表述**："以运行配置为准，文档口径待收敛。"不要挑一个写成唯一默认。

---

### 14. 数据接入与全量打标

#### 14.1 11 个来源分区

`amazon / zendesk / trustpilot / meltwater / community / youtube / tiktok / twitter / reddit / instagram / facebook`

每个分区独立：chunk size、可用 scope、checkpoint、失败重试。

#### 14.2 单源 keyset 查询

```sql
WHERE source_name = %s
  AND voc_tags = '[]'
  AND length(voc_text) > 10
  AND voc_id > %s      -- checkpoint
ORDER BY voc_id
LIMIT ...
```

`full_labeling_candidate.py:317-348`。**不排序全表扫描**，用 `voc_id` 游标续跑。

#### 14.3 checkpoint v2 绑定五类身份

`voc.full-labeling-checkpoint.v2` 的 key 是以下内容的 SHA256：

| 绑定项 | 作用 |
|---|---|
| source snapshot | 数据没变才可续跑 |
| dictionary release + SHA | 字典变了不能复用 |
| provider / model | 换了模型不能复用 |
| prompt schema 版本 | prompt 变了不能复用 |
| 三资产 SHA + strategy SHA | 任何一项变了都不能复用 |

**设计意图**：checkpoint 记录的是"在什么条件下跑到第几行"。条件一变，进度作废。

#### 14.4 staging v2 三资产 provenance

`voc.full-labeling-staged-artifact.v2`：

- 只接受闭集内的 tag_id / persona / NPS 五档；
- 逐行记录 `nps_provenance`（`tag_rule_v1` / `provider_direct`）和
  `persona_provenance`（`none` / `rule_candidate_v1` / `provider_confirmed`）；
- 禁止 raw VOC 文本落盘；
- 写入是 fsync + 原子 rename；
- `BatchUpsertPlan.commit_authorized = False`，默认不提交。

**现状**：这套合同只有 fake-provider gate 在执行，没有生产 runner。
真实 Provider 的 Persona 确认从未执行过。

---

### 15. 失败关闭矩阵

#### 15.1 Provider 侧（7 类）

`full_labeling_fake_gate.py:60-66`：

| 失败类型 | 期望行为 |
|---|---|
| `insufficient_balance` | 降级到链路下一个 Provider，全失败即 `ProviderChainUnavailableError` |
| `rate_limited_429` | 同上（可重试） |
| `timeout` | 同上（可重试） |
| `invalid_json` | 不可重试，该行失败 |
| `truncated` | 不可重试 |
| `partial_array` | 不可重试 |
| `invalid_tag_output` | 丢弃该标签，不整行失败 |

#### 15.2 服务侧

| 场景 | 行为 |
|---|---|
| API2 并发超限 | 429 + `Retry-After: 1` |
| API2 Provider 不可用 | 503 `PROVIDER_UNAVAILABLE` |
| API2 无有效标签且无兜底 | 503 `provider_no_valid_candidate_tags` |
| API2 输入含 PII | 422 `SENSITIVE_DATA_DETECTED` |
| API2 启动时 env release 与 manifest 不一致 | **启动即 RuntimeError** |
| API1 配额超限 | 429 `QUOTA_EXCEEDED` |
| API1 提交闸门争用 | 429 `SUBMISSION_BUSY` |
| API1 字典 release 不可用/哈希不匹配 | 409 |
| 批处理 staging 未授权提交 | `staging_commit_not_authorized` |

**设计原则**：宁可整批失败，也不写一条不可解释的数据。

---

## Part III — 质量与边界

### 16. 质量门禁体系

六层 Gate（`docs/workflows/workflow-voc-labeling-quality-evaluation-stable.md`）：

| 层 | 检查什么 | 失败后果 |
|---|---|---|
| 输入层 | 格式、字段映射、PII | 拒绝输入 |
| 字典层 | 三资产 SHA、闭集一致性 | release 不可用 |
| 模型层 | Provider 可用性、失败矩阵 | 停止批次 |
| 生产层 | coverage、neg_rate 分布、闭集泄漏 | 停止发布 |
| 覆盖率 | 打标率阈值 | 预警 |
| 洞察可用性 | 指标是否有足够样本 | 标记"不可用于洞察" |

### 17. 证据台账

**每一行都要带强度边界，不能只抄数字。**

| 证据 | 数值 | 分母/口径 | 强度边界 |
|---|---|---|---|
| 确认金标 | 448 条 | 118 确认 + 330 修正 | L2，可确定性重建 |
| 验收 recall@10/40/80/120 | 1.0 | **仅 42 行共同行集** | 不是 448 条口径 |
| 448 口径 recall@80 | **0.987** | 153 条可计分 | K=200 才到 1.000 |
| 448 口径 recall@200 | 1.000 | 153 条可计分 | — |
| P0 recall@5 | 1.0（6/6） | 概念级（应用 id 别名） | 无别名时 0.333；6 实例小样本 |
| v7.6 Provider canary | 10/10 不变量通过 | 10 例 | **10 例不足以支撑质量结论** |
| canary expected-tag 命中 | 4/10 → 按 id 迁移归一 8/10 | 10 例 | 独立质量信号，**不是 promotion 条件** |
| 消融 | K=20/40/80 不可区分（0.987） | 153 条可计分 | 只证明检索覆盖，不证明 Provider 质量 |
| 金标中不可检索期望 | 114 条 | 448 条中 | 106 praise 退役 + 8 problem 退役待业务裁定 |

**引用规则**：说 `recall=1.0` 必须同时说"42 行分母"；说 `promotion=ready` 必须同时说"公司 ACK 未部署"。

### 18. 证据分层与禁止表述

| 层 | 能证明 | 不能证明 |
|---|---|---|
| L1 local discovery | 本机/仓库配置存在 | 公司云资源不存在 |
| L2 local / CI | 合同、失败关闭、确定性打包、fake 路径 | 真实模型质量、生产吞吐、已部署 |
| L3 preserved（2026-08-10） | 当日行数、覆盖率、BI 资产数 | 今天的状态 |
| L3 refreshed（2026-09-30） | 当日 `voc_bi` 只读行数 | 差异原因 |
| pending / blocked | 缺输入或授权 | 已失败或已豁免 |

**禁止句式 → 正确句式**：

| 不能说 | 应该说 |
|---|---|
| "--check 通过，已验证" | "本地校验通过" |
| "fake-provider 通过，Provider 行为正确" | "合成链路通过，真实 Provider 未验证" |
| "构建器跑通，生产可用" | "构建器确定性通过，生产未部署" |
| "canary 10/10，质量达标" | "10 例不变量通过，样本不足以支撑质量结论" |
| "v7.6 是 final，已发布" | "v7.6 是 L2 字典级 final；公网评估实例已切，公司 ACK 未部署" |
| "NPS 覆盖率 100%" | "2026-08-10 快照中规则聚合覆盖 100%" |

### 19. 已知冲突与未决项

这些是仓库里真实存在的不一致，写文档时不能装作不存在。

| # | 冲突 | 两个口径 | 处置 |
|---|---|---|---|
| 1 | `voc_bi` 行数 | 2026-08-10：892 万 / 624 万；2026-09-30 只读：272.7 万 / 271.6 万 | 原因未经推断，需数据 Owner 确认（V76-GOV-02） |
| 2 | v7.6 promotion | manifest 顶层 `ready`；同文件 `owner_ratification.note` 写"仍为 blocked" | 以 `ready`（0 blockers）为准，但注明"仅仓库内条件成立" |
| 3 | 历史合并目标 | Owner 追认接受 1,434 条；manifest `forward_targets` 写 1,436 | 保留两个口径，注明未解释 |
| 4 | API2 429 响应头 | nginx 补丁硬编码 `voc-v7.4-api-theme-closed-set` | 正常响应由 app 计算（v7.6），429 路径可能报旧值 |
| 5 | API1 字典投影 | 35 列 → 9 列，丢 `tag_nature` 与 `negation_cues` | 导致 `negative_blockers` 实际为空 |
| 6 | 画像 DDL | `01_master_data_ddl.sql` 写 55 行 / `P-L2-*`；权威 CSV 是 82 行 / `PER-*` | 未收口 |
| 7 | 运行默认 | 见 13.4，四处口径不一致 | 以运行配置为准 |
| 8 | Superset 计数 | 29/145/51（2026-06-16）vs 30/151/53（2026-08-10） | 引用必须带日期 |
| 9 | `dim_tag_v6` 生产 vs 字典 | 生产 21 列 3,146 行；离线 v7.6 35 列 4,783 行 | 两套结构，不可互推 |
| 10 | `indicator_baseline` | 文档写"516 条指标"；实际是 3 个 BM × 172 期 = 516 行观测 | 写"516 个观测" |

### 20. 版本沿革

| 版本 | 时间 | 改变行为的变化 |
|---|---|---|
| v6.4 | 2026-08 | 新增 `tag_status` / `sentiment_intensity`；L0-GEN-175/199 转 internal |
| v6.5 | 2026-08 | 不可变基线，2,354 标签 |
| v6.5.1 | 2026-08 | 统一候选 manifest，754 主题闭集 |
| v7.3 | 2026-08 | AIPL 压缩：`P1→P`、`P2→P`、`Purchase→A` |
| v7.4 | 2026-09-01 | 35 列定型，新增 `tag_nature` |
| v7.4.1 | 2026-09-07 | 方案 A：praise 退役 + 兜底桶 235/236 |
| v7.5.1 | 2026-09-24 | 结构修复 + `positive_theme` 归因资格恢复 + entity 退出 NPS |
| v7.6 | 2026-09-30 | 169 簇同义归并；非 inactive 3,145 → 2,603 |

**只列改变行为或结构的节点，不列纯文案修订。**

---

## 附录

### A. 35 列速查

见第 2.1 节。完整表头：

`tag_id, name_cn, name_en, definition, aipl_node, theme, sentiment, proxy_nps_role,
sentiment_intensity, keywords_en, dept_owner, default_priority, risk_level, source_type,
tag_status, tag_scope, product_line, voc_category, spu_id, sat_indicator_code,
sat_indicator_name, diagnosis_topic, consumer_card, business_impact, consumer_phrases,
story_lines, strategy_package, biz_action, problem_type, intent_type, trigger_must_have,
trigger_must_not_have, trigger_confidence_floor, trigger_negative_example, tag_nature`

### B. release 清单（当前相关）

| release | 行数 | 状态 | 用途 |
|---|---:|---|---|
| `voc-v7.6-final` | 4,783 | final，promotion ready | 批处理/SPU 全量字典 |
| `voc-v7.6-api-theme-closed-set-final` | 2,583 | final，promotion ready | API2 主题闭集 |
| `voc-v7.5.1-final` | 4,783 | final（回切用） | 上一版 |
| `voc-v7.4.1-final` | 4,783 | final | 上一版运行默认 |
| `voc-v7.4-api-theme-closed-set-final` | 741 | final（存档） | 历史闭集 |

### C. 四套故事线对照

见第 0.1 节（辨识）与第 7 节（37 条故事线的业务结构）；37 条全表见**附录 F**。

### D. 术语

| 术语 | 含义 |
|---|---|
| 闭集（closed set） | LLM 只能返回预设列表里的标签，不得自创 |
| 候选（candidate） | 规则层筛出、送进 prompt 的标签子集 |
| K | 送进 prompt 的候选数量 |
| scope | 标签的适用范围（L0/L1/L2/L2-SPU） |
| provenance | 结果来源标记（规则算出 / Provider 直出） |
| fail-closed | 条件不满足就报错，不返回默认值 |
| promotion | 字典从候选升级为可发布的动作 |

### E. 文档地图

| 想知道 | 去哪 |
|---|---|
| 项目当前状态（唯一权威） | `docs/architecture/architecture-voc-project-current-state-stable.md` |
| 能力图谱与门禁 | `docs/architecture/architecture-voc-product-capability-map-vnext.md` |
| 字典版本关系 | `docs/architecture/architecture-voc-tag-dictionary-version-current-stable.md` |
| 打标治理合同 | `docs/workflows/workflow-voc-auto-labeling-governance-stable.md` |
| 质量评估流程 | `docs/workflows/workflow-voc-labeling-quality-evaluation-stable.md` |
| 本文（方法论总览） | 本文件 |
| 旧版（已失效） | `archive/projects/report02/01_VOC方案设计/02_标签治理与宽表/15_VOC标签打标逻辑与技术方法总览.md` |

### F. 37 条洞察故事线全表

**来源**：`system_data/main_dim/governance/13_voc_insight_storylines.md`（100 KB）。
**状态**：`【离线已有】`——该文件位于 `system_data/`，被 `.gitignore:43` 排除，**未入版本控制、未接生产 BI**。
下表按原文顺序完整转录，供检索与对照；每条故事线的六段式详解见原文（其中 15 条为详解版，22 条为速查版）。

| # | 故事线 | 业务链路 | 触发指标 | 主责部门 | 对应字典簇 | 策略包 |
|---|---|---|---|---|---|---|
| S01 | 北极星崩塌：NPS 异常下滑 | 品牌与市场 | VOC_NPS_adjusted | 品牌市场中心 | 核心体验问题 | 核心体验改良包 |
| S02 | 广告信任危机 | 品牌与市场 | ATI | 品牌市场中心 | 信任校验 | 信息架构优化包 |
| S03 | 搜索信息黑洞 | 品牌与市场 | ITI | 品牌市场中心 | 卖点认知偏差 | 信息架构优化包 |
| S04 | 竞品情感失守 | 品牌与市场 | CEG | 品牌市场中心 | 竞品隔离诊断 | 竞品差异化包 |
| S05 | 社媒负面先兆 | 品牌与市场 | SLI | 品牌市场中心 | 人群内容匹配 | 人群内容匹配包 |
| S06 | 种草转化率低迷 | 营销与获客 | SCI | 电商运营部 | 卖点认知偏差 | 核心卖点校准包 |
| S07 | 价格感知崩塌 | 营销与获客 | PPD | 电商运营部 | 价值感争议 | 价值表达优化包 |
| S08 | 促销承诺不兑现 | 营销与获客 | PFR | 电商运营部 | 承诺偏差 | 承诺一致性校对包 |
| S09 | 购买动机转化瓶颈 | 销售与转化 | PMF | 电商运营部 | 价值感争议 | 价值表达优化包 |
| S10 | 促销信任危机 | 销售与转化 | PAI | 电商运营部 | 承诺偏差 | 承诺一致性校对包 |
| S11 | 库存-投诉螺旋 | 销售与转化 | ICL | 仓储物流部 | 履约体验 | 履约提速包 |
| S12 | 品线健康度恶化 | 产品与研发 | PLH | 产品中心 | 核心体验问题 | 核心体验改良包 |
| S13 | 标签紧急度风暴 | 产品与研发 | TUI | 产品中心 | 质量风险闭环 | 质量风险防控包 |
| S14 | SPU 问题热力爆发 | 产品与研发 | SPH | 产品中心 | 核心体验问题 | 核心体验改良包 |
| S15 | 产品衰退加速 | 产品与研发 | DA | 产品中心 | 核心体验问题 | 核心体验改良包 |
| S16 | 策略包修复无效 | 产品与研发 | SPC | 产品中心 | 质量风险闭环 | 质量风险防控包 |
| S17 | 品质波动异常 | 产品与研发 | QVC | 产品中心 | 质量风险闭环 | 质量风险防控包 |
| S18 | 物流满意度滑坡 | 供应链与物流 | LSS | 仓储物流部 | 履约体验 | 履约提速包 |
| S19 | 跨境物流投诉激增 | 供应链与物流 | CLCR | 仓储物流部 | 履约体验 | 履约提速包 |
| S20 | 包装投诉集中爆发 | 供应链与物流 | PCR | 仓储物流部 | 使用负担 | 场景适配优化包 |
| S21 | 物流时效系统性偏差 | 供应链与物流 | LTD | 仓储物流部 | 承诺偏差 | 履约提速包 |
| S22 | 客服体验恶化 | 客服与售后 | CSS | 全球客服中心 | 服务体验断点 | 一次解决提升包 |
| S23 | 退换货痛苦加剧 | 客服与售后 | RPI | 全球客服中心 | 售后闭环能力 | 售后服务SOP包 |
| S24 | 投诉持续升级 | 客服与售后 | EUR | 全球客服中心 | 售后闭环能力 | 售后服务SOP包 |
| S25 | 信任恢复失败 | 客服与售后 | TRR | 全球客服中心 | 信任恢复 | 售后服务SOP包 |
| S26 | 推荐意愿不足 | 客户体验与忠诚 | RWI | 品牌市场中心 | 复购准备度 | 复购激活包 |
| S27 | 复购信号消失 | 客户体验与忠诚 | RSS | 电商运营部 | 复购准备度 | 复购激活包 |
| S28 | 新手妈妈流失加剧 | 客户体验与忠诚 | NMPI | 产品中心 | 新手上手断点 | 核心体验改良包 |
| S29 | 高价值用户沉默 | 客户体验与忠诚 | CAS | 电商运营部 | 高价值客诉治理 | 个性化运营增强包 |
| S30 | P0 触发率飙升 | 运营与质量 | P0R | 品质管理中心 | 质量风险闭环 | 质量风险防控包 |
| S31 | 安全问题信号 | 运营与质量 | SSR | 品质管理中心 | 质量风险闭环 | 合规背书强化包 |
| S32 | 部门 SLA 不达标 | 运营与质量 | DSR | 品质管理中心 | 售后闭环能力 | 一次解决提升包 |
| S33 | 风险暴露度超限 | 运营与质量 | REE | 品质管理中心 | 质量风险闭环 | 质量风险防控包 |
| S34 | 竞品迁移链断裂 | 反直觉洞察 | — | 品牌市场中心 | 竞品迁移叙事 ⚠️ | 竞品差异化包 |
| S35 | 二手转让原因映射 | 反直觉洞察 | — | 电商运营部 | 新手上手断点 | 购买决策优化包 |
| S36 | 用户 DIY 维修信号 | 反直觉洞察 | — | 产品中心 | 可维修性信号 ⚠️ | 核心体验改良包 |
| S37 | 价格-期望错配陷阱 | 反直觉洞察 | — | 电商运营部 | 价格锚点偏差 ⚠️ | 价值表达优化包 |

**⚠️ 标记的 3 个簇在当前字典中不存在**（价格锚点偏差、可维修性信号、竞品迁移叙事），
即故事线有定义但标签没有落点，见第 7.6 节。

**触发阈值与 SLA 不在此表**：43 条规则的完整阈值、优先级、通知部门、SLA 与升级链路在
`indicator_storyline_matrix.csv`（受控副本已入仓 `configs/auto-labeling/`），摘要在第 7.5 节。

**一致性校验**（源文件改动后附录会漂移，用这条命令发现）：

```bash
PYTHONPATH=.:src .venv/bin/python scripts/check_voc_labeling_overview_appendix.py --check
```

通过输出 `{"status": "pass", "rows": {"document": 37, "source": 37}}`，退出码 0；
不一致时逐条列出 `Sxx: <字段> 不一致`，退出码 1；源文件不存在也返回 1（fail-closed）。

---

## 权威映射的同步情况

本文 2026-10-31 由 Owner 授权转正，同日同步了两处原本指向已失效文档的权威映射：

| 位置 | 改前 | 改后 |
|---|---|---|
| `docs/DOC-STANDARD.md` 唯一权威来源表 | "打标完整说明书" → `workflow-voc-labeling-spec-v2.md` | "打标逻辑与技术方法总览" → 本文；旧规范说明书标注为 superseded 历史件 |
| `docs/INDEX.md` 打标工作流段 | `spec-v2` 标"✅ 当前" | `spec-v2` 标"⛔ superseded"；本文作为方法论权威单列 |

`workflow-voc-labeling-spec-v2.md`、`pipeline-v3.md`、`sop-v4.md` 三份文件的正文未改动——
它们自 2026-08-12 起就是 `superseded`，本次只是让索引与规范表承认这个事实。

---

*本文所有数字均来自仓库内文件或本次只读统计；未连接生产数据库、未调用 Provider、未执行任何写入。*
