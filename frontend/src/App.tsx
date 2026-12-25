import React, { useEffect, useRef, useState } from 'react';
import { CommandQueryModal } from './components/CommandQueryModal';
import { ConnectExpertModal, ExpertAuthLevels } from './components/ConnectExpertModal';
import { FindingDrawer, HandoffSubmitOptions } from './components/FindingDrawer';
import { LiveAnnouncer } from './components/LiveAnnouncer';
import { RouteErrorBoundary } from './components/RouteErrorBoundary';
import { RbacIdentity, TopNav, TopNavOwnProduct } from './components/TopNav';
import { findingFromApi } from './data/findings';
import { NavigateContext } from './a11y/navigate';
import { clearAnnouncements } from './a11y/announce';
import { pageKey } from './api/events';
import {
  AvailableFilters,
  DataFreshness,
  getActions,
  getConnections,
  getExpertAuth,
  getOverview,
  getProducts,
  getReport,
  getReports,
  getReportTemplates,
  getThemes,
  getUploads,
  getWorkbenchFilters,
  postActionHandoff,
  postRefreshFreshness,
  putExpertAuth,
  SavedReportSnippet,
  SliceFilters,
} from './api/client';
import { parseHashSearchParams, parseSliceFiltersFromHash } from './api/routeParams';
import { failureToastMessage, OfflineBanner, StateView } from './components/StateView';
import { FindingItem, RolePerspective, ROLES } from './data/mockData';
import { ActionsPage } from './pages/ActionsPage';
import { ConnectorsPage } from './pages/ConnectorsPage';
import { OnboardingPage } from './pages/OnboardingPage';
import { OverviewPage } from './pages/OverviewPage';
import { ProductsPage } from './pages/ProductsPage';
import { QueryPage } from './pages/QueryPage';
import { ReportsPage } from './pages/ReportsPage';
import { SsoPage } from './pages/SsoPage';

const ROLE_STORAGE_KEY = 'wb_active_role';
const RBAC_STORAGE_KEY = 'wb_rbac_identity';
const SNIPPETS_STORAGE_KEY = 'wb_saved_report_snippets';

const RBAC_TO_ROLE: Record<RbacIdentity, RolePerspective> = {
  boss: '老板',
  product: '产品',
  brand: '品牌',
  ops: '运营',
  cs: '客服',
};

const VALID_RBAC = new Set<string>(['boss', 'product', 'brand', 'ops', 'cs']);

