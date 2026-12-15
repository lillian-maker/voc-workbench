# API Contract: VOC Labeling REST API v1

## 1. 通用规则

- Base path：/v1
- Content-Type：application/json；文件结果支持 text/csv 和 application/x-ndjson。
- 目标认证：OAuth2 bearer token 或 API key；API key 只出现在请求 header。Task 6 已实现本地 Bearer API-key 校验，服务端只保存带 pepper 的 HMAC-SHA256 digest；OAuth/OIDC 和外部 credential store 尚未实现。
- 资源创建操作必须支持 Idempotency-Key；cancel 按任务状态天然幂等。
- 所有资源查询按 tenant scope 授权。
- 所有响应通过 `X-Schema-Version`、`X-Request-ID` 和 `X-Service-Release` header 固定版本与追踪信息；资源 wrapper 在其 schema 定义包含 `schema_version` 时同步返回该字段。
- 错误不静默；错误码稳定，错误详情不得包含 provider key、原文、SQL 或服务器路径。

Task 6/11 route scope：dictionary endpoints=`dictionary:read`，input registration/completion=`input:create`，job create/cancel=`job:create`，job status=`job:read`，results=`result:download`，quality=`review:read`。scope 在资源查询前校验；tenant 只能来自认证后的 Principal，客户端 `X-Tenant-ID` 不参与授权。

### Health endpoints

- `GET /health/live`：只证明 API 进程能响应 HTTP，返回 `200 {"status":"ok"}`；不代表数据库、对象存储、queue、audit、release 或 provider 可用。
- `GET /health/ready`：只在显式注入的 runtime readiness probe 返回 `True` 时返回 `200 {"status":"ok"}`。未配置、返回 false 或 probe 异常均 fail closed 为 `503 {"status":"not_ready"}`，不回传 dependency 名称、地址或异常正文。
- 两个 health endpoint 均不要求 Bearer credential，只返回 aggregate state；响应仍包含 `X-Request-ID`、`X-Schema-Version` 和 `X-Service-Release`。

## 2. Dictionary endpoints

### GET /v1/dictionary-releases

返回租户可见的 release 摘要：

~~~json
{
  "schema_version": "1.0",
  "releases": [
    {
      "release_id": "external_service_v1_candidate",
      "manifest_sha256": "sha256:...",
      "status": "evaluation",
      "tag_count": 2329,
      "mapping_status": "approved_subset",
      "valid_from": "2026-07-13T00:00:00Z"
    }
  ]
}
~~~

### GET /v1/dictionary-releases/{release_id}

默认返回 public projection：

~~~text
tag_id
canonical_tag_id
display_name
short_definition
scope
locale
status
deprecated_to
~~~

keywords、negative blockers、dept_owner、KPI、storyline、prompt policy 等内部字段不在默认响应中。

## 3. Input registration

### POST /v1/input-registrations

用途：获取受控对象上传地址，不把大文件放进 job JSON。

请求：

~~~json
{
  "format": "csv",
  "filename": "reviews.csv",
  "content_length": 1048576,
  "sha256": "sha256:...",
  "retention_profile": "standard"
}
~~~

响应：

~~~json
{
  "input_id": "inp_01...",
  "upload_url": "short-lived-signed-url",
  "expires_at": "2026-07-13T14:00:00Z",
  "max_bytes": 104857600
}
~~~

同一 tenant、相同 `Idempotency-Key` 和相同 request fingerprint 必须复用同一 `input_id`；fingerprint 不同返回 `409 IDEMPOTENCY_CONFLICT`。`upload_url` 是短期 capability，不进入 durable registration；同值重放可以为同一 `input_id` 重新签发新的 URL 和 expiry，因此客户端不能依赖整段响应字节完全相同。

### POST /v1/input-registrations/{input_id}/complete

上传完成后由客户端请求服务端校验对象。请求不携带 hash、MIME 或大小；服务端必须从对象存储 `HEAD/stat` 读取实际 metadata，不能信任客户端重复提交的值。

~~~json
{
  "schema_version": "1.0",
  "input_id": "inp_01...",
  "status": "ready",
  "content_length": 1048576,
  "sha256": "sha256:..."
}
~~~

服务端必须验证上传后的实际 hash、MIME 和大小；行数在 worker 读取、解析后记录。对象不存在返回 `409 INPUT_NOT_READY`，hash 不匹配返回 `409 INPUT_HASH_MISMATCH`，大小或 MIME 不匹配返回 `409 INPUT_METADATA_MISMATCH`。

Task 11 的任务创建只接受已完成对象 metadata 校验的 input registration；尚未校验时返回 `409 INPUT_NOT_READY`，不得入队。

Task 5 的已实现 retention profile 为 `standard|short`；`restricted/private` 需要先在 retention 与 privacy policy 中定义可验证语义，不能只增加枚举名称。

## 4. Job creation

### POST /v1/label-jobs

请求：

~~~json
{
  "dictionary_release_id": "external_service_v1_candidate",
  "dictionary_manifest_sha256": "sha256:...",
  "input": {
    "input_id": "inp_01...",
    "format": "csv",
    "field_map": {
      "client_row_id": "review_id",
      "text": "review_text",
      "source_name": "source",
      "language": "lang",
      "rating": "rating"
    }
  },
  "options": {
    "profile": "evaluation",
    "include_evidence": "hash",
    "review_policy": "strict",
    "max_labels": 5
  }
}
~~~

响应：

