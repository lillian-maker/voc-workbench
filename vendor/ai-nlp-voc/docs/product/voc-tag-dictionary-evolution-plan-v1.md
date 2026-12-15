---
name: voc-tag-dictionary-evolution-v1
description: 标签字典深度复盘与自进化方案。基于200万+已打标VOC数据，依照MECE原则识别字典7大主要问题，提出字典能力图谱分析、各字段意图解析、工程化迭代方案和标签自进化路线图。当进行字典迭代设计、打标质量优化、标签自进化规划时使用。
doc_type: analysis
module: labeling
status: historical-analysis
created: 2026-08-10
updated: 2026-08-12
superseded_by: docs/architecture/architecture-voc-product-capability-map-vnext.md
owner: self
---

# 标签字典深度复盘与自进化方案

> **历史基线说明（2026-08-12）**：本文以 v6.4 为分析对象，保留其 MECE 方法和问题清单，不再作为当前字典或执行 SOP。v6.5 本地事实、v6.5.1 release、API1/API2 与批处理边界以当前字典版本文档和 vNext 能力图谱为准。

> **数据基础**：200万+已打标VOC（截至2026-08-10）｜字典v6.4（2346标签，34列）
> **分析原则**：MECE（相互独立、完全穷尽）

---

## 一、字典字段意图全景解析

### 1.1 六维字段群架构

```
dim_tag_v6.4_final.csv 的 34 个字段，形成六个功能层：

┌──────────────────────────────────────────────────────────┐
│ Layer 1: 身份识别层（6字段）                              │
│ tag_id / name_cn / name_en / definition                  │
│ tag_scope / source_type                                  │
│ 作用：唯一标识标签，定义边界，供 LLM 识别               │
├──────────────────────────────────────────────────────────┤
│ Layer 2: 分类归属层（6字段）                              │
│ aipl_node / theme / sentiment / proxy_nps_role           │
│ sentiment_intensity / tag_status（v6.4新增）              │
│ 作用：将标签纳入AIPL框架，赋予情感极性和运营状态        │
├──────────────────────────────────────────────────────────┤
│ Layer 3: 业务锚点层（6字段）                              │
│ dept_owner / default_priority / risk_level               │
│ product_line / voc_category / spu_id                    │
│ 作用：把标签与产品线、品类、SPU绑定，指向责任部门        │
├──────────────────────────────────────────────────────────┤
│ Layer 4: 指标体系层（6字段）                              │
│ sat_indicator_code / sat_indicator_name                  │
│ diagnosis_topic / story_lines                            │
│ strategy_package / business_impact                       │
│ 作用：标签→BI指标的桥梁，支持满意度诊断和故事线         │
├──────────────────────────────────────────────────────────┤
│ Layer 5: 运营行动层（4字段）                              │
│ biz_action / problem_type / intent_type / consumer_card  │
│ 作用：标签命中后自动触发对应运营动作，闭环至责任人       │
├──────────────────────────────────────────────────────────┤
│ Layer 6: 触发规则层（6字段）                              │
│ keywords_en / consumer_phrases                           │
│ trigger_must_have / trigger_must_not_have                │
│ trigger_confidence_floor / trigger_negative_example      │
│ 作用：LLM 打标的精确指令，决定打标质量上限              │
└──────────────────────────────────────────────────────────┘
```

### 1.2 各字段承载的核心作用

| 字段 | 使用者 | 承载作用 | 当前健康度 |
|---|---|---|---|
| `keywords_en` | LLM、规则匹配 | 标签命中的词汇证据库，决定召回率 | ⚠️ 平均仅6个词，覆盖不足 |
| `consumer_phrases` | LLM | 真实用户表达泛化，提升语义覆盖 | ⚠️ 平均7个短语，语言风格单一 |
| `trigger_must_have` | LLM | 边界正例规则，防止漏打 | ✅ 活跃标签100%覆盖 |
| `trigger_must_not_have` | LLM | 边界负例规则，防止误打 | ✅ 89%覆盖 |
| `trigger_confidence_floor` | LLM | 质量控制阈值，影响覆盖率vs精度trade-off | ⚠️ 取值混乱（0.7~0.9+，共8种值）|
| `sentiment_intensity` | 规则聚合 | nps_voc_overall_sentiment的核心输入 | ✅ 100%覆盖（v6.4新增）|
| `tag_status` | prompt构建 | 控制哪些标签进入LLM上下文 | ✅ 100%覆盖（v6.4新增）|
| `sat_indicator_code` | BI层 | 标签→满意度指标映射，驱动KPI报表 | ⚠️ SAT_L1_01核心功能承载939个标签（过于集中）|
| `story_lines` | BI看板 | 标签聚合成业务叙事，驱动复盘会话 | ⚠️ 大量标签共用同一故事线（粒度不足）|
| `proxy_nps_role` | NPS计算 | 标签级NPS贡献，三档（promoter/passive/detractor）| 与 sentiment 完全重合（信息冗余）|

