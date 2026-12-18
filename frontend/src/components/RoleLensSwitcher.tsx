import React from 'react';
import { RolePerspective, ROLES } from '../data/mockData';

interface Props {
  activeRole: RolePerspective;
  onChange: (role: RolePerspective) => void;
  compact?: boolean;
}

/**
 * Interactive 5-role perspective switcher shared across sub-pages so users can
 * switch perspectives anywhere without losing context across route transitions.
 */
export const RoleLensSwitcher: React.FC<Props> = ({ activeRole, onChange, compact = true }) => (
  <div
    className="row"
    style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}
    data-testid="global-role-switcher"
  >
    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', fontWeight: 600 }}>视角</span>
    <div className="segmented" role="group" aria-label="视角切换">
      {ROLES.map((role) => (
        <button
          key={role}
          type="button"
          className={`segmented-btn ${activeRole === role ? 'active' : ''}`}
          aria-pressed={activeRole === role}
          style={compact ? { padding: '2px 9px', fontSize: 12, minHeight: 26 } : undefined}
          onClick={() => onChange(role)}
        >
          {role}
        </button>
      ))}
    </div>
  </div>
);
