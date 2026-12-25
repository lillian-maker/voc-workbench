import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AvailableFilters,
  isPrivateSourceDomain,
  SliceFilters,
} from '../api/client';
import { localizeDomainCn } from '../config/workbenchConfig';
import { RolePerspective } from '../data/mockData';
import type { RbacIdentity } from './TopNav';
import { SageCheckbox, SageSelect, SageSelectOption } from './ui';

export interface WorkspaceFilterToolsProps {
  activeRole: RolePerspective;
  rbacIdentity: RbacIdentity;
  onRoleChange: (next: RolePerspective) => void;
  filters: SliceFilters;
  onFiltersChange: (next: SliceFilters) => void;
  availableFilters?: AvailableFilters;
  vineExcludedCount?: number;
  showAddMonitor?: boolean;
  onAddMonitor?: () => void;
}

const TIME_WINDOW_OPTIONS: readonly SageSelectOption[] = [
  { value: '', label: '全部时间' },
  { value: '30', label: '近 30 天' },
  { value: '90', label: '近 90 天' },
  { value: '180', label: '近 180 天' },
];

export const WorkspaceFilterTools: React.FC<WorkspaceFilterToolsProps> = ({
  filters,
  onFiltersChange,
  availableFilters,
  vineExcludedCount = 0,
  showAddMonitor = false,
  onAddMonitor,
}) => {
  const [filterOpen, setFilterOpen] = useState(false);
  const filterRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!filterOpen) return undefined;
    const onPointerDown = (ev: MouseEvent) => {
      if (filterRef.current && !filterRef.current.contains(ev.target as Node)) {
        setFilterOpen(false);
      }
    };
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') setFilterOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [filterOpen]);

  const countries = availableFilters?.countries ?? [];
  const sources = availableFilters?.sources ?? [];
  const countryOptions = useMemo<SageSelectOption[]>(() => {
    const allLabel = countries.length > 0 ? `全部 ${countries.length} 站` : '全部站点';
    return [{ value: '', label: allLabel }, ...countries.map((c) => ({ value: c, label: `${c} 站` }))];
  }, [countries]);

  const sourceOptions = useMemo<SageSelectOption[]>(() => {
    const pub = sources.filter((s) => !isPrivateSourceDomain(s.domain));
    const priv = sources.filter((s) => isPrivateSourceDomain(s.domain));
    const privSum = priv.reduce((acc, s) => acc + s.count, 0);
    const out: SageSelectOption[] = [{ value: '', label: '全部渠道' }];
    for (const s of pub) {
      out.push({ value: s.domain, label: `${s.label_cn || localizeDomainCn(s.domain)} (${s.count})` });
    }
    if (privSum > 0) {
      out.push({ value: 'private_all', label: `全部私有渠道 (${privSum})` });
    }
    for (const s of priv) {
      out.push({ value: s.domain, label: `${s.label_cn || localizeDomainCn(s.domain)} (${s.count})` });
    }
    return out;
  }, [sources]);

  const activePopoverFilterCount =
    (filters.country ? 1 : 0) + (filters.source_domain ? 1 : 0) + (filters.include_vine ? 1 : 0);

  return (
    <div className="cmd-bar-tools" data-testid="workspace-filter-tools">
      <SageSelect
        variant="ghost"
        className="cmd-tool-select"
        ariaLabel="按时间窗筛选"
        dataTestId="topnav-time-select"
        value={filters.window_days ? String(filters.window_days) : ''}
        options={TIME_WINDOW_OPTIONS}
        onChange={(next) =>
          onFiltersChange({
            ...filters,
            window_days: next ? Number(next) : undefined,
          })
        }
      />

      <div className="top-nav-popover-wrap" ref={filterRef}>
        <button
          type="button"
          className={`cmd-tool-btn ${activePopoverFilterCount > 0 ? 'has-active' : ''}`}
          data-testid="topnav-filter-btn"
          aria-haspopup="true"
          aria-expanded={filterOpen}
          onClick={() => setFilterOpen((v) => !v)}
        >
          <svg
            width="13"
            height="13"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.65"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d="M3 5h18l-7 8v5l-4 2v-7L3 5z" />
          </svg>
          <span>{activePopoverFilterCount > 0 ? `筛选 · ${activePopoverFilterCount}` : '筛选'}</span>
        </button>
        {filterOpen && (
          <div
            className="top-nav-popover top-nav-filter-popover"
            data-testid="topnav-filter-popover"
            role="region"
            aria-label="多维筛选"
          >
            <div className="top-nav-popover-field">
              <span className="top-nav-popover-label">站点</span>
              <SageSelect
                ariaLabel="按站点筛选"
                value={filters.country ?? ''}
                options={countryOptions}
                onChange={(next) => onFiltersChange({ ...filters, country: next || undefined })}
              />
            </div>
            <div className="top-nav-popover-field">
              <span className="top-nav-popover-label">渠道</span>
              <SageSelect
                ariaLabel="按数据渠道筛选"
                value={filters.source_domain ?? ''}
                options={sourceOptions}
                onChange={(next) => onFiltersChange({ ...filters, source_domain: next || undefined })}
              />
            </div>
            <div className="top-nav-popover-check">
              <SageCheckbox
                checked={!filters.include_vine}
                label={vineExcludedCount > 0 ? `排除 Vine（${vineExcludedCount}）` : '排除 Vine'}
                ariaLabel="排除 Vine 赠品评价"
                onChange={(exclude) => onFiltersChange({ ...filters, include_vine: !exclude })}
              />
            </div>
            {activePopoverFilterCount > 0 && (
              <button
                type="button"
                className="top-nav-inline-action"
                onClick={() => {
                  onFiltersChange({ window_days: filters.window_days });
                  setFilterOpen(false);
                }}
              >
                重置筛选
              </button>
            )}
          </div>
        )}
      </div>

      {showAddMonitor && onAddMonitor && (
        <button
          type="button"
          className="top-nav-add-btn"
          data-testid="topnav-add-btn"
          onClick={onAddMonitor}
        >
          + 新增监测
        </button>
      )}
    </div>
  );
};
