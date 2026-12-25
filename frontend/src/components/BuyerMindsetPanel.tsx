import React, { useMemo, useState } from 'react';
import { ProductDetail } from '../api/client';
import { buildBuyerMindset, MindsetQuote } from '../data/buyerMindset';
import { FindingItem } from '../data/mockData';
import { SageBadge } from './ui';

export interface BuyerMindsetPanelProps {
  detail: ProductDetail;
  findings: FindingItem[];
  onHandoffToProductExpert: (themeId: string, expectationTitle: string, themeName: string) => void;
  onOpenListingDraft: () => void;
}

export const BuyerMindsetPanel: React.FC<BuyerMindsetPanelProps> = ({
  detail,
  findings,
  onHandoffToProductExpert,
  onOpenListingDraft,
}) => {
  const bundle = useMemo(() => buildBuyerMindset(detail, findings), [detail, findings]);
  const [selectedKind, setSelectedKind] = useState<'scene' | 'persona'>('scene');
  const [selectedId, setSelectedId] = useState<string>(() => bundle.usageScenarios[0]?.id ?? '');
  const [showAllPersonas, setShowAllPersonas] = useState(false);
  const [showAllUnmet, setShowAllUnmet] = useState(false);

  const visiblePersonas = showAllPersonas
    ? bundle.buyerPersonas
    : bundle.buyerPersonas.slice(0, 3);
  const visibleUnmet = showAllUnmet
    ? bundle.unmetExpectations
    : bundle.unmetExpectations.slice(0, 3);

  const maxSceneCount = useMemo(
    () => Math.max(1, ...bundle.usageScenarios.map((s) => s.count)),
    [bundle.usageScenarios]
  );

  const activeDrilldown = useMemo<{ title: string; subtitle: string; quotes: MindsetQuote[] }>(() => {
    if (selectedKind === 'persona') {
      const p = bundle.buyerPersonas.find((x) => x.id === selectedId) ?? bundle.buyerPersonas[0];
      return {
        title: `画像原话：${p.title}`,
        subtitle: `占核心讨论 ${p.sharePct}% · 命中 ${p.count} 条关联记录`,
        quotes: p.quotes,
      };
    }
    const s = bundle.usageScenarios.find((x) => x.id === selectedId) ?? bundle.usageScenarios[0];
    return {
      title: `场景原话：${s.title}`,
      subtitle: `命中 ${s.count} 条 · 正向 ${s.posPct}% / 负向 ${s.negPct}%`,
      quotes: s.quotes,
    };
  }, [bundle, selectedKind, selectedId]);

  return (
    <div className="mindset-shell stack-md" data-testid="buyer-mindset-panel">
      {/* Compact Inline Header Bar (frees height so bilingual drilldown peeks into fold) */}
      <div className="mindset-topbar mindset-topbar--inline">
        <div className="mindset-topbar-meta">
          <h2 className="mindset-topbar-title">买家心智三维图谱</h2>
          <span className="mindset-topbar-pill">
            全渠道 {bundle.allChannelTotal.toLocaleString('en-US')} / 公开 {bundle.publicTotal.toLocaleString('en-US')} 条真实原话
          </span>
        </div>
        <button
          type="button"
          className="btn btn-primary btn-sm"
          data-testid="mindset-open-listing-draft-btn"
          onClick={onOpenListingDraft}
        >
          生成买家语言卖点草案
        </button>
      </div>

      {/* 3 Equal-Height Embossed Columns (4 : 4 : 4) */}
      <section className="grid-12 mindset-grid" data-testid="mindset-three-cols" aria-label="买家心智三维卡片">
        {/* Col 1: Usage Scenarios */}
        <article className="col-span-4 os-embossed-card mindset-card" data-testid="mindset-col-scenes">
          <div className="mindset-card-head">
            <h3 className="mindset-card-title">使用场景分布</h3>
            <span className="mindset-card-count">{bundle.usageScenarios.length} 类高频</span>
          </div>
          <div className="mindset-list">
            {bundle.usageScenarios.map((item) => {
              const active = selectedKind === 'scene' && selectedId === item.id;
              const widthPct = Math.max(12, Math.round((item.count / maxSceneCount) * 100));
              return (
                <button
                  key={item.id}
                  type="button"
                  className={`mindset-scene-btn ${active ? 'is-active' : ''}`}
                  data-testid={`mindset-scene-${item.id}`}
                  onClick={() => {
                    setSelectedKind('scene');
                    setSelectedId(item.id);
                  }}
                >
                  <div className="mindset-scene-row">
                    <span className="mindset-scene-name">{item.title}</span>
                    <span className="mindset-scene-num">{item.count} 条</span>
                  </div>
                  <div className="mindset-bar-track" aria-hidden="true">
                    <span className="mindset-bar-fill" style={{ width: `${widthPct}%` }} />
                  </div>
                  <div className="mindset-scene-meta">
                    <span className="mindset-scene-sub">{item.subtitle}</span>
                    <span className="mindset-scene-polarity">
                      正 {item.posPct}% · 负 {item.negPct}%
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </article>

        {/* Col 2: Core Buyer Personas */}
        <article className="col-span-4 os-embossed-card mindset-card" data-testid="mindset-col-personas">
          <div className="mindset-card-head">
            <h3 className="mindset-card-title">核心买家画像</h3>
            <span className="mindset-card-count">{bundle.buyerPersonas.length} 类人群</span>
          </div>
          <div className="mindset-list">
            {visiblePersonas.map((p) => {
              const active = selectedKind === 'persona' && selectedId === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  className={`mindset-persona-btn ${active ? 'is-active' : ''}`}
                  data-testid={`mindset-persona-${p.id}`}
                  onClick={() => {
                    setSelectedKind('persona');
                    setSelectedId(p.id);
                  }}
                >
                  <div className="mindset-persona-head">
                    <span className="mindset-persona-name">{p.title}</span>
                    <SageBadge variant="verified">{p.sharePct}%</SageBadge>
                  </div>
                  <div className="mindset-persona-tags">
                    {p.tags.map((tag) => (
                      <span key={tag} className="mindset-tag-chip">{tag}</span>
                    ))}
                  </div>
                  <p className="mindset-persona-excerpt">“{p.excerptZh}”</p>
                </button>
              );
            })}
            {bundle.buyerPersonas.length > 3 && (
              <button
                type="button"
                className="btn btn-ghost btn-sm mindset-unmet-toggle"
                data-testid="mindset-personas-toggle"
                onClick={() => setShowAllPersonas((prev) => !prev)}
              >
                {showAllPersonas ? '收起' : `展开其余 ${bundle.buyerPersonas.length - 3} 类人群 ›`}
              </button>
            )}
          </div>
        </article>

        {/* Col 3: Unmet Expectations & Redesign Opportunities */}
        <article className="col-span-4 os-embossed-card mindset-card" data-testid="mindset-col-unmet">
          <div className="mindset-card-head">
            <h3 className="mindset-card-title">未满足期望与改款机会</h3>
            <span className="mindset-card-count">{bundle.unmetExpectations.length} 项诉求</span>
          </div>
          <div className="mindset-list">
            {visibleUnmet.map((u) => (
              <div key={u.id} className="mindset-unmet-item" data-testid={`mindset-unmet-${u.id}`}>
                <div className="mindset-unmet-head">
                  <div className="mindset-unmet-title-wrap">
                    <SageBadge variant={u.priority === 'P0' ? 'risk' : 'neutral'}>{u.priority}</SageBadge>
                    <span className="mindset-unmet-title">{u.title}</span>
                  </div>
                  <span className="mindset-unmet-count">{u.negCount} 条负向</span>
                </div>
                <p className="mindset-unmet-detail">{u.detail}</p>
                <div className="mindset-unmet-foot">
                  <span className="mindset-unmet-theme">对应主题：{u.themeName}</span>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm mindset-handoff-btn"
                    data-testid={`mindset-handoff-product-btn-${u.id}`}
                    onClick={() => onHandoffToProductExpert(u.themeId, u.title, u.themeName)}
                  >
                    交给砺器（硬件研发）→
                  </button>
                </div>
              </div>
            ))}
            {bundle.unmetExpectations.length > 3 && (
              <button
                type="button"
                className="btn btn-ghost btn-sm mindset-unmet-toggle"
                data-testid="mindset-unmet-toggle"
                onClick={() => setShowAllUnmet((prev) => !prev)}
              >
                {showAllUnmet ? '收起' : `展开其余 ${bundle.unmetExpectations.length - 3} 项诉求 ›`}
              </button>
            )}
          </div>
        </article>
      </section>

      {/* Bilingual Quote Drilldown Panel */}
      <section className="os-embossed-card mindset-drilldown" data-testid="mindset-drilldown-panel" aria-label="双语原话下钻">
        <div className="mindset-drilldown-head">
          <div>
            <h3 className="mindset-card-title">{activeDrilldown.title}</h3>
            <p className="mindset-drilldown-sub">{activeDrilldown.subtitle}</p>
          </div>
          <div className="row" style={{ gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <span className="mindset-card-count">共 {activeDrilldown.quotes.length} 条精选双语原话</span>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              data-testid="mindset-scene-draft-btn"
              onClick={onOpenListingDraft}
            >
              基于此场景生成卖点草案 →
            </button>
          </div>
        </div>
        <div className="mindset-quotes-grid">
          {activeDrilldown.quotes.map((q) => (
            <div key={q.id} className="mindset-quote-card" data-testid="mindset-drilldown-quote">
              <div className="mindset-quote-meta">
                <div className="row" style={{ gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                  <span className="os-quote-channel-badge">
                    {q.platform}
                    {q.countryCode ? ` ${q.countryCode}` : ''}
                  </span>
                  {q.rating !== null && (
                    <span
                      className={`os-quote-star-badge ${
                        q.rating <= 2 ? 'is-risk' : q.rating >= 4 ? 'is-verified' : ''
                      }`}
                    >
                      {q.rating}★
                    </span>
                  )}
                </div>
                <span>{q.date}</span>
              </div>
              <p className="mindset-quote-zh">{q.zh}</p>
              {q.original && q.original !== q.zh && (
                <p className="mindset-quote-en">{q.original}</p>
              )}
            </div>
          ))}
        </div>
      </section>
    </div>
  );
};
