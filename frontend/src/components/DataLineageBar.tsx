import React from 'react';
import { DataLineageMeta } from '../api/client';

interface Props {
  lineage?: DataLineageMeta | null;
}

/**
 * PRD v1.2 【待定-01】:
 * Customer-facing workspaces run 100% on real connected data and NEVER show
 * a "calibrated vs real" toggle or internal development jargon.
 *
 * This strip returns null for all normal sessions. It only renders a plain-language
 * notice in non-production when explicitly opened with ?debug_preview=calibrated.
 */
export const DataLineageBar: React.FC<Props> = ({ lineage }) => {
  if (!lineage || !lineage.debug_preview_active) return null;

  return (
    <div
      className="card-subtle"
      role="status"
      aria-label="内部预览数据提示"
      data-testid="data-lineage-bar"
      data-mode="calibrated_debug"
      style={{
        padding: '10px 14px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 12,
        flexWrap: 'wrap',
        border: '1px solid var(--border-steel-subtle)',
        background: 'var(--primary-soft)',
      }}
    >
      <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        <span className="badge badge-info">预览模式</span>
        <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', lineHeight: 1.5 }}>
          {lineage.notice_cn || '当前为非生产环境扩展预览模式；正式工作区默认仅展示已接入的真实数据。'}
        </span>
      </div>
    </div>
  );
};
