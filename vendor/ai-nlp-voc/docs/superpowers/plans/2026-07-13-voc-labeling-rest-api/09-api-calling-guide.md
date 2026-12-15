---
title: VOC Labeling REST API v1 客户调用手册
created: 2026-07-17
updated: 2026-07-29
status: public_concurrent_single_review_customer_active
doc_type: user_guide
module: voc-labeling-service
owner: codex
source: runtime-routes-and-contracts
production_confidence_floor: 0.5
last_public_canary_status: passed
---

# VOC Labeling REST API v1 客户调用手册

## 1. 当前可用状态

公网 base URL：

~~~text
BASE_URL=https://api.lute-tlz-dddd.top
API_TOKEN=<customer-bearer-credential>
~~~

当前客户 key 已可用于单条 review 自动打标任务。该 key 的边界是：

- `customer_key_usable_now=true`。
- `expires_at=null`，即永久可用，直到管理员明确撤销或停用。
- `permanent_until_revoked=true`，但 token 仍按生产密钥管理，不能写入日志、工单、代码或截图。
- 支持单条 review 任务：`POST /v1/review-label-jobs`。
- 不支持客户侧 batch/upload/cancel：`POST /v1/input-registrations`、`POST /v1/input-registrations/{input_id}/complete`、`POST /v1/label-jobs`、`POST /v1/label-jobs/{job_id}/cancel` 对当前客户 key 不开放。
- 额度：`max_active_jobs=8`、`max_total_jobs=null`。含义是最多接纳 8 个 active job 形成有界队列；不限累计任务数。单 job 应用预算边界为 USD `0.02`。
- 服务端运行 4 个 worker，每个实例 claim limit `1`，因此最多并行执行 4 个 job；worker 仍为 customer-only，tenant 固定在服务端身份中，客户端不要发送 `X-Tenant-ID`。
- 并发提交必须为每个逻辑任务使用不同的 `Idempotency-Key`；同一任务重试仍必须复用原 key。
- 生产候选标签接受门槛为 `confidence_floor=0.5`。这是服务端策略，客户端不需要、也不能通过请求参数覆盖。

`confidence_floor=0.5` 用于提高有效标签覆盖度，但不表示任意文本都必然返回可自动接受的标签。没有合法候选、provider 错误、证据不匹配或质量门未通过时，任务仍可能进入 `partial`、`blocked` 或人工复核。客户端必须继续执行第 2 节的完整验收判断。

当前客户 key 持有的业务 scopes：

| Scope | 用途 |
|---|---|
| `review:create` | 创建单条 review 打标任务 |
| `dictionary:read` | 读取字典 release |
| `job:read` | 查询 job 状态 |
| `result:download` | 下载打标结果 |
| `review:read` | 读取质量报告 |

如果本机已经收到 token 文件，可这样加载。不要把命令输出复制给别人：

~~~bash
export BASE_URL="https://api.lute-tlz-dddd.top"
export API_TOKEN="$(tr -d '\r\n' < /Users/REDACTED/.config/voc-labeling/credentials/voc-customer-20260716-001.token)"
~~~

## 2. 调用总流程

推荐按这个顺序调用：

1. 健康检查：`GET /health/live`、`GET /health/ready`。
2. 可选：读取当前字典 release：`GET /v1/dictionary-releases`。
3. 提交单条评论：`POST /v1/review-label-jobs`。
4. 轮询任务：`GET /v1/label-jobs/{job_id}`。
5. 拉取结果：`GET /v1/label-jobs/{job_id}/results?format=json&status=all&limit=100`。
6. 拉取质量报告：`GET /v1/label-jobs/{job_id}/quality`。

只有同时满足以下条件，调用方才应自动接受标签：

- job `status=completed`；
- 唯一 row `status=completed`；
- row `needs_manual_review=false`；
- quality `quality_gate_status=passed`。

否则进入人工复核或失败处理，不要把 HTTP `2xx` 直接等同于“标签可用”。
如果 job 终态是 `partial` 或 `blocked`，仍应继续调用 results 和 quality 接口读取
`quality_flags` 与 `blocking_reasons`，不要在轮询阶段直接退出；这些字段才说明是
`no_candidates`、provider 输出不合格、证据不匹配，还是质量门禁要求人工复核。

