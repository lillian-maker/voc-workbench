import React, { useEffect, useId, useState } from 'react';
import { DataFreshness, FailureKind } from '../api/client';
import { announce } from '../a11y/announce';
import { useNavigate } from '../a11y/navigate';

export type ViewStateKind =
  | 'loading'
  | 'empty'
  | 'error'
  | 'not_connected'
  | 'unauthorized'
  | 'insufficient'
  | 'computing'
  | 'stale'
  | 'forbidden'
  | 'rate_limited';

type Tone = 'neutral' | 'info' | 'warning' | 'danger';

interface StateMeta {
  tag: string;
  icon: string;
  tone: Tone;
  title: string;
  message: string;
  actionLabel?: string;
}

export const DAILY_QUERY_LIMIT = 100;

export const rateLimitMessage = (limit: number = DAILY_QUERY_LIMIT) =>
  `今日查询已达 ${limit} 次，明天恢复；生成报告不受影响。`;

/** Shared seller-facing copy for the ten interface states. Every state carries a text tag, never colour alone. */
export const STATE_META: Record<ViewStateKind, StateMeta> = {
  loading: { tag: '加载中', icon: '…', tone: 'neutral', title: '正在读取', message: '' },
  empty: { tag: '暂无数据', icon: '○', tone: 'neutral', title: '这里还没有内容', message: '' },
  error: {
    tag: '读取失败',
    icon: '✕',
    tone: 'danger',
    title: '读取失败',
    message: '数据没有读取成功，这不代表没有数据。请重试。',
    actionLabel: '重试',
  },
  not_connected: {
    tag: '未接入',
    icon: '⊘',
    tone: 'neutral',
    title: '未接入订单数据',
    message: '接入相关数据源后才能计算；未接入时不显示数值。',
    actionLabel: '去连接',
  },
  unauthorized: {
    tag: '未授权',
    icon: '⊙',
    tone: 'warning',
    title: '需要重新授权',
    message: '登录状态或店铺授权已过期，重新授权后即可查看。',
    actionLabel: '去授权',
  },
  insufficient: {
    tag: '样本不足',
    icon: '◔',
    tone: 'danger',
    title: '样本不足，暂不计算占比',
    message: '样本太少时比例不稳定，这里只降级显示条数，可直接查看原话判断。',
    actionLabel: '查看原话',
  },
  computing: { tag: '计算中', icon: '◴', tone: 'info', title: '正在计算', message: '' },
  stale: {
    tag: '数据过期',
    icon: '↻',
    tone: 'warning',
    title: '数据已超过 48 小时未更新',
    message: '',
    actionLabel: '立即更新（不扣费）',
  },
  forbidden: {
    tag: '无权限',
    icon: '⊗',
    tone: 'warning',
    title: '暂无查看权限',
    message: '你的角色看不到此内容，可向工作区管理员申请开通。',
    actionLabel: '向管理员申请',
  },
  rate_limited: {
    tag: '已达今日上限',
    icon: '‖',
    tone: 'warning',
    title: '已达今日上限',
    message: rateLimitMessage(),
    actionLabel: '生成报告',
  },
};

export interface StateViewProps {
  kind: ViewStateKind;
  /** Overrides the state's text tag, e.g. 已离线 / 已超时 for a read failure. */
  tag?: string;
  title?: string;
  message?: React.ReactNode;
  actionLabel?: string;
  actionDisabled?: boolean;
  onAction?: () => void;
  secondaryLabel?: string;
  onSecondary?: () => void;
  progress?: { done: number; total: number; unit?: string };
  /** block: card inside a section; bar: full-width strip at the top of a page or section; inline: compact row. */
  variant?: 'block' | 'bar' | 'inline';
  skeletonRows?: number;
  loadingLabel?: string;
  /** Request text copied for the 无权限 state, e.g. which page the seller is asking for. */
  requestSubject?: string;
  /** Whether mounting this view should announce into the global live region. */
  announceOnMount?: boolean;
  className?: string;
}

const SLOW_LOADING_MS = 3000;

const Skeleton: React.FC<{ rows: number }> = ({ rows }) => (
  <div className="skeleton" aria-hidden="true">
    {Array.from({ length: rows }, (_, i) => (
      <div key={i} className="skeleton-line" style={{ width: `${92 - ((i * 17) % 40)}%` }} />
    ))}
  </div>
);

