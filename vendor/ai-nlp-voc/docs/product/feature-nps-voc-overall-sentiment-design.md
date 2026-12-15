---
name: voc-nps-overall-sentiment-design
description: VOC 整体情感极性字段（nps_voc_overall_sentiment）功能迭代设计方案。基于真实 VOC 数据泛化，建立5档情感极性独立字典 dim_voc_sentiment_v1，作为打标管道的第六维度输出。当需要了解情感极性字段的设计原理、字典定义、触发规则、集成路径或实现细节时使用。
doc_type: design
module: labeling
status: historical-design
created: 2026-08-10
updated: 2026-08-12
superseded_by: docs/architecture/architecture-voc-product-capability-map-vnext.md
owner: self
---

# VOC 整体情感极性字段功能迭代设计方案

> **实现状态校正（2026-08-12）**：本文保留五档设计依据，但其中 v6.3 路径、未集成 TODO 和阈值描述不再代表当前实现。2026-08-10 L3 快照记录该字段已 100% 覆盖；API2、批处理与规则聚合的 provenance 仍待 v6.5.1 统一合同闭环。当前执行口径见 vNext 能力图谱。

## 一、背景与需求定义

### 1.1 现有字段的局限

当前标签字典 `dim_tag_v6.3_final_v2.csv` 中已有两个情感相关字段：

| 字段 | 粒度 | 值域 | 含义 |
|---|---|---|---|
| `sentiment` | **标签级** | 正向 / 负向 / 中性 | 该标签本身的情感方向 |
| `proxy_nps_role` | **标签级** | promoter / detractor / passive | 该标签命中时对 NPS 的代理贡献 |

两个字段的根本问题：**它们是标签属性，不是 VOC 属性**。

一条 VOC 命中 5 个标签后，这 5 个标签可能包含：
- `整体使用满意(promoter)` + `噪音大(detractor)` + `性价比高(promoter)` + `电池续航好(promoter)` + `安装困难(detractor)`

这条 VOC 的"整体情感"是什么？从标签无法直接读取。

### 1.2 需求本质

```
nps_voc_overall_sentiment = 整条 VOC 文本的综合情感基调
```

- **粒度**：VOC 级（一条 VOC 只有一个值）
- **值域**：5 档有序枚举（强烈推荐 / 喜欢 / 一般 / 不喜欢 / 强烈不推荐）
- **判断基准**：用户说话的整体语气和情感倾向，而非某一具体维度
- **与 proxy_nps_role 的关系**：不同层次，互补不替代

### 1.3 命名说明

选择 `nps_voc_overall_sentiment` 而非 `voc_sentiment_5` 或 `overall_rating` 的原因：
- `nps_` 前缀：保持与现有 NPS 相关字段的命名家族一致性
- `voc_overall_` ：明确是 VOC 整体而非标签维度
- `sentiment`：语义准确，是情感极性而非量化评分

---

## 二、5 档情感极性字典设计（基于真实 VOC 数据泛化）

### 2.1 设计方法

借鉴 `dim_tag_v6.3_final_v2.csv` 的字段模式，每档包含：
- `keywords_en`：核心触发词（高精度，直接判断）
- `consumer_phrases`：真实用户表达的泛化短语
- `trigger_must_have`：触发条件（正向规则）
- `trigger_must_not_have`：排除条件（负向规则）
- `trigger_confidence_floor`：置信度阈值
- `trigger_negative_example`：典型误判案例

**"一般"档采用排除法**：不满足其他四档的任意条件，且不包含任何强烈倾向词。

---

### 2.2 档位 5：强烈推荐（Strongly Recommend）

**定义**：用户以热情、坚定的语气表达对产品的极度满意，主动向他人推荐，或使用表达"非买不可""绝对喜爱"等强烈程度词汇。语气本身即表达推荐意愿，不需要明确说"我推荐你买"。

**真实 VOC 数据证据**（来自 Amazon 评论语料）：
```
"I absolutely love this pop up playpen!!! It is SO easy to use"
"This stroller is even better than I expected! I love it!"
"I love it. Kinda bulky but it's great so far."（注：虽有缺点，整体基调热情）
"Love it! ... Definitely a must have"
"Best purchase for our babies nursery... Even if you don't think you need it trust me"
"This is one of the best humidifier I've used... I highly recommend it"
"Totally worth the money! Fantastic product I highly recommend especially if you have multiple fur babies. Life saver!"
```

