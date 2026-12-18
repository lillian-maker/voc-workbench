import React, { useEffect, useRef, useState } from 'react';
import { ConnectExpertModal, ExpertAuthLevels } from './components/ConnectExpertModal';
import { FindingDrawer } from './components/FindingDrawer';
import { LiveAnnouncer } from './components/LiveAnnouncer';
import { TopNav } from './components/TopNav';
import { NavigateContext } from './a11y/navigate';
import { pageKey } from './api/events';
import { postActionHandoff } from './api/client';
import { failureToastMessage, OfflineBanner } from './components/StateView';
import { FindingItem } from './data/mockData';
import { ActionsPage } from './pages/ActionsPage';
import { ConnectorsPage } from './pages/ConnectorsPage';
import { OnboardingPage } from './pages/OnboardingPage';
import { OverviewPage } from './pages/OverviewPage';
import { ProductsPage } from './pages/ProductsPage';
import { QueryPage } from './pages/QueryPage';
import { ReportsPage } from './pages/ReportsPage';
import { SsoPage } from './pages/SsoPage';

function parseHashPath(): string {
  const raw = window.location.hash.replace(/^#/, '');
  if (!raw || raw === '/') return '/workbench';
  const [pathOnly] = raw.split('?');
  return pathOnly || '/workbench';
}

export const App: React.FC = () => {
  const [currentPath, setCurrentPath] = useState<string>(parseHashPath);
  const [pendingQuery, setPendingQuery] = useState<string>('');
  const [selectedFinding, setSelectedFinding] = useState<FindingItem | null>(null);
  const [connectModalOpen, setConnectModalOpen] = useState(false);
  const [authLevels, setAuthLevels] = useState<ExpertAuthLevels>({
    l1Summary: true,
    l2QuotesMetrics: true,
    l3ProductMatrix: true,
    l4AutoEffectSync: true,
  });
  const [toastMsg, setToastMsg] = useState<string | null>(null);
  const [overviewVersion, setOverviewVersion] = useState(0);
  const toastTimer = useRef<number | null>(null);
  const mainRef = useRef<HTMLElement>(null);

  useEffect(() => {
    const onHashChange = () => {
      setCurrentPath(parseHashPath());
      // Back/forward while a dialog is open must not leave it covering the new page.
      setSelectedFinding(null);
      setConnectModalOpen(false);
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  useEffect(() => {
    if (currentPath === '/workbench/new') {
      const hashQuery = window.location.hash.split('?')[1] ?? '';
      if (new URLSearchParams(hashQuery).get('template')) {
        const nextHash = `#/reports?new=1&${hashQuery}`;
        window.history.replaceState(null, '', nextHash);
        setCurrentPath('/reports');
      }
    }
  }, [currentPath]);

  const showToast = (msg: string) => {
    setToastMsg(msg);
    if (toastTimer.current) window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToastMsg(null), 4000);
  };

  const navigate = (path: string, query?: string) => {
    if (query !== undefined) setPendingQuery(query);
    window.location.hash = `#${path}`;
    setCurrentPath(path);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleHandoff = async (finding: FindingItem, confirmedCauseNote?: string) => {
    if (!authLevels.l1Summary) {
      showToast('请先在右上角「连接专家」中至少开启 L1 授权，再打包交接给 Sage App 的专家。');
      setConnectModalOpen(true);
      return;
    }
    if (finding.isSample || !finding.productId) {
      showToast('这是示例数据。接入你的商品后，才能交给 Sage App 的专家。');
      return;
    }
    setSelectedFinding(null);
    const handoffTitle =
      finding.productTitle && !finding.title.includes(finding.productTitle)
        ? `${finding.productTitle}：${finding.title}`
        : finding.title;
    const result = await postActionHandoff({
      product_id: finding.productId,
      theme_id: finding.themeId,
      title: handoffTitle,
      severity: finding.priority,
      item_type: finding.isSafety ? 'risk' : 'improve',
      confirmed_cause_note: confirmedCauseNote,
    });
    if (result.live && result.data) {
      setOverviewVersion((v) => v + 1);
      showToast(
        `已交给 Sage App「${finding.handoffTarget}」，当前状态：${result.data.status_cn}。执行进度将自动同步到效果回看。`
      );
      return;
    }
    showToast(failureToastMessage(result.kind, '本次未能交接。', `请稍后重新提交给 Sage App「${finding.handoffTarget}」。`));
  };

  const activeAuthCount = Object.values(authLevels).filter(Boolean).length;

  if (currentPath === '/sso') {
    // Sign-in runs before any workbench data loads, so no navigation or page requests here.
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
      return <OnboardingPage onNavigate={navigate} onToast={showToast} />;
    }
    if (currentPath === '/products') {
      return (
        <ProductsPage onNavigate={navigate} onToast={showToast} />
      );
    }
    if (currentPath.startsWith('/products/')) {
      const pid = currentPath.replace('/products/', '');
      return (
        <ProductsPage productId={pid} onNavigate={navigate} onToast={showToast} />
      );
    }
    if (currentPath === '/workbench/new') {
      const hashQuery = window.location.hash.split('?')[1] ?? '';
      if (new URLSearchParams(hashQuery).get('template')) {
        return <ReportsPage onToast={showToast} onNavigate={navigate} />;
      }
      return (
        <QueryPage
          initialQuery={pendingQuery}
          onToast={showToast}
          onNavigate={navigate}
          onLabelCorrected={() => setOverviewVersion((v) => v + 1)}
        />
      );
    }
    if (currentPath === '/actions') {
      return <ActionsPage onSelectFinding={setSelectedFinding} />;
    }
    if (currentPath === '/reports') {
      return <ReportsPage onToast={showToast} onNavigate={navigate} />;
    }
    if (currentPath === '/connectors') {
      return <ConnectorsPage onToast={showToast} />;
    }
    return (
      <OverviewPage
        refreshVersion={overviewVersion}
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
          // Hash routing owns location.hash, so move focus without changing the URL.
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
        onClose={() => setSelectedFinding(null)}
        onHandoff={handleHandoff}
        onCauseConfirmed={() => setOverviewVersion((v) => v + 1)}
        onLabelCorrected={() => {
          setOverviewVersion((v) => v + 1);
          showToast('标签已人工改判并写入，全工作台指标已实时重算。');
        }}
      />

      <ConnectExpertModal
        open={connectModalOpen}
        levels={authLevels}
        onChange={setAuthLevels}
        onRevokeAll={() => {
          setAuthLevels({
            l1Summary: false,
            l2QuotesMetrics: false,
            l3ProductMatrix: false,
            l4AutoEffectSync: false,
          });
          showToast('已一键撤销全部 Sage App 专家连接授权。');
        }}
        onClose={() => setConnectModalOpen(false)}
      />

      <div aria-live="polite" aria-atomic="true">
        {toastMsg && (
          <div className="toast" role="status">
            <span>{toastMsg}</span>
          </div>
        )}
      </div>
      <LiveAnnouncer />
    </div>
    </NavigateContext.Provider>
  );
};

export default App;
