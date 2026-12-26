import React, { useEffect, useMemo, useState } from 'react';
import {
  AvailableFilters,
  buildSliceQuery,
  getActions,
  getOverview,
  LiveAction,
  postActionNote,
  postActionRetest,
  postActionStatus,
  SliceFilters,
} from '../api/client';
import { parseHashSearchParams, parseSliceFiltersFromHash } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { BeforeAfterEffectChart } from '../components/Charts';
import { EmptyFilterCard } from '../components/EmptyFilterCard';
import type { RbacIdentity } from '../components/TopNav';
import { WorkspaceFilterTools } from '../components/WorkspaceFilterTools';
import { findingFromApi } from '../data/findings';
import { formatLocalDateTime } from '../data/format';
import { MetricHint } from '../data/metricGlossary';
import { formatSageExpertDisplay } from '../data/sageExperts';
import { EFFECT_REVIEW_ITEMS, FindingItem, RolePerspective } from '../data/mockData';
import { FailureState, failureToastMessage, StateView } from '../components/StateView';
import { SageBadge, SageSegmentedControl } from '../components/ui';
import { useNavigate } from '../a11y/navigate';

interface Props {
  routeSearch?: string;
  refreshVersion?: number;
  activeRole?: RolePerspective;
  rbacIdentity?: RbacIdentity;
  onRoleChange?: (role: RolePerspective) => void;
  externalFilters?: SliceFilters;
  onExternalFiltersChange?: (next: SliceFilters) => void;
  availableFilters?: AvailableFilters;
  vineExcludedCount?: number;
  l4AutoEffectSync?: boolean;
  onSelectFinding: (finding: FindingItem) => void;
  onActionUpdated?: () => void;
  onToast?: (msg: string) => void;
}

type EvalMode = 'deduct_comp' | 'self_trend' | 'simple_prepost';

const EVAL_MODES: { key: EvalMode; label: string }[] = [
  { key: 'deduct_comp', label: '扣除竞品波动' },
  { key: 'self_trend', label: '自身趋势' },
  { key: 'simple_prepost', label: '简单前后' },
];

const LIFECYCLE_STEPS = ['已交接', '待接单', '方案核对', '已落地'];

function progressIndexFor(status: string): number {
  if (status === 'pending_handoff') return 1;
  if (status === 'app_in_progress') return 2;
  if (status === 'launched_waiting') return 2;
  return 3;
}

function formatTime(value: string | null | undefined): string {
  return formatLocalDateTime(value);
}

function formatActionStatusLabel(status: string, fallbackCn: string): string {
  if (status === 'pending_handoff') return '已派发 · 待专家接单';
  return fallbackCn;
}

function compactActionStatusLabel(status: string): string {
  if (status === 'pending_handoff') return '待接单';
  if (status === 'app_in_progress') return '核对中';
  if (status === 'launched_waiting') return '21天追踪';
  if (status === 'improved') return '已改善';
  if (status === 'relapsed') return '需复核';
  if (status === 'closed') return '已闭环';
  return '进行中';
}

function parseActionNotes(raw?: string | null): string[] {
  if (!raw) return [];
  const lines = raw
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  const result: string[] = [];
  for (const line of lines) {
    if (/^\[指定专家\]/.test(line)) {
      const rest = line.replace(/^\[指定专家\]\s*/, '').trim();
      // Skip pure expert assignment lines (already displayed in card subtitle)
      if (!rest || (!/[；;：:]/.test(rest) && rest.length <= 28)) continue;
      result.push(rest);
    } else {
      result.push(line);
    }
  }
  return result;
}

function extractExpertLabel(a: LiveAction): string {
  const note = a.baseline_snapshot?.confirmed_cause_note || '';
  const m = note.match(/\[指定专家\]\s*([^\n\r]+)/);
  if (m && m[1].trim()) return formatSageExpertDisplay(m[1].trim());
  if (a.severity === 'P0') return formatSageExpertDisplay('安界');
  if (a.item_type === 'action') return formatSageExpertDisplay('叙事', true);
  return formatSageExpertDisplay('质守');
}

function shortActionTitle(title: string): string {
  return title
    .replace(/^[^：:]+?\((BS\d+)\)\s*[：:]\s*/i, '$1 · ')
    .replace(/^[^：:]+?[（(](BS\d+)[)）]\s*[：:]\s*/i, '$1 · ');
}