**keywords_en**（高精度触发词）：
```json
[
  "highly recommend", "absolutely love", "love it", "love this",
  "best purchase", "must have", "must buy", "life saver",
  "totally worth", "worth every penny", "exceeded my expectations",
  "better than expected", "10/10", "5/5", "fantastic",
  "game changer", "absolutely amazing", "absolutely love it",
  "the best", "buy it", "get it", "trust me you need this",
  "even better than I expected", "could not be happier",
  "obsessed with", "blown away", "so glad I bought",
  "so happy with this purchase", "would not change a thing"
]
```

**consumer_phrases**（泛化表达，真实用户语言风格）：
```
highly recommend; absolutely love; love it; love this product;
best purchase ever; must have; life saver; totally worth the money;
exceeded my expectations; better than expected; game changer;
could not be happier; obsessed with; blown away by; so glad I bought this;
trust me you need this; buy it without hesitation; 10/10 would buy again;
would not go back; this is it; the best I have ever used;
amazing quality; absolutely fantastic; I am in love with this;
would give 6 stars if I could; so worth it; don't hesitate;
this changed everything; wish I had found this sooner
```

**trigger_must_have**：
> 英文触发词：highly recommend / absolutely love / love it / must have / best purchase / life saver / totally worth / exceeded expectations / better than expected / could not be happier / obsessed / blown away / trust me / worth every penny / game changer。
> 中文触发词：绝对爱 / 强烈推荐 / 必买 / 太好用了 / 非常值得 / 超出预期 / 救命神器 / 安利给所有人。
> 语气判断：整体评价热情洋溢，无保留，即便有小缺点也明确表示瑕不掩瑜。

**trigger_must_not_have**：
> 误判情形：
> 1. 评价中的"love"仅指单一功能而非整体（如"love the color but the size is wrong"）→ 应判为"喜欢"或"一般"
> 2. 讽刺性表达（如"absolutely love how it broke on day one"）→ 应判为"强烈不推荐"
> 3. 评价以强烈推荐词开头但随后有严重负面（如"Love it! But it broke after 2 weeks. Very disappointed"）→ 应判为"不喜欢"

**trigger_confidence_floor**：`0.85`

**trigger_negative_example**：
> "I love the design but the quality is poor and I returned it." 原因：love 仅指外观，整体评价含退货行为，应判为"不喜欢"。
> "It's a good product, I like it." 原因：语气平和，无强烈推荐信号，应判为"喜欢"。

---

### 2.3 档位 4：喜欢（Like）

**定义**：用户对产品整体持积极态度，表达满意或正面评价，但语气平和，不含极度热情的强烈推荐词。可能有一两个小缺点但整体倾向正面。

**真实 VOC 数据证据**：
```
"This breast pump is very comfortable and easy to use... For the price, it works really well"
"This camera works well for the cost... The on downfall is the mounting bracket"
"Works well and definitely improves my breathing. It makes a little louder noise..."
"Really nice diffuser! It shipped fast and was well packaged. The sound is quiet and works well"
"I've used these for two years now with both my pregnancies. Really like them!"
"Very happy with product and the way the return was handled."
"I really liked the sound machine it's small and compacted..."
"In love with this unit, quiet ramps up then gers louder. Very pleased with this unit."
```

**keywords_en**：
```json
[
  "works well", "works great", "works perfectly", "happy with",
  "pleased with", "satisfied", "really like", "like it",
  "good product", "solid", "been really solid", "reliable",
  "used it for years", "used for years without issue",
  "worth the money", "good value", "recommended", "nice",
  "very pleased", "very happy", "quite pleased", "pretty good",
  "no complaints", "no issues", "works as expected",
  "does the job", "does what it says", "as described"
]
```

**consumer_phrases**：
```
works well; works great; works perfectly; happy with purchase;
satisfied with product; really like it; pleased with this;
good quality for the price; solid product; reliable; been using for years;
no complaints so far; does what it says; worth the money;
good value; really pleased; very satisfied; nice product;
used it without issues; works as expected; does the job nicely;
pretty solid; quite good; I like it; it's good; good buy;
would purchase again; helpful; useful; convenient; comfortable
```

