import React from 'react';
import { ISOLATED_SAMPLE_PREVIEWS, IsolatedSamplePreview } from '../config/workbenchConfig';
import { Dialog } from './Dialog';
import { SageBadge, SageButton } from './ui';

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
  if (!previewKey) return null;
  const spec = ISOLATED_SAMPLE_PREVIEWS[previewKey];
  if (!spec) return null;

  return (
    <Dialog onClose={onClose} labelledBy="sample-preview-modal-title" variant="modal">
      <div
        data-testid="sample-preview-modal"
        className="stack"
        style={{ gap: 14, padding: 24 }}
      >
        <div className="row-between" style={{ alignItems: 'flex-start', gap: 12 }}>
          <div className="stack" style={{ gap: 6 }}>
            <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
              <SageBadge variant="neutral">{spec.badge}</SageBadge>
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
            style={{ flexShrink: 0, width: 32, height: 32, padding: 0, borderRadius: 'var(--radius-sm)' }}
          >
            ×
          </button>
        </div>

        <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)', lineHeight: 1.6 }}>
          {spec.summary}
        </p>

        <div className="stack" style={{ gap: 8 }}>
          {spec.highlights.map((hl) => (
            <div
              key={hl.label}
              style={{
                padding: '12px 14px',
                borderRadius: 'var(--radius-md)',
                background: 'var(--bg-subtle, #F7F9FC)',
                display: 'flex',
                flexDirection: 'column',
                gap: 4,
              }}
            >
              <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                <span style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-secondary)' }}>
                  {hl.label}
                </span>
                <span style={{ fontSize: 'var(--text-sm)', fontWeight: 600, color: 'var(--ink-primary)', fontVariantNumeric: 'tabular-nums' }}>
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
          style={{
            padding: '10px 14px',
            borderRadius: 'var(--radius-md)',
            border: '1px solid var(--border-steel-subtle)',
            background: 'var(--primary-soft)',
            fontSize: 'var(--text-xs)',
            color: 'var(--ink-secondary)',
          }}
        >
          {spec.connectHint}
        </div>

        <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
          <SageButton variant="secondary" size="sm" onClick={onClose}>
            知道了
          </SageButton>
          {onGoConnect && (
            <SageButton
              variant="primary"
              size="sm"
              onClick={() => {
                onClose();
                onGoConnect();
              }}
            >
              去连接数据源 →
            </SageButton>
          )}
        </div>
      </div>
    </Dialog>
  );
};