---

## 二、200万+ VOC打标数据深度复盘（MECE框架）

### 主要问题总图

```
标签字典问题
├── A. 结构性问题（字典设计层）
│   ├── A1. 幂律失衡：10个标签占50%命中
│   ├── A2. 冗余膨胀：1579个零频标签（67%）
│   └── A3. 语义重叠：多个高频标签定义边界模糊
│
├── B. 覆盖性问题（内容层）
│   ├── B1. 词汇密度不足：高频标签平均仅6个触发词
│   ├── B2. 关键维度空白：竞品、场景、人群标签严重缺失
│   └── B3. 多语言覆盖缺失：中文VOC无中文触发词
│
├── C. 精度性问题（打标质量层）
│   ├── C1. 矛盾共现：正负对立标签同时命中（噪音）
│   ├── C2. 泛化标签滥用：L0-GEN-175「未知」7.3万次
│   └── C3. 置信度阈值不统一：8种不同取值
│
├── D. 指标体系问题（BI对接层）
│   ├── D1. SAT集中：核心功能维度承载939个标签（40%）
│   ├── D2. NPS字段冗余：proxy_nps_role与sentiment完全重合
│   └── D3. 故事线粒度不足：大量标签共用同一故事线
│
└── E. 自进化能力问题（工程层）
    ├── E1. 无监控反馈：不知道哪些标签打错了
    ├── E2. 无增量机制：新出现的问题词汇无法自动扩充
    └── E3. 无质量分层：所有VOC用同一prompt策略
```

---

### A. 结构性问题

#### A1. 幂律失衡：TOP10标签占全部命中的55%

```
TOP 10 标签命中分布（200万+打标中）：
  1. Momcozy（品牌词）        516,437次  8.6%
  2. 整体使用满意              513,825次  8.6%   ← 整体正面
  3. 总体正面                  468,349次  7.8%   ← 整体正面（与上重叠）
  4. 功能失效                  385,064次  6.4%
  5. 产品缺陷                  362,120次  6.0%   ← 与功能失效语义交叉
  6. 产品整体故障               289,223次  4.8%   ← 与功能失效语义交叉
  7. 性能差                    265,316次  4.4%
  8. 产品咨询/使用指导           218,637次  3.6%
  9. 功效问题                   165,020次  2.8%   ← 与性能差语义交叉
  10. 质保/维修/换新             138,166次  2.3%
  ──────────────────────────────────────────
  TOP 10 合计                3,321,957次 55.5%
```

**问题本质**：TOP 10标签捕获的都是"大类别"信号（整体好/整体坏），而非"具体维度"信号。这意味着200万条VOC里，大量有价值的细节信息（哪个功能坏了？什么体验好？哪类用户在说？）被粗粒度标签吞没，失去了BI洞察价值。

#### A2. 冗余膨胀：1579个零频标签

```
tag_status分布：
  active   (>=50次命中)：   539个  23%
  low_freq (1-49次命中)：   226个  10%
  inactive (0次命中)：    1,579个  67%
  internal (噪音/内部)：      2个   0%

零频标签主要构成：
  L2-SPU专属：1120个（239个SPU完全零频）
  L2-品类专属：425个
  L1-品线专属：26个
  L0-通用：8个
```

**问题本质**：字典是面向"未来产品线"设计的，而打标数据来自"已有产品"。L2-SPU标签对应没有评论数据的产品线，永远不会被命中，但占据prompt token空间，稀释LLM对有效标签的注意力。

#### A3. 语义重叠：6组高频标签定义边界模糊

| 重叠组 | 标签对 | 共现次数 | 问题 |
|---|---|---|---|
| 整体正面 | 整体使用满意 + 总体正面 | 3,046 | 同一条VOC被打两个"整体好"标签 |
| 功能故障 | 功能失效 + 产品整体故障 + 产品缺陷 | 2,900+ | 三个标签的触发词高度重叠 |
| 性能负面 | 性能差 + 功效问题 | 1,477 | definition几乎相同 |
| 物流延迟 | 发货延迟 + 配送/发货延迟 | 未统计 | 名称几乎相同 |
| 退货闭环 | 退货请求 + 退货/换货 + 退款请求 | 未统计 | 三层分拆但边界不清 |

