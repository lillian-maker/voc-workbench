import React, { useEffect, useRef, useState } from 'react';
import { ConnectExpertModal, ExpertAuthLevels } from './components/ConnectExpertModal';
import { FindingDrawer, HandoffSubmitOptions } from './components/FindingDrawer';
import { LiveAnnouncer } from './components/LiveAnnouncer';
import { TopNav } from './components/TopNav';
import { NavigateContext } from './a11y/navigate';
import { clearAnnouncements } from './a11y/announce';
import { pageKey } from './api/events';
import {
  getExpertAuth,
  postActionHandoff,
  putExpertAuth,
  SavedReportSnippet,
} from './api/client';
import { failureToastMessage, OfflineBanner } from './components/StateView';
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
const SNIPPETS_STORAGE_KEY = 'wb_saved_report_snippets';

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

function loadInitialRole(): RolePerspective {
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
  const [activeRole, setActiveRoleState] = useState<RolePerspective>(loadInitialRole);
  const [savedSnippets, setSavedSnippets] = useState<SavedReportSnippet[]>(loadInitialSnippets);
  const [selectedFinding, setSelectedFinding] = useState<FindingItem | null>(null);
  const [connectModalOpen, setConnectModalOpen] = useState(false);
  const [authLevels, setAuthLevels] = useState<ExpertAuthLevels>({
    l1Summary: true,
    l2QuotesMetrics: true,
    l3ProductMatrix: true,
    l4AutoEffectSync: true,
  });

  const isSsoRoute = currentPath === '/sso';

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
  const [toast, setToast] = useState<ToastState | null>(null);
  const [overviewVersion, setOverviewVersion] = useState(0);
  const toastTimer = useRef<number | null>(null);
  const mainRef = useRef<HTMLElement>(null);

  const setActiveRole = (next: RolePerspective) => {
    setActiveRoleState(next);
    try {
      window.sessionStorage.setItem(ROLE_STORAGE_KEY, next);
    } catch {
      // Ignore storage restriction
    }
  };

  const bumpDataVersion = () => setOverviewVersion((v) => v + 1);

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
      setCurrentPath(parseHashPath());
      setHashSearch(parseHashSearch());
      setSelectedFinding(null);
      setConnectModalOpen(false);
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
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

  const handleHandoff = async (
    finding: FindingItem,
    confirmedCauseNote?: string,
    opts?: HandoffSubmitOptions
  ) => {
    if (!authLevels.l1Summary) {
      showToast('请先在右上角「Sage App 专家」中至少开启 L1 授权，再确认交给专家。');
      setConnectModalOpen(true);
      return;
    }
    if (finding.isSample || !finding.productId) {
      showToast('这是示例数据。接入你的商品后，才能交给专家。');
      return;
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
      return;
    }
    setSelectedFinding(null);
    if (result.live && result.data) {
      bumpDataVersion();
      showToast(
        `已打包交给「${targetExpert}」，当前状态：${result.data.status_cn}。执行进度已实时同步到卡片与效果回看。`,
        result.data.action_id
      );
      return;
    }
    showToast(failureToastMessage(result.kind, '本次未能交给专家。', `请稍后重新提交给「${targetExpert}」。`));
  };

  const activeAuthCount = Object.values(authLevels).filter(Boolean).length;

  if (currentPath === '/sso') {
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
          onRoleChange={setActiveRole}
          onSelectFinding={setSelectedFinding}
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
          onRoleChange={setActiveRole}
          onSelectFinding={setSelectedFinding}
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
            onSelectFinding={setSelectedFinding}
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
          savedSnippetsCount={savedSnippets.length}
          onSelectFinding={setSelectedFinding}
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
          onRoleChange={setActiveRole}
          l4AutoEffectSync={authLevels.l4AutoEffectSync}
          onSelectFinding={setSelectedFinding}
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
          onRoleChange={setActiveRole}
          savedSnippets={savedSnippets}
          onRemoveSnippet={removeReportSnippet}
          onSelectFinding={setSelectedFinding}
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
          onDataMutated={bumpDataVersion}
          onToast={showToast}
        />
      );
    }
    return (
      <OverviewPage
        refreshVersion={overviewVersion}
        activeRole={activeRole}
        onRoleChange={setActiveRole}
        routeSearch={hashSearch}
        onFreshnessSynced={bumpDataVersion}
        onSelectFinding={setSelectedFinding}
        onNavigate={navigate}
        onToast={showToast}
      />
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
          activeAuthCount={activeAuthCount}
        />

        <main id="main-content" ref={mainRef} tabIndex={-1} className="page-container">
          <OfflineBanner />
          {renderPage()}
        </main>

        <FindingDrawer
          finding={selectedFinding}
          sourcePage={pageKey(currentPath)}
          activeRole={activeRole}
          authLevels={authLevels}
          refreshVersion={overviewVersion}
          onClose={() => setSelectedFinding(null)}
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
