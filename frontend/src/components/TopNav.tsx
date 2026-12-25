import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { DataFreshness } from '../api/client';
import { RolePerspective, ROLES } from '../data/mockData';
import { formatAge } from './StateView';
import { SageSelect, SageSelectOption } from './ui';

export type RbacIdentity = 'boss' | 'product' | 'brand' | 'ops' | 'cs';

export interface TopNavOwnProduct {
  product_id: string;
  title: string;
  sku: string;
}

export interface TopNavProps {
  currentPath: string;
  onNavigate: (path: string) => void;
  onPrefetchRoute?: (path: string) => void;
  onOpenConnectExpert: () => void;
  onOpenCommandQuery: () => void;
  onAddMonitor?: () => void;
  activeAuthCount: number;
  activeRole?: RolePerspective;
  rbacIdentity?: RbacIdentity;
  onRoleChange?: (role: RolePerspective) => void;
  workspaceName?: string;
  ownProducts?: TopNavOwnProduct[];
  selectedOwnProductId?: string;
  onOwnProductChange?: (productId: string) => void;
  freshness?: DataFreshness;
  syncingFreshness?: boolean;
  onSyncFreshness?: () => void;
}

const PRIMARY_NAV: { label: string; path: string }[] = [
  { label: '总览', path: '/workbench' },
  { label: '商品', path: '/products' },
  { label: '查数', path: '/workbench/new' },
  { label: '效果回看', path: '/actions' },
  { label: '报告', path: '/reports' },
];

function deriveShortSkuLabel(workspaceName?: string, product?: TopNavOwnProduct | null): string {
  if (workspaceName) {
    const m = workspaceName.trim().match(/^([A-Za-z]+\s+[A-Z]{1,4}\d{2,4})\b/);
    if (m?.[1]) return m[1];
    const cleaned = workspaceName
      .replace(/\s*Launch\s+Workspace$/i, '')
      .replace(/\s+Workspace$/i, '')
      .trim();
    if (cleaned) return cleaned.length > 18 ? `${cleaned.slice(0, 16)}…` : cleaned;
  }
  if (product?.title) {
    const code = product.title.match(/\(([A-Z0-9-]{3,10})\)/)?.[1];
    const brand = product.title.split(/\s+/)[0];
    if (brand && code) return `${brand} ${code}`;
    return product.title.length > 18 ? `${product.title.slice(0, 16)}…` : product.title;
  }
  return '主力本品';
}

function compactSourceName(name: string): string {
  return name.replace(/\s*(独立站|客服工单)$/, '').trim() || name;
}

