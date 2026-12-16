import React, { useEffect, useRef, useState } from 'react';
import { FailureKind, postSsoExchange } from '../api/client';
import { DEFAULT_LOGIN_URL, goToLogin, saveSession } from '../api/session';
import { StateView } from '../components/StateView';

type Phase = { kind: 'working' } | { kind: 'forbidden' } | { kind: 'closed' } | { kind: 'failed'; failure?: FailureKind };

function takeTicket(): string {
  const query = window.location.hash.split('?')[1] ?? '';
  const ticket = new URLSearchParams(query).get('ticket') ?? '';
  // The ticket must not stay in the address bar, history or any later Referer.
  window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}#/sso`);
  return ticket;
}

export const SsoPage: React.FC = () => {
  const [phase, setPhase] = useState<Phase>({ kind: 'working' });
  const ticket = useRef('');
  const started = useRef(false);
  const loginUrl = useRef(DEFAULT_LOGIN_URL);

  const exchange = async () => {
    setPhase({ kind: 'working' });
    // A missing ticket is still sent: the server's 401 carries the configured Sage login address.
    const res = await postSsoExchange(ticket.current);
    if (res.data?.login_url) loginUrl.current = res.data.login_url;
    if (res.status === 200 && res.data?.token && res.data.expires_at) {
      saveSession({ token: res.data.token, expires_at: res.data.expires_at, role: res.data.role ?? '' });
      window.location.replace(`${window.location.pathname}${window.location.search}#/workbench`);
      return;
    }
    if (res.status === 401) {
      goToLogin(res.data?.login_url);
      return;
    }
    if (res.status === 403) setPhase({ kind: 'forbidden' });
    else if (res.status === 503) setPhase({ kind: 'closed' });
    else setPhase({ kind: 'failed', failure: res.kind });
  };

  useEffect(() => {
    // A ticket works once; the ref keeps StrictMode's second effect run from spending it again.
    if (started.current) return;
    started.current = true;
    ticket.current = takeTicket();
    void exchange();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const backToLogin = () => goToLogin(loginUrl.current);

  return (
    <div className="stack-lg" style={{ maxWidth: 560, margin: '64px auto' }}>
      <h1 className="page-title">登录客户声音工作台</h1>
      {phase.kind === 'working' && (
        <StateView kind="loading" variant="block" skeletonRows={2} loadingLabel="正在用 Sage 账号登录…" />
      )}
      {phase.kind === 'forbidden' && (
        <StateView
          kind="forbidden"
          title="这个 Sage 账号不能进入此工作台"
          message="账号已属于另一个工作区。请联系工作区管理员，或换一个账号登录。"
          actionLabel="返回 Sage 登录"
          onAction={backToLogin}
        />
      )}
      {phase.kind === 'closed' && (
        <StateView
          kind="error"
          title="登录服务暂未开放"
          message="工作台还没有开通 Sage 账号登录。请稍后再试。"
          actionLabel="返回 Sage 登录"
          onAction={backToLogin}
        />
      )}
      {phase.kind === 'failed' && (
        <StateView
          kind="error"
          title="登录没有完成"
          message={
            phase.failure === 'offline'
              ? '设备已离线。恢复网络后重试。'
              : phase.failure === 'timeout'
                ? '服务响应超过 20 秒。请重试。'
                : '服务暂时出错。请重试；如果仍然失败，请返回 Sage 重新进入。'
          }
          actionLabel="重试"
          onAction={() => void exchange()}
          secondaryLabel="返回 Sage 登录"
          onSecondary={backToLogin}
        />
      )}
    </div>
  );
};
