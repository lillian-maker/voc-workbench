import React, { useEffect, useRef, useState } from 'react';
import { trackEvent } from '../api/events';
import { FindingItem } from '../data/mockData';
import { Dialog } from './Dialog';
import { LabelFeedback } from './LabelFeedback';

interface Props {
  finding: FindingItem | null;
  /** Page the drawer was opened from, as a stable analytics key. */
  sourcePage: string;
  onClose: () => void;
  onHandoff: (finding: FindingItem) => void;
}

export const FindingDrawer: React.FC<Props> = ({ finding, sourcePage, onClose, onHandoff }) => {
  const [langFilter, setLangFilter] = useState<string>('ALL');
  const [showTranslation, setShowTranslation] = useState(true);
  const trackedId = useRef<string | null>(null);

  useEffect(() => {
    setLangFilter('ALL');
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
  }, [finding?.id]);

  if (!finding) return null;

  const availableLangs = Array.from(new Set(finding.quotes.map((q) => q.lang).filter(Boolean)));
  const langOptions = ['ALL', ...availableLangs];
  const filteredQuotes =
    langFilter === 'ALL' ? finding.quotes : finding.quotes.filter((q) => q.lang === langFilter);

  return (
    <Dialog variant="drawer" onClose={onClose} labelledBy="finding-drawer-title">
        <div className="drawer-header">
          <div style={{ flex: 1 }}>
            <div className="row" style={{ gap: 8, marginBottom: 8 }}>
              {finding.isSafety && <span className="badge badge-danger">安全置顶 · P0</span>}
              {!finding.isSafety && (
                <span className={`badge ${finding.layer === 'urgent' ? 'badge-warning' : 'badge-info'}`}>
                  {finding.priority} · {finding.category}
                </span>
              )}
              <span className="badge badge-neutral">{finding.sku}</span>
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
                  {showTranslation && <p className="quote-zh">{q.zh}</p>}
                </div>
              ))}
            </div>
          </div>

          <LabelFeedback key={finding.id} claimId={finding.id} themeId={finding.themeId} />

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
