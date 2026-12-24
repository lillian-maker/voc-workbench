import React, { useMemo } from 'react';
import {
  AvailableFilters,
  DataFreshness,
  isPrivateSourceDomain,
  SliceFilters,
} from '../api/client';
import { localizeDomainCn, WORKBENCH_CONFIG } from '../config/workbenchConfig';
import { RolePerspective, ROLES } from '../data/mockData';
import { formatAge } from './StateView';
import {
  SageBadge,
  SageButton,
  SageCheckbox,
  SageSegmentedControl,
  SageSelect,
  SageSelectOption,
} from './ui';

const TIME_WINDOW_OPTIONS: readonly SageSelectOption[] = [
  { value: '', label: '全部时间' },
  { value: '30', label: '近 30 天' },
  { value: '90', label: '近 90 天' },
  { value: '180', label: '近 180 天' },
];

const ROLE_OPTIONS = ROLES.map((r) => ({ value: r, label: r }));

export function hasActiveContextFilters(f: SliceFilters): boolean {
  return Boolean(f.window_days || f.country || f.source_domain || f.include_vine);
}

function compactSourceName(name: string): string {
  return name.replace(/\s*(独立站|客服工单)$/, '').trim() || name;
}

export interface ContextBarOwnProduct {
  product_id: string;
  title: string;
  sku: string;
}

export interface ContextBarProps {
  role: RolePerspective;
  onRoleChange: (next: RolePerspective) => void;
  filters: SliceFilters;
  onFiltersChange: (next: SliceFilters) => void;
  available?: AvailableFilters;
  vineExcludedCount?: number;
  freshness?: DataFreshness;
  syncingFreshness?: boolean;
  freshnessSyncedMsg?: string | null;
  onSyncFreshness?: () => void;
  /** Optional multi-SKU selector when workspace monitors >1 own product */
  ownProducts?: ContextBarOwnProduct[];
  selectedOwnProductId?: string;
  onOwnProductChange?: (productId: string) => void;
  /** Optional compact status text shown when filters are active */
  hitSummary?: string;
  highlightVine?: boolean;
  /** Optional extra trailing link (e.g. jump to Connectors / Extended capabilities) */
  trailingSlot?: React.ReactNode;
}

/**
 * Unified sticky context bar shared across Products, Product Detail, and Query.
 * Uses the exact same decoupled single-row toolbar + 12px status micro-bar as Overview.
 */
