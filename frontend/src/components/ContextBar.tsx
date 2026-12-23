import React from 'react';
import {
  AvailableFilters,
  DataFreshness,
  isPrivateSourceDomain,
  SliceFilters,
} from '../api/client';
import { localizeDomainCn, WORKBENCH_CONFIG } from '../config/workbenchConfig';
import { RolePerspective, ROLES } from '../data/mockData';
import { formatAge } from './StateView';

const WINDOWS: { value: number | null; label: string }[] = [
  { value: null, label: '全部时间' },
  { value: 30, label: '近 30 天' },
  { value: 90, label: '近 90 天' },
  { value: 180, label: '近 180 天' },
];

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
 * Unified sticky context bar shared with identical DOM structure across the 4
 * filtered pages: Overview, Products, Product Detail, and Query.
 *
 * Structure: 视角 | 时间窗 | 站点 | 渠道 | 排除 Vine | [生效条件标签] | 新鲜度标签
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

  const publicSources = sources.filter((s) => !isPrivateSourceDomain(s.domain));
  const privateSources = sources.filter((s) => isPrivateSourceDomain(s.domain));
  const privateTotal = privateSources.reduce((acc, s) => acc + s.count, 0);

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

  const resetAll = () => {
    onOwnProductChange?.('');
    onFiltersChange({ window_days: null, country: null, source_domain: null, include_vine: false });
  };

  return (
    <div
      className="context-bar"
      role="region"
      aria-label="视角与数据范围筛选"
      data-testid="unified-context-bar"
      data-context-bar="v2"
    >
      <div className="context-bar-row">
        {/* 1. Role perspective switcher */}
        <div className="context-bar-group" data-ctx-part="role">
          <span className="context-bar-label">视角</span>
          <div
            className="segmented context-bar-role-seg"
            role="group"
            aria-label="角色视角切换"
            data-testid="global-role-switcher"
          >
            {ROLES.map((r) => (
              <button
                key={r}
                type="button"
                aria-pressed={role === r}
                className={`segmented-btn context-bar-role-btn ${role === r ? 'active' : ''}`}
                onClick={() => onRoleChange(r)}
              >
                {r}
              </button>
            ))}
          </div>
        </div>

        {/* Optional multi-SKU selector */}
        {ownProducts && ownProducts.length > 1 && onOwnProductChange && (
          <label className="context-bar-group" data-ctx-part="own-product">
            <span className="context-bar-label">本品</span>
            <select
              className="slice-select context-bar-select"
              aria-label="按本品筛选"
              value={selectedOwnProductId}
              onChange={(e) => onOwnProductChange(e.target.value)}
            >
              <option value="">全部本品 ({ownProducts.length})</option>
              {ownProducts.map((op) => (
                <option key={op.product_id} value={op.product_id}>
                  {op.title} ({op.sku})
                </option>
              ))}
            </select>
          </label>
        )}

        {/* 2. Time window */}
        <label className="context-bar-group" data-ctx-part="window">
          <span className="context-bar-label">时间窗</span>
          <select
            className="slice-select context-bar-select"
            aria-label="按时间窗筛选"
            value={filters.window_days ? String(filters.window_days) : ''}
            onChange={(e) =>
              onFiltersChange({
                ...filters,
                window_days: e.target.value ? Number(e.target.value) : null,
              })
            }
          >
            {WINDOWS.map((w) => (
              <option key={w.label} value={w.value ?? ''}>
                {w.label}
              </option>
            ))}
          </select>
        </label>

        {/* 3. Site / Country */}
        <label className="context-bar-group" data-ctx-part="country">
          <span className="context-bar-label">站点</span>
          <select
            className="slice-select context-bar-select"
            aria-label="按站点筛选"
            value={filters.country ?? ''}
            onChange={(e) => onFiltersChange({ ...filters, country: e.target.value || null })}
          >
            <option value="">
              {countries.length > WORKBENCH_CONFIG.maxVisibleSitePills
                ? `全部 ${countries.length} 站`
                : countries.length > 0
                  ? `全部 (${countries.join('/')})`
                  : '全部站点'}
            </option>
            {countries.map((c) => (
              <option key={c} value={c}>
                {c} 站
              </option>
            ))}
          </select>
        </label>

        {/* 4. Source channel */}
        <label className="context-bar-group" data-ctx-part="source">
          <span className="context-bar-label">渠道</span>
          <select
            className="slice-select context-bar-select"
            aria-label="按数据渠道筛选"
            value={filters.source_domain ?? ''}
            onChange={(e) => onFiltersChange({ ...filters, source_domain: e.target.value || null })}
          >
            <option value="">全部渠道</option>
            {publicSources.map((ps) => (
              <option key={ps.domain} value={ps.domain}>
                {ps.label_cn || localizeDomainCn(ps.domain)} ({ps.count})
              </option>
            ))}
            {privateTotal > 0 && (
              <option value="private_all">全部私有渠道 ({privateTotal})</option>
            )}
            {privateSources.map((s) => {
              const lag = staleDomains?.[s.domain]
                ? ` · ${formatAge(staleDomains[s.domain].age_hours)}`
                : '';
              return (
                <option key={s.domain} value={s.domain}>
                  {s.label_cn || localizeDomainCn(s.domain)} ({s.count}){lag}
                </option>
              );
            })}
          </select>
        </label>

        {/* 5. Exclude Vine toggle */}
        <label
          className={`check-label context-bar-vine slice-vine-toggle ${highlightVine ? 'slice-vine-toggle--focus' : ''}`}
          title={vineTooltip}
          data-ctx-part="vine"
        >
          <input
            type="checkbox"
            aria-label="排除 Vine 赠品评价"
            checked={excludeVine}
            onChange={(e) => onFiltersChange({ ...filters, include_vine: !e.target.checked })}
            style={{ accentColor: 'var(--chart-blue-1)' }}
          />
          <span>
            {vineCount > 0
              ? excludeVine
                ? `已排除 ${vineExcludedCount || vineCount} 条 Vine`
                : `已纳入 ${vineCount} 条 Vine`
              : '排除 Vine'}
          </span>
        </label>

        {/* 6. Active filter reset / hit summary */}
        {active && (
          <div className="context-bar-active" data-ctx-part="active-chips">
            {hitSummary && (
              <span className="badge badge-info" data-testid="slice-hit-summary">
                {hitSummary}
              </span>
            )}
            <button
              type="button"
              className="btn btn-ghost btn-sm context-bar-reset-btn"
              onClick={resetAll}
            >
              重置筛选
            </button>
          </div>
        )}

        {/* 7. Trailing freshness pill (replaces full-width yellow stale banner) */}
        <div className="context-bar-right" data-ctx-part="freshness">
          {freshnessSyncedMsg ? (
            <span
              className="badge badge-success"
              role="status"
              data-testid="freshness-synced-bar"
              title={freshnessSyncedMsg}
            >
              已同步 · 刚刚更新
            </span>
          ) : freshness?.is_stale ? (
            <div
              className="context-bar-stale"
              data-state="stale"
              role="status"
              title={`数据过期：${staleNames || '已连接数据源'}更新于 ${staleAgeText}`}
            >
              <span className="context-bar-stale-text">
                <span aria-hidden="true">⚠</span> 数据过期：{staleNames ? `${staleNames} ` : ''}
                {staleAgeText}
              </span>
              {onSyncFreshness && (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm context-bar-stale-btn"
                  disabled={syncingFreshness}
                  onClick={onSyncFreshness}
                >
                  {syncingFreshness ? '同步中…' : '立即更新（不扣费）'}
                </button>
              )}
            </div>
          ) : null}
          {trailingSlot}
        </div>
      </div>
    </div>
  );
};
