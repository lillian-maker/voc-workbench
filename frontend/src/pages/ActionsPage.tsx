import React, { useEffect, useMemo, useState } from 'react';
import {
  getActions,
  getOverview,
  LiveAction,
  postActionNote,
  postActionRetest,
  postActionStatus,
} from '../api/client';
import { parseHashSearchParams } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { BeforeAfterEffectChart } from '../components/Charts';
import { RoleLensSwitcher } from '../components/RoleLensSwitcher';
import { findingFromApi } from '../data/findings';
import { fmtNps, formatLocalDateTime } from '../data/format';
import { EFFECT_REVIEW_ITEMS, FindingItem, RolePerspective } from '../data/mockData';
import { FailureState, failureToastMessage, StateView } from '../components/StateView';
import { SageBadge, SageSegmentedControl } from '../components/ui';
import { useNavigate } from '../a11y/navigate';

interface Props {
  routeSearch?: string;
  refreshVersion?: number;
  activeRole?: RolePerspective;
  onRoleChange?: (role: RolePerspective) => void;
  l4AutoEffectSync?: boolean;
  onSelectFinding: (finding: FindingItem) => void;
  onActionUpdated?: () => void;
  onToast?: (msg: string) => void;
}

type EvalMode = 'deduct_comp' | 'self_trend' | 'simple_prepost';

const EVAL_MODES: { key: EvalMode; label: string; tip: string }[] = [
  {
    key: 'deduct_comp',
    label: '扣除竞品波动（推荐）',
    tip: '对照同期 10 款竞品中位走势，剔除大盘季节与平台流量波动，还原本次改良的净效果。',
  },
  {
    key: 'self_trend',
    label: '自身前后趋势',
    tip: '只观察本品在动作上线前后的每周连续变化，适合核查短期趋势拐点。',
  },
  {
    key: 'simple_prepost',
    label: '简单前后对比',
    tip: '直接比较动作上线前基线与上线后最新周期的指标差值，口径最直观。',
  },
];

const LIFECYCLE_STAGES = [
  { step: 1, label: '① 已交给专家' },
  { step: 2, label: '② 专家已确认方案' },
  { step: 3, label: '③ 改良已落地' },
  { step: 4, label: '④ +7/+21/+30 天口碑归因复检' },
];

function lifecycleStageFor(status: string): number {
  if (status === 'pending_handoff') return 1;
  if (status === 'app_in_progress') return 2;
  if (status === 'launched_waiting') return 3;
  return 4;
}

function formatTime(value: string | null | undefined): string {
  return formatLocalDateTime(value);
}

function formatActionStatusLabel(status: string, fallbackCn: string): string {
  if (status === 'pending_handoff') return '已派发 · 待专家接单';
  return fallbackCn;
}

function extractExpertLabel(a: LiveAction): string {
  const note = a.baseline_snapshot?.confirmed_cause_note || '';
  const m = note.match(/\[指定专家\]\s*([^\n\r]+)/);
  if (m && m[1].trim()) return m[1].trim();
  if (a.severity === 'P0') return '产品安全与客诉响应专家';
  if (a.item_type === 'action') return '商品卖点与内容策划专家';
  return '品控与产品改良专家';
}

