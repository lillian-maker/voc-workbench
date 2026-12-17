# 给周健的协作 TODO：客户声音工作台（测试环境联调）

> **目的**：客户声音工作台自身功能、页面、安全隔离与本地离线回归已实现，当前推进测试环境联调验收。以下 3 项已按双方回执对齐最新拍板结论与交付格式。

---

## 一页总览（先看这张表）

| 序号 | 优先级 | 任务 | 关联项 | 需要你交付的东西 | 验收方式 |
| --- | --- | --- | --- | --- | --- |
| **TODO 1** | **P0** | 打标模型（路径 A 自备账号）+ 246 条 60 主题分层金标 | A7-②（Issue #1） | ① API1/API2 合同摘要与合成样例；② 246 条双人独立标注金标 JSONL（含 `first_theme` 与仲裁前双人列） | 跑 `golden_eval.py --strict-closed-set --prd-gate` 过三层门禁 |
| **TODO 2** | **P0** | DIH 公开采集四态表 + 单 ASIN 受控实测（D08 确认不采） | B6 / T2（Issue #6） | ① DIH 四源能力状态表；② 单 ASIN 受控实测回执（耗时/限流） | 消费链 `/collections/ingest` 实跑入库 |
| **TODO 3** | **P1** | AD-Growth 广告数据降级对接（单店脱敏快照） | T5（Issue #6） | ① 七字段差距表；② 一次性单店脱敏快照与 manifest | 消费侧校验字段与脱敏入库 |

> **安全红线（三项通用）**：所有 API Key、令牌、数据库凭证请**私发传递**，仅通过运行环境注入，严禁写入代码库、群聊公开记录或命令行参数。

---

## TODO 1（P0）：打标模型接入与 246 条 60 主题分层金标

### 1.1 当前卡点
1. 工作台已内置 OpenAI 兼容打标适配器（`backend/nlp/openai_predictor.py`），支持 DeepSeek、Kimi（Moonshot）及任意兼容 `/chat/completions` 的端点，已内置 60 主题闭集提示词、超时控制与美元硬熔断；本地单测已全通过。
2. 同步到本仓的 `ai-nlp-voc` 副本缺少任务队列、服务启动和鉴权模块，无法直接部署运行。
3. 现有两份金标（`golden_set_human149.jsonl` 125 条、`golden_set_500_consensus.jsonl` 435 条）使用的是旧母婴标签（`TAG_*`），未对齐工作台 60 个跨品类核心主题（`THM-*`）；且 125 条人工集与 DeepSeek 预测重合度 125/125，无法作为独立评测基准。

### 1.2 请你具体做什么（两步）

#### 第一步：模型路径（已拍板走路径 A）
- **路径 A【已确认】**：由工作台 / LL 侧自备独立测试用 **DeepSeek 或 Kimi（Moonshot）** 账号并配置模型商侧账号消费限额；不要求周健侧外发生产 Key，也不要求新增 OpenAI 兼容层。周健侧 1 人日内提供 API1/API2 合同摘要与全合成 fixture 即可。
- **路径 B（保留可选）**：仅在后续决定接入周健侧正式打标服务（`tag_id → THM-*` 映射）时单独立项估工。

#### 第二步：交付 246 条 60 主题分层金标文件
- **文件格式**：UTF-8 编码的 **JSONL**（每行一条 JSON 对象），共 **246 条**。
- **抽样与独立复核要求**：
  1. **按主题分层**：重点高频主题每类尽量 ≥ 10 条（避免单类仅 5 条时 95% 稳定区间下界达不到 0.70）。
  2. **多情感与多语种覆盖**：覆盖正面、中性、负面评价，以及主要站点语种（如 `en`、`de`、`ja` 等）。
  3. **独立人工复核**：情感、推荐意愿分组与主题标签须经人工独立判定，不能直接照搬某单一模型的预测结果。
  4. **已脱敏**：评论正文不得包含真实买家姓名、邮箱、电话、收货地址或完整订单号。
