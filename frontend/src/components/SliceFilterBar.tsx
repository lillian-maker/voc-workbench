import React from 'react';
import { AvailableFilters, SliceFilters, StaleDomainInfo } from '../api/client';
import { formatAge } from './StateView';

interface Props {
  filters: SliceFilters;
  available?: AvailableFilters;
  vineExcludedCount?: number;
  staleDomains?: Record<string, StaleDomainInfo>;
  onChange: (next: SliceFilters) => void;
  leadingSlot?: React.ReactNode;
  compact?: boolean;
}

const WINDOWS: { value: number | null; label: string }[] = [
  { value: null, label: '全部时间' },
  { value: 30, label: '近 30 天' },
  { value: 90, label: '近 90 天' },
  { value: 180, label: '近 180 天' },
];

export function hasActiveSliceFilters(f: SliceFilters): boolean {
  return Boolean(f.window_days || f.country || f.source_domain || f.include_vine);
}

export const SliceFilterBar: React.FC<Props> = ({
  filters,
  available,
  vineExcludedCount = 0,
  staleDomains,
  onChange,
  leadingSlot,
  compact = false,
}) => {
  const countries = available?.countries ?? [];
  const sources = available?.sources ?? [];
  const vineCount = available?.vine_count ?? 0;
  const active = hasActiveSliceFilters(filters);

  return (
    <div
      className={`slice-filter-bar ${compact ? 'slice-filter-bar--compact' : ''}`}
      role="region"
      aria-label={leadingSlot ? '视角与数据范围筛选' : '数据范围筛选'}
    >
      {leadingSlot && (
        <>
          {leadingSlot}
          <span className="slice-filter-divider" aria-hidden="true" />
        </>
      )}

      {compact ? (
        <label className="slice-filter-group">
          <span className="slice-filter-label">时间窗</span>
          <select
            className="slice-select"
            aria-label="按时间窗筛选"
            value={filters.window_days ? String(filters.window_days) : ''}
            onChange={(e) =>
              onChange({ ...filters, window_days: e.target.value ? Number(e.target.value) : null })
            }
          >
            {WINDOWS.map((w) => (
              <option key={w.label} value={w.value ?? ''}>
                {w.label}
              </option>
            ))}
          </select>
        </label>
      ) : (
        <div className="slice-filter-group">
          <span className="slice-filter-label">时间窗</span>
          <div className="segmented" role="group" aria-label="按时间窗筛选">
            {WINDOWS.map((w) => {
              const selected = (filters.window_days ?? null) === w.value;
              return (
                <button
                  key={w.label}
                  type="button"
                  aria-pressed={selected}
                  className={`segmented-btn ${selected ? 'active' : ''}`}
                  onClick={() => onChange({ ...filters, window_days: w.value })}
                >
                  {w.label}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {countries.length > 0 && (
        <label className="slice-filter-group">
          <span className="slice-filter-label">站点</span>
          <select
            className="slice-select"
            aria-label="按站点筛选"
            value={filters.country ?? ''}
            onChange={(e) => onChange({ ...filters, country: e.target.value || null })}
          >
            <option value="">全部站点 ({countries.join(' / ')})</option>
            {countries.map((c) => (
              <option key={c} value={c}>
                {c} 站
              </option>
            ))}
          </select>
        </label>
      )}

      {sources.length > 0 && (
        <label className="slice-filter-group">
          <span className="slice-filter-label">渠道</span>
          <select
            className="slice-select"
            aria-label="按数据渠道筛选"
            value={filters.source_domain ?? ''}
            onChange={(e) => onChange({ ...filters, source_domain: e.target.value || null })}
          >
            <option value="">全部渠道</option>
            {sources.map((s) => {
              const staleInfo = staleDomains?.[s.domain];
              const lagSuffix = staleInfo ? ` · ${formatAge(staleInfo.age_hours)}` : '';
              return (
                <option key={s.domain} value={s.domain}>
                  {s.label_cn} ({s.count}){lagSuffix}
                </option>
              );
            })}
          </select>
        </label>
      )}

      {vineCount > 0 ? (
        <label className="check-label slice-vine-toggle">
          <input
            type="checkbox"
            checked={Boolean(filters.include_vine)}
            onChange={(e) => onChange({ ...filters, include_vine: e.target.checked })}
            style={{ accentColor: 'var(--chart-blue-1)' }}
          />
          <span>
            {filters.include_vine
              ? `已纳入 ${vineCount} 条 Vine 赠品评价对比`
              : `已默认排除 ${vineExcludedCount || vineCount} 条 Vine 评价（勾选可对比）`}
          </span>
        </label>
      ) : (
        <span className="slice-governance-pill" title="Amazon Vine 赠品评价默认不计入主指标，避免拉高星级与推荐意愿">
          默认排除 Vine 赠品评价
        </span>
      )}

      {active && (
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          style={{ marginLeft: 'auto', border: '1px solid var(--border-hairline)' }}
          onClick={() => onChange({ window_days: null, country: null, source_domain: null, include_vine: false })}
        >
          重置筛选
        </button>
      )}
    </div>
  );
};
