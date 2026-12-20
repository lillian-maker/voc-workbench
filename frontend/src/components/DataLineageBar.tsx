import React from 'react';
import { DataLineageMeta, DataMode } from '../api/client';

interface Props {
  lineage?: DataLineageMeta | null;
  dataMode?: DataMode;
  onChangeMode?: (next: DataMode) => void;
}

/**
 * Honest data-lineage transparency strip.
 * Renders nothing for purely empirical workspaces or WarmSprout demo (has_calibrated_derived === false).
 * When calibrated/derived preview tables exist alongside empirical real data, lets the user
 * see the exact boundary and switch between full functional preview and 100% empirical-only mode.
 */
export const DataLineageBar: React.FC<Props> = ({ lineage, dataMode, onChangeMode }) => {
  if (!lineage || !lineage.has_calibrated_derived) return null;
  const activeMode: DataMode = dataMode ?? lineage.active_mode ?? 'full';
  const isRealOnly = activeMode === 'real_only';

  return (
    <div
      className="card-subtle"
      role="region"
      aria-label="数据来源构成与口径切换"
      data-testid="data-lineage-bar"
      data-mode={activeMode}
      style={{
        padding: '10px 14px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 12,
        flexWrap: 'wrap',
        borderLeft: `4px solid ${isRealOnly ? 'var(--status-success)' : 'var(--status-warning)'}`,
      }}
    >
      <div className="row" style={{ gap: 8, flex: '1 1 380px', minWidth: 0, flexWrap: 'wrap', alignItems: 'center' }}>
        <span className={`badge ${isRealOnly ? 'badge-success' : 'badge-warning'}`}>
          {isRealOnly ? '100% 纯真实数据' : '含推算校准表'}
        </span>
        <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', lineHeight: 1.5 }}>
          {lineage.notice_cn}
        </span>
      </div>

      {onChangeMode && (
        <div className="segmented" role="group" aria-label="切换数据口径模式" style={{ flexShrink: 0 }}>
          <button
            type="button"
            data-testid="data-mode-full"
            aria-pressed={!isRealOnly}
            className={`segmented-btn ${!isRealOnly ? 'active' : ''}`}
            style={{ minHeight: 28 }}
            onClick={() => onChangeMode('full')}
          >
            完整功能演示（含推算表）
          </button>
          <button
            type="button"
            data-testid="data-mode-real-only"
            aria-pressed={isRealOnly}
            className={`segmented-btn ${isRealOnly ? 'active' : ''}`}
            style={{ minHeight: 28 }}
            onClick={() => onChangeMode('real_only')}
          >
            纯真实数据模式（{lineage.empirical_voices_count.toLocaleString()} 条）
          </button>
        </div>
      )}
    </div>
  );
};