- **单行 JSON 格式样例（直接兼容评分脚本）**：

```json
{
  "review_id": "rev_0001",
  "text": "The lid seal started leaking into my bag after two weeks of daily use.",
  "language": "en",
  "golden_overall_sentiment": "negative",
  "golden_proxy_nps": "detractor",
  "golden_first_theme": "THM-PQ-10",
  "annotator_a_first_theme": "THM-PQ-10",
  "annotator_b_first_theme": "THM-PQ-10",
  "golden_labels": ["THM-PQ-10", "THM-PQ-06"]
}
```

- **字段取值约束**：
  - `review_id`：唯一字符串编号（严禁重复）。
  - `text`：经脱敏出口链与人工隐私复核签署的评论原文。
  - `language`：两位语种码（`en` / `de` / `ja` / `fr` / `es` / `zh` 等）。
  - `golden_overall_sentiment`：仅允许 `positive`、`neutral`、`negative`。
  - `golden_proxy_nps`：仅允许 `promoter`（推荐者）、`passive`（中立者）、`detractor`（贬损者）。
  - `golden_first_theme`：仲裁后的单一首要主题，须在 60 个 `THM-*` 闭集内且包含于 `golden_labels`。
  - `annotator_a_first_theme` / `annotator_b_first_theme`：两位标注员**仲裁前**独立判定的首要主题（用于计算 PRD 8.1 双人标注 Cohen κ）。
  - `golden_labels`：字符串数组，仅允许填写「附录 A」中的 60 个 `THM-*` 主题编号（每条评论 1–5 个主题，无匹配可为 `[]`）。

### 1.3 验收标准
先在独立安全会话导出对应环境变量（切勿把密钥写在命令行前缀里），再执行：

```bash
# DeepSeek 示例（--api-key-env 只传环境变量名称；预算守卫为超限后下一请求停发，须叠加平台账号限额）
python3 -m backend.nlp.golden_eval <246条金标.jsonl> \
  --provider deepseek --api-key-env DEEPSEEK_API_KEY \
  --tags-trusted --strict-closed-set --prd-gate \
  --min-tag-support 30 --timeout 20 --max-budget-usd 2.0 \
  --out artifacts/a7_eval_receipt.json
```

PRD 8.1 三层门禁全部通过（CLI 退出码 `0`）且经独立审批启用 `VOC_REAL_TAGGER_ENABLED=true` 绑定同指纹回执后，方可将真实模型切为工作台计数来源（规则兜底标签永不计入统计）：
1. 整体首要主题说中率 ≥ `0.80`（`< 0.60` 否决）；
2. 双人标注仲裁前一致性系数 Cohen's κ ≥ `0.61`；
3. 达最小样本量（默认 `30`）的单主题精确率 Wilson 95% 区间下界 ≥ `0.70`（调用失败与超时全分母计答错；必验或高频金标主题零预测显式判失败；样本不足主题显式标 `unverified`）。

---

## TODO 2（P0）：公开采集服务（D01–D34）测试接入与买家问答确认

### 2.1 当前卡点
- 工作台首次使用页（D15）已完成 Amazon ASIN/链接、Shopify `/products/`、Walmart `/ip/` 解析与「1 本品 + 3 竞品」建档落库，并在 `backend/connectors/onboarding.py` 预留了 `trigger_public_collection` 触发钩子，等待真实采集服务接口对接。
- 买家问答（D08）尚未明确：自家售前问答已确认可用客服工单覆盖，但竞品商品页的公开买家问答是否可由现有采集端点一并返回尚待核实。

### 2.2 双方已对齐口径与下一步（3 件事）