### 2026-07-17 生产验收样例

以下两条使用当前客户 key 经公网 API 和真实 worker/provider 链路验证，均满足自动接受条件：

| 输入 | 终态 | 自动接受标签 | `accepted_coverage` | 质量门 |
|---|---|---|---:|---|
| `物流很快，但包装破损` | `completed` | `L0-GEN-089` Damaged Appearance（0.90）；`L0-GEN-108` Fast Logistics（0.90） | `1.0` | `passed` |
| `The support agent resolved my issue quickly.` | `completed` | `L0-GEN-106` Fast Customer Service（0.95）；`L0-SVC-010` Customer Service Experience（0.85） | `1.0` | `passed` |

两条样例的 `needs_manual_review=false`、`manual_review_rate=0.0`、`provider_error_rate=0.0`。这些结果证明上述输入在该次生产验收中通过，不构成对所有未来输入或外部依赖可用性的无条件保证。

## 3. 认证与通用错误输出

所有 `/v1/...` 业务接口都使用 Bearer token：

~~~http
Authorization: Bearer <customer-bearer-credential>
~~~

错误响应统一格式：

~~~json
{
  "error": {
    "code": "IDEMPOTENCY_CONFLICT",
    "message": "idempotency key conflicts with an earlier request",
    "retryable": false,
    "request_id": "req_..."
  }
}
~~~

常见 HTTP 状态：

| HTTP | 含义 | 客户端处理 |
|---:|---|---|
| `200` | 查询成功 | 读取响应体 |
| `202` | job 已接受 | 继续轮询 job，不代表打标已完成 |
| `400` | cursor 等请求参数无效 | 修正请求 |
| `401` | token 缺失或无效 | 检查 `Authorization` |
| `403` | key 没有该接口 scope | 不要换接口绕过，联系管理员 |
| `409` | 幂等冲突、结果未就绪或状态冲突 | 按 `error.code` 处理 |
| `413` | 输入超过上限 | 缩短 review |
| `422` | body 或 header 不符合契约 | 修正输入 |
| `429` | active job 忙或限额触发 | 复用原 `Idempotency-Key` 退避重试 |
| `503` | 服务依赖未就绪 | 退避重试或联系管理员 |

同 tenant 的并发提交会在服务端有界等待 admission window，通常无需客户端串行化。
等待超过 5 秒时返回 `429 SUBMISSION_BUSY`；可以重试，但必须复用同一个
`Idempotency-Key`。

## 4. 健康检查

这两个接口不需要 token：

~~~bash
curl --fail-with-body --silent --show-error "$BASE_URL/health/live"
curl --fail-with-body --silent --show-error "$BASE_URL/health/ready"
~~~

输出示例：

~~~json
{
  "status": "ok"
}
~~~

`live=200` 只说明 API 进程在线；`ready=200` 才说明服务依赖就绪。`ready=503` 时不要提交新任务。

## 5. 可选：读取字典 release

请求：

~~~bash
curl --fail-with-body --silent --show-error \
  -H "Authorization: Bearer $API_TOKEN" \
  "$BASE_URL/v1/dictionary-releases"
~~~

输出字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | string | API schema 版本 |
| `releases` | array | 当前 tenant 可见的字典 release 列表 |
| `releases[].release_id` | string | release ID |
| `releases[].manifest_sha256` | string | 字典 manifest SHA-256 |
| `releases[].status` | string | `evaluation`、`approved`、`active` 等 |
| `releases[].tag_count` | number | 标签数量 |
| `releases[].mapping_status` | string | 映射状态 |

示例响应：

~~~json
{
  "schema_version": "v1",
  "releases": [
    {
      "release_id": "release_...",
      "manifest_sha256": "0123456789abcdef...",
      "schema_version": "v1",
      "status": "evaluation",
      "tag_count": 123,
      "mapping_status": "ready"
    }
  ]
}
~~~

单条 review 接口会由服务端选择唯一可执行的字典 release；客户通常不需要把 release ID 传回去。

## 6. 提交单条 review 自动打标任务

接口：

~~~http
POST /v1/review-label-jobs
~~~

请求 headers：