export const StateView: React.FC<StateViewProps> = ({
  kind,
  tag,
  title,
  message,
  actionLabel,
  actionDisabled = false,
  onAction,
  secondaryLabel,
  onSecondary,
  progress,
  variant = 'block',
  skeletonRows = 3,
  loadingLabel,
  requestSubject,
  announceOnMount = true,
  className = '',
}) => {
  const meta = STATE_META[kind];
  const navigate = useNavigate();
  const [slow, setSlow] = useState(false);
  const [requestCopied, setRequestCopied] = useState(false);
  const titleId = useId();
  const resolvedTitle = title ?? meta.title;
  const resolvedTag = tag ?? meta.tag;

  useEffect(() => {
    if (kind !== 'loading') return undefined;
    setSlow(false);
    const t = window.setTimeout(() => {
      setSlow(true);
      announce('正在计算，请稍候');
    }, SLOW_LOADING_MS);
    return () => window.clearTimeout(t);
  }, [kind]);

  useEffect(() => {
    if (kind === 'loading' || !announceOnMount) return;
    // Inline empty/stale sub-card notices are already visible inside their cards and
    // should not echo duplicate raw text into the global live region.
    if (variant === 'inline' && (kind === 'empty' || kind === 'stale')) return;
    const urgent = kind === 'error' || kind === 'unauthorized' || kind === 'forbidden' || kind === 'rate_limited';
    const progressText = progress ? `，已处理 ${progress.done} / ${progress.total}${progress.unit ?? ''}` : '';
    announce(`${resolvedTag}：${resolvedTitle}${progressText}`, urgent ? 'assertive' : 'polite');
    // Announce on state entry and progress steps only, not on every re-render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [kind, variant, resolvedTag, resolvedTitle, progress?.done, progress?.total, announceOnMount]);

  const defaultAction = (): (() => void) | undefined => {
    switch (kind) {
      case 'not_connected':
      case 'unauthorized':
        return () => navigate('/connectors');
      case 'rate_limited':
        return () => navigate('/workbench/new');
      case 'forbidden':
        return () => {
          const subject = requestSubject ?? resolvedTitle;
          const text = `申请开通查看权限：${subject}（页面：${window.location.hash || '#/workbench'}）`;
          void navigator.clipboard?.writeText(text).catch(() => undefined);
          setRequestCopied(true);
          announce('申请说明已复制，发给工作区管理员即可开通');
        };
      case 'error':
        return () => window.location.reload();
      default:
        return undefined;
    }
  };

  const action = onAction ?? defaultAction();
  const label = actionLabel ?? meta.actionLabel ?? (kind === 'error' && !onAction ? '刷新页面' : undefined);

  if (kind === 'loading') {
    return (
      <div
        className={`state-view state-view--${variant} state-view--loading ${className}`}
        aria-busy="true"
        data-state="loading"
      >
        <span className="sr-only">{loadingLabel ?? '正在读取…'}</span>
        <Skeleton rows={variant === 'inline' ? 1 : skeletonRows} />
        {slow && (
          <div className="state-view-slow" data-testid="state-slow">
            <span className="state-tag state-tag--info">
              <span aria-hidden="true">◴</span> 计算中
            </span>
            正在计算，请稍候…
          </div>
        )}
      </div>
    );
  }

  const pct = progress && progress.total > 0 ? Math.round((progress.done / progress.total) * 100) : 0;

  return (
    <div
      className={`state-view state-view--${variant} state-view--${meta.tone} ${className}`}
      data-state={kind}
      aria-labelledby={titleId}
      role="group"
    >
      <div className="state-view-head">
        <span className={`state-tag state-tag--${meta.tone}`}>
          <span aria-hidden="true">{meta.icon}</span>
          {resolvedTag}
        </span>
        <strong id={titleId} className="state-view-title">
          {resolvedTitle}
        </strong>
      </div>
      {(message ?? meta.message) && <div className="state-view-message">{message ?? meta.message}</div>}
      {progress && (
        <div className="state-view-progress">
          <div
            className="progress-track"
            role="progressbar"
            aria-label={resolvedTitle}
            aria-valuemin={0}
            aria-valuemax={progress.total}
            aria-valuenow={progress.done}
            aria-valuetext={`已处理 ${progress.done} / ${progress.total}${progress.unit ?? ''}`}
          >
            <div className="progress-fill" style={{ width: `${pct}%` }} />
          </div>
          <span className="mono state-view-progress-text">
            已处理 {progress.done} / {progress.total}
            {progress.unit ?? ''}
          </span>
        </div>
      )}
      {(label && action) || (secondaryLabel && onSecondary) ? (
        <div className="state-view-actions">
          {label && action && (
            <button
              type="button"
              className={`btn btn-sm ${kind === 'error' || kind === 'stale' ? 'btn-secondary' : 'btn-primary'}`}
              disabled={actionDisabled}
              onClick={action}
            >
              {label}
            </button>
          )}
          {secondaryLabel && onSecondary && (
            <button type="button" className="btn btn-ghost btn-sm" onClick={onSecondary}>
              {secondaryLabel}
            </button>
          )}
          {requestCopied && <span className="state-view-note">申请说明已复制，发给工作区管理员即可开通。</span>}
        </div>
      ) : null}
    </div>
  );
};

export function stateForFailure(kind: FailureKind): ViewStateKind {
  if (kind === 'unauthorized') return 'unauthorized';
  if (kind === 'forbidden') return 'forbidden';
  if (kind === 'rate_limited') return 'rate_limited';
  if (kind === 'not_found') return 'empty';
  return 'error';
}

const ERROR_COPY: Partial<Record<FailureKind, { tag?: string; title: string; message: string }>> = {
  network: { title: '读取失败', message: '暂时连不上服务，这不代表没有数据。请检查网络后重试。' },
  offline: { tag: '已离线', title: '读取失败：设备已离线', message: '当前设备没有网络，这不代表没有数据。恢复网络后重试。' },
  timeout: { tag: '已超时', title: '读取超时', message: '服务响应超过 20 秒，这不代表没有数据。请重试。' },
  server_error: { title: '读取失败', message: '服务暂时出错，这不代表没有数据。请重试。' },
  bad_request: { title: '读取失败', message: '请求没有被受理，这不代表没有数据。请刷新页面后重试。' },
};

/** Failure of a read request, with the copy chosen by HTTP outcome (401 / 403 / 429 / network or 5xx). */
export const FailureState: React.FC<{
  kind: FailureKind;
  what: string;
  onRetry?: () => void;
  variant?: StateViewProps['variant'];
  emptyMessage?: string;
  emptyActionLabel?: string;
  onEmptyAction?: () => void;
}> = ({ kind, what, onRetry, variant, emptyMessage, emptyActionLabel, onEmptyAction }) => {
  const state = stateForFailure(kind);
  const navigate = useNavigate();
  if (state === 'error') {
    const copy = ERROR_COPY[kind] ?? ERROR_COPY.server_error!;
    return (
      <StateView
        kind="error"
        variant={variant}
        tag={copy.tag}
        title={`${what}${copy.title}`}
        message={copy.message}
        onAction={onRetry}
      />
    );
  }
  if (state === 'empty') {
    return (
      <StateView
        kind="empty"
        variant={variant}
        title={`没有找到${what}`}
        message={emptyMessage}
        actionLabel={emptyActionLabel}
        onAction={onEmptyAction}
      />
    );
  }
  if (state === 'forbidden') {
    return (
      <StateView
        kind="forbidden"
        variant={variant}
        title={`暂无权限查看${what}`}
        message="你的角色看不到此内容，可向工作区管理员申请开通，或前往数据源与设置核对账号权限。"
        requestSubject={what}
        secondaryLabel="前往数据源与设置"
        onSecondary={() => navigate('/sources')}
      />
    );
  }
  if (state === 'unauthorized') {
    return <StateView kind="unauthorized" variant={variant} title={`需要重新授权才能查看${what}`} />;
  }
  return <StateView kind={state} variant={variant} />;
};

/** Toast copy for a failed write action (handoff, upload, appeal…), by HTTP outcome. */
export function failureToastMessage(kind: FailureKind | undefined, failed: string, retryHint = '请稍后重试。'): string {
  if (kind === 'unauthorized') return `未授权：登录状态或店铺授权已过期，${failed}请到「数据源与设置」重新授权。`;
  if (kind === 'forbidden') return `无权限：你的角色不能执行此操作，${failed}可向工作区管理员申请开通。`;
  if (kind === 'rate_limited') return rateLimitMessage();
  if (kind === 'offline') return `设备已离线，${failed}恢复网络后重试。`;
  if (kind === 'timeout') return `服务响应超时，${failed}${retryHint}`;
  return `服务暂不可用，${failed}${retryHint}`;
}

export function formatAge(hours: number | null): string {
  if (hours === null) return '尚未完成同步';
  if (hours < 1) return '不到 1 小时前';
  if (hours < 48) return `${Math.floor(hours)} 小时前`;
  return `${Math.floor(hours / 24)} 天前`;
}

function compactSourceName(name: string): string {
  return name.replace(/\s*(独立站|客服工单)$/, '').trim() || name;
}

/** Warning strip shown when data is older than 48 hours. Renders nothing for fresh data. */
export const StaleBanner: React.FC<{
  freshness?: DataFreshness;
  onRefresh: () => void;
  refreshing?: boolean;
  compact?: boolean;
}> = ({ freshness, onRefresh, refreshing = false, compact = false }) => {
  if (!freshness || !freshness.is_stale) return null;
  const sources = freshness.stale_sources;
  const oldest = sources.some((s) => s.age_hours === null)
    ? null
    : Math.max(0, ...sources.map((s) => s.age_hours ?? 0));
  const ageText = formatAge(oldest);
  if (compact) {
    const names = sources.map((s) => compactSourceName(s.name_cn)).join('、');
    const hasTicket = sources.some((s) => s.platform === 'zendesk' || s.platform === 'edesk' || s.name_cn.includes('工单'));
    const compactTitle = refreshing
      ? `正在同步 ${names || '已连接数据源'} 最新数据…`
      : sources.length > 0
        ? `${names} 更新于 ${ageText}，${hasTicket ? '相关工单结论可能滞后' : '相关结论可能滞后'}`
        : `数据更新于 ${formatAge(freshness.age_hours)}，相关结论可能滞后`;
    return (
      <StateView
        kind="stale"
        variant="bar"
        announceOnMount={false}
        className="stale-banner-compact"
        title={compactTitle}
        message=""
        actionLabel={refreshing ? '同步中…' : undefined}
        actionDisabled={refreshing}
        onAction={refreshing ? () => undefined : onRefresh}
      />
    );
  }
  const title = refreshing
    ? `正在同步 ${sources.map((s) => s.name_cn).join('、') || '数据源'} 最新数据…`
    : sources.length > 0
      ? `${sources.map((s) => s.name_cn).join('、')} 数据更新于 ${ageText}`
      : `数据更新于 ${formatAge(freshness.age_hours)}`;
  return (
    <StateView
      kind="stale"
      variant="bar"
      announceOnMount={false}
      title={title}
      message={refreshing ? '同步完成后将自动刷新当前视图，不扣费。' : `超过 ${freshness.stale_after_hours} 小时未更新，相关结论可能滞后。立即更新不扣费。`}
      actionLabel={refreshing ? '同步中…' : undefined}
      actionDisabled={refreshing}
      onAction={refreshing ? () => undefined : onRefresh}
    />
  );
};

/** App-wide strip while the browser reports no network; pages keep their last loaded data. */
export const OfflineBanner: React.FC = () => {
  const [online, setOnline] = useState(() => (typeof navigator === 'undefined' ? true : navigator.onLine));
  useEffect(() => {
    const up = () => setOnline(true);
    const down = () => setOnline(false);
    window.addEventListener('online', up);
    window.addEventListener('offline', down);
    return () => {
      window.removeEventListener('online', up);
      window.removeEventListener('offline', down);
    };
  }, []);
  useEffect(() => {
    if (online) return;
    return () => announce('网络已恢复，可重新读取数据');
  }, [online]);
  if (online) return null;
  return (
    <StateView
      kind="error"
      variant="bar"
      tag="已离线"
      title="网络已断开"
      message="页面保留上次读取的数据，新的读取会失败。恢复网络后点重新读取。"
      actionLabel="重新读取"
      onAction={() => window.location.reload()}
      className="offline-banner"
    />
  );
};