1. **DIH 四源能力状态表（2 个工作日内）**：由 DIH Owner 按 `仓内实现 / 历史证据 / 本次未测 / 阻塞` 四态逐项给出 Amazon 评论（D01）、Walmart 评论（D02）、Shopify 公开页（D03）、Reddit 社区（D06，5 端点）状态；文档与凭证获批后经指定渠道交付。
2. **D08 买家问答（Q&A）【已确认拍板】**：测试期竞品页 Q&A **暂不采集**，仅用自家客服工单（D18）与购前评论做问答缺口分析。
3. **单 ASIN 受控实测替代未实测承诺**：先授权执行一次单 ASIN 受控实测，依据实测回执（提交/完成时间、成功率、重试分布、实际条数）再定工作台退避参数与进度条文案；工作台侧已补齐 `collection_jobs` 任务表与 `/api/v1/workbench/collections/ingest` 脱敏去重消费接口。

### 2.3 验收标准
- 工作台测试环境调用你提供的接口，输入 1 个真实 Amazon ASIN 后，能够触发采集并将脱敏后的真实评论写入工作台 `voices` 表，总览页面从「收集中」自动切换为「已就绪」。

---

## TODO 3（P1）：AD-Growth 广告数据只读对接（T5）

### 3.1 背景与已拍板降级方案【已确认】
- 经周健侧核查，AD-Growth 现状为「人工上传 CSV → 覆盖式单例快照」，尚无多租户按日管线。
- LL 已书面拍板接受 **降级方案 A**：测试期先由周健侧提供 ① **七字段差距表**（0.5–1 人日），② **一次性、单店、明确窗口的脱敏快照**（附 manifest 绑定店铺/窗口/粒度/文件 SHA/接收主体），工作台侧独立承担租户隔离与消费再脱敏；按日多租户管线不纳入本轮，后续按需另立项或走卖家 CSV 上传。

### 3.2 请你具体做什么
1. **确定测试环境只读接入方式**（任选你侧最方便的一种）：
   - 方式 1：只读数据库视图 / 只读 SQL 查询账号；
   - 方式 2：内部 HTTP 只读 API（给接口地址、参数与返回 JSON 样例）；
   - 方式 3：按天导出的只读对象存储路径（CSV / Parquet / JSONL）。
2. **确认返回字段清单**（勾选已有字段，标注实际字段名）：
   - [ ] 店铺 / 租户标识（用于严格多租户隔离）
   - [ ] 站点 / 国家码（如 US / DE / JP）
   - [ ] 统计日期（按天 T+1 即可）
   - [ ] 商品标识（ASIN / SKU）
   - [ ] 广告搜索词（Search Term）
   - [ ] 展示量（Impressions）、点击量（Clicks）
   - [ ] 花费（Spend + 币种）、成交额（Sales）与订单数（Orders）
3. **提供测试环境最小只读凭证**（仅需读权限，无需任何写/投放权限，私发通过环境变量配置）。

### 3.3 验收标准
- 工作台能按租户与 ASIN 读取测试店铺近 30 天广告搜索词数据，并校验跨租户零串数、搜索词脱敏后落库。

---

## 附录 A：60 个跨品类核心主题编号速查表（`backend/nlp/themes_60_core.json` v7.5.1）

> 标注 246 条金标及对齐打标服务输出时，请**严格使用下表 `theme_id`**（共 60 个，其中 5 个 `P0` 为安全/高敏置顶项）。

### 1. 产品质量与安全（Product Quality & Safety，12 个）

