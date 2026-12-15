import React, { useEffect, useState } from 'react';
import { getActions, LiveAction } from '../api/client';

const TYPE_CN: Record<string, string> = {
  risk: '风险处理',
  improve: '产品改进',
  logistics: '物流问题',
  action: '经营动作',
};

type LoadState = 'loading' | 'ready' | 'offline' | 'error';

interface Props {
  limit?: number;
  compact?: boolean;
  refreshKey?: number;
}

function formatTime(value: string): string {
  return value ? value.replace('T', ' ').slice(0, 16) : '';
}

export const LiveActionList: React.FC<Props> = ({ limit, compact = false, refreshKey = 0 }) => {
  const [state, setState] = useState<LoadState>('loading');
  const [actions, setActions] = useState<LiveAction[]>([]);
  const [relapsed, setRelapsed] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setState('loading');
    getActions().then((res) => {
      if (cancelled) return;
      if (!res.live) {
        setState('offline');
        return;
      }
      if (!res.data) {
        setState('error');
        return;
      }
      setActions(res.data.actions ?? []);
      setRelapsed(res.data.relapsed_count ?? 0);
      setState('ready');
    });
    return () => {
      cancelled = true;
    };
  }, [refreshKey]);

  if (state === 'loading') {
    return (
      <div className="live-actions-state" role="status">
        正在读取交接记录…
      </div>
    );
  }
  if (state === 'offline') {
    return (
      <div className="live-actions-state" role="status">
        服务暂不可用，交接记录稍后自动显示。
      </div>
    );
  }
  if (state === 'error') {
    return (
      <div className="live-actions-state" role="alert">
        交接记录读取失败，请刷新页面重试。
      </div>
    );
  }
  if (actions.length === 0) {
    return (
      <div className="live-actions-state">
        还没有交给 Sage App 专家的动作。在发现卡片中点击“交给专家”后，这里会显示进度。
      </div>
    );
  }

  const shown = typeof limit === 'number' ? actions.slice(0, limit) : actions;

  return (
    <div className={`live-actions ${compact ? 'live-actions-compact' : ''}`}>
      {!compact && (
        <div className="live-actions-summary">
          共 {actions.length} 项 · 反弹重开 {relapsed} 项
        </div>
      )}
      <ul className="live-actions-list">
        {shown.map((a) => {
          const isRelapsed = Number(a.is_relapsed) === 1;
          return (
            <li key={a.action_id} className={`live-action ${isRelapsed ? 'live-action-relapsed' : ''}`}>
              <div className="row-between" style={{ gap: 8 }}>
                <div className="row" style={{ gap: 6 }}>
                  <span className={`badge ${a.severity === 'P0' ? 'badge-danger' : a.severity === 'P1' ? 'badge-warning' : 'badge-neutral'}`}>
                    {a.severity}
                  </span>
                  {isRelapsed ? (
                    <span className="badge badge-danger">反弹重开</span>
                  ) : (
                    <span className="badge badge-info">{a.status_cn}</span>
                  )}
                </div>
                <span className="live-action-time">{formatTime(a.created_at)}</span>
              </div>
              <div className="live-action-title">{a.title}</div>
              {!compact && (
                <div className="live-action-meta">
                  {TYPE_CN[a.item_type] ?? '经营动作'}
                  {a.sla_due_at ? ` · 期望完成：${formatTime(a.sla_due_at)}` : ''}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
};