**trigger_must_have**：
> 英文触发词：works well / works great / happy with / satisfied / really like / pleased / good product / solid / reliable / no complaints / worth the money / used for years / does the job / as described。
> 中文触发词：用着不错 / 挺好用的 / 满意 / 还可以 / 没有问题 / 值这个价。
> 语气判断：整体正面，语气平稳，即便提及缺点也不影响正面整体判断，且缺点不影响核心功能。

**trigger_must_not_have**：
> 误判情形：
> 1. "works well but has issues with..."（核心问题影响使用）→ 应判为"一般"或"不喜欢"
> 2. "satisfied with it but I returned it"（有退货行为）→ 应判为"不喜欢"
> 3. 虽然有正面词但整体评价超过 50% 是负面内容 → 降档处理

**trigger_confidence_floor**：`0.80`

**trigger_negative_example**：
> "It works but I am a little disappointed with the battery life." 原因：存在明显负面情绪词"disappointed"，且以负面核心功能问题为主，应判为"不喜欢"。
> "Works well but there is no way to tell how much charge is left. And one of the arms broke off after two months." 原因：有功能性损坏，应判为"一般"。

---

### 2.4 档位 3：一般（Neutral）— 排除法定义

**定义（排除法）**：不满足「强烈推荐」「喜欢」「不喜欢」「强烈不推荐」任一档位条件的 VOC。典型表现为：
- 优缺点并存且无明显整体倾向
- 仅客观描述产品特征，未表达情感态度
- 存在正面词但同时有等量负面内容相互抵消
- 问题描述后无最终定性（如"我还在使用中，暂时不确定"）

**真实 VOC 数据证据**：
```
"Bought this air purifier because it matched my bedroom and looked great. But the air filters are not true HEPA, and the sleep mode was way too loud compared with other air purifiers I have. That said, the app was good and setup was easy."（正负并存，无结论）
"Really love this little night light - great quality! But could only give 3 stars because it automatically shuts off after a certain amount of time."（特定功能缺失导致降分，整体无强倾向）
"Has some great features, like a sleek design and a large tank... However, there is a constant water noise that can be a bit distracting"（优缺点明确列举）
"Very comfy... The fabric is firm and it does keep you firm. But it doesn't fit as well as liked."（有正有负，难以定性）
```

**此档位不使用正向触发词列表，使用以下判断逻辑**：

```
满足以下全部条件 → 判为"一般"：
  ① 未出现强烈推荐类触发词（档位5的任意词）
  ② 未出现强烈不推荐类触发词（档位1的任意词）
  ③ 未出现明确的"like / happy with / satisfied"等喜欢类词
  ④ 未出现明确的"disappointed / not great / issues with"等不喜欢类词
  ⑤ 或：正负词都有，但正负词数量相当（比例差 < 30%）
  ⑥ 或：纯客观描述，如仅描述产品尺寸、外观、使用步骤
```

**exclusion_signals**（出现这些信号时不判为"一般"）：
```
[强烈推荐信号] absolutely love / highly recommend / life saver / best purchase / must have
[喜欢信号] works well / happy with / satisfied / really like / solid / reliable
[不喜欢信号] disappointed / not what I expected / facing issues / has problems / not great
[强烈不推荐信号] waste of money / do not buy / returned it / hated / horrible / trash
```

**consumer_phrases**（典型"一般"表达）：
```
pros and cons; mixed feelings; it's okay; decent; not bad not great;
could be better; it's fine; average; nothing special; okay product;
has both good and bad; some issues but works; decent for the price;
not exactly what I wanted; it is what it is; so so; mediocre;
some good some bad; jury is still out; time will tell;
has potential but; useful but limited; it does the job but;
not the best not the worst; fair product; acceptable quality
```

**trigger_confidence_floor**：`0.75`（排除法天然有不确定性，阈值略低）

**trigger_negative_example**：
> "Works well but I am disappointed with the build quality after 2 months." 原因：有"disappointed"明确负面情绪词，应判为"不喜欢"而非"一般"。

---

### 2.5 档位 2：不喜欢（Dislike）

**定义**：用户对产品整体持消极态度，表达失望或负面评价，但语气不极端，未使用"废品/不要买/退货"等强烈词汇。可能在负面评价中夹杂少量正面表述，但整体倾向负面。

