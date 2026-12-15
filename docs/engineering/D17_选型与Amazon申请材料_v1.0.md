# D17 Amazon 买家消息接口选型与 Amazon API 申请材料（v1.0）

- **适用项目**：Sage Customer Voice Workbench（VOC）
- **文档定位**：工程决策与合规申请执行手册（可直接用于开发评审与官方表单提交）
- **版本日期**：2026-04
- **标签说明**：本文仅使用 `【已确认】` `【建议】` `【实证】` `【待确认】` 四类标签

---

## 执行摘要（Executive Summary）

1. **D17 Amazon 买家消息（Buyer-Seller Messaging）选型决策【建议】**：
   - **Primary（P0 默认方案）**：采用**自建租户隔离邮件中继架构**（Amazon Seller Central 买家消息通知转发 -> 每店独立随机入站邮箱 -> AWS SES Inbound Receiving -> 内存级 Lambda PII 脱敏器 -> VOC 存储）。该方案边际成本极低（5 万封/月低于 USD 12），无需卖家购买三方客服 SaaS，天然满足单店隔离、纯只读、PII-First 脱敏与 US/EU/UK/JP 多站点支持。
   - **Fallback / Enterprise（P1 增强方案）**：面向已使用 eDesk 的中大卖家，提供 **eDesk Open API v2** 只读连接器（`GET /v1/tickets` 游标增量同步 + `GET /v1/tickets/{ticketId}/messages` + Message Rule Webhook），补齐历史会话回溯与卖家侧回复上下文；P2 阶段按需兼容 **Zendesk Global OAuth**（覆盖 ChannelReply + Zendesk 存量客户）。
2. **Amazon SP-API 角色拆分决策【建议】**：
   - 经核验 Amazon 官方 Role Mappings，VOC Workbench 所需的全部核心数据源（D09 订单汇总、D10 FBA/FBM 退货、账号绩效与卖家反馈、Brand Analytics、Customer Feedback API）**均可通过标准非 PII 角色获取，零 Restricted PII 角色依赖**。
   - **Phase 1 申请策略**：仅申请 4 个标准 Non-PII 角色（`Inventory and Order Tracking`、`Amazon Fulfillment`、`Selling Partner Insights`、`Brand Analytics`，另加 `Product Listing` 用于 ASIN 目录属性）。该策略走 Standard Review，规避 Phase 2 架构评审与年度第三方渗透测试（USD 5,000 至 10,000 以上/年），大幅缩短过审周期。
3. **Amazon Ads API 申请策略【建议】**：
   - 通过 **Amazon Ads Partner Network** 以 Partner 身份申请，创建独立于 SP-API 的 **Login with Amazon（LwA）** 客户端，获取 `advertising::campaign_management` 权限。
   - 报表层当前对接 v3 Search Term Report（`spSearchTerm` / `sbSearchTerm`），并预留适配器以应对 Amazon 官方公告的 **2027-06-30 Reporting API v3 下线时间点**（迁移至 Ads Reporting v1）。

---

## 第一部分：D17 Amazon 买家消息三方接口选型与安全评估

### 1.1 背景与硬性约束

- **官方 API 缺口【已确认】**：Amazon SP-API 的 `Messaging API v1` 与 `Messaging Automations API v2026-04-20` 均为单向出站接口（卖家发给买家），不提供拉取买家入站消息或完整对话线程的只读接口。
  - 官方文档：`https://developer-docs.amazon.com/sp-api/docs/roles-in-the-selling-partner-api`
- **PRD 安全硬性要求【已确认】**：
  1. **租户与单店隔离**：每店独立 OAuth 或每店独立入站转发地址，严禁跨租户共享凭证。
  2. **只读与最小权限**：仅采集入站/会话文本用于 VOC 洞察，禁止写回、发送消息或修改工单。
  3. **PII-First 脱敏与留存合规**：进入 LLM 或持久化存储前，剥离买家姓名、邮箱、电话、地址、敏感订单 PII；具备清晰的数据留存与删除策略。
  4. **多店多站点覆盖**：支持同一租户下多个 Amazon 店铺及 US、EU、UK、JP 站点。

### 1.2 主流方案横向评估（2025-2026 实证）

