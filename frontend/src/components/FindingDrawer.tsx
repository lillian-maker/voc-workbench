import React, { useEffect, useRef, useState } from 'react';
import { postActionNote } from '../api/client';
import { FeedbackType, postEvent, trackEvent } from '../api/events';
import { FindingItem } from '../data/mockData';
import { TrendLineChart } from './Charts';
import { Dialog } from './Dialog';
import { InlineLabelCorrector } from './InlineLabelCorrector';
import { LabelFeedback } from './LabelFeedback';

interface Props {
  finding: FindingItem | null;
  /** Page the drawer was opened from, as a stable analytics key. */
  sourcePage: string;
  onClose: () => void;
  onNavigate?: (path: string) => void;
  onHandoff: (
    finding: FindingItem,
    confirmedCauseNote?: string,
    opts?: { forceDuplicate?: boolean; duplicateReason?: string }
  ) => void;
  onNoteAppended?: () => void;
  onCauseConfirmed?: (findingId: string) => void;
  onLabelCorrected?: () => void;
}

function fmtSubmittedAt(iso?: string | null): string {
  if (!iso) return '刚刚';
  return iso.replace('T', ' ').slice(5, 16);
}

type DrawerTab = 'summary' | 'quotes' | 'handoff';

const DRAWER_TABS: { key: DrawerTab; label: string }[] = [
  { key: 'summary', label: '① 结论与趋势' },
  { key: 'quotes', label: '② 原话核验' },
  { key: 'handoff', label: '③ 交接上下文' },
];

const WORKFLOW_STEPS = [
  { step: 1, label: '① 发现' },
  { step: 2, label: '② 确认原因' },
  { step: 3, label: '③ 交给 Sage App' },
  { step: 4, label: '④ 口碑回看' },
];