| Header | 必填 | 说明 |
|---|---|---|
| `Authorization` | 是 | `Bearer $API_TOKEN` |
| `Content-Type` | 是 | `application/json` |
| `Idempotency-Key` | 是 | Header 本身长度必须为 `8..200` 字符；不要包含首尾空白 |

请求 body：

| 字段 | 类型 | 必填 | 约束 | 说明 |
|---|---|---|---|---|
| `review_content` | string | 是 | 去除首尾空白后 `1..100000` 字符 | 客户评论原文 |

body 严格只允许 `review_content` 一个字段；额外字段、空字符串、`null`、非字符串会返回 `422 INPUT_SCHEMA_INVALID`。

幂等规则：

- 同一条业务评论及其网络重试必须复用同一个 `Idempotency-Key`。
- 相同 key + 相同 body 会复用同一个 job。
- 相同 key + 不同 body 返回 `409 IDEMPOTENCY_CONFLICT`。
- 每条新的评论必须生成新的 key。

提交示例：

~~~bash
export IDEMPOTENCY_KEY="review-$(date -u +%Y%m%dT%H%M%SZ)-$(uuidgen)"

JOB="$(
  jq -n \
    --arg review_content "The support agent resolved my issue quickly." \
    '{review_content: $review_content}' |
  curl --fail-with-body --silent --show-error \
    -X POST \
    -H "Authorization: Bearer $API_TOKEN" \
    -H "Content-Type: application/json" \
    -H "Idempotency-Key: $IDEMPOTENCY_KEY" \
    --data-binary @- \
    "$BASE_URL/v1/review-label-jobs"
)"

JOB_ID="$(jq -r '.job_id' <<<"$JOB")"
echo "$JOB_ID"
~~~

成功输出 `202 Accepted`，响应体为 `LabelJobResponse`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | string | API schema 版本 |
| `job_id` | string | 异步任务 ID，后续查询都使用它 |
| `status` | string | 当前任务状态 |
| `dictionary_release_id` | string | 服务端选定的字典 release |
| `dictionary_manifest_sha256` | string | 字典 manifest SHA-256 |
| `policy_version` | string | 质量/策略版本 |
| `progress.submitted_rows` | number | 提交行数；单条 review 通常为 1 |
| `progress.processed_rows` | number | 已处理行数 |
| `progress.completed_rows` | number | 已完成行数 |
| `progress.needs_review_rows` | number | 需人工复核行数 |
| `progress.failed_rows` | number | 失败行数 |
| `created_at` | string | 创建时间 |
| `updated_at` | string | 更新时间 |

示例响应：

~~~json
{
  "schema_version": "v1",
  "job_id": "job_...",
  "status": "queued",
  "dictionary_release_id": "release_...",
  "dictionary_manifest_sha256": "0123456789abcdef...",
  "policy_version": "evaluation-strict-v1",
  "progress": {
    "submitted_rows": 1,
    "processed_rows": 0,
    "completed_rows": 0,
    "needs_review_rows": 0,
    "failed_rows": 0
  },
  "created_at": "2026-07-17T00:00:00Z",
  "updated_at": "2026-07-17T00:00:00Z"
}
~~~

响应不会回显 `review_content`。

## 7. 轮询任务状态

请求：

~~~bash
curl --fail-with-body --silent --show-error \
  -H "Authorization: Bearer $API_TOKEN" \
  "$BASE_URL/v1/label-jobs/$JOB_ID"
~~~

输出仍是 `LabelJobResponse`。

状态值：

| 状态 | 类型 | 说明 |
|---|---|---|
| `accepted` | active | 已接受 |
| `validating` | active | 校验中 |
| `queued` | active | 排队中 |
| `labeling` | active | provider 打标中 |
| `normalizing` | active | 结果归一化中 |
| `quality_gate` | active | 质量门禁中 |
| `completed` | terminal | 成功完成 |
| `partial` | terminal | 部分完成，不能自动全量接受 |
| `blocked` | terminal | 被质量或输入问题阻断 |
| `failed` | terminal | 任务失败 |
| `expired` | terminal | 任务过期 |
| `cancelled` | terminal | 已取消 |