| theme_id | 风险等级 | 中文名称 | 英文名称 | 判定要点 |
| --- | --- | --- | --- | --- |
| `THM-PQ-01` | **P0** | 电气与过热安全隐患 | Electrical & Overheating Hazard | 正常使用或充电时过热、冒烟、火花、融化、触电/起火风险 |
| `THM-PQ-02` | **P0** | 物理伤害与尖锐风险 | Physical Injury & Sharp Edge Risk | 锐边割伤、夹手、小零件误吞风险、结构断裂致伤 |
| `THM-PQ-03` | **P0** | 异味与有害化学残留 | Chemical Odor & Material Toxicity | 刺鼻化学气味、皮肤刺激过敏、疑似有毒或不合规材质 |
| `THM-PQ-04` | P1 | 开箱即损与无法开机 | Dead on Arrival (DOA) | 开箱首次使用即无法开机或完全不工作 |
| `THM-PQ-05` | P1 | 核心功能失效与故障 | Core Functionality Failure | 核心宣称功能停止工作、间歇性失灵或无法完成主要任务 |
| `THM-PQ-06` | P1 | 耐用性与早期磨损 | Durability & Premature Wear | 正常使用下过早老化、开裂、断裂、脱皮或损坏 |
| `THM-PQ-07` | P1 | 电池续航与充电异常 | Battery Life & Charging Defect | 掉电快、充不进电、续航远低于预期或电池鼓包 |
| `THM-PQ-08` | P2 | 做工瑕疵与外观缺陷 | Workmanship & Cosmetic Defect | 划痕、凹陷、走线不齐、溢胶、掉漆或接缝松动 |
| `THM-PQ-09` | P2 | 材质廉价与手感不佳 | Material Quality & Cheap Feel | 材质单薄脆弱、廉价塑料感、质感低于品类标准 |
| `THM-PQ-10` | P1 | 密封渗漏与防水失效 | Leakage & Seal Failure | 密封圈/接口漏水、漏气、进灰或防水失效 |
| `THM-PQ-11` | P2 | 运行噪音与异常震动 | Excessive Noise & Vibration | 运行时异响、嗡鸣、咔嗒声或剧烈震动 |
| `THM-PQ-12` | P1 | 批次一致性与品控波动 | Batch Consistency & QC Variance | 复购反馈不同批次/台次质量明显下滑或用料缩水 |

### 2. 易用性与设计（Usability & Design，10 个）

| theme_id | 风险等级 | 中文名称 | 英文名称 | 判定要点 |
| --- | --- | --- | --- | --- |
| `THM-UD-01` | P2 | 安装与初次设置困难 | Setup & Installation Difficulty | 组装、安装固定、配对或首次初始化困难 |
| `THM-UD-02` | P3 | 说明书不清晰或缺失 | Unclear or Missing Instructions | 说明书、图示或翻译含糊不清或缺失 |
| `THM-UD-03` | P2 | 人体工学与使用舒适度 | Ergonomics & Comfort | 握持别扭、过重、佩戴不舒服或使用费力 |
| `THM-UD-04` | P2 | 交互控件与界面易用性 | Controls & UI Usability | 按键、旋钮、触控、屏幕可读性或菜单逻辑难用 |
| `THM-UD-05` | P1 | App与连接稳定性问题 | App & Connectivity Reliability | 配套 App 闪退、蓝牙/Wi-Fi 频断或固件升级失败 |
| `THM-UD-06` | P2 | 尺寸与适配兼容性问题 | Size, Fit & Compatibility | 尺寸、接口、支架或配件与目标设备/空间不匹配 |
| `THM-UD-07` | P3 | 清洁与日常维护不便 | Cleaning & Maintenance Effort | 难拆洗、除垢维护麻烦、藏污纳垢或易发霉 |
| `THM-UD-08` | P3 | 便携性与收纳设计 | Portability & Storage Design | 折叠、收纳袋、外出携带重量、理线或占空间 |
| `THM-UD-09` | P3 | 工业设计与外观审美 | Aesthetics & Industrial Design | 外观颜值、配色工艺与工业设计质感评价 |
| `THM-UD-10` | P3 | 配件完整性与扩展需求 | Accessories & Feature Requests | 希望增加附件、备用件、加长电源线或扩展功能 |

### 3. 价值与定价（Value & Pricing，8 个）