---

### B. 覆盖性问题

#### B1. 词汇密度严重不足

所有高频标签的 `keywords_en` 平均仅 **6个词**，`consumer_phrases` 平均 **7个短语**。

以`整体使用满意（513,825次命中）`为例：
```
当前 keywords_en（6个）：
  "happy with purchase", "satisfied customer", "no complaints",
  "works as expected", "pleased with product", "good overall"

实际Amazon VOC中大量出现但未覆盖的表达：
  "love it", "works perfectly", "great product", "really happy",
  "very pleased", "works great", "5 stars", "exactly what I needed",
  "works as advertised", "does the job", "worth every penny",
  "couldn't be happier", "exceeded expectations", "impressed with"...
```

**后果**：LLM必须依赖"理解"而非"匹配"来决定是否打此标签，当prompt中有1000个标签时，LLM理解负担过大，导致高频简单好评词被漏打，进而生成大量空标签。

#### B2. 关键业务维度空白

基于Amazon VOC实际出现频率，以下维度在字典中严重缺失：

| 缺失维度 | VOC中出现频次 | 当前字典覆盖 | 业务价值 |
|---|---|---|---|
| **竞品对比** | Spectra/Elvie/Willow/Medela大量出现 | 仅1个模糊标签 L0-GEN-168 | 🔴 高——直接影响市场定位 |
| **使用场景** | at work/traveling/nighttime等 | 无专属标签 | 🟠 中——影响产品功能优先级 |
| **用户人群** | first time mom/working mom/NICU等 | 无标签 | 🟠 中——影响营销精准度 |
| **情绪表达强度** | 仅"好/坏"，无"极好/极坏"区分 | 依赖nps_overall（刚上线）| 🟡 低——已有部分覆盖 |
| **搭配推荐** | "goes well with"/"perfect combo" | 无标签 | 🟡 低 |

#### B3. 多语言覆盖缺失

所有标签的 `keywords_en` 和 `consumer_phrases` **全为英文**，但VOC数据中包含：
- Zendesk工单：大量中文（中国本土渠道）
- Meltwater社媒：多语言（西班牙语、法语、德语等）
- TikTok/Instagram：Emoji + 非正式英文混合

**后果**：中文/多语言VOC命中率极低，只能依赖LLM语义理解，置信度下降。

---

### C. 精度性问题

#### C1. 矛盾共现（打标噪音）

```
典型矛盾共现案例：
  「整体使用满意」+ 「功能失效」：在抽样50k中共现数千次
  「总体正面」    + 「产品整体故障」：同样高频
  「强烈推荐」    + 「退货请求」：理论上不可能同时成立

根因：
  LLM对"I loved this product, but it broke after 2 weeks"
  会同时打「整体使用满意」（loved）和「功能失效」（broke）
  但实际上这条VOC的整体情感是负面的，整体满意标签不应命中
```

**解决方向**：trigger_must_not_have需要加入"时态排除"规则——"过去式的好评+现在式的故障"不应触发正面标签。

#### C2. 泛化标签滥用

`L0-GEN-175「未知」`命中73,025次（占全量命中的1.2%），`L0-GEN-199「尚未明确问题」`命中7,170次。

这两个标签的存在本身就是问题信号：LLM在不确定时的"逃逸舱"。已在v6.4中改为internal（不进prompt），但根本解决需要补充覆盖这些场景的真实标签。

#### C3. 置信度阈值不统一（8种取值）

```
当前分布：
  0.85：691个标签
  0.7 ：613个标签  ← 过低，导致误打
  0.8 ：388个标签
  0.78：35个标签   ← 非标准取值
  0.84：23个标签   ← 非标准取值
  ...共8种取值
```

**问题**：0.7的置信度意味着LLM有30%把握就打标，与0.9的标准差距悬殊。非标准值（0.78/0.84等）是历史遗留，LLM无法理解其区别。

**建议**：统一为4档：`0.90（P0安全/严重）/ 0.85（P1核心）/ 0.80（P2一般）/ 0.70（运营内部）`

---

### D. 指标体系问题

#### D1. SAT维度极度集中

```
SAT指标体系标签分布：
  SAT_L1_01（核心功能）: 939个标签（40%）← 严重过载
  SAT_L1_03（操作便捷性）: 431个标签（18%）
  SAT_L1_02（质量感知）: 346个标签（15%）
  其他12个维度: 630个标签（27%）
```