| 评估维度 | 方案 A：Direct Email Relay（AWS SES 入站中继） | 方案 B：eDesk Open API v2 | 方案 C：ChannelReply + Zendesk / Gorgias / Help Scout | 方案 D：Sellerboard / FeedbackWhiz |
| :--- | :--- | :--- | :--- | :--- |
| **接入原理【实证】** | 卖家在 Seller Central 配置 Buyer Messages 通知转发至 Sage 分配的单店专属邮箱 | 卖家在 eDesk 绑定 Amazon，Sage 通过 eDesk Open API v2 拉取工单与消息 | ChannelReply 将 Amazon 消息路由至客服系统，Sage 再对接客服系统 API | 卖家利润分析或索评工具，无面向第三方多租户的买家入站消息只读 API |
| **认证与隔离模型** | 每店独立随机邮箱（含 HMAC 校验码）+ SPF/DKIM/DMARC 校验 + 单店 KMS 加密上下文 | Per-Account API Token（Bearer Token）；标准 Token 默认具备账号管理员权限【实证】 | Zendesk 支持多租户 Global OAuth2（可限 `read`）；Gorgias 公开应用需 OAuth2；Help Scout OAuth2 Token 有效期 2 天 | 不适用（无公开多租户 OAuth 消息 API） |
| **只读最小权限** | **原生只读**（仅接收邮件，无发信与 Seller Central 写权限） | **弱**（标准 Token 权限过大，需由 Sage 客户端强制限制仅调用 GET 接口） | **中**（Zendesk 支持 `read` Scope；但需同时信任 ChannelReply 与客服平台两层） | 不满足 |
| **PII 脱敏时机** | **入库前内存脱敏**（AWS SES -> Lambda 实时剥离 PII 后再写库，原文不落盘或 24h 销毁） | 拉取 JSON 后在同步 Worker 内存脱敏；原文仍留存在 eDesk | 拉取后脱敏；原文同时留存在 ChannelReply 与客服平台 | 不适用 |
| **多站点支持（US/EU/UK/JP）** | 原生支持（各站点 Notification Preferences 独立配置转发地址） | 原生支持（`GET /v1/channels` 区分站点渠道） | 原生支持（ChannelReply 支持无限 Amazon 店铺连接） | 不适用 |
| **历史回溯与卖家回复** | 仅采集配置后的新入站消息；不含卖家在后台的回复 | 支持历史工单回溯，包含买家与卖家完整对话线程 | 支持客服系统内的历史工单与完整线程 | 不适用 |
| **成本估算（月度）【实证】** | AWS SES 入站：USD 0.10 / 千封 + USD 0.09 / 千个 256KB 分片；5 万封/月约 **USD 10 至 12**（平台统一承担，卖家零门槛） | Essential USD 45/席（年付）/ USD 55（月付）；Growth USD 99/125；Pro USD 129/159（卖家侧承担，无免费版） | ChannelReply：Standard USD 39/月（200条，年付 USD 31）、Pro USD 79/月（1,000条）、Enterprise USD 199/月（4,000条）+ 客服系统订阅费（双重付费） | 不适用 |
| **合规与审核依赖** | 无需额外 SP-API 角色，遵循 Amazon 买家消息通知转发机制 | 依赖 eDesk 自身 SP-API 合规资质 | 依赖 ChannelReply + 客服平台双重合规资质 | 不适用 |
| **选型结论** | **【建议】Primary（P0 必建）** | **【建议】Fallback / Enterprise（P1 选配）** | **【建议】P2 仅兼容 Zendesk 存量客户** | **【已确认】淘汰** |

**主要实证参考链接**：
- eDesk Open API v2 文档：`https://developers.edesk.com/llms.txt`、`https://developers.edesk.com/reference/listtickets.md`、`https://developers.edesk.com/reference/listticketmessages.md`
- eDesk Message Rules Webhook：`https://support.edesk.com/message-rules`
- ChannelReply 定价与能力：`https://www.channelreply.com/pricing/channelreply`
- Zendesk Global OAuth 文档：`https://developer.zendesk.com/documentation/authentication/creating-and-using-oauth-tokens-with-the-api/`
- AWS SES 定价参考：`https://aws.amazon.com/ses/pricing/`

---

### 1.3 推荐架构设计（Primary + Fallback）

#### 方案 A（Primary，P0）：每店隔离 Amazon 邮件中继架构

1. **卖家侧配置流程（5 分钟自助完成）**：
   - Sage 后台为租户的每个 Amazon 店铺/站点生成唯一入站地址：
     `amz-{region}-{store_short_id}-{hmac8}@inbound.voc.sage.ai`
   - 卖家登录对应站点的 Seller Central -> **Settings** -> **Notification Preferences** -> **Messaging** -> **Edit** -> 勾选 **Buyer Messages**，填入或添加该专属转发邮箱（若卖家已有主邮箱，可通过企业邮箱自动转发规则将来自 `@marketplace.amazon.com` 或 `@amazon.com` 的邮件单向转发至该地址）。
   - Sage 提供一键测试按钮，验证首封测试邮件到达后将连接器状态置为 `ACTIVE`。