| theme_id | 风险等级 | 中文名称 | 英文名称 | 判定要点 |
| --- | --- | --- | --- | --- |
| `THM-VP-01` | P2 | 整体性价比评价 | Overall Value for Money | 性能质量与售价是否匹配（物超所值或定价偏高） |
| `THM-VP-02` | P2 | 价格波动与买贵不满 | Price Drop & Pricing Fairness | 刚买即降价、跨渠道价差或不支持保价 |
| `THM-VP-03` | P2 | 促销优惠与折扣码问题 | Promotion & Coupon Friction | 优惠券/折扣码失效、满减或组合优惠规则不清 |
| `THM-VP-04` | P2 | 耗材与后续使用成本 | Consumables & Ongoing Cost | 滤芯、替换装或专用耗材偏贵或难买 |
| `THM-VP-05` | P1 | 订阅付费与隐性收费 | Subscription & Hidden Fees | 核心功能锁在会员付费墙内、意外续费或隐性收费 |
| `THM-VP-06` | P2 | 运费关税与结算费用 | Shipping, Tax & Duty Cost | 运费过高、退货运费扣除、意外关税或附加费 |
| `THM-VP-07` | P3 | 竞品价格对比劣势 | Competitor Price Comparison | 明确提及同价位或更低价竞品更划算 |
| `THM-VP-08` | P3 | 套装组合与规格定价 | Bundle & Tier Pricing Value | 多件装分量、套装组合或高低配定价结构评价 |

### 4. 物流与包装（Logistics & Packaging，10 个）

| theme_id | 风险等级 | 中文名称 | 英文名称 | 判定要点 |
| --- | --- | --- | --- | --- |
| `THM-LP-01` | P2 | 配送延迟与时效超期 | Late Delivery & Transit Delay | 晚于承诺送达时间或在途停滞过久 |
| `THM-LP-02` | P1 | 包裹丢失或未收到货 | Lost Package or Non-Delivery | 丢件、显示已签收但未收到或错投他人地址 |
| `THM-LP-03` | P1 | 运输破损与包装防护不足 | Transit Damage & Inadequate Protection | 外箱压扁、缓冲不足导致商品在途破损 |
| `THM-LP-04` | P1 | 错发商品与SKU混淆 | Wrong Item or Variant Shipped | 发错型号、颜色、尺码或完全发错商品 |
| `THM-LP-05` | P1 | 少发漏发与配件缺失 | Missing Parts or Short Shipment | 数量少发、缺电源线/螺丝或漏装标配附件 |
| `THM-LP-06` | P1 | 疑似二手退货重新发货 | Used or Resealed Item Received | 封条破损、有指纹/使用痕迹或二次封箱退货件 |
| `THM-LP-07` | P2 | 物流轨迹缺失与信息不透明 | Tracking Visibility & Status Gaps | 单号无效、轨迹长期不更新或通知滞后 |
| `THM-LP-08` | P3 | 开箱体验与礼盒包装质感 | Unboxing & Gift Packaging Quality | 礼盒精美度、送礼体面度、易开启性或环保材质 |
| `THM-LP-09` | P2 | 缺货断货与预售等待 | Out of Stock & Backorder Delay | 目标规格长期缺货、预售等待过长或因缺货砍单 |
| `THM-LP-10` | P3 | 承运商派送服务问题 | Carrier Delivery Handling | 快递员暴晒/淋雨乱放、无视派送备注或粗暴装卸 |

### 5. 客服与售后质保（Customer Service & Warranty，10 个）