function parseHashPath(): string {
  const raw = window.location.hash.replace(/^#/, '');
  if (!raw || raw === '/') return '/workbench';
  const [pathOnly] = raw.split('?');
  return pathOnly || '/workbench';
}

function parseHashSearch(): string {
  const raw = window.location.hash.replace(/^#/, '');
  const idx = raw.indexOf('?');
  return idx >= 0 ? raw.slice(idx) : '';
}

function readRbacFromUrl(searchStr: string): RbacIdentity | null {
  const hashSp = parseHashSearchParams(searchStr);
  const winSp = new URLSearchParams(window.location.search);
  const raw = (hashSp.get('role') || winSp.get('role') || '').trim().toLowerCase();
  if (VALID_RBAC.has(raw)) return raw as RbacIdentity;
  return null;
}

function loadInitialRbac(): RbacIdentity {
  const fromUrl = readRbacFromUrl(parseHashSearch());
  if (fromUrl) return fromUrl;
  try {
    const saved = window.sessionStorage.getItem(RBAC_STORAGE_KEY);
    if (saved && VALID_RBAC.has(saved)) return saved as RbacIdentity;
  } catch {
    // Ignore storage restriction
  }
  return 'boss';
}

function loadInitialRole(rbac: RbacIdentity): RolePerspective {
  if (rbac !== 'boss') return RBAC_TO_ROLE[rbac];
  try {
    const saved = window.sessionStorage.getItem(ROLE_STORAGE_KEY);
    if (saved && (ROLES as readonly string[]).includes(saved)) {
      return saved as RolePerspective;
    }
  } catch {
    // Ignore storage restriction
  }
  return '老板';
}

function loadInitialSnippets(): SavedReportSnippet[] {
  try {
    const raw = window.sessionStorage.getItem(SNIPPETS_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) return parsed;
    }
  } catch {
    // Ignore storage restriction
  }
  return [];
}

interface ToastState {
  msg: string;
  actionId?: string;
}

export const App: React.FC = () => {
  const [currentPath, setCurrentPath] = useState<string>(parseHashPath);
  const [hashSearch, setHashSearch] = useState<string>(parseHashSearch);
  const [pendingQuery, setPendingQuery] = useState<string>('');
  const [rbacIdentity, setRbacIdentityState] = useState<RbacIdentity>(loadInitialRbac);
  const [activeRole, setActiveRoleState] = useState<RolePerspective>(() =>
    loadInitialRole(loadInitialRbac())
  );
  const [sliceFilters, setSliceFilters] = useState<SliceFilters>(() =>
    parseSliceFiltersFromHash(parseHashSearch())
  );
  const [selectedOwnProductId, setSelectedOwnProductId] = useState<string>('');
  const [workspaceName, setWorkspaceName] = useState<string>('');
  const [ownProducts, setOwnProducts] = useState<TopNavOwnProduct[]>([]);
  const [availableFilters, setAvailableFilters] = useState<AvailableFilters | undefined>(undefined);
  const [vineExcludedCount, setVineExcludedCount] = useState<number>(0);
  const [freshness, setFreshness] = useState<DataFreshness | undefined>(undefined);
  const [syncingFreshness, setSyncingFreshness] = useState(false);

  const [savedSnippets, setSavedSnippets] = useState<SavedReportSnippet[]>(loadInitialSnippets);
  const [selectedFinding, setSelectedFinding] = useState<FindingItem | null>(null);
  const [drawerInitialTab, setDrawerInitialTab] = useState<'listing_draft' | 'summary' | 'quotes' | 'handoff'>('summary');
  const [allOverviewFindings, setAllOverviewFindings] = useState<FindingItem[]>([]);
  const [connectModalOpen, setConnectModalOpen] = useState(false);
  const [commandQueryOpen, setCommandQueryOpen] = useState(false);
  const [authLevels, setAuthLevels] = useState<ExpertAuthLevels>({
    l1Summary: true,
    l2QuotesMetrics: true,
    l3ProductMatrix: true,
    l4AutoEffectSync: true,
  });

  const [toast, setToast] = useState<ToastState | null>(null);
  const [overviewVersion, setOverviewVersion] = useState(0);
  const toastTimer = useRef<number | null>(null);
  const mainRef = useRef<HTMLElement>(null);

  const isSsoRoute = currentPath === '/sso';
  const isOverviewRoute = currentPath === '/workbench' || currentPath === '/';

  // Global Cmd/Ctrl + K shortcut
  useEffect(() => {
    if (isSsoRoute) return undefined;
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCommandQueryOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isSsoRoute]);

  useEffect(() => {
    if (isSsoRoute) return;
    let cancelled = false;
    void getExpertAuth().then((res) => {
      if (cancelled || !res.live || !res.data) return;
      setAuthLevels({
        l1Summary: Boolean(res.data.l1_summary),
        l2QuotesMetrics: Boolean(res.data.l2_quotes_metrics),
        l3ProductMatrix: Boolean(res.data.l3_product_matrix),
        l4AutoEffectSync: Boolean(res.data.l4_auto_effect_sync),
      });
    });
    return () => {
      cancelled = true;
    };
  }, [isSsoRoute]);

  // Keep global TopNav header metadata synced; stagger non-critical route pre-warming so active cold loads stay fast
  const filtersKey = JSON.stringify(sliceFilters);
  useEffect(() => {
    if (isSsoRoute) return;
    let cancelled = false;
    void getOverview({ ...sliceFilters, all: true }).then((res) => {
      if (cancelled || !res.live || !res.data) return;
      setWorkspaceName(res.data.workspace_name ?? '');
      setAvailableFilters(res.data.available_filters);
      setVineExcludedCount(res.data.vine_excluded_count ?? 0);
      setFreshness(res.data.data_freshness);
      if (res.data.findings?.length) {
        setAllOverviewFindings(res.data.findings.map(findingFromApi));
      }
    });
    void getProducts(sliceFilters).then((res) => {
      if (cancelled || !res.live || !res.data) return;
      setOwnProducts(
        (res.data.own_products ?? []).map((p) => ({
          product_id: p.product_id,
          title: p.title,
          sku: p.sku,
        }))
      );
    });
    const warmTimer = window.setTimeout(() => {
      if (cancelled) return;
      if (currentPath !== '/actions') {
        void getActions();
      }
      void getReportTemplates();
      void getReports().then((res) => {
        if (cancelled || !res.live || !res.data?.reports?.length) return;
        for (const r of res.data.reports.slice(0, 8)) {
          void getReport(r.report_id);
        }
      });
      void getConnections();
      void getUploads();
      void getWorkbenchFilters();
      void getThemes({ product_scope: 'own' });
      void getThemes({ product_scope: 'all' });
    }, 450);
    return () => {
      cancelled = true;
      window.clearTimeout(warmTimer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isSsoRoute, overviewVersion, filtersKey]);

  const setRbacIdentity = (next: RbacIdentity) => {
    setRbacIdentityState(next);
    try {
      window.sessionStorage.setItem(RBAC_STORAGE_KEY, next);
    } catch {
      // Ignore storage restriction
    }
    const lockedRole = RBAC_TO_ROLE[next];
    setActiveRoleState(lockedRole);
    try {
      window.sessionStorage.setItem(ROLE_STORAGE_KEY, lockedRole);
    } catch {
      // Ignore storage restriction
    }
  };

  const setActiveRole = (next: RolePerspective) => {
    if (rbacIdentity !== 'boss') return;
    setActiveRoleState(next);
    try {
      window.sessionStorage.setItem(ROLE_STORAGE_KEY, next);
    } catch {
      // Ignore storage restriction
    }
  };

  const updateAuthLevels = (next: ExpertAuthLevels) => {
    const prev = authLevels;
    setAuthLevels(next);
    void putExpertAuth({
      l1_summary: next.l1Summary,
      l2_quotes_metrics: next.l2QuotesMetrics,
      l3_product_matrix: next.l3ProductMatrix,
      l4_auto_effect_sync: next.l4AutoEffectSync,
    }).then((res) => {
      if (!res.live || res.kind) {
        setAuthLevels(prev);
        showToast('未能保存授权设置，请稍后重试。');
      }
    });
  };

  const bumpDataVersion = () => setOverviewVersion((v) => v + 1);

  const handleGlobalFreshnessSync = () => {
    if (syncingFreshness) return;
    setSyncingFreshness(true);
    void postRefreshFreshness().then((res) => {
      setSyncingFreshness(false);
      if (res.live) {
        bumpDataVersion();
        showToast('已同步 · 刚刚更新');
        return;
      }
      showToast(failureToastMessage(res.kind, '暂时未能同步数据源。'));
    });
  };

  const addReportSnippet = (snippet: Omit<SavedReportSnippet, 'id' | 'createdAt'>) => {
    setSavedSnippets((prev) => {
      const next: SavedReportSnippet[] = [
        {
          ...snippet,
          id: `snp_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
          createdAt: new Date().toISOString(),
        },
        ...prev.filter((item) => item.title !== snippet.title),
      ].slice(0, 8);
      try {
        window.sessionStorage.setItem(SNIPPETS_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // Ignore storage restriction
      }
      return next;
    });
  };

  const removeReportSnippet = (id: string) => {
    setSavedSnippets((prev) => {
      const next = prev.filter((item) => item.id !== id);
      try {
        window.sessionStorage.setItem(SNIPPETS_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // Ignore storage restriction
      }
      return next;
    });
  };

  useEffect(() => {
    const onHashChange = () => {
      const nextSearch = parseHashSearch();
      setCurrentPath(parseHashPath());
      setHashSearch(nextSearch);
      const urlRbac = readRbacFromUrl(nextSearch);
      if (urlRbac) {
        setRbacIdentity(urlRbac);
      }
      const sp = parseHashSearchParams(nextSearch);
      if (
        sp.has('window_days') ||
        sp.has('country') ||
        sp.has('source_domain') ||
        sp.has('include_vine')
      ) {
        setSliceFilters(parseSliceFiltersFromHash(nextSearch));
      }
      setSelectedFinding(null);
      setConnectModalOpen(false);
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    clearAnnouncements();
    window.scrollTo({ top: 0, behavior: 'auto' });
    if (currentPath === '/workbench/new') {
      const hashQuery = window.location.hash.split('?')[1] ?? '';
      if (new URLSearchParams(hashQuery).get('template')) {
        const nextHash = `#/reports?new=1&${hashQuery}`;
        window.history.replaceState(null, '', nextHash);
        setCurrentPath('/reports');
        setHashSearch(`?new=1&${hashQuery}`);
      }
    }
  }, [currentPath]);

  const showToast = (msg: string, actionId?: string) => {
    setToast({ msg, actionId });
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), actionId ? 7000 : 4000);
  };

  const dismissToast = () => {
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    setToast(null);
  };

  const openFinding = (finding: FindingItem, tab: 'listing_draft' | 'summary' | 'quotes' | 'handoff' = 'summary') => {
    setDrawerInitialTab(tab);
    setSelectedFinding(finding);
  };

  const navigate = (path: string, query?: string) => {
    if (query !== undefined) setPendingQuery(query);
    else if (!path.startsWith('/workbench/new')) setPendingQuery('');
    const idx = path.indexOf('?');
    const pathOnly = idx >= 0 ? path.slice(0, idx) || '/workbench' : path || '/workbench';
    const searchOnly = idx >= 0 ? path.slice(idx) : '';
    window.location.hash = `#${path}`;
    setCurrentPath(pathOnly);
    setHashSearch(searchOnly);
    window.scrollTo({ top: 0, behavior: 'auto' });
  };

  // Persist overview sliceFilters into hash URL (without firing hashchange or resetting ProductsPage tabs)
  useEffect(() => {
    if (!isOverviewRoute) return;
    const rawHash = window.location.hash.replace(/^#/, '');
    const [rawPath, rawQuery = ''] = rawHash.split('?');
    const pathPart = rawPath && rawPath !== '/' ? rawPath : '/workbench';
    const sp = new URLSearchParams(rawQuery);
    if (sliceFilters.window_days) sp.set('window_days', String(sliceFilters.window_days));
    else sp.delete('window_days');
    if (sliceFilters.country) sp.set('country', sliceFilters.country);
    else sp.delete('country');
    if (sliceFilters.source_domain) sp.set('source_domain', sliceFilters.source_domain);
    else sp.delete('source_domain');
    if (sliceFilters.include_vine) sp.set('include_vine', '1');
    else sp.delete('include_vine');
    const nextQs = sp.toString();
    const nextSearch = nextQs ? `?${nextQs}` : '';
    const nextHash = `#${pathPart}${nextSearch}`;
    if (nextSearch === rawQuery || (nextQs === rawQuery)) return;
    window.history.replaceState(null, '', nextHash);
    setHashSearch(nextSearch);
  }, [isOverviewRoute, sliceFilters]);

  const handleHandoff = async (
    finding: FindingItem,
    confirmedCauseNote?: string,
    opts?: HandoffSubmitOptions
  ): Promise<boolean> => {
    if (!authLevels.l1Summary) {
      showToast('请先在右上角「Sage App 专家」中至少开启 L1 授权，再确认交给专家。');
      setConnectModalOpen(true);
      return false;
    }
    if (finding.isSample || !finding.productId) {
      showToast('这是示例数据。接入你的商品后，才能交给专家。');
      return false;
    }
    const targetExpert = opts?.expertName?.trim() || finding.handoffTarget;
    const handoffTitle =
      finding.productTitle && !finding.title.includes(finding.productTitle)
        ? `${finding.productTitle}：${finding.title}`
        : finding.title;
    const itemType =
      finding.layer === 'opportunity' ? 'action' : finding.isSafety ? 'risk' : 'improve';
    const result = await postActionHandoff({
      product_id: finding.productId,
      theme_id: finding.themeId,
      title: handoffTitle,
      severity: finding.priority,
      item_type: itemType,
      confirmed_cause_note: confirmedCauseNote,
      selected_quote_ids: authLevels.l2QuotesMetrics ? opts?.selectedQuoteIds : undefined,
      expert_name: targetExpert,
      force_duplicate: opts?.forceDuplicate,
      duplicate_reason: opts?.duplicateReason,
    });
    if (result.duplicate) {
      bumpDataVersion();
      if (result.existingAction) {
        setSelectedFinding({
          ...finding,
          handoffState: 'in_progress',
          activeAction: result.existingAction,
          workflowStep: Math.max(finding.workflowStep ?? 1, 3),
          actionStatusLabel: result.existingAction.status_cn,
        });
      }
      showToast(result.message ?? '该议题已有进行中的交接记录，无需重复提交。');
      return true;
    }
    if (result.live && result.data) {
      setSelectedFinding(null);
      bumpDataVersion();
      showToast(
        `已打包交给「${targetExpert}」，当前状态：${result.data.status_cn}。执行进度已实时同步到卡片与效果回看。`,
        result.data.action_id
      );
      return true;
    }
    showToast(failureToastMessage(result.kind, '本次未能交给专家。', `请稍后重新提交给「${targetExpert}」。`));
    return false;
  };

  const activeAuthCount = Object.values(authLevels).filter(Boolean).length;

  if (isSsoRoute) {
    return (
      <NavigateContext.Provider value={navigate}>
        <main id="main-content" className="page-container">
          <SsoPage />
        </main>
        <LiveAnnouncer />
      </NavigateContext.Provider>
    );
  }

  const renderPage = () => {
    if (currentPath === '/onboarding') {
      return <OnboardingPage onNavigate={navigate} onToast={showToast} onDataMutated={bumpDataVersion} />;
    }
    if (currentPath === '/products') {
      return (
        <ProductsPage
          routeSearch={hashSearch}
          refreshVersion={overviewVersion}
          activeRole={activeRole}
          rbacIdentity={rbacIdentity}
          onRoleChange={setActiveRole}
          availableFilters={availableFilters}
          vineExcludedCount={vineExcludedCount}
          externalFilters={{
            window_days: sliceFilters.window_days ?? undefined,
            country: sliceFilters.country ?? undefined,
            source_domain: sliceFilters.source_domain ?? undefined,
            include_vine: sliceFilters.include_vine,
          }}
          onExternalFiltersChange={(next) => setSliceFilters(next)}
          onSelectFinding={(f, tab) => openFinding(f, tab ?? 'summary')}
          onDataMutated={bumpDataVersion}
          onNavigate={navigate}
          onToast={showToast}
        />
      );
    }
    if (currentPath.startsWith('/products/')) {
      const pid = currentPath.replace('/products/', '');
      return (
        <ProductsPage
          productId={pid}
          routeSearch={hashSearch}
          refreshVersion={overviewVersion}
          activeRole={activeRole}
          rbacIdentity={rbacIdentity}
          onRoleChange={setActiveRole}
          availableFilters={availableFilters}
          vineExcludedCount={vineExcludedCount}
          externalFilters={{
            window_days: sliceFilters.window_days ?? undefined,
            country: sliceFilters.country ?? undefined,
            source_domain: sliceFilters.source_domain ?? undefined,
            include_vine: sliceFilters.include_vine,
          }}
          onExternalFiltersChange={(next) => setSliceFilters(next)}
          onSelectFinding={(f, tab) => openFinding(f, tab ?? 'summary')}
          onDataMutated={bumpDataVersion}
          onNavigate={navigate}
          onToast={showToast}
        />
      );
    }
    if (currentPath === '/workbench/new') {
      const hashQuery = window.location.hash.split('?')[1] ?? '';
      if (new URLSearchParams(hashQuery).get('template')) {
        return (
          <ReportsPage
            routeSearch={`?new=1&${hashQuery}`}
            refreshVersion={overviewVersion}
            activeRole={activeRole}
            onRoleChange={setActiveRole}
            savedSnippets={savedSnippets}
            onRemoveSnippet={removeReportSnippet}
            onSelectFinding={(f) => openFinding(f, 'summary')}
            onDataMutated={bumpDataVersion}
            onToast={showToast}
            onNavigate={navigate}
          />
        );
      }
      return (
        <QueryPage
          initialQuery={pendingQuery}
          routeSearch={hashSearch}
          refreshVersion={overviewVersion}
          activeRole={activeRole}
          onRoleChange={setActiveRole}
          externalFilters={{
            window_days: sliceFilters.window_days ?? undefined,
            country: sliceFilters.country ?? undefined,
            source_domain: sliceFilters.source_domain ?? undefined,
            include_vine: sliceFilters.include_vine,
          }}
          onExternalFiltersChange={(next) => setSliceFilters(next)}
          savedSnippetsCount={savedSnippets.length}
          onSelectFinding={(f) => openFinding(f, 'summary')}
          onSaveReportSnippet={addReportSnippet}
          onToast={showToast}
          onNavigate={navigate}
          onLabelCorrected={bumpDataVersion}
          onDataMutated={bumpDataVersion}
        />
      );
    }
    if (currentPath === '/actions') {
      return (
        <ActionsPage
          routeSearch={hashSearch}
          refreshVersion={overviewVersion}
          activeRole={activeRole}
          rbacIdentity={rbacIdentity}
          onRoleChange={setActiveRole}
          externalFilters={sliceFilters}
          onExternalFiltersChange={setSliceFilters}
          availableFilters={availableFilters}
          vineExcludedCount={vineExcludedCount}
          l4AutoEffectSync={authLevels.l4AutoEffectSync}
          onSelectFinding={(f) => openFinding(f, 'summary')}
          onActionUpdated={bumpDataVersion}
          onToast={showToast}
        />
      );
    }
    if (currentPath === '/reports') {
      return (
        <ReportsPage
          routeSearch={hashSearch}
          refreshVersion={overviewVersion}
          activeRole={activeRole}
          rbacIdentity={rbacIdentity}
          onRoleChange={setActiveRole}
          externalFilters={sliceFilters}
          onExternalFiltersChange={setSliceFilters}
          availableFilters={availableFilters}
          vineExcludedCount={vineExcludedCount}
          savedSnippets={savedSnippets}
          onRemoveSnippet={removeReportSnippet}
          onSelectFinding={(f) => openFinding(f, 'summary')}
          onDataMutated={bumpDataVersion}
          onToast={showToast}
          onNavigate={navigate}
        />
      );
    }
    if (currentPath === '/connectors' || currentPath === '/sources') {
      return (
        <ConnectorsPage
          routeSearch={hashSearch}
          refreshVersion={overviewVersion}
          rbacIdentity={rbacIdentity}
          onRbacIdentityChange={setRbacIdentity}
          onDataMutated={bumpDataVersion}
          onToast={showToast}
        />
      );
    }
    if (currentPath === '/workbench' || currentPath === '/') {
      return (
        <OverviewPage
          refreshVersion={overviewVersion}
          activeRole={activeRole}
          rbacIdentity={rbacIdentity}
          onRoleChange={setActiveRole}
          externalFilters={sliceFilters}
          onExternalFiltersChange={setSliceFilters}
          availableFilters={availableFilters}
          vineExcludedCount={vineExcludedCount}
          selectedOwnProductId={selectedOwnProductId}
          routeSearch={hashSearch}
          onFreshnessSynced={bumpDataVersion}
          onSelectFinding={(f, tab) => openFinding(f, tab)}
          onNavigate={navigate}
          onToast={showToast}
        />
      );
    }
    return (
      <div className="os-notfound-shell" data-testid="not-found-page">
        <StateView
          kind="empty"
          tag="404"
          title="页面不存在"
          message={`未找到路径「${currentPath}」，请检查链接地址或返回总览。`}
          actionLabel="返回总览"
          onAction={() => navigate('/workbench')}
        />
      </div>
    );
  };

  return (
    <NavigateContext.Provider value={navigate}>
      <div className="app-shell">
        <a
          href="#main-content"
          className="skip-link"
          onClick={(e) => {
            e.preventDefault();
            mainRef.current?.focus();
          }}
        >
          跳到主内容
        </a>
        <TopNav
          currentPath={currentPath}
          onNavigate={(p) => navigate(p)}
          onOpenConnectExpert={() => setConnectModalOpen(true)}
          onOpenCommandQuery={() => setCommandQueryOpen(true)}
          onAddMonitor={() => navigate('/onboarding')}
          activeAuthCount={activeAuthCount}
          activeRole={activeRole}
          rbacIdentity={rbacIdentity}
          onRoleChange={setActiveRole}
          workspaceName={workspaceName}
          ownProducts={ownProducts}
          selectedOwnProductId={selectedOwnProductId}
          onOwnProductChange={setSelectedOwnProductId}
          freshness={freshness}
          syncingFreshness={syncingFreshness}
          onSyncFreshness={handleGlobalFreshnessSync}
        />

        <main
          id="main-content"
          ref={mainRef}
          tabIndex={-1}
          className={`page-container ${isOverviewRoute ? 'page-container--wide' : ''}`}
        >
          <OfflineBanner />
          <RouteErrorBoundary resetKey={currentPath} onRetry={bumpDataVersion}>
            {renderPage()}
          </RouteErrorBoundary>
        </main>

        <FindingDrawer
          finding={selectedFinding}
          sourcePage={pageKey(currentPath)}
          activeRole={activeRole}
          authLevels={authLevels}
          refreshVersion={overviewVersion}
          freshness={freshness}
          initialTab={drawerInitialTab}
          allFindings={allOverviewFindings}
          onClose={() => setSelectedFinding(null)}
          onToast={showToast}
          onNavigate={(path) => {
            setSelectedFinding(null);
            navigate(path);
          }}
          onHandoff={handleHandoff}
          onNoteAppended={() => {
            bumpDataVersion();
            showToast('已将补充原话与说明追加到当前交接单，未重复建单。');
          }}
          onCauseConfirmed={bumpDataVersion}
          onLabelCorrected={() => {
            bumpDataVersion();
            showToast('标签已人工改判并写入，全工作台指标已实时重算。');
          }}
        />

        <CommandQueryModal
          open={commandQueryOpen}
          activeRole={activeRole}
          onClose={() => setCommandQueryOpen(false)}
          onSubmitQuery={(q) => {
            setCommandQueryOpen(false);
            const params = new URLSearchParams();
            params.set('q', q);
            if (sliceFilters.window_days) params.set('window_days', String(sliceFilters.window_days));
            if (sliceFilters.country) params.set('country', sliceFilters.country);
            if (sliceFilters.source_domain) params.set('source_domain', sliceFilters.source_domain);
            if (sliceFilters.include_vine) params.set('include_vine', '1');
            navigate(`/workbench/new?${params.toString()}`, q);
          }}
        />

        <ConnectExpertModal
          open={connectModalOpen}
          levels={authLevels}
          onChange={updateAuthLevels}
          onRevokeAll={() => {
            updateAuthLevels({
              l1Summary: false,
              l2QuotesMetrics: false,
              l3ProductMatrix: false,
              l4AutoEffectSync: false,
            });
            showToast('已一键撤销全部 Sage App 专家连接授权（不会删除历史交接与回看记录）。');
          }}
          onClose={() => setConnectModalOpen(false)}
        />

        <div aria-live="polite" aria-atomic="true">
          {toast && (
            <div
              className="toast"
              role="status"
              data-testid={toast.actionId ? 'handoff-success-toast' : 'app-toast'}
              style={toast.actionId ? { flexDirection: 'column', alignItems: 'flex-start', gap: 8 } : undefined}
            >
              <span>{toast.msg}</span>
              {toast.actionId && (
                <div className="row" style={{ gap: 8 }}>
                  <button
                    type="button"
                    className="btn btn-sm"
                    style={{
                      background: 'var(--bg-canvas)',
                      color: 'var(--ink-primary)',
                      minHeight: 26,
                    }}
                    onClick={dismissToast}
                  >
                    留在当前页
                  </button>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    style={{ minHeight: 26 }}
                    onClick={() => {
                      const aid = toast.actionId;
                      dismissToast();
                      navigate(`/actions?action_id=${encodeURIComponent(aid ?? '')}`);
                    }}
                  >
                    前往效果回看 →
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
        <LiveAnnouncer />
      </div>
    </NavigateContext.Provider>
  );
};

export default App;
