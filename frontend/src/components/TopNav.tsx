import React from 'react';

export interface TopNavProps {
  currentPath: string;
  onNavigate: (path: string) => void;
  onOpenConnectExpert: () => void;
  activeAuthCount: number;
}

const PRIMARY_NAV = [
  { label: '总览', path: '/workbench' },
  { label: '商品', path: '/products' },
  { label: '查数', path: '/workbench/new' },
  { label: '效果回看', path: '/actions' },
  { label: '报告', path: '/reports' },
];

export const TopNav: React.FC<TopNavProps> = ({
  currentPath,
  onNavigate,
  onOpenConnectExpert,
  activeAuthCount,
}) => {
  const isNavActive = (path: string) => {
    if (path === '/workbench') return currentPath === '/workbench' || currentPath === '/';
    if (path === '/products') return currentPath === '/products' || currentPath.startsWith('/products/');
    return currentPath === path;
  };

  return (
    <header className="top-nav">
      <div className="top-nav-inner">
        <div
          className="brand-mark"
          onClick={() => onNavigate('/workbench')}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') onNavigate('/workbench');
          }}
        >
          <span className="brand-dot">S</span>
          <span>Sage 客户声音工作台</span>
        </div>

        <nav className="nav-links" aria-label="主导航">
          {PRIMARY_NAV.map((item) => (
            <button
              key={item.path}
              type="button"
              className={`nav-item ${isNavActive(item.path) ? 'active' : ''}`}
              onClick={() => onNavigate(item.path)}
            >
              {item.label}
            </button>
          ))}
        </nav>

        <div className="nav-actions">
          <button
            type="button"
            className={`icon-link-btn ${currentPath === '/connectors' ? 'active' : ''}`}
            onClick={() => onNavigate('/connectors')}
            title="连接与设置"
          >
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <circle cx="12" cy="12" r="3" />
              <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.08a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.08a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.08a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
            </svg>
            <span>连接与设置</span>
          </button>

          <button type="button" className="btn btn-primary" onClick={onOpenConnectExpert}>
            <span>连接专家</span>
            <span
              style={{
                background: 'rgba(255,255,255,0.2)',
                padding: '1px 6px',
                borderRadius: 'var(--radius-full)',
                fontSize: 11,
              }}
            >
              L{activeAuthCount}
            </span>
          </button>
        </div>
      </div>
    </header>
  );
};