**问题**：939个标签全部归入"核心功能"，BI层无法区分是吸力问题、续航问题还是噪音问题，报表只能显示"核心功能满意度=X%"，无法下钻。

#### D2. proxy_nps_role 与 sentiment 完全冗余

```
交叉验证结果：
  proxy_nps_role=promoter  ↔  sentiment=正向  100%重合
  proxy_nps_role=passive   ↔  sentiment=中性  100%重合
  proxy_nps_role=detractor ↔  sentiment=负向  100%重合
```

两个字段表达同一信息，占用字典存储和LLM上下文空间，应在v7.0合并。

---

### E. 自进化能力问题

#### E1. 无监控反馈闭环

当前没有机制检测：
- 哪些标签被LLM系统性地打错了（误打率）
- 哪些VOC类型命中率异常低（漏打率）
- 哪些新词汇开始频繁出现但还没有对应标签

#### E2. 无增量扩充机制

每次字典更新都是手动操作：
1. 人工发现问题 → 2. 人工设计标签 → 3. 人工写keywords → 4. 重新打标
全链路需要数周，新出现的用户问题无法在1-2天内覆盖。

#### E3. 无打标质量分层

所有来源（Amazon 5星评价 vs Zendesk投诉工单 vs 社媒快评）用同一套prompt策略，但：
- Amazon评论：结构化、有rating锚点、英文为主 → 最适合精细标签
- Zendesk工单：长文本、多轮对话、中文为主 → 需要不同的触发词
- 社媒快评：极短文本（<20字）、emoji密集 → 大量词汇策略无效

---

## 三、工程化迭代方案（MECE对应）

### 方案A：解决结构性问题

#### A1-方案：标签瘦身 + 合并 + 分层激活

```python
# 执行策略（3个月）：

Phase 1（立即）：tag_status 分层（v6.4已完成）
  active → 进prompt
  inactive → 排除prompt，保留字典
  internal → 完全排除

Phase 2（下一字典迭代 v6.5）：合并语义重叠标签
  合并组1: 整体使用满意 + 总体正面 → 保留「总体正面(L0-GEN-099)」
           整体使用满意(L0-GEN-009)降为L0-GEN-099的别名标签
  合并组2: 功能失效 + 产品整体故障 → 明确分层：
           L0-GEN-065「功能失效」= 单一功能失效
           L0-GEN-051「产品整体故障」= 全部功能失效（门槛更高）
  合并组3: 性能差 + 功效问题 → 合并为「性能/功效不达标」
  合并组4: 发货延迟 + 配送/发货延迟 → 合并为一个

Phase 3（v6.5+）：SPU标签按实际数据激活
  仅当某SPU的VOC数据 >= 100条时，激活对应L2-SPU标签
  动态激活，不写死
```

#### A2-方案：词汇密度扩充（核心工程）

**目标**：所有active标签的 `keywords_en` 从平均6个扩充到20+个，`consumer_phrases` 从7个扩充到30+个。

**方法**：用已打标的200万VOC自动挖掘同义表达：

```python
def mine_new_keywords_from_labeled_voc(tag_id: str, tag_dict: dict,
                                         labeled_df, hit_counts: dict) -> list[str]:
    """
    从已打标VOC中挖掘该标签的实际触发表达：
    1. 找所有命中该标签的VOC文本
    2. 提取高频n-gram（1-3gram）
    3. 与当前keywords_en对比，找新增词汇
    4. 用LLM过滤掉不相关词汇（二次验证）
    """
    pass  # 见 scripts/tag_evolution/mine_keywords.py
```

**优先级**：先做TOP 50高频标签，覆盖90%命中量。

---

### 方案B：解决覆盖性问题

#### B1-方案：关键缺失维度补全（新增标签族）

**竞品对比标签族**（优先级最高，直接影响市场策略）：

```
新增标签设计：
  L0-COMP-001 主动选择竞品（弃Momcozy）
    def: 用户明确表示放弃Momcozy选择竞品
    keywords: "switched to Spectra","went back to Elvie","chose Willow instead","returned and got Medela"
    sentiment: 负向  proxy_nps: detractor  priority: P0

  L0-COMP-002 竞品对比后留Momcozy（已有L0-GEN-168，需扩充）
    新增触发词: "compared to Spectra","better than Elvie","Willow was more expensive"

  L0-COMP-003 竞品功能特定对比
    def: 用户对比具体功能点（吸力/续航/静音/价格）
    keywords: "Spectra has better suction","Elvie is quieter","Willow is more expensive"
```