export const ActionsPage: React.FC<Props> = ({
  routeSearch = '',
  refreshVersion = 0,
  activeRole = '老板',
  rbacIdentity = 'boss',
  onRoleChange,
  externalFilters,
  onExternalFiltersChange,
  availableFilters,
  vineExcludedCount = 0,
  l4AutoEffectSync = true,
  onSelectFinding,
  onActionUpdated,
  onToast,
}) => {
  const navigate = useNavigate();
  const [localVersion, setLocalVersion] = useState(0);
  const [localFilters, setLocalFilters] = useState<SliceFilters>(() =>
    externalFilters ?? parseSliceFiltersFromHash(routeSearch)
  );
  useEffect(() => {
    if (externalFilters) setLocalFilters(externalFilters);
  }, [externalFilters]);
  const applyFilters = (next: SliceFilters) => {
    setLocalFilters(next);
    onExternalFiltersChange?.(next);
  };
  const handleResetFilters = () => {
    applyFilters({ window_days: null, country: null, source_domain: null, include_vine: false });
  };
  const apiSlice = useMemo<SliceFilters>(
    () => ({
      window_days: localFilters.window_days ?? null,
      country: localFilters.country ?? null,
      source_domain: localFilters.source_domain ?? null,
      include_vine: localFilters.include_vine,
    }),
    [localFilters]
  );
  const hasActiveSliceFilter = Boolean(
    localFilters.window_days || localFilters.country || localFilters.source_domain || localFilters.include_vine
  );
  const overviewKey = hasActiveSliceFilter
    ? `/api/v1/workbench/overview${buildSliceQuery({ ...apiSlice, all: true })}`
    : '/api/v1/workbench/overview?all=1';
  const [overviewRes] = useResource(
    () => getOverview({ ...apiSlice, all: true }),
    [refreshVersion, localVersion, JSON.stringify(apiSlice)],
    overviewKey,
    { keepPreviousData: true }
  );
  const [actionsRes, reloadActions] = useResource(
    () => getActions(),
    [refreshVersion, localVersion],
    '/api/v1/workbench/actions',
    { keepPreviousData: true }
  );
  const [selectedActionId, setSelectedActionId] = useState<string | null>(
    () => parseHashSearchParams(routeSearch).get('action_id')
  );
  const [selectedSampleId, setSelectedSampleId] = useState(EFFECT_REVIEW_ITEMS[0].id);
  const [chartTab, setChartTab] = useState<'action' | 'workspace'>('action');
  const [evalMode, setEvalMode] = useState<EvalMode>('deduct_comp');
  const [statusFilter, setStatusFilter] = useState<'all' | 'in_progress' | 'launched' | 'closed'>('all');
  const [noteOpen, setNoteOpen] = useState(false);
  const [noteInput, setNoteInput] = useState('');
  const [busyAction, setBusyAction] = useState(false);
  const [showAllBeforeQuotes, setShowAllBeforeQuotes] = useState(false);
  const [showAllAfterQuotes, setShowAllAfterQuotes] = useState(false);

  const setupStage = overviewRes.state === 'ready' ? overviewRes.data.setup_stage : undefined;
  const isFirstUse = setupStage === 'not_started' || setupStage === 'collecting';
  const liveFindings = useMemo(
    () => (overviewRes.state === 'ready' && overviewRes.data.findings ? overviewRes.data.findings.map(findingFromApi) : []),
    [overviewRes]
  );
  const ownPublicTotalRaw =
    overviewRes.state === 'ready'
      ? overviewRes.data.own_sample_breakdown?.public_review ?? overviewRes.data.own_review_voices_count
      : undefined;
  const ownAllTotalRaw =
    overviewRes.state === 'ready'
      ? overviewRes.data.own_sample_breakdown?.labeled_countable ?? overviewRes.data.own_countable_voices_count
      : undefined;
  const isZeroHitEmpty =
    hasActiveSliceFilter &&
    overviewRes.state === 'ready' &&
    !isFirstUse &&
    (liveFindings.length === 0 || (ownAllTotalRaw === 0 && ownPublicTotalRaw === 0));

  const actionsData = actionsRes.state === 'ready' ? actionsRes.data : null;
  const liveActions: LiveAction[] = actionsData?.actions ?? [];
  const attribution = actionsData?.attribution;

  useEffect(() => {
    const paramId = parseHashSearchParams(routeSearch).get('action_id');
    if (paramId) setSelectedActionId(paramId);
  }, [routeSearch]);

  const filteredActions = useMemo(() => {
    return liveActions.filter((a) => {
      if (statusFilter === 'in_progress') return a.status === 'pending_handoff' || a.status === 'app_in_progress';
      if (statusFilter === 'launched') return a.status === 'launched_waiting';
      if (statusFilter === 'closed') return a.status === 'improved' || a.status === 'closed' || a.status === 'relapsed';
      return true;
    });
  }, [liveActions, statusFilter]);

  const switcherActions = useMemo(
    () => (filteredActions.length > 0 ? filteredActions : liveActions),
    [filteredActions, liveActions]
  );

  useEffect(() => {
    if (switcherActions.length === 0) return;
    if (!selectedActionId || !switcherActions.some((a) => a.action_id === selectedActionId)) {
      setSelectedActionId(switcherActions[0].action_id);
    }
  }, [switcherActions, selectedActionId]);

  useEffect(() => {
    setShowAllBeforeQuotes(false);
    setShowAllAfterQuotes(false);
  }, [selectedActionId]);

  const activeAction =
    switcherActions.find((a) => a.action_id === selectedActionId) ?? switcherActions[0] ?? null;
  const activeAttr =
    activeAction?.action_attribution ??
    (actionsData?.selected_action_attribution?.action_id === activeAction?.action_id
      ? actionsData?.selected_action_attribution
      : null) ??
    null;
  const activeBeforeRatePct =
    activeAttr?.before_rate_pct ??
    activeAction?.baseline_snapshot?.baseline_public_rate_pct ??
    activeAction?.baseline_snapshot?.baseline_rate_pct ??
    null;
  const activeBeforeSamples =
    activeAttr?.before_samples ??
    activeAction?.baseline_snapshot?.baseline_public_samples ??
    activeAction?.baseline_snapshot?.baseline_samples ??
    0;
  const activeAfterRatePct = activeAttr?.after_rate_pct ?? null;
  const activeAfterSamples = activeAttr?.after_samples ?? 0;
  const activeNotes = useMemo(
    () => parseActionNotes(activeAction?.baseline_snapshot?.confirmed_cause_note),
    [activeAction?.baseline_snapshot?.confirmed_cause_note]
  );
  const activeSample =
    EFFECT_REVIEW_ITEMS.find((i) => i.id === selectedSampleId) ?? EFFECT_REVIEW_ITEMS[0];

  const findMatchingFinding = (action: LiveAction | null): FindingItem | null => {
    if (!action) return liveFindings[0] ?? null;
    const isOpp = action.item_type === 'action';
    return (
      liveFindings.find(
        (f) =>
          f.productId === action.product_id &&
          f.themeId === action.theme_id &&
          (isOpp ? f.layer === 'opportunity' : f.layer === 'urgent')
      ) ??
      liveFindings.find((f) => f.themeId === action.theme_id) ??
      liveFindings[0] ??
      null
    );
  };

  const handleOpenActionFinding = () => {
    const f = findMatchingFinding(activeAction);
    if (f) onSelectFinding(f);
  };

  const bumpSync = () => {
    setLocalVersion((v) => v + 1);
    onActionUpdated?.();
  };

  const handleAdvanceStatus = async (action: LiveAction, nextAppStatus: 'in_progress' | 'launched') => {
    setBusyAction(true);
    const res = await postActionStatus(
      action.action_id,
      nextAppStatus,
      nextAppStatus === 'launched' ? new Date().toISOString() : undefined
    );
    setBusyAction(false);
    if (res.live && res.data) {
      bumpSync();
      onToast?.(
        nextAppStatus === 'launched'
          ? `已登记「${action.title}」方案落地并启动 21 天口碑追踪（当前状态：${res.data.status_cn}），总览已同步更新。`
          : `已同步专家确认方案（当前状态：${res.data.status_cn}），总览已同步更新。`
      );
      return;
    }
    onToast?.(failureToastMessage(res.kind, res.data?.message || '本次未能更新执行状态。'));
  };

  const handleRecordRetest = async (action: LiveAction) => {
    const basePct = action.action_attribution?.before_rate_pct ?? action.baseline_snapshot?.baseline_rate_pct ?? 10;
    const baseRatio = Math.max(0.01, Math.min(1, basePct / 100));
    const improvedRatio = Math.max(0, Math.round(baseRatio * 0.4 * 1000) / 1000);
    setBusyAction(true);
    const res = await postActionRetest(action.action_id, improvedRatio, baseRatio);
    setBusyAction(false);
    if (res.live && res.data) {
      bumpSync();
      onToast?.(`已录入周期复检结果（${res.data.status_cn ?? '口碑已改善'}），总览卡片已切换为「已闭环 · 效果追踪中」。`);
      return;
    }
    onToast?.(failureToastMessage(res.kind, res.data?.message || '本次未能录入复检结果。'));
  };

  const handleAppendNote = async (action: LiveAction) => {
    const text = noteInput.trim();
    if (!text) {
      onToast?.('请先输入需要追加的补充说明或新原话。');
      return;
    }
    setBusyAction(true);
    const res = await postActionNote(action.action_id, text);
    setBusyAction(false);
    if (res.live && res.data?.updated) {
      setNoteInput('');
      setNoteOpen(false);
      bumpSync();
      onToast?.('已追加补充说明到当前交接单，未重复建单。');
      return;
    }
    onToast?.(failureToastMessage(res.kind, '本次未能追加说明。'));
  };

  const pendingLaunchCount = liveActions.filter((a) =>
    ['pending_handoff', 'app_in_progress'].includes(a.status)
  ).length;
  const improvedCount = liveActions.filter((a) => a.status === 'improved').length;

  const workspaceSeries = useMemo(
    () =>
      (attribution?.series ?? []).map((pt) => ({
        label: pt.label,
        treatment: pt.treatment,
        control: pt.control,
        ownSamples: pt.own_samples,
        controlSamples: pt.control_samples,
        controlSmallSample: pt.control_small_sample,
        controlPooled: pt.control_pooled,
        isIntervention: pt.isIntervention,
      })),
    [attribution?.series]
  );

  const actionSeries = useMemo(
    () =>
      (activeAttr?.series ?? []).map((pt) => ({
        label: pt.label,
        treatment: pt.treatment,
        control: pt.control,
        ownSamples: pt.own_samples,
        controlSamples: pt.control_samples,
        controlSmallSample: pt.control_small_sample,
        controlPooled: pt.control_pooled,
        isIntervention: pt.isIntervention,
      })),
    [activeAttr?.series]
  );

  const privSummary = (attribution?.private_channel_summary ?? activeAttr?.private_channel_summary ?? null) as {
    total_records?: number;
    samples?: number;
    labeled_count?: number;
    negative_count?: number;
    positive_count?: number;
    neutral_count?: number;
    negative_rate_pct?: number;
    note_cn?: string;
  } | null;
  const privTotal = privSummary?.total_records ?? privSummary?.samples ?? 0;
  const privNeg = privSummary?.negative_count ?? 0;
  const privPos = privSummary?.positive_count ?? 0;
  const privDenom = privSummary?.labeled_count ?? (privNeg + privPos + (privSummary?.neutral_count ?? 0) || privTotal);
  const privNegPct = privSummary?.negative_rate_pct ?? (privDenom > 0 ? (privNeg / privDenom) * 100 : 0);
  const privPosPct = privDenom > 0 ? (privPos / privDenom) * 100 : 0;
  const privNeu = privSummary?.neutral_count ?? Math.max(0, privDenom - privNeg - privPos);
  const privNeuPct = privDenom > 0 ? (privNeu / privDenom) * 100 : 0;

  const progressIdx = activeAction ? progressIndexFor(activeAction.status) : 1;

  const useActionChart = chartTab === 'action' && actionSeries.length > 0;
  const primaryChartSeries = useActionChart ? actionSeries : workspaceSeries;
  const primaryChartTitle = useActionChart ? '专项周度负面率趋势' : '大盘周度正面口碑趋势';
  const primaryChartOwnLabel = useActionChart ? '本品负面率' : '本品正面占比';
  const primaryChartControlLabel = useActionChart ? '竞品中位' : '竞品中位';

  const activeBeforeQuotes = activeAttr?.before_quotes ?? [];
  const activeAfterQuotes = activeAttr?.after_quotes ?? [];

  if (actionsRes.state === 'loading' && !actionsData) {
    return (
      <div className="actions-shell stack-md">
        <div className="os-verdict-spine os-verdict-spine--compact" style={{ marginBottom: 0 }}>
          <div className="os-verdict-main">
            <h1 className="os-verdict-title">效果回看 · 因果对照闭环流</h1>
            <div className="os-telemetry-strip">
              <span>正在同步闭环追踪与私有渠道口径…</span>
            </div>
          </div>
        </div>
        <StateView kind="loading" skeletonRows={6} loadingLabel="正在读取效果回看数据…" />
      </div>
    );
  }

  return (
    <div className="actions-shell stack-md">
      {/* ROW 1: Executive Verdict Spine + Inline Telemetry */}
      <div className="os-verdict-spine os-verdict-spine--compact" style={{ marginBottom: 0 }}>
        <div className="os-verdict-main">
          <h1 className="os-verdict-title">效果回看 · 因果对照闭环流</h1>
          <div className="os-telemetry-strip" data-testid="actions-telemetry-strip">
            <span>累计交接 <strong>{liveActions.length}</strong></span>
            <span className="os-telemetry-sep">·</span>
            <span>进行中 <strong className={pendingLaunchCount > 0 ? 'is-risk' : ''}>{pendingLaunchCount}</strong></span>
            <span className="os-telemetry-sep">·</span>
            <span>已改善 <strong>{improvedCount}</strong></span>
            <span className="os-telemetry-sep">·</span>
            <span>
              私有负面 <strong>{privNeg} 条 / {privNegPct.toFixed(1)}%</strong>
              <MetricHint id="private_negative" />
            </span>
          </div>
        </div>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <div className="row" style={{ gap: 4, alignItems: 'center' }}>
            <SageSegmentedControl
              ariaLabel="归因视角"
              value={evalMode}
              options={EVAL_MODES.map((m) => ({ value: m.key, label: m.label }))}
              onChange={setEvalMode}
            />
            <MetricHint
              id={evalMode === 'deduct_comp' ? 'eval_did' : evalMode === 'self_trend' ? 'eval_self_trend' : 'eval_prepost'}
              align="right"
              dataTestId="actions-eval-hint"
            />
          </div>
          {onRoleChange && (
            <WorkspaceFilterTools
              activeRole={activeRole}
              rbacIdentity={rbacIdentity}
              onRoleChange={onRoleChange}
              filters={localFilters}
              onFiltersChange={applyFilters}
              availableFilters={availableFilters ?? (overviewRes.state === 'ready' ? overviewRes.data.available_filters : undefined)}
              vineExcludedCount={vineExcludedCount || (overviewRes.state === 'ready' ? overviewRes.data.vine_excluded_count ?? 0 : 0)}
            />
          )}
        </div>
      </div>

      {!l4AutoEffectSync && (
        <div
          className="card-subtle"
          role="status"
          data-testid="l4-auth-off-warning"
          style={{
            padding: '10px 14px',
            background: 'var(--signal-gate-bg)',
            fontSize: 'var(--text-xs)',
            color: 'var(--signal-gate)',
          }}
        >
          提示：当前已关闭 L4 自动效果回传，21 天口碑归因无法自动接收回执；可重新开启 L4 或在下方手动登记进度。
        </div>
      )}

      {actionsRes.state === 'failed' && (
        <FailureState kind={actionsRes.kind} what="效果回看数据" onRetry={reloadActions} variant="bar" />
      )}

      {isZeroHitEmpty ? (
        <EmptyFilterCard
          embossed
          subject="回看样本"
          detail="该范围内没有命中的口碑评价或追踪样本，可调整条件或一键恢复全量视图。"
          filters={localFilters}
          onReset={handleResetFilters}
          testId="actions-empty-state"
          resetTestId="actions-empty-reset-btn"
        />
      ) : isFirstUse ? (
        <StateView
          kind={setupStage === 'collecting' ? 'computing' : 'not_connected'}
          tag={setupStage === 'collecting' ? '收集中' : '未接入'}
          title={
            setupStage === 'collecting'
              ? '正在收集评论，暂无法绘制口碑归因曲线'
              : '还没有可回看的口碑归因曲线'
          }
          message="接入商品并将发现交给 Sage App 专家后，这里会按具体动作对应的商品与主题自动对比改前改后口碑变化。"
          actionLabel={setupStage === 'collecting' ? '查看建档进度' : '贴商品链接开始'}
          onAction={() => navigate('/onboarding')}
        />
      ) : (
        <>
          {/* ROW 2: 7 : 5 Equal-Height Active Action Tracker + Private Channel Reference */}
          <section className={`grid-12 ${noteOpen ? 'is-note-open' : ''}`} data-testid="actions-row-2" aria-label="进行中追踪与私有工单参考">
            {/* Left col-span-7: Active Action Tracker */}
            <div className="col-span-7 os-embossed-card actions-panel-card">
              {liveActions.length > 1 && (
                <div
                  className="actions-task-switcher"
                  data-testid="actions-task-switcher"
                  role="tablist"
                  aria-label="切换追踪中的交接任务"
                >
                  {switcherActions.map((act) => {
                    const isAct = activeAction?.action_id === act.action_id;
                    const dotColor =
                      act.severity === 'P0' && act.status !== 'improved'
                        ? 'var(--signal-risk)'
                        : 'var(--brand-primary)';
                    return (
                      <button
                        key={act.action_id}
                        type="button"
                        role="tab"
                        aria-selected={isAct}
                        className={`actions-task-pill ${isAct ? 'is-active' : ''}`}
                        title={`${shortActionTitle(act.title)} · ${formatActionStatusLabel(act.status, act.status_cn)}`}
                        onClick={() => setSelectedActionId(act.action_id)}
                      >
                        <span
                          aria-hidden="true"
                          style={{
                            width: 6,
                            height: 6,
                            borderRadius: 9999,
                            flexShrink: 0,
                            background: dotColor,
                          }}
                        />
                        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {shortActionTitle(act.title)}
                        </span>
                        <span
                          style={{
                            flexShrink: 0,
                            color: isAct ? 'var(--brand-dark)' : 'var(--ink-muted)',
                          }}
                        >
                          · {compactActionStatusLabel(act.status)}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}

              {activeAction ? (() => {
                const hasLifecycleAdvanceBtn =
                  activeAction.status === 'pending_handoff' ||
                  activeAction.status === 'app_in_progress' ||
                  activeAction.status === 'launched_waiting';
                return (
                <>
                  <div className="actions-card-head">
                    <div className="actions-card-head-main">
                      <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                        <SageBadge variant={activeAction.severity === 'P0' ? 'risk' : 'verified'}>
                          {activeAction.severity} · {formatActionStatusLabel(activeAction.status, activeAction.status_cn)}
                        </SageBadge>
                        <span className="actions-card-time">{formatTime(activeAction.created_at)}</span>
                      </div>
                      <h2 className="actions-card-title">{shortActionTitle(activeAction.title)}</h2>
                      <div className="actions-card-sub">协作专家：{extractExpertLabel(activeAction)}</div>
                      <span className="actions-biz-goal-chip" data-testid="actions-biz-goal-chip">
                        {activeAction.severity === 'P0'
                          ? '经营目标：清零 P0 解除 69 分封顶 · 严防公开差评外溢'
                          : '经营目标：压降核心短板差评率 · 助力冲刺 4.3★ 流量线'}
                      </span>
                    </div>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={handleOpenActionFinding}
                    >
                      查看原话包 →
                    </button>
                  </div>

                  {/* Centered 4-Step Progress Track */}
                  <div className="side-peek-progress actions-progress" aria-label="闭环进展追踪" data-testid="action-lifecycle-stepper">
                    {LIFECYCLE_STEPS.map((stepLabel, idx) => {
                      const isDone = idx < progressIdx || (idx === 3 && activeAction.status === 'improved');
                      const isCurrent = idx === progressIdx && !isDone;
                      const barActive = idx <= progressIdx;
                      return (
                        <div
                          key={stepLabel}
                          className={`side-peek-step ${isDone ? 'is-done' : ''} ${isCurrent ? 'is-current' : ''} ${!isDone && !isCurrent ? 'is-upcoming' : ''}`}
                        >
                          {idx > 0 && <span className={`side-peek-step-bar ${barActive ? 'is-active' : ''}`} aria-hidden="true" />}
                          <span className="side-peek-track-dot" aria-hidden="true" />
                          <span className="side-peek-track-label">{stepLabel}</span>
                        </div>
                      );
                    })}
                  </div>

                  {/* 3-Col Baseline Snapshot */}
                  <div className="actions-mini-metrics">
                    <div className="actions-mini-metric">
                      <span className="actions-mini-label row" style={{ gap: 4, alignItems: 'center' }}>
                        改前基线
                        <MetricHint id="public_issue_rate" />
                      </span>
                      <span className="actions-mini-val">
                        {activeBeforeRatePct !== null ? `${activeBeforeRatePct.toFixed(1)}%` : '—'}
                      </span>
                      <span className="actions-mini-sub">公开 {activeBeforeSamples} 条</span>
                    </div>
                    <div className="actions-mini-metric">
                      <span className="actions-mini-label">改后表现</span>
                      <span className="actions-mini-val is-muted">
                        {activeAfterRatePct !== null ? `${activeAfterRatePct.toFixed(1)}%` : '待复测'}
                      </span>
                      <span className="actions-mini-sub">改后 {activeAfterSamples} 条</span>
                    </div>
                    <div className="actions-mini-metric">
                      <span className="actions-mini-label row" style={{ gap: 4, alignItems: 'center' }}>
                        {evalMode === 'deduct_comp' ? '扣除竞品净变化' : '自身变化'}
                        <MetricHint id={evalMode === 'deduct_comp' ? 'eval_did' : 'eval_prepost'} align="right" />
                      </span>
                      <span className="actions-mini-val is-muted">
                        {(() => {
                          const v = evalMode === 'deduct_comp' ? activeAttr?.net_delta_pp : activeAttr?.own_delta_pp;
                          return v === null || v === undefined ? '待上线' : `${v > 0 ? '+' : ''}${v.toFixed(1)}pp`;
                        })()}
                      </span>
                      <span className="actions-mini-sub">负值代表改善</span>
                    </div>
                  </div>

                  {activeNotes.length > 0 && (
                    <div className="actions-notes-box" data-testid="actions-notes-box">
                      <div style={{ fontSize: 12, fontWeight: 500, color: 'var(--ink-muted)' }}>交接与跟进说明</div>
                      {activeNotes.map((line, idx) => (
                        <p key={`${activeAction.action_id}-note-${idx}`} className="actions-note-line">
                          {line}
                        </p>
                      ))}
                    </div>
                  )}

                  {/* Bottom Status Sync / Tracking Footer Bar (mirrors right card footer baseline) */}
                  <div className="actions-sync-bar" data-testid="action-lifecycle-controls">
                    {hasLifecycleAdvanceBtn ? (
                      <>
                        {activeAction.status === 'pending_handoff' && (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={busyAction}
                            onClick={() => void handleAdvanceStatus(activeAction, 'in_progress')}
                          >
                            登记：专家已确认方案
                          </button>
                        )}
                        {(activeAction.status === 'pending_handoff' || activeAction.status === 'app_in_progress') && (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            data-testid="action-mark-launched-btn"
                            disabled={busyAction}
                            onClick={() => void handleAdvanceStatus(activeAction, 'launched')}
                          >
                            标记方案已落地
                          </button>
                        )}
                        {activeAction.status === 'launched_waiting' && (
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            data-testid="action-record-retest-btn"
                            disabled={busyAction}
                            onClick={() => void handleRecordRetest(activeAction)}
                          >
                            登记复检结果
                          </button>
                        )}
                      </>
                    ) : (
                      <span className="actions-sync-note">
                        已纳入 21 天口碑归因追踪 · 可在下方台账查看复盘
                      </span>
                    )}
                    <button
                      type="button"
                      className="cockpit-inline-link"
                      style={{ marginLeft: 'auto', fontSize: 12 }}
                      onClick={() => setNoteOpen((v) => !v)}
                    >
                      {noteOpen ? '收起备注' : '追加补充说明'}
                    </button>
                  </div>

                  {noteOpen && (
                    <div className="row" style={{ gap: 8 }}>
                      <input
                        type="text"
                        className="slice-select"
                        aria-label="追加交接单补充说明"
                        value={noteInput}
                        onChange={(e) => setNoteInput(e.target.value)}
                        placeholder="输入补充说明或新原话进展（自动脱敏写入）"
                        style={{ flex: 1, height: 32 }}
                      />
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        disabled={busyAction}
                        onClick={() => void handleAppendNote(activeAction)}
                      >
                        保存
                      </button>
                    </div>
                  )}
                </>
                );
              })() : (
                <div className="stack-xs" style={{ margin: 'auto 0', textAlign: 'center', padding: 16 }}>
                  <div style={{ fontSize: 14, fontWeight: 500, color: 'var(--ink-primary)' }}>尚未发起专家交接</div>
                  <div style={{ fontSize: 12, color: 'var(--ink-muted)' }}>可前往总览优先处置队列选择议题派单追踪。</div>
                  <div style={{ marginTop: 6 }}>
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => navigate('/workbench')}>
                      从总览发起交接 →
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Right col-span-5: Private Channel Negative Ticket Reference */}
            <div className="col-span-5 os-embossed-card os-embossed-card--mist actions-panel-card" data-testid="action-private-channel-ref">
              <div className="actions-card-head">
                <div className="actions-card-head-main">
                  <div className="row" style={{ gap: 6, alignItems: 'center' }}>
                    <h2 className="actions-card-title" style={{ marginTop: 0 }}>私有渠道负面工单独立口径参考</h2>
                    <SageBadge variant="neutral">独立口径</SageBadge>
                  </div>
                  <div className="actions-card-sub">仅展示本店私有客服工单，不混入公开评论竞品对标</div>
                </div>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => navigate('/workbench/new?source_domain=service_ticket')}
                >
                  在查数中核验 →
                </button>
              </div>

              <div className="actions-priv-kpi-grid" data-testid="actions-priv-kpi-grid">
                <div className="actions-mini-metric">
                  <span className="actions-mini-label">负面客诉占比</span>
                  <span className="actions-mini-val" style={{ color: 'var(--signal-risk)' }}>
                    {privNegPct.toFixed(1)}%
                  </span>
                  <span className="actions-mini-sub">{privNeg} / {privDenom} 已打标</span>
                </div>
                <div className="actions-mini-metric">
                  <span className="actions-mini-label">入库客服工单</span>
                  <span className="actions-mini-val">{privTotal} 条</span>
                  <span className="actions-mini-sub">Zendesk 独立追踪</span>
                </div>
              </div>

              <div className="actions-priv-bars">
                <div className="actions-priv-bar-row">
                  <span className="actions-priv-bar-label">负面客诉工单</span>
                  <span className="actions-priv-bar-track">
                    <span className="actions-priv-bar-fill is-risk" style={{ width: `${Math.max(4, privNegPct)}%` }} />
                  </span>
                  <span className="actions-priv-bar-val">{privNeg} 条 ({privNegPct.toFixed(1)}%)</span>
                </div>
                <div className="actions-priv-bar-row">
                  <span className="actions-priv-bar-label">中性咨询工单</span>
                  <span className="actions-priv-bar-track">
                    <span className="actions-priv-bar-fill is-neutral" style={{ width: `${Math.max(4, privNeuPct)}%` }} />
                  </span>
                  <span className="actions-priv-bar-val">{privNeu} 条 ({privNeuPct.toFixed(1)}%)</span>
                </div>
                <div className="actions-priv-bar-row">
                  <span className="actions-priv-bar-label">正面反馈工单</span>
                  <span className="actions-priv-bar-track">
                    <span className="actions-priv-bar-fill is-pos" style={{ width: `${Math.max(3, privPosPct)}%` }} />
                  </span>
                  <span className="actions-priv-bar-val">{privPos} 条 ({privPosPct.toFixed(1)}%)</span>
                </div>
              </div>

              <div className="actions-priv-note actions-priv-note--compact">
                <span className="actions-priv-tag">独立追踪改前 / 改后</span>
                <span className="actions-priv-sep">·</span>
                <span>不混入公开竞品曲线</span>
                <span className="actions-priv-sep">·</span>
                <span>Zendesk {privTotal} 条</span>
              </div>
            </div>
          </section>

          {/* ROW 3: 6 : 6 Compact Precision Dual Line Charts */}
          <section className="grid-12" data-testid="actions-row-3" aria-label="双折线对比趋势">
            <div className="col-span-6 os-embossed-card actions-chart-card" data-testid="actions-chart-1">
              {primaryChartSeries.length > 0 ? (
                <BeforeAfterEffectChart
                  title={primaryChartTitle}
                  ownLabel={primaryChartOwnLabel}
                  controlLabel={primaryChartControlLabel}
                  unit="%"
                  series={primaryChartSeries}
                  showControl={evalMode === 'deduct_comp'}
                  headerExtra={
                    <div className="actions-chart-mini-tabs" role="tablist" aria-label="切换趋势指标">
                      <button
                        type="button"
                        role="tab"
                        aria-selected={chartTab === 'action'}
                        className={`actions-mini-tab ${chartTab === 'action' ? 'is-active' : ''}`}
                        onClick={() => setChartTab('action')}
                      >
                        专项
                      </button>
                      <button
                        type="button"
                        role="tab"
                        aria-selected={chartTab === 'workspace'}
                        className={`actions-mini-tab ${chartTab === 'workspace' ? 'is-active' : ''}`}
                        onClick={() => setChartTab('workspace')}
                      >
                        大盘
                      </button>
                    </div>
                  }
                />
              ) : (
                <StateView
                  kind="empty"
                  variant="inline"
                  title="暂无可绘制的周度口碑数据"
                  message="评论入库后将自动生成周度对照趋势。"
                />
              )}
            </div>

            <div className="col-span-6 os-embossed-card actions-chart-card" data-testid="actions-chart-2">
              <BeforeAfterEffectChart
                title="21 天改良追踪示例曲线"
                ownLabel="示例本品"
                controlLabel="示例对照"
                unit=""
                series={activeSample.series}
                showControl={evalMode === 'deduct_comp'}
                headerExtra={
                  <div className="row" style={{ gap: 4, alignItems: 'center' }}>
                    <SageBadge variant="neutral">示例数据</SageBadge>
                    <MetricHint id="tracking_21d" align="right" />
                  </div>
                }
                footnote={`示例说明（非本店实绩）：${activeSample.title} · 复检计划 ${activeSample.retestSchedule}`}
              />
            </div>
          </section>

          {/* ROW 4: col-span-12 Closure Ledger Table + Balanced Quotes */}
          <section className="grid-12" data-testid="actions-row-4" aria-label="改良闭环台账">
            <div className="col-span-12 os-embossed-card actions-ledger-card">
              <div className="row-between" style={{ gap: 12, flexWrap: 'wrap', marginBottom: 12 }}>
                <div className="row" style={{ gap: 8, alignItems: 'center' }}>
                  <h2 className="cockpit-sec-title">改良闭环台账</h2>
                  <span className="cockpit-queue-count">{filteredActions.length} 条记录</span>
                </div>
                <SageSegmentedControl
                  ariaLabel="按阶段筛选交接动作"
                  value={statusFilter}
                  options={[
                    { value: 'all', label: '全部' },
                    { value: 'in_progress', label: '待落地' },
                    { value: 'launched', label: '21天追踪中' },
                    { value: 'closed', label: '已复检闭环' },
                  ]}
                  onChange={setStatusFilter}
                />
              </div>

              <div className="actions-ledger-table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>优先级</th>
                      <th>改良议题</th>
                      <th>协作专家</th>
                      <th>当前状态</th>
                      <th className="num">改前基线</th>
                      <th className="num">改后表现</th>
                      <th className="num">交接时间</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredActions.length === 0 ? (
                      <tr>
                        <td colSpan={7} style={{ textAlign: 'center', color: 'var(--ink-muted)' }}>
                          当前阶段筛选下暂无交接动作
                        </td>
                      </tr>
                    ) : (
                      filteredActions.map((a) => {
                        const basePct = a.action_attribution?.before_rate_pct ?? a.baseline_snapshot?.baseline_rate_pct;
                        const afterPct = a.action_attribution?.after_rate_pct;
                        const isSel = activeAction?.action_id === a.action_id;
                        return (
                          <tr
                            key={a.action_id}
                            className={isSel ? 'is-own-row' : undefined}
                            style={{ cursor: 'pointer' }}
                            onClick={() => setSelectedActionId(a.action_id)}
                          >
                            <td>
                              <SageBadge variant={a.severity === 'P0' ? 'risk' : 'neutral'}>{a.severity}</SageBadge>
                            </td>
                            <td style={{ fontWeight: 500, color: 'var(--ink-primary)' }}>{shortActionTitle(a.title)}</td>
                            <td style={{ color: 'var(--ink-body)' }}>{extractExpertLabel(a)}</td>
                            <td>
                              <SageBadge variant="verified">{formatActionStatusLabel(a.status, a.status_cn)}</SageBadge>
                            </td>
                            <td className="num">{basePct != null ? `${basePct.toFixed(1)}%` : '—'}</td>
                            <td className="num">{afterPct != null ? `${afterPct.toFixed(1)}%` : '待复测'}</td>
                            <td className="num" style={{ color: 'var(--ink-muted)' }}>{formatTime(a.created_at)}</td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>

              {activeAttr && (
                <div className="actions-quotes-section">
                  {activeAfterQuotes.length === 0 ? (
                    <div className="stack-xs">
                      <div className="row-between" style={{ gap: 8 }}>
                        <strong style={{ fontSize: 12, fontWeight: 500, color: 'var(--ink-muted)' }}>
                          改前典型原话（{activeBeforeQuotes.length} 条）
                        </strong>
                        {activeBeforeQuotes.length > 2 && (
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            data-testid="actions-toggle-before-quotes"
                            onClick={() => setShowAllBeforeQuotes((v) => !v)}
                          >
                            {showAllBeforeQuotes ? '收起' : `展开全部 ${activeBeforeQuotes.length} 条`}
                          </button>
                        )}
                      </div>
                      {activeBeforeQuotes.length > 0 && (
                        <div className="grid-12 actions-quotes-pair">
                          {(showAllBeforeQuotes ? activeBeforeQuotes : activeBeforeQuotes.slice(0, 2)).map((q) => (
                            <div key={`pre-${q.voice_id}`} className="col-span-6 quote-card">
                              <div className="quote-meta">
                                <span>{q.platform_label} · {q.lang_cn}</span>
                                <span>{q.rating !== null ? `${q.rating}★ · ` : ''}{q.occurred_at}</span>
                              </div>
                              {q.zh && q.zh !== q.original ? (
                                <>
                                  <p className="quote-zh is-primary">{q.zh}</p>
                                  <p className="quote-original is-secondary">{q.original}</p>
                                </>
                              ) : (
                                <p className="quote-original">{q.original}</p>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                      <div className="actions-after-empty-bar" data-testid="actions-after-empty-bar">
                        <strong>改后最新原话（0 条）</strong>
                        <span>待专家落地并收到新评论后，这里自动展示改后买家原话对照。</span>
                      </div>
                    </div>
                  ) : (
                    <div className="grid-12">
                      <div className="col-span-6 stack-xs">
                        <div className="row-between">
                          <strong style={{ fontSize: 12, fontWeight: 500, color: 'var(--ink-muted)' }}>
                            改前典型原话（{activeBeforeQuotes.length} 条）
                          </strong>
                          {activeBeforeQuotes.length > 2 && (
                            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setShowAllBeforeQuotes((v) => !v)}>
                              {showAllBeforeQuotes ? '收起' : `展开全部 ${activeBeforeQuotes.length} 条`}
                            </button>
                          )}
                        </div>
                        {(showAllBeforeQuotes ? activeBeforeQuotes : activeBeforeQuotes.slice(0, 2)).map((q) => (
                          <div key={`pre-${q.voice_id}`} className="quote-card">
                            <div className="quote-meta">
                              <span>{q.platform_label} · {q.lang_cn}</span>
                              <span>{q.rating !== null ? `${q.rating}★ · ` : ''}{q.occurred_at}</span>
                            </div>
                            {q.zh && q.zh !== q.original ? (
                              <>
                                <p className="quote-zh is-primary">{q.zh}</p>
                                <p className="quote-original is-secondary">{q.original}</p>
                              </>
                            ) : (
                              <p className="quote-original">{q.original}</p>
                            )}
                          </div>
                        ))}
                      </div>
                      <div className="col-span-6 stack-xs">
                        <div className="row-between">
                          <strong style={{ fontSize: 12, fontWeight: 500, color: 'var(--ink-muted)' }}>
                            改后最新原话（{activeAfterQuotes.length} 条）
                          </strong>
                          {activeAfterQuotes.length > 2 && (
                            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setShowAllAfterQuotes((v) => !v)}>
                              {showAllAfterQuotes ? '收起' : `展开全部 ${activeAfterQuotes.length} 条`}
                            </button>
                          )}
                        </div>
                        {(showAllAfterQuotes ? activeAfterQuotes : activeAfterQuotes.slice(0, 2)).map((q) => (
                          <div key={`post-${q.voice_id}`} className="quote-card">
                            <div className="quote-meta">
                              <span>{q.platform_label} · {q.lang_cn}</span>
                              <span>{q.rating !== null ? `${q.rating}★ · ` : ''}{q.occurred_at}</span>
                            </div>
                            {q.zh && q.zh !== q.original ? (
                              <>
                                <p className="quote-zh is-primary">{q.zh}</p>
                                <p className="quote-original is-secondary">{q.original}</p>
                              </>
                            ) : (
                              <p className="quote-original">{q.original}</p>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* Compact Sample Switcher Strip */}
              <div className="actions-sample-strip">
                <span className="cockpit-queue-count">切换示例案例：</span>
                {EFFECT_REVIEW_ITEMS.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className={`actions-sample-pill ${item.id === activeSample.id ? 'is-active' : ''}`}
                    onClick={() => setSelectedSampleId(item.id)}
                  >
                    {item.title}
                  </button>
                ))}
              </div>
            </div>
          </section>
        </>
      )}
    </div>
  );
};