export const TopNav: React.FC<TopNavProps> = ({
  currentPath,
  onNavigate,
  onPrefetchRoute,
  onOpenConnectExpert,
  onOpenCommandQuery,
  onAddMonitor,
  activeAuthCount,
  activeRole = '老板',
  rbacIdentity = 'boss',
  onRoleChange,
  workspaceName,
  ownProducts = [],
  selectedOwnProductId = '',
  onOwnProductChange,
  freshness,
  syncingFreshness = false,
  onSyncFreshness,
}) => {
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const sourcesRef = useRef<HTMLDivElement | null>(null);
  const dockRef = useRef<HTMLElement | null>(null);
  const pillRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [slider, setSlider] = useState<{ x: number; w: number; ready: boolean }>({ x: 0, w: 0, ready: false });

  useEffect(() => {
    if (!sourcesOpen) return undefined;
    const onPointerDown = (ev: MouseEvent) => {
      if (sourcesRef.current && !sourcesRef.current.contains(ev.target as Node)) {
        setSourcesOpen(false);
      }
    };
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') setSourcesOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [sourcesOpen]);

  const isNavActive = (path: string) => {
    if (path === '/workbench') return currentPath === '/workbench' || currentPath === '/';
    if (path === '/products') return currentPath === '/products' || currentPath.startsWith('/products/');
    if (path === '/workbench/new') return currentPath === '/workbench/new' || currentPath === '/query';
    return currentPath === path;
  };

  const activeNavPath = PRIMARY_NAV.find((item) => isNavActive(item.path))?.path ?? '';

  useLayoutEffect(() => {
    const dock = dockRef.current;
    if (!dock) return undefined;
    const measure = () => {
      const btn = activeNavPath ? pillRefs.current[activeNavPath] : null;
      if (!btn) {
        setSlider((prev) => (prev.ready ? { ...prev, ready: false } : prev));
        return;
      }
      setSlider({ x: btn.offsetLeft, w: btn.offsetWidth, ready: true });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(dock);
    window.addEventListener('resize', measure);
    return () => {
      ro.disconnect();
      window.removeEventListener('resize', measure);
    };
  }, [activeNavPath]);

  const skuOptions = useMemo<SageSelectOption[]>(() => {
    if (ownProducts.length === 0) {
      return [{ value: '', label: deriveShortSkuLabel(workspaceName, null) }];
    }
    return ownProducts.map((p) => {
      const code = p.title.match(/\(([A-Z0-9-]{3,10})\)/)?.[1] || '';
      const subtitle =
        /KleanPal/i.test(p.title) || code === 'BS03'
          ? 'KleanPal Pro 洗奶瓶消毒烘干一体机'
          : p.title;
      return {
        value: p.product_id,
        label: deriveShortSkuLabel(ownProducts.length === 1 ? workspaceName : undefined, p),
        subtitle,
      };
    });
  }, [ownProducts, workspaceName]);

  const activeSkuVal =
    selectedOwnProductId && ownProducts.some((p) => p.product_id === selectedOwnProductId)
      ? selectedOwnProductId
      : skuOptions[0]?.value ?? '';

  const roleOptions = useMemo<SageSelectOption[]>(
    () => ROLES.map((r) => ({ value: r, label: `视角：${r}` })),
    []
  );

  const staleSummary = useMemo(() => {
    if (!freshness?.is_stale) return null;
    const list = freshness.stale_sources ?? [];
    if (list.length > 0) {
      const names = list.map((s) => compactSourceName(s.name_cn)).join('、');
      const maxAge = Math.max(...list.map((s) => s.age_hours ?? 0));
      return `${names} 更新于 ${formatAge(maxAge)}`;
    }
    return `数据更新于 ${formatAge(freshness.age_hours)}`;
  }, [freshness]);

  const isSourcesRoute = currentPath === '/connectors' || currentPath === '/sources';

  return (
    <header className="top-nav os-topnav">
      <div className="os-topnav-inner">
        {/* Left: Pure Graphic 3D Voice Chamber Ribbon Mark + SKU Switcher */}
        <div className="os-topnav-left">
          <button
            type="button"
            className="os-logo-btn"
            aria-label="Sage 客户声音工作台 · 回到总览"
            data-testid="topnav-sage-logo-btn"
            onClick={() => onNavigate('/workbench')}
          >
            <svg
              width="36"
              height="36"
              viewBox="0 0 64 64"
              fill="none"
              aria-hidden="true"
              className="os-logo-mark-svg"
              data-testid="topnav-sage-logo"
            >
              <defs>
                <linearGradient id="sgTopIn" x1="20" y1="18" x2="44" y2="12" gradientUnits="userSpaceOnUse">
                  <stop offset="0%" stopColor="#2B4C78" />
                  <stop offset="52%" stopColor="#4C77AA" />
                  <stop offset="100%" stopColor="#7396BC" />
                </linearGradient>
                <linearGradient id="sgTail" x1="8" y1="56" x2="22" y2="46" gradientUnits="userSpaceOnUse">
                  <stop offset="0%" stopColor="#4E79AA" />
                  <stop offset="100%" stopColor="#2B4C78" />
                </linearGradient>
                <linearGradient id="sgLeft" x1="8" y1="16" x2="24" y2="52" gradientUnits="userSpaceOnUse">
                  <stop offset="0%" stopColor="#AEC8E2" />
                  <stop offset="52%" stopColor="#9ABBD9" />
                  <stop offset="100%" stopColor="#7396BC" />
                </linearGradient>
                <linearGradient id="sgRight" x1="18" y1="54" x2="54" y2="28" gradientUnits="userSpaceOnUse">
                  <stop offset="0%" stopColor="#396397" />
                  <stop offset="54%" stopColor="#5B85B4" />
                  <stop offset="100%" stopColor="#87ACD1" />
                </linearGradient>
                <linearGradient id="sgBarMid" x1="30" y1="23" x2="30" y2="42" gradientUnits="userSpaceOnUse">
                  <stop offset="0%" stopColor="#396397" />
                  <stop offset="100%" stopColor="#2B4C78" />
                </linearGradient>
                <linearGradient id="sgSpark" x1="46" y1="7" x2="57" y2="19" gradientUnits="userSpaceOnUse">
                  <stop offset="0%" stopColor="#7396BC" />
                  <stop offset="100%" stopColor="#396397" />
                </linearGradient>
              </defs>
              <path
                d="M19.8 14.2 C28.0 9.6 39.2 9.4 44.6 13.0 C46.2 14.4 45.2 18.2 40.8 19.6 C34.2 21.6 26.8 20.6 20.4 22.8 C17.6 20.4 17.8 16.0 19.8 14.2 Z"
                fill="url(#sgTopIn)"
              />
              <path
                d="M16.4 43.8 C11.8 47.0 8.6 51.6 8.2 56.0 C12.8 56.2 19.0 54.4 24.8 51.2 C21.6 48.2 18.6 45.8 16.4 43.8 Z"
                fill="url(#sgTail)"
              />
              <path
                d="M11.6 53.6 C17.6 56.1 24.8 56.8 31.8 56.0 C46.6 54.2 55.6 43.2 54.6 30.8 C54.2 26.2 50.6 24.2 47.2 25.4 C44.2 26.4 43.6 30.0 43.4 33.4 C42.8 41.6 36.8 47.2 28.8 47.4 C23.2 47.6 18.8 45.6 15.6 42.6 C13.6 46.4 12.2 50.2 11.6 53.6 Z"
                fill="url(#sgRight)"
              />
              <path
                d="M43.2 12.2 C36.8 8.4 24.6 8.2 15.8 14.8 C6.6 21.8 4.4 34.8 9.8 45.2 C10.8 47.2 11.6 50.0 11.6 53.6 C14.8 50.2 18.2 46.8 21.2 44.8 C16.2 40.4 14.6 33.2 17.2 26.8 C19.8 20.4 26.4 16.6 34.6 17.0 C38.8 17.2 42.4 17.4 44.0 15.2 C44.8 14.0 44.4 13.0 43.2 12.2 Z"
                fill="url(#sgLeft)"
              />
              <path
                d="M11.6 53.6 C14.8 50.2 18.2 46.8 21.2 44.8 C19.2 46.6 16.8 48.2 14.6 47.2 C12.8 49.4 11.8 51.8 11.6 53.6 Z"
                fill="#396397"
                opacity="0.22"
              />
              <rect x="22" y="28.3" width="4" height="9" rx="2" fill="#7396BC" />
              <rect x="28.2" y="24" width="4" height="17.6" rx="2" fill="url(#sgBarMid)" />
              <rect x="34.4" y="28.3" width="4" height="9" rx="2" fill="#7396BC" />
              <path
                d="M51.4 6.2 Q52.88 11.52 58.2 13 Q52.88 14.48 51.4 19.8 Q49.92 14.48 44.6 13 Q49.92 11.52 51.4 6.2 Z"
                fill="url(#sgSpark)"
              />
            </svg>
          </button>
          <div className="os-topnav-brand-meta">
            <SageSelect
              variant="ghost"
              className="os-topnav-sku-select"
              ariaLabel="切换监测本品"
              dataTestId="topnav-sku-select"
              value={activeSkuVal}
              options={skuOptions}
              onChange={(next) => onOwnProductChange?.(next)}
            />
            <span className="os-topnav-subtitle">客户声音工作台</span>
          </div>
        </div>

        {/* Center: Apple Segmented Capsule Dock with Sliding Indicator */}
        <nav
          ref={dockRef}
          className={`os-nav-dock ${slider.ready ? 'has-slider' : ''}`}
          aria-label="主导航"
        >
          <span
            className="os-nav-slider"
            data-testid="topnav-slider"
            aria-hidden="true"
            style={{
              width: `${slider.w}px`,
              transform: `translate3d(${slider.x}px, 0, 0)`,
              opacity: slider.ready ? 1 : 0,
            }}
          />
          {PRIMARY_NAV.map((item) => {
            const active = isNavActive(item.path);
            return (
              <button
                key={item.path}
                ref={(el) => {
                  pillRefs.current[item.path] = el;
                }}
                type="button"
                className={`os-nav-pill ${active ? 'is-active' : ''}`}
                aria-current={active ? 'page' : undefined}
                onMouseEnter={() => onPrefetchRoute?.(item.path)}
                onFocus={() => onPrefetchRoute?.(item.path)}
                onClick={() => onNavigate(item.path)}
              >
                {item.label}
              </button>
            );
          })}
        </nav>

        {/* Right: Quiet Borderless Typographic Triggers + RBAC + Sole Solid Pill */}
        <div className="os-topnav-right">
          <button
            type="button"
            className="os-util-trigger os-util-cmdk"
            data-testid="topnav-cmdk-btn"
            aria-label="问数（⌘K）"
            title="问数（⌘K）"
            onClick={onOpenCommandQuery}
          >
            <svg className="os-util-icon" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <circle cx="11" cy="11" r="7" />
              <line x1="20" y1="20" x2="16.2" y2="16.2" />
            </svg>
            <span className="os-util-label">问数</span>
            <kbd className="os-cmdk-kbd">⌘K</kbd>
          </button>

          <div className="top-nav-popover-wrap" ref={sourcesRef}>
            <button
              type="button"
              className={`os-util-trigger ${isSourcesRoute ? 'is-active' : ''}`}
              data-testid="topnav-sources-btn"
              aria-label={freshness?.is_stale ? '数据源（部分滞后）' : '数据源'}
              title={staleSummary ? `数据源：${staleSummary}` : '数据源'}
              aria-haspopup="true"
              aria-expanded={sourcesOpen}
              onClick={() => setSourcesOpen((v) => !v)}
            >
              <svg className="os-util-icon" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <ellipse cx="12" cy="5" rx="8" ry="3" />
                <path d="M4 5v6c0 1.66 3.58 3 8 3s8-1.34 8-3V5" />
                <path d="M4 11v6c0 1.66 3.58 3 8 3s8-1.34 8-3v-6" />
              </svg>
              {freshness?.is_stale && <i className="os-micro-dot is-alert" aria-hidden="true" />}
              <span className="os-util-label">数据源</span>
            </button>
            {sourcesOpen && (
              <div className="top-nav-popover os-popover" data-testid="topnav-sources-popover" role="region" aria-label="数据源状态">
                <div className="top-nav-popover-title">数据源同步状态</div>
                {staleSummary ? (
                  <div className="top-nav-stale-row">
                    <span className="top-nav-stale-text">
                      <i className="os-micro-dot is-alert" aria-hidden="true" />
                      {staleSummary}
                    </span>
                    {onSyncFreshness && (
                      <button
                        type="button"
                        className="top-nav-inline-action"
                        disabled={syncingFreshness}
                        onClick={() => {
                          onSyncFreshness();
                          setSourcesOpen(false);
                        }}
                      >
                        {syncingFreshness ? '同步中…' : '立即更新（不扣费）'}
                      </button>
                    )}
                  </div>
                ) : (
                  <div className="top-nav-ok-text">
                    <i className="os-micro-dot is-online" aria-hidden="true" />
                    全部数据源已同步
                  </div>
                )}
                <button
                  type="button"
                  className="top-nav-popover-link"
                  onClick={() => {
                    setSourcesOpen(false);
                    onNavigate('/sources');
                  }}
                >
                  进入数据源设置 →
                </button>
              </div>
            )}
          </div>

          <button
            type="button"
            className="os-util-trigger"
            data-testid="topnav-expert-btn"
            aria-label={`专家授权（已开启 ${activeAuthCount} 项）`}
            title={`专家授权（已开启 ${activeAuthCount} 项）`}
            aria-haspopup="dialog"
            onClick={onOpenConnectExpert}
          >
            <svg className="os-util-icon" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M12 3l7 3v6c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6l7-3z" />
            </svg>
            <i
              className={`os-micro-dot ${activeAuthCount > 0 ? 'is-online' : 'is-alert'}`}
              aria-hidden="true"
            />
            <span className="os-util-label">专家 {activeAuthCount}</span>
          </button>

          {rbacIdentity === 'boss' ? (
            <SageSelect
              variant="ghost"
              className="os-util-role-select"
              ariaLabel="切换角色视角"
              dataTestId="overview-role-select"
              value={activeRole}
              options={roleOptions}
              onChange={(next) => onRoleChange?.(next as RolePerspective)}
            />
          ) : (
            <span
              className="os-role-locked"
              data-testid="overview-role-locked"
              title="当前账号权限仅限查看本角色视角"
            >
              {activeRole}视角
            </span>
          )}

          <button
            type="button"
            className="os-cta-add-btn"
            data-testid="topnav-add-monitor-btn"
            aria-label="新增监测"
            title="新增监测"
            onClick={() => (onAddMonitor ? onAddMonitor() : onNavigate('/onboarding'))}
          >
            <span className="os-cta-add-plus" aria-hidden="true">+</span>
            <span className="os-util-label"> 新增监测</span>
          </button>
        </div>
      </div>
    </header>
  );
};