export const ActionsPage: React.FC<Props> = ({
  routeSearch = '',
  refreshVersion = 0,
  activeRole = '老板',
  onRoleChange,
  l4AutoEffectSync = true,
  onSelectFinding,
  onActionUpdated,
  onToast,
}) => {
  const navigate = useNavigate();
  const [localVersion, setLocalVersion] = useState(0);
  const [overviewRes] = useResource(() => getOverview({ all: true }), [refreshVersion, localVersion]);
  const [actionsRes, reloadActions] = useResource(() => getActions(), [refreshVersion, localVersion]);
  const [selectedActionId, setSelectedActionId] = useState<string | null>(
    () => parseHashSearchParams(routeSearch).get('action_id')
  );
  const [selectedSampleId, setSelectedSampleId] = useState(EFFECT_REVIEW_ITEMS[0].id);
  const [showSampleDemo, setShowSampleDemo] = useState(false);
  const [evalMode, setEvalMode] = useState<EvalMode>('deduct_comp');
  const [statusFilter, setStatusFilter] = useState<'all' | 'in_progress' | 'launched' | 'closed'>('all');
  const [noteInput, setNoteInput] = useState('');
  const [busyAction, setBusyAction] = useState(false);

  const setupStage = overviewRes.state === 'ready' ? overviewRes.data.setup_stage : undefined;
  const isFirstUse = setupStage === 'not_started' || setupStage === 'collecting';
  const liveFindings = useMemo(
    () => (overviewRes.state === 'ready' && overviewRes.data.findings ? overviewRes.data.findings.map(findingFromApi) : []),
    [overviewRes]
  );

  const actionsData = actionsRes.state === 'ready' ? actionsRes.data : null;
  const liveActions: LiveAction[] = actionsData?.actions ?? [];
  const attribution = actionsData?.attribution;

  // Deep-link ?action_id= support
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

  useEffect(() => {
    if (filteredActions.length === 0) return;
    if (!selectedActionId || !filteredActions.some((a) => a.action_id === selectedActionId)) {
      setSelectedActionId(filteredActions[0].action_id);
    }
  }, [filteredActions, selectedActionId]);

  const activeAction =
    filteredActions.find((a) => a.action_id === selectedActionId) ?? filteredActions[0] ?? null;
  const activeAttr = activeAction?.action_attribution ?? actionsData?.selected_action_attribution ?? null;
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
      bumpSync();
      onToast?.('已追加补充说明到当前交接单，未重复建单。');
      return;
    }
    onToast?.(failureToastMessage(res.kind, '本次未能追加说明。'));
  };

  const launchedCount = liveActions.filter((a) =>
    ['launched_waiting', 'improved', 'ineffective', 'uncertain', 'relapsed'].includes(a.status)
  ).length;
  const pendingLaunchCount = liveActions.filter((a) =>
    ['pending_handoff', 'app_in_progress'].includes(a.status)
  ).length;
  const trackingCount = liveActions.filter((a) => a.status === 'launched_waiting').length;
  const improvedCount = liveActions.filter((a) => a.status === 'improved').length;
  const activeStage = activeAction ? lifecycleStageFor(activeAction.status) : 1;
  const activeEvalDef = EVAL_MODES.find((m) => m.key === evalMode) ?? EVAL_MODES[0];

  const kanbanBuckets = useMemo(() => {
    const stage1 = liveActions.filter((a) => a.status === 'pending_handoff');
    const stage2 = liveActions.filter((a) => a.status === 'app_in_progress');
    const stage3 = liveActions.filter((a) => a.status === 'launched_waiting');
    const stage4 = liveActions.filter((a) =>
      ['improved', 'ineffective', 'uncertain', 'relapsed', 'closed'].includes(a.status)
    );
    return [
      { key: 'stage1', title: '已交给专家', items: stage1, emptyCta: true },
      { key: 'stage2', title: '专家已确认方案', items: stage2, emptyCta: false },
      { key: 'stage3', title: '改良已落地', items: stage3, emptyCta: false },
      { key: 'stage4', title: '+7 / +21 / +30 天复检', items: stage4, emptyCta: false },
    ];
  }, [liveActions]);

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

  return (
    <div className="stack-md">
      <div className="page-header-compact" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">效果回看</h1>
          <p className="page-subtitle">
            追踪 Sage App 专家改良进度与 21 天口碑归因（接通自动回传前支持过渡期状态同步登记 · 不在工作台审批或发文）
          </p>
        </div>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          {onRoleChange && <RoleLensSwitcher activeRole={activeRole} onChange={onRoleChange} />}
          <span className="badge badge-neutral">累计 {liveActions.length} 项 · 已落地 {launchedCount} 项</span>
        </div>
      </div>

      {!l4AutoEffectSync && (
        <div
          className="card-subtle"
          role="status"
          data-testid="l4-auth-off-warning"
          style={{
            padding: '10px 14px',
            border: '1px solid var(--signal-stale-border)',
            background: 'var(--signal-stale-bg)',
            fontSize: 'var(--text-xs)',
            color: 'var(--signal-stale)',
          }}
        >
          提示：当前在右上角「Sage App 专家」关闭了 L4 自动效果回传，21 天口碑归因无法自动接收回执；请重新开启 L4 授权或在下方手动登记方案落地节点。
        </div>
      )}

      {actionsRes.state === 'failed' && (
        <FailureState kind={actionsRes.kind} what="效果回看数据" onRetry={reloadActions} variant="bar" />
      )}

      {isFirstUse ? (
        <StateView
          kind={setupStage === 'collecting' ? 'computing' : 'not_connected'}
          tag={setupStage === 'collecting' ? '收集中' : '未接入'}
          title={
            setupStage === 'collecting'
              ? '正在收集评论，暂无法绘制口碑归因曲线'
              : '还没有可回看的口碑归因曲线'
          }
          message="接入商品并将发现交给 Sage App 专家后，这里会按具体动作对应的商品与主题自动对比改前改后口碑变化。接入前不展示示例曲线。"
          actionLabel={setupStage === 'collecting' ? '查看建档进度' : '贴商品链接开始'}
          onAction={() => navigate('/onboarding')}
        />
      ) : (
        <>
          {/* 4-Column Phase KPI Band */}
          {actionsRes.state !== 'loading' && (
            <section className="kpi-pulse-grid" aria-label="改良闭环阶段统计">
              <div className="kpi-pulse-tile">
                <div className="kpi-pulse-head">
                  <span className="kpi-pulse-label">累计交接</span>
                  <SageBadge variant="neutral">全部</SageBadge>
                </div>
                <div className="kpi-pulse-value">{liveActions.length} 项</div>
                <div className="kpi-pulse-sub">工作区全部专家派单记录</div>
              </div>
              <div className="kpi-pulse-tile">
                <div className="kpi-pulse-head">
                  <span className="kpi-pulse-label">待落地</span>
                  <SageBadge variant={pendingLaunchCount > 0 ? 'amber' : 'neutral'}>推进中</SageBadge>
                </div>
                <div className="kpi-pulse-value">{pendingLaunchCount} 项</div>
                <div className="kpi-pulse-sub">已派发或专家方案确认中</div>
              </div>
              <div className="kpi-pulse-tile">
                <div className="kpi-pulse-head">
                  <span className="kpi-pulse-label">21 天追踪中</span>
                  <SageBadge variant={trackingCount > 0 ? 'verified' : 'neutral'}>观察期</SageBadge>
                </div>
                <div className="kpi-pulse-value">{trackingCount} 项</div>
                <div className="kpi-pulse-sub">已上线等待周期复检结果</div>
              </div>
              <div className="kpi-pulse-tile">
                <div className="kpi-pulse-head">
                  <span className="kpi-pulse-label">已改善</span>
                  <SageBadge variant={improvedCount > 0 ? 'verified' : 'neutral'}>复检闭环</SageBadge>
                </div>
                <div className="kpi-pulse-value">{improvedCount} 项</div>
                <div className="kpi-pulse-sub">累计已落地 {launchedCount} 项动作</div>
              </div>
            </section>
          )}

          {/* PRIMARY BLOCK: 4-Stage Kanban Board (Wireframe 07) */}
          <section className="stack-sm" aria-label="4 阶段效果回看看板" data-testid="actions-kanban-board">
            {actionsRes.state === 'loading' ? (
              <StateView kind="loading" skeletonRows={3} loadingLabel="正在读取交接动作与专项归因…" />
            ) : (
              <div className="kanban-4col">
                {kanbanBuckets.map((col) => (
                  <div key={col.key} className="kanban-col" data-kanban-stage={col.key}>
                    <div className="row-between">
                      <strong style={{ fontSize: 'var(--text-sm)' }}>{col.title}</strong>
                      <span className={`badge ${col.items.length > 0 ? 'badge-info' : 'badge-neutral'}`}>
                        {col.items.length}
                      </span>
                    </div>
                    {col.items.length === 0 ? (
                      <div className="kanban-col-empty">
                        {col.emptyCta ? (
                          <>
                            <span>暂无动作</span>
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => navigate('/workbench')}
                            >
                              从总览 P0 发起交接 →
                            </button>
                          </>
                        ) : (
                          <span>空</span>
                        )}
                      </div>
                    ) : (
                      <div className="stack-xs">
                        {col.items.map((a) => {
                          const selected = activeAction?.action_id === a.action_id;
                          const isRelapsed = Number(a.is_relapsed) === 1;
                          const baseRate = a.action_attribution?.before_rate_pct ?? a.baseline_snapshot?.baseline_rate_pct;
                          return (
                            <button
                              key={a.action_id}
                              type="button"
                              aria-pressed={selected}
                              data-testid="action-list-card"
                              data-action-id={a.action_id}
                              className="card card-clickable card-button"
                              style={{
                                padding: '8px 10px',
                                borderColor: selected
                                  ? 'var(--brand-primary)'
                                  : isRelapsed
                                    ? 'var(--status-danger-border)'
                                    : 'var(--border-hairline)',
                                background: selected ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                              }}
                              onClick={() => {
                                setStatusFilter('all');
                                setSelectedActionId(a.action_id);
                              }}
                            >
                              <div className="row-between" style={{ marginBottom: 4, gap: 4 }}>
                                <span className={`badge ${a.severity === 'P0' ? 'badge-danger' : 'badge-warning'}`}>
                                  {a.severity}
                                </span>
                                <span className="mono" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>{formatTime(a.created_at).slice(5)}</span>
                              </div>
                              <div style={{ fontWeight: 600, fontSize: 'var(--text-sm)', lineHeight: 1.4 }}>{a.title}</div>
                              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                                {extractExpertLabel(a)}
                                {baseRate != null ? ` · 基线 ${baseRate.toFixed(1)}%` : ''}
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* ACTIVE ACTION DETAIL PANEL (only when real actions exist) */}
          {liveActions.length > 0 && (
          <section className="stack-sm" aria-label="按具体交接动作回看效果">
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <strong style={{ fontSize: 'var(--text-sm)' }}>选中动作专项归因</strong>
              <div className="row" style={{ gap: 8, flexWrap: 'wrap' }} data-testid="actions-toolbar-controls">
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
                <SageSegmentedControl
                  ariaLabel="归因视角"
                  value={evalMode}
                  options={EVAL_MODES.map((m) => ({ value: m.key, label: m.label }))}
                  onChange={setEvalMode}
                />
              </div>
            </div>
            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }} data-testid="actions-eval-mode-tip">
              {activeEvalDef.label}：{activeEvalDef.tip}
            </div>

            {filteredActions.length === 0 ? (
              <StateView
                kind="empty"
                variant="inline"
                title="当前阶段筛选下暂无交接动作"
                message="可切换回「全部」查看本工作区的全部交接记录。"
                actionLabel="一键重置筛选"
                onAction={() => setStatusFilter('all')}
              />
            ) : (
              <div className="stack-md">
                {activeAction && activeAttr && (
                  <div className="card stack-md" aria-label="选中动作专项归因">
                    <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                      <div>
                        <div className="row" style={{ gap: 6, marginBottom: 4, flexWrap: 'wrap' }}>
                          <span className={`badge ${activeAction.severity === 'P0' ? 'badge-danger' : 'badge-info'}`}>
                            {activeAction.severity} · {formatActionStatusLabel(activeAction.status, activeAction.status_cn)}
                          </span>
                          <span className="badge badge-neutral">专项范围：{activeAttr.scope_label}</span>
                          {activeAction.baseline_snapshot?.quote_ids && (
                            <span className="badge badge-neutral">
                              打包原话：{activeAction.baseline_snapshot.quote_ids.length} 条
                            </span>
                          )}
                        </div>
                        <h3 style={{ margin: 0, fontSize: 'var(--text-md)' }}>{activeAction.title}</h3>
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                          交接时间：{formatTime(activeAction.created_at)}
                          {activeAction.launched_at ? ` · 落地时间：${formatTime(activeAction.launched_at)}` : ' · 尚未回传落地时间'}
                          {' · '}复检计划：{activeAction.retest_schedule_cn ?? '+7 / +21 / +30 天'}
                        </div>
                      </div>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={handleOpenActionFinding}
                      >
                        查看原话包 →
                      </button>
                    </div>

                    {/* 4-Stage Lifecycle Stepper */}
                    <nav aria-label="交接动作 4 阶段生命周期" data-testid="action-lifecycle-stepper">
                      <ol className="drawer-stepper">
                        {LIFECYCLE_STAGES.map((st) => {
                          const done =
                            st.step < activeStage ||
                            (st.step === 4 && activeAction.status === 'improved');
                          const current = st.step === activeStage && !done;
                          return (
                            <li
                              key={st.step}
                              className={`drawer-step ${done ? 'is-done' : current ? 'is-active' : ''}`}
                              aria-current={current ? 'step' : undefined}
                            >
                              <span className="drawer-step-label">{st.label}</span>
                              <span className="drawer-step-state">
                                {done ? '已完成' : current ? formatActionStatusLabel(activeAction.status, activeAction.status_cn) : '待推进'}
                              </span>
                            </li>
                          );
                        })}
                      </ol>
                    </nav>

                    {/* Lifecycle Progression Controls */}
                    {activeAction.status !== 'improved' && activeAction.status !== 'closed' && (
                      <div
                        className="row-between"
                        style={{
                          padding: '10px 14px',
                          gap: 8,
                          flexWrap: 'wrap',
                          borderRadius: 'var(--radius-md)',
                          background: '#F7F9FC',
                        }}
                        data-testid="action-lifecycle-controls"
                      >
                        <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                          <strong>过渡期状态同步登记（待 Sage App 回传接管 · 登记后同步刷新总览与卡片）：</strong>
                        </span>
                        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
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
                              标记方案已落地并启动 21 天追踪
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
                              登记复检结果：标记口碑改善
                            </button>
                          )}
                        </div>
                      </div>
                    )}

                    {/* Frozen baseline memo + inline supplemental note */}
                    <div className="card-subtle stack-xs" style={{ padding: '10px 12px', fontSize: 'var(--text-xs)' }}>
                      {activeAttr.baseline_snapshot?.confirmed_cause_note ? (
                        <div style={{ whiteSpace: 'pre-wrap', color: 'var(--ink-primary)' }}>
                          <strong>交接时冻结原因备注与追加记录：</strong>
                          {'\n'}
                          {activeAttr.baseline_snapshot.confirmed_cause_note}
                        </div>
                      ) : (
                        <div style={{ color: 'var(--ink-muted)' }}>
                          尚未填写原因备注；可在下方追加补充说明，直接归档到本交接单。
                        </div>
                      )}
                      <div className="row" style={{ gap: 6, marginTop: 4 }}>
                        <input
                          type="text"
                          className="slice-select"
                          aria-label="追加交接单补充说明"
                          value={noteInput}
                          onChange={(e) => setNoteInput(e.target.value)}
                          placeholder="追加补充说明或新原话进展（自动脱敏写入当前交接单）"
                          style={{ flex: 1, minWidth: 220 }}
                        />
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={busyAction}
                          onClick={() => void handleAppendNote(activeAction)}
                        >
                          追加补充说明
                        </button>
                      </div>
                    </div>

                    <div className="grid-3">
                      <div className="card-subtle">
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>改前冻结基线（公开同口径）</div>
                        <div className="mono" style={{ fontSize: 'var(--text-xl)', fontWeight: 700, color: 'var(--ink-primary)', marginTop: 4 }}>
                          {activeAttr.before_rate_pct !== null ? `${activeAttr.before_rate_pct.toFixed(1)}%` : '—'}
                        </div>
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                          公开样本 {activeAttr.before_samples} 条
                          {activeAction.baseline_snapshot?.baseline_avg_rating != null
                            ? ` · 基线星级 ${activeAction.baseline_snapshot.baseline_avg_rating.toFixed(2)}★`
                            : ''}
                          {activeAction.baseline_snapshot?.baseline_all_channel_rate_pct != null &&
                          activeAction.baseline_snapshot?.baseline_all_channel_samples !==
                            activeAction.baseline_snapshot?.baseline_public_samples
                            ? ` · 全渠道参考 ${activeAction.baseline_snapshot.baseline_all_channel_rate_pct.toFixed(2)}%（${activeAction.baseline_snapshot.baseline_all_channel_numerator ?? 0}/${activeAction.baseline_snapshot.baseline_all_channel_samples ?? 0}）`
                            : ''}
                        </div>
                      </div>
                      <div className="card-subtle">
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>改后最新表现</div>
                        <div className="mono" style={{ fontSize: 'var(--text-xl)', fontWeight: 700, color: 'var(--chart-blue-1)', marginTop: 4 }}>
                          {activeAttr.after_rate_pct !== null ? `${activeAttr.after_rate_pct.toFixed(1)}%` : '待落地复测'}
                        </div>
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                          {activeAttr.after_rate_pct !== null
                            ? `改后样本 ${activeAttr.after_samples} 条`
                            : `等待落地后新评价（当前改后样本 ${activeAttr.after_samples} 条）`}
                        </div>
                      </div>
                      <div className="card-subtle">
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                          {evalMode === 'deduct_comp' ? '扣除竞品波动净变化' : '自身变化幅度'}
                        </div>
                        <div
                          className="mono"
                          style={{
                            fontSize: 'var(--text-xl)',
                            fontWeight: 700,
                            marginTop: 4,
                            color:
                              (evalMode === 'deduct_comp' ? activeAttr.net_delta_pp : activeAttr.own_delta_pp) === null
                                ? 'var(--ink-muted)'
                                : ((evalMode === 'deduct_comp' ? activeAttr.net_delta_pp : activeAttr.own_delta_pp) ?? 0) <= 0
                                  ? 'var(--status-success)'
                                  : 'var(--status-danger)',
                          }}
                        >
                          {(() => {
                            const val = evalMode === 'deduct_comp' ? activeAttr.net_delta_pp : activeAttr.own_delta_pp;
                            if (val === null || val === undefined) return '待上线复测';
                            return `${val > 0 ? '+' : ''}${val.toFixed(1)}pp`;
                          })()}
                        </div>
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                          负面率下降（负值）代表改善
                        </div>
                      </div>
                    </div>

                    {activeAttr.caliber_note_cn && (
                      <div
                        className="card-subtle"
                        data-testid="action-caliber-note"
                        style={{ padding: '8px 12px', fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}
                      >
                        <strong>对比口径：</strong>
                        {activeAttr.caliber_note_cn}
                        {activeAttr.window_start && activeAttr.window_end
                          ? `（同步对比窗：${activeAttr.window_start} ~ ${activeAttr.window_end}）`
                          : ''}
                      </div>
                    )}

                    {activeAttr.has_live_series && activeAttr.series.length > 0 && (
                      <BeforeAfterEffectChart
                        title={`${activeAttr.metric_label} · 专项周度走势（公开评论同口径）`}
                        ownLabel="本品公开评论负面率"
                        controlLabel="10 款竞品公开评论对照"
                        unit="%"
                        series={activeAttr.series.map((pt) => ({
                          label: pt.label,
                          treatment: pt.treatment,
                          control: pt.control,
                          ownSamples: pt.own_samples,
                          controlSamples: pt.control_samples,
                          controlSmallSample: pt.control_small_sample,
                          controlPooled: pt.control_pooled,
                          isIntervention: pt.isIntervention,
                        }))}
                        showControl={evalMode === 'deduct_comp'}
                      />
                    )}

                    {activeAttr.private_channel_summary &&
                      (activeAttr.private_channel_summary.total_records ?? activeAttr.private_channel_summary.samples ?? 0) > 0 && (
                      <div
                        className="card-subtle"
                        data-testid="action-private-channel-ref"
                        style={{
                          padding: '10px 14px',
                          fontSize: 'var(--text-xs)',
                          color: 'var(--ink-secondary)',
                          border: '1px solid var(--border-steel-subtle)',
                          background: 'var(--primary-soft)',
                        }}
                      >
                        <strong>本品私有渠道参考（独立展示，不混入竞品公开对标）：</strong>
                        {activeAttr.private_channel_summary.note_cn}
                      </div>
                    )}

                    {/* Before vs After Quotes */}
                    <div className="grid-2">
                      <div className="stack-xs">
                        <strong style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                          改前典型原话（{activeAttr.before_quotes.length} 条）
                        </strong>
                        {activeAttr.before_quotes.length === 0 ? (
                          <div className="card-subtle" style={{ padding: 10, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                            暂无改前原话记录。
                          </div>
                        ) : (
                          activeAttr.before_quotes.map((q) => (
                            <div key={`pre-${q.voice_id}`} className="quote-card">
                              <div className="quote-meta">
                                <span>{q.platform_label} · {q.lang_cn}</span>
                                <span>{q.rating !== null ? `${q.rating}★ · ` : ''}{q.occurred_at}</span>
                              </div>
                              <p className="quote-original">{q.original}</p>
                              {q.zh && <p className="quote-zh">{q.zh}</p>}
                            </div>
                          ))
                        )}
                      </div>
                      <div className="stack-xs">
                        <strong style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                          改后最新原话（{activeAttr.after_quotes.length} 条）
                        </strong>
                        {activeAttr.after_quotes.length === 0 ? (
                          <div className="card-subtle" style={{ padding: 10, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                            待专家落地并收到新评论后，这里自动展示改后买家原话对照。
                          </div>
                        ) : (
                          activeAttr.after_quotes.map((q) => (
                            <div key={`post-${q.voice_id}`} className="quote-card" style={{ border: '1px solid var(--signal-verified-border)' }}>
                              <div className="quote-meta">
                                <span>{q.platform_label} · {q.lang_cn}</span>
                                <span>{q.rating !== null ? `${q.rating}★ · ` : ''}{q.occurred_at}</span>
                              </div>
                              <p className="quote-original">{q.original}</p>
                              {q.zh && <p className="quote-zh">{q.zh}</p>}
                            </div>
                          ))
                        )}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}
          </section>
          )}

          {/* SECONDARY BLOCK: Workspace overall reputation curve (demoted below 4-stage Kanban) */}
          <section className="card stack-sm" aria-label="本工作区整体口碑走势" data-testid="actions-reputation-curve" style={{ padding: '12px 14px' }}>
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <div>
                <strong style={{ fontSize: 'var(--text-sm)' }}>
                  本品 vs 10 款竞品中位 · 公开评论同口径周度正面口碑走势（真实数据）
                </strong>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                  {attribution?.caliber_note_cn || '本品与竞品均按公开评论同口径每周计算（空周留空不补齐，括号内标注单周样本量 n）。'}
                  {attribution?.window_start && attribution?.window_end
                    ? ` 近 ${workspaceSeries.length} 周同步窗口：${attribution.window_start} ~ ${attribution.window_end}${
                        attribution.window_own_samples != null ? `（本品 ${attribution.window_own_samples} 条）` : ''
                      }；`
                    : ' '}
                  全周期公开评论：本品正面占比{' '}
                  <strong>
                    {attribution?.own_positive_pct !== null && attribution?.own_positive_pct !== undefined
                      ? `${attribution.own_positive_pct.toFixed(1)}%`
                      : '样本不足'}
                  </strong>
                  {attribution?.own_samples
                    ? attribution.own_labeled_samples && attribution.own_labeled_samples !== attribution.own_samples
                      ? `（全量 ${attribution.own_samples} / 已打标 ${attribution.own_labeled_samples} 条）`
                      : `（样本 ${attribution.own_samples} 条）`
                    : ''}
                  ，10 款竞品中位{' '}
                  <strong>
                    {attribution?.control_positive_pct !== null && attribution?.control_positive_pct !== undefined
                      ? `${attribution.control_positive_pct.toFixed(1)}%`
                      : '暂无'}
                  </strong>
                  {attribution?.own_nps_estimate !== null && attribution?.own_nps_estimate !== undefined && (
                    <>
                      {' · '}估算 NPS <strong>{fmtNps(attribution.own_nps_estimate)}</strong>
                      {attribution.comp_nps_median !== null && attribution.comp_nps_median !== undefined
                        ? `（竞品中位 ${fmtNps(attribution.comp_nps_median)}）`
                        : ''}
                    </>
                  )}
                </div>
              </div>
            </div>

            {attribution?.has_live_series && workspaceSeries.length > 0 ? (
              <BeforeAfterEffectChart
                title="工作区周度正面口碑占比（公开评论同口径 · 本品 vs 10 款竞品中位）"
                ownLabel="本品公开评论正面占比"
                controlLabel="10 款竞品公开评论中位"
                unit="%"
                series={workspaceSeries}
                showControl={evalMode === 'deduct_comp'}
              />
            ) : (
              <StateView
                kind="empty"
                variant="inline"
                title="暂无可绘制的周度口碑数据"
                message="评论入库后会自动生成本品与 10 款竞品中位对照趋势曲线。"
              />
            )}

            {attribution?.private_channel_summary &&
              (attribution.private_channel_summary.total_records ?? attribution.private_channel_summary.samples ?? 0) > 0 && (
              <div
                className="card-subtle"
                data-testid="workspace-private-channel-ref"
                style={{
                  padding: '10px 14px',
                  fontSize: 'var(--text-xs)',
                  color: 'var(--ink-secondary)',
                  border: '1px solid var(--border-steel-subtle)',
                  background: 'var(--primary-soft)',
                }}
              >
                <strong>本品私有渠道独立参考（不混入上方公开对标）：</strong>
                {attribution.private_channel_summary.note_cn}
              </div>
            )}
          </section>

          {/* Optional collapsible sample preview — visually isolated with dashed rim */}
          <div
            className="card-subtle stack-sm"
            style={{ border: '1px dashed var(--border-strong)', background: 'var(--bg-surface)' }}
          >
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <div className="row" style={{ gap: 8 }}>
                <span className="sample-note">示例数据</span>
                <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                  想看专家执行落地后的 21 天完整归因回看样式？可手动展开示例，非本店数据。
                </span>
              </div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                aria-expanded={showSampleDemo}
                onClick={() => setShowSampleDemo((v) => !v)}
              >
                {showSampleDemo ? '收起归因示例' : '查看 21 天归因示例'}
              </button>
            </div>

            {showSampleDemo && (
              <div className="action-master-detail" style={{ marginTop: 8 }}>
                <div className="stack-sm" role="group" aria-label="示例归因案例">
                  {EFFECT_REVIEW_ITEMS.map((item) => {
                    const selected = item.id === activeSample.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        aria-pressed={selected}
                        className="card card-clickable card-button"
                        style={{
                          padding: 12,
                          borderColor: selected ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                          background: selected ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                        }}
                        onClick={() => setSelectedSampleId(item.id)}
                      >
                        <div className="row-between" style={{ marginBottom: 4 }}>
                          <span className="sample-note">示例数据</span>
                          <span className="badge badge-neutral">{item.appStatus}</span>
                        </div>
                        <div style={{ fontWeight: 700, fontSize: 'var(--text-xs)' }}>{item.title}</div>
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                          21天：{item.sentimentDelta21d} · {item.ratingBefore.toFixed(2)}★ → {item.ratingAfter.toFixed(2)}★
                        </div>
                      </button>
                    );
                  })}
                </div>
                <div className="card stack-sm">
                  <div className="row-between">
                    <strong style={{ fontSize: 'var(--text-sm)' }}>{activeSample.title}（示例）</strong>
                    <span className="sample-note">示例数据</span>
                  </div>
                  <BeforeAfterEffectChart
                    title="示例：21 天口碑归因走势"
                    series={activeSample.series}
                    showControl={evalMode === 'deduct_comp'}
                  />
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    复检计划：{activeSample.retestSchedule}
                  </div>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
};
