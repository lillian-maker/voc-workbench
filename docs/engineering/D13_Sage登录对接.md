# D13 Sage 账号登录对接约定

状态：工作台侧已完成（后端 `backend/core/sso.py`、`/api/v1/auth/*`、单测 `backend/tests/test_sso.py`；前端 `frontend/src/pages/SsoPage.tsx`、`frontend/src/api/session.ts`）。Sage-2.0 侧待落地：该仓当前分支有他人未提交改动，落地时按本约定新增一个接口即可，不改现有登录流程。

## 流程

1. 用户在 Sage 官网或 App 已登录，点击“客户声音工作台”入口。
2. Sage 后端为当前用户签发一次性启动票据（有效期不超过 120 秒），把浏览器带到 `https://<工作台域名>/#/sso?ticket=<票据>`。
3. 工作台前端用 `POST /api/v1/auth/exchange {"ticket": "..."}` 换取工作台会话令牌，随后清除地址栏中的票据。
4. 会话 12 小时有效；`POST /api/v1/auth/logout` 立即作废。令牌只存哈希。
5. 任何 401 都回到 Sage 登录页（`SAGE_LOGIN_URL`，默认 `/login?next=customer-voice`）。

## 工作台前端行为

| 场景 | 行为 |
|---|---|
| 打开 `#/sso?ticket=…` | 先把票据从地址栏和历史记录中去掉，再换票；只发一次换票请求 |
| 换票成功 | 会话存入当前标签页（`sessionStorage`，关闭标签页即失效），跳到 `#/workbench` |
| 票据无效、过期、已用或缺失（401） | 回到 Sage 登录页；地址取服务端返回的 `login_url` |
| 账号已属于另一个工作区（403） | 显示“这个 Sage 账号不能进入此工作台”，可返回 Sage 登录 |
| 登录服务未开通（503） | 显示“登录服务暂未开放” |
| 网络错误、超时、5xx | 显示“登录没有完成”，可重试或返回 Sage 登录 |
| 已登录后任何接口 401（会话过期或已登出） | 清除会话，回到 Sage 登录页 |

所有 401 响应都带 `login_url`（取 `SAGE_LOGIN_URL`，未配置时为默认值）。本地开发（`npm run dev`）在没有会话时使用开发令牌，此时 401 保留页内“未授权”状态以便测试；生产构建不包含开发令牌。

## 票据格式

`base64url(JSON 声明) + "." + base64url(HMAC-SHA256(共享密钥, 第一段))`，无填充。

| 声明 | 说明 |
|---|---|
| `iss` | 固定 `sage` |
| `aud` | 固定 `customer-voice-workbench` |
| `iat` / `exp` | 秒级时间戳；`exp - iat ≤ 120` |
| `sub` | 用户的不可逆公开标识（6–64 位字母数字、`_`、`-`），不得是邮箱或手机号 |
| `acct` | `BillingAccount.id` 去掉连字符后的值（同上字符集） |
| `role` | `owner` / `billing_admin` / `member` / `guest` |
| `jti` | 随机一次性编号，工作台拒绝重放 |
| `acct_name` | 可选，账号显示名 |

角色映射【建议】：`owner` → 管理员；`billing_admin`、`member` → 运营者；`guest` → 访客（对应 PRD 3.2 三角色）。同一 `sub` 只能属于一个账号，跨账号复用返回 403。

## 配置

- 两端共享 `SAGE_WORKBENCH_SSO_SECRET`（至少 32 字节，放密钥管理服务，不进仓库）。未配置时工作台换票接口返回 503。
- 生产环境设 `VOC_ENV=production`，关闭本地开发令牌。

## Sage-2.0 参考实现（Django）

```python
import base64, hashlib, hmac, json, secrets, time
from django.conf import settings
from django.http import JsonResponse

def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b'=').decode()

def workbench_launch(request):
    ctx = current_account_context(request)          # 现有登录态与账号上下文
    membership = ctx.membership
    now = int(time.time())
    claims = {'iss': 'sage', 'aud': 'customer-voice-workbench', 'iat': now, 'exp': now + 60,
              'sub': membership.user.public_id, 'acct': ctx.account.pk.hex, 'role': membership.role,
              'jti': secrets.token_hex(16), 'acct_name': ctx.account.name}
    body = _b64(json.dumps(claims, separators=(',', ':'), sort_keys=True).encode())
    sig = _b64(hmac.new(settings.SAGE_WORKBENCH_SSO_SECRET.encode(), body.encode(), hashlib.sha256).digest())
    return JsonResponse({'url': f'{settings.WORKBENCH_URL}/#/sso?ticket={body}.{sig}'})
```

该接口须要求已登录（沿用现有会话校验），并写一条审计事件。
