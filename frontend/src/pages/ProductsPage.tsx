import React, { useEffect, useMemo, useRef, useState } from 'react';
import { HorizontalBarChart } from '../components/Charts';
import { Dialog } from '../components/Dialog';
import { InlineLabelCorrector } from '../components/InlineLabelCorrector';
import { FailureState, failureToastMessage, StaleBanner, StateView } from '../components/StateView';
import { hasActiveSliceFilters, SliceFilterBar } from '../components/SliceFilterBar';
import {
  getOverview,
  getProduct,
  getProducts,
  MatrixCell,
  MatrixDimension,
  postRefreshFreshness,
  ProductDetail,
  ProductQuote,
  SliceFilters,
} from '../api/client';
import { buildRouteWithContext, parseHashSearchParams, parseSliceFiltersFromHash } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { trackEvent } from '../api/events';
import { LabelFeedback } from '../components/LabelFeedback';
import { findingFromApi } from '../data/findings';
import { fmtNps } from '../data/format';
import { FindingItem, RolePerspective } from '../data/mockData';
import { filterSubIssuesForFinding } from '../data/subIssueFilter';

interface Props {
  productId?: string;
  routeSearch?: string;
  refreshVersion?: number;
  activeRole?: RolePerspective;
  onSelectFinding?: (finding: FindingItem) => void;
  onDataMutated?: () => void;
  onNavigate: (path: string) => void;
  onToast: (msg: string) => void;
}

type ProductTab = '健康与问题诊断' | '卖点与竞品对比' | '原话明细库' | '口碑与履约';
const PRODUCT_TABS: ProductTab[] = ['健康与问题诊断', '卖点与竞品对比', '原话明细库', '口碑与履约'];

type MatrixMode = 'negative' | 'positive' | 'mention';
const MATRIX_MODES: { key: MatrixMode; label: string; hint: string }[] = [
  { key: 'negative', label: '看短板（差评率）', hint: '同分母对比：主题内差评占比越低越好（本品 vs 竞品中位）' },
  { key: 'positive', label: '看卖点（好评率）', hint: '同分母对比：主题内好评占比越高越好 · 自动切换正向卖点名' },
  { key: 'mention', label: '看热度（提及率）', hint: '占该商品全部已归类评价的占比 · 识别高关注维度' },
];

type MatrixSortKey = 'default' | 'lead_max' | 'lag_max' | 'safety_first';
const MATRIX_SORTS: { key: MatrixSortKey; label: string }[] = [
  { key: 'default', label: '高频顺序' },
  { key: 'lead_max', label: '本品领先最大（反击机会）' },
  { key: 'lag_max', label: '本品落后最大（止损短板）' },
  { key: 'safety_first', label: '安全 / 高频维度' },
];

const DOMAIN_CN: Record<string, string> = {
  review: '公开评论',
  return: '退货原因',
  service_ticket: '客服工单',
  buyer_message: '买家消息',
  order: '订单备注',
};

const fmtRating = (r: number | null) => (r === null ? '—' : `${r.toFixed(2)}★`);
const fmtPct = (n: number) => `${n.toFixed(1)}%`;

const QuoteCard: React.FC<{ q: ProductQuote }> = ({ q }) => {
  const isPrivate = Boolean(q.source_domain && q.source_domain !== 'review');
  const channelText = DOMAIN_CN[q.source_domain] ?? (q.platform === 'amazon' ? 'Amazon' : q.platform);
  return (
    <div className="quote-card">
      <div className="quote-meta">
        <span>
          <strong>匿名买家</strong> · {channelText} · {q.lang_cn}
          {q.theme_name ? ` · ${q.theme_name}` : ''}
        </span>
        <span>
          {q.rating !== null ? (
            <>
              <span aria-hidden="true">{`${'★'.repeat(q.rating)}${'☆'.repeat(5 - q.rating)}`}</span>
              <span className="sr-only">{q.rating} 星</span>
            </>
          ) : (
            <span>{isPrivate ? channelText : '匿名评分'}</span>
          )}{' '}
          · {q.occurred_at}
        </span>
      </div>
      <p className="quote-original">{q.original}</p>
      {q.lang !== 'zh' && q.zh && <p className="quote-zh">{q.zh}</p>}
    </div>
  );
};