| theme_id | 风险等级 | 中文名称 | 英文名称 | 判定要点 |
| --- | --- | --- | --- | --- |
| `THM-CS-01` | P1 | 客服响应速度慢或失联 | Slow Support Response & Unreachability | 回复等待过长、邮件/工单石沉大海或找不到人工 |
| `THM-CS-02` | P2 | 客服态度与专业度问题 | Agent Attitude & Competence | 态度敷衍生硬、机械套话或无法解决技术问题 |
| `THM-CS-03` | P1 | 退货流程繁琐与门槛高 | Return Process Friction | 退货标签难获取、退货期短或退货条件苛刻 |
| `THM-CS-04` | P1 | 退款延迟或金额争议 | Refund Delay & Amount Dispute | 退款迟迟不到账、擅自部分退款或拒退争议 |
| `THM-CS-05` | P1 | 质保兑现与保修争议 | Warranty Claim & Coverage Dispute | 拒赔、保修范围不清或要求过度举证才肯换新 |
| `THM-CS-06` | P2 | 换货与补发履约效率 | Replacement & Reshipment Speed | 换货或补发配件的响应与寄送效率 |
| `THM-CS-07` | P2 | 售前咨询响应与选型指导 | Pre-Purchase Q&A & Sizing Guidance | 购买前关于适配型号、规格参数或时效的咨询 |
| `THM-CS-08` | P2 | 订单修改与取消处理 | Order Modification & Cancellation | 发货前无法取消订单、改地址或改 SKU |
| `THM-CS-09` | P2 | 故障排查与技术支持质量 | Technical Troubleshooting Effectiveness | 技术排查指引、维修方案或升级处理是否有效 |
| `THM-CS-10` | P3 | 优质售后与主动关怀表扬 | Positive Service & Loyalty Praise | 明确表扬客服响应快、大方换新或售后体验极佳 |

### 6. 营销与预期落差（Marketing & Expectation Gap，10 个）

| theme_id | 风险等级 | 中文名称 | 英文名称 | 判定要点 |
| --- | --- | --- | --- | --- |
| `THM-ME-01` | P1 | 详情页描述与实物不符 | Product Not As Described | 实物与标题、五点或详情页参数描述明显不符 |
| `THM-ME-02` | P2 | 主图色差与视觉误导 | Color & Photo Misrepresentation | 实物颜色、质感或大小观感与主图渲染图偏差大 |
| `THM-ME-03` | P1 | 参数虚标与性能夸大 | Exaggerated Specs & Performance Claims | 实测容量、续航、吸力/功率或范围远低于宣传参数 |
| `THM-ME-04` | P2 | 尺码表与规格标注不准 | Inaccurate Sizing Chart or Dimensions | 尺码表、尺寸或重量标注错误误导下单 |
| `THM-ME-05` | P2 | 适用场景与限制说明不足 | Missing Use-Case Limitations | 页面未说明前提条件、地区电压或场景限制 |
| `THM-ME-06` | P2 | 套装内容物清单歧义 | Ambiguous In-Box Contents | 展示图里的道具或选配件未明确标注“不含在内” |
| `THM-ME-07` | **P0** | 正品疑虑与品牌信任度 | Authenticity & Brand Trust Concern | 怀疑假货、山寨、低质贴牌或质疑品牌真实性 |
| `THM-ME-08` | P2 | 社媒达人种草落差 | Influencer & Social Ad Hype Gap | 实物远不如 TikTok / Instagram / YouTube 达人广告效果 |
| `THM-ME-09` | **P0** | 合规认证与宣称真实性 | Certification & Regulatory Claim Doubt | 质疑 UL / CE / FCC / FDA / 有机环保等认证宣称真伪 |
| `THM-ME-10` | P3 | 超预期惊喜与口碑推荐 | Exceeded Expectations & Advocacy | 体验超出页面预期，明确表示强烈推荐或愿意回购 |

---

## 附录 B：周健快速回执模板（直接填完回复即可）

```text
1. TODO 1（打标模型 & 246 条金标）
   - 模型路径选择：路径 A（提供测试 Key）/ 路径 B（提供 HTTP 端点）
   - 预计交付时间：
     * 模型 Key 或端点：
     * 246 条 60 主题分层金标 JSONL：

2. TODO 2（公开采集 & 买家问答 D08）
   - 测试采集文档/curl 预计给出时间：
   - Amazon 商品详情端点是否返回 Q&A：是（附样例） / 否（选：补端点，预计___ / 测试期暂不采竞品 Q&A）
   - 1+3 建档预计耗时与限流口径：

3. TODO 3（AD-Growth 广告数据只读对接）
   - 推荐接入方式：只读 DB 视图 / 内部 HTTP 只读 API / 对象存储导出
   - 预计给出测试只读权限时间：
```