export const ContextBar: React.FC<ContextBarProps> = ({
  role,
  onRoleChange,
  filters,
  onFiltersChange,
  available,
  vineExcludedCount = 0,
  freshness,
  syncingFreshness = false,
  freshnessSyncedMsg,
  onSyncFreshness,
  ownProducts,
  selectedOwnProductId = '',
  onOwnProductChange,
  hitSummary,
  highlightVine = false,
  trailingSlot,
}) => {
  const countries = available?.countries ?? [];
  const sources = available?.sources ?? [];
  const vineCount = available?.vine_count ?? 0;
  const active = hasActiveContextFilters(filters);
  const excludeVine = !filters.include_vine;
  const staleDomains = freshness?.is_stale ? freshness.stale_domains : undefined;

  const countryOptions = useMemo<SageSelectOption[]>(() => {
    const allLabel =
      countries.length > WORKBENCH_CONFIG.maxVisibleSitePills
        ? `全部 ${countries.length} 站`
        : countries.length > 0
          ? `全部 (${countries.join('/')})`
          : '全部站点';
    return [
      { value: '', label: allLabel },
      ...countries.map((c) => ({ value: c, label: `${c} 站` })),
    ];
  }, [countries]);

  const sourceOptions = useMemo<SageSelectOption[]>(() => {
    const publicSources = sources.filter((s) => !isPrivateSourceDomain(s.domain));
    const privateSources = sources.filter((s) => isPrivateSourceDomain(s.domain));
    const privateTotal = privateSources.reduce((acc, s) => acc + s.count, 0);
    const out: SageSelectOption[] = [{ value: '', label: '全部渠道' }];
    for (const ps of publicSources) {
      out.push({
        value: ps.domain,
        label: `${ps.label_cn || localizeDomainCn(ps.domain)} (${ps.count})`,
      });
    }
    if (privateTotal > 0) {
      out.push({ value: 'private_all', label: `全部私有渠道 (${privateTotal})` });
    }
    for (const s of privateSources) {
      const lag = staleDomains?.[s.domain]
        ? ` · ${formatAge(staleDomains[s.domain].age_hours)}`
        : '';
      out.push({
        value: s.domain,
        label: `${s.label_cn || localizeDomainCn(s.domain)} (${s.count})${lag}`,
      });
    }
    return out;
  }, [sources, staleDomains]);

  const ownProductOptions = useMemo<SageSelectOption[]>(() => {
    if (!ownProducts || ownProducts.length <= 1) return [];
    return [
      { value: '', label: `全部本品 (${ownProducts.length})` },
      ...ownProducts.map((op) => ({ value: op.product_id, label: `${op.title} (${op.sku})` })),
    ];
  }, [ownProducts]);

  const staleSources = freshness?.is_stale ? freshness.stale_sources ?? [] : [];
  const oldestStaleHours = staleSources.some((s) => s.age_hours === null)
    ? null
    : staleSources.length > 0
      ? Math.max(0, ...staleSources.map((s) => s.age_hours ?? 0))
      : freshness?.age_hours ?? null;
  const staleNames = staleSources.map((s) => compactSourceName(s.name_cn)).filter(Boolean).join('、');
  const staleAgeText = formatAge(oldestStaleHours);

  const vineTooltip = excludeVine
    ? vineCount > 0
      ? `默认勾选：已排除 ${vineExcludedCount || vineCount} 条 Amazon Vine 赠品评价`
      : '默认勾选：排除 Amazon Vine 赠品评价（当前含 0 条）'
    : `已取消排除：当前纳入 ${vineCount} 条 Vine 评价`;

  const vineLabel =
    vineCount > 0
      ? excludeVine
        ? `已排除 ${vineExcludedCount || vineCount} 条 Vine`
        : `已纳入 ${vineCount} 条 Vine`
      : '排除 Vine';

  const resetAll = () => {
    onOwnProductChange?.('');
    onFiltersChange({ window_days: null, country: null, source_domain: null, include_vine: false });
  };

  const hasStatusRow = Boolean(
    freshnessSyncedMsg || freshness?.is_stale || active || trailingSlot
  );

  return (
    <div
      className="context-bar context-bar--decoupled"
      role="region"
      aria-label="视角与数据范围筛选"
      data-testid="unified-context-bar"
      data-context-bar="v2"
    >
      <div className="overview-toolbar">
        <div className="context-bar-group" data-ctx-part="role">
          <SageSegmentedControl
            options={ROLE_OPTIONS}
            value={role}
            onChange={onRoleChange}
            ariaLabel="角色视角切换"
            dataTestId="global-role-switcher"
          />
        </div>

        <div className="overview-toolbar-filters">
          {ownProductOptions.length > 0 && onOwnProductChange && (
            <SageSelect
              value={selectedOwnProductId}
              options={ownProductOptions}
              onChange={onOwnProductChange}
              ariaLabel="按本品筛选"
            />
          )}
          <SageSelect
            value={filters.window_days ? String(filters.window_days) : ''}
            options={TIME_WINDOW_OPTIONS}
            onChange={(val) =>
              onFiltersChange({
                ...filters,
                window_days: val ? Number(val) : null,
              })
            }
            ariaLabel="按时间窗筛选"
          />
          <SageSelect
            value={filters.country ?? ''}
            options={countryOptions}
            onChange={(val) => onFiltersChange({ ...filters, country: val || null })}
            ariaLabel="按站点筛选"
          />
          <SageSelect
            value={filters.source_domain ?? ''}
            options={sourceOptions}
            onChange={(val) => onFiltersChange({ ...filters, source_domain: val || null })}
            ariaLabel="按数据渠道筛选"
          />
          <SageCheckbox
            className="context-bar-vine slice-vine-toggle"
            checked={excludeVine}
            onChange={(checked) => onFiltersChange({ ...filters, include_vine: !checked })}
            ariaLabel="排除 Vine 赠品评价"
            title={vineTooltip}
            highlighted={highlightVine}
            label={vineLabel}
          />
        </div>
      </div>

      {hasStatusRow && (
        <div className="overview-status-line" data-ctx-part="freshness">
          <div className="overview-status-left">
            {freshnessSyncedMsg ? (
              <SageBadge
                variant="verified"
                role="status"
                data-testid="freshness-synced-bar"
                title={freshnessSyncedMsg}
              >
                已同步 · 刚刚更新
              </SageBadge>
            ) : freshness?.is_stale ? (
              <div
                className="overview-stale-inline"
                data-state="stale"
                role="status"
                title={`数据过期：${staleNames || '已连接数据源'}更新于 ${staleAgeText}`}
              >
                <i className="overview-stale-dot" aria-hidden="true" />
                <span>
                  {staleNames || '数据源'} 更新于 {staleAgeText}
                </span>
                {onSyncFreshness && (
                  <>
                    <span aria-hidden="true">·</span>
                    <SageButton
                      variant="inline-link"
                      tone="amber"
                      disabled={syncingFreshness}
                      onClick={onSyncFreshness}
                    >
                      {syncingFreshness ? '同步中…' : '立即更新（不扣费）'}
                    </SageButton>
                  </>
                )}
              </div>
            ) : null}

            {active && (
              <div className="overview-filter-active-group" data-ctx-part="active-chips">
                {hitSummary && (
                  <SageBadge variant="verified" data-testid="slice-hit-summary">
                    {hitSummary}
                  </SageBadge>
                )}
                <SageButton
                  variant="inline-link"
                  className="context-bar-reset-btn"
                  onClick={resetAll}
                >
                  重置筛选
                </SageButton>
              </div>
            )}
          </div>

          {trailingSlot && <div className="overview-status-right">{trailingSlot}</div>}
        </div>
      )}
    </div>
  );
};