**使用场景标签族**：
```
  L0-SCN-001 职场/上班场景
    keywords: "at work","in the office","during meetings","at my desk","work from home"
  L0-SCN-002 夜间/睡眠场景
    keywords: "nighttime","at night","while sleeping","middle of the night","overnight"
  L0-SCN-003 出行/旅行场景
    keywords: "traveling","on the go","in the car","at the airport","hotel"
```

#### B2-方案：中文触发词补全

对所有现有标签，在 `trigger_must_have` 中补充中文关键词：

```
示例：L0-GEN-013「质量差」
当前：trigger_must_have = "poor quality, bad quality, cheap, flimsy..."
补充：+ "质量差, 质量很差, 做工差, 用料差, 不结实, 容易坏, 垃圾质量"
```

---

### 方案C：解决精度性问题

#### C1-方案：矛盾共现规则（增强trigger_must_not_have）

```
规则模板：
  对所有 sentiment=正向 的标签，添加：
  trigger_must_not_have += "若评论包含时态对比（过去好→现在坏），不打正面标签"

  具体例：L0-GEN-009「整体使用满意」
  trigger_must_not_have 增加：
    "若出现 'used to be good', 'was great but now', 'loved it until',
     'stopped working', 'died after', 'broke after' 等表示产品已损坏的过去式表达，
     不打此标签，即便前半句有正面描述"
```

#### C2-方案：置信度统一化

```python
CONFIDENCE_MAP = {
    'P0': 0.90,  # 安全/严重问题
    'P1': 0.85,  # 核心功能标签
    'P2': 0.80,  # 一般标签
    '运营内部': 0.70,  # 运营内部标签
}

def normalize_confidence(row: dict) -> str:
    priority = row.get('default_priority', 'P2')
    intent = row.get('intent_type', '')
    if intent == '运营内部': return '0.70'
    return str(CONFIDENCE_MAP.get(priority, 0.80))
```

---

### 方案D：解决指标体系问题

#### D1-方案：SAT维度细化

```
当前：SAT_L1_01（核心功能）承载939个标签

建议细分：
  SAT_L1_01a: 吸力/功效维度     ← L1-PUMP系列吸力标签
  SAT_L1_01b: 续航/充电维度     ← 电池/充电相关标签
  SAT_L1_01c: 噪音/静音维度     ← 噪音标签族
  SAT_L1_01d: 连接/智能维度     ← APP/蓝牙标签
  SAT_L1_01e: 舒适度维度        ← 佩戴/使用感标签

实施方式：新增 sat_indicator_sub_code 字段（v6.5），不破坏现有SAT体系
```

#### D2-方案：proxy_nps_role 字段合并

```
v7.0 字典规划：
  删除 proxy_nps_role（与sentiment完全冗余）
  保留 sentiment（正向/负向/中性）
  新增 sentiment_intensity（strong_promoter→strong_detractor，已在v6.4实现）

迁移计划：v6.4→v6.5 两个版本过渡期保留proxy_nps_role，v7.0删除
```

---

### 方案E：标签自进化工程（核心创新）

#### E1-方案：持续质量监控

```python
# 新建脚本: scripts/tag_evolution/quality_monitor.py

指标1: 每周计算 tag_level_precision（标签级精度）
  方法：抽取100条命中标签T的VOC，人工标注是否正确
  输出：每个活跃标签的precision_7d / precision_30d

指标2: 每周计算 tag_coverage_gap（覆盖空白）
  方法：对空标签VOC做n-gram分析，找高频但未被任何标签覆盖的词汇
  输出：词汇 → 最可能对应的标签（供人工审核）

指标3: 每周计算 new_term_emergence（新词涌现）
  方法：用滑动窗口检测近7天内频率显著上升的词汇
  输出：新词列表 + 上下文样例（供字典扩充参考）
```

#### E2-方案：增量扩充机制（半自动）

```
触发条件：
  当某个词汇/短语在最近7天VOC中出现 >= 50次
  但不被任何现有标签的keywords_en覆盖
  → 自动进入「词汇候选池」

处理流程（SLA：48小时）：
  Step 1: 自动关联最可能的父标签（余弦相似度 > 0.8）
  Step 2: 如果关联成功 → 自动加入该标签的 consumer_phrases
           如果关联失败（可能是新标签）→ 进入人工审核队列
  Step 3: 人工确认后，自动更新字典并触发增量打标

工程实现：
  system_data/main_dim/etl/tag_evolution/01_term_emergence_detector.py
  system_data/main_dim/etl/tag_evolution/02_keyword_auto_expander.py
  system_data/main_dim/etl/tag_evolution/03_new_tag_candidate_generator.py
```