2. **入站链路与安全校验**：
   - `Amazon Buyer-Seller Messaging` ->（TLS 1.2+ SMTP）-> `AWS SES Inbound Receiving`（部署在对应合规区域，如 `us-east-1` / `eu-west-1`）-> `SES Receipt Rule` -> 触发 `AWS Lambda (voc-d17-redactor)`。
   - **安全校验点**：
     1. 校验收件人地址中的 `hmac8` 签名，丢弃非法或已解绑店铺的邮件。
     2. 校验邮件头 `SPF`、`DKIM`、`DMARC` 状态，以及原始发件域名白名单（如 `marketplace.amazon.com`、`marketplace.amazon.co.uk`、`marketplace.amazon.de`、`marketplace.amazon.co.jp`、`amazon.com` 等）。
     3. 拒绝超过 10 MB 的异常邮件与可执行附件；VOC 分析仅提取纯文本/HTML 转文本正文，不解析高危附件。
3. **PII-First 脱敏点（写入持久化存储前完成）【建议】**：
   - 在 Lambda 内存中执行确定性正则 + 轻量 NER 脱敏：
     - **买家匿名邮箱**（如 `abc123@marketplace.amazon.com`）：替换为 `buyer_hash = HMAC-SHA256(tenant_salt, alias)`，保留同一买家的多轮会话关联能力，但不存原始邮箱。
     - **买家姓名、电话、收货地址、邮编、银行卡号**：替换为 `[REDACTED_NAME]`、`[REDACTED_PHONE]`、`[REDACTED_ADDR]`。
     - **Amazon Order ID**（格式 `\d{3}-\d{7}-\d{7}`）：提取为结构化外键后，在正文文本中替换为 `[ORDER_ID]`；外键通过 `order_id_hash` 与 D09 非 PII 订单表关联（用于反查 ASIN/SKU/品类，无需暴露订单 PII）。
   - **原文留存策略**：SES 临时 S3 落地桶开启 AWS KMS（AES-256）加密，并配置 S3 Lifecycle Rule 在 **1 天内（24 小时）自动永久删除**（仅用于极端解析失败排障；稳定运行后可切换为直接内存流转、零原文落盘）。
4. **多站点与数据驻留**：
   - US/NA 店铺路由至 `inbound-us.voc.sage.ai`（AWS `us-east-1`）。
   - EU/UK 店铺路由至 `inbound-eu.voc.sage.ai`（AWS `eu-west-1`，满足 GDPR 区域驻留）。
   - JP 店铺路由至 `inbound-jp.voc.sage.ai`（AWS `ap-northeast-1`）。

#### 方案 B（Fallback / Enterprise，P1）：eDesk Open API v2 只读连接器

适用于已部署 eDesk 且需要**历史消息回溯**或**卖家侧回复分析**的成熟卖家。

1. **认证与凭证安全**：
   - 卖家在 `https://dashboard.edesk.com/api-token` 生成独立 API Token，在 Sage 控制台填入。
   - Sage 使用租户独立 KMS 数据密钥加密存储 Token，并在 API 客户端层硬编码只读拦截器（仅允许 `GET` 请求，禁止任何 `POST` / `PUT` / `DELETE` 调用）。
2. **核心接口与同步机制【实证】**：
   - **渠道发现**：`GET https://api.edesk.com/v1/channels`（筛选 Amazon 各站点 channel_id，映射至 Sage 店铺表）。
   - **增量拉取（推荐方式）**：`GET https://api.edesk.com/v1/tickets`
     - 官方明确提示：`page` 分页上限为 10,000 条，同步必须使用 `cursor` 分页并按更新时间升序排列，避免漏单。
     - 精确参数：`order_by=last_updated_at&order_direction=asc&filter_last_updated_at_gte={last_sync_utc_minus_5m_Z}&cursor={nextCursor}`。
   - **拉取会话消息**：`GET https://api.edesk.com/v1/tickets/{ticketId}/messages?page=1&itemsPerPage=100`（单次请求获取工单下全部消息，按 ID 升序）。
   - **实时推送（可选加速）**：引导卖家在 eDesk **Message Rules** 中配置 Sage 单店 Webhook URL（附带租户校验 Token），收到推送后触发单工单增量拉取，并以每 15 分钟一次的 `cursor` 轮询作为兜底对账。
   - **限流控制**：eDesk API 限流恢复速率约 2 req/s【实证】，Worker 需实现按租户 Token Bucket 限流与 `429` 指数退避重试。
3. **PII 脱敏点**：
   - 与方案 A 复用同一套 `voc-pii-redactor` 服务：仅抽取 `ticket.id`、`channel_id`、`sales_order_id`（哈希关联 ASIN）、`message.body`（脱敏后）、`sender_type`（buyer/agent）、`created_at`。丢弃 `contact` 对象中的买家姓名、邮箱、电话、地址字段，绝不写入 VOC 数据库。

#### 成本对比估算（按 100 家活跃店铺、每店月均 500 封买家消息 = 50,000 封/月）

- **方案 A（AWS SES 中继）**：
  - SES 入站接收：50 x USD 0.10 = USD 5.00
  - SES 邮件体分片（按平均 1 个 256KB 分片计）：50 x USD 0.09 = USD 4.50
  - Lambda + S3（24h 自动删除）+ KMS：约 USD 2.00 至 3.00
  - **合计**：约 **USD 11.50 至 12.50 / 月**（单店月均成本低于 **USD 0.13**）。