建议使用指数退避轮询，例如 1s、2s、4s、8s、15s、30s，并设置调用方总超时时间。
到达 `partial` 或 `blocked` 后不要停止诊断，应继续读取 `/results` 和 `/quality`。

## 8. 获取打标结果

请求：

~~~bash
curl --fail-with-body --silent --show-error \
  -H "Authorization: Bearer $API_TOKEN" \
  "$BASE_URL/v1/label-jobs/$JOB_ID/results?format=json&status=all&limit=100"
~~~

query 参数：

| 参数 | 可选值 | 默认 | 说明 |
|---|---|---|---|
| `format` | `json`、`jsonl`、`csv` | `json` | 输出格式 |
| `status` | `all`、`completed`、`needs_review`、`failed` | `all` | 结果过滤 |
| `limit` | `1..1000` | `100` | 单页数量 |
| `cursor` | string | 空 | 下一页 cursor |

JSON 输出字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | string | API schema 版本 |
| `job_id` | string | job ID |
| `next_cursor` | string/null | 下一页 cursor；单条 review 通常为 `null` |
| `results` | array | 行级结果 |
| `results[].client_row_id` | string | 客户侧行 ID；单条 review 固定为 `review-1` |
| `results[].service_row_id` | string | 服务端行 ID |
| `results[].status` | string | `completed`、`needs_review`、`blocked`、`failed` |
| `results[].labels` | array | 标签列表，最多 5 个 |
| `results[].labels[].tag_id` | string | 标签 ID |
| `results[].labels[].canonical_tag_id` | string/null | canonical 标签 ID |
| `results[].labels[].display_name` | string/null | 标签展示名 |
| `results[].labels[].confidence` | number | `0..1` 置信度 |
| `results[].labels[].evidence` | object/null | 证据引用；默认 hash 模式，不回显原文 |
| `results[].labels[].reason_code` | string/null | 原因码 |
| `results[].semantic_summary` | object | 单条 review 接口固定返回 `{}` |
| `results[].needs_manual_review` | boolean | 是否需要人工复核 |
| `results[].quality_flags` | array | 质量标记 |

示例响应：

~~~json
{
  "schema_version": "v1",
  "job_id": "job_...",
  "next_cursor": null,
  "results": [
    {
      "client_row_id": "review-1",
      "service_row_id": "row_...",
      "status": "completed",
      "labels": [
        {
          "tag_id": "L0-GEN-106",
          "canonical_tag_id": "L0-GEN-106",
          "display_name": "Fast Customer Service",
          "confidence": 0.95,
          "evidence": {
            "mode": "hash",
            "sha256": "0123456789abcdef..."
          },
          "reason_code": "candidate_evidence_match"
        },
        {
          "tag_id": "L0-SVC-010",
          "canonical_tag_id": "L0-SVC-010",
          "display_name": "Customer Service Experience",
          "confidence": 0.85,
          "evidence": {
            "mode": "hash",
            "sha256": "fedcba9876543210..."
          },
          "reason_code": "candidate_evidence_match"
        }
      ],
      "semantic_summary": {},
      "needs_manual_review": false,
      "quality_flags": []
    }
  ]
}
~~~

如果结果还没准备好，会返回 `409 RESULT_NOT_READY` 且 `retryable=true`。此时继续退避轮询，不要当成空结果。

## 9. 获取质量报告

请求：

~~~bash
curl --fail-with-body --silent --show-error \
  -H "Authorization: Bearer $API_TOKEN" \
  "$BASE_URL/v1/label-jobs/$JOB_ID/quality"
~~~

输出字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `job_id` | string | job ID |
| `quality_gate_status` | string | `passed`、`needs_review`、`blocked`、`failed` |
| `schema_valid_rate` | number | provider 输出 schema 合法率 |
| `invalid_tag_count` | number | 不在字典内的标签数量 |
| `orphan_tag_count` | number | canonical 映射异常标签数量 |
| `raw_coverage` | number | 原始标签覆盖率 |
| `accepted_coverage` | number | 通过质量门禁的标签覆盖率 |
| `manual_review_rate` | number | 需人工复核比例 |
| `provider_error_rate` | number | provider 错误比例 |
| `evidence_validation_rate` | number | 证据校验通过率 |
| `estimated_cost_usd` | number | 预估成本 |
| `actual_cost_usd` | number | 实际记录成本 |
| `blocking_reasons` | array | 阻断原因 |

