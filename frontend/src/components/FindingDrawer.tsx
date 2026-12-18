import React, { useEffect, useRef, useState } from 'react';
import { FeedbackType, trackEvent } from '../api/events';
import { FindingItem } from '../data/mockData';
import { TrendLineChart } from './Charts';
import { Dialog } from './Dialog';
import { LabelFeedback } from './LabelFeedback';

interface Props {
  finding: FindingItem | null;
  /** Page the drawer was opened from, as a stable analytics key. */
  sourcePage: string;
  onClose: () => void;
  onHandoff: (finding: FindingItem) => void;
  onCauseConfirmed?: (findingId: string) => void;
}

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
  onHandoff,
  onCauseConfirmed,
}) => {
  const [langFilter, setLangFilter] = useState<string>('ALL');
  const [showTranslation, setShowTranslation] = useState(true);
  const [confirmedCause, setConfirmedCause] = useState(Boolean(finding?.causeConfirmed));
  const trackedId = useRef<string | null>(null);

  useEffect(() => {
    setLangFilter('ALL');
    setConfirmedCause(Boolean(finding?.causeConfirmed));
    // The ref survives StrictMode's double effect run, so one opening sends one event.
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
    // Only a new finding counts as a new opening.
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

  const handleFeedback = (type: FeedbackType) => {
    if (type === 'confirm_cause') {
      setConfirmedCause(true);
      onCauseConfirmed?.(finding.id);
    }
  };

  return (
    <Dialog variant="drawer" onClose={onClose} labelledBy="finding-drawer-title">
      <div className="drawer-header">
        <div style={{ flex: 1 }}>
          <div className="row" style={{ gap: 8, marginBottom: 8, flexWrap: 'wrap' }}>
            {finding.isSafety && <span className="badge badge-danger">安全置顶 · P0</span>}
            {!finding.isSafety && (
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
        </div>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onClose} aria-label="关闭发现详情（Esc）">
          关闭
        </button>
      </div>

      <div className="drawer-body stack-md">
        {/* PRD 9.2: 4-step progress bar */}
        <nav aria-label="发现处理 4 步进度">
          <ol className="drawer-stepper">
            {WORKFLOW_STEPS.map((s) => {
              const done =
                s.step < currentStep ||
                (s.step === 2 && confirmedCause) ||
                (s.step === 4 && currentStep === 4 && finding.actionStatusLabel === '已改善');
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
                        ? (s.step >= 3 && finding.actionStatusLabel ? finding.actionStatusLabel : '当前步骤')
                        : '待进行'}
                  </span>
                </li>
              );
            })}
          </ol>
        </nav>

        <div>
          <div style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-muted)', marginBottom: 6 }}>
            洞察结论摘要
          </div>
          <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
            {finding.summary}
          </p>
        </div>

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
                  <span className="tuple-label">变化幅度</span>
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

        <div>
          <div className="row-between" style={{ marginBottom: 10 }}>
            <span style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-muted)' }}>
              多语种原始评论抽样（已匿名脱敏）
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
              </div>
            ))}
          </div>
        </div>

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

        {/* PRD 9.3 N12: Source breakdown & labeling method */}
        {(sources.length > 0 || finding.labelMethodNote) && (
          <div className="card-subtle row-between" style={{ padding: '8px 12px', fontSize: 'var(--text-xs)', flexWrap: 'wrap', gap: 8 }}>
            <span>
              <strong>来源构成：</strong>
              {sources.length > 0 ? sources.map((s) => `${s.labelCn} ${s.count} 条`).join(' · ') : '公开评论'}
            </span>
            <span style={{ color: 'var(--ink-muted)' }}>
              <strong>打标方式：</strong>
              {finding.labelMethodNote ?? '模型打标（已排除规则兜底，支持卖家纠正）'}
            </span>
          </div>
        )}

        <LabelFeedback key={finding.id} claimId={finding.id} themeId={finding.themeId} onSubmitted={handleFeedback} />

        <div className="card-subtle" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
          <strong>边界说明：</strong>
          打包操作会将上述脱敏原话与指标包推送至 Sage App 的「{finding.handoffTarget}」，由专家在 App 内完成方案起草与审批；本工作台不生成草稿，也不直接执行对外操作。
        </div>
      </div>

      <div className="drawer-footer">
        <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
          推荐接收方：{finding.handoffTarget}
        </span>
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => onHandoff(finding)}
        >
          打包交给 Sage App 的专家
        </button>
      </div>
    </Dialog>
  );
};