**真实 VOC 数据证据**：
```
"A little disappointed, it worked for a few days then stopped working."
"I am disappointed as this does not keep milk at the right temperature for long."
"I've so far bought 3 of these hand pumps... The suction is gone. I thought it was user error. It's not."
"Did not work well as a pumping bra and was overpriced"
"Has difficulty staying secured to my ear, volume is difficult and connection to the Bluetooth is weak!"
"Very disappointed in this diaper pail. The lid keeps popping open... Do not recommend this product."（虽有do not recommend但语气偏向失望而非愤怒，非强烈不推荐）
"Really happy with the product at first. 3 months into use both batteries broke."（初好后坏，整体体验负面）
```

**keywords_en**：
```json
[
  "disappointed", "disappointing", "not happy with",
  "did not work well", "does not work well", "not working well",
  "a negative", "has issues", "facing issues", "some issues",
  "not what I expected", "not as described", "not as advertised",
  "could be better", "fell short", "let down", "let me down",
  "not worth the money", "overpriced for what it does",
  "stopped working", "broke after", "only lasted", "only worked for",
  "would not recommend", "would not buy again", "not buying again",
  "not impressed", "underwhelmed", "below expectations",
  "has its problems", "has some flaws", "has some drawbacks"
]
```

**consumer_phrases**：
```
disappointed; very disappointed; pretty disappointed; so disappointed;
not happy with this purchase; did not work well; not what I expected;
has issues; facing some issues; some problems with; a negative in my eyes;
not worth the money; overpriced; fell short of expectations; let me down;
stopped working after; broke after a few months; only lasted a few weeks;
would not recommend this; would not buy again; underwhelming; not impressed;
doesn't do what it claims; not as described; misleading description;
the quality is poor; feels cheap; doesn't hold up; not durable;
hard to use; frustrating to use; inconvenient; causes discomfort;
not satisfied; not pleased; not what I was hoping for; subpar
```

**trigger_must_have**：
> 英文触发词：disappointed / not happy / did not work well / has issues / facing issues / fell short / not what I expected / not worth the money / stopped working / broke after / would not recommend / not impressed / underwhelmed / below expectations。
> 中文触发词：失望 / 不满意 / 用不好 / 有问题 / 不值这个价 / 没达到预期 / 坏了 / 不好用。
> 语气判断：整体评价偏负面，即便有正面细节，负面内容占主体，且情绪词为失望/不满但未达到愤怒/拒绝购买的程度。

**trigger_must_not_have**：
> 误判情形：
> 1. 含有"waste of money / do not buy / returned it / hated"等强烈词 → 升为"强烈不推荐"
> 2. 负面评价后有补救性结论（如"disappointed but customer service resolved it, would recommend"）→ 重新评估整体倾向
> 3. 轻微抱怨但整体正面（如"works great, just a minor issue with packaging"）→ 应判为"喜欢"

**trigger_confidence_floor**：`0.80`

**trigger_negative_example**：
> "This is a waste of money do not buy. There's no compression whatsoever." 原因：含"waste of money"和"do not buy"，应判为"强烈不推荐"。
> "I love this dresser! It's lightweight... It was fairly easy to put together." 原因：整体正面，应判为"喜欢"或"强烈推荐"。

---

### 2.6 档位 1：强烈不推荐（Strongly Dislike）

**定义**：用户以强烈、愤怒或绝望的语气表达对产品的极度不满，主动劝阻他人购买，或使用表达"完全失败""浪费金钱"等强烈程度词汇。行为信号（退货、要求退款）本身即表明极度不满。

**真实 VOC 数据证据**：
```
"Total waste of money. Wish I'd never bought it."
"This is the worst product I have ever bought on Amazon."
"DO NOT BUY THIS."
"Such a waste of money. I don't recommend this to any mother at all."
"I would give this 0 stars if I could. DO NOT BUY THIS."
"There's no compression whatsoever. I don't know where the reviews for this are coming from."
"0/5. The camera worked for literally 2 weeks and then stopped. Waste of money."
"Have tried two thus far and neither emitted any scent at all. What a waste of money"
"I hate the fact that it's impossible to remove the cover, this is the most difficult thing that I ever regret purchase"
"Don't buy, it's just not worth it... this product was kind of a waste of money to be honest"
```