- **方案 B（eDesk API）**：Sage 侧基础设施成本可忽略（< USD 5 / 月），但卖家需自行承担 eDesk 订阅费（USD 45 至 159 / 席位 / 月）。

---

## 第二部分：Amazon SP-API 与 Amazon Ads API 申请材料包（1.5）

### 2.1 核心策略：VOC Workbench 角色拆分（Non-PII 优先，零 Restricted 依赖）

经逐一核验 Amazon 官方文档 `Selling Partner API Roles` 与 `Role Mappings for SP-API Types`【实证】，VOC Workbench 涉及的数据源与角色映射如下：

| VOC 数据源 | 对应 SP-API 接口或报表类型（Report Type） | 所需 SP-API 角色（满足其一即可） | 是否 Restricted PII | 申请策略 |
| :--- | :--- | :--- | :--- | :--- |
| **D09 订单汇总（非 PII）** | `GET_FLAT_FILE_ALL_ORDERS_DATA_BY_LAST_UPDATE_GENERAL`、`GET_FLAT_FILE_ALL_ORDERS_DATA_BY_ORDER_DATE_GENERAL`、`Orders API v0 / v2026-01-01`（不含买家信息与地址） | `Inventory and Order Tracking` 或 `Amazon Fulfillment` | **否（Non-PII）** | **Phase 1 申请** |
| **D10 FBA 退货** | `GET_FBA_FULFILLMENT_CUSTOMER_RETURNS_DATA` | `Amazon Fulfillment` | **否（Non-PII）** | **Phase 1 申请** |
| **D10 FBM 退货** | `GET_FLAT_FILE_RETURNS_DATA_BY_RETURN_DATE` | `Inventory and Order Tracking` | **否（Non-PII）** | **Phase 1 申请** |
| **账号绩效与卖家反馈** | `GET_V2_SELLER_PERFORMANCE_REPORT`、`GET_SELLER_FEEDBACK_DATA`、`Sellers API v1 (getMarketplaceParticipations)` | `Selling Partner Insights` | **否（Non-PII）** | **Phase 1 申请** |
| **Brand Analytics** | `GET_BRAND_ANALYTICS_SEARCH_TERMS_REPORT`、`GET_BRAND_ANALYTICS_SEARCH_QUERY_PERFORMANCE_REPORT`、`GET_BRAND_ANALYTICS_REPEAT_PURCHASE_REPORT`、`GET_BRAND_ANALYTICS_MARKET_BASKET_REPORT` | `Brand Analytics` | **否（Non-PII）** | **Phase 1 申请** |
| **Customer Feedback（评论/退货主题洞察）** | `Customer Feedback API v2024-06-01`（`getItemReviewTopics`、`getItemBrowseNode`、退货主题洞察，类似 OX） | `Brand Analytics` 或 `Selling Partner Insights` | **否（Non-PII）** | **Phase 1 复用上述角色** |
| **商品目录与 ASIN 属性** | `Catalog Items API v2022-04-01` | `Product Listing` | **否（Non-PII）** | **Phase 1 建议勾选** |
| **未来扩展：主动出站消息** | `Messaging API v1`、`Messaging Automations API v2026-04-20` | `Buyer Communication` | **否（Non-PII）** | Phase 2 按需追加 |
| **高敏 PII（明确不申请）** | `getOrderBuyerInfo`、`getOrderAddress`、`GET_ORDER_REPORT_DATA_SHIPPING`、`GET_ORDER_REPORT_DATA_INVOICING`、`GET_ORDER_REPORT_DATA_TAX` | `Direct-to-Consumer Shipping (Restricted)`、`Tax Invoicing (Restricted)`、`Tax Remittance (Restricted)` | **是（Restricted PII）** | **【建议】Phase 1 明确不申请** |

**官方核验文档**：
- SP-API 角色定义：`https://developer-docs.amazon.com/sp-api/docs/roles-in-the-selling-partner-api`
- SP-API 报表与类型角色映射：`https://developer-docs.amazon.com/sp-api/docs/role-mappings-for-types`
- Customer Feedback API：`https://developer-docs.amazon.com/sp-api/docs/customer-feedback-api`

**为什么 Phase 1 坚决不申请 Restricted PII 角色？【建议】**
1. 申请 Restricted 角色会强制触发 **Phase 2 Data Security Assessment**（与 Amazon SP-API Solutions Architecture 团队进行屏幕共享架构评审），审核周期显著拉长。
2. 申请 Restricted 角色会触发 DPP Section 2 全部重资产合规要求，包括**每年一次独立第三方渗透测试**（DPP 2.7.2，市场报价约 USD 5,000 至 10,000 以上/应用）与年度第三方安全评估。
3. VOC Workbench 的业务本质是商品/评论/退货/搜索词洞察，不需要买家真实姓名、收货街道地址或开票税号。不申请 Restricted 角色既符合最小权限原则，又完全契合 PII-First 产品理念。

