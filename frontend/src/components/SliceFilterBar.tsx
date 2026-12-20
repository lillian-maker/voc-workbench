import React from 'react';
import { AvailableFilters, isPrivateSourceDomain, SliceFilters, StaleDomainInfo } from '../api/client';
import { localizeDomainCn, WORKBENCH_CONFIG } from '../config/workbenchConfig';
import { formatAge } from './StateView';

interface Props {
  filters: SliceFilters;
  available?: AvailableFilters;
  vineExcludedCount?: number;
  totalVoicesCount?: number;
  hitSummary?: string;
  staleDomains?: Record<string, StaleDomainInfo>;
  highlightVine?: boolean;
  syncingFreshness?: boolean;
  onSyncFreshness?: () => void;
  onChange: (next: SliceFilters) => void;
  leadingSlot?: React.ReactNode;
  footerSlot?: React.ReactNode;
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
  totalVoicesCount,
  hitSummary,
  staleDomains,
  highlightVine = false,
  syncingFreshness = false,
  onSyncFreshness,
  onChange,
  leadingSlot,
  footerSlot,
  compact = false,
}) => {
  const countries = available?.countries ?? [];
  const sources = available?.sources ?? [];
  const vineCount = available?.vine_count ?? 0;
  const active = hasActiveSliceFilters(filters);

  const publicSources = sources.filter((s) => !isPrivateSourceDomain(s.domain));
  const privateSources = sources.filter((s) => isPrivateSourceDomain(s.domain));
  const privateTotal = privateSources.reduce((acc, s) => acc + s.count, 0);
  const privateStaleHours = privateSources
    .map((s) => staleDomains?.[s.domain]?.age_hours)
    .filter((h): h is number => typeof h === 'number');
  const privateMaxStaleHours = privateStaleHours.length > 0 ? Math.max(...privateStaleHours) : null;

  const selectedSourceObj = filters.source_domain
    ? sources.find((s) => s.domain === filters.source_domain) ?? null
    : null;
  const selectedStaleInfo =
    filters.source_domain === 'private_all'
      ? privateMaxStaleHours !== null
        ? { age_hours: privateMaxStaleHours, isPrivateAll: true }
        : null
      : filters.source_domain && staleDomains?.[filters.source_domain]
        ? { age_hours: staleDomains[filters.source_domain].age_hours, isPrivateAll: false }
        : null;

  // Positive-semantics binding: checked [x] means Vine is EXCLUDED (default); unchecked [ ] means Vine is INCLUDED.
  const excludeVine = !filters.include_vine;
  const vineLabel = excludeVine
    ? vineCount > 0
      ? `排除 Vine 赠品评价（已排除 ${vineExcludedCount || vineCount} 条 Vine）`
      : '排除 Vine 赠品评价（当前样本含 0 条 Vine）'
    : vineCount > 0
      ? `排除 Vine 赠品评价（已纳入 ${vineCount} 条 Vine${typeof totalVoicesCount === 'number' ? ` · 总样本 ${totalVoicesCount} 条` : ''}）`
      : `排除 Vine 赠品评价（已纳入 0 条 Vine${typeof totalVoicesCount === 'number' ? ` · 总样本 ${totalVoicesCount} 条` : ''}）`;

  return (
    <div
      className={`slice-filter-bar ${compact ? 'slice-filter-bar--compact' : ''}`}
      role="region"
      aria-label={leadingSlot ? '视角与数据范围筛选' : '数据范围筛选'}
    >
      <div className="slice-filter-main-row">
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
              <option value="">
                {countries.length > WORKBENCH_CONFIG.maxVisibleSitePills
                  ? `全部站点（共 ${countries.length} 站）`
                  : `全部站点 (${countries.join(' / ')})`}
              </option>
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
              {publicSources.map((ps) => (
                <option key={ps.domain} value={ps.domain}>
                  {ps.label_cn || localizeDomainCn(ps.domain)} ({ps.count})
                  {staleDomains?.[ps.domain]
                    ? ` · ${formatAge(staleDomains[ps.domain].age_hours)}`
                    : ''}
                </option>
              ))}
              {privateTotal > 0 && (
                <option value="private_all">
                  全部私有渠道 ({privateTotal})
                  {privateMaxStaleHours !== null ? ` · ${formatAge(privateMaxStaleHours)}` : ''}
                </option>
              )}
              {privateSources.map((s) => {
                const staleInfo = staleDomains?.[s.domain];
                const lagSuffix = staleInfo ? ` · ${formatAge(staleInfo.age_hours)}` : '';
                return (
                  <option key={s.domain} value={s.domain}>
                    {s.label_cn || localizeDomainCn(s.domain)} ({s.count}){lagSuffix}
                  </option>
                );
              })}
            </select>
          </label>
        )}

        <label
          className={`check-label slice-vine-toggle ${highlightVine ? 'slice-vine-toggle--focus' : ''}`}
          title="默认勾选：排除 Amazon Vine 赠品评价以避免拉高星级与推荐意愿；取消勾选可纳入对比"
        >
          <input
            type="checkbox"
            aria-label="排除 Vine 赠品评价"
            checked={excludeVine}
            onChange={(e) => onChange({ ...filters, include_vine: !e.target.checked })}
            style={{ accentColor: 'var(--chart-blue-1)' }}
          />
          <span>{vineLabel}</span>
        </label>

        {active && (
          <div className="row slice-active-status" style={{ marginLeft: 'auto', gap: 8 }}>
            {hitSummary && (
              <span className="badge badge-info" data-testid="slice-hit-summary">
                {hitSummary}
              </span>
            )}
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              style={{ border: '1px solid var(--border-hairline)' }}
              onClick={() => onChange({ window_days: null, country: null, source_domain: null, include_vine: false })}
            >
              重置筛选
            </button>
          </div>
        )}
      </div>

      {selectedStaleInfo && (
        <div
          className="slice-stale-context"
          role="status"
          data-testid="stale-channel-context"
        >
          <span>
            {selectedStaleInfo.isPrivateAll
              ? `当前所选渠道「全部私有渠道」包含滞后数据源（更新于 ${formatAge(selectedStaleInfo.age_hours)}），相关结论可能滞后。`
              : `当前所选渠道「${selectedSourceObj?.label_cn ?? filters.source_domain}」数据更新于 ${formatAge(selectedStaleInfo.age_hours)}，相关结论可能滞后。`}
          </span>
          {onSyncFreshness && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              disabled={syncingFreshness}
              onClick={onSyncFreshness}
            >
              {syncingFreshness ? '同步中…' : '点此立即同步最新工单'}
            </button>
          )}
        </div>
      )}

      {footerSlot}
    </div>
  );
};