示例响应：

~~~json
{
  "job_id": "job_...",
  "quality_gate_status": "passed",
  "schema_valid_rate": 1.0,
  "invalid_tag_count": 0,
  "orphan_tag_count": 0,
  "raw_coverage": 1.0,
  "accepted_coverage": 1.0,
  "manual_review_rate": 0.0,
  "provider_error_rate": 0.0,
  "evidence_validation_rate": 1.0,
  "estimated_cost_usd": 0.0,
  "actual_cost_usd": 0.0,
  "blocking_reasons": []
}
~~~

如果质量报告还没准备好，会返回 `409 QUALITY_NOT_READY` 且 `retryable=true`。

## 10. 最小 Python 示例

~~~python
from __future__ import annotations

import os
import time
import uuid

import requests

base_url = os.environ["BASE_URL"]
token = os.environ["API_TOKEN"]
headers = {"Authorization": f"Bearer {token}"}
idempotency_key = f"review-{uuid.uuid4()}"

created = requests.post(
    f"{base_url}/v1/review-label-jobs",
    headers={
        **headers,
        "Content-Type": "application/json",
        "Idempotency-Key": idempotency_key,
    },
    json={"review_content": "The support agent resolved my issue quickly."},
    timeout=30,
)
created.raise_for_status()
job_id = created.json()["job_id"]

terminal = None
for delay in (1, 2, 4, 8, 15, 30):
    response = requests.get(
        f"{base_url}/v1/label-jobs/{job_id}",
        headers=headers,
        timeout=30,
    )
    response.raise_for_status()
    job = response.json()
    if job["status"] in {"completed", "partial", "blocked", "failed", "expired", "cancelled"}:
        terminal = job
        break
    time.sleep(delay)

if terminal is None:
    raise TimeoutError(f"job {job_id} did not finish before client deadline")
if terminal["status"] not in {"completed", "partial", "blocked"}:
    raise RuntimeError(f"job {job_id} ended with {terminal['status']}")

def get_when_ready(path: str, code: str) -> dict:
    for delay in (1, 2, 4, 8, 15, 30):
        response = requests.get(f"{base_url}{path}", headers=headers, timeout=30)
        if response.status_code == 409:
            error = response.json().get("error", {})
            if error.get("code") == code and error.get("retryable") is True:
                time.sleep(delay)
                continue
        response.raise_for_status()
        return response.json()
    raise TimeoutError(f"{path} did not become ready")

result_page = get_when_ready(
    f"/v1/label-jobs/{job_id}/results?format=json&status=all&limit=100",
    "RESULT_NOT_READY",
)
quality = get_when_ready(
    f"/v1/label-jobs/{job_id}/quality",
    "QUALITY_NOT_READY",
)

rows = result_page["results"]
if len(rows) != 1:
    raise RuntimeError(f"job {job_id} returned unexpected row count")

row = rows[0]
if (
    terminal["status"] != "completed"
    or row["status"] != "completed"
    or row["needs_manual_review"]
    or quality["quality_gate_status"] != "passed"
):
    raise RuntimeError(f"job {job_id} requires manual review or failed quality gate")

print(row["labels"])
~~~

生产集成时，`Idempotency-Key` 应由业务系统持久化，不能只在进程内临时生成；网络超时后也必须复用原 key 重试。

## 11. 当前不开放的接口

当前客户 key 是单条 review 自动打标 key，不是批量导入 key。

| 接口 | 当前客户 key 状态 | 原因 |
|---|---|---|
| `POST /v1/input-registrations` | 不开放 | 缺少 `input:create` |
| `POST /v1/input-registrations/{input_id}/complete` | 不开放 | 缺少 batch upload 流程授权 |
| `POST /v1/label-jobs` | 不开放 | 缺少 `job:create`；避免客户绕过单条 review 合同 |
| `POST /v1/label-jobs/{job_id}/cancel` | 不开放 | 当前客户 key 不持有 cancel 所需 scope |

如后续需要批量文件打标，应单独申请 batch/upload credential 和对应发布验收，不要复用当前 key。