---

### 2.2 Amazon SP-API Data Protection Policy（DPP）安全控制要求核对清单

Amazon 于 **2025 年 11 月 25 日** 生效了新版 DPP 与 AUP【实证】（文档：`https://developer-docs.amazon.com/sp-api/changelog/updates-to-the-data-protection-policy-and-acceptable-use-policy` 及 `https://developer-docs.amazon.com/sp-api/docs/guidance-to-address-key-security-controls-in-sp-api-integration`）。

#### A. Section 1：通用安全要求（所有 SP-API 应用必选，Phase 1 必须全部达标）

| 控制域 | Amazon DPP 具体要求【实证】 | Sage 落地动作与检查状态 |
| :--- | :--- | :--- |
| **1.1 网络保护** | 实施网络分段、防火墙、ACL、IDS/IPS；所有访问 SP-API 数据的服务器和终端部署防病毒/防恶意软件，**每月更新**且配置策略**禁止用户自行禁用**。 | 云 VPC 私有子网隔离 + WAF/Security Groups + 终端 EDR 强制策略【待确认】 |
| **1.2 访问管理（RBAC）** | 每人唯一账号（严禁共享/默认账号）；最小权限原则；**每季度**执行人员与服务权限复核；员工/外包离职或转岗后 **24 小时内** 撤销访问权限；禁止在个人设备存储 Amazon 数据。 | SSO + IAM RBAC + 季度权限审计工单 + HR 离职 24h 自动触发撤销【待确认】 |
| **1.4 凭证与认证管理** | 密码至少 12 位（含大小写、数字、特殊字符，不含用户名）；保留最近 **10 次** 密码历史；密码最短使用 1 天、最长 365 天；连续 **10 次** 登录失败锁定账号；全员强制 **MFA**；SP-API 密钥使用 KMS（AES-128+，推荐 AES-256）加密存储，**每年轮换 API 密钥**。 | IdP 密码策略 + TOTP/硬件 MFA + AWS Secrets Manager/KMS 存储 LwA 凭证 + 年度轮换日历【待确认】 |
| **传输加密** | 所有外部接口、跨网络边界及发送给第三方的数据强制使用 **TLS 1.2+**（或 SFTP/SSH-2）。 | ALB/API Gateway 强制 TLS 1.2+，禁用低版本协议【待确认】 |
| **数据留存与删除** | 非 PII 数据留存**不超过 18 个月**（除非法律/税务明确要求）；收到 Amazon 删除通知、客户撤销授权或合作终止后 **30 天内** 永久安全删除全部数据（含实时实例）。 | 数据库 TTL 分区策略（18 个月自动归档清除）+ 租户解绑 30 天内硬删除作业【待确认】 |
| **安全事件响应** | 发现安全事件或数据泄露后 **24 小时内** 发送邮件至 `security@amazon.com`；必须指定随时可联系的 **Incident Management Point of Contact（IMPOC）**。 | 设立 `security@sage.ai` 与指定 IMPOC 负责人及 24h 响应 SOP【待确认】 |
| **安全意识培训** | 所有 Approved Users（可接触系统的人员）**每年至少一次** 完成数据保护与 IT 安全意识培训。 | 年度安全培训记录存档【待确认】 |
| **供应商与审计配合** | 对处理数据的分包商/第三方供应商执行风险评估；配合 Amazon 及其关联方、代理或审计机构的合规检查。 | 维护云与 LLM 供应商 DPA 与风险评估清单【待确认】 |

#### B. Section 2：PII 附加安全要求（仅申请 Restricted 角色时强制，供 Phase 2 评估与高标准对齐）

| 控制域 | Amazon DPP Section 2 要求【实证】 | 频率 / 时限 |
| :--- | :--- | :--- |
| **PII 留存上限** | 订单送达后 **30 天内** 永久安全删除全部 PII。 | 订单送达后 <= 30 天 |
| **静态加密与 KMS** | 全部 PII（含服务器、数据库、备份、终端磁盘）使用 AES-128+（推荐 AES-256）或 RSA-2048+ 加密，纳入专用 KMS 管理，加密密钥**每年轮换**。 | 持续生效；密钥年度轮换 |
| **日志与审计** | 安全日志（访问、认证、数据导出）至少保留 **12 个月**；**每两周（Bi-weekly）** 执行日志审查。 | 保留 >= 12 个月；每 2 周审查 |
| **漏洞扫描与修复（DPP 2.7.1）** | 对所有系统**每月**执行漏洞扫描；**Critical 漏洞 7 天内修复**，**High 漏洞 30 天内修复**。 | 每月扫描；7 天 / 30 天修复 |
| **渗透测试与评估（DPP 2.7.2）** | **每年（每 365 天）** 执行独立第三方渗透测试与正式第三方安全评估。 | 每年 1 次 |
| **资产与灾备管理** | **每季度**更新处理 PII 的设备与系统清单；实施变更控制与审批/测试职责分离；配置 DLP；异地灾备（Geographically dispersed backups）并**每季度**演练备份恢复。 | 每季度盘点与演练 |

