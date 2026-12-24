import React from 'react';
import { RolePerspective, ROLES } from '../data/mockData';
import { SageSegmentedControl } from './ui/SageSegmentedControl';

const ROLE_OPTIONS = ROLES.map((r) => ({ value: r, label: r }));

interface Props {
  activeRole: RolePerspective;
  onChange: (role: RolePerspective) => void;
  compact?: boolean;
}

/**
 * Interactive 5-role perspective switcher shared across sub-pages so users can
 * switch perspectives anywhere without losing context across route transitions.
 */
export const RoleLensSwitcher: React.FC<Props> = ({ activeRole, onChange }) => (
  <SageSegmentedControl
    options={ROLE_OPTIONS}
    value={activeRole}
    onChange={onChange}
    ariaLabel="视角切换"
    dataTestId="global-role-switcher"
  />
);
