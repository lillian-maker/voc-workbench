import React, { useEffect, useState } from 'react';
import { SageButton } from './ui/SageButton';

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

function useCompactNav(breakpointPx = 1180): boolean {
  const [compact, setCompact] = useState<boolean>(() =>
    typeof window !== 'undefined' ? window.innerWidth < breakpointPx : false
  );

  useEffect(() => {
    if (typeof window === 'undefined') return undefined;
    const mq = window.matchMedia(`(max-width: ${breakpointPx - 1}px)`);
    const update = () => setCompact(window.innerWidth < breakpointPx);
    update();
    mq.addEventListener('change', update);
    window.addEventListener('resize', update);
    return () => {
      mq.removeEventListener('change', update);
      window.removeEventListener('resize', update);
    };
  }, [breakpointPx]);

  return compact;
}

export const TopNav: React.FC<TopNavProps> = ({
  currentPath,
  onNavigate,
  onOpenConnectExpert,
  activeAuthCount,
}) => {
  const compact = useCompactNav(1180);

  const isNavActive = (path: string) => {
    if (path === '/workbench') return currentPath === '/workbench' || currentPath === '/';
    if (path === '/products') return currentPath === '/products' || currentPath.startsWith('/products/');
    return currentPath === path;
  };

  const authDotTone =
    activeAuthCount === 4 ? 'is-ok' : activeAuthCount > 0 ? 'is-partial' : 'is-off';

  return (
    <header className="top-nav">
      <div className="top-nav-inner">
        <button type="button" className="brand-mark" onClick={() => onNavigate('/workbench')}>
          <svg
            className="brand-ribbon-svg"
            aria-hidden="true"
            focusable="false"
            width="22"
            height="24"
            viewBox="0 0 128 168"
            fill="none"
          >
            <defs>
              <linearGradient id="wb-ribbon-body" x1="19" y1="55" x2="133" y2="193" gradientUnits="userSpaceOnUse">
                <stop stopColor="#AEC8E2" />
                <stop offset="1" stopColor="#7396BC" />
              </linearGradient>
              <linearGradient id="wb-ribbon-upper" x1="61" y1="89" x2="117" y2="27" gradientUnits="userSpaceOnUse">
                <stop stopColor="#396397" />
                <stop offset="1" stopColor="#7396BC" />
              </linearGradient>
              <linearGradient id="wb-ribbon-fold" x1="68" y1="94" x2="96" y2="146" gradientUnits="userSpaceOnUse">
                <stop stopColor="#7396BC" />
                <stop offset="1" stopColor="#396397" />
              </linearGradient>
              <linearGradient id="wb-ribbon-lower" x1="17" y1="207" x2="99" y2="151" gradientUnits="userSpaceOnUse">
                <stop stopColor="#7396BC" />
                <stop offset="1" stopColor="#396397" />
              </linearGradient>
            </defs>
            <g transform="translate(4 4) scale(.76 .72)">
              <path
                fill="url(#wb-ribbon-body)"
                d="M101 27C72 32 38 49 18 72C3 89 3 108 20 121C35 133 58 141 79 147C54 157 28 164 12 176C-7 189-3 209 16 217C39 227 85 213 117 194C142 179 151 160 139 143C128 126 104 112 63 95C85 85 111 76 125 61C143 42 132 22 101 27Z"
              />
              <path
                fill="url(#wb-ribbon-upper)"
                d="M101 27C87 29 76 33 65 39C43 52 34 69 43 82C47 88 54 92 63 95C85 85 111 76 125 61C143 42 132 22 101 27Z"
              />
              <path
                fill="url(#wb-ribbon-fold)"
                d="M63 95C84 103 107 112 117 120C124 133 106 145 79 147C85 136 57 109 63 95Z"
              />
              <path
                fill="url(#wb-ribbon-lower)"
                d="M79 147C105 153 120 165 112 183C104 201 76 212 45 219C33 222 23 220 16 217C-3 209-7 189 12 176C28 164 54 157 79 147Z"
              />
              <path
                fill="#7396BC"
                d="M144 0C148 15 150 18 165 22C150 26 148 29 144 44C140 29 138 26 123 22C138 18 140 15 144 0Z"
              />
            </g>
          </svg>
          <span className="brand-wordmark">
            {compact ? 'Sage 客户声音' : 'Sage 客户声音工作台'}
          </span>
          <span className="sr-only">，回到总览</span>
        </button>

        <nav className="nav-links" aria-label="主导航">
          {PRIMARY_NAV.map((item) => (
            <button
              key={item.path}
              type="button"
              className={`nav-item ${isNavActive(item.path) ? 'active' : ''}`}
              aria-current={isNavActive(item.path) ? 'page' : undefined}
              onClick={() => onNavigate(item.path)}
            >
              {item.label}
            </button>
          ))}
        </nav>

        <div className="nav-actions">
          <SageButton
            variant="secondary"
            size="sm"
            className={`nav-connectors-btn ${currentPath === '/connectors' || currentPath === '/sources' ? 'is-active' : ''}`}
            onClick={() => onNavigate('/connectors')}
            aria-current={currentPath === '/connectors' || currentPath === '/sources' ? 'page' : undefined}
            aria-label="数据源与设置"
          >
            <svg
              aria-hidden="true"
              focusable="false"
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.75"
            >
              <circle cx="12" cy="12" r="3" />
              <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.08a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51h.08a1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.08a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
            </svg>
            <span>{compact ? '数据源' : '数据源与设置'}</span>
          </SageButton>

          <button
            type="button"
            className="btn-status-pill nav-expert-btn"
            onClick={onOpenConnectExpert}
            aria-haspopup="dialog"
          >
            <i className={`status-pill-dot ${authDotTone}`} aria-hidden="true" />
            <span>{compact ? `专家 (${activeAuthCount})` : 'Sage App 专家'}</span>
            <span className="sr-only">，管理专家协作授权，当前已开启 {activeAuthCount} 项数据授权</span>
          </button>
        </div>
      </div>
    </header>
  );
};