---

### 2.3 审核流程与 5 天响应死线规则（5-Day Response Rule）

- **官方规则【已确认】**（来源：`https://developer-docs.amazon.com/sp-api/docs/register-as-a-public-developer`）：
  1. 提交 Public Developer Profile 后，Amazon 通过 **Solution Provider Portal / Seller Central Case** 向主管理员邮箱发送补件或问询通知。
  2. **5 天硬死线**：收到问询后必须在 **5 天内（within five days）** 回复。超时未回复，Case 将被自动关闭（Closed），SP-API 权限保持未开通状态，只能重新排队提交。
  3. **官网前置硬门槛**：Public Developer 必须提供公开可访问的 HTTPS 官网，包含清晰的产品功能说明、完整商业联系信息、**Privacy Policy** 与 **Terms of Service**。处于建设中、仅限登录可见或带证书告警的网站会被直接拒审。
- **团队防超时保障机制【建议】**：
  - 使用团队共享邮箱组（如 `amazon-dev-ops@sage.ai`）作为管理员通知邮箱，转发至 Slack 告警群与值班人手机。
  - 内部规定 **24 小时内** 必须给出初版回复草稿，48 小时内完成 Case 提交，严禁拖到第 4 至 5 天。

---

### 2.4 SP-API Public Developer Profile 申请表单草稿（可直接复制提交）

> 注意：Amazon 官方规定 **Security Controls 自由文本回答必须少于 500 个英文字符（fewer than 500 characters）**【实证】。下方英文草稿已严格控制在 500 字符以内，可直接粘贴使用。

#### Step 1: Contact Information & Data Access

| Amazon 表单英文栏位名 | 中文说明 | 建议填写内容 |
| :--- | :--- | :--- |
| `Organization Name` | 公司全称 | 填写 Sage 运营主体英文全称【待确认】 |
| `Website URL` | 公开官网地址（须 HTTPS，含隐私政策与服务条款） | `https://...`（提交前确认公开可访问且无登录墙）【待确认】 |
| `Country` | 注册国家/地区 | 按运营主体注册地填写【待确认】 |
| `Primary Contact` | 主联系人姓名、邮箱、电话 | 填写真实负责人 + 团队监控邮箱（防止错过 5 天回复死线）【待确认】 |
| `Data Access` | 开发者类型 | 选择：**Public Developer: I build and offer publicly available applications that are used by other sellers** |
| `Roles` | 申请的角色列表（Phase 1 仅选 Non-PII） | 勾选：`Inventory and Order Tracking`、`Amazon Fulfillment`、`Selling Partner Insights`、`Brand Analytics`、`Product Listing` |

#### Step 2: Use Cases（应用用途说明）

- **Amazon 栏位名**：`Use Cases`
- **中文释义**：说明 Sage Customer Voice Workbench 为 Amazon 卖家提供多维度 VOC 分析，汇总非 PII 订单与退货原因、账号绩效与反馈、Brand Analytics 搜索词及 Customer Feedback 评论主题，辅助卖家优化产品质量与选品，绝不访问或存储买家个人身份信息。
- **可直接提交的英文草稿**：
  > Sage Customer Voice Workbench is a multi-tenant Voice of Customer (VOC) analytics SaaS for Amazon sellers. Our application ingests non-PII order summaries, FBA/FBM return reasons, seller feedback, performance metrics, Brand Analytics search reports, and Customer Feedback review topics to identify product defects, return drivers, and customer sentiment trends. We strictly operate without Restricted PII roles and never access buyer names, addresses, or tax invoicing data.

#### Step 3: Security Controls（安全控制问答草稿，每项均严格 < 500 字符）

1. **栏位：`Network Protection & Encryption`（网络保护与传输/静态加密）**
   - **英文草稿（约 395 字符）**：
     > All systems run in isolated cloud VPC private subnets protected by firewalls, security groups, WAF, and IDS/IPS. All external and cross-boundary data transfers enforce TLS 1.2+. SP-API credentials and seller data at rest are encrypted using AES-256 managed via AWS KMS with annual key rotation. Endpoints and servers run centrally managed anti-malware updated monthly with disablement blocked.
2. **栏位：`Access Control & Credential Management`（访问控制与凭证管理）**
   - **英文草稿（约 415 字符）**：
     > We enforce unique user identities (no shared accounts), RBAC least-privilege access, and mandatory MFA (TOTP/hardware key) for all users. Password policies require 12+ characters with mixed complexity, 10-password history, 1-to-365-day lifecycle, and lockout after 10 failed attempts. Access is reviewed quarterly and revoked within 24 hours of role change or termination. API keys rotate annually.