**keywords_en**：
```json
[
  "waste of money", "wasting money", "total waste",
  "do not buy", "don't buy", "DO NOT BUY",
  "returned it", "had to return", "sent it back",
  "hated it", "hated this", "I hate this",
  "absolutely horrible", "absolutely terrible", "absolutely trash",
  "worst product", "worst purchase", "worst I have ever",
  "get rid of it", "throwing it away", "in the trash",
  "do not recommend", "would never recommend", "avoid at all costs",
  "0 stars", "0/5", "zero stars", "negative stars",
  "regret buying", "regret this purchase", "biggest mistake",
  "complete garbage", "complete trash", "complete waste",
  "junk", "garbage", "trash", "scam", "fraud",
  "false advertising", "misleading", "bait and switch",
  "refund", "dispute charge", "chargeback"
]
```

**consumer_phrases**：
```
waste of money; total waste of money; don't buy this; do not buy;
returned it immediately; had to return; sent it back;
absolutely hated it; hated every bit of it; hate this product;
absolutely horrible; absolutely terrible; completely useless;
worst product ever; worst purchase I've ever made; biggest regret;
avoid like the plague; stay far away; save your money;
get your money back; should be recalled; dangerous product;
zero stars; would give negative stars; cannot recommend less;
utter disappointment; complete failure; fell apart immediately;
defective right out of the box; broke on first use; never worked;
throwing it in the trash; going in the garbage;
scam product; false advertising; not as described at all
```

**trigger_must_have**：
> 英文触发词：waste of money / do not buy / returned it / hated it / absolutely horrible / worst product / get rid of it / 0 stars / zero stars / regret / complete trash / junk / garbage / scam。
> 中文触发词：浪费钱 / 不要买 / 退货了 / 太差了 / 垃圾 / 骗人的 / 非常后悔 / 强烈不推荐。
> 行为信号：退货（returned / sent back）+ 强烈情绪词的组合；或单独出现极端否定词。

**trigger_must_not_have**：
> 误判情形：
> 1. "returned it"但原因中性（如"returned for a different size / color"）且无负面评价 → 不判为强烈不推荐
> 2. "waste of money"用于自嘲或比较（如"save yourself the waste of money and get brand X instead"）→ 仍判为强烈不推荐
> 3. 评价中先有强烈不满但结尾有解决（如"horrible experience but customer service was amazing and they fixed it"）→ 可降为"不喜欢"

**trigger_confidence_floor**：`0.85`

**trigger_negative_example**：
> "I returned it because they were out of my size, but otherwise I highly recommend it!" 原因：退货是被动原因，整体评价正面，应判为"强烈推荐"。
> "Very disappointed with the quality." 原因：有失望情绪但无强烈不推荐词汇，应判为"不喜欢"。

---

## 三、字典文件设计规范

### 3.1 独立字典文件

**文件路径**：`system_data/main_dim/output/dictionaries/dim_voc_sentiment_v1.csv`

**字段清单**：

| 字段名 | 类型 | 说明 | 示例 |
|---|---|---|---|
| `sentiment_id` | string | 唯一标识 | `SENT-001` |
| `level` | int | 情感强度档位（1-5）| `5` |
| `name_cn` | string | 中文名称 | `强烈推荐` |
| `name_en` | string | 英文名称 | `Strongly Recommend` |
| `definition` | string | 完整定义（中英文）| ... |
| `keywords_en` | JSON array | 核心触发词（高精度）| `["highly recommend",...]` |
| `consumer_phrases` | string | 泛化用户表达（分号分隔）| `highly recommend; love it;...` |
| `exclusion_signals` | string | 排除信号（仅第3档使用）| `absolutely love; waste of money;...` |
| `trigger_must_have` | string | 触发必要条件描述 | ... |
| `trigger_must_not_have` | string | 排除条件描述 | ... |
| `trigger_confidence_floor` | float | 置信度阈值 | `0.85` |
| `trigger_negative_example` | string | 典型误判示例 | ... |
| `dict_version` | string | 字典版本 | `v1.0` |
| `created_at` | date | 创建日期 | `2026-08-10` |
| `updated_at` | date | 更新日期 | `2026-08-10` |

### 3.2 对现有字典的扩展

在 `dim_tag_v6.3_final_v2.csv` 的每一行新增一列：

**新字段名**：`sentiment_intensity`

**值域**（5个枚举值，与情感极性档位对应）：