#### E3-方案：打标质量分层策略

```python
# 不同来源VOC使用不同的打标策略

LABELING_STRATEGIES = {
    'amazon': {
        'chunk_size': 50,       # 适中批量
        'tag_scope': ['L0-通用', 'L1-品线专属', 'L2-品类专属', 'L2-SPU专属'],
        'extra_context': '评论来自Amazon，以英文为主，有Rating锚点',
        'confidence_adjustment': 0,  # 不调整
    },
    'zendesk_erp': {
        'chunk_size': 20,       # 工单更复杂，小批量
        'tag_scope': ['L0-通用', 'L1-品线专属'],  # 不用SPU标签
        'extra_context': '来自Zendesk客服工单，可能是中文，多轮对话',
        'confidence_adjustment': -0.05,  # 置信度降低0.05，提高覆盖率
        'extra_keywords': 'cn_keywords',  # 使用中文触发词
    },
    'meltwater': {
        'chunk_size': 50,
        'tag_scope': ['L0-通用'],  # 社媒不用SPU/品类专属标签
        'extra_context': '来自社交媒体，文本短，可能有Emoji和俚语',
        'confidence_adjustment': -0.10,  # 更低门槛
    },
    'tiktok': {
        'chunk_size': 100,  # 文本极短，大批量
        'tag_scope': ['L0-通用'],
        'extra_context': '来自TikTok，极短文本，强情感信号',
        'confidence_adjustment': -0.15,
    },
}
```

---

## 四、字典自进化路线图

```
现在（v6.4，2026-08）
  ├── ✅ tag_status 分层激活
  ├── ✅ sentiment_intensity 情感强度
  ├── ✅ 活跃标签 trigger 100% 覆盖
  └── ✅ nps_voc_overall_sentiment 字段

v6.5（2026-09，下一迭代）
  ├── 标签合并（消除6组语义重叠）
  ├── TOP50标签 keywords_en 扩充至20+个
  ├── 中文触发词全面补充
  ├── 竞品对比标签族新增（3-5个标签）
  ├── 置信度统一化（4档标准值）
  └── sat_indicator_sub_code 新增字段

v7.0（2026-11，大版本）
  ├── 删除 proxy_nps_role（冗余字段）
  ├── 使用场景标签族新增（6-8个标签）
  ├── 用户人群标签族新增（4-6个标签）
  ├── 多语言触发词体系（中/英/西/法/德）
  ├── SAT维度细化（sat_indicator_sub_code启用）
  └── 质量监控仪表盘上线

自进化引擎（持续运行，2026-09起）
  ├── 每周：新词涌现检测
  ├── 每周：词汇自动扩充（候选池）
  ├── 每月：打标精度抽样审核
  └── 每季：字典健康度全量评估
```

---

## 五、优先级矩阵

| 方案 | 影响范围 | 实施成本 | 优先级 | 完成目标 |
|---|---|---|---|---|
| TOP50标签 keywords 扩充 | 覆盖90%命中量 | 低（Kimi批量生成）| P0 | 本轮执行 |
| 标签合并（6组重叠）| 提升精度 | 中 | P0 | v6.5 |
| 竞品对比标签族 | 新增洞察维度 | 中 | P0 | v6.5 |
| 中文触发词补全 | 中文VOC覆盖 | 低（Kimi批量）| P1 | v6.5 |
| 置信度统一化 | 精度稳定性 | 低 | P1 | v6.5 |
| 质量监控脚本 | 闭环反馈 | 中 | P1 | 2026-09 |
| 新词涌现检测 | 自进化 | 高 | P2 | 2026-10 |
| SAT维度细化 | BI下钻能力 | 高 | P2 | v7.0 |
| 打标质量分层 | 不同来源精度 | 高 | P2 | v7.0 |

---

## 六、文档关联

| 文档 | 路径 |
|---|---|
| 字典 v6.4 | `system_data/main_dim/output/dictionaries/dim_tag_v6.4_final.csv` |
| 打标 SOP v4 | `docs/workflows/workflow-voc-labeling-sop-v4.md` |
| nps 情感设计 | `docs/product/feature-nps-voc-overall-sentiment-design.md` |
| 规则聚合函数 | `src/voc_nps_service/core/sentiment.py` |
