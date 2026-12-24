import React, { useEffect } from 'react';
import { ISOLATED_SAMPLE_PREVIEWS, IsolatedSamplePreview } from '../config/workbenchConfig';

interface Props {
  previewKey: IsolatedSamplePreview['key'] | null;
  onClose: () => void;
  onGoConnect?: () => void;
}

/**
 * Isolated sample-effect preview modal for unconnected high-order modules (PRD v1.2 【待定-01】).
 * Always clearly labeled as WarmSprout sample data that never mixes into real workspace KPIs.
 */
export const SamplePreviewModal: React.FC<Props> = ({ previewKey, onClose, onGoConnect }) => {
  useEffect(() => {
    if (!previewKey) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [previewKey, onClose]);

  if (!previewKey) return null;
  const spec = ISOLATED_SAMPLE_PREVIEWS[previewKey];
  if (!spec) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="sample-preview-modal-title"
      data-testid="sample-preview-modal"
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 1200,
        background: 'rgba(15, 23, 42, 0.42)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 16,
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className="card stack"
        style={{
          width: 'min(580px, 100%)',
          maxHeight: '86vh',
          overflowY: 'auto',
          gap: 14,
          background: 'var(--bg-surface)',
          padding: 20,
        }}
      >
        <div className="row-between" style={{ alignItems: 'flex-start', gap: 12 }}>
          <div className="stack" style={{ gap: 6 }}>
            <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
              <span className="badge badge-info">{spec.badge}</span>
            </div>
            <h3 id="sample-preview-modal-title" style={{ margin: 0, fontSize: 'var(--text-base)' }}>
              {spec.title}
            </h3>
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onClose}
            aria-label="关闭示例预览"
            style={{ flexShrink: 0 }}
          >
            关闭
          </button>
        </div>

        <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)', lineHeight: 1.6 }}>
          {spec.summary}
        </p>

        <div className="stack" style={{ gap: 8 }}>
          {spec.highlights.map((hl) => (
            <div
              key={hl.label}
              className="card-subtle"
              style={{ padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 4 }}
            >
              <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                <span style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-secondary)' }}>
                  {hl.label}
                </span>
                <span style={{ fontSize: 'var(--text-sm)', fontWeight: 600, color: 'var(--ink-primary)' }}>
                  {hl.value}
                </span>
              </div>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', lineHeight: 1.5 }}>
                {hl.note}
              </div>
            </div>
          ))}
        </div>

        <div
          className="card-subtle"
          style={{
            padding: '10px 14px',
            border: '1px solid var(--border-steel-subtle)',
            background: 'var(--primary-soft)',
            fontSize: 'var(--text-xs)',
            color: 'var(--ink-secondary)',
          }}
        >
          {spec.connectHint}
        </div>

        <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
            知道了
          </button>
          {onGoConnect && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => {
                onClose();
                onGoConnect();
              }}
            >
              去连接数据源 →
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