| sentiment_intensity 值 | 对应情感档位 | 含义 |
|---|---|---|
| `strong_promoter` | 档位5（强烈推荐）| 命中该标签强烈暗示整条VOC整体正面 |
| `mild_promoter` | 档位4（喜欢）| 命中该标签倾向于整条VOC正面 |
| `neutral` | 档位3（一般）| 命中该标签无法判断VOC整体倾向 |
| `mild_detractor` | 档位2（不喜欢）| 命中该标签倾向于整条VOC负面 |
| `strong_detractor` | 档位1（强烈不推荐）| 命中该标签强烈暗示整条VOC整体负面 |

**典型标签的 sentiment_intensity 分配**：

| tag_id | name_cn | proxy_nps_role | sentiment_intensity | 原因 |
|---|---|---|---|---|
| L0-GEN-103 | 强烈推荐 | promoter | `strong_promoter` | 强推荐词 = 整条VOC必然强烈正面 |
| L0-GEN-099 | 总体正面 | promoter | `strong_promoter` | 整体好评词 = 整条VOC强烈正面 |
| L0-NPS-001 | 品牌忠诚度高 | promoter | `strong_promoter` | 忠诚推荐 = 整条VOC强烈正面 |
| L0-NPS-006 | 超出预期 | promoter | `strong_promoter` | 超出预期 = 整条VOC强烈正面 |
| L0-GEN-009 | 整体使用满意 | promoter | `mild_promoter` | 满意但不极端 |
| L0-GEN-001 | 静音效果好 | promoter | `mild_promoter` | 单维度正面，整条VOC不一定强烈正面 |
| L0-GEN-051 | 产品整体故障 | detractor | `strong_detractor` | 整体故障 = 整条VOC必然强烈负面 |
| L0-GEN-098 | 性能满意 | promoter | `mild_promoter` | 性能维度正面 |
| L0-GEN-013 | 质量差 | detractor | `mild_detractor` | 单维度负面，不一定代表整条VOC强烈负面 |
| L0-GEN-030 | 配件破损 | detractor | `mild_detractor` | 配件问题，不代表整体极度不满 |
| L0-GEN-185 | 社媒热点 | passive | `neutral` | 中性信息 |

**强 detractor 标签标准**（满足任一即为 strong_detractor）：
- 标签含义为退货/退款/拒绝购买
- 标签含义为产品完全失效/无法使用
- 标签含义为安全危险/烧焦/人身伤害风险
- 标签含义为欺骗/虚假宣传

---

## 四、集成路径与技术实现方案

### 4.1 整体架构

```
当前打标输出（voc_labeled）：
  voc_tags            → [tag_id列表]
  dominant_sentiment  → 正向/负向/中性（3档，现有字段）
  intent_type         → 口碑推荐/故障/...

升级后打标输出：
  voc_tags                     → [tag_id列表]（不变）
  dominant_sentiment           → 正向/负向/中性（保留，向下兼容）
  intent_type                  → 口碑推荐/故障/...（不变）
  nps_voc_overall_sentiment    → 强烈推荐/喜欢/一般/不喜欢/强烈不推荐（新增）
```

### 4.2 LLM 打标集成（Method A，推荐）

**修改位置**：`system_data/main_dim/etl/11_full_labeling_pipeline.py`

**Prompt 修改**（在 `label_chunk` 的返回格式中增加一个字段）：

```python
# 当前返回格式
'[{"tags":["L0-GEN-001"],"sentiment":"负向","intent":"投诉/故障"}, ...]'

# 升级后返回格式
'[{"tags":["L0-GEN-001"],"sentiment":"负向","intent":"投诉/故障",
   "nps_voc_overall_sentiment":"不喜欢"}, ...]'
```

**Prompt 中增加的说明**：

```
nps_voc_overall_sentiment 判断规则（5档，基于整条VOC的整体语气）：
  强烈推荐: 用户极度热情，使用 highly recommend/absolutely love/best purchase/must have 等词，或整体语气充满激情
  喜欢:     用户整体正面，使用 works well/happy with/satisfied/really like 等词，语气平和
  一般:     排除法——不属于以上四档，或优缺点并存且无明显整体倾向
  不喜欢:   用户整体负面，使用 disappointed/has issues/not great/not what I expected 等词，语气失望但不极端
  强烈不推荐: 用户极度不满，使用 waste of money/do not buy/returned it/hated/horrible/trash 等词，或语气愤怒/绝望
注意：这是对整条VOC文本情感基调的判断，不是对某个具体维度的评价。
```