export const ProductsPage: React.FC<Props> = ({
  productId,
  routeSearch = '',
  refreshVersion = 0,
  activeRole = '老板',
  onSelectFinding,
  onDataMutated,
  onNavigate,
  onToast,
}) => {
  const [activeTab, setActiveTab] = useState<ProductTab>('健康与问题诊断');
  const [matrixMode, setMatrixMode] = useState<MatrixMode>('negative');
  const [matrixSort, setMatrixSort] = useState<MatrixSortKey>('default');
  const [matrixHighlighted, setMatrixHighlighted] = useState(false);
  const [syncingFreshness, setSyncingFreshness] = useState(false);
  const [quoteThemeFilter, setQuoteThemeFilter] = useState<string>('');
  const [quoteSentFilter, setQuoteSentFilter] = useState<string>('');
  const [quoteRatingFilter, setQuoteRatingFilter] = useState<string>('');
  const [quoteLangFilter, setQuoteLangFilter] = useState<string>('');
  const [filters, setFilters] = useState<SliceFilters>(() => parseSliceFiltersFromHash(routeSearch));
  const filtersKey = JSON.stringify(filters);
  const [view, loadView] = useResource(() => getProducts(filters), [filtersKey, refreshVersion]);
  const [overviewRes] = useResource(() => getOverview({ ...filters, all: true }), [filtersKey, refreshVersion]);
  const [detail, loadDetail] = useResource(
    () => (productId ? getProduct(productId, filters) : Promise.resolve({ live: true, kind: 'not_found' as const })),
    [productId, filtersKey, refreshVersion]
  );
  const [cellModal, setCellModal] = useState<{ title: string; claimId: string; themeId: string; cell: MatrixCell } | null>(
    null
  );
  const matrixSectionRef = useRef<HTMLElement | null>(null);
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  const liveFindings = useMemo<FindingItem[]>(
    () =>
      overviewRes.state === 'ready' && overviewRes.data.findings
        ? overviewRes.data.findings.map(findingFromApi)
        : [],
    [overviewRes]
  );

  // Sync inherited filters whenever hash query params change (e.g. from Overview KPI or 1+10 matrix link).
  useEffect(() => {
    if (!routeSearch) return;
    const sp = parseHashSearchParams(routeSearch);
    if (sp.has('window_days') || sp.has('country') || sp.has('source_domain') || sp.has('include_vine')) {
      setFilters(parseSliceFiltersFromHash(routeSearch));
    }
  }, [routeSearch]);

  // Smoothly scroll to & highlight 1+10 Competitor Matrix when navigated via ?section=matrix.
  useEffect(() => {
    if (productId || view.state !== 'ready') return;
    const sp = parseHashSearchParams(routeSearch);
    if (sp.get('section') !== 'matrix') return;
    setMatrixHighlighted(true);
    const scrollTimer = window.setTimeout(() => {
      matrixSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 80);
    const clearTimer = window.setTimeout(() => setMatrixHighlighted(false), 2600);
    return () => {
      window.clearTimeout(scrollTimer);
      window.clearTimeout(clearTimer);
    };
  }, [productId, routeSearch, view.state]);

  useEffect(() => {
    setActiveTab('健康与问题诊断');
    setQuoteThemeFilter('');
    setQuoteSentFilter('');
    setQuoteRatingFilter('');
    setQuoteLangFilter('');
  }, [productId]);

  const resetFilters = () =>
    setFilters({ window_days: null, country: null, source_domain: null, include_vine: false });

  const openCell = (row: { product_id: string; title: string }, dim: MatrixDimension, cell: MatrixCell) => {
    const quotes = cell.quotes ?? [];
    trackEvent('wb_evidence_drawer_open', {
      source_page: 'products',
      metric_name: 'negative_rate',
      evidence_count: quotes.length,
      is_translated: quotes.some((q) => q.lang !== 'zh' && Boolean(q.zh)),
    });
    const dimTitle = matrixMode === 'positive' ? dim.positive_label || dim.name : dim.name;
    setCellModal({
      title: `${row.title} · ${dimTitle}`,
      claimId: `${row.product_id}:${dim.theme_id}`,
      themeId: dim.theme_id,
      cell,
    });
  };

  const onTabKeyDown = (e: React.KeyboardEvent, idx: number) => {
    const last = PRODUCT_TABS.length - 1;
    let next = -1;
    if (e.key === 'ArrowRight') next = idx === last ? 0 : idx + 1;
    else if (e.key === 'ArrowLeft') next = idx === 0 ? last : idx - 1;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = last;
    if (next < 0) return;
    e.preventDefault();
    setActiveTab(PRODUCT_TABS[next]);
    tabRefs.current[PRODUCT_TABS[next]]?.focus();
  };

  const refreshFreshness = async () => {
    if (syncingFreshness) return;
    setSyncingFreshness(true);
    const res = await postRefreshFreshness();
    setSyncingFreshness(false);
    if (res.live && res.data) {
      loadView();
      if (productId) loadDetail();
      onDataMutated?.();
      onToast('已同步最新数据源（不扣费），全工作台滞后标记已刷新。');
      return;
    }
    loadView();
    onToast(failureToastMessage(res.kind, '本次未能同步数据源，已重新读取当前数据。'));
  };

  /** Open Module A1 unified FindingDrawer for a specific dimension from the 1+10 matrix. */
  const openDrawerForDimension = (dim: MatrixDimension) => {
    const preferOpp =
      matrixMode === 'positive' ||
      (dim.delta_vs_comp_neg_pp !== undefined && dim.delta_vs_comp_neg_pp <= -10 && !dim.is_safety);
    const matched =
      liveFindings.find(
        (f) => f.themeId === dim.theme_id && (preferOpp ? f.layer === 'opportunity' : f.layer === 'urgent')
      ) ?? liveFindings.find((f) => f.themeId === dim.theme_id);
    if (matched && onSelectFinding) {
      onSelectFinding(matched);
      return;
    }
    // Synthesize a structured FindingItem from real matrix row data when no Overview card exists for this slice
    if (view.state !== 'ready' || !onSelectFinding) return;
    const ownProd = view.data.own_products[0];
    if (!ownProd) {
      onToast('当前工作区还没有监测本品，请先添加商品后再交给专家。');
      return;
    }
    const ownRow = view.data.matrix.rows.find((r) => r.product_id === ownProd.product_id);
    const cell = ownRow?.cells[dim.theme_id];
    const quotes = (cell?.quotes ?? []).map((q) => ({
      id: q.voice_id,
      lang: q.lang.toUpperCase(),
      langLabel: q.lang_cn,
      platform: q.platform === 'amazon' ? 'Amazon' : q.platform,
      sourceDomain: q.source_domain,
      rating: q.rating,
      date: q.occurred_at,
      buyerTag: '匿名买家',
      original: q.original,
      zh: q.zh,
      sku: ownProd.title,
    }));
    const displayTitle = preferOpp ? dim.positive_label || dim.name : dim.name;
    const targetExpert = preferOpp
      ? dim.handoff_target_opp || '商品卖点与内容策划专家'
      : dim.handoff_target_risk || '品控与产品改良专家';
    const rateVal = preferOpp ? dim.own_pos_rate_pct ?? 0 : dim.own_neg_rate_pct ?? 0;
    const compMed = preferOpp ? dim.comp_median_pos_rate_pct : dim.comp_median_neg_rate_pct;
    const delta = preferOpp ? dim.delta_vs_comp_pos_pp : dim.delta_vs_comp_neg_pp;
    const insufficient = Boolean(cell?.insufficient || !cell || cell.samples < view.data.matrix.min_samples);
    const synthesized: FindingItem = {
      id: `matrix:${ownProd.product_id}:${dim.theme_id}:${preferOpp ? 'opp' : 'risk'}`,
      productId: ownProd.product_id,
      productTitle: ownProd.title,
      themeId: dim.theme_id,
      layer: preferOpp ? 'opportunity' : 'urgent',
      opportunityType: preferOpp ? '竞品短板反击' : undefined,
      priority: dim.is_safety ? 'P0' : preferOpp ? 'P2' : 'P1',
      priorityReason:
        delta !== undefined
          ? preferOpp
            ? `领先竞品中位 +${Math.abs(delta).toFixed(1)}pp`
            : delta > 0
              ? `差于竞品中位 +${delta.toFixed(1)}pp`
              : `优于竞品中位 ${Math.abs(delta).toFixed(1)}pp`
          : undefined,
      isSafety: Boolean(dim.is_safety),
      insufficientSample: insufficient,
      isSample: false,
      category: preferOpp ? '竞品短板反击' : '竞品对比短板',
      title: displayTitle,
      summary: preferOpp
        ? `在 1+10 竞品对比矩阵中，「${displayTitle}」本品表现领先 ${dim.comp_count ?? 10} 款竞品中位，适合交给 ${targetExpert} 放大为主图与详情页差异化卖点。`
        : `在 1+10 竞品对比矩阵中，「${displayTitle}」需结合本品与竞品同分母差评率持续排查，建议交由 ${targetExpert} 核验原话并跟进改善。`,
      sku: `${ownProd.title} · ${ownProd.sku}`,
      metric: {
        rateLabel: preferOpp ? '主题内好评率' : '主题内差评率',
        rate: insufficient ? '样本不足' : `${rateVal.toFixed(1)}%`,
        ratePct: insufficient ? null : rateVal,
        numerator: preferOpp ? cell?.positive_count ?? 0 : cell?.negative_count ?? 0,
        denominator: cell?.samples ?? 0,
        range95:
          cell?.ci_pct && !insufficient ? `${cell.ci_pct[0].toFixed(1)}% – ${cell.ci_pct[1].toFixed(1)}%` : '样本不足（不出区间）',
        delta: compMed !== undefined ? `竞品中位 ${compMed.toFixed(1)}%` : '暂无竞品中位',
        baseline: compMed !== undefined ? `1+10 竞品同分母中位 ${compMed.toFixed(1)}%` : '1+10 竞品对比矩阵',
      },
      roleOrder: { 老板: 1, 产品: 1, 品牌: 1, 运营: 1, 客服: 1 },
      roleNote: {
        老板: `围绕「${displayTitle}」基于 1+10 竞品对比差距，建议交由 ${targetExpert} 快速推进。`,
        产品: `核验「${displayTitle}」多语种原话与竞品差异，确认是否需要规格或体验优化。`,
        品牌: `结合 1+10 竞品中位差距，强化「${displayTitle}」的站内核心心智表达。`,
        运营: `对照竞品同维度表现，将「${displayTitle}」转化为详情页与主图首屏行动项。`,
        客服: `针对「${displayTitle}」沉淀高频答疑与快速排查指引。`,
      },
      quotes,
      totalQuotesCount: quotes.length,
      handoffTarget: targetExpert,
    };
    onSelectFinding(synthesized);
  };

  /** Open unified FindingDrawer for a single product's top issue (anti-duplicate + snapshot protected). */
  const openDrawerForTopIssue = (d: ProductDetail) => {
    const issue = d.themes.find((t) => t.name === d.product.top_issue) ?? d.themes.find((t) => t.negative_count > 0);
    if (!issue) return;
    const matched =
      liveFindings.find((f) => f.productId === d.product.product_id && f.themeId === issue.theme_id && f.layer === 'urgent') ??
      liveFindings.find((f) => f.productId === d.product.product_id && f.isSafety) ??
      liveFindings.find((f) => f.productId === d.product.product_id);
    if (matched && onSelectFinding) {
      onSelectFinding(matched);
      return;
    }
    if (!onSelectFinding) return;
    const quotes = d.quotes
      .filter((q) => q.theme_id === issue.theme_id && q.sentiment === 'negative')
      .slice(0, 10)
      .map((q) => ({
        id: q.voice_id,
        lang: q.lang.toUpperCase(),
        langLabel: q.lang_cn,
        platform: q.platform === 'amazon' ? 'Amazon' : q.platform,
        sourceDomain: q.source_domain,
        rating: q.rating,
        date: q.occurred_at,
        buyerTag: '匿名买家',
        original: q.original,
        zh: q.zh,
        sku: d.product.title,
      }));
    const synthesized: FindingItem = {
      id: `product:${d.product.product_id}:${issue.theme_id}`,
      productId: d.product.product_id,
      productTitle: d.product.title,
      themeId: issue.theme_id,
      layer: 'urgent',
      priority: d.product.safety_alerts > 0 || issue.is_safety ? 'P0' : issue.recommendation === '立刻修补' ? 'P1' : 'P2',
      isSafety: Boolean(issue.is_safety),
      insufficientSample: issue.samples < 3,
      isSample: false,
      category: '单品首要风险',
      title: issue.name,
      summary: `「${d.product.title}」首要问题为「${issue.name}」，差评 ${issue.negative_count}/${issue.samples} 条（${fmtPct(issue.negative_rate_pct)}）。`,
      sku: `${d.product.title} · ${d.product.sku}`,
      metric: {
        rateLabel: '主题内差评率',
        rate: issue.samples < 3 ? '样本不足' : fmtPct(issue.negative_rate_pct),
        ratePct: issue.samples < 3 ? null : issue.negative_rate_pct,
        numerator: issue.negative_count,
        denominator: issue.samples,
        range95: `${fmtPct(issue.ci_pct[0])} – ${fmtPct(issue.ci_pct[1])}`,
        delta: issue.recommendation ?? '重点关注',
        baseline: `单品健康分 ${d.product.health_score ?? '—'}`,
      },
      roleOrder: { 老板: 1, 产品: 1, 品牌: 1, 运营: 1, 客服: 1 },
      roleNote: {
        老板: `优先交由品控与产品改良专家排查「${issue.name}」，稳住单品星级与复购。`,
        产品: `核验「${issue.name}」脱敏原话，定位硬件或装配共因。`,
        品牌: `修复「${issue.name}」后可在效果回看持续验证 21 天口碑修复。`,
        运营: `针对「${issue.name}」补齐详情页预期管理，压降无故障退货。`,
        客服: `沉淀「${issue.name}」标准安抚与快速排查话术。`,
      },
      quotes,
      totalQuotesCount: quotes.length,
      handoffTarget: issue.is_safety ? '产品安全与客诉响应专家' : '品控与产品改良专家',
    };
    onSelectFinding(synthesized);
  };

  if (productId) {
    if (detail.state === 'loading') {
      return (
        <div className="stack-md">
          <h1 className="page-title">单品详情</h1>
          <StateView kind="loading" skeletonRows={6} loadingLabel="正在读取商品数据…" />
        </div>
      );
    }
    if (detail.state === 'failed') {
      return (
        <div className="stack-md">
          <h1 className="page-title">单品详情</h1>
          <FailureState
            kind={detail.kind}
            what="这个商品"
            onRetry={loadDetail}
            emptyMessage="它可能已停止监测。"
            emptyActionLabel="返回商品列表"
            onEmptyAction={() => onNavigate('/products')}
          />
        </div>
      );
    }
    const d = detail.data;
    const p = d.product;
    const competitors = view.state === 'ready' ? view.data.competitor_products : [];
    const tabId = (tab: ProductTab) => `product-tab-${PRODUCT_TABS.indexOf(tab)}`;
    const panelId = 'product-tab-panel';
    const viewInsufficient = (tab: ProductTab) => () => setActiveTab(tab);
    const strengths = d.themes
      .filter((t) => t.samples >= 3 && t.positive_count > 0)
      .sort((a, b) => b.positive_rate_pct - a.positive_rate_pct)
      .slice(0, 6);
    const issues = d.themes.filter((t) => t.negative_count > 0).sort((a, b) => b.negative_count - a.negative_count);
    const showCiInline = activeRole === '产品';

    return (
      <div className="stack-lg">
        <div className="page-header" style={{ marginBottom: 0 }}>
          <div>
            <div className="row" style={{ gap: 8, marginBottom: 6, flexWrap: 'wrap' }}>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => onNavigate(buildRouteWithContext('/products', filters))}
              >
                ← 返回商品列表与 1+10 矩阵
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => onNavigate(buildRouteWithContext('/workbench', filters))}
              >
                返回总览
              </button>
              <span className="badge badge-neutral">{p.sku}</span>
              <span className="badge badge-neutral">{p.is_own ? '本品' : `竞品 ${p.slot_index}`}</span>
              {p.safety_alerts > 0 && <span className="badge badge-danger">含 {p.safety_alerts} 项安全提醒</span>}
            </div>
            <h1 className="page-title">{p.title}</h1>
            <p className="page-subtitle">
              健康分 {p.health_score ?? '—'} · 平均星级 {fmtRating(p.avg_rating)} · 可计数样本 {p.samples} 条
              {d.languages.length > 0 ? ` · ${d.languages.map((l) => `${l.lang_cn} ${l.samples}`).join(' / ')}` : ''}
            </p>
          </div>
          {p.is_own && p.top_issue && (
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => openDrawerForTopIssue(d)}
            >
              核验并交给专家 →
            </button>
          )}
        </div>

        {view.state === 'ready' && (
          <StaleBanner
            compact
            freshness={view.data.data_freshness}
            refreshing={syncingFreshness}
            onRefresh={() => void refreshFreshness()}
          />
        )}

        <SliceFilterBar
          filters={filters}
          available={d.available_filters}
          vineExcludedCount={d.vine_excluded_count}
          totalVoicesCount={p.samples}
          hitSummary={`当前单品命中：${p.samples} 条样本`}
          staleDomains={view.state === 'ready' && view.data.data_freshness?.is_stale ? view.data.data_freshness.stale_domains : undefined}
          syncingFreshness={syncingFreshness}
          onSyncFreshness={() => void refreshFreshness()}
          onChange={setFilters}
        />

        <div className="tabs-bar" role="tablist" aria-label="单品分析维度">
          {PRODUCT_TABS.map((tab, idx) => (
            <button
              key={tab}
              ref={(el) => {
                tabRefs.current[tab] = el;
              }}
              id={tabId(tab)}
              type="button"
              role="tab"
              aria-selected={activeTab === tab}
              aria-controls={panelId}
              tabIndex={activeTab === tab ? 0 : -1}
              className={`tab-btn ${activeTab === tab ? 'active' : ''}`}
              onClick={() => setActiveTab(tab)}
              onKeyDown={(e) => onTabKeyDown(e, idx)}
            >
              {tab}
            </button>
          ))}
        </div>

        <div id={panelId} role="tabpanel" aria-labelledby={tabId(activeTab)} className="stack-md">
          {p.samples === 0 && activeTab !== '口碑与履约' && (
            <StateView
              kind="empty"
              title={hasActiveSliceFilters(filters) ? '当前筛选组合命中 0 条评价' : '这个商品还没有收集到评论'}
              message={
                hasActiveSliceFilters(filters)
                  ? '可放宽时间窗、站点或渠道条件后查看完整单品指标。'
                  : '接入店铺或评论数据后自动计算健康分、推荐意愿与主题。'
              }
              actionLabel={hasActiveSliceFilters(filters) ? '一键重置筛选' : '去连接数据源'}
              onAction={hasActiveSliceFilters(filters) ? resetFilters : () => onNavigate('/connectors')}
            />
          )}

          {p.samples > 0 && activeTab === '健康与问题诊断' && (
            <div className="grid-2">
              <div className="card stack-md">
                <h3 className="section-title">健康分与改良建议</h3>
                <div className="tuple-strip">
                  <div className="tuple-item">
                    <span className="tuple-label">健康分</span>
                    <span className="tuple-value">{p.health_score ?? '—'}</span>
                  </div>
                  <div className="tuple-item">
                    <span className="tuple-label">建议</span>
                    <span className="tuple-value" style={{ fontFamily: 'var(--font-sans)' }}>
                      {p.recommendation ?? '—'}
                    </span>
                  </div>
                  <div
                    className="tuple-item"
                    title={`95% 置信区间 ${fmtPct(p.negative_rate_ci_pct[0])}–${fmtPct(p.negative_rate_ci_pct[1])}`}
                  >
                    <span className="tuple-label">差评占比</span>
                    <span className="tuple-value">{fmtPct(p.negative_rate_pct)}</span>
                  </div>
                  {showCiInline && (
                    <div className="tuple-item">
                      <span className="tuple-label">95% 置信区间</span>
                      <span className="tuple-value">
                        {fmtPct(p.negative_rate_ci_pct[0])}–{fmtPct(p.negative_rate_ci_pct[1])}
                      </span>
                    </div>
                  )}
                  {p.return_count && p.return_count > 0 && p.return_rate_pct != null && (
                    <div className="tuple-item">
                      <span className="tuple-label">关联退货率（已计入健康分）</span>
                      <span className="tuple-value">
                        {fmtPct(p.return_rate_pct)}（{p.return_count} 条）
                      </span>
                    </div>
                  )}
                </div>
                {d.one_star_gap && d.one_star_gap.one_star_reviews > 0 && (
                  <div className="card-subtle" style={{ fontSize: 'var(--text-sm)' }}>
                    <strong>一星差评修复空间：</strong>当前一星 {d.one_star_gap.one_star_reviews} 条（
                    {fmtPct(d.one_star_gap.one_star_share * 100)}）。若一半改善到四星，平均星级约从{' '}
                    {d.one_star_gap.current_rating.toFixed(2)}★ 提升到 {d.one_star_gap.projected_rating.toFixed(2)}★。
                  </div>
                )}
              </div>
              <div className="card stack-sm">
                <h3 className="section-title">问题主题与高频子问题（按差评条数）</h3>
                {issues.length === 0 ? (
                  <StateView
                    kind="empty"
                    variant="inline"
                    title="暂无差评主题"
                    message="当前样本中没有差评。"
                    actionLabel="查看全部原话"
                    onAction={viewInsufficient('原话明细库')}
                  />
                ) : (
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>主题与高频子问题</th>
                          <th>差评 / 样本</th>
                          <th>差评占比</th>
                          <th>建议</th>
                        </tr>
                      </thead>
                      <tbody>
                        {issues.map((t) => (
                          <tr key={t.theme_id}>
                            <td>
                              <div style={{ fontWeight: 600 }}>
                                {t.is_safety && <span className="badge badge-danger" style={{ marginRight: 6 }}>P0 安全</span>}
                                {t.name}
                              </div>
                              {(() => {
                                const safeSubIssues = filterSubIssuesForFinding(t.sub_issues, {
                                  layer: 'urgent',
                                  themeId: t.theme_id,
                                  isSafety: t.is_safety,
                                });
                                return safeSubIssues.length > 0 ? (
                                  <div className="row" style={{ gap: 4, marginTop: 4, flexWrap: 'wrap' }}>
                                    {safeSubIssues.map((si) => (
                                      <span key={si.label} className="badge badge-neutral" style={{ fontSize: 11 }}>
                                        {si.label} ({si.count})
                                      </span>
                                    ))}
                                  </div>
                                ) : null;
                              })()}
                            </td>
                            <td className="mono">
                              {t.negative_count} / {t.samples}
                            </td>
                            <td className="mono" title={`95% 置信区间 ${fmtPct(t.ci_pct[0])}–${fmtPct(t.ci_pct[1])}`}>
                              {fmtPct(t.negative_rate_pct)}
                              {showCiInline && (
                                <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                                  95% 置信区间 {fmtPct(t.ci_pct[0])}–{fmtPct(t.ci_pct[1])}
                                </div>
                              )}
                            </td>
                            <td>
                              <span
                                className={`badge ${t.recommendation === '立刻修补' ? 'badge-danger' : t.recommendation === '重点改良' ? 'badge-warning' : 'badge-neutral'}`}
                              >
                                {t.recommendation ?? '持续观察'}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          )}

          {p.samples > 0 && activeTab === '卖点与竞品对比' && (
            <div className="grid-2">
              <div className="card">
                {strengths.length === 0 ? (
                  <StateView
                    kind="insufficient"
                    title="好评样本不足，暂无可用卖点"
                    message="好评样本不足 3 条的主题不参与卖点排序；可先查看原话。"
                    onAction={viewInsufficient('原话明细库')}
                  />
                ) : (
                  <HorizontalBarChart
                    title="好评占比最高的卖点主题（样本 ≥ 3 条 · 自动采用正向卖点名）"
                    data={strengths.map((t, i) => ({
                      label: t.positive_label || t.name,
                      value: t.positive_rate_pct,
                      displayValue: `${fmtPct(t.positive_rate_pct)}（${t.positive_count}/${t.samples}）`,
                      highlight: i === 0,
                    }))}
                    maxVal={100}
                  />
                )}
              </div>
              <div className="card">
                {view.state === 'loading' && <StateView kind="loading" loadingLabel="正在读取竞品数据…" />}
                {view.state === 'failed' && <FailureState kind={view.kind} what="竞品数据" onRetry={loadView} />}
                {view.state === 'ready' && competitors.length === 0 ? (
                  <StateView
                    kind="empty"
                    title="还没有添加竞品"
                    message="添加竞品后，这里对比本品与竞品的平均星级。"
                    actionLabel="去添加竞品"
                    onAction={() => onNavigate('/onboarding')}
                  />
                ) : view.state !== 'ready' ? null : (
                  <HorizontalBarChart
                    title="本品与竞品平均星级对比"
                    data={[p, ...competitors.filter((c) => c.product_id !== p.product_id)]
                      .filter((c) => c.avg_rating !== null)
                      .map((c) => ({
                        label: c.product_id === p.product_id ? `${c.title}（当前）` : c.title,
                        value: c.avg_rating ?? 0,
                        displayValue: `${fmtRating(c.avg_rating)}（${c.samples} 条）`,
                        highlight: c.product_id === p.product_id,
                      }))}
                    maxVal={5}
                  />
                )}
              </div>
            </div>
          )}

          {p.samples > 0 && activeTab === '原话明细库' && (
            <div className="card stack-md">
              <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                <h3 className="section-title">多语种原话明细库（已匿名脱敏 · 支持逐条人工纠错）</h3>
                <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <select
                    className="slice-select"
                    aria-label="按主题筛选单品原话"
                    value={quoteThemeFilter}
                    onChange={(e) => setQuoteThemeFilter(e.target.value)}
                  >
                    <option value="">全部主题</option>
                    {d.themes.map((t) => (
                      <option key={t.theme_id} value={t.theme_id}>
                        {t.name} ({t.samples})
                      </option>
                    ))}
                  </select>
                  <select
                    className="slice-select"
                    aria-label="按情感筛选单品原话"
                    value={quoteSentFilter}
                    onChange={(e) => setQuoteSentFilter(e.target.value)}
                  >
                    <option value="">全部情感</option>
                    <option value="negative">负面</option>
                    <option value="positive">正面</option>
                    <option value="neutral">中性</option>
                  </select>
                  <select
                    className="slice-select"
                    aria-label="按星级筛选单品原话"
                    value={quoteRatingFilter}
                    onChange={(e) => setQuoteRatingFilter(e.target.value)}
                  >
                    <option value="">全部星级</option>
                    {['1', '2', '3', '4', '5'].map((r) => (
                      <option key={r} value={r}>
                        {r} 星
                      </option>
                    ))}
                  </select>
                  <select
                    className="slice-select"
                    aria-label="按语种筛选单品原话"
                    value={quoteLangFilter}
                    onChange={(e) => setQuoteLangFilter(e.target.value)}
                  >
                    <option value="">全部语种</option>
                    {d.languages.map((l) => (
                      <option key={l.lang} value={l.lang}>
                        {l.lang_cn} ({l.samples})
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              {(() => {
                const filtered = d.quotes.filter((q) => {
                  if (quoteThemeFilter && q.theme_id !== quoteThemeFilter) return false;
                  if (quoteSentFilter && q.sentiment !== quoteSentFilter) return false;
                  if (quoteRatingFilter && String(q.rating) !== quoteRatingFilter) return false;
                  if (quoteLangFilter && q.lang !== quoteLangFilter) return false;
                  return true;
                });
                if (filtered.length === 0) {
                  return (
                    <StateView
                      kind="empty"
                      variant="inline"
                      title="当前筛选条件下暂无原话"
                      message="可放宽主题、情感、星级或语种筛选条件查看全部脱敏原话。"
                      actionLabel="一键重置筛选"
                      onAction={() => {
                        setQuoteThemeFilter('');
                        setQuoteSentFilter('');
                        setQuoteRatingFilter('');
                        setQuoteLangFilter('');
                      }}
                    />
                  );
                }
                return (
                  <div className="stack-sm">
                    {filtered.map((q) => (
                      <div key={q.voice_id} className="stack-xs">
                        <QuoteCard q={q} />
                        <InlineLabelCorrector
                          voiceId={q.voice_id}
                          currentThemeId={q.theme_id}
                          currentSentiment={q.sentiment}
                          onCorrected={() => {
                            loadDetail();
                            loadView();
                            onDataMutated?.();
                            onToast('已人工改判标签并实时刷新单品指标。');
                          }}
                        />
                      </div>
                    ))}
                  </div>
                );
              })()}
            </div>
          )}

          {activeTab === '口碑与履约' && (
            <div className="stack-md">
              <div className="disclaimer-banner" role="note" aria-label="NPS 估算说明">
                <span className="badge badge-warning">不可关闭说明</span>
                <div>
                  <strong>公开评论估算说明：</strong>
                  此处净推荐值（NPS）由公开评论星级与情感推算，是<strong>估算值</strong>，不是问卷结果；用于看趋势和竞品相对位置，不能替代正式满意度调研。
                </div>
              </div>
              {p.samples > 0 && !d.nps && (
                <StateView
                  kind="insufficient"
                  title="评分样本不足，暂不估算推荐意愿"
                  message="样本太少时估算值波动很大，这里不显示数值；可先查看买家原话。"
                  onAction={viewInsufficient('原话明细库')}
                />
              )}
              {p.samples > 0 && d.nps && (
                <div className="grid-3">
                  <div className="card">
                    <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>估算净推荐值</div>
                    <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--chart-blue-1)', marginTop: 4 }}>
                      {fmtNps(d.nps.estimate)}
                    </div>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                      95% 置信区间 {fmtNps(d.nps.ci[0])} 至 {fmtNps(d.nps.ci[1])} · 样本 {d.nps.samples} 条
                    </div>
                  </div>
                  <div className="card">
                    <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>推荐者（五星）</div>
                    <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, marginTop: 4 }}>
                      {fmtPct((d.nps.promoters / d.nps.samples) * 100)}
                    </div>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                      {d.nps.promoters} / {d.nps.samples}
                    </div>
                  </div>
                  <div className="card">
                    <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>贬损者（一至三星）</div>
                    <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--status-danger)', marginTop: 4 }}>
                      {fmtPct((d.nps.detractors / d.nps.samples) * 100)}
                    </div>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                      {d.nps.detractors} / {d.nps.samples}
                    </div>
                  </div>
                </div>
              )}
              {p.samples > 0 && (
                <div className="card">
                  <HorizontalBarChart
                    title="星级分布"
                    data={['5', '4', '3', '2', '1'].map((k) => ({
                      label: `${k} 星`,
                      value: d.rating_distribution[k] ?? 0,
                      displayValue: `${d.rating_distribution[k] ?? 0} 条`,
                      highlight: k === '5',
                    }))}
                  />
                </div>
              )}
              <div className="card stack-sm">
                <h3 className="section-title">站点与物流通道</h3>
                <StateView
                  kind="not_connected"
                  title="未接入订单与物流数据，物流矩阵无法计算"
                  message="接入订单、退货或物流工单后，这里按站点和通道显示破损、漏发与时效。未接入时不显示 0。"
                />
              </div>
            </div>
          )}
        </div>
      </div>
    );
  }

  if (view.state !== 'ready') {
    return (
      <div className="stack-md">
        <h1 className="page-title">商品健康排行与 1+10 竞品对比矩阵</h1>
        {view.state === 'loading' ? (
          <StateView kind="loading" skeletonRows={8} loadingLabel="正在读取商品数据…" />
        ) : (
          <FailureState kind={view.kind} what="商品数据" onRetry={loadView} />
        )}
      </div>
    );
  }
  const v = view.data;
  const all = [...v.own_products, ...v.competitor_products];
  const totalSamplesInSlice = all.reduce((acc, item) => acc + (item.samples || 0), 0);

  // Sort dimensions per active quick sort mode
  const sortedDimensions = [...v.matrix.dimensions].sort((a, b) => {
    if (matrixSort === 'lead_max') {
      const da = a.delta_vs_comp_neg_pp ?? 999;
      const db = b.delta_vs_comp_neg_pp ?? 999;
      return da - db; // Most negative delta (own neg << comp neg) = biggest lead!
    }
    if (matrixSort === 'lag_max') {
      const da = a.delta_vs_comp_neg_pp ?? -999;
      const db = b.delta_vs_comp_neg_pp ?? -999;
      return db - da; // Highest positive delta (own neg > comp neg) = biggest lag!
    }
    if (matrixSort === 'safety_first') {
      if (a.is_safety && !b.is_safety) return -1;
      if (!a.is_safety && b.is_safety) return 1;
      return (b.total_mentions ?? 0) - (a.total_mentions ?? 0);
    }
    return 0;
  });

  const dimDisplayName = (dim: MatrixDimension) =>
    matrixMode === 'positive' ? dim.positive_label || dim.name : dim.name;

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <div className="row" style={{ gap: 8, marginBottom: 4 }}>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => onNavigate(buildRouteWithContext('/workbench', filters))}
            >
              ← 返回总览
            </button>
            <span className="badge badge-info">当前视角：{activeRole}</span>
          </div>
          <h1 className="page-title">商品健康排行与 1+10 竞品对比矩阵</h1>
          <p className="page-subtitle">
            与总览完全同口径（可计数样本与竞品中位基准一致）；矩阵各维度支持一键排序与直接「核验并交给专家」，样本少于 {v.matrix.min_samples} 条不出比例。
          </p>
        </div>
      </div>

      <StaleBanner
        compact
        freshness={v.data_freshness}
        refreshing={syncingFreshness}
        onRefresh={() => void refreshFreshness()}
      />

      <SliceFilterBar
        filters={filters}
        available={v.available_filters}
        vineExcludedCount={v.vine_excluded_count}
        totalVoicesCount={totalSamplesInSlice}
        hitSummary={`当前筛选命中：${totalSamplesInSlice} 条样本 · ${v.matrix.dimensions.length} 个对比维度`}
        staleDomains={v.data_freshness?.is_stale ? v.data_freshness.stale_domains : undefined}
        syncingFreshness={syncingFreshness}
        onSyncFreshness={() => void refreshFreshness()}
        onChange={setFilters}
      />

      {totalSamplesInSlice === 0 && hasActiveSliceFilters(filters) && (
        <StateView
          kind="empty"
          variant="inline"
          title="当前筛选组合命中 0 条商品评价"
          message="当前筛选条件下没有任何商品评论或私有渠道样本，未计算任何比率，请放宽条件后查看。"
          actionLabel="一键重置筛选"
          onAction={resetFilters}
        />
      )}

      <section className="stack-sm">
        <div className="section-heading">
          <h2 className="section-title">
            商品健康排行（本品 {v.own_products.length} 款 · 竞品 {v.competitor_products.length} 款）
          </h2>
        </div>
        {all.length === 0 ? (
          <StateView
            kind="empty"
            title="还没有监测商品"
            message="先添加 1 款本品和至少 3 款竞品，系统会自动拉取评论并计算。"
            actionLabel="去添加商品"
            onAction={() => onNavigate('/onboarding')}
          />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>商品</th>
                  <th>健康分</th>
                  <th>平均星级</th>
                  <th>样本</th>
                  <th>估算 NPS</th>
                  <th>首要问题</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {all.map((p) => (
                  <tr key={p.product_id} style={p.is_own ? { background: 'var(--bg-subtle-blue)' } : undefined}>
                    <td>
                      <div style={{ fontWeight: 700 }}>{p.title}</div>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                        {p.is_own ? '本品' : `竞品 ${p.slot_index}`} · {p.sku}
                      </div>
                    </td>
                    <td className="mono" style={{ fontWeight: 700, color: 'var(--chart-blue-1)' }}>
                      {p.health_score ?? '—'}
                    </td>
                    <td className="mono">{fmtRating(p.avg_rating)}</td>
                    <td className="mono">{p.samples}</td>
                    <td className="mono">{fmtNps(p.nps_estimate)}</td>
                    <td>
                      <div className="row" style={{ gap: 6 }}>
                        {p.safety_alerts > 0 && <span className="badge badge-danger">⚠ 安全</span>}
                        <span style={{ fontSize: 'var(--text-xs)' }}>{p.top_issue ?? '暂无'}</span>
                      </div>
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => onNavigate(buildRouteWithContext(`/products/${p.product_id}`, filters))}
                      >
                        单品详情<span className="sr-only">：{p.title}</span> <span aria-hidden="true">→</span>
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section
        id="competitor-matrix-section"
        ref={matrixSectionRef}
        className={`stack-md ${matrixHighlighted ? 'finding-card-spotlight' : ''}`}
      >
        <div className="section-heading" style={{ flexWrap: 'wrap', gap: 10 }}>
          <div className="stack-xs">
            <h2 className="section-title">
              1+10 竞品对比矩阵（{MATRIX_MODES.find((m) => m.key === matrixMode)?.label ?? v.matrix.metric}）
            </h2>
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
              {MATRIX_MODES.find((m) => m.key === matrixMode)?.hint}
            </span>
          </div>
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <div className="segmented" role="group" aria-label="对比矩阵指标视角">
              {MATRIX_MODES.map((mode) => (
                <button
                  key={mode.key}
                  type="button"
                  aria-pressed={matrixMode === mode.key}
                  className={`segmented-btn ${matrixMode === mode.key ? 'active' : ''}`}
                  onClick={() => setMatrixMode(mode.key)}
                >
                  {mode.label}
                </button>
              ))}
            </div>
            <div className="segmented" role="group" aria-label="矩阵维度快速排序">
              {MATRIX_SORTS.map((s) => (
                <button
                  key={s.key}
                  type="button"
                  aria-pressed={matrixSort === s.key}
                  className={`segmented-btn ${matrixSort === s.key ? 'active' : ''}`}
                  onClick={() => setMatrixSort(s.key)}
                >
                  {s.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {sortedDimensions.length === 0 ? (
          <StateView
            kind="insufficient"
            title="样本不足，暂时无法生成对比矩阵"
            message="已归类的评论太少，矩阵暂不出数。可重置筛选或接入更多评论来源扩大样本。"
            actionLabel={hasActiveSliceFilters(filters) ? '一键重置筛选' : '扩大数据范围'}
            onAction={hasActiveSliceFilters(filters) ? resetFilters : () => onNavigate('/connectors')}
          />
        ) : (
          <>
            {/* Actionable Dimension Decision Table: same-denominator summary + direct [核验并交给专家 →] per dimension row */}
            <div className="card stack-sm" data-testid="matrix-action-table">
              <div className="row-between" style={{ flexWrap: 'wrap', gap: 6 }}>
                <strong style={{ fontSize: 'var(--text-sm)' }}>
                  按维度同口径对照与直接派单（{matrixMode === 'positive' ? '本品好评率 vs 竞品中位好评率' : '本品负面占比 vs 竞品中位负面占比'}）
                </strong>
                <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  每一维度可直接拉起统一抽屉核验原话并交给对应专家
                </span>
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>监测维度</th>
                      <th>本品同口径占比</th>
                      <th>竞品中位（同分母）</th>
                      <th>相对竞品差值</th>
                      <th>推荐动作与专家</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sortedDimensions.map((dim) => {
                      const isPos = matrixMode === 'positive';
                      const ownRate = isPos ? dim.own_pos_rate_pct : dim.own_neg_rate_pct;
                      const compRate = isPos ? dim.comp_median_pos_rate_pct : dim.comp_median_neg_rate_pct;
                      const delta = isPos ? dim.delta_vs_comp_pos_pp : dim.delta_vs_comp_neg_pp;
                      const isLead =
                        delta !== undefined && (isPos ? delta >= 0 : delta <= 0);
                      const gapLabel =
                        delta === undefined
                          ? '竞品不足 3 款'
                          : Math.abs(delta) < 0.05
                            ? '与竞品持平'
                            : isPos
                              ? delta > 0
                                ? `领先竞品 +${delta.toFixed(1)}pp`
                                : `落后竞品 ${Math.abs(delta).toFixed(1)}pp`
                              : delta < 0
                                ? `领先竞品 ${Math.abs(delta).toFixed(1)}pp（负面更低）`
                                : `落后竞品 +${delta.toFixed(1)}pp（负面更高）`;
                      const preferOpp =
                        isPos || (dim.delta_vs_comp_neg_pp !== undefined && dim.delta_vs_comp_neg_pp <= -10 && !dim.is_safety);
                      const targetExpert = preferOpp
                        ? dim.handoff_target_opp || '商品卖点与内容策划专家'
                        : dim.handoff_target_risk || '品控与产品改良专家';
                      return (
                        <tr key={`dim-row-${dim.theme_id}`} data-theme-id={dim.theme_id}>
                          <td>
                            <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                              {dim.is_safety && <span className="badge badge-danger">P0 安全</span>}
                              <strong>{preferOpp ? dim.positive_label || dim.name : dimDisplayName(dim)}</strong>
                            </div>
                          </td>
                          <td className="mono">
                            {ownRate !== undefined ? fmtPct(ownRate) : `样本不足（${dim.own_samples ?? 0} 条）`}
                          </td>
                          <td className="mono">
                            {compRate !== undefined ? `${fmtPct(compRate)}（${dim.comp_count ?? 0} 款）` : '达标竞品不足 3 款'}
                          </td>
                          <td>
                            <span
                              className={`badge ${
                                delta === undefined
                                  ? 'badge-neutral'
                                  : isLead
                                    ? 'badge-success'
                                    : 'badge-danger'
                              }`}
                            >
                              {gapLabel}
                            </span>
                          </td>
                          <td>
                            <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                                {targetExpert}
                              </span>
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                data-testid={`matrix-handoff-${dim.theme_id}`}
                                onClick={() => openDrawerForDimension(dim)}
                              >
                                核验并交给专家 →
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Full 1+10 Product x Dimension Cell Matrix */}
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th style={{ minWidth: 165 }}>商品</th>
                    <th>星级 / 样本</th>
                    {sortedDimensions.map((d) => (
                      <th key={d.theme_id} style={{ minWidth: 138 }}>
                        {dimDisplayName(d)}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {(() => {
                    const ownRows = v.matrix.rows.filter((r) => r.is_own);
                    const compRows = v.matrix.rows.filter((r) => !r.is_own);
                    const med = v.matrix.competitor_median ?? {};

                    const renderRow = (row: (typeof v.matrix.rows)[number]) => (
                      <tr key={row.product_id} style={row.is_own ? { background: 'var(--bg-subtle-blue)' } : undefined}>
                        <td>
                          <div style={{ fontWeight: 700, color: row.is_own ? 'var(--chart-blue-6)' : 'var(--ink-primary)' }}>
                            {row.title}
                          </div>
                          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                            {row.is_own ? '本品' : '竞品'}
                          </div>
                        </td>
                        <td className="mono" style={{ whiteSpace: 'nowrap' }}>
                          <strong>{fmtRating(row.avg_rating)}</strong>
                          <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{row.samples} 条</div>
                        </td>
                        {sortedDimensions.map((dim) => {
                          const cell = row.cells[dim.theme_id];
                          if (cell?.insufficient) {
                            return (
                              <td key={dim.theme_id}>
                                <button
                                  type="button"
                                  className="matrix-cell-btn matrix-cell-insufficient"
                                  aria-label={`${row.title} · ${dimDisplayName(dim)}：样本不足，仅 ${cell.samples} 条，查看原话`}
                                  onClick={() => openCell(row, dim, cell)}
                                >
                                  <span className="state-tag state-tag--danger">
                                    <span aria-hidden="true">◔</span>样本不足
                                  </span>
                                  <div style={{ marginTop: 2 }}>{cell.samples} 条 · 看原话</div>
                                </button>
                              </td>
                            );
                          }
                          if (!cell || cell.empty_reason) {
                            return (
                              <td key={dim.theme_id}>
                                <div className="matrix-cell-empty">{cell?.empty_reason ?? '暂无相关评论'}</div>
                              </td>
                            );
                          }

                          const cellStyle =
                            matrixMode === 'negative'
                              ? cell.tone === 'bad'
                                ? { background: 'var(--status-danger-bg)', color: 'var(--status-danger)' }
                                : cell.tone === 'warn'
                                  ? { background: 'var(--status-warning-bg)', color: 'var(--status-warning)' }
                                  : undefined
                              : matrixMode === 'positive'
                                ? cell.positive_tone === 'good'
                                  ? { background: 'var(--status-success-bg)', color: 'var(--status-success)' }
                                  : undefined
                                : undefined;

                          const mainValue =
                            matrixMode === 'negative'
                              ? `${cell.tone === 'bad' ? '▲▲ ' : cell.tone === 'warn' ? '▲ ' : ''}${fmtPct(cell.negative_rate_pct ?? 0)}${cell.tone === 'bad' ? ' 偏高' : cell.tone === 'warn' ? ' 关注' : ''}`
                              : matrixMode === 'positive'
                                ? `${cell.positive_tone === 'good' ? '★ ' : ''}${fmtPct(cell.positive_rate_pct ?? 0)}`
                                : `${fmtPct(cell.mention_rate_pct ?? 0)}`;

                          const countLine =
                            matrixMode === 'negative'
                              ? `${cell.negative_count}/${cell.samples} 条 · 看原话`
                              : matrixMode === 'positive'
                                ? `好评 ${cell.positive_count ?? 0}/${cell.samples} 条 · 看原话`
                                : `提及 ${cell.samples} 条 · 看原话`;

                          const deltaTag =
                            row.is_own && matrixMode === 'negative' && cell.delta_vs_comp_neg_pp !== undefined
                              ? Math.abs(cell.delta_vs_comp_neg_pp) < 0.05
                                ? { text: '与竞品持平', worse: false }
                                : cell.delta_vs_comp_neg_pp > 0
                                  ? { text: `差于竞品 +${cell.delta_vs_comp_neg_pp.toFixed(1)}pp`, worse: true }
                                  : { text: `优于竞品 ${Math.abs(cell.delta_vs_comp_neg_pp).toFixed(1)}pp`, worse: false }
                              : row.is_own && matrixMode === 'positive' && cell.delta_vs_comp_pos_pp !== undefined
                                ? Math.abs(cell.delta_vs_comp_pos_pp) < 0.05
                                  ? { text: '与竞品持平', worse: false }
                                  : cell.delta_vs_comp_pos_pp > 0
                                    ? { text: `领先竞品 +${cell.delta_vs_comp_pos_pp.toFixed(1)}pp`, worse: false }
                                    : { text: `落后竞品 ${Math.abs(cell.delta_vs_comp_pos_pp).toFixed(1)}pp`, worse: true }
                                : null;

                          return (
                            <td key={dim.theme_id}>
                              <button
                                type="button"
                                className="matrix-cell-btn"
                                style={cellStyle}
                                onClick={() => openCell(row, dim, cell)}
                              >
                                <div>{mainValue}</div>
                                {deltaTag && (
                                  <div className={`matrix-delta-tag ${deltaTag.worse ? 'is-worse' : 'is-better'}`}>
                                    {deltaTag.text}
                                  </div>
                                )}
                                <div style={{ fontSize: 11, marginTop: 2 }}>{countLine}</div>
                              </button>
                            </td>
                          );
                        })}
                      </tr>
                    );

                    const medianRow = compRows.length > 0 && (
                      <tr key="__competitor_median__" className="matrix-median-row">
                        <td>
                          <div style={{ fontWeight: 700, color: 'var(--ink-primary)' }}>竞品中位数基准</div>
                          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                            基准线（需 ≥ 3 款达标竞品）
                          </div>
                        </td>
                        <td className="mono" style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                          {compRows.length} 款竞品
                        </td>
                        {sortedDimensions.map((dim) => {
                          const m = med[dim.theme_id];
                          if (!m || m.insufficient) {
                            return (
                              <td key={dim.theme_id}>
                                <div className="matrix-median-insufficient">
                                  {m?.empty_reason ?? '达标竞品不足 3 款'}
                                </div>
                              </td>
                            );
                          }
                          const val =
                            matrixMode === 'negative'
                              ? m.negative_rate_pct ?? 0
                              : matrixMode === 'positive'
                                ? m.positive_rate_pct ?? 0
                                : m.mention_rate_pct ?? 0;
                          return (
                            <td key={dim.theme_id}>
                              <div className="matrix-median-val">
                                <strong className="mono">{fmtPct(val)}</strong>
                                <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                                  {m.competitor_count} 款中位数
                                </span>
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    );

                    return (
                      <>
                        {ownRows.map(renderRow)}
                        {medianRow}
                        {compRows.map(renderRow)}
                      </>
                    );
                  })()}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      {cellModal && (
        <Dialog onClose={() => setCellModal(null)} labelledBy="cell-modal-title">
          <div className="drawer-header">
            <div>
              <h2 className="section-title" id="cell-modal-title">
                {cellModal.title}
              </h2>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                {cellModal.cell.insufficient
                  ? `样本不足：仅 ${cellModal.cell.samples} 条，不计算占比 · 以下为全部原话`
                  : `差评 ${cellModal.cell.negative_count}/${cellModal.cell.samples} 条 · 95% 置信区间 ${fmtPct(
                      cellModal.cell.ci_pct?.[0] ?? 0
                    )}–${fmtPct(cellModal.cell.ci_pct?.[1] ?? 0)} · 以下为抽样原话`}
              </div>
            </div>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setCellModal(null)} aria-label="关闭原话（Esc）">
              关闭
            </button>
          </div>
          <div className="drawer-body stack-sm">
            {(cellModal.cell.quotes ?? []).map((q) => (
              <QuoteCard key={q.voice_id} q={q} />
            ))}
            <LabelFeedback key={cellModal.claimId} claimId={cellModal.claimId} themeId={cellModal.themeId} allowConfirm={false} />
          </div>
        </Dialog>
      )}
    </div>
  );
};
