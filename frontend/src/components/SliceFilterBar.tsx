import React, { useMemo } from 'react';
import { AvailableFilters, isPrivateSourceDomain, SliceFilters, StaleDomainInfo } from '../api/client';
import { localizeDomainCn, WORKBENCH_CONFIG } from '../config/workbenchConfig';
import { formatAge } from './StateView';
import { SageBadge, SageButton, SageCheckbox, SageSegmentedControl, SageSelect, SageSelectOption } from './ui';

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

const WINDOW_ITEMS = [
  { value: '', label: '全部时间' },
  { value: '30', label: '近 30 天' },
  { value: '90', label: '近 90 天' },
  { value: '180', label: '近 180 天' },
] as const;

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

  const countryOptions = useMemo<SageSelectOption[]>(() => {
    const allLabel =
      countries.length > WORKBENCH_CONFIG.maxVisibleSitePills
        ? `全部站点（共 ${countries.length} 站）`
        : `全部站点 (${countries.join(' / ')})`;
    return [{ value: '', label: allLabel }, ...countries.map((c) => ({ value: c, label: `${c} 站` }))];
  }, [countries]);

  const sourceOptions = useMemo<SageSelectOption[]>(() => {
    const out: SageSelectOption[] = [{ value: '', label: '全部渠道' }];
    for (const ps of publicSources) {
      out.push({
        value: ps.domain,
        label: `${ps.label_cn || localizeDomainCn(ps.domain)} (${ps.count})${
          staleDomains?.[ps.domain] ? ` · ${formatAge(staleDomains[ps.domain].age_hours)}` : ''
        }`,
      });
    }
    if (privateTotal > 0) {
      out.push({
        value: 'private_all',
        label: `全部私有渠道 (${privateTotal})${
          privateMaxStaleHours !== null ? ` · ${formatAge(privateMaxStaleHours)}` : ''
        }`,
      });
    }
    for (const s of privateSources) {
      const staleInfo = staleDomains?.[s.domain];
      const lagSuffix = staleInfo ? ` · ${formatAge(staleInfo.age_hours)}` : '';
      out.push({
        value: s.domain,
        label: `${s.label_cn || localizeDomainCn(s.domain)} (${s.count})${lagSuffix}`,
      });
    }
    return out;
  }, [publicSources, privateSources, privateTotal, privateMaxStaleHours, staleDomains]);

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
          <SageSelect
            ariaLabel="按时间窗筛选"
            value={filters.window_days ? String(filters.window_days) : ''}
            options={WINDOW_ITEMS}
            onChange={(val) => onChange({ ...filters, window_days: val ? Number(val) : null })}
          />
        ) : (
          <SageSegmentedControl
            ariaLabel="按时间窗筛选"
            value={filters.window_days ? String(filters.window_days) : ''}
            options={WINDOW_ITEMS}
            onChange={(val) => onChange({ ...filters, window_days: val ? Number(val) : null })}
          />
        )}

        {countries.length > 0 && (
          <SageSelect
            ariaLabel="按站点筛选"
            value={filters.country ?? ''}
            options={countryOptions}
            onChange={(val) => onChange({ ...filters, country: val || null })}
          />
        )}

        {sources.length > 0 && (
          <SageSelect
            ariaLabel="按数据渠道筛选"
            value={filters.source_domain ?? ''}
            options={sourceOptions}
            onChange={(val) => onChange({ ...filters, source_domain: val || null })}
          />
        )}

        <SageCheckbox
          className="slice-vine-toggle"
          checked={excludeVine}
          highlighted={highlightVine}
          ariaLabel="排除 Vine 赠品评价"
          title="默认勾选：排除 Amazon Vine 赠品评价以避免拉高星级与推荐意愿；取消勾选可纳入对比"
          label={vineLabel}
          onChange={(checked) => onChange({ ...filters, include_vine: !checked })}
        />

        {active && (
          <div className="row slice-active-status" style={{ marginLeft: 'auto', gap: 8 }}>
            {hitSummary && (
              <SageBadge variant="verified" data-testid="slice-hit-summary">
                {hitSummary}
              </SageBadge>
            )}
            <SageButton
              variant="inline-link"
              onClick={() => onChange({ window_days: null, country: null, source_domain: null, include_vine: false })}
            >
              重置筛选
            </SageButton>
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
            <SageButton
              variant="inline-link"
              tone="amber"
              disabled={syncingFreshness}
              onClick={onSyncFreshness}
            >
              {syncingFreshness ? '同步中…' : '点此立即同步最新工单'}
            </SageButton>
          )}
        </div>
      )}

      {footerSlot}
    </div>
  );
};