**voc_labeled 表结构变更**：

```sql
-- business migration: sql/migrations/009_add_nps_voc_overall_sentiment.sql
-- 独立授权后用 psql autocommit 执行；不得包裹在事务块中。
ALTER TABLE public.voc_labeled
ADD COLUMN IF NOT EXISTS nps_voc_overall_sentiment TEXT;

-- 实际迁移会幂等补建并 VALIDATE 命名 CHECK 约束。
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_voc_labeled_nps_sentiment
ON public.voc_labeled(nps_voc_overall_sentiment)
WHERE nps_voc_overall_sentiment IS NOT NULL;
```

**token 成本估算**：
- 增加约 15-25 个 tokens（prompt 说明 + 每条结果的额外字段）
- 批量打标（500条/批）：每批额外约 12,500 tokens
- 按 DeepSeek V4 Flash 定价：影响极小（< 0.5% 成本增加）

### 4.3 规则聚合兜底（Method B，存量 VOC 补全）

对已打标但未经新版 prompt 的历史 VOC（约 271 万条），使用规则聚合计算：

当前可交付实现位于 `src/voc_nps_service/core/sentiment.py`；下方代码仅保留为设计示意，不再作为运行时权威来源。

```python
def compute_nps_from_tags(tag_ids: list[str], tag_dict: dict) -> str:
    """
    基于命中标签的 sentiment_intensity 聚合计算 nps_voc_overall_sentiment

    规则优先级：
    1. 强负优先：有任意 strong_detractor 标签 → 不高于「不喜欢」
    2. 强正信号：有 strong_promoter 且无 strong_detractor → 「强烈推荐」
    3. 加权平均：计算所有标签强度的加权平均
    4. 中性兜底：无法判断时 → 「一般」
    """
    intensity_score = {
        'strong_promoter': 2,
        'mild_promoter': 1,
        'neutral': 0,
        'mild_detractor': -1,
        'strong_detractor': -2,
    }
    label_map = {
        (True, 2):   '强烈推荐',
        (False, 2):  '强烈推荐',
        (False, 1):  '喜欢',
        (False, 0):  '一般',
        (True, 0):   '不喜欢',    # 有强负，但正负相抵
        (False, -1): '不喜欢',
        (True, -1):  '强烈不推荐',
        (True, -2):  '强烈不推荐',
        (False, -2): '强烈不推荐',
    }

    scores = []
    has_strong_neg = False
    has_strong_pos = False

    for tag_id in tag_ids:
        tag = tag_dict.get(tag_id, {})
        intensity = tag.get('sentiment_intensity', 'neutral')
        score = intensity_score.get(intensity, 0)
        scores.append(score)
        if score <= -2: has_strong_neg = True
        if score >= 2:  has_strong_pos = True

    if not scores:
        return '一般'

    avg = sum(scores) / len(scores)

    # 强负优先：有strong_detractor标签时最高只能是"不喜欢"
    if has_strong_neg:
        if avg <= -1.0: return '强烈不推荐'
        return '不喜欢'

    # 强正信号
    if has_strong_pos and avg >= 1.5:
        return '强烈推荐'

    # 加权平均映射
    if avg >= 1.0:   return '喜欢'
    if avg >= 0.5:   return '喜欢'
    if avg >= -0.3:  return '一般'
    if avg >= -0.8:  return '不喜欢'
    return '强烈不推荐'
```

---

## 五、数据质量保障

### 5.1 边界案例处理规则

| 边界场景 | 示例 | 处理规则 |
|---|---|---|
| 正面开头+负面结尾 | "Love it! But it broke after 2 weeks." | 看结尾定性：有退货/坏了 → 降档 |
| 负面开头+正面解决 | "Horrible experience but CS resolved it" | 看最终结论：有解决 → 升档至「喜欢」|
| 单一功能好评 | "Love the color but size is wrong" | love仅指单维度 → 「一般」|
| 讽刺语气 | "Absolutely love how it broke on day 1" | 检测反讽标记 → 「强烈不推荐」|
| 纯退货说明 | "Returned for a different size" | 无情感词 → 「一般」|
| 中英文混合 | "还可以吧 but I expected more" | 双语识别，按整体判断 |
| 极短 VOC | "Great!" / "Trash!" | 单词判断，直接映射 |