3. **栏位：`Data Retention, Deletion & Tenant Isolation`（数据留存、删除与租户隔离）**
   - **英文草稿（约 390 字符）**：
     > Each seller authenticates via individual OAuth tokens stored encrypted per tenant with strict tenant-ID isolation at application and database layers. We request zero Restricted PII roles. Non-PII analytical data is retained no longer than 18 months. Upon seller revocation, contract termination, or Amazon notice, all associated data and backups are permanently deleted within 30 days.
4. **栏位：`Incident Response & Logging`（安全事件响应与审计日志）**
   - **英文草稿（约 365 字符）**：
     > We maintain centralized, immutable security and access logs retained for at least 12 months and reviewed bi-weekly. We designate a dedicated Incident Management Point of Contact (IMPOC) and follow a documented Incident Response Plan requiring notification to security@amazon.com within 24 hours of detecting any security incident or suspected unauthorized data access.
5. **栏位：`Vulnerability Management & Vendor Compliance`（漏洞管理与人员/供应商合规）**
   - **英文草稿（约 345 字符）**：
     > We run automated monthly vulnerability scans across cloud infrastructure and applications, remediating critical vulnerabilities within 7 days and high-risk issues within 30 days. All Approved Users complete annual security awareness training. Subcontractors and cloud vendors undergo formal third-party risk assessments and DPA compliance checks.

---

### 2.5 Amazon Ads API 申请与接入清单（Partner 路径）

官方文档：`https://advertising.amazon.com/API/docs/en-us/guides/onboarding/overview`、`https://advertising.amazon.com/API/docs/en-us/guides/onboarding/apply-for-access`、`https://advertising.amazon.com/API/docs/en-us/guides/onboarding/assign-api-access`

#### Step 1：创建独立的 Login with Amazon（LwA）安全配置文件
- **关键规则【实证】**：
  1. Amazon Ads API **禁止复用 SP-API 的 LwA 凭证**，必须新建独立的 LwA Security Profile。
  2. 每家公司仅允许一个主 Client ID，且必须由 **Amazon Developer 账号创建者本人** 完成首次绑定。
- **操作步骤**：
  1. 登录 Amazon Developer Console -> **Login with Amazon** -> **Create a New Security Profile**。
  2. 填写 Profile Name（如 `Sage VOC Amazon Ads Connector`）、Description、Privacy Notice URL。
  3. 在 **Web Settings** 中配置 OAuth 回调地址（`Allowed Return URLs`，如 `https://app.sage.ai/api/v1/oauth/amazon-ads/callback`），妥善保存 `Client ID` 与 `Client Secret` 至 AWS KMS / Secrets Manager。

#### Step 2：通过 Amazon Ads Partner Network 提交 API 访问申请
- **适用身份**：Sage 为多租户 SaaS 工具提供商，必须选择 **Partner** 路径（而非 Direct Advertiser）。
- **操作步骤**：
  1. 注册并登录 **Amazon Ads Partner Network**：`https://advertising.amazon.com/partners/network`（建议使用团队公共管理邮箱）。
  2. 在控制台左侧菜单点击 **API Applications** -> 点击 **Request API Access**。
  3. 切换至 **Advertising API** 标签页 -> 点击右上角 **Request API access**。
  4. 填写申请表，并在表单底部关联 Step 1 创建的 LwA Security Profile，点击 **Submit for review**。
  5. **审批周期【实证】**：官方说明通常在 **1 个工作日内（up to 1 business day）** 完成审批。

- **Amazon Ads API 申请表核心栏位草稿**：
  - `Business Type`：`Partner`（Tool / Software Provider）
  - `Intended Use Case`（英文草稿）：
    > Sage Customer Voice Workbench provides multi-tenant Voice of Customer and search-intent analytics for Amazon advertisers. We use the Amazon Ads API (read-only reporting) to retrieve Sponsored Products, Sponsored Brands, and Sponsored Display campaign performance and Search Term Reports, correlating customer search intent with product reviews and return reasons to help advertisers optimize product messaging and ad relevance.
  - `Ad Products Used`：`Sponsored Products`、`Sponsored Brands`、`Sponsored Display`

#### Step 3：收到审批邮件后绑定 LwA 权限（高危踩坑预警）
- **高危警告【实证】**：点击审批邮件中的授权绑定链接前，**必须先退出浏览器中所有其他 Amazon 账号（包括个人购物账号），仅保留提交 Step 2 申请的那个 Amazon 账号处于登录状态**。若用错误账号点开链接，链接会立即作废，必须联系 Amazon API 支持团队人工重置。
- **操作步骤**：
  1. 使用正确账号点击邮件链接 -> 点击 **Continue** -> 选中 Step 1 创建的 LwA 应用 -> 点击 **Submit**。
  2. 截图保存确认页显示的 `Client ID` 与已授予的 `Scopes`：
     - `advertising::campaign_management`（注意是双冒号 `::`，覆盖 SP/SB/SD 广告管理与报表拉取，为日常业务主 Scope）。
     - `advertising::test:create_account`（用于创建沙盒测试账号）。