export const FindingDrawer: React.FC<Props> = ({
  finding,
  sourcePage,
  onClose,
  onNavigate,
  onHandoff,
  onNoteAppended,
  onCauseConfirmed,
  onLabelCorrected,
}) => {
  const [activeTab, setActiveTab] = useState<DrawerTab>('summary');
  const [langFilter, setLangFilter] = useState<string>('ALL');
  const [showTranslation, setShowTranslation] = useState(true);
  const [confirmedCause, setConfirmedCause] = useState(Boolean(finding?.causeConfirmed));
  const [confirmingQuick, setConfirmingQuick] = useState(false);
  const [causeNote, setCauseNote] = useState('');
  const [appendingNote, setAppendingNote] = useState(false);
  const [noteStatusMsg, setNoteStatusMsg] = useState<string | null>(null);
  const [showForceReopen, setShowForceReopen] = useState(false);
  const [duplicateReason, setDuplicateReason] = useState('');
  const trackedId = useRef<string | null>(null);
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  useEffect(() => {
    setActiveTab('summary');
    setLangFilter('ALL');
    setCauseNote('');
    setNoteStatusMsg(null);
    setShowForceReopen(false);
    setDuplicateReason('');
    setConfirmedCause(Boolean(finding?.causeConfirmed));
    if (!finding) {
      trackedId.current = null;
      return;
    }
    if (trackedId.current === finding.id) return;
    trackedId.current = finding.id;
    trackEvent('wb_evidence_drawer_open', {
      source_page: sourcePage,
      metric_name: finding.metric.rateLabel,
      evidence_count: finding.quotes.length,
      is_translated: showTranslation,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [finding?.id, finding?.causeConfirmed]);

  if (!finding) return null;

  const currentStep = Math.max(finding.workflowStep ?? 1, confirmedCause ? 2 : 1);
  const availableLangs = Array.from(new Set(finding.quotes.map((q) => q.lang).filter(Boolean)));
  const langOptions = ['ALL', ...availableLangs];
  const filteredQuotes =
    langFilter === 'ALL' ? finding.quotes : finding.quotes.filter((q) => q.lang === langFilter);
  const trend = finding.weeklyTrend ?? [];
  const counterQuotes = finding.counterQuotes ?? [];
  const sources = finding.sourceBreakdown ?? [];
  const subIssues = finding.subIssues ?? [];
  const compPainQuotes = finding.competitorPainQuotes ?? [];
  const isActiveHandedOff = finding.handoffState === 'in_progress' && Boolean(finding.activeAction);
  const isClosedImproved = finding.handoffState === 'closed_improved';

  const handleAppendNote = async () => {
    if (!finding.activeAction) return;
    const text = causeNote.trim();
    if (!text) {
      setNoteStatusMsg('请先填写需要补充的原话或说明。');
      return;
    }
    setAppendingNote(true);
    setNoteStatusMsg(null);
    const res = await postActionNote(finding.activeAction.action_id, text);
    setAppendingNote(false);
    if (res.live && res.data?.updated) {
      setCauseNote('');
      setNoteStatusMsg('已追加到当前交接单，未重复建单。');
      onNoteAppended?.();
      return;
    }
    setNoteStatusMsg('本次未能追加说明，请稍后重试。');
  };

  const handleFeedback = (type: FeedbackType) => {
    if (type === 'confirm_cause') {
      setConfirmedCause(true);
      onCauseConfirmed?.(finding.id);
    }
  };

  const handleQuickConfirm = async () => {
    setConfirmingQuick(true);
    const res = await postEvent('wb_label_feedback', {
      claim_id: finding.id,
      theme_id: finding.themeId,
      feedback_type: 'confirm_cause',
    });
    setConfirmingQuick(false);
    if (res.accepted) {
      setConfirmedCause(true);
      onCauseConfirmed?.(finding.id);
    }
  };

  const onTabKeyDown = (e: React.KeyboardEvent, idx: number) => {
    const last = DRAWER_TABS.length - 1;
    let next = -1;
    if (e.key === 'ArrowRight') next = idx === last ? 0 : idx + 1;
    else if (e.key === 'ArrowLeft') next = idx === 0 ? last : idx - 1;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = last;
    if (next < 0) return;
    e.preventDefault();
    const key = DRAWER_TABS[next].key;
    setActiveTab(key);
    tabRefs.current[key]?.focus();
  };

  return (
    <Dialog variant="drawer" onClose={onClose} labelledBy="finding-drawer-title">
      <div className="drawer-header">
        <div style={{ flex: 1 }}>
          <div className="row" style={{ gap: 8, marginBottom: 6, flexWrap: 'wrap' }}>
            {finding.isSafety ? (
              <span className="badge badge-danger">安全置顶 · P0</span>
            ) : (
              <span className={`badge ${finding.layer === 'urgent' ? 'badge-warning' : 'badge-info'}`}>
                {finding.priority} · {finding.category}
              </span>
            )}
            <span className="badge badge-neutral">{finding.sku}</span>
            {finding.actionStatusLabel && <span className="badge badge-info">{finding.actionStatusLabel}</span>}
          </div>
          <h2 id="finding-drawer-title" style={{ margin: 0, fontSize: 'var(--text-lg)', lineHeight: 1.4 }}>
            {finding.title}
          </h2>
          {finding.priorityReason && (
            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
              排序依据：{finding.priorityReason}
            </div>
          )}
        </div>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onClose} aria-label="关闭发现详情（Esc）">
          关闭
        </button>
      </div>

      {/* Pinned 4-step workflow bar + 3-tab navigation */}
      <div className="drawer-subbar">
        <nav aria-label="发现处理 4 步进度">
          <ol className="drawer-stepper">
            {WORKFLOW_STEPS.map((s) => {
              const done =
                s.step < currentStep ||
                (s.step === 2 && confirmedCause) ||
                (s.step === 4 && currentStep === 4 && finding.actionStatusLabel === '口碑已改善');
              const active = s.step === currentStep && !done;
              return (
                <li
                  key={s.step}
                  className={`drawer-step ${done ? 'is-done' : active ? 'is-active' : ''}`}
                  aria-current={active ? 'step' : undefined}
                >
                  <span className="drawer-step-label">{s.label}</span>
                  <span className="drawer-step-state">
                    {done
                      ? '已完成'
                      : active
                        ? s.step >= 3 && finding.actionStatusLabel
                          ? finding.actionStatusLabel
                          : '当前步骤'
                        : '待进行'}
                  </span>
                </li>
              );
            })}
          </ol>
        </nav>

        <div className="tabs-bar drawer-tabs" role="tablist" aria-label="发现核验分区">
          {DRAWER_TABS.map((t, idx) => (
            <button
              key={t.key}
              ref={(el) => {
                tabRefs.current[t.key] = el;
              }}
              id={`drawer-tab-${t.key}`}
              type="button"
              role="tab"
              aria-selected={activeTab === t.key}
              aria-controls="drawer-tabpanel"
              tabIndex={activeTab === t.key ? 0 : -1}
              className={`tab-btn ${activeTab === t.key ? 'active' : ''}`}
              onClick={() => setActiveTab(t.key)}
              onKeyDown={(e) => onTabKeyDown(e, idx)}
            >
              {t.key === 'quotes'
                ? `${t.label}（${finding.totalQuotesCount ?? finding.quotes.length}）`
                : t.label}
            </button>
          ))}
        </div>
      </div>

      <div id="drawer-tabpanel" role="tabpanel" aria-labelledby={`drawer-tab-${activeTab}`} className="drawer-body stack-md">
        {isActiveHandedOff && finding.activeAction && activeTab !== 'handoff' && (
          <div
            className="card-subtle row-between"
            role="status"
            style={{
              padding: '8px 12px',
              gap: 8,
              borderLeft: '4px solid var(--brand-primary)',
              flexWrap: 'wrap',
            }}
          >
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--chart-blue-6)', fontWeight: 600 }}>
              该议题已于 {fmtSubmittedAt(finding.activeAction.created_at)} 交给 {finding.handoffTarget}（进行中 · {finding.activeAction.status_cn}）
            </span>
            <div className="row" style={{ gap: 6 }}>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => {
                  setActiveTab('handoff');
                  window.setTimeout(() => document.getElementById('cause-note-input')?.focus(), 60);
                }}
              >
                补充新原话/追加说明 →
              </button>
            </div>
          </div>
        )}
        {activeTab === 'summary' && (
          <>
            <div>
              <div style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-muted)', marginBottom: 6 }}>
                洞察结论摘要
              </div>
              <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                {finding.summary}
              </p>
            </div>

            {subIssues.length > 0 && (
              <div>
                <div style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-muted)', marginBottom: 6 }}>
                  高频具体子问题拆解
                </div>
                <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                  {subIssues.map((si) => (
                    <span key={si.label} className="badge badge-info">
                      {si.label} · {si.count} 条
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div>
              <div style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-muted)', marginBottom: 6 }}>
                {finding.insufficientSample
                  ? '样本情况（当前样本不足，仅展示条数与原话，不出比例）'
                  : '核心指标拆解（分子 / 分母 / 95% 稳定区间 / 变化 / 基线）'}
              </div>
              <div className="tuple-strip">
                <div className="tuple-item">
                  <span className="tuple-label">{finding.metric.rateLabel}</span>
                  <span className="tuple-value" style={{ color: 'var(--chart-blue-1)', fontSize: 'var(--text-md)' }}>
                    {finding.insufficientSample ? '样本不足' : finding.metric.rate}
                  </span>
                </div>
                <div className="tuple-item">
                  <span className="tuple-label">{finding.insufficientSample ? '相关条数 / 总评价' : '分子 / 分母'}</span>
                  <span className="tuple-value">
                    {finding.metric.numerator} / {finding.metric.denominator}
                  </span>
                </div>
                {!finding.insufficientSample && (
                  <>
                    <div className="tuple-item">
                      <span className="tuple-label">95% 稳定区间</span>
                      <span className="tuple-value">{finding.metric.range95}</span>
                    </div>
                    <div className="tuple-item">
                      <span className="tuple-label">{finding.metric.deltaWindowLabel || '变化幅度'}</span>
                      <span className="tuple-value">{finding.metric.delta}</span>
                    </div>
                  </>
                )}
                <div className="tuple-item">
                  <span className="tuple-label">对照基线</span>
                  <span className="tuple-value" style={{ fontFamily: 'var(--font-sans)', fontWeight: 600 }}>
                    {finding.metric.baseline}
                  </span>
                </div>
              </div>
            </div>

            {/* PRD 9.2: 12-week trend chart */}
            {trend.length > 0 && (
              <div className="card-subtle" style={{ padding: 12 }}>
                <TrendLineChart
                  title={
                    finding.insufficientSample
                      ? '近 12 周相关原话条数趋势（样本不足，不展示占比）'
                      : '近 12 周提及占比趋势'
                  }
                  labels={trend.map((pt) => pt.label)}
                  values={trend.map((pt) => (finding.insufficientSample ? pt.numerator : pt.ratePct))}
                  unit={finding.insufficientSample ? '条' : '%'}
                />
              </div>
            )}

            {/* Quick top representative quote preview with jump to Tab 2 */}
            {finding.quotes.length > 0 && (
              <div className="stack-xs">
                <div className="row-between">
                  <span style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-muted)' }}>
                    代表原话预览（已匿名脱敏）
                  </span>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => setActiveTab('quotes')}
                  >
                    核验全部 {finding.totalQuotesCount ?? finding.quotes.length} 条与反面原话 →
                  </button>
                </div>
                <div className="quote-card">
                  <div className="quote-meta">
                    <span>
                      <strong>{finding.quotes[0].buyerTag}</strong> · {finding.quotes[0].platform} · {finding.quotes[0].langLabel}
                    </span>
                    <span>
                      {finding.quotes[0].rating !== null ? `${finding.quotes[0].rating}★` : '无星级'} · {finding.quotes[0].date}
                    </span>
                  </div>
                  <p className="quote-original">{finding.quotes[0].original}</p>
                  {finding.quotes[0].zh && (
                    <p className="quote-zh">
                      <span style={{ color: 'var(--ink-muted)', marginRight: 6 }}>[机器翻译]</span>
                      {finding.quotes[0].zh}
                    </p>
                  )}
                </div>
              </div>
            )}

            {/* Source breakdown & labeling method */}
            {(sources.length > 0 || finding.labelMethodNote) && (
              <div className="card-subtle row-between" style={{ padding: '8px 12px', fontSize: 'var(--text-xs)', flexWrap: 'wrap', gap: 8 }}>
                <span>
                  <strong>来源构成：</strong>
                  {sources.length > 0 ? sources.map((s) => `${s.labelCn} ${s.count} 条`).join(' · ') : '公开评论'}
                </span>
                <span style={{ color: 'var(--ink-muted)' }}>
                  <strong>打标方式：</strong>
                  {finding.labelMethodNote ?? '模型打标（已排除规则兜底，支持卖家直接纠正回写）'}
                </span>
              </div>
            )}

            <LabelFeedback key={finding.id} claimId={finding.id} themeId={finding.themeId} onSubmitted={handleFeedback} />
          </>
        )}

        {activeTab === 'quotes' && (
          <>
            <div>
              <div className="row-between" style={{ marginBottom: 10, flexWrap: 'wrap', gap: 8 }}>
                <span style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-muted)' }}>
                  多语种原始评论抽样（已匿名脱敏 · 支持逐条人工纠错并实时重算指标）
                </span>
                <div className="row" style={{ gap: 8 }}>
                  <div className="segmented" role="group" aria-label="按语种筛选原话">
                    {langOptions.map((code) => (
                      <button
                        key={code}
                        type="button"
                        className={`segmented-btn ${langFilter === code ? 'active' : ''}`}
                        aria-pressed={langFilter === code}
                        style={{ padding: '2px 8px', fontSize: 12 }}
                        onClick={() => setLangFilter(code)}
                      >
                        {code === 'ALL' ? '全部' : code}
                      </button>
                    ))}
                  </div>
                  <label className="check-label" style={{ fontSize: 12, color: 'var(--ink-muted)' }}>
                    <input
                      type="checkbox"
                      checked={showTranslation}
                      onChange={(e) => setShowTranslation(e.target.checked)}
                      style={{ accentColor: 'var(--chart-blue-1)' }}
                    />
                    中文对照
                  </label>
                </div>
              </div>

              <div className="stack-sm">
                {filteredQuotes.map((q) => (
                  <div key={q.id} className="quote-card">
                    <div className="quote-meta">
                      <span>
                        <strong>{q.buyerTag}</strong> · {q.platform} · {q.langLabel}
                      </span>
                      <span>
                        {q.rating !== null ? (
                          <>
                            <span aria-hidden="true">
                              {'★'.repeat(q.rating)}
                              {'☆'.repeat(Math.max(0, 5 - q.rating))}
                            </span>
                            <span className="sr-only">{q.rating} 星</span>
                          </>
                        ) : (
                          <span>无星级</span>
                        )}{' '}
                        · {q.date}
                      </span>
                    </div>
                    <p className="quote-original">{q.original}</p>
                    {showTranslation && q.zh && (
                      <p className="quote-zh">
                        <span style={{ color: 'var(--ink-muted)', marginRight: 6 }}>[机器翻译]</span>
                        {q.zh}
                      </p>
                    )}
                    {!finding.isSample && (
                      <InlineLabelCorrector
                        voiceId={q.id}
                        currentThemeId={finding.themeId}
                        currentSentiment={finding.layer === 'urgent' ? 'negative' : 'positive'}
                        claimId={finding.id}
                        onCorrected={() => onLabelCorrected?.()}
                      />
                    )}
                  </div>
                ))}
              </div>
            </div>

            {compPainQuotes.length > 0 && (
              <section aria-label="竞品短板对照原话">
                <div style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--status-warning)', marginBottom: 8 }}>
                  竞品短板原话（竞品中位负面率 {finding.competitorPainRatePct?.toFixed(1)}% · 可用于主图对比反击）
                </div>
                <div className="stack-sm">
                  {compPainQuotes.map((q) => (
                    <div key={`comp-${q.id}`} className="quote-card" style={{ borderLeft: '3px solid var(--status-warning)' }}>
                      <div className="quote-meta">
                        <span>
                          <strong>{q.sku}</strong> · {q.platform} · {q.langLabel}
                        </span>
                        <span>{q.rating !== null ? `${q.rating}★` : '无星级'} · {q.date}</span>
                      </div>
                      <p className="quote-original">{q.original}</p>
                      {showTranslation && q.zh && (
                        <p className="quote-zh">
                          <span style={{ color: 'var(--ink-muted)', marginRight: 6 }}>[机器翻译]</span>
                          {q.zh}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            )}

            {/* PRD 9.3 N12: Counter-quotes for balanced judgement */}
            <section aria-label="反面原话">
              <div style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-muted)', marginBottom: 8 }}>
                反面原话（相反看法 · 辅助平衡判断）
              </div>
              {counterQuotes.length === 0 ? (
                <div className="card-subtle" style={{ padding: 10, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  该商品当前暂无相反情绪原话。
                </div>
              ) : (
                <div className="stack-sm">
                  {counterQuotes.map((q) => (
                    <div key={`counter-${q.id}`} className="quote-card" style={{ borderLeft: '3px solid var(--chart-blue-3)' }}>
                      <div className="quote-meta">
                        <span>
                          <strong>{q.buyerTag}</strong> · {q.platform} · {q.langLabel}
                          {q.relationNote ? ` · ${q.relationNote}` : ''}
                        </span>
                        <span>
                          {q.rating !== null ? `${q.rating}★` : '无星级'} · {q.date}
                        </span>
                      </div>
                      <p className="quote-original">{q.original}</p>
                      {showTranslation && q.zh && (
                        <p className="quote-zh">
                          <span style={{ color: 'var(--ink-muted)', marginRight: 6 }}>[机器翻译]</span>
                          {q.zh}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>
          </>
        )}

        {activeTab === 'handoff' && (
          <>
            {isActiveHandedOff && finding.activeAction ? (
              <div
                className="card-subtle stack-sm"
                role="region"
                aria-label="已交接防重提示"
                style={{ borderLeft: '4px solid var(--brand-primary)' }}
              >
                <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <strong style={{ fontSize: 'var(--text-sm)', color: 'var(--chart-blue-6)' }}>
                    该议题已于 {fmtSubmittedAt(finding.activeAction.created_at)} 交给 {finding.handoffTarget}（进行中 · {finding.activeAction.status_cn}）
                  </strong>
                  <span className="badge badge-info">防重拦截 · 进行中</span>
                </div>
                <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                  同一议题已有进行中的交接单，禁止直接重复建单。你可以前往效果回看跟踪进展，或在下方为该交接单补充新原话与排查说明。
                </p>
                <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => onNavigate?.('/actions')}
                  >
                    前往效果回看查看进度
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ border: '1px solid var(--border-hairline)' }}
                    onClick={() => setShowForceReopen((v) => !v)}
                  >
                    {showForceReopen ? '收起重新发起选项' : '仍需重新发起新交接单…'}
                  </button>
                </div>

                {showForceReopen && (
                  <div className="card stack-xs" style={{ padding: 12, marginTop: 4 }}>
                    <label htmlFor="reopen-reason-input" style={{ fontSize: 'var(--text-xs)', fontWeight: 600 }}>
                      二次确认：请填写重新发起新交接单的原因（例如新批次/新站点突发）
                    </label>
                    <input
                      id="reopen-reason-input"
                      type="text"
                      value={duplicateReason}
                      onChange={(e) => setDuplicateReason(e.target.value)}
                      placeholder="例如：欧洲站新批次出现同类故障，需单独建单跟进"
                      style={{
                        width: '100%',
                        padding: '6px 10px',
                        borderRadius: 'var(--radius-sm)',
                        border: '1px solid var(--border-control)',
                        fontSize: 'var(--text-xs)',
                      }}
                    />
                    <div>
                      <button
                        type="button"
                        className="btn btn-danger-outline btn-sm"
                        disabled={!duplicateReason.trim()}
                        onClick={() =>
                          onHandoff(finding, causeNote.trim() || undefined, {
                            forceDuplicate: true,
                            duplicateReason: duplicateReason.trim(),
                          })
                        }
                      >
                        确认重新发起交接
                      </button>
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="card-subtle stack-sm">
                <strong style={{ fontSize: 'var(--text-sm)' }}>将冻结并交给专家的基线快照</strong>
                <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                  点击底部「打包交给专家」时，系统会自动冻结当前比例（{finding.insufficientSample ? '样本不足' : finding.metric.rate}，{finding.metric.numerator}/{finding.metric.denominator}）与代表原话编号，用于上线后 21 天及周期复检的准确归因对比。
                </p>
                <div className="row" style={{ gap: 8, flexWrap: 'wrap', fontSize: 'var(--text-xs)' }}>
                  <span className="badge badge-info">推荐专家：{finding.handoffTarget}</span>
                  <span className="badge badge-neutral">优先级：{finding.priority}</span>
                  <span className="badge badge-neutral">附带原话：{Math.min(finding.quotes.length, 5)} 条</span>
                </div>
              </div>
            )}

            <div className="stack-xs">
              <label htmlFor="cause-note-input" style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>
                {isActiveHandedOff
                  ? '补充新原话/追加说明（写入当前交接单并自动脱敏，不重复建单）：'
                  : '补充原因核实备注（可选，随交接包发给专家并自动脱敏）：'}
              </label>
              <textarea
                id="cause-note-input"
                rows={3}
                value={causeNote}
                onChange={(e) => {
                  setCauseNote(e.target.value);
                  if (noteStatusMsg) setNoteStatusMsg(null);
                }}
                placeholder={
                  isActiveHandedOff
                    ? '例如：新增德站 2 条原话反馈，建议专家一并核查欧规温控探头'
                    : '例如：已核对工厂 11 月来料批次，确认硅胶垫圈硬度偏软导致倾斜渗漏'
                }
                style={{
                  width: '100%',
                  padding: 10,
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--border-control)',
                  fontFamily: 'var(--font-sans)',
                  fontSize: 'var(--text-sm)',
                }}
              />
              {isActiveHandedOff && (
                <div className="row" style={{ gap: 8, alignItems: 'center' }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={appendingNote}
                    onClick={() => void handleAppendNote()}
                  >
                    {appendingNote ? '提交中…' : '补充新原话/追加说明'}
                  </button>
                  {noteStatusMsg && (
                    <span role="status" style={{ fontSize: 'var(--text-xs)', color: 'var(--chart-blue-6)' }}>
                      {noteStatusMsg}
                    </span>
                  )}
                </div>
              )}
            </div>

            <div className="card-subtle" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
              <strong>边界说明：</strong>
              打包操作会将上述脱敏原话与指标包推送至 Sage App 的「{finding.handoffTarget}」，由专家在 App 内完成方案起草与审批；本工作台不生成草稿，也不直接执行对外操作。
            </div>
          </>
        )}
      </div>

      <div className="drawer-footer">
        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          {!confirmedCause && !finding.isSample ? (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={confirmingQuick}
              onClick={() => void handleQuickConfirm()}
            >
              {confirmingQuick ? '记录中…' : '标记已核实'}
            </button>
          ) : (
            <span className="badge badge-success">原因已确认</span>
          )}
          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
            {isActiveHandedOff
              ? `已交给：${finding.handoffTarget}（${finding.activeAction?.status_cn}）`
              : isClosedImproved
                ? `已闭环：${finding.handoffTarget}`
                : `交给：${finding.handoffTarget}`}
          </span>
        </div>

        {isActiveHandedOff ? (
          <div className="row" style={{ gap: 8 }}>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => {
                setActiveTab('handoff');
                window.setTimeout(() => document.getElementById('cause-note-input')?.focus(), 60);
              }}
            >
              补充新原话/追加说明
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => onNavigate?.('/actions')}
            >
              前往效果回看查看进度
            </button>
          </div>
        ) : (
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => onHandoff(finding, causeNote.trim() || undefined)}
          >
            打包交给专家
          </button>
        )}
      </div>
    </Dialog>
  );
};