~~~json
{
  "schema_version": "1.0",
  "job_id": "job_01...",
  "status": "accepted",
  "dictionary_release_id": "external_service_v1_candidate",
  "dictionary_manifest_sha256": "sha256:...",
  "policy_version": "candidate_context_v1",
  "progress": {
    "submitted_rows": 0,
    "processed_rows": 0,
    "completed_rows": 0,
    "needs_review_rows": 0,
    "failed_rows": 0
  },
  "created_at": "2026-07-13T13:00:00Z",
  "updated_at": "2026-07-13T13:00:00Z"
}
~~~

同一 tenant 下相同 idempotency_key 和 request fingerprint 必须返回同一 job；fingerprint 不同则返回 IDEMPOTENCY_CONFLICT。

`field_map` 的 canonical key 只允许 `client_row_id`、`text`、`source_name`、`source_type`、`actual_platform`、`language`、`rating`、`review_date`、`category`、`product_line`、`spu_id`、`source_record_id`，其中 `client_row_id` 和 `text` 必填。缺失必填项、出现内部/未知字段或空 source column 时，在任务入队前返回 `422 INPUT_SCHEMA_INVALID`。

## 5. Job status

### GET /v1/label-jobs/{job_id}

返回：

~~~json
{
  "job_id": "job_01...",
  "status": "quality_gate",
  "progress": {
    "submitted_rows": 200,
    "processed_rows": 200,
    "completed_rows": 180,
    "needs_review_rows": 20,
    "failed_rows": 0
  },
  "dictionary_release_id": "external_service_v1_candidate",
  "policy_version": "candidate_context_v1",
  "created_at": "2026-07-13T13:00:00Z",
  "updated_at": "2026-07-13T13:08:00Z"
}
~~~

## 6. Results

### GET /v1/label-jobs/{job_id}/results

查询参数：

~~~text
format=json|jsonl|csv
cursor=<opaque>
limit=1..1000
status=all|completed|needs_review|failed
~~~

`json` 返回带 `next_cursor` 的分页对象并作为默认格式；`jsonl` 和 `csv` 返回流式内容，下一页 cursor 放在 `X-Next-Cursor` 响应头。

单行结果：

~~~json
{
  "client_row_id": "customer-001",
  "service_row_id": "svc_...",
  "status": "needs_review",
  "labels": [
    {
      "tag_id": "L0-SVC-003",
      "canonical_tag_id": "L0-SVC-003",
      "display_name": "Customer service",
      "confidence": 0.94,
      "evidence": {
        "mode": "hash",
        "sha256": "sha256:...",
        "length": 28
      },
      "reason_code": "candidate_evidence_match"
    }
  ],
  "semantic_summary": {
    "language_code": "en",
    "sentiment": "negative",
    "issue_summary": "..."
  },
  "needs_manual_review": true,
  "quality_flags": ["scope_metadata_unresolved"]
}
~~~

不得返回 raw provider response、内部 DB PK、provider key、SQL 或原文日志。

## 7. Quality report

### GET /v1/label-jobs/{job_id}/quality

至少返回：

~~~text
schema_valid_rate
invalid_tag_count
orphan_tag_count
raw_coverage
accepted_coverage
manual_review_rate
provider_error_rate
evidence_validation_rate
estimated_cost_usd
actual_cost_usd
quality_gate_status
blocking_reasons
~~~

Task 7 口径：`raw_coverage` 是脱敏、结构化的 row result 在 Task 7 二次验收前存在至少一个 label 的行占比；`accepted_coverage` 是通过 pinned release、canonical mapping、confidence 和 evidence gate 后仍有 label 的行占比。该口径不保存或回放 raw provider response。`QualityReport` 是 API 与内部 result store 共用的 immutable contract；provider error、manual review、invalid/orphan 和 evidence failure 分开报告。

## 8. Cancel

### POST /v1/label-jobs/{job_id}/cancel

只允许取消 queued、labeling、quality_gate 状态。已完成结果保持 immutable；取消只停止未完成行，不删除审计记录。

## 9. Error contract

错误响应：

~~~json
{
  "error": {
    "code": "DICTIONARY_HASH_MISMATCH",
    "message": "dictionary release is not usable for this job",
    "retryable": false,
    "request_id": "req_01..."
  }
}
~~~

核心错误码：

| code | retryable | 说明 |
|---|---|---|
| AUTH_REQUIRED | false | 缺少认证 |
| TENANT_SCOPE_DENIED | false | 资源不属于当前租户 |
| INPUT_SCHEMA_INVALID | false | 字段映射或格式错误 |
| INPUT_HASH_MISMATCH | false | 文件 hash 不一致 |
| INPUT_METADATA_MISMATCH | false | 文件大小或 MIME 与 registration 不一致 |
| INPUT_LIMIT_EXCEEDED | false | 超出行数、字节或文本限制 |
| DICTIONARY_RELEASE_UNAVAILABLE | false | release 不可用 |
| DICTIONARY_RELEASE_ROLLED_BACK | false | release 已停止接收新 job |
| DICTIONARY_HASH_MISMATCH | false | hash 不一致 |
| IDEMPOTENCY_CONFLICT | false | 同 key 的请求指纹不同 |
| QUOTA_EXCEEDED | false | 租户配额不足 |
| BUDGET_EXCEEDED | false | job 预算耗尽 |
| PROVIDER_RETRY_EXHAUSTED | true | provider 重试耗尽 |
| RESULT_NOT_READY | true | 结果尚未生成 |
| INTERNAL_FAILURE | true | 服务内部错误 |

## 10. Webhook（后续）

Webhook 不是 v1 的必要依赖。开放后必须使用 tenant-specific signing secret、timestamp、event id、HMAC、重放窗口和重试退避；事件只包含 job status 和 result URL，不携带原文。