#### Step 4：多区域端点与 Search Term Reports 技术对接要点
- **区域端点【实证】**：
  - NA（北美）：`https://advertising-api.amazon.com`
  - EU（欧洲/英国）：`https://advertising-api-eu.amazon.com`
  - FE（远东/日本）：`https://advertising-api-fe.amazon.com`
- **OAuth 授权与 Profile 获取**：
  - 卖家点击「连接 Amazon Ads」-> 跳转 LwA 授权页（`scope=advertising::campaign_management`）-> 换取 `refresh_token`（单租户 KMS 加密存储）。
  - 调用 `GET /v2/profiles` 获取该卖家在不同站点（US/EU/UK/JP）的 `profileId`，后续所有报表请求在请求头携带 `Amazon-Advertising-API-Scope: {profileId}` 与 `Amazon-Advertising-API-ClientId: {clientId}`。
- **Search Term Reports 规格与演进计划【实证】**：
  - 当前 **Reporting API v3** 配置：
    - Sponsored Products：`reportTypeId = spSearchTerm`，单次最大日期跨度 **31 天**，历史留存 **65 天**，`timeUnit = DAILY` 或 `SUMMARY`，`groupBy = ["searchTerm"]`，格式 `GZIP_JSON`。
    - Sponsored Brands：`reportTypeId = sbSearchTerm`，单次最大日期跨度 **31 天**，历史留存 **60 天**，`groupBy = ["searchTerm"]`，格式 `GZIP_JSON`。
    - 注意：仅包含产生至少 1 次点击的搜索词；商品详情页无关联搜索词的广告位在报表中显示为 `*`。
  - **2027 年下线预警与迁移建议【建议】**：Amazon 官方已明确公告 **Reporting API v3 将于 2027 年 6 月 30 日下线**，推荐使用新版 **Amazon Ads Reporting v1 API**（支持跨广告产品、跨账户、多维度自定义组合）。建议工程侧在 VOC 数据采集层抽象 `AdsReportProvider` 接口：MVP 阶段先用 v3 快速上线，2026 Q4 至 2027 Q1 平滑切换至 Reporting v1。

---

## 第三部分：LL 可直接执行的提交前总检查表（Go-Live Checklist）

1. **官网合规检查（提交 SP-API 前必做）**：
   - [ ] 官网已启用 HTTPS 且无证书告警，无需登录即可浏览。
   - [ ] 官网已发布清晰的 Sage VOC 产品介绍、商业联系信息、`Privacy Policy` 与 `Terms of Service`。
2. **邮箱与 5 天 SLA 机制配置**：
   - [ ] 创建团队监控邮箱（如 `amazon-dev-ops@sage.ai`）并配置 Slack/短信转发，确保 Amazon 审核 Case 问询在 24 至 48 小时内回复（绝不超过 5 天）。
   - [ ] 指定 IMPOC（安全事件第一联系人）并确认 `security@sage.ai` 可用。
3. **SP-API 申请提交（Phase 1，Non-PII）**：
   - [ ] 登录 Solution Provider Portal，提交 Public Developer Profile。
   - [ ] 仅勾选 5 个 Non-PII 角色（`Inventory and Order Tracking`、`Amazon Fulfillment`、`Selling Partner Insights`、`Brand Analytics`、`Product Listing`），不勾选任何 Restricted 角色。
   - [ ] 复制 2.4 节中已校验字符数（< 500 字符）的英文草稿填入表单并提交。
4. **Amazon Ads API 申请提交（可与 SP-API 并行）**：
   - [ ] 新建独立 LwA Security Profile（不与 SP-API 共用）。
   - [ ] 注册 Amazon Ads Partner Network 并提交 Advertising API 申请。
   - [ ] 收到通过邮件后，先登出所有无关 Amazon 账号，再用申请主账号完成 LwA Scope（`advertising::campaign_management`）绑定并截图存档。
5. **D17 工程落地启动（P0）**：
   - [ ] 注册并配置 `inbound-us/eu/jp.voc.sage.ai` 的 AWS SES Inbound Receiving MX 记录与 Receipt Rule。
   - [ ] 开发并单元测试 `voc-d17-redactor` Lambda（SPF/DKIM 校验 + 邮箱哈希 + PII 正则/NER 脱敏 + Order ID 哈希外键 + S3 24h TTL）。
   - [ ] 上线卖家侧 5 分钟自助配置向导与一键连通性测试。