### 5.2 质量验证指标

打标完成后需验证：

| 指标 | 目标值 | 验证方法 |
|---|---|---|
| 5档分布合理性 | 参考 Amazon 星级分布（5星>50%,1星15-20%）| 分布图检查 |
| 与 dominant_sentiment 一致性 | 负向 VOC 中「不喜欢+强烈不推荐」> 90% | 交叉查询 |
| 与 Amazon Rating 相关性 | 1-2星应主要是档1-2，5星应主要是档4-5 | 相关系数 |
| LLM vs 规则聚合一致率 | > 75% | 抽样对比 |
| 人工抽样准确率 | > 85%（100条人工标注）| 人工审核 |

---

## 六、实施路线图

### Phase 1（立即可做，无代码）
- [x] 创建 `dim_voc_sentiment_v1.csv` 文件（本文档 §三定义）
- [x] 在 v6.5 字典中交付 `sentiment_intensity` 字段
- [x] 在 tracked `src` 中交付 `compute_nps_from_tags`，本地规则测试 16/16 通过

### Phase 2（下一批打标，改 prompt）
- [ ] 修改 `11_full_labeling_pipeline.py` 的 prompt，增加 `nps_voc_overall_sentiment` 输出
- [ ] 获业务库写入独立授权后执行 `sql/migrations/009_add_nps_voc_overall_sentiment.sql`
- [ ] 对新增打标的 VOC 记录 `nps_voc_overall_sentiment`

### Phase 3（存量补全）
- [ ] 对 271万条已打标历史 VOC 运行规则聚合（Method B）
- [ ] 验证分布合理性和与 Amazon Rating 的相关性

### Phase 4（质量校验）
- [ ] 抽取 500 条 VOC 进行人工双盲标注
- [ ] 计算 LLM 结果 vs 人工标注的 Kappa 系数
- [ ] 根据误差模式优化触发词和置信度阈值

### Phase 5（BI 消费）
- [ ] 在 Superset 增加 `nps_voc_overall_sentiment` 分布图
- [ ] 按平台/产品线/时间段的情感极性趋势分析
- [ ] 与现有 NPS 指标联动（`proxy_nps_role` 聚合 vs 新字段对比）

---

## 七、与现有字段的关系总结

```
sentiment（现有）
  → 标签级，3档，描述"这个标签是正面/负面/中性"
  → 用途：标签分类、字典管理

proxy_nps_role（现有）
  → 标签级，3档（promoter/passive/detractor），描述"命中该标签代表用户倾向推荐还是批评"
  → 用途：VOC粒度的NPS聚合计算（需要多标签加权）

dominant_sentiment（现有，voc_labeled字段）
  → VOC级，3档（正向/负向/中性），LLM直接判断
  → 用途：快速情感分类，与 nps_voc_overall_sentiment 互为补充

nps_voc_overall_sentiment（新增）
  → VOC级，5档，LLM直接判断（规则聚合兜底）
  → 用途：精细化情感极性，与业务 NPS 指标直接对应，支持强度分析
```

**为什么不用 dominant_sentiment 替代？**
- `dominant_sentiment` 是 3 档（正/负/中），`nps_voc_overall_sentiment` 是 5 档（有强弱区分）
- 5档版本能区分"一般好评"和"强力推荐"，是 VOC 运营的关键信息差
- `dominant_sentiment` 已有历史数据，保留向下兼容；新字段独立演进

---

## 八、文档关联

| 文档 | 路径 | 关系 |
|---|---|---|
| 标签字典（权威版）| `system_data/main_dim/output/dictionaries/dim_tag_v6.3_final_v2.csv` | 需新增 sentiment_intensity 列 |
| 情感极性字典（新建）| `system_data/main_dim/output/dictionaries/dim_voc_sentiment_v1.csv` | 本方案产出物 |
| 打标管道 v3 | `docs/workflows/workflow-voc-labeling-pipeline-v3.md` | Phase 2 修改此管道 |
| DB Migration | `sql/migrations/009_add_nps_voc_overall_sentiment.sql` | Phase 2，独立授权后执行 |
| 产品路线图 | `docs/product/` | 记录此迭代为 Phase 9 |
