import React from 'react';
import { getActions } from '../api/client';
import { useResource } from '../api/useResource';
import { formatLocalDateTime } from '../data/format';
import { FailureState, StateView } from './StateView';

const TYPE_CN: Record<string, string> = {
  risk: '风险处理',
  improve: '产品改进',
  logistics: '物流问题',
  action: '经营动作',
};

interface Props {
  limit?: number;
  compact?: boolean;
  refreshKey?: number;
  emptyActionLabel: string;
  onEmptyAction: () => void;
}

function formatTime(value: string): string {
  return value ? formatLocalDateTime(value) : '';
}

export const LiveActionList: React.FC<Props> = ({
  limit,
  compact = false,
  refreshKey = 0,
  emptyActionLabel,
  onEmptyAction,
}) => {
  const [resource, reload] = useResource(getActions, [refreshKey]);

  if (resource.state === 'loading') {
    return <StateView kind="loading" variant="inline" loadingLabel="正在读取交接记录…" />;
  }
  if (resource.state === 'failed') {
    return <FailureState kind={resource.kind} what="交接记录" onRetry={reload} variant="inline" />;
  }
  const actions = resource.data.actions ?? [];
  const relapsed = resource.data.relapsed_count ?? 0;
  if (actions.length === 0) {
    return (
      <StateView
        kind="empty"
        variant="inline"
        title="还没有交给 Sage App 专家的动作"
        message="在发现卡片中点击“交给专家”后，这里会显示进度。"
        actionLabel={emptyActionLabel}
        onAction={onEmptyAction}
      />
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
