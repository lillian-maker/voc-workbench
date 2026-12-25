import React, { Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { BeforeAfterEffectChart, HorizontalBarChart } from '../components/Charts';
const ProductComparePanel = React.lazy(() =>
  import('../components/ProductCompareDrawer').then((m) => ({ default: m.ProductComparePanel }))
);
const StarLiftSimulator = React.lazy(() =>
  import('../components/StarLiftSimulator').then((m) => ({ default: m.StarLiftSimulator }))
);
import { ProductBadgeAvatar } from '../components/ProductBadgeAvatar';
import { BuyerMindsetPanel } from '../components/BuyerMindsetPanel';
import { hasActiveContextFilters } from '../components/ContextBar';
import { DataLineageBar } from '../components/DataLineageBar';
import { Dialog } from '../components/Dialog';
import { EmptyFilterCard } from '../components/EmptyFilterCard';
import { InfoPopover } from '../components/InfoPopover';
import { InlineLabelCorrector } from '../components/InlineLabelCorrector';
import { formatComparisonDelta, MetricCompare } from '../components/MetricCompare';
import { SamplePreviewModal } from '../components/SamplePreviewModal';
import { FailureState, StateView } from '../components/StateView';
import {
  AdSearchTermItem,
  AvailableFilters,
  getOverview,
  getProduct,
  getProducts,
  isPrivateSourceDomain,
  ListingDiagnosticCell,
  MatrixCell,
  MatrixDimension,
  buildSliceQuery,
  productDetailPath,
  ProductDetail,
  ProductQuote,
  ProductSummary,
  SliceFilters,
} from '../api/client';
import { DOMAIN_LABELS_CN, IsolatedSamplePreview, localizeDomainCn, localizeLangCn } from '../config/workbenchConfig';
import { formatSageExpertDisplay } from '../data/sageExperts';
import { buildRouteWithContext, parseHashSearchParams, parseSliceFiltersFromHash } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { trackEvent } from '../api/events';
import { LabelFeedback } from '../components/LabelFeedback';
import type { RbacIdentity } from '../components/TopNav';
import { WorkspaceFilterTools } from '../components/WorkspaceFilterTools';
import { SageBadge, SageIconButton, SageSegmentedControl, SageSelect } from '../components/ui';
import { computeStarThreshold } from '../data/commercialPreviews';
import { findingFromApi } from '../data/findings';
import { fmtNps } from '../data/format';
import { MetricHint } from '../data/metricGlossary';
import { FindingItem, RolePerspective } from '../data/mockData';
import { filterSubIssuesForFinding } from '../data/subIssueFilter';

interface Props {
  productId?: string;
  routeSearch?: string;
  refreshVersion?: number;
  activeRole?: RolePerspective;
  rbacIdentity?: RbacIdentity;
  onRoleChange?: (role: RolePerspective) => void;
  availableFilters?: AvailableFilters;
  vineExcludedCount?: number;
  externalFilters?: SliceFilters;
  onExternalFiltersChange?: (next: SliceFilters) => void;
  onSelectFinding?: (finding: FindingItem, initialTab?: 'listing_draft' | 'summary' | 'quotes' | 'handoff') => void;
  onDataMutated?: () => void;
  onNavigate: (path: string) => void;
  onToast: (msg: string) => void;
}

type ProductTab = '健康与问题诊断' | '卖点与竞品对比' | '原话明细库' | '口碑与履约' | '用户心智';
const PRODUCT_TABS: ProductTab[] = ['健康与问题诊断', '卖点与竞品对比', '原话明细库', '口碑与履约', '用户心智'];

function resolveProductTab(routeSearch: string): ProductTab {
  const tabParam = parseHashSearchParams(routeSearch).get('tab');
  if (tabParam === 'mindset' || tabParam === '用户心智') return '用户心智';
  if (tabParam && (PRODUCT_TABS as readonly string[]).includes(tabParam)) {
    return tabParam as ProductTab;
  }
  return '健康与问题诊断';
}

type MatrixMode = 'negative' | 'positive' | 'mention';
const MATRIX_MODES: { key: MatrixMode; label: string; hint: string }[] = [
  { key: 'negative', label: '看短板（负面提及率）', hint: '公开评论同口径：本品负面提及率 vs 10 款竞品中位（越低越好；自动隐藏双方均 0% 维度）' },
  { key: 'positive', label: '看卖点（好评提及率）', hint: '公开评论同口径：本品好评提及率 vs 10 款竞品中位（越高越好）' },
  { key: 'mention', label: '看热度（总提及率）', hint: '公开评论同口径：占商品已打标去重原话的提及占比 · 识别高频关注维度' },
];

type MatrixSortKey = 'safety_first' | 'lag_max' | 'lead_max' | 'default';
const MATRIX_SORTS: { key: MatrixSortKey; label: string }[] = [
  { key: 'safety_first', label: '安全优先' },
  { key: 'lag_max', label: '差距最大' },
  { key: 'lead_max', label: '优势最大' },
  { key: 'default', label: '高频顺序' },
];

type RankSortKey = 'health_score' | 'avg_rating' | 'samples' | 'nps_estimate';

const DOMAIN_CN: Record<string, string> = DOMAIN_LABELS_CN;

const fmtRating = (r: number | null) => (r === null ? '—' : `${r.toFixed(2)}★`);
const fmtPct = (n: number) => `${n.toFixed(1)}%`;
const fmtHealth = (h: number | null) => (h === null || h === undefined ? '—' : h.toFixed(1));

function competitorOverallTier(rec: string | null | undefined): string {
  if (!rec) return '—';
  if (rec === '立刻修补') return '短板显著（重点反击目标）';
  if (rec === '高优修补' || rec === '重点改进') return '存在短板（可切入反击）';
  if (rec === '保持优势' || rec === '表现健康') return '标杆强劲（可拆解学习）';
  return '表现平稳';
}

function competitorThemeTier(tier: string, isSafety: boolean): string {
  if (isSafety || tier === 'P0 立刻阻断') return '竞品安全隐患';
  if (tier === '高优修补') return '竞品高频短板';
  if (tier === '两极分化观察') return '竞品两极分化';
  return '竞品低频痛点';
}

const QuoteCard: React.FC<{ q: ProductQuote; footer?: React.ReactNode }> = ({ q, footer }) => {
  const [expanded, setExpanded] = useState(false);
  const isPrivate = isPrivateSourceDomain(q.source_domain);
  const channelText = localizeDomainCn(q.source_domain);
  const isLong = (q.original?.length ?? 0) > 160 || (q.zh?.length ?? 0) > 140;
  return (
    <div className="quote-card" data-testid="product-quote-card">
      <div className="quote-meta">
        <span>
          {q.is_safety && (
            <span className="badge badge-danger" style={{ marginRight: 6, fontSize: 'var(--text-xs)' }}>
              P0 安全
            </span>
          )}
          {q.has_star_sentiment_conflict && (
            <span className="badge badge-warning" style={{ marginRight: 6, fontSize: 'var(--text-xs)' }}>
              星级与文本情绪存在反差
            </span>
          )}
          <strong>匿名买家</strong> · {channelText}
          {q.country_code ? ` · ${q.country_code} 站` : ''} · {q.lang_cn || localizeLangCn(q.lang)}
          {q.theme_name ? ` · ${q.theme_name}` : ''}
        </span>
        <span>
          {q.rating !== null ? (
            <>
              <span aria-hidden="true">{`${'★'.repeat(q.rating)}${'☆'.repeat(5 - q.rating)}`}</span>
              <span className="sr-only">{q.rating} 星</span>
              {' · '}
            </>
          ) : isPrivate ? (
            <span>无星级渠道 · </span>
          ) : (
            <span>无星级 · </span>
          )}
          {q.occurred_at}
        </span>
      </div>
      {q.lang !== 'zh' && q.zh ? (
        <>
          <p className={`quote-zh is-primary${isLong && !expanded ? ' quote-clamp-2' : ''}`}>{q.zh}</p>
          <p className={`quote-original is-secondary${isLong && !expanded ? ' quote-clamp-2' : ''}`}>{q.original}</p>
        </>
      ) : (
        <p className={`quote-original${isLong && !expanded ? ' quote-clamp-2' : ''}`}>{q.original}</p>
      )}
      {isLong && (
        <div style={{ marginTop: 4 }}>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            style={{ padding: '2px 6px', fontSize: 'var(--text-xs)', minHeight: 26 }}
            onClick={() => setExpanded((prev) => !prev)}
          >
            {expanded ? '收起全文' : '展开全文'}
          </button>
        </div>
      )}
      {footer && <div className="quote-card-ops">{footer}</div>}
    </div>
  );
};

export const ProductsPage: React.FC<Props> = ({
  productId,
  routeSearch = '',
  refreshVersion = 0,
  activeRole = '老板',
  rbacIdentity = 'boss',
  onRoleChange,
  availableFilters,
  vineExcludedCount = 0,
  externalFilters,
  onExternalFiltersChange,
  onSelectFinding,
  onDataMutated,
  onNavigate,
  onToast,
}) => {
  const [activeTab, setActiveTab] = useState<ProductTab>(() => resolveProductTab(routeSearch));
  const [productsViewTab, setProductsViewTab] = useState<'ranking' | 'matrix' | 'compare' | 'simulator'>(() => {
    const sec = parseHashSearchParams(routeSearch).get('section');
    if (sec === 'matrix') return 'matrix';
    if (sec === 'compare') return 'compare';
    if (sec === 'simulator') return 'simulator';
    return 'ranking';
  });
  const [matrixMode, setMatrixMode] = useState<MatrixMode>('negative');
  const [matrixSort, setMatrixSort] = useState<MatrixSortKey>('safety_first');
  const [showNoCompDims, setShowNoCompDims] = useState(false);
  const [matrixPage, setMatrixPage] = useState<number>(1);
  const [showCompDetailTable, setShowCompDetailTable] = useState(false);
  const [selectedMatrixOwnId] = useState<string>('');
  const [samplePreviewKey, setSamplePreviewKey] = useState<IsolatedSamplePreview['key'] | null>(null);
  const [rankSort, setRankSort] = useState<{ key: RankSortKey; dir: 'desc' | 'asc' }>({
    key: 'health_score',
    dir: 'desc',
  });
  const [matrixHighlighted, setMatrixHighlighted] = useState(false);
  const [linkedProductId, setLinkedProductId] = useState<string | null>(null);
  const [linkedSource, setLinkedSource] = useState<'scatter' | 'table' | null>(null);
  const [scatterZoomCore, setScatterZoomCore] = useState(false);
  const [compareCompId, setCompareCompId] = useState<string | null>(
    () => parseHashSearchParams(routeSearch).get('comp') || null
  );
  const rankingWrapRef = useRef<HTMLDivElement | null>(null);
  const [rankingScroll, setRankingScroll] = useState<{ left: boolean; right: boolean }>({ left: false, right: false });
  const [showNpsCiManual, setShowNpsCiManual] = useState(false);
  const [issuePage, setIssuePage] = useState<number>(1);

  // Single-product Quote library server-side filters & pagination (Stage 2: 20 per page)
  const [quoteThemeFilter, setQuoteThemeFilter] = useState<string>('');
  const [quoteSentFilter, setQuoteSentFilter] = useState<string>('');
  const [quoteRatingFilter, setQuoteRatingFilter] = useState<string>('');
  const [quoteLangFilter, setQuoteLangFilter] = useState<string>('');
  const [quoteKeyword, setQuoteKeyword] = useState<string>('');
  const [quoteSort, setQuoteSort] = useState<'date_desc' | 'rating_asc'>('date_desc');
  const [quotePage, setQuotePage] = useState<number>(1);
  const quotePageSize = 20;

  const [internalFilters, setInternalFilters] = useState<SliceFilters>(() => parseSliceFiltersFromHash(routeSearch));
  const filters = externalFilters ?? internalFilters;
  const setFilters = onExternalFiltersChange ?? setInternalFilters;
  const filtersKey = JSON.stringify(filters);
  const quoteQueryKey = JSON.stringify({
    quotePage,
    quoteThemeFilter,
    quoteSentFilter,
    quoteRatingFilter,
    quoteLangFilter,
    quoteKeyword,
    quoteSort,
  });
  const [view, loadView, viewRefreshing] = useResource(
    () => getProducts(filters),
    [filtersKey, refreshVersion],
    `/api/v1/workbench/products${buildSliceQuery(filters)}`,
    { keepPreviousData: true }
  );
  const [overviewRes, , overviewRefreshing] = useResource(
    () => getOverview({ ...filters, all: true }),
    [filtersKey, refreshVersion],
    `/api/v1/workbench/overview${buildSliceQuery({ ...filters, all: true })}`,
    { keepPreviousData: true }
  );
  const isSliceRefreshing = viewRefreshing || overviewRefreshing;
  const detailQuery = productId
    ? {
        ...filters,
        quote_page: quotePage,
        quote_page_size: quotePageSize,
        quote_theme: quoteThemeFilter || undefined,
        quote_sentiment: quoteSentFilter || undefined,
        quote_rating: quoteRatingFilter || undefined,
        quote_lang: quoteLangFilter || undefined,
        quote_keyword: quoteKeyword.trim() || undefined,
        quote_sort: quoteSort,
      }
    : undefined;
  const [detail, loadDetail] = useResource(
    () =>
      productId && detailQuery
        ? getProduct(productId, detailQuery)
        : Promise.resolve({ live: true, kind: 'not_found' as const }),
    [productId, filtersKey, quoteQueryKey, refreshVersion],
    productId && detailQuery ? productDetailPath(productId, detailQuery) : undefined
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

  // Clear compare drawer on filter reset or empty-slice transition without violating hook ordering
  const viewTotalSamples =
    view.state === 'ready'
      ? [...(view.data.own_products ?? []), ...(view.data.competitor_products ?? [])].reduce(
          (acc, item) => acc + (item.samples ?? 0),
          0
        )
      : -1;
  useEffect(() => {
    if (viewTotalSamples === 0 && hasActiveContextFilters(filters) && compareCompId) {
      setCompareCompId(null);
    }
  }, [viewTotalSamples, filters, compareCompId]);

  // Sync inherited filters whenever hash query params change (fallback only when uncontrolled)
  useEffect(() => {
    if (externalFilters) return;
    setInternalFilters(parseSliceFiltersFromHash(routeSearch));
  }, [routeSearch, externalFilters]);

  // Track horizontal scroll bounds for the health ranking table so narrow viewports show clear affordance
  useEffect(() => {
    if (productId || productsViewTab !== 'ranking') {
      setRankingScroll({ left: false, right: false });
      return undefined;
    }
    const el = rankingWrapRef.current;
    if (!el) return undefined;
    const measure = () => {
      setRankingScroll({
        left: el.scrollLeft > 2,
        right: el.scrollLeft + el.clientWidth < el.scrollWidth - 2,
      });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    el.addEventListener('scroll', measure, { passive: true });
    window.addEventListener('resize', measure);
    return () => {
      ro.disconnect();
      el.removeEventListener('scroll', measure);
      window.removeEventListener('resize', measure);
    };
  }, [productId, productsViewTab, view.state, filtersKey]);

  // Switch directly to 1+10 Matrix, 1v1 Compare, or Simulator tab when navigated via ?section=matrix|compare|simulator (&comp=...).
  useEffect(() => {
    if (productId) return;
    const sp = parseHashSearchParams(routeSearch);
    const sec = sp.get('section');
    const comp = sp.get('comp');
    if (comp) {
      setCompareCompId(comp);
    }
    if (sec === 'matrix') {
      setProductsViewTab('matrix');
      setMatrixHighlighted(true);
      const clearTimer = window.setTimeout(() => setMatrixHighlighted(false), 2600);
      return () => window.clearTimeout(clearTimer);
    }
    if (sec === 'compare') {
      setProductsViewTab('compare');
    }
    if (sec === 'simulator') {
      setProductsViewTab('simulator');
    }
    return undefined;
  }, [productId, routeSearch]);

  useEffect(() => {
    setMatrixPage(1);
  }, [matrixMode, matrixSort, showNoCompDims, filtersKey, selectedMatrixOwnId]);

  useEffect(() => {
    setActiveTab(resolveProductTab(routeSearch));
    setQuoteThemeFilter('');
    setQuoteSentFilter('');
    setQuoteRatingFilter('');
    setQuoteLangFilter('');
    setQuoteKeyword('');
    setQuoteSort('date_desc');
    setQuotePage(1);
    setShowNpsCiManual(false);
    setIssuePage(1);
    if (productId) {
      setCompareCompId(null);
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
  }, [productId, routeSearch]);

  const resetFilters = () => {
    setFilters({ window_days: null, country: null, source_domain: null, include_vine: false });
  };

  const openCell = (row: { product_id: string; title: string }, dim: MatrixDimension, cell: MatrixCell) => {
    const quotes = cell.quotes ?? [];
    trackEvent('wb_evidence_drawer_open', {
      source_page: 'products',
      metric_name: 'overall_negative_rate',
      evidence_count: quotes.length,
      is_translated: quotes.some((q) => q.lang !== 'zh' && Boolean(q.zh)),
    });
    const dimTitle =
      matrixMode === 'positive'
        ? dim.positive_label || dim.name
        : matrixMode === 'mention'
          ? dim.neutral_label || dim.name
          : dim.name;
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

  /** Open unified FindingDrawer for a specific dimension from the 1+10 matrix. */
  const openDrawerForDimension = (dim: MatrixDimension, forceOpp?: boolean) => {
    const preferOpp =
      forceOpp !== undefined
        ? forceOpp
        : !dim.is_safety &&
          (matrixMode === 'positive' ||
            (dim.delta_vs_comp_neg_pp !== undefined && dim.delta_vs_comp_neg_pp <= -10 && (dim.own_pos_count ?? 0) > 0));
    const matched =
      liveFindings.find(
        (f) => f.themeId === dim.theme_id && (preferOpp ? f.layer === 'opportunity' : f.layer === 'urgent')
      ) ?? liveFindings.find((f) => f.themeId === dim.theme_id);
    if (matched && onSelectFinding) {
      onSelectFinding(matched);
      return;
    }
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
      platform: DOMAIN_CN[q.source_domain] ?? (q.platform === 'amazon' ? 'Amazon' : q.platform),
      sourceDomain: q.source_domain,
      rating: q.rating,
      date: q.occurred_at,
      buyerTag: '匿名买家',
      original: q.original,
      zh: q.zh,
      sku: ownProd.title,
    }));
    const displayTitle = preferOpp ? dim.positive_label || dim.name : dim.name;
    const targetExpert = formatSageExpertDisplay(
      preferOpp
        ? dim.handoff_target_opp || '叙事'
        : dim.handoff_target_risk || (dim.is_safety ? '安界' : '质守'),
      preferOpp
    );
    const rateVal = preferOpp ? dim.own_pos_rate_pct ?? 0 : dim.own_neg_rate_pct ?? 0;
    const compMed = preferOpp ? dim.comp_median_pos_rate_pct : dim.comp_median_neg_rate_pct;
    const denom = ownProd.samples || 1;
    const numer = preferOpp ? dim.own_pos_count ?? 0 : dim.own_neg_count ?? 0;
    const synthesized: FindingItem = {
      id: `matrix:${ownProd.product_id}:${dim.theme_id}:${preferOpp ? 'opp' : 'risk'}`,
      productId: ownProd.product_id,
      productTitle: ownProd.title,
      themeId: dim.theme_id,
      layer: preferOpp ? 'opportunity' : 'urgent',
      opportunityType: preferOpp ? '竞品短板反击' : undefined,
      priority: dim.is_safety ? 'P0' : preferOpp ? 'P2' : 'P1',
      priorityReason:
        (() => {
          const cmp = formatComparisonDelta(rateVal, compMed, { higherIsBetter: preferOpp });
          return cmp ? `${cmp.directionText}（${cmp.qualityText}）` : undefined;
        })(),
      isSafety: Boolean(dim.is_safety),
      insufficientSample: false,
      isSample: false,
      category: preferOpp ? '竞品短板反击' : '竞品对比短板',
      title: displayTitle,
      summary: preferOpp
        ? `在 1+10 竞品对比矩阵中，「${displayTitle}」本品正面提及率 ${rateVal.toFixed(1)}%（${numer}/${denom}），适合交给 ${targetExpert} 放大为主图与详情页差异化卖点。`
        : `在 1+10 竞品对比矩阵中，「${displayTitle}」本品负面提及率 ${rateVal.toFixed(1)}%（${numer}/${denom}），建议交由 ${targetExpert} 核验原话并跟进改善。`,
      sku: `${ownProd.title} · ${ownProd.sku}`,
      metric: {
        rateLabel: preferOpp ? '好评提及率' : dim.is_safety ? '安全提及率' : '负面提及率',
        rate: `${rateVal.toFixed(1)}%`,
        ratePct: rateVal,
        numerator: numer,
        denominator: denom,
        range95:
          cell?.ci_pct && !cell.insufficient
            ? `${cell.ci_pct[0].toFixed(1)}% – ${cell.ci_pct[1].toFixed(1)}%`
            : '样本不足（不出区间）',
        delta: compMed !== undefined ? `竞品同口径中位 ${compMed.toFixed(1)}%` : '暂无竞品中位',
        baseline: compMed !== undefined ? `10 款竞品同口径中位 ${compMed.toFixed(1)}%` : '1+10 竞品对比矩阵',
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

  /** Open unified FindingDrawer for a specific theme inside single-product detail. */
  const openDrawerForProductTheme = (
    d: ProductDetail,
    theme: ProductDetail['themes'][number],
    mode: 'risk' | 'opportunity' = 'risk'
  ) => {
    const preferOpp = mode === 'opportunity' && !theme.is_safety;
    const matched =
      liveFindings.find(
        (f) =>
          f.productId === d.product.product_id &&
          f.themeId === theme.theme_id &&
          (preferOpp ? f.layer === 'opportunity' : f.layer === 'urgent')
      ) ?? liveFindings.find((f) => f.productId === d.product.product_id && f.themeId === theme.theme_id);
    if (matched && onSelectFinding) {
      onSelectFinding(matched);
      return;
    }
    if (!onSelectFinding) return;
    const targetSent = preferOpp ? 'positive' : 'negative';
    const quotes = d.quotes
      .filter((q) => q.theme_id === theme.theme_id && (q.sentiment === targetSent || theme.is_safety))
      .slice(0, 12)
      .map((q) => ({
        id: q.voice_id,
        lang: q.lang.toUpperCase(),
        langLabel: q.lang_cn,
        platform: DOMAIN_CN[q.source_domain] ?? (q.platform === 'amazon' ? 'Amazon' : q.platform),
        sourceDomain: q.source_domain,
        rating: q.rating,
        date: q.occurred_at,
        buyerTag: '匿名买家',
        original: q.original,
        zh: q.zh,
        sku: d.product.title,
      }));
    const displayTitle = preferOpp ? theme.positive_label || theme.name : theme.name;
    const numer = preferOpp ? theme.positive_count : theme.negative_count;
    const denom = d.product.samples || 1;
    const rateVal = preferOpp
      ? theme.overall_pos_rate_pct ?? (numer / denom) * 100
      : theme.overall_neg_rate_pct ?? (numer / denom) * 100;
    const targetExpert = formatSageExpertDisplay(
      theme.is_safety ? '安界' : preferOpp ? '叙事' : '质守',
      preferOpp
    );
    const synthesized: FindingItem = {
      id: `product:${d.product.product_id}:${theme.theme_id}:${preferOpp ? 'opp' : 'risk'}`,
      productId: d.product.product_id,
      productTitle: d.product.title,
      themeId: theme.theme_id,
      layer: preferOpp ? 'opportunity' : 'urgent',
      opportunityType: preferOpp ? '主图卖点放大' : undefined,
      priority: theme.is_safety ? 'P0' : preferOpp ? 'P2' : 'P1',
      isSafety: Boolean(theme.is_safety),
      insufficientSample: false,
      isSample: false,
      category: theme.is_safety ? '安全隐患置顶' : preferOpp ? '核心卖点放大' : '单品诊断议题',
      title: displayTitle,
      summary: preferOpp
        ? `「${d.product.title}」在「${displayTitle}」上获得 ${numer}/${denom} 条好评提及（${fmtPct(rateVal)}）。`
        : `「${d.product.title}」在「${displayTitle}」下出现 ${numer}/${denom} 条负面原话（${fmtPct(rateVal)}）。`,
      sku: `${d.product.title} · ${d.product.sku}`,
      metric: {
        rateLabel: preferOpp ? '好评提及率' : theme.is_safety ? '安全提及率' : '负面提及率',
        rate: fmtPct(rateVal),
        ratePct: rateVal,
        numerator: numer,
        denominator: denom,
        range95: `${fmtPct(theme.ci_pct[0])} – ${fmtPct(theme.ci_pct[1])}`,
        delta:
          theme.comp_median_overall_neg_pct != null
            ? `竞品负面中位 ${fmtPct(theme.comp_median_overall_neg_pct)}`
            : theme.risk_tier ?? '持续观察',
        baseline: `本品全渠道可计数样本 ${denom} 条`,
      },
      roleOrder: { 老板: 1, 产品: 1, 品牌: 1, 运营: 1, 客服: 1 },
      roleNote: {
        老板: `围绕「${displayTitle}」，建议交由 ${targetExpert} 跟进形成闭环。`,
        产品: `核验「${displayTitle}」多语种原话与私有渠道工单，定位共因。`,
        品牌: `结合竞品中位对比，沉淀「${displayTitle}」的口碑沟通与验证动作。`,
        运营: `针对「${displayTitle}」同步优化主图卖点与详情页预期管理。`,
        客服: `沉淀「${displayTitle}」多语种高频排查话术与预警登记。`,
      },
      quotes,
      totalQuotesCount: quotes.length,
      handoffTarget: targetExpert,
    };
    onSelectFinding(synthesized);
  };

  /** Open unified FindingDrawer for P0 safety (priority #1) or top issue. */
  const openDrawerForTopIssue = (d: ProductDetail) => {
    const safetyTheme = d.themes.find((t) => t.is_safety && t.negative_count > 0);
    if (safetyTheme) {
      openDrawerForProductTheme(d, safetyTheme, 'risk');
      return;
    }
    const issue = d.themes.find((t) => t.name === d.product.top_issue) ?? d.themes.find((t) => t.negative_count > 0);
    if (issue) openDrawerForProductTheme(d, issue, 'risk');
  };

  /** Open unified FindingDrawer from Listing diagnostic / Batch / Logistics rows. */
  const openDrawerForExtendedTopic = (
    d: ProductDetail,
    opts: {
      idSuffix: string;
      themeId?: string;
      title: string;
      layer: 'urgent' | 'opportunity';
      priority: 'P0' | 'P1' | 'P2';
      category: string;
      summary: string;
      rateLabel: string;
      rateText: string;
      ratePct: number;
      numerator: number;
      denominator: number;
      deltaText: string;
      baselineText: string;
      handoffTarget: string;
      quoteFilterDomain?: string;
    }
  ) => {
    if (!onSelectFinding) return;
    if (opts.themeId) {
      const matchedLive = liveFindings.find(
        (f) =>
          f.productId === d.product.product_id &&
          f.themeId === opts.themeId &&
          f.layer === opts.layer
      );
      if (matchedLive && !opts.quoteFilterDomain) {
        onSelectFinding(matchedLive);
        return;
      }
    }
    const quotes = d.quotes
      .filter((q) => {
        if (opts.quoteFilterDomain) return q.source_domain === opts.quoteFilterDomain;
        if (opts.themeId && q.theme_id === opts.themeId) {
          return opts.layer === 'opportunity' ? q.sentiment === 'positive' : q.sentiment === 'negative';
        }
        return opts.layer === 'opportunity' ? q.sentiment === 'positive' : q.sentiment === 'negative';
      })
      .slice(0, 12)
      .map((q) => ({
        id: q.voice_id,
        lang: q.lang.toUpperCase(),
        langLabel: q.lang_cn,
        platform: DOMAIN_CN[q.source_domain] ?? (q.platform === 'amazon' ? 'Amazon' : q.platform),
        sourceDomain: q.source_domain,
        rating: q.rating,
        date: q.occurred_at,
        buyerTag: '匿名买家',
        original: q.original,
        zh: q.zh,
        sku: d.product.title,
      }));
    const synthesized: FindingItem = {
      id: `ext:${d.product.product_id}:${opts.idSuffix}`,
      productId: d.product.product_id,
      productTitle: d.product.title,
      themeId: opts.themeId,
      layer: opts.layer,
      opportunityType: opts.layer === 'opportunity' ? '主图卖点放大' : undefined,
      priority: opts.priority,
      isSafety: opts.priority === 'P0',
      insufficientSample: false,
      isSample: false,
      category: opts.category,
      title: opts.title,
      summary: opts.summary,
      sku: `${d.product.title} · ${d.product.sku}`,
      metric: {
        rateLabel: opts.rateLabel,
        rate: opts.rateText,
        ratePct: opts.ratePct,
        numerator: opts.numerator,
        denominator: Math.max(1, opts.denominator),
        range95: '详见单品扩展诊断明细',
        delta: opts.deltaText,
        baseline: opts.baselineText,
      },
      roleOrder: { 老板: 1, 产品: 1, 品牌: 1, 运营: 1, 客服: 1 },
      roleNote: {
        老板: `围绕「${opts.title}」，建议交由 ${opts.handoffTarget} 跟进验证并闭环。`,
        产品: `核验「${opts.title}」对应批次与真实评论，确认根因或规格改进点。`,
        品牌: `结合「${opts.title}」买家反馈校准站内宣称与差异化卖点表达。`,
        运营: `针对「${opts.title}」同步调整详情页、主图卖点或广告投放词策略。`,
        客服: `围绕「${opts.title}」补充售前预期管理与售后快速排查口径。`,
      },
      quotes,
      totalQuotesCount: quotes.length,
      handoffTarget: opts.handoffTarget,
    };
    onSelectFinding(synthesized);
  };

  const openDrawerForListingCell = (
    d: ProductDetail,
    cell: ListingDiagnosticCell,
    kind: 'over_promise' | 'listing_gap'
  ) => {
    const isGap = kind === 'listing_gap';
    openDrawerForExtendedTopic(d, {
      idSuffix: `listing:${kind}:${cell.country_code}:${cell.selling_point_key}`,
      themeId: cell.theme_id,
      title: isGap
        ? `${cell.country_code} 站埋没卖点：${cell.selling_point_label}`
        : `${cell.country_code} 站过度承诺：${cell.selling_point_label}`,
      layer: isGap ? 'opportunity' : 'urgent',
      priority: isGap ? 'P2' : 'P1',
      category: isGap ? 'Listing 埋没卖点' : 'Listing 过度承诺',
      summary: isGap
        ? `${cell.country_code} 站真实评论高频夸赞「${cell.selling_point_label}」（正面占比 ${cell.positive_rate_pct.toFixed(1)}%，提及 ${cell.mentions}/${cell.total_reviews}），但当前详情页尚未重点突出，建议提炼为主图与五点卖点。`
        : `${cell.country_code} 站详情页重点宣传「${cell.selling_point_label}」，但真实评论负面提及占比达 ${cell.negative_rate_pct.toFixed(1)}%（提及 ${cell.mentions}/${cell.total_reviews}），存在预期落差，建议校准宣称并同步品控排查。`,
      rateLabel: isGap ? '评论好评占比' : '评论负面占比',
      rateText: `${(isGap ? cell.positive_rate_pct : cell.negative_rate_pct).toFixed(1)}%`,
      ratePct: isGap ? cell.positive_rate_pct : cell.negative_rate_pct,
      numerator: cell.mentions,
      denominator: cell.total_reviews,
      deltaText: `${cell.country_code} 站提及率 ${cell.mention_rate_pct.toFixed(1)}%`,
      baselineText: `${cell.country_code} 站详情页卖点与评论交叉诊断`,
      handoffTarget: formatSageExpertDisplay(cell.handoff_target || '叙事', isGap),
    });
  };

  const openDrawerForAdLeakTerm = (d: ProductDetail, term: AdSearchTermItem) => {
    openDrawerForExtendedTopic(d, {
      idSuffix: `ads:${term.search_term.toLowerCase().replace(/[^a-z0-9]+/g, '_').slice(0, 32)}`,
      themeId: term.linked_theme_id ?? undefined,
      title: `广告词流量止血：「${term.search_term}」× ${term.linked_theme_name ?? '高频差评'}`,
      layer: 'urgent',
      priority: 'P1',
      category: '广告搜索词 × 口碑痛点',
      summary: `搜索词「${term.search_term}」消耗 ${term.currency} ${term.cost.toFixed(2)}（点击 ${term.clicks} 次，转化率 ${term.cvr_pct.toFixed(1)}%${
        term.acos_pct != null ? `，ACoS ${term.acos_pct.toFixed(1)}%` : '，0 成交'
      }），与本品高频差评「${term.linked_theme_name ?? '核心痛点'}」（${term.linked_negative_count} 条负面）高度相关；建议核验原话后调整否词/出价或前置回应痛点。`,
      rateLabel: '广告转化率 CVR',
      rateText: `${term.cvr_pct.toFixed(1)}%`,
      ratePct: term.cvr_pct,
      numerator: term.purchases,
      denominator: Math.max(1, term.clicks),
      deltaText: term.acos_pct != null ? `ACoS ${term.acos_pct.toFixed(1)}%` : '高花费低转化',
      baselineText: `关联差评「${term.linked_theme_name ?? '高频痛点'}」${term.linked_negative_count} 条`,
      handoffTarget: formatSageExpertDisplay('衡价'),
    });
  };

  // ==================== SINGLE-PRODUCT DETAIL VIEW (Module 3) ====================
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
    const ed = d.extended_diagnostics;
    const tabId = (tab: ProductTab) => `product-tab-${PRODUCT_TABS.indexOf(tab)}`;
    const panelId = 'product-tab-panel';
    const viewInsufficient = (tab: ProductTab) => () => setActiveTab(tab);

    // Tab 1: P0 safety always pinned first, then public negative rate DESC (matching header badge)
    const issues = d.themes
      .filter((t) => t.negative_count > 0)
      .sort((a, b) => {
        if (a.is_safety && !b.is_safety) return -1;
        if (!a.is_safety && b.is_safety) return 1;
        const rateA = a.public_neg_rate_pct ?? a.overall_neg_rate_pct ?? 0;
        const rateB = b.public_neg_rate_pct ?? b.overall_neg_rate_pct ?? 0;
        if (Math.abs(rateB - rateA) > 1e-6) return rateB - rateA;
        return b.negative_count - a.negative_count;
      });

    // Tab 2: Positive concrete selling points (exclude negative-dominated themes & weakness polarity)
    const allPosThemes = d.themes.filter(
      (t) =>
        t.positive_count > 0 &&
        !t.is_safety &&
        t.polarity_state !== 'weakness' &&
        t.positive_count >= t.negative_count
    );
    const concretePosThemes = allPosThemes.filter((t) => !t.is_generic_emotion);
    const strengths = (concretePosThemes.length > 0 ? concretePosThemes : allPosThemes)
      .sort((a, b) => {
        const aLead =
          a.polarity_state === 'pure_advantage' &&
          a.comp_median_overall_pos_pct != null &&
          (a.public_pos_rate_pct ?? a.overall_pos_rate_pct ?? 0) > a.comp_median_overall_pos_pct;
        const bLead =
          b.polarity_state === 'pure_advantage' &&
          b.comp_median_overall_pos_pct != null &&
          (b.public_pos_rate_pct ?? b.overall_pos_rate_pct ?? 0) > b.comp_median_overall_pos_pct;
        if (aLead !== bLead) return aLead ? -1 : 1;
        return (b.public_pos_rate_pct ?? b.overall_pos_rate_pct ?? 0) - (a.public_pos_rate_pct ?? a.overall_pos_rate_pct ?? 0);
      })
      .slice(0, 8);

    const showCiInline = activeRole === '产品';
    const ratedTotal = d.nps?.samples ?? 0;
    const countableTotal = p.countable_samples ?? p.samples;
    const hasSafetyP0 = (p.safety_alerts ?? 0) > 0 || issues.some((t) => t.is_safety);
    const langTotal = d.languages.reduce((acc, l) => acc + l.samples, 0);

    const hasQuoteFilters = Boolean(
      quoteThemeFilter || quoteSentFilter || quoteRatingFilter || quoteLangFilter || quoteKeyword.trim()
    );

    const filteredQuotes = d.quotes;
    const totalQuotesCount = d.total_quotes_count ?? d.quotes.length;
    const filteredQuotesCount = d.filtered_quotes_count ?? d.quotes.length;
    const currentQuotePage = d.quote_page ?? quotePage;
    const totalQuotePages = d.quote_total_pages ?? 1;

    const npsCmpDetail = formatComparisonDelta(d.nps?.estimate, d.nps?.comp_median_nps, {
      higherIsBetter: true,
      unit: '',
    });
    const issuesPageSize = 10;
    const totalIssuePages = Math.max(1, Math.ceil(issues.length / issuesPageSize));
    const currentIssuePage = Math.min(issuePage, totalIssuePages);
    const pagedIssues = issues.slice(
      (currentIssuePage - 1) * issuesPageSize,
      currentIssuePage * issuesPageSize
    );
    const safetyCountThemes = issues.filter((t) => t.is_safety).length;
    const detailStarThreshold = p.is_own ? computeStarThreshold(p.avg_rating, ratedTotal) : null;
    const detailOwnProd = view.state === 'ready' ? view.data.own_products[0] ?? null : null;
    const compRatingGap =
      !p.is_own && detailOwnProd?.avg_rating != null && p.avg_rating != null
        ? p.avg_rating - detailOwnProd.avg_rating
        : null;

    return (
      <div data-testid="product-detail-page">
        <div className="page-header-compact" data-testid="page-header-compact">
          <div style={{ minWidth: 0, flex: '1 1 480px' }}>
            <div className="row" data-testid="product-detail-breadcrumb" style={{ gap: 6, marginBottom: 2 }}>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                style={{ padding: '2px 6px', minHeight: 24, fontSize: 'var(--text-xs)' }}
                onClick={() => onNavigate(buildRouteWithContext('/products', filters))}
              >
                ← 商品
              </button>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>/</span>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', whiteSpace: 'nowrap' }}>
                单品详情
              </span>
            </div>
            <h1 className="page-title" style={{ display: 'flex', alignItems: 'center', gap: 10, maxWidth: '100%' }}>
              <ProductBadgeAvatar title={p.title} isOwn={p.is_own} rank={p.health_rank} size="md" />
              <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', maxWidth: 780, minWidth: 0 }}>
                {p.title}
              </span>
              <InfoPopover label="查看单品口径与健康分权重" title="单品统计口径说明">
                <div>
                  健康分 {fmtHealth(p.health_score)} · 平均星级 {fmtRating(p.avg_rating)}
                  {ratedTotal > 0 ? `（${ratedTotal} 条含星级评分）` : ''}
                </div>
                <div style={{ marginTop: 4 }}>
                  {p.is_own ? `全渠道可计数样本 ${countableTotal} 条` : `该竞品公开评论样本 ${countableTotal} 条`}
                </div>
                <div style={{ marginTop: 4 }}>
                  {p.health_weight_note_cn ||
                    (p.is_own
                      ? p.health_has_return_data
                        ? '健康分权重：综合口碑 45% + 差评控制 35% + 安全扣分 12% + 退货控制 8%（有 P0 封顶 ≤ 69）。'
                        : '健康分权重（未接退货时自动回补）：综合口碑 49.5% + 差评控制 38.5% + 安全扣分 12%（有 P0 封顶 ≤ 69）。'
                      : '竞品健康分：基于公开评论平均星级、估算 NPS 与差评控制计算。')}
                </div>
              </InfoPopover>
            </h1>
            <div
              className="page-subtitle"
              style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}
            >
              <span>
                <span className="mono">{p.sku}</span> · {p.is_own ? '本品' : `竞品 ${p.slot_index}`}
                {p.avg_rating !== null ? ` · ${fmtRating(p.avg_rating)}` : ''}
                {p.health_rank && p.total_ranked ? ` · 健康分第 ${p.health_rank}/${p.total_ranked} 名` : ''}
              </span>
              {p.is_own && detailStarThreshold && (
                <span
                  className="os-star-target-pill"
                  data-testid="detail-star-threshold"
                  title={`约化解 ${detailStarThreshold.estFixes} 条 1★ 差评可跨过 ${detailStarThreshold.target.toFixed(1)}★ 流量门槛`}
                >
                  {detailStarThreshold.label}
                  <MetricHint id="star_threshold" />
                </span>
              )}
              {!p.is_own && compRatingGap !== null && (
                <span className="detail-comp-gap-badge" data-testid="detail-comp-gap-badge">
                  较本品 {compRatingGap >= 0 ? '+' : ''}
                  {compRatingGap.toFixed(2)}★
                </span>
              )}
              <span>· {p.is_own ? `可计数 ${countableTotal} 条` : `样本 ${countableTotal} 条`}</span>
              {hasSafetyP0 && (
                <span className="badge badge-danger">
                  P0 安全 {safetyCountThemes || p.safety_alerts} 项（{p.safety_voice_count ?? p.safety_alerts} 条高危原话）
                </span>
              )}
            </div>
          </div>
          {p.is_own && (
            <div className="detail-header-actions">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                data-testid="detail-open-simulator-btn"
                onClick={() => onNavigate(buildRouteWithContext('/products', filters, { section: 'simulator' }))}
              >
                测算冲星反超 →
              </button>
              {(hasSafetyP0 || p.top_issue) && (
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  data-testid="product-detail-header-cta"
                  onClick={() => openDrawerForTopIssue(d)}
                >
                  {hasSafetyP0 ? '处理 P0 安全项 →' : '核验首要问题并交给专家 →'}
                </button>
              )}
            </div>
          )}
          {!p.is_own && (
            <div className="detail-header-actions">
              <button
                type="button"
                className="btn btn-primary btn-sm"
                data-testid="comp-detail-compare-btn"
                onClick={() =>
                  onNavigate(buildRouteWithContext('/products', filters, { section: 'compare', comp: p.product_id }))
                }
              >
                与本品对比
              </button>
            </div>
          )}
        </div>

        <DataLineageBar lineage={d.data_lineage} />

        <div className="tabs-bar sticky-tabs-bar" role="tablist" aria-label="单品分析维度">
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
            hasActiveContextFilters(filters) ? (
              <EmptyFilterCard
                embossed
                subject="单品评价"
                detail="该范围内没有命中的单品评论或工单记录，可调整条件或一键恢复全量视图。"
                filters={filters}
                onReset={resetFilters}
                testId="product-detail-empty-state"
                resetTestId="product-detail-empty-reset-btn"
              />
            ) : (
              <StateView
                kind="empty"
                title="这个商品还没有收集到评论"
                message="接入店铺或评论数据后自动计算健康分、推荐意愿与主题。"
                actionLabel="去连接数据源"
                onAction={() => onNavigate('/connectors')}
              />
            )
          )}

          {/* TAB 1: 健康与问题诊断 — Wireframe 03: Top 4 Horizontal KPI Cards + Full-Width Theme Table */}
          {p.samples > 0 && activeTab === '健康与问题诊断' && (
            <div className="stack-md">
              <section className="kpi-pulse-grid kpi-pulse-grid--compact" aria-label="单品健康核心指标">
                <div className="kpi-pulse-tile" style={{ cursor: 'default' }}>
                  <span className="kpi-pulse-label" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                    <span>健康分（满分 100）</span>
                    <MetricHint id="health_score" />
                  </span>
                  <div className="kpi-pulse-value-row">
                    <strong className="kpi-pulse-value">{fmtHealth(p.health_score)}</strong>
                    {(p.health_rank ?? 0) > 0 && (p.total_ranked ?? 0) > 0 && (
                      <span className="badge badge-info" data-testid="detail-health-rank">
                        第 {p.health_rank}/{p.total_ranked} 名
                      </span>
                    )}
                  </div>
                  <span className="kpi-pulse-sub">
                    {p.is_own ? `综合定级：${p.recommendation ?? '—'}` : `竞品定级：${competitorOverallTier(p.recommendation)}`}
                  </span>
                </div>

                <div
                  className="kpi-pulse-tile"
                  style={{ cursor: 'default' }}
                  title={`95% 置信区间 ${fmtPct(p.negative_rate_ci_pct[0])}–${fmtPct(p.negative_rate_ci_pct[1])}`}
                >
                  <span className="kpi-pulse-label">低星差评占比（1–2★）</span>
                  <div className="kpi-pulse-value-row">
                    <strong className="kpi-pulse-value">{fmtPct(p.negative_rate_pct)}</strong>
                  </div>
                  <span className="kpi-pulse-sub">
                    {ratedTotal > 0 ? `${Math.round((p.negative_rate_pct / 100) * ratedTotal)} / ${ratedTotal} 条含星级` : `${countableTotal} 条样本`}
                    {showCiInline ? ` · CI ${fmtPct(p.negative_rate_ci_pct[0])}–${fmtPct(p.negative_rate_ci_pct[1])}` : ''}
                  </span>
                </div>

                <div className="kpi-pulse-tile" style={{ cursor: 'default' }}>
                  <span className="kpi-pulse-label" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                    <span>{p.is_own ? '一星修复空间' : '竞品一星差评分布'}</span>
                    <MetricHint id="star_lift_estimate" />
                  </span>
                  <div className="kpi-pulse-value-row">
                    <strong className="kpi-pulse-value">
                      {d.one_star_gap && d.one_star_gap.one_star_reviews > 0
                        ? p.is_own
                          ? `${d.one_star_gap.current_rating.toFixed(2)}★ → ${d.one_star_gap.projected_rating.toFixed(2)}★`
                          : `${d.one_star_gap.one_star_reviews} 条`
                        : fmtRating(p.avg_rating)}
                    </strong>
                  </div>
                  <span className="kpi-pulse-sub">
                    {d.one_star_gap && d.one_star_gap.one_star_reviews > 0
                      ? p.is_own
                        ? `一星 ${d.one_star_gap.one_star_reviews} 条（${fmtPct(d.one_star_gap.one_star_share * 100)}）· 半数改四星预估`
                        : `占含星级评价 ${fmtPct(d.one_star_gap.one_star_share * 100)}，可作反击切入点`
                      : '当前无一星差评'}
                  </span>
                </div>

                <div className="kpi-pulse-tile" style={{ cursor: 'default' }}>
                  <span className="kpi-pulse-label" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                    <span>健康分构成</span>
                    <InfoPopover label="查看健康分权重规则" title="健康分权重构成" align="right">
                      {p.health_weight_note_cn ||
                        (p.health_has_return_data
                          ? '基础口碑 45% + 负面控制 35% + 安全扣分 12% + 退货控制 8%；存在 P0 安全风险时封顶 ≤ 69。'
                          : '未接入退货时 8% 按比例回补：基础口碑 49.5% + 负面控制 38.5% + 安全扣分 12%；存在 P0 安全风险时封顶 ≤ 69。')}
                    </InfoPopover>
                  </span>
                  <div className="kpi-pulse-value-row">
                    <strong className="kpi-pulse-value">
                      {hasSafetyP0 ? '≤ 69 分' : '100 分'}
                    </strong>
                    {hasSafetyP0 ? (
                      <span className="badge badge-danger">P0 封顶</span>
                    ) : (
                      <span className="badge badge-neutral">无封顶</span>
                    )}
                  </div>
                  <span className="kpi-pulse-sub">
                    {p.health_has_return_data
                      ? '口碑 45% · 负面 35% · 安全 12% · 退货 8%'
                      : '口碑 49.5% · 负面 38.5% · 安全 12%'}
                  </span>
                </div>
              </section>

              <div className="card stack-sm" style={{ minWidth: 0 }}>
                <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <div className="row" style={{ gap: 8 }}>
                    <h3 className="section-title">
                      {p.is_own ? '问题主题诊断' : '竞品短板与反击切入点'}
                    </h3>
                    <span className="badge badge-neutral">公开评论同口径 · P0 置顶</span>
                  </div>
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    共 {issues.length} 项
                  </span>
                </div>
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
                  <div className="table-wrap" data-testid="detail-issues-table-wrap">
                    <table className="data-table data-table-compact" data-testid="detail-issues-table">
                      <thead>
                        <tr>
                          <th style={{ width: '25%' }}>主题与高频子问题</th>
                          <th style={{ width: '49%' }}>比较（公开评论同口径）</th>
                          <th style={{ width: '13%' }}>{p.is_own ? '风险分级' : '短板定级'}</th>
                          <th style={{ width: '13%' }}>行动</th>
                        </tr>
                      </thead>
                      <tbody>
                        {pagedIssues.map((t) => {
                          const overallNeg =
                            t.overall_neg_rate_pct ?? (t.negative_count / Math.max(1, countableTotal)) * 100;
                          const pubDen = t.public_total_countable ?? 0;
                          const pubNegCnt = t.public_negative_count ?? t.public_neg_count;
                          const usePublicPrimary =
                            p.is_own &&
                            pubDen > 0 &&
                            t.public_neg_rate_pct != null &&
                            pubNegCnt != null;
                          const rawTier = t.risk_tier ?? (t.is_safety ? 'P0 立刻阻断' : '持续观察');
                          const displayTier = p.is_own ? rawTier : competitorThemeTier(rawTier, Boolean(t.is_safety));
                          const tierBadgeClass =
                            rawTier === 'P0 立刻阻断'
                              ? 'badge-danger'
                              : rawTier === '高优修补'
                                ? 'badge-warning'
                                : rawTier === '两极分化观察'
                                  ? 'badge-info'
                                  : 'badge-neutral';
                          const withinNeg =
                            t.within_theme_neg_rate_pct ?? (t.negative_count / Math.max(1, t.samples)) * 100;
                          const extraRef = showCiInline
                            ? `95% 置信区间 ${fmtPct(t.ci_pct[0])}–${fmtPct(t.ci_pct[1])}`
                            : !p.is_own
                              ? `主题内负面浓度 ${fmtPct(withinNeg)}（${t.negative_count}/${t.samples}）`
                              : null;
                          return (
                            <tr key={t.theme_id} data-theme-id={t.theme_id}>
                              <td>
                                <div style={{ fontWeight: 600 }}>
                                  {t.is_safety && (
                                    <span className="badge badge-danger" style={{ marginRight: 6 }}>
                                      P0
                                    </span>
                                  )}
                                  {t.is_brand_compliance && !t.is_safety && (
                                    <span className="badge badge-warning" style={{ marginRight: 6 }}>
                                      品牌合规
                                    </span>
                                  )}
                                  {t.name}
                                </div>
                                {(() => {
                                  const safeSubIssues = filterSubIssuesForFinding(t.sub_issues, {
                                    layer: 'urgent',
                                    themeId: t.theme_id,
                                    isSafety: t.is_safety,
                                  });
                                  return safeSubIssues.length > 0 ? (
                                    <div className="row" style={{ gap: 4, flexWrap: 'wrap', marginTop: 4 }}>
                                      {safeSubIssues.slice(0, 3).map((si) => (
                                        <span
                                          key={si.label}
                                          className="badge badge-neutral"
                                          style={{ fontSize: 'var(--text-xs)', fontWeight: 500, padding: '1px 6px' }}
                                        >
                                          {si.label} {si.count}
                                        </span>
                                      ))}
                                    </div>
                                  ) : null;
                                })()}
                              </td>
                              <td>
                                <MetricCompare
                                  variant="table"
                                  higherIsBetter={false}
                                  dangerAccent={t.is_safety}
                                  ratePct={usePublicPrimary ? t.public_neg_rate_pct! : overallNeg}
                                  rateLabel="负面提及率"
                                  numerator={usePublicPrimary ? pubNegCnt! : t.negative_count}
                                  denominator={usePublicPrimary ? pubDen : countableTotal}
                                  denominatorUnit={usePublicPrimary || !p.is_own ? '公开评论' : '可计数样本'}
                                  compMedianPct={p.is_own ? t.comp_median_overall_neg_pct : null}
                                  hideComp={!p.is_own}
                                  csInfoText={!p.is_own ? `主题内负面浓度 ${fmtPct(withinNeg)}（${t.negative_count}/${t.samples}）` : null}
                                  allChannelRatePct={usePublicPrimary ? overallNeg : null}
                                  allChannelNumerator={usePublicPrimary ? t.negative_count : undefined}
                                  allChannelDenominator={usePublicPrimary ? countableTotal : undefined}
                                  extraRefText={extraRef}
                                  titleTooltip={`主题内负面浓度 ${fmtPct(withinNeg)}（${t.negative_count}/${t.samples}）`}
                                />
                              </td>
                              <td style={{ whiteSpace: 'nowrap' }}>
                                <span className={`badge ${tierBadgeClass}`}>{displayTier}</span>
                                {t.is_polarized && (
                                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 3 }}>
                                    {t.positive_count} 好 / {t.negative_count} 差
                                  </div>
                                )}
                              </td>
                              <td style={{ whiteSpace: 'nowrap' }}>
                                {p.is_own ? (
                                  <button
                                    type="button"
                                    className="btn btn-secondary btn-sm"
                                    style={{ padding: '4px 8px', fontSize: 12, whiteSpace: 'nowrap' }}
                                    data-testid={`detail-issue-handoff-${t.theme_id}`}
                                    onClick={() => openDrawerForProductTheme(d, t, 'risk')}
                                  >
                                    核验并交给专家
                                  </button>
                                ) : (
                                  <button
                                    type="button"
                                    className="btn btn-secondary btn-sm"
                                    style={{ padding: '4px 8px', fontSize: 12, whiteSpace: 'nowrap' }}
                                    data-testid={`detail-comp-issue-quotes-${t.theme_id}`}
                                    onClick={() => {
                                      setQuoteThemeFilter(t.theme_id);
                                      setQuoteSentFilter('negative');
                                      setQuoteRatingFilter('');
                                      setActiveTab('原话明细库');
                                    }}
                                  >
                                    看竞品原话 →
                                  </button>
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                    {totalIssuePages > 1 && (
                      <div className="row-between" style={{ padding: '8px 10px', fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                        <span>
                          第 {currentIssuePage} / {totalIssuePages} 页 · 共 {issues.length} 项
                        </span>
                        <div className="row" style={{ gap: 6 }}>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={currentIssuePage <= 1}
                            onClick={() => setIssuePage((pg) => Math.max(1, pg - 1))}
                          >
                            ‹ 上一页
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={currentIssuePage >= totalIssuePages}
                            onClick={() => setIssuePage((pg) => Math.min(totalIssuePages, pg + 1))}
                          >
                            下一页 ›
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>

              {p.is_own && ed?.financial_loss && (
                <div className="card stack-sm" data-testid="product-financial-loss-card">
                  <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                    <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                      <h3 className="section-title">退货与质保直接损失估算</h3>
                      {ed.financial_loss.is_calibrated && (
                        <span className="badge badge-warning">预览数据</span>
                      )}
                    </div>
                    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                      {ed.financial_loss.formula_note}
                    </span>
                  </div>
                  <div className="tuple-strip">
                    <div className="tuple-item">
                      <span className="tuple-label">估算直接损失总计</span>
                      <span className="tuple-value" style={{ color: 'var(--status-danger)' }}>
                        {ed.financial_loss.currency}{' '}
                        {ed.financial_loss.estimated_total_loss.toLocaleString('en-US', {
                          minimumFractionDigits: 2,
                          maximumFractionDigits: 2,
                        })}
                      </span>
                    </div>
                    <div className="tuple-item">
                      <span className="tuple-label">关联退货单数</span>
                      <span className="tuple-value">{ed.financial_loss.return_cases} 条</span>
                    </div>
                    <div className="tuple-item">
                      <span className="tuple-label">涉及故障/安全质保估算</span>
                      <span className="tuple-value">{ed.financial_loss.warranty_est_cases} 条</span>
                    </div>
                    <div className="tuple-item">
                      <span className="tuple-label">单品 / 退货处理 / 质保成本</span>
                      <span className="tuple-value">
                        {ed.financial_loss.currency} {ed.financial_loss.unit_cost.toFixed(0)} /{' '}
                        {ed.financial_loss.return_handling_cost.toFixed(1)} /{' '}
                        {ed.financial_loss.warranty_cost.toFixed(0)}
                      </span>
                    </div>
                  </div>
                  {ed.financial_loss.by_theme.length > 0 && (
                    <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', fontWeight: 600 }}>
                        按退货痛点分摊估算：
                      </span>
                      {ed.financial_loss.by_theme.map((bt) => (
                        <span key={bt.theme_id} className="badge badge-neutral">
                          {bt.theme_name}（{bt.return_mentions} 条 · 约 {ed.financial_loss?.currency}{' '}
                          {bt.estimated_loss.toLocaleString('en-US')}）
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* TAB 2: 卖点与竞品对比 — Full-width selling points table + link to Ranking (removes unreadable rating bar chart) */}
          {p.samples > 0 && activeTab === '卖点与竞品对比' && (
            <div className="stack-md">
              <div className="card stack-sm" style={{ minWidth: 0 }}>
                <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <div>
                    <h3 className="section-title">{p.is_own ? '核心卖点维度与竞品对比（公开评论同口径）' : '竞品主要好评卖点'}</h3>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                      {p.is_own
                        ? `本品好评率对比竞品好评中位（正对正）· 全渠道可计数 ${countableTotal} 条`
                        : `该竞品样本口径（${countableTotal} 条）`}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => onNavigate(buildRouteWithContext('/products', filters))}
                  >
                    查看 1+10 健康与星级排行 →
                  </button>
                </div>
                {strengths.length === 0 ? (
                  <StateView
                    kind="insufficient"
                    title="好评样本不足，暂无可用卖点"
                    message="当前筛选下暂无正面卖点提及；可先查看原话明细。"
                    onAction={viewInsufficient('原话明细库')}
                  />
                ) : (
                  <div className="table-wrap" data-testid="detail-strengths-table-wrap">
                    <table className="data-table data-table-compact" data-testid="detail-strengths-table">
                      <thead>
                        <tr>
                          <th style={{ width: '22%' }}>正向卖点</th>
                          <th style={{ width: '44%' }}>比较（公开评论同口径）</th>
                          <th style={{ width: '18%' }}>口碑状态</th>
                          <th style={{ width: '16%' }}>行动</th>
                        </tr>
                      </thead>
                      <tbody>
                        {strengths.map((t) => {
                          const overallPosRate =
                            t.overall_pos_rate_pct ?? (t.positive_count / Math.max(1, countableTotal)) * 100;
                          const pubDen = t.public_total_countable ?? 0;
                          const pubPosCount = t.public_positive_count ?? t.public_pos_count;
                          const usePubPos = p.is_own && pubDen > 0 && t.public_pos_rate_pct != null && pubPosCount != null;
                          const posRate = usePubPos ? t.public_pos_rate_pct! : overallPosRate;
                          const compPos = t.comp_median_overall_pos_pct;
                          const cmp = formatComparisonDelta(posRate, compPos, { higherIsBetter: true });
                          return (
                            <tr key={`str-${t.theme_id}`}>
                              <td style={{ fontWeight: 600 }}>{t.positive_label || t.name}</td>
                              <td>
                                <MetricCompare
                                  variant="table"
                                  higherIsBetter={true}
                                  ratePct={posRate}
                                  rateLabel="好评提及率"
                                  numerator={usePubPos ? pubPosCount! : t.positive_count}
                                  denominator={usePubPos ? pubDen : countableTotal}
                                  denominatorUnit={usePubPos || !p.is_own ? '公开评论' : '可计数样本'}
                                  compMedianPct={compPos}
                                  allChannelRatePct={usePubPos ? overallPosRate : null}
                                  allChannelNumerator={usePubPos ? t.positive_count : undefined}
                                  allChannelDenominator={usePubPos ? countableTotal : undefined}
                                />
                              </td>
                              <td>
                                {(() => {
                                  const polState = t.polarity_state;
                                  const isPure =
                                    polState === 'pure_advantage' ||
                                    (polState === undefined && Boolean(t.is_pure_advantage));
                                  const isWatchPos = polState === 'watch_positive';
                                  const isWeak = polState === 'weakness';
                                  const isPol =
                                    polState === 'polarized' ||
                                    (polState === undefined && Boolean(t.is_polarized));
                                  if (isPure) {
                                    const isDiff =
                                      cmp !== null ? cmp.isBetter : Boolean(t.is_differentiated_advantage);
                                    const badgeText = !p.is_own
                                      ? '稳定好评卖点'
                                      : isDiff
                                        ? '纯净差异化优势'
                                        : cmp?.isWorse
                                          ? '观察（低于竞品）'
                                          : '纯净正向';
                                    return (
                                      <span className={`badge ${isDiff || !p.is_own ? 'badge-success' : 'badge-neutral'}`}>
                                        {badgeText}
                                      </span>
                                    );
                                  }
                                  if (isWatchPos) {
                                    const leads = Boolean(cmp?.isBetter);
                                    return (
                                      <span className={`badge ${leads ? 'badge-info' : 'badge-neutral'}`}>
                                        {leads
                                          ? `好评占优 · 领先竞品（${t.positive_count} 好 / ${t.negative_count} 差）`
                                          : `正面占优 · 待稳固（${t.positive_count} 好 / ${t.negative_count} 差）`}
                                      </span>
                                    );
                                  }
                                  if (isPol) {
                                    return (
                                      <span className="badge badge-warning">
                                        两极分化（{t.positive_count} 好 / {t.negative_count} 差）
                                      </span>
                                    );
                                  }
                                  if (isWeak) {
                                    return (
                                      <span className="badge badge-danger">
                                        差评占优（{t.positive_count} 好 / {t.negative_count} 差）
                                      </span>
                                    );
                                  }
                                  return (
                                    <span className="badge badge-neutral">
                                      {t.polarity_label_cn || `观察（${t.positive_count} 好 / ${t.negative_count} 差）`}
                                    </span>
                                  );
                                })()}
                              </td>
                              <td style={{ whiteSpace: 'nowrap' }}>
                                {(() => {
                                  const polState = t.polarity_state;
                                  const isPure =
                                    polState === 'pure_advantage' ||
                                    (polState === undefined && Boolean(t.is_pure_advantage));
                                  const isWatchPos = polState === 'watch_positive';
                                  const canHandoffAdvantage =
                                    p.is_own &&
                                    ((isPure && !cmp?.isWorse) || (isWatchPos && Boolean(cmp?.isBetter)));
                                  return (
                                    <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                                      <button
                                        type="button"
                                        className="btn btn-ghost btn-sm"
                                        style={{ border: '1px solid var(--border-hairline)', padding: '3px 8px', fontSize: 12 }}
                                        onClick={() => {
                                          setQuoteThemeFilter(t.theme_id);
                                          setQuoteSentFilter('positive');
                                          setQuoteRatingFilter('');
                                          setQuotePage(1);
                                          setActiveTab('原话明细库');
                                        }}
                                      >
                                        看好评原话
                                      </button>
                                      {canHandoffAdvantage && (
                                        <button
                                          type="button"
                                          className="btn btn-secondary btn-sm"
                                          style={{ padding: '3px 8px', fontSize: 12 }}
                                          data-testid={`detail-strength-handoff-${t.theme_id}`}
                                          onClick={() => openDrawerForProductTheme(d, t, 'opportunity')}
                                        >
                                          交给专家 →
                                        </button>
                                      )}
                                    </div>
                                  );
                                })()}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {/* Listing Over-Promise & Buried Selling Point Diagnostics */}
              {p.is_own && ed?.listing_diagnostics?.available && (
                <div className="card stack-md" data-testid="product-listing-diagnostics">
                  <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                    <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                      <h3 className="section-title">Listing 过度承诺与埋没卖点诊断</h3>
                      {ed.listing_diagnostics.is_calibrated && (
                        <span className="badge badge-warning">预览数据</span>
                      )}
                    </div>
                    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                      {ed.listing_diagnostics.source_note_cn ||
                        '对照多站点详情页卖点宣称与真实买家评论提及率，识别预期落差与可放大卖点'}
                    </span>
                  </div>
                  <div className="grid-2" style={{ alignItems: 'start' }}>
                    <div className="card-subtle stack-sm" style={{ padding: 14 }}>
                      <div className="row-between" style={{ gap: 6, flexWrap: 'wrap' }}>
                        <strong style={{ fontSize: 'var(--text-sm)' }}>过度承诺预警</strong>
                        <span className="badge badge-danger">
                          高宣传 · 差评集中（{ed.listing_diagnostics.over_promises.length} 项）
                        </span>
                      </div>
                      {ed.listing_diagnostics.over_promises.length === 0 ? (
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                          当前各站点详情页重点宣称暂无显著差评反噬。
                        </div>
                      ) : (
                        <div className="stack-xs">
                          {Object.values(
                            ed.listing_diagnostics.over_promises.reduce<
                              Record<string, { key: string; cn: string; raw: string; cells: ListingDiagnosticCell[] }>
                            >((acc, cell) => {
                              const k = cell.selling_point_key || cell.selling_point_label;
                              if (!acc[k]) {
                                acc[k] = {
                                  key: k,
                                  cn: cell.selling_point_cn || cell.selling_point_label,
                                  raw: cell.selling_point_label,
                                  cells: [],
                                };
                              }
                              acc[k].cells.push(cell);
                              return acc;
                            }, {})
                          ).map((grp) => {
                            const lead = [...grp.cells].sort((a, b) => b.negative_rate_pct - a.negative_rate_pct)[0];
                            return (
                              <div
                                key={`op-grp-${grp.key}`}
                                className="card stack-xs"
                                style={{ padding: '10px 12px' }}
                              >
                                <div className="row-between" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-start' }}>
                                  <div style={{ minWidth: 0, flex: 1 }}>
                                    <div style={{ fontWeight: 500, fontSize: 'var(--text-xs)' }}>
                                      {grp.cn}
                                      {grp.raw && grp.raw !== grp.cn && (
                                        <span style={{ fontWeight: 400, color: 'var(--ink-muted)', marginLeft: 6 }}>
                                          （{grp.raw}）
                                        </span>
                                      )}
                                    </div>
                                    <div className="row" style={{ gap: 6, marginTop: 6, flexWrap: 'wrap' }}>
                                      {grp.cells.map((cell) => {
                                        const negCnt =
                                          cell.negative_mentions ??
                                          Math.round((cell.negative_rate_pct / 100) * cell.mentions);
                                        return (
                                          <span
                                            key={`op-pill-${cell.country_code}-${cell.selling_point_key}`}
                                            className="badge badge-danger"
                                            style={{ fontSize: 'var(--text-xs)' }}
                                          >
                                            {cell.country_code} 站 · 差评率 {cell.negative_rate_pct.toFixed(1)}%（{negCnt}/{cell.mentions} · 该站 {cell.total_reviews} 条）
                                          </span>
                                        );
                                      })}
                                    </div>
                                  </div>
                                  <button
                                    type="button"
                                    className="btn btn-secondary btn-sm"
                                    style={{ fontSize: 12, padding: '3px 8px', flexShrink: 0 }}
                                    onClick={() => openDrawerForListingCell(d, lead, 'over_promise')}
                                  >
                                    核验并交给专家 →
                                  </button>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>

                    <div className="card-subtle stack-sm" style={{ padding: 14 }}>
                      <div className="row-between" style={{ gap: 6, flexWrap: 'wrap' }}>
                        <strong style={{ fontSize: 'var(--text-sm)' }}>埋没卖点机会</strong>
                        <span className="badge badge-success">
                          未重点写进详情页 · 买家高频夸赞（{ed.listing_diagnostics.listing_gaps.length} 项）
                        </span>
                      </div>
                      {ed.listing_diagnostics.listing_gaps.length === 0 ? (
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                          当前暂无明显的未覆盖好评卖点缺口。
                        </div>
                      ) : (
                        <div className="stack-xs">
                          {Object.values(
                            ed.listing_diagnostics.listing_gaps.reduce<
                              Record<string, { key: string; cn: string; raw: string; cells: ListingDiagnosticCell[] }>
                            >((acc, cell) => {
                              const k = cell.selling_point_key || cell.selling_point_label;
                              if (!acc[k]) {
                                acc[k] = {
                                  key: k,
                                  cn: cell.selling_point_cn || cell.selling_point_label,
                                  raw: cell.selling_point_label,
                                  cells: [],
                                };
                              }
                              acc[k].cells.push(cell);
                              return acc;
                            }, {})
                          ).map((grp) => {
                            const lead = [...grp.cells].sort((a, b) => b.positive_rate_pct - a.positive_rate_pct)[0];
                            return (
                              <div
                                key={`lg-grp-${grp.key}`}
                                className="card stack-xs"
                                style={{ padding: '10px 12px' }}
                              >
                                <div className="row-between" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'flex-start' }}>
                                  <div style={{ minWidth: 0, flex: 1 }}>
                                    <div style={{ fontWeight: 500, fontSize: 'var(--text-xs)' }}>
                                      {grp.cn}
                                      {grp.raw && grp.raw !== grp.cn && (
                                        <span style={{ fontWeight: 400, color: 'var(--ink-muted)', marginLeft: 6 }}>
                                          （{grp.raw}）
                                        </span>
                                      )}
                                    </div>
                                    <div className="row" style={{ gap: 6, marginTop: 6, flexWrap: 'wrap' }}>
                                      {grp.cells.map((cell) => {
                                        const positiveCount =
                                          cell.positive_mentions ??
                                          Math.round((cell.positive_rate_pct / 100) * cell.mentions);
                                        return (
                                          <span
                                            key={`lg-pill-${cell.country_code}-${cell.selling_point_key}`}
                                            className="badge badge-success"
                                            style={{ fontSize: 'var(--text-xs)' }}
                                          >
                                            {cell.country_code} 站 · 好评率 {cell.positive_rate_pct.toFixed(1)}%（{positiveCount}/{cell.mentions} · 该站 {cell.total_reviews} 条）
                                          </span>
                                        );
                                      })}
                                    </div>
                                  </div>
                                  <button
                                    type="button"
                                    className="btn btn-secondary btn-sm"
                                    style={{ fontSize: 12, padding: '3px 8px', flexShrink: 0 }}
                                    onClick={() => openDrawerForListingCell(d, lead, 'listing_gap')}
                                  >
                                    核验并交给专家 →
                                  </button>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              )}

              {/* Compact 1+10 Competitor Star & Core Reputation Ranking (full width, 0 clipping at 1280px) */}
              {p.is_own &&
                view.state === 'ready' &&
                view.data.competitor_products.length > 0 &&
                (() => {
                  const rankedList = [...view.data.own_products, ...view.data.competitor_products].sort((a, b) => {
                    const ra = a.avg_rating ?? -1;
                    const rb = b.avg_rating ?? -1;
                    if (Math.abs(rb - ra) > 1e-6) return rb - ra;
                    const ha = a.health_score ?? -1;
                    const hb = b.health_score ?? -1;
                    if (Math.abs(hb - ha) > 1e-6) return hb - ha;
                    return (b.nps_estimate ?? -999) - (a.nps_estimate ?? -999);
                  });
                  return (
                    <div className="card stack-sm" style={{ minWidth: 0 }} data-testid="detail-tab2-comp-ranking">
                      <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                        <div>
                          <h3 className="section-title">1+10 竞品星级与核心口碑排行（公开评论同口径）</h3>
                          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                            按公开评论平均星级从高到低排序 · 完整保留品牌与型号后缀 · 点击任意竞品可下钻拆解
                          </div>
                        </div>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => onNavigate(buildRouteWithContext('/products?section=matrix', filters))}
                        >
                          进入 1+10 竞品矩阵 →
                        </button>
                      </div>
                      <div className="table-wrap">
                        <table className="data-table data-table-compact">
                          <thead>
                            <tr>
                              <th style={{ width: '6%' }}>排名</th>
                              <th style={{ width: '32%' }}>商品（品牌与型号）</th>
                              <th style={{ width: '10%' }}>平均星级</th>
                              <th style={{ width: '10%' }}>估算 NPS</th>
                              <th style={{ width: '9%' }}>健康分</th>
                              <th style={{ width: '11%' }}>公开样本</th>
                              <th style={{ width: '14%' }}>首要关注</th>
                              <th style={{ width: '8%' }}>操作</th>
                            </tr>
                          </thead>
                          <tbody>
                            {rankedList.map((item, idx) => (
                              <tr
                                key={`tab2-comp-${item.product_id}`}
                                style={item.is_own ? { background: 'var(--bg-subtle-blue)', fontWeight: 600 } : undefined}
                              >
                                <td className="mono">#{idx + 1}</td>
                                <td>
                                  <div style={{ fontWeight: 600, overflowWrap: 'break-word' }}>
                                    {item.title}
                                    {item.is_own && (
                                      <span className="badge badge-info" style={{ marginLeft: 6, fontSize: 'var(--text-xs)' }}>
                                        本品
                                      </span>
                                    )}
                                  </div>
                                  <div className="mono" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                                    {item.sku}
                                  </div>
                                </td>
                                <td className="mono" style={{ fontWeight: 500, whiteSpace: 'nowrap' }}>
                                  {fmtRating(item.avg_rating)}
                                </td>
                                <td className="mono" style={{ whiteSpace: 'nowrap' }}>
                                  {fmtNps(item.nps_estimate)}
                                </td>
                                <td className="mono" style={{ fontWeight: 500, color: 'var(--chart-blue-1)', whiteSpace: 'nowrap' }}>
                                  {fmtHealth(item.health_score)}
                                </td>
                                <td className="mono" style={{ whiteSpace: 'nowrap' }}>
                                  {item.public_review_countable_samples ?? item.countable_samples ?? item.samples} 条
                                </td>
                                <td style={{ fontSize: 'var(--text-xs)' }}>
                                  {item.safety_alerts > 0 && (
                                    <span className="badge badge-danger" style={{ fontSize: 'var(--text-xs)', marginRight: 4 }}>
                                      安全 {item.safety_alerts}
                                    </span>
                                  )}
                                  <span>{item.top_regular_issue ?? item.top_issue ?? '暂无'}</span>
                                </td>
                                <td style={{ whiteSpace: 'nowrap' }}>
                                  {item.product_id === p.product_id ? (
                                    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>当前</span>
                                  ) : (
                                    <button
                                      type="button"
                                      className="btn btn-ghost btn-sm"
                                      style={{ border: '1px solid var(--border-hairline)', padding: '2px 7px', fontSize: 12 }}
                                      onClick={() => onNavigate(buildRouteWithContext(`/products/${item.product_id}`, filters))}
                                    >
                                      拆解 →
                                    </button>
                                  )}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  );
                })()}

              {/* D13 Ad Search Terms x Review Pain-Point Cross Diagnostics */}
              {p.is_own && ed?.ads_pain_cross?.available && (
                <div className="card stack-md" data-testid="product-ads-pain-cross">
                  <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                    <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                      <h3 className="section-title">广告搜索词 × 口碑痛点交叉诊断（流量止血）</h3>
                      {ed.ads_pain_cross.is_calibrated && (
                        <span className="badge badge-warning">预览数据</span>
                      )}
                    </div>
                    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                      将高花费低转化搜索词与本品高频差评主题交叉归因，定位“花钱引流却被差评挡单”的漏损点
                    </span>
                  </div>

                  <div className="tuple-strip">
                    <div className="tuple-item">
                      <span className="tuple-label">监测搜索词花费总计</span>
                      <span className="tuple-value">
                        {ed.ads_pain_cross.leak_terms[0]?.currency ?? 'USD'}{' '}
                        {ed.ads_pain_cross.total_spend.toLocaleString('en-US', {
                          minimumFractionDigits: 2,
                          maximumFractionDigits: 2,
                        })}
                      </span>
                    </div>
                    <div className="tuple-item">
                      <span className="tuple-label">广告归因销售额</span>
                      <span className="tuple-value">
                        {ed.ads_pain_cross.leak_terms[0]?.currency ?? 'USD'}{' '}
                        {ed.ads_pain_cross.total_sales.toLocaleString('en-US', {
                          minimumFractionDigits: 2,
                          maximumFractionDigits: 2,
                        })}
                      </span>
                    </div>
                    <div className="tuple-item">
                      <span className="tuple-label">综合 ACoS</span>
                      <span className="tuple-value">
                        {ed.ads_pain_cross.overall_acos_pct != null
                          ? `${ed.ads_pain_cross.overall_acos_pct.toFixed(1)}%`
                          : '—'}
                      </span>
                    </div>
                    <div className="tuple-item">
                      <span className="tuple-label">高花费低转化预警词</span>
                      <span className="tuple-value" style={{ color: 'var(--status-danger)' }}>
                        {ed.ads_pain_cross.leak_terms.length} 个（覆盖 {ed.ads_pain_cross.total_rows} 条词记录）
                      </span>
                    </div>
                  </div>

                  {ed.ads_pain_cross.leak_terms.length > 0 && (
                    <div className="table-wrap">
                      <table className="data-table data-table-compact">
                        <thead>
                          <tr>
                            <th>高花费低转化搜索词</th>
                            <th>点击 / 曝光</th>
                            <th>广告花费</th>
                            <th>CVR / ACoS</th>
                            <th>关联高频差评主题</th>
                            <th>行动</th>
                          </tr>
                        </thead>
                        <tbody>
                          {ed.ads_pain_cross.leak_terms.map((term) => (
                            <tr key={`ad-leak-${term.search_term}`}>
                              <td style={{ fontWeight: 600, fontSize: 'var(--text-xs)' }}>{term.search_term}</td>
                              <td className="mono" style={{ fontSize: 'var(--text-xs)', whiteSpace: 'nowrap' }}>
                                {term.clicks.toLocaleString()} / {term.impressions.toLocaleString()}
                              </td>
                              <td className="mono" style={{ fontWeight: 500, whiteSpace: 'nowrap' }}>
                                {term.currency} {term.cost.toFixed(2)}
                              </td>
                              <td className="mono" style={{ fontSize: 'var(--text-xs)', whiteSpace: 'nowrap' }}>
                                <div>CVR {term.cvr_pct.toFixed(1)}%</div>
                                <div style={{ color: 'var(--status-danger)' }}>
                                  {term.acos_pct != null ? `ACoS ${term.acos_pct.toFixed(1)}%` : '0 成交'}
                                </div>
                              </td>
                              <td style={{ fontSize: 'var(--text-xs)' }}>
                                {term.is_generic_term ? (
                                  <span className="badge badge-neutral">泛品类词（非单一痛点）</span>
                                ) : term.linked_theme_name ? (
                                  <span className="badge badge-danger">
                                    {term.linked_theme_name}（{term.linked_negative_count} 条负面）
                                  </span>
                                ) : (
                                  '—'
                                )}
                              </td>
                              <td style={{ whiteSpace: 'nowrap' }}>
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  style={{ fontSize: 12, padding: '3px 8px' }}
                                  onClick={() => openDrawerForAdLeakTerm(d, term)}
                                >
                                  核验痛点交给专家 →
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {ed.ads_pain_cross.top_converting_terms.length > 0 && (
                    <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', fontWeight: 600 }}>
                        高转化核心词（建议同步放量并强化对应详情页卖点）：
                      </span>
                      {ed.ads_pain_cross.top_converting_terms.slice(0, 5).map((ct) => (
                        <span key={`ad-top-${ct.search_term}`} className="badge badge-success">
                          {ct.search_term}（CVR {ct.cvr_pct.toFixed(1)}% · {ct.currency}{' '}
                          {ct.sales.toLocaleString('en-US', { maximumFractionDigits: 0 })}）
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* TAB 3: 原话明细库 */}
          {p.samples > 0 && activeTab === '原话明细库' && (
            <div className="card stack-md">
              <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                <div>
                  <h3 className="section-title">
                    {p.is_own
                      ? '多语种原话明细库（已匿名脱敏 · 支持逐条改判与派单）'
                      : '竞品多语种原话明细库（已匿名脱敏 · 支持改判与反击洞察）'}
                  </h3>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }} data-testid="detail-quote-hit-count">
                    共命中 {filteredQuotesCount} / {totalQuotesCount} 条原话（第 {currentQuotePage} / {totalQuotePages} 页，每页 20 条，本页展示 {filteredQuotes.length} 条）
                    {(d.unlabeled_count ?? 0) > 0
                      ? `（含 ${d.unlabeled_count} 条待归类）`
                      : p.is_own
                        ? '（全渠道已完整归类）'
                        : '（全部已完整归类）'}
                  </div>
                  {d.languages.length > 0 && (
                    <div
                      style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 3 }}
                      data-testid="detail-tab3-lang-dist"
                    >
                      语种分布：{d.languages.map((l) => `${l.lang_cn} ${l.samples}`).join(' / ')}（共 {langTotal} 条）
                    </div>
                  )}
                </div>
                <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                  <input
                    type="search"
                    className="slice-select"
                    aria-label="按关键词检索原话"
                    placeholder="搜原文/译文关键词…"
                    value={quoteKeyword}
                    onChange={(e) => {
                      setQuoteKeyword(e.target.value);
                      setQuotePage(1);
                    }}
                    style={{ width: 170 }}
                  />
                  <SageSelect
                    ariaLabel="按主题筛选单品原话"
                    value={quoteThemeFilter}
                    options={[
                      { value: '', label: '全部主题' },
                      ...d.themes.map((t) => ({
                        value: t.theme_id,
                        label: `${t.neutral_label || t.name} (${t.samples})`,
                      })),
                      ...((d.unlabeled_count ?? 0) > 0
                        ? [{ value: '__unlabeled__', label: `待归类 (${d.unlabeled_count})` }]
                        : []),
                    ]}
                    onChange={(next) => {
                      setQuoteThemeFilter(next);
                      setQuotePage(1);
                    }}
                  />
                  <SageSelect
                    ariaLabel="按情感筛选单品原话"
                    value={quoteSentFilter}
                    options={[
                      { value: '', label: '全部情感' },
                      { value: 'negative', label: '负面' },
                      { value: 'positive', label: '正面' },
                      { value: 'neutral', label: '中性' },
                    ]}
                    onChange={(next) => {
                      setQuoteSentFilter(next);
                      setQuotePage(1);
                    }}
                  />
                  <SageSelect
                    ariaLabel="按星级筛选单品原话"
                    value={quoteRatingFilter}
                    options={[
                      { value: '', label: '全部星级' },
                      ...['1', '2', '3', '4', '5'].map((r) => ({ value: r, label: `${r} 星` })),
                      ...(p.is_own ? [{ value: 'unrated', label: '无星级（工单 / 退货 / 社媒）' }] : []),
                    ]}
                    onChange={(next) => {
                      setQuoteRatingFilter(next);
                      setQuotePage(1);
                    }}
                  />
                  <SageSelect
                    ariaLabel="按语种筛选单品原话"
                    value={quoteLangFilter}
                    options={[
                      { value: '', label: '全部语种' },
                      ...d.languages.map((l) => ({
                        value: l.lang,
                        label: `${l.lang_cn} (${l.samples})`,
                      })),
                    ]}
                    onChange={(next) => {
                      setQuoteLangFilter(next);
                      setQuotePage(1);
                    }}
                  />
                  <SageSelect
                    ariaLabel="原话排序方式"
                    value={quoteSort}
                    options={[
                      { value: 'date_desc', label: '按最新日期降序' },
                      { value: 'rating_asc', label: '按星级从低到高' },
                    ]}
                    onChange={(next) => {
                      setQuoteSort(next as 'date_desc' | 'rating_asc');
                      setQuotePage(1);
                    }}
                  />
                  {hasQuoteFilters && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      style={{ border: '1px solid var(--border-hairline)' }}
                      onClick={() => {
                        setQuoteThemeFilter('');
                        setQuoteSentFilter('');
                        setQuoteRatingFilter('');
                        setQuoteLangFilter('');
                        setQuoteKeyword('');
                        setQuotePage(1);
                      }}
                    >
                      重置筛选
                    </button>
                  )}
                </div>
              </div>
              {filteredQuotes.length === 0 ? (
                <StateView
                  kind="empty"
                  variant="inline"
                  title="当前筛选条件下暂无原话"
                  message="可放宽关键词、主题、情感、星级或语种筛选条件查看全部脱敏原话。"
                  actionLabel="一键重置筛选"
                  onAction={() => {
                    setQuoteThemeFilter('');
                    setQuoteSentFilter('');
                    setQuoteRatingFilter('');
                    setQuoteLangFilter('');
                    setQuoteKeyword('');
                    setQuotePage(1);
                  }}
                />
              ) : (
                <div className="stack-sm">
                  {totalQuotePages > 1 && (
                    <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }} data-testid="detail-quote-pagination">
                      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                        共 {filteredQuotesCount} 条 · 第 {currentQuotePage} / {totalQuotePages} 页
                      </span>
                      <div className="row" style={{ gap: 6 }}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={currentQuotePage <= 1}
                          onClick={() => setQuotePage((pNum) => Math.max(1, pNum - 1))}
                        >
                          ← 上一页
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={currentQuotePage >= totalQuotePages}
                          onClick={() => setQuotePage((pNum) => Math.min(totalQuotePages, pNum + 1))}
                        >
                          下一页 →
                        </button>
                      </div>
                    </div>
                  )}
                  {filteredQuotes.map((q) => {
                    const matchedTheme = d.themes.find((t) => t.theme_id === q.theme_id);
                    return (
                      <QuoteCard
                        key={q.voice_id}
                        q={q}
                        footer={
                          <>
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
                            {p.is_own && matchedTheme && onSelectFinding && (
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                style={{ fontSize: 12 }}
                                onClick={() =>
                                  openDrawerForProductTheme(
                                    d,
                                    matchedTheme,
                                    q.sentiment === 'positive' && !matchedTheme.is_safety ? 'opportunity' : 'risk'
                                  )
                                }
                              >
                                核验并交给专家 →
                              </button>
                            )}
                          </>
                        }
                      />
                    );
                  })}
                  {totalQuotePages > 1 && (
                    <div className="row-between" style={{ gap: 8, flexWrap: 'wrap', paddingTop: 6 }}>
                      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                        第 {currentQuotePage} / {totalQuotePages} 页（共 {filteredQuotesCount} 条）
                      </span>
                      <div className="row" style={{ gap: 6 }}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={currentQuotePage <= 1}
                          onClick={() => setQuotePage((pNum) => Math.max(1, pNum - 1))}
                        >
                          ← 上一页
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={currentQuotePage >= totalQuotePages}
                          onClick={() => setQuotePage((pNum) => Math.min(totalQuotePages, pNum + 1))}
                        >
                          下一页 →
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* TAB 4: 口碑与履约 */}
          {activeTab === '口碑与履约' && (
            <div className="stack-md">
              <div className="disclaimer-banner" role="note" aria-label="NPS 口径说明">
                <span className="badge badge-info">口径说明</span>
                <div>
                  <strong>含星级评分估算口径：</strong>
                  此处净推荐值（NPS）按统一公式 <strong>5★ 推荐者占比 − (1–3★) 贬损者占比</strong> 估算（4★ 计入中立者），用于观察周度趋势与对比 10 款竞品中位，不替代正式满意度问卷。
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
                <>
                  <div className="kpi-pulse-grid kpi-pulse-grid--compact kpi-pulse-grid--3">
                    <div className="kpi-pulse-tile" style={{ cursor: 'default' }} data-testid="detail-nps-card">
                      <div className="kpi-pulse-head">
                        <span className="kpi-pulse-label" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                          <span>估算净推荐值 (NPS)</span>
                          <MetricHint id="nps_estimate" align="right" />
                        </span>
                        {!(showCiInline || showNpsCiManual) && (
                          <button
                            type="button"
                            className="kpi-inline-link"
                            onClick={() => setShowNpsCiManual(true)}
                          >
                            展开 95% 区间
                          </button>
                        )}
                      </div>
                      <div className="kpi-pulse-value-row">
                        <strong className="kpi-pulse-value mono" style={{ color: 'var(--chart-blue-1)' }}>
                          {fmtNps(d.nps.estimate)}
                        </strong>
                        {npsCmpDetail && !npsCmpDetail.isFlat && (
                          <span
                            className={`metric-cmp-tag ${
                              npsCmpDetail.qualityTone === 'good'
                                ? 'metric-cmp-tag--good'
                                : 'metric-cmp-tag--bad'
                            }`}
                          >
                            {npsCmpDetail.qualityText}
                          </span>
                        )}
                      </div>
                      <span className="kpi-pulse-sub">
                        {showCiInline || showNpsCiManual
                          ? `95% CI ${fmtNps(d.nps.ci[0])} 至 ${fmtNps(d.nps.ci[1])} · 样本 ${d.nps.samples} 条`
                          : d.nps.comp_median_nps !== null && d.nps.comp_median_nps !== undefined
                            ? `竞品中位 ${fmtNps(d.nps.comp_median_nps)}${npsCmpDetail ? ` · ${npsCmpDetail.shortDirectionText}` : ''} · ${d.nps.samples} 条`
                            : `含星级评分样本 ${d.nps.samples} 条`}
                      </span>
                    </div>
                    <div className="kpi-pulse-tile" style={{ cursor: 'default' }}>
                      <span className="kpi-pulse-label">推荐者（5 星）</span>
                      <div className="kpi-pulse-value-row">
                        <strong className="kpi-pulse-value mono">
                          {fmtPct((d.nps.promoters / d.nps.samples) * 100)}
                        </strong>
                      </div>
                      <span className="kpi-pulse-sub">
                        {d.nps.promoters} / {d.nps.samples} 条含星级评价
                      </span>
                    </div>
                    <div className="kpi-pulse-tile" style={{ cursor: 'default' }}>
                      <span className="kpi-pulse-label">贬损者（1–3 星）</span>
                      <div className="kpi-pulse-value-row">
                        <strong className="kpi-pulse-value mono" style={{ color: 'var(--status-danger)' }}>
                          {fmtPct((d.nps.detractors / d.nps.samples) * 100)}
                        </strong>
                      </div>
                      <span className="kpi-pulse-sub">
                        {d.nps.detractors} / {d.nps.samples} 条 · 中立（4★）{d.nps.passives ?? 0} 条
                      </span>
                    </div>
                  </div>

                  {(Boolean(d.nps.weekly_trend?.length) || p.samples > 0) && (
                    <div className="grid-12">
                      {d.nps.weekly_trend && d.nps.weekly_trend.length > 0 && (
                        <div className={`${p.samples > 0 ? 'col-span-6' : 'col-span-12'} cockpit-card`} style={{ padding: '14px 18px' }}>
                          <BeforeAfterEffectChart
                            title="周度星级估算 NPS 趋势"
                            ownLabel={p.is_own ? '本品估算 NPS' : '竞品估算 NPS'}
                            controlLabel=""
                            unit=""
                            showControl={false}
                            series={d.nps.weekly_trend.map((pt) => ({
                              label: pt.label,
                              treatment: pt.nps,
                              control: null,
                              ownSamples: pt.samples,
                            }))}
                          />
                        </div>
                      )}
                      {p.samples > 0 && (
                        <div className={`${d.nps.weekly_trend?.length ? 'col-span-6' : 'col-span-12'} cockpit-card`} style={{ padding: '14px 18px' }}>
                          <HorizontalBarChart
                            compact
                            title="星级分布"
                            footnote="点击任意星级条可直接跳转「原话明细库」查看对应原话。"
                            data={['5', '4', '3', '2', '1'].map((k) => ({
                              label: `${k} 星`,
                              value: d.rating_distribution[k] ?? 0,
                              displayValue: `${d.rating_distribution[k] ?? 0} 条`,
                              highlight: k === '5',
                            }))}
                            onRowClick={(item) => {
                              const star = item.label.replace(/\D/g, '');
                              if (!star) return;
                              setQuoteRatingFilter(star);
                              setQuoteThemeFilter('');
                              setQuoteSentFilter('');
                              setActiveTab('原话明细库');
                            }}
                          />
                        </div>
                      )}
                    </div>
                  )}

                  {p.is_own && ed?.survey_nps && (
                    <div className="card stack-sm" data-testid="product-survey-nps">
                      <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                          <h3 className="section-title">问卷锚点校准 NPS（修正星级偏差）</h3>
                          {ed.survey_nps.is_calibrated && (
                            <span className="badge badge-warning">预览数据</span>
                          )}
                        </div>
                        <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                          与《月度 NPS 与竞品对标报告》同口径
                        </span>
                      </div>
                      <div className="tuple-strip">
                        <div className="tuple-item">
                          <span className="tuple-label">锚点校准综合 NPS</span>
                          <span className="tuple-value" style={{ color: 'var(--chart-blue-1)' }}>
                            {fmtNps(ed.survey_nps.calibrated_nps_score)}
                          </span>
                        </div>
                        <div className="tuple-item">
                          <span className="tuple-label">校准 95% 置信区间</span>
                          <span className="tuple-value">
                            {fmtNps(ed.survey_nps.calibrated_ci[0])} 至 {fmtNps(ed.survey_nps.calibrated_ci[1])}
                          </span>
                        </div>
                        <div className="tuple-item">
                          <span className="tuple-label">售后问卷直出 NPS</span>
                          <span className="tuple-value">
                            {fmtNps(ed.survey_nps.survey_nps_score)}（{ed.survey_nps.samples} 份问卷）
                          </span>
                        </div>
                        <div className="tuple-item">
                          <span className="tuple-label">问卷人群拆解</span>
                          <span className="tuple-value">
                            推荐 {ed.survey_nps.promoters} · 中立 {ed.survey_nps.passives} · 贬损{' '}
                            {ed.survey_nps.detractors}
                          </span>
                        </div>
                      </div>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                        {ed.survey_nps.formula_note ||
                          `口径说明：上方估算 NPS（${fmtNps(d.nps.estimate)}）基于含星级评价；此处融合售后满意度问卷直出分，按双源样本量透明加权。`}
                      </div>
                    </div>
                  )}
                </>
              )}

              {/* Multi-Country Localization Comparison (100% Empirical Real Reviews) */}
              {(ed?.country_comparison?.length ?? 0) >= 2 && (
                <div className="card stack-sm" data-testid="product-country-comparison">
                  <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                    <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                      <h3 className="section-title">
                        多站点本土化口碑对比（{ed?.country_comparison.length} 个主要站点）
                      </h3>
                      <span className="badge badge-info">100% 真实多语评论</span>
                    </div>
                    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                      样本 ≥ 5 条的站点按评论量排序；点击「只看该站」联动全局切片
                    </span>
                  </div>
                  <div className="table-wrap">
                    <table className="data-table data-table-compact">
                      <thead>
                        <tr>
                          <th>站点</th>
                          <th>评论样本</th>
                          <th>平均星级</th>
                          <th>低星差评占比（1–2★）</th>
                          <th>首要正向卖点</th>
                          <th>首要痛点主题</th>
                          <th>操作</th>
                        </tr>
                      </thead>
                      <tbody>
                        {ed?.country_comparison.map((row) => (
                          <tr key={`cc-${row.country_code}`}>
                            <td>
                              <span className="badge badge-neutral">{row.country_code} 站</span>
                            </td>
                            <td className="mono">{row.samples} 条</td>
                            <td className="mono" style={{ fontWeight: 500 }}>
                              {fmtRating(row.avg_rating)}
                            </td>
                            <td className="mono">
                              {row.small_sample || row.negative_rate_pct === null ? (
                                <span style={{ color: 'var(--ink-muted)', fontSize: 'var(--text-xs)' }}>
                                  {row.sample_note_cn || '样本不足（仅显示条数）'}
                                </span>
                              ) : (
                                <span
                                  style={{
                                    color:
                                      row.negative_rate_pct >= 20
                                        ? 'var(--status-danger)'
                                        : row.negative_rate_pct >= 12
                                          ? 'var(--status-warning)'
                                          : 'var(--ink-primary)',
                                    fontWeight: 600,
                                  }}
                                >
                                  {row.negative_rate_pct.toFixed(1)}%
                                </span>
                              )}
                            </td>
                            <td style={{ fontSize: 'var(--text-xs)' }}>
                              {row.top_positive_theme
                                ? `${row.top_positive_theme}（${row.top_positive_count} 条）`
                                : '—'}
                            </td>
                            <td style={{ fontSize: 'var(--text-xs)' }}>
                              {row.top_negative_theme
                                ? `${row.top_negative_theme}（${row.top_negative_count} 条）`
                                : '—'}
                            </td>
                            <td style={{ whiteSpace: 'nowrap' }}>
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                style={{ border: '1px solid var(--border-hairline)', fontSize: 12, padding: '3px 8px' }}
                                onClick={() => setFilters({ ...filters, country: row.country_code })}
                              >
                                只看 {row.country_code} 站
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              <div className="card stack-md">
                <h3 className="section-title">站点与物流履约通道</h3>
                {p.is_own ? (
                  ed?.batch_anomalies?.available || ed?.logistics_matrix?.available ? (
                    <div className="stack-md">
                      {ed?.batch_anomalies?.available && (
                        <div className="stack-sm" data-testid="product-batch-anomalies">
                          <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                            <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                              <strong style={{ fontSize: 'var(--text-sm)' }}>
                                生产批次质量异常追踪（相对风险 RR）
                              </strong>
                              {ed.batch_anomalies.flagged_count > 0 ? (
                                <span className="badge badge-danger">
                                  {ed.batch_anomalies.flagged_count} 个批次重点排查
                                </span>
                              ) : (
                                <span className="badge badge-success">各批次波动平稳</span>
                              )}
                              {ed.batch_anomalies.is_calibrated && (
                                <span className="badge badge-warning">预览数据</span>
                              )}
                            </div>
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => {
                                const topBatch = ed.batch_anomalies.batches[0];
                                openDrawerForExtendedTopic(d, {
                                  idSuffix: `batch:${topBatch?.batch_id ?? 'all'}`,
                                  title: topBatch
                                    ? `生产批次异常排查：${topBatch.batch_id}（RR ${topBatch.relative_risk_rr.toFixed(2)}）`
                                    : '生产批次质量异常排查',
                                  layer: 'urgent',
                                  priority: 'P1',
                                  category: '批次质量归因',
                                  summary: topBatch
                                    ? `生产批次 ${topBatch.batch_id}（${topBatch.factory_name || '主产线'}，${topBatch.production_date}）观测不良率 ${topBatch.defect_rate_pct.toFixed(1)}%（${topBatch.defect_count}/${topBatch.observed_total}），相对风险 RR = ${topBatch.relative_risk_rr.toFixed(2)}，建议交给品控与供应链排查该批次来料与装配。`
                                    : '存在生产批次不良率偏高，建议核验并交品控排查。',
                                  rateLabel: '批次观测不良率',
                                  rateText: `${(topBatch?.defect_rate_pct ?? 0).toFixed(1)}%`,
                                  ratePct: topBatch?.defect_rate_pct ?? 0,
                                  numerator: topBatch?.defect_count ?? 0,
                                  denominator: topBatch?.observed_total ?? 1,
                                  deltaText: `相对风险 RR = ${(topBatch?.relative_risk_rr ?? 1).toFixed(2)}`,
                                  baselineText: `共监测 ${ed.batch_anomalies.batches.length} 个生产批次`,
                                  handoffTarget: formatSageExpertDisplay('质守'),
                                  quoteFilterDomain: 'return',
                                });
                              }}
                            >
                              核验批次并交给质守 →
                            </button>
                          </div>
                          <div className="table-wrap">
                            <table className="data-table data-table-compact">
                              <thead>
                                <tr>
                                  <th>生产批次号</th>
                                  <th>生产日期 / 工厂</th>
                                  <th>出货量</th>
                                  <th>观测不良 / 样本</th>
                                  <th>相对风险 RR</th>
                                  <th>状态</th>
                                </tr>
                              </thead>
                              <tbody>
                                {ed.batch_anomalies.batches.map((b) => (
                                  <tr key={b.batch_id}>
                                    <td className="mono" style={{ fontWeight: 500 }}>
                                      {b.batch_id}
                                    </td>
                                    <td style={{ fontSize: 'var(--text-xs)' }}>
                                      {b.production_date || '—'}
                                      {b.factory_name ? ` · ${b.factory_name}` : ''}
                                    </td>
                                    <td className="mono">{b.quantity.toLocaleString()}</td>
                                    <td className="mono">
                                      {b.defect_rate_pct.toFixed(1)}%（{b.defect_count}/{b.observed_total}）
                                    </td>
                                    <td
                                      className="mono"
                                      style={{
                                        fontWeight: 500,
                                        color: b.flagged ? 'var(--status-danger)' : 'var(--ink-primary)',
                                      }}
                                    >
                                      {b.relative_risk_rr.toFixed(2)}x
                                      {b.p_value != null && (
                                        <div style={{ fontSize: 'var(--text-xs)', fontWeight: 400, color: 'var(--ink-muted)' }}>
                                          p = {b.p_value < 0.001 ? '< 0.001' : b.p_value.toFixed(3)}
                                        </div>
                                      )}
                                    </td>
                                    <td>
                                      <span className={`badge ${b.flagged ? 'badge-danger' : 'badge-success'}`}>
                                        {b.status_cn}
                                      </span>
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )}

                      {ed?.logistics_matrix?.available && (
                        <div className="stack-sm" data-testid="product-logistics-matrix">
                          <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                            <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                              <strong style={{ fontSize: 'var(--text-sm)' }}>站点与承运商物流异常矩阵</strong>
                              <span className="badge badge-info">
                                异常 {ed.logistics_matrix.defect_records ?? ed.logistics_matrix.rows.length} /{' '}
                                {ed.logistics_matrix.total_records} 条履约记录
                              </span>
                              {ed.logistics_matrix.is_calibrated && (
                                <span className="badge badge-warning">预览数据</span>
                              )}
                            </div>
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => {
                                const topRow = ed.logistics_matrix.rows[0];
                                openDrawerForExtendedTopic(d, {
                                  idSuffix: `logistics:${topRow?.country_code ?? 'all'}:${topRow?.carrier ?? 'all'}`,
                                  title: topRow
                                    ? `物流履约异常：${topRow.country_code} · ${topRow.carrier}（${topRow.issue_category}）`
                                    : '物流与包装破损专项优化',
                                  layer: 'urgent',
                                  priority: 'P1',
                                  category: '物流与包装破损',
                                  summary: topRow
                                    ? `${topRow.country_code} 站承运商 ${topRow.carrier} 在「${topRow.issue_category}」上出现 ${topRow.count} 条履约异常（占全部履约异常 ${topRow.share_pct.toFixed(1)}%），建议加固外箱缓冲或切换尾程路线。`
                                    : '存在物流与包装破损异常，建议专项优化包装与承运商策略。',
                                  rateLabel: '异常占比',
                                  rateText: `${(topRow?.share_pct ?? 0).toFixed(1)}%`,
                                  ratePct: topRow?.share_pct ?? 0,
                                  numerator: topRow?.count ?? 0,
                                  denominator: ed.logistics_matrix.defect_records ?? ed.logistics_matrix.total_records,
                                  deltaText: `共 ${ed.logistics_matrix.defect_records ?? 0} 条异常`,
                                  baselineText: `覆盖 ${ed.logistics_matrix.total_records} 条履约记录`,
                                  handoffTarget: formatSageExpertDisplay('行舟'),
                                  quoteFilterDomain: 'fulfillment',
                                });
                              }}
                            >
                              核验物流并交给专家 →
                            </button>
                          </div>
                          <div className="table-wrap">
                            <table className="data-table data-table-compact">
                              <thead>
                                <tr>
                                  <th>站点</th>
                                  <th>承运商</th>
                                  <th>异常类型</th>
                                  <th>条数（占异常）</th>
                                  <th>最新日期</th>
                                  <th>代表记录摘要</th>
                                </tr>
                              </thead>
                              <tbody>
                                {ed.logistics_matrix.rows.map((r, idx) => (
                                  <tr key={`logi-${r.country_code}-${r.carrier}-${idx}`}>
                                    <td>
                                      <span className="badge badge-neutral">{r.country_code}</span>
                                    </td>
                                    <td style={{ fontWeight: 600, fontSize: 'var(--text-xs)' }}>{r.carrier}</td>
                                    <td style={{ fontSize: 'var(--text-xs)' }}>{r.issue_category}</td>
                                    <td className="mono" style={{ whiteSpace: 'nowrap' }}>
                                      {r.count} 条（{r.share_pct.toFixed(1)}%）
                                    </td>
                                    <td className="mono" style={{ fontSize: 'var(--text-xs)', whiteSpace: 'nowrap' }}>
                                      {r.latest_date}
                                    </td>
                                    <td style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                                      {r.sample_quote}
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )}
                    </div>
                  ) : (
                    <StateView
                      kind="not_connected"
                      title="未接入仓储履约与承运商物流追踪数据"
                      message={`当前已接入退货原因 ${p.return_count ?? 0} 条，尚未接入仓储履约时效、承运商轨迹与生产批次表；接入后按站点与承运商自动计算破损、漏发与批次相对风险 RR（未接入时不显示 0）。`}
                      actionLabel="去连接数据源 →"
                      onAction={() => onNavigate('/connectors?focus=logistics')}
                      secondaryLabel="查看示例效果"
                      onSecondary={() => setSamplePreviewKey('logistics')}
                    />
                  )
                ) : (
                  <StateView
                    kind="not_connected"
                    title="竞品仅监测公开评论"
                    message="竞品数据仅来源于公开评价渠道，不含竞品内部订单、退货原因及物流履约明细。"
                  />
                )}
              </div>
            </div>
          )}
          {/* TAB 5: 用户心智三维图谱 */}
          {p.samples > 0 && activeTab === '用户心智' && (
            <BuyerMindsetPanel
              detail={d}
              findings={liveFindings}
              onHandoffToProductExpert={(themeId, expectationTitle, themeName) => {
                const matched =
                  liveFindings.find((f) => f.themeId === themeId && f.layer === 'urgent') ??
                  liveFindings.find((f) => f.themeId === themeId) ??
                  liveFindings[0];
                if (!matched || !onSelectFinding) return;
                onSelectFinding(
                  {
                    ...matched,
                    handoffTarget: formatSageExpertDisplay('砺器'),
                    title: matched.title || expectationTitle || themeName,
                  },
                  'summary'
                );
              }}
              onOpenListingDraft={() => {
                const opp =
                  liveFindings.find((f) => f.layer === 'opportunity' && f.themeId === 'THM-VP-01') ??
                  liveFindings.find((f) => f.layer === 'opportunity') ??
                  liveFindings[0];
                if (!opp || !onSelectFinding) return;
                onSelectFinding(
                  {
                    ...opp,
                    handoffTarget: formatSageExpertDisplay('立言', true),
                  },
                  'listing_draft'
                );
              }}
            />
          )}
        </div>
        <SamplePreviewModal
          previewKey={samplePreviewKey}
          onClose={() => setSamplePreviewKey(null)}
          onGoConnect={() => onNavigate('/connectors?focus=logistics')}
        />
      </div>
    );
  }

  // ==================== PRODUCTS LIST & 1+10 MATRIX VIEW (Module 2) ====================
  if (view.state !== 'ready') {
    return (
      <div className="stack-md">
        <div className="page-header-compact">
          <div>
            <h1 className="page-title">商品</h1>
          </div>
          <WorkspaceFilterTools
            activeRole={activeRole}
            rbacIdentity={rbacIdentity}
            onRoleChange={(next) => onRoleChange?.(next)}
            filters={filters}
            onFiltersChange={setFilters}
            vineExcludedCount={0}
          />
        </div>
        {view.state === 'loading' ? (
          <StateView kind="loading" skeletonRows={8} loadingLabel="正在读取商品数据…" />
        ) : (
          <FailureState kind={view.kind} what="商品数据" onRetry={loadView} />
        )}
      </div>
    );
  }
  const v = view.data;
  const ownProductsList = v.own_products ?? [];
  const competitorProductsList = v.competitor_products ?? [];
  const matrixDimensions = v.matrix?.dimensions ?? [];
  const matrixRows = v.matrix?.rows ?? [];
  const allProductsRaw: ProductSummary[] = [...ownProductsList, ...competitorProductsList];
  const totalSamplesInSlice = allProductsRaw.reduce((acc, item) => acc + (item.samples || 0), 0);

  // Neutral deterministic comparator matching backend health_rank / rating_rank (no is_own bias)
  const compareByNeutralTieBreak = (a: ProductSummary, b: ProductSummary, primaryKey: RankSortKey, dir: 'desc' | 'asc'): number => {
    const getVal = (item: ProductSummary, key: RankSortKey): number => {
      if (key === 'health_score') return item.health_score ?? -999;
      if (key === 'avg_rating') return item.avg_rating ?? -999;
      if (key === 'samples') return item.public_review_countable_samples ?? item.countable_samples ?? item.samples ?? 0;
      return item.nps_estimate ?? -999;
    };
    const primaryDiff = getVal(a, primaryKey) - getVal(b, primaryKey);
    if (primaryDiff !== 0) return dir === 'desc' ? -primaryDiff : primaryDiff;
    const ra = a.avg_rating ?? -999;
    const rb = b.avg_rating ?? -999;
    if (rb !== ra) return rb - ra;
    const na = a.nps_estimate ?? -999;
    const nb = b.nps_estimate ?? -999;
    if (nb !== na) return nb - na;
    const sa = a.rated_samples ?? a.samples ?? 0;
    const sb = b.rated_samples ?? b.samples ?? 0;
    if (sb !== sa) return sb - sa;
    return a.title.toLowerCase().localeCompare(b.title.toLowerCase());
  };

  // Compute canonical health rank descending map (matches backend health_rank)
  const healthOrderIds = [...allProductsRaw]
    .sort((a, b) => compareByNeutralTieBreak(a, b, 'health_score', 'desc'))
    .map((x) => x.product_id);
  const rankMap = new Map<string, number>();
  healthOrderIds.forEach((pid, idx) => rankMap.set(pid, idx + 1));

  // Interactive table sort (defaults to health_score DESC with neutral tie-breaker)
  const sortedProducts = [...allProductsRaw].sort((a, b) =>
    compareByNeutralTieBreak(a, b, rankSort.key, rankSort.dir)
  );

  const toggleRankSort = (key: RankSortKey) => {
    setRankSort((prev) =>
      prev.key === key ? { key, dir: prev.dir === 'desc' ? 'asc' : 'desc' } : { key, dir: 'desc' }
    );
  };

  const ownProd =
    ownProductsList.find((op) => op.product_id === selectedMatrixOwnId) ?? ownProductsList[0] ?? null;
  const ownMatrixRow = ownProd ? matrixRows.find((r) => r.product_id === ownProd.product_id) : undefined;
  const compMatrixRows = matrixRows.filter((r) => !r.is_own);

  // Derive selected own product's metrics per dimension (public-review apples-to-apples primary, all-channel reference secondary)
  const dimMetricsForOwn = (dim: MatrixDimension) => {
    const isPrimaryOwn = !ownProd || ownProd.product_id === ownProductsList[0]?.product_id;
    const cell = ownMatrixRow?.cells?.[dim.theme_id];
    const allTotal = isPrimaryOwn
      ? dim.own_total_labels ?? ownMatrixRow?.samples ?? ownProd?.countable_samples ?? ownProd?.samples ?? 0
      : ownMatrixRow?.samples ?? ownProd?.countable_samples ?? ownProd?.samples ?? 0;
    const allNegCount = isPrimaryOwn ? dim.own_neg_count ?? 0 : cell?.negative_count ?? 0;
    const allPosCount = isPrimaryOwn ? dim.own_pos_count ?? 0 : cell?.positive_count ?? 0;
    const allSamples = isPrimaryOwn ? dim.own_samples ?? 0 : cell?.samples ?? 0;
    const allNegRate =
      allTotal > 0 ? (allNegCount / allTotal) * 100 : isPrimaryOwn ? dim.own_neg_rate_pct ?? 0 : 0;
    const allPosRate =
      allTotal > 0 ? (allPosCount / allTotal) * 100 : isPrimaryOwn ? dim.own_pos_rate_pct ?? 0 : 0;

    // Public-review apples-to-apples figures (unrounded ratios prevent 2.44755% -> 2.45 -> 2.5% double-rounding)
    const pubTotal = isPrimaryOwn
      ? dim.own_public_total ?? cell?.public_total_countable
      : cell?.public_total_countable;
    const hasPubSplit = typeof pubTotal === 'number' && pubTotal > 0;
    const pubNegCount = isPrimaryOwn
      ? dim.own_public_neg_count ?? cell?.public_neg_count ?? allNegCount
      : cell?.public_neg_count ?? allNegCount;
    const pubPosCount = isPrimaryOwn
      ? dim.own_public_pos_count ?? cell?.public_pos_count ?? allPosCount
      : cell?.public_pos_count ?? allPosCount;
    const ownTotal = hasPubSplit ? pubTotal : allTotal;
    const ownNegCount = hasPubSplit ? pubNegCount : allNegCount;
    const ownPosCount = hasPubSplit ? pubPosCount : allPosCount;
    const ownSamples = allSamples;
    const ownNegRate = hasPubSplit ? (pubNegCount / Math.max(1, pubTotal)) * 100 : allNegRate;
    const ownPosRate = hasPubSplit ? (pubPosCount / Math.max(1, pubTotal)) * 100 : allPosRate;
    const deltaNeg =
      dim.comp_median_neg_rate_pct !== undefined
        ? Number((Number(ownNegRate.toFixed(1)) - Number(dim.comp_median_neg_rate_pct.toFixed(1))).toFixed(1))
        : dim.delta_vs_comp_neg_pp;
    const deltaPos =
      dim.comp_median_pos_rate_pct !== undefined
        ? Number((Number(ownPosRate.toFixed(1)) - Number(dim.comp_median_pos_rate_pct.toFixed(1))).toFixed(1))
        : dim.delta_vs_comp_pos_pp;
    return {
      ownTotal,
      ownNegCount,
      ownPosCount,
      ownSamples,
      ownNegRate,
      ownPosRate,
      deltaNeg,
      deltaPos,
      cell,
      hasAllChannelDiff: hasPubSplit && allTotal !== pubTotal,
      allTotal,
      allNegCount,
      allPosCount,
      allNegRate,
      allPosRate,
    };
  };

  // Sort dimensions per active quick sort mode (P0 always #1 in safety_first; secondary sort strictly matches matrixMode)
  const sortedDimensions = [...matrixDimensions].sort((a, b) => {
    const ma = dimMetricsForOwn(a);
    const mb = dimMetricsForOwn(b);
    if (matrixSort === 'safety_first') {
      if (a.is_safety && !b.is_safety) return -1;
      if (!a.is_safety && b.is_safety) return 1;
      if (matrixMode === 'negative') {
        if (mb.ownNegRate !== ma.ownNegRate) return mb.ownNegRate - ma.ownNegRate;
        if (mb.ownNegCount !== ma.ownNegCount) return mb.ownNegCount - ma.ownNegCount;
      } else if (matrixMode === 'positive') {
        if (mb.ownPosRate !== ma.ownPosRate) return mb.ownPosRate - ma.ownPosRate;
        if (mb.ownPosCount !== ma.ownPosCount) return mb.ownPosCount - ma.ownPosCount;
      }
      return (b.total_mentions ?? 0) - (a.total_mentions ?? 0);
    }
    if (matrixSort === 'lead_max') {
      if (a.is_safety && !b.is_safety) return -1;
      if (!a.is_safety && b.is_safety) return 1;
      const da = matrixMode === 'positive' ? -(ma.deltaPos ?? -999) : ma.deltaNeg ?? 999;
      const db = matrixMode === 'positive' ? -(mb.deltaPos ?? -999) : mb.deltaNeg ?? 999;
      return da - db;
    }
    if (matrixSort === 'lag_max') {
      if (a.is_safety && !b.is_safety) return -1;
      if (!a.is_safety && b.is_safety) return 1;
      const da = matrixMode === 'positive' ? -(ma.deltaPos ?? 999) : ma.deltaNeg ?? -999;
      const db = matrixMode === 'positive' ? -(mb.deltaPos ?? 999) : mb.deltaNeg ?? -999;
      return db - da;
    }
    return 0;
  });

  const primaryDimensions = sortedDimensions.filter((d) => {
    if (d.is_safety) return true;
    if (d.has_competitor_data === false) return false;
    // In weakness mode, hide dimensions where both own & competitor median negative rate are 0
    const m = dimMetricsForOwn(d);
    if (matrixMode === 'negative' && m.ownNegCount === 0 && (d.comp_median_neg_rate_pct ?? 0) === 0) {
      return false;
    }
    return true;
  });
  const hiddenNoCompDimensions = sortedDimensions.filter((d) => !d.is_safety && d.has_competitor_data === false);
  const fullMatrixDimensions = showNoCompDims ? sortedDimensions : primaryDimensions;
  const matrixPageSize = 10;
  const totalMatrixPages = Math.max(1, Math.ceil(fullMatrixDimensions.length / matrixPageSize));
  const currentMatrixPage = Math.min(matrixPage, totalMatrixPages);
  const displayedDimensions = fullMatrixDimensions.slice(
    (currentMatrixPage - 1) * matrixPageSize,
    currentMatrixPage * matrixPageSize
  );

  const dimDisplayName = (dim: MatrixDimension) =>
    matrixMode === 'positive'
      ? dim.positive_label || dim.name
      : matrixMode === 'mention'
        ? dim.neutral_label || dim.name
        : dim.name;

  const sortIndicator = (key: RankSortKey) => (rankSort.key === key ? (rankSort.dir === 'desc' ? ' ↓' : ' ↑') : '');
  const activeCompCount = compMatrixRows.length || competitorProductsList.length;
  const ownCodeMatch = (ownProd?.title || ownProd?.sku || '').match(/\b([A-Z]{2,3}\d{2,4})\b/);
  const ownShortCode = ownCodeMatch?.[1] || '主力本品';
  const ownBrandWord = (ownProd?.title || '').trim().split(/\s+/)[0] || '';
  const ownBrandSku =
    ownBrandWord && ownCodeMatch?.[1] ? `${ownBrandWord} ${ownCodeMatch[1]}` : ownShortCode;
  const ownRankNum = ownProd?.health_rank ?? rankMap.get(ownProd?.product_id ?? '') ?? 7;

  // Build 1+10 Competitor Positioning Scatter coordinates (X=NPS, Y=Rating, bubble=samples)
  const scatterAllItems = [...ownProductsList, ...competitorProductsList].filter(
    (p) =>
      p.avg_rating !== null &&
      Number.isFinite(p.avg_rating) &&
      p.nps_estimate !== null &&
      Number.isFinite(p.nps_estimate)
  );
  const coreScatterCandidates = scatterAllItems.filter(
    (p) => (p.nps_estimate as number) >= 35 && (p.avg_rating as number) >= 3.9
  );
  const hasZoomableCluster =
    scatterAllItems.length >= 6 &&
    coreScatterCandidates.length >= 4 &&
    coreScatterCandidates.length < scatterAllItems.length;
  const activeZoomCore = scatterZoomCore && hasZoomableCluster;
  const scatterItems = activeZoomCore ? coreScatterCandidates : scatterAllItems;

  const scatterW = 560;
  const scatterH = 172;
  const sPadL = 44;
  const sPadR = 24;
  const sPadT = 20;
  const sPadB = 32;
  const npsValues = scatterItems.map((p) => p.nps_estimate as number);
  const ratValues = scatterItems.map((p) => p.avg_rating as number);
  const minNps = npsValues.length
    ? Math.floor((Math.min(...npsValues) - (activeZoomCore ? 3 : 4)) / 5) * 5
    : 0;
  const maxNps = npsValues.length
    ? Math.ceil((Math.max(...npsValues) + (activeZoomCore ? 4 : 5)) / 5) * 5
    : 80;
  const minRat = ratValues.length
    ? Math.max(1, Math.floor((Math.min(...ratValues) - (activeZoomCore ? 0.08 : 0.1)) * 10) / 10)
    : 3.4;
  const maxRat = ratValues.length
    ? Math.min(5, Math.ceil((Math.max(...ratValues) + (activeZoomCore ? 0.08 : 0.1)) * 10) / 10)
    : 4.8;
  const maxSamp = Math.max(
    ...scatterAllItems.map((p) => p.public_review_countable_samples ?? p.countable_samples ?? p.samples ?? 100),
    100
  );
  const mapSX = (nps: number) => {
    const val = sPadL + ((nps - minNps) / Math.max(maxNps - minNps, 1)) * (scatterW - sPadL - sPadR);
    return Number.isFinite(val) ? val : sPadL;
  };
  const mapSY = (rat: number) => {
    const val = sPadT + (1 - (rat - minRat) / Math.max(maxRat - minRat, 0.2)) * (scatterH - sPadT - sPadB);
    return Number.isFinite(val) ? val : sPadT;
  };
  const mapSR = (s: number) => {
    const val = 4.5 + Math.sqrt(Math.max(0, s) / Math.max(maxSamp, 1)) * 5.5;
    return Number.isFinite(val) ? val : 5;
  };
  const yTicksRat = [minRat, Number(((minRat + maxRat) / 2).toFixed(1)), maxRat];
  const xTicksNps = [minNps, Math.round((minNps + maxNps) / 2), maxNps];
  const compScatterItems = scatterAllItems.filter((p) => !p.is_own);
  const medianOf = (arr: number[]) => {
    if (!arr.length) return 0;
    const s = [...arr].sort((a, b) => a - b);
    const m = Math.floor(s.length / 2);
    return s.length % 2 === 0 ? (s[m - 1] + s[m]) / 2 : s[m];
  };
  const compMedNps = medianOf(compScatterItems.map((p) => p.nps_estimate as number));
  const compMedRat = medianOf(compScatterItems.map((p) => p.avg_rating as number));
  const crossX = mapSX(compMedNps);
  const crossY = mapSY(compMedRat);
  const topCompItem = [...compScatterItems].sort(
    (a, b) => (b.health_score ?? -1) - (a.health_score ?? -1) || (b.avg_rating ?? -1) - (a.avg_rating ?? -1)
  )[0];
  const topCompLabel = topCompItem
    ? `#1 ${(topCompItem.title || '').trim().split(/\s+/)[0] || '标杆竞品'}`
    : '';

  // Deterministic collision-avoidance layout so middle cluster bubbles never overlap
  interface ScatterNode {
    product: ProductSummary;
    trueX: number;
    trueY: number;
    x: number;
    y: number;
    r: number;
    displaced: boolean;
  }
  const scatterNodes: ScatterNode[] = scatterItems
    .slice()
    .sort((a, b) => (a.is_own === b.is_own ? a.product_id.localeCompare(b.product_id) : a.is_own ? 1 : -1))
    .map((p) => {
      const tx = mapSX(p.nps_estimate as number);
      const ty = mapSY(p.avg_rating as number);
      return {
        product: p,
        trueX: tx,
        trueY: ty,
        x: tx,
        y: ty,
        r: mapSR(p.public_review_countable_samples ?? p.countable_samples ?? p.samples ?? 100),
        displaced: false,
      };
    });
  for (let iter = 0; iter < 50; iter += 1) {
    for (let i = 0; i < scatterNodes.length; i += 1) {
      for (let j = i + 1; j < scatterNodes.length; j += 1) {
        const a = scatterNodes[i];
        const b = scatterNodes[j];
        let dx = b.x - a.x;
        let dy = b.y - a.y;
        let dist = Math.hypot(dx, dy);
        const minDist = a.r + b.r + 4.5;
        if (dist < minDist) {
          if (dist < 0.01) {
            const angle = ((i + 1) * 2.39996 + j * 1.1) % (Math.PI * 2);
            dx = Math.cos(angle);
            dy = Math.sin(angle);
            dist = 1;
          }
          const push = minDist - dist;
          const ux = dx / dist;
          const uy = dy / dist;
          if (a.product.is_own && !b.product.is_own) {
            b.x += ux * push;
            b.y += uy * push;
          } else if (b.product.is_own && !a.product.is_own) {
            a.x -= ux * push;
            a.y -= uy * push;
          } else {
            a.x -= ux * push * 0.5;
            a.y -= uy * push * 0.5;
            b.x += ux * push * 0.5;
            b.y += uy * push * 0.5;
          }
        }
      }
    }
    for (const node of scatterNodes) {
      if (node.product.is_own) {
        node.x = node.trueX;
        node.y = node.trueY;
      } else {
        // Gentle spring toward exact true coordinate
        node.x += (node.trueX - node.x) * 0.04;
        node.y += (node.trueY - node.y) * 0.04;
        node.x = Math.max(sPadL + node.r + 2, Math.min(scatterW - sPadR - node.r - 2, node.x));
        node.y = Math.max(sPadT + node.r + 2, Math.min(scatterH - sPadB - node.r - 2, node.y));
      }
    }
  }
  for (const node of scatterNodes) {
    node.displaced = Math.hypot(node.x - node.trueX, node.y - node.trueY) > 2.5;
  }
  const scatterNodeById = new Map<string, ScatterNode>(scatterNodes.map((n) => [n.product.product_id, n]));

  const isZeroHitEmpty = totalSamplesInSlice === 0 && hasActiveContextFilters(filters);

  const defaultCompareCompetitor = topCompItem ?? competitorProductsList[0] ?? null;
  const activeCompareCompetitor =
    (compareCompId ? competitorProductsList.find((c) => c.product_id === compareCompId) : null) ??
    defaultCompareCompetitor;

  return (
    <div className="os-subpage-shell">
      {isSliceRefreshing && <div className="os-refresh-bar" data-testid="slice-refresh-bar" aria-hidden="true" />}
      {/* Executive Verdict Header */}
      <div className="os-verdict-spine os-verdict-spine--compact" data-testid="page-header-compact">
        <div className="os-verdict-main">
          <h1 className="os-verdict-title">
            <span>
              {isZeroHitEmpty
                ? `当前筛选条件下暂无 ${ownBrandSku} 商品评价记录，可调整时间或筛选范围`
                : `${ownBrandSku} 排名 ${ownRankNum}/${sortedProducts.length || 11}${
                    ownProd && ownProd.safety_alerts > 0
                      ? `，清零 ${ownProd.safety_alerts} 项 P0 可突破 69 分封顶`
                      : '，公开评论同口径健康沙盘'
                  }`}
            </span>
            <InfoPopover label="查看健康排行与竞品对比口径" title="健康分与 1+10 对标口径">
              <div>
                {ownProd?.health_weight_note_cn ||
                  (ownProd?.health_has_return_data
                    ? '健康分满分 100（基础口碑 45% + 负面控制 35% + 安全扣分 12% + 退货控制 8%，有 P0 封顶 ≤ 69）。'
                    : '健康分满分 100（未接退货时 8% 按比例回补：基础口碑 49.5% + 负面控制 38.5% + 安全扣分 12%，有 P0 封顶 ≤ 69）。')}
              </div>
              <div style={{ marginTop: 6 }}>
                排行与 1+10 竞品矩阵均采用公开评论同口径对标有效竞品中位数；P0 安全维度始终置顶。
              </div>
            </InfoPopover>
          </h1>
          <div className="os-telemetry-strip">
            <span>本品 {ownProductsList.length} 款</span>
            <span className="os-telemetry-sep">·</span>
            <span>竞品 {competitorProductsList.length} 款</span>
            <span className="os-telemetry-sep">·</span>
            <span>{isZeroHitEmpty ? '当前命中 0 条评价' : '公开评论同口径对比'}</span>
          </div>
        </div>
        {onRoleChange && (
          <WorkspaceFilterTools
            activeRole={activeRole}
            rbacIdentity={rbacIdentity}
            onRoleChange={onRoleChange}
            filters={filters}
            onFiltersChange={setFilters}
            availableFilters={availableFilters ?? v.available_filters}
            vineExcludedCount={vineExcludedCount || v.vine_excluded_count || 0}
          />
        )}
      </div>

      {isZeroHitEmpty ? (
        <EmptyFilterCard
          embossed
          subject="商品评价"
          detail="该范围内没有命中的商品评论或私有渠道样本，可调整条件或一键恢复全量视图。"
          filters={filters}
          onReset={resetFilters}
          testId="products-empty-state"
          resetTestId="products-empty-reset-btn"
        />
      ) : (
        <>
      {/* Upper 5 : 7 Embossed Dual Cards (Weight Bar + 1+10 Positioning Scatter) */}
      {ownProd && (
        <section className="grid-12 os-products-hero" data-testid="products-hero-grid" aria-label="本品权重与竞品定位坐标系">
          <div className="col-span-5 os-embossed-card os-products-score-card">
            <div className="os-card-eyebrow" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
              <span>本品健康分拆解 · 公开同口径</span>
              <MetricHint id="health_score" />
            </div>
            <div className="os-products-kpi-pair">
              <div className="os-products-kpi-mini">
                <span className="os-products-kpi-lbl">平均星级</span>
                <span className="os-products-big-val">{fmtRating(ownProd.avg_rating)}</span>
              </div>
              <span className="os-products-kpi-divider" aria-hidden="true" />
              <div className="os-products-kpi-mini">
                <span className="os-products-kpi-lbl">综合健康分</span>
                <span className="os-products-big-val is-steel">{fmtHealth(ownProd.health_score)} 分</span>
              </div>
              <SageBadge variant="neutral">排名 {ownRankNum}/{sortedProducts.length || 11}</SageBadge>
            </div>
            <div className="os-products-weight-wrap" data-testid="products-weight-bar">
              <div className="os-weight-bar" aria-label="健康分权重分布：49.5% / 38.5% / 12%">
                <span className="os-weight-seg is-base" style={{ width: '49.5%' }} />
                <span className="os-weight-seg is-neg" style={{ width: '38.5%' }} />
                <span className="os-weight-seg is-safe" style={{ width: '12%' }} />
              </div>
              <div className="os-weight-legend">
                <span><i className="os-root-dot is-seg-0" />星级口碑 49.5%</span>
                <span><i className="os-root-dot is-seg-1" />情感净值 38.5%</span>
                <span><i className="os-root-dot is-risk-dot" />安全扣分 12%</span>
              </div>
            </div>
            <div className="os-products-card-foot" style={{ gap: '6px 10px', paddingTop: 8 }}>
              <span className="os-products-sub-meta">
                NPS {fmtNps(ownProd.nps_estimate)} · P0 {ownProd.safety_alerts} 项（≤69）
              </span>
              <div className="row" style={{ gap: 8, flexWrap: 'nowrap', alignItems: 'center' }}>
                <button
                  type="button"
                  className="os-dock-anchor-link"
                  data-testid="hero-open-simulator-btn"
                  onClick={() => {
                    setProductsViewTab('simulator');
                    window.setTimeout(() => {
                      document
                        .getElementById('products-tabpanel')
                        ?.scrollIntoView({ behavior: 'smooth', block: 'start' });
                    }, 40);
                  }}
                >
                  测算冲星反超 →
                </button>
                <button
                  type="button"
                  className="os-pill-primary is-sm"
                  onClick={() => onNavigate(buildRouteWithContext(`/products/${ownProd.product_id}`, filters))}
                >
                  进入本品详情 →
                </button>
              </div>
            </div>
          </div>

          <div className="col-span-7 os-embossed-card os-products-scatter-card" data-testid="products-competitor-scatter">
            <div className="os-scatter-head">
              <span className="os-card-eyebrow" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                <span>1+10 竞品定位坐标系（X 估算 NPS · Y 星级 · 气泡=样本量）</span>
                <MetricHint id="scatter_positioning" />
              </span>
              <div className="os-scatter-head-right">
                {hasZoomableCluster && (
                  <button
                    type="button"
                    className={`os-scatter-zoom-btn ${activeZoomCore ? 'is-active' : ''}`}
                    data-testid="scatter-zoom-toggle"
                    aria-pressed={activeZoomCore}
                    onClick={() => {
                      setLinkedProductId(null);
                      setLinkedSource(null);
                      setScatterZoomCore((v) => !v);
                    }}
                  >
                    {activeZoomCore ? `全景 (${scatterAllItems.length})` : '聚焦密集区'}
                  </button>
                )}
                <div className="os-scatter-legend">
                  <span><i className="os-micro-dot is-online" />本品</span>
                  <span><i className="os-micro-dot is-comp" />竞品</span>
                </div>
              </div>
            </div>
            <div className="os-scatter-canvas-wrap">
            <svg viewBox={`0 0 ${scatterW} ${scatterH}`} className="os-scatter-svg" style={{ overflow: 'hidden' }} role="img" aria-label="1+10 竞品定位散点坐标系">
              {yTicksRat.map((rt) => {
                const y = mapSY(rt);
                return (
                  <g key={`y-${rt}`}>
                    <line x1={sPadL} y1={y} x2={scatterW - sPadR} y2={y} stroke="#E8EDF3" strokeWidth="1" strokeDasharray="3 3" />
                    <text x={sPadL - 8} y={y + 4} textAnchor="end" fontSize="12" fill="#94A3B8" data-chart-axis="true">
                      {rt.toFixed(1)}★
                    </text>
                  </g>
                );
              })}
              {xTicksNps.map((nx) => {
                const x = mapSX(nx);
                return (
                  <text key={`x-${nx}`} x={x} y={scatterH - 12} textAnchor="middle" fontSize="12" fill="#94A3B8" data-chart-axis="true" data-chart-xaxis="true">
                    {nx > 0 ? `+${nx}` : nx}
                  </text>
                );
              })}
              {/* Quadrant median benchmark crosshairs */}
              {compScatterItems.length > 0 && crossX >= sPadL && crossX <= scatterW - sPadR && crossY >= sPadT && crossY <= scatterH - sPadB && (
                <g aria-hidden="true" pointerEvents="none">
                  <line x1={crossX} y1={sPadT} x2={crossX} y2={scatterH - sPadB} stroke="#CBD5E1" strokeWidth="1" strokeDasharray="3 3" />
                  <line x1={sPadL} y1={crossY} x2={scatterW - sPadR} y2={crossY} stroke="#CBD5E1" strokeWidth="1" strokeDasharray="3 3" />
                  <text x={scatterW - sPadR - 4} y={sPadT - 4} textAnchor="end" fontSize="12" fill="#94A3B8">
                    高口碑领跑区
                  </text>
                </g>
              )}
              {/* Hairline tethers showing exact true coordinate for displaced competitor bubbles */}
              {scatterNodes
                .filter((n) => !n.product.is_own && n.displaced)
                .map((n) => (
                  <g key={`tether-${n.product.product_id}`} aria-hidden="true" pointerEvents="none">
                    <line
                      x1={n.trueX}
                      y1={n.trueY}
                      x2={n.x}
                      y2={n.y}
                      stroke="rgba(115, 150, 187, 0.45)"
                      strokeWidth="1"
                      strokeDasharray="2 2"
                    />
                    <circle cx={n.trueX} cy={n.trueY} r="1.5" fill="rgba(115, 150, 187, 0.7)" />
                  </g>
                ))}
              {scatterNodes
                .filter((n) => !n.product.is_own)
                .map((n) => {
                  const p = n.product;
                  const isTop = topCompItem && p.product_id === topCompItem.product_id;
                  const hasLinkedInChart = Boolean(linkedProductId && scatterNodeById.has(linkedProductId));
                  const isHighlighted = linkedProductId === p.product_id;
                  const isDimmed = hasLinkedInChart && !isHighlighted;
                  return (
                    <g key={p.product_id} style={{ opacity: isDimmed ? 0.45 : 1, transition: 'opacity 140ms ease' }}>
                      {isHighlighted && (
                        <circle
                          cx={n.x}
                          cy={n.y}
                          r={n.r + 5.5}
                          fill="rgba(57, 99, 151, 0.16)"
                          pointerEvents="none"
                        />
                      )}
                      <circle
                        cx={n.x}
                        cy={n.y}
                        r={isHighlighted ? n.r + 2.2 : n.r}
                        className="os-scatter-dot"
                        fill={isHighlighted ? 'rgba(50, 89, 138, 0.38)' : isTop ? 'rgba(50, 89, 138, 0.28)' : 'rgba(115, 150, 187, 0.26)'}
                        stroke={isHighlighted ? '#2B4C78' : isTop ? '#32598A' : 'rgba(115, 150, 187, 0.65)'}
                        strokeWidth={isHighlighted ? '2.2' : isTop ? '1.4' : '1.1'}
                        tabIndex={0}
                        role="button"
                        aria-label={`${p.title}，星级 ${fmtRating(p.avg_rating)}，估算 NPS ${fmtNps(p.nps_estimate)}`}
                        data-testid={`scatter-bubble-${p.product_id}`}
                        data-highlighted={isHighlighted ? 'true' : undefined}
                        onMouseEnter={() => {
                          setLinkedProductId(p.product_id);
                          setLinkedSource('scatter');
                        }}
                        onMouseLeave={() => {
                          setLinkedProductId((cur) => (cur === p.product_id ? null : cur));
                          setLinkedSource((s) => (s === 'scatter' ? null : s));
                        }}
                        onFocus={() => {
                          setLinkedProductId(p.product_id);
                          setLinkedSource('scatter');
                        }}
                        onBlur={() => {
                          setLinkedProductId((cur) => (cur === p.product_id ? null : cur));
                          setLinkedSource((s) => (s === 'scatter' ? null : s));
                        }}
                        onClick={() => onNavigate(buildRouteWithContext(`/products/${p.product_id}`, filters))}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            onNavigate(buildRouteWithContext(`/products/${p.product_id}`, filters));
                          }
                        }}
                      />
                      {isTop && topCompLabel && (
                        <text
                          x={n.x - n.r - 6}
                          y={Math.max(sPadT + 10, n.y + 4)}
                          textAnchor="end"
                          fontSize="12"
                          fontWeight="500"
                          fill="#4D5966"
                          pointerEvents="none"
                        >
                          {topCompLabel}
                        </text>
                      )}
                    </g>
                  );
                })}
              {scatterNodes
                .filter((n) => n.product.is_own)
                .map((n) => {
                  const p = n.product;
                  const hasLinkedInChart = Boolean(linkedProductId && scatterNodeById.has(linkedProductId));
                  const isHighlighted = linkedProductId === p.product_id;
                  const isDimmed = hasLinkedInChart && !isHighlighted;
                  const pillW = 104;
                  const pillH = 22;
                  const clampX = (raw: number) =>
                    Math.max(sPadL + 4, Math.min(scatterW - sPadR - pillW, raw));
                  const clampY = (raw: number) =>
                    Math.max(sPadT, Math.min(scatterH - sPadB - pillH + 2, raw));
                  const candidates = [
                    { x: clampX(n.x - pillW / 2), y: clampY(n.y + n.r + 7) },
                    { x: clampX(n.x + n.r + 8), y: clampY(n.y - pillH / 2) },
                    { x: clampX(n.x - n.r - 8 - pillW), y: clampY(n.y - pillH / 2) },
                    { x: clampX(n.x - pillW / 2), y: clampY(n.y - n.r - pillH - 7) },
                    { x: clampX(n.x + n.r + 6), y: clampY(n.y + n.r + 6) },
                    { x: clampX(n.x - n.r - 6 - pillW), y: clampY(n.y + n.r + 6) },
                    { x: clampX(n.x + n.r + 6), y: clampY(n.y - n.r - pillH - 6) },
                    { x: clampX(n.x - n.r - 6 - pillW), y: clampY(n.y - n.r - pillH - 6) },
                  ];
                  const circleBoxOverlap = (rx: number, ry: number, c: ScatterNode, pad = 3) => {
                    const cx = Math.max(rx, Math.min(c.x, rx + pillW));
                    const cy = Math.max(ry, Math.min(c.y, ry + pillH));
                    const d = Math.hypot(c.x - cx, c.y - cy);
                    return d < c.r + pad ? c.r + pad - d : 0;
                  };
                  let best = candidates[0];
                  let bestScore = Number.POSITIVE_INFINITY;
                  candidates.forEach((cand, idx) => {
                    let overlapPenalty = 0;
                    for (const node of scatterNodes) {
                      const ov = circleBoxOverlap(cand.x, cand.y, node, node.product.is_own ? 5 : 4);
                      if (ov > 0) overlapPenalty += 1000 + ov * 100;
                    }
                    // Keep below X-axis label row and prefer earlier (closer/cleaner) candidates
                    const score = overlapPenalty + idx * 5;
                    if (score < bestScore) {
                      bestScore = score;
                      best = cand;
                    }
                  });
                  const pillX = best.x;
                  const pillY = best.y;
                  return (
                    <g key={p.product_id} style={{ opacity: isDimmed ? 0.55 : 1, transition: 'opacity 140ms ease' }}>
                      <circle cx={n.x} cy={n.y} r={isHighlighted ? n.r + 5.5 : n.r + 3.5} fill={isHighlighted ? 'rgba(57, 99, 151, 0.22)' : 'rgba(57, 99, 151, 0.14)'} pointerEvents="none" />
                      <circle
                        cx={n.x}
                        cy={n.y}
                        r={isHighlighted ? n.r + 2 : n.r}
                        className="os-scatter-dot"
                        fill="#396397"
                        stroke={isHighlighted ? '#2B4C78' : '#FFFFFF'}
                        strokeWidth={isHighlighted ? '2.5' : '2'}
                        tabIndex={0}
                        role="button"
                        aria-label={`${p.title}（本品），星级 ${fmtRating(p.avg_rating)}，估算 NPS ${fmtNps(p.nps_estimate)}`}
                        data-testid={`scatter-bubble-${p.product_id}`}
                        data-highlighted={isHighlighted ? 'true' : undefined}
                        onMouseEnter={() => {
                          setLinkedProductId(p.product_id);
                          setLinkedSource('scatter');
                        }}
                        onMouseLeave={() => {
                          setLinkedProductId((cur) => (cur === p.product_id ? null : cur));
                          setLinkedSource((s) => (s === 'scatter' ? null : s));
                        }}
                        onFocus={() => {
                          setLinkedProductId(p.product_id);
                          setLinkedSource('scatter');
                        }}
                        onBlur={() => {
                          setLinkedProductId((cur) => (cur === p.product_id ? null : cur));
                          setLinkedSource((s) => (s === 'scatter' ? null : s));
                        }}
                        onClick={() => onNavigate(buildRouteWithContext(`/products/${p.product_id}`, filters))}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            onNavigate(buildRouteWithContext(`/products/${p.product_id}`, filters));
                          }
                        }}
                      />
                      <g pointerEvents="none">
                        <rect
                          x={pillX}
                          y={pillY}
                          width={pillW}
                          height="22"
                          rx="7"
                          fill="#FFFFFF"
                          stroke="rgba(57,99,151,0.18)"
                        />
                        <text
                          x={pillX + pillW / 2}
                          y={pillY + 15}
                          textAnchor="middle"
                          fontSize="12"
                          fontWeight="600"
                          fill="#2B4C78"
                        >
                          {ownBrandSku}
                        </text>
                      </g>
                    </g>
                  );
                })}
            </svg>
            {(() => {
              const hoveredNode =
                linkedSource === 'scatter' && linkedProductId ? scatterNodeById.get(linkedProductId) : null;
              if (!hoveredNode) return null;
              const hoveredItem = hoveredNode.product;
              const cx = hoveredNode.x;
              const cy = hoveredNode.y;
              const r = hoveredNode.r;
              const xPct = (cx / scatterW) * 100;
              const yPct = (cy / scatterH) * 100;
              const placeLeft = cx > scatterW * 0.6;
              const placeRight = cx < scatterW * 0.28;
              const placeBelow = cy < scatterH * 0.45;
              const posStyle: React.CSSProperties = {
                ...(placeLeft
                  ? { right: `calc(${(100 - xPct).toFixed(2)}% + ${Math.round(r) + 8}px)` }
                  : placeRight
                    ? { left: `calc(${xPct.toFixed(2)}% + ${Math.round(r) + 8}px)` }
                    : { left: `${xPct.toFixed(2)}%`, transform: 'translateX(-50%)' }),
                ...(placeBelow
                  ? { top: `calc(${yPct.toFixed(2)}% + ${Math.round(r) + 8}px)` }
                  : { bottom: `calc(${(100 - yPct).toFixed(2)}% + ${Math.round(r) + 8}px)` }),
              };
              const rankNum = hoveredItem.health_rank ?? rankMap.get(hoveredItem.product_id);
              const sampleCnt =
                hoveredItem.public_review_countable_samples ?? hoveredItem.countable_samples ?? hoveredItem.samples ?? 0;
              return (
                <div
                  className="os-scatter-tooltip"
                  style={posStyle}
                  role="tooltip"
                  data-testid="scatter-hover-tooltip"
                >
                  <div className="os-scatter-tooltip-head">
                    <span className={`os-scatter-tooltip-tag ${hoveredItem.is_own ? 'is-own' : ''}`}>
                      {hoveredItem.is_own ? '本品' : rankNum ? `#${rankNum}` : '竞品'}
                    </span>
                    <span className="os-scatter-tooltip-title">{hoveredItem.title}</span>
                  </div>
                  <div className="os-scatter-tooltip-metrics">
                    <span>星级 {fmtRating(hoveredItem.avg_rating)}</span>
                    <span>健康分 {fmtHealth(hoveredItem.health_score)}</span>
                    <span>NPS {fmtNps(hoveredItem.nps_estimate)}</span>
                    <span>样本 {sampleCnt}</span>
                  </div>
                </div>
              );
            })()}
            </div>
          </div>
        </section>
      )}

      <DataLineageBar lineage={v.data_lineage} />

      {/* Lower Full-Width Embossed Card with Concentric Segmented Control */}
      <div className="os-embossed-card os-products-table-card">
      <div className="os-products-dock-row">
        <SageSegmentedControl
          ariaLabel="商品视图切换"
          dataTestId="products-view-segmented"
          value={
            productsViewTab === 'ranking'
              ? 'ranking'
              : productsViewTab === 'compare'
                ? 'compare'
                : productsViewTab === 'simulator'
                  ? 'simulator'
                  : matrixMode === 'positive'
                    ? 'positive'
                    : 'matrix'
          }
          options={[
            { value: 'ranking', label: '健康排行' },
            { value: 'matrix', label: '1+10 短板矩阵' },
            { value: 'positive', label: '卖点对比' },
            { value: 'compare', label: '1v1 对比' },
            { value: 'simulator', label: '提星模拟' },
          ]}
          onChange={(next) => {
            if (next === 'ranking') {
              setProductsViewTab('ranking');
            } else if (next === 'compare') {
              setProductsViewTab('compare');
              if (!compareCompId) {
                const defaultCompId = topCompItem?.product_id ?? competitorProductsList[0]?.product_id ?? null;
                if (defaultCompId) setCompareCompId(defaultCompId);
              }
            } else if (next === 'simulator') {
              setProductsViewTab('simulator');
            } else if (next === 'positive') {
              setProductsViewTab('matrix');
              setMatrixMode('positive');
            } else {
              setProductsViewTab('matrix');
              if (matrixMode === 'positive') setMatrixMode('negative');
            }
          }}
        />
        {ownProd && (
          <button
            type="button"
            className="os-dock-anchor-link"
            onClick={() => onNavigate(buildRouteWithContext(`/products/${ownProd.product_id}`, filters))}
          >
            本品当前 #{ownRankNum} · 查看详情 →
          </button>
        )}
      </div>

      <div
        id="products-tabpanel"
        role="tabpanel"
        aria-labelledby={
          productsViewTab === 'ranking'
            ? 'products-tab-ranking'
            : productsViewTab === 'compare'
              ? 'products-tab-compare'
              : productsViewTab === 'simulator'
                ? 'products-tab-simulator'
                : 'products-tab-matrix'
        }
      >
        {/* TAB 1: 商品健康排行 */}
            {productsViewTab === 'ranking' && (
              <section className="stack-sm">
                <div className="os-ranking-meta-row">
                  <div
                    style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', padding: '0 2px' }}
                    data-testid="ranking-weight-subtitle"
                  >
                    当前生效健康分权重：
                    {ownProd?.health_weight_note_cn ||
                      (ownProd?.health_has_return_data
                        ? '基础口碑 45% + 负面控制 35% + 安全保障 12% + 退货控制 8%（存在 P0 安全风险时封顶 ≤ 69）'
                        : '基础口碑 49.5% + 负面控制 38.5% + 安全保障 12%（无退货数据已等比回补，存在 P0 安全风险时封顶 ≤ 69）')}
                  </div>
                  {(rankingScroll.left || rankingScroll.right) && (
                    <span className="os-ranking-scroll-hint" data-testid="ranking-scroll-hint">
                      可左右滑动查看全部列
                    </span>
                  )}
                </div>
            {sortedProducts.length === 0 ? (
              <StateView
                kind="empty"
                title="还没有监测商品"
                message="先添加 1 款本品和至少 3 款竞品，系统会自动拉取评论并计算。"
                actionLabel="去添加商品"
                onAction={() => onNavigate('/onboarding')}
              />
            ) : (
              <div
                ref={rankingWrapRef}
                className={`table-wrap os-ranking-table-wrap ${rankingScroll.left ? 'has-scroll-left' : ''} ${rankingScroll.right ? 'has-scroll-right' : ''}`}
                data-testid="ranking-table-scroll-wrap"
              >
                <table className="data-table" data-testid="products-health-ranking-table">
                  <thead>
                    <tr>
                      <th style={{ width: 52 }}>排名</th>
                      <th>商品</th>
                      <th className="num" aria-sort={rankSort.key === 'health_score' ? (rankSort.dir === 'desc' ? 'descending' : 'ascending') : 'none'}>
                        <div className="row" style={{ gap: 4, flexWrap: 'nowrap', justifyContent: 'flex-end' }}>
                          <button type="button" className="btn btn-ghost btn-sm" onClick={() => toggleRankSort('health_score')}>
                            健康分{sortIndicator('health_score')}
                          </button>
                          <MetricHint id="health_score" align="right" />
                        </div>
                      </th>
                      <th className="num" aria-sort={rankSort.key === 'avg_rating' ? (rankSort.dir === 'desc' ? 'descending' : 'ascending') : 'none'}>
                        <div className="row" style={{ gap: 4, flexWrap: 'nowrap', justifyContent: 'flex-end' }}>
                          <button type="button" className="btn btn-ghost btn-sm" onClick={() => toggleRankSort('avg_rating')}>
                            平均星级{sortIndicator('avg_rating')}
                          </button>
                          <MetricHint id="avg_rating" align="right" />
                        </div>
                      </th>
                      <th className="num" aria-sort={rankSort.key === 'samples' ? (rankSort.dir === 'desc' ? 'descending' : 'ascending') : 'none'}>
                        <div className="row" style={{ gap: 4, flexWrap: 'nowrap', justifyContent: 'flex-end' }}>
                          <button type="button" className="btn btn-ghost btn-sm" onClick={() => toggleRankSort('samples')}>
                            公开已打标样本{sortIndicator('samples')}
                          </button>
                          <MetricHint id="public_labeled_samples" align="right" />
                        </div>
                      </th>
                      <th className="num" aria-sort={rankSort.key === 'nps_estimate' ? (rankSort.dir === 'desc' ? 'descending' : 'ascending') : 'none'}>
                        <div className="row" style={{ gap: 4, flexWrap: 'nowrap', justifyContent: 'flex-end' }}>
                          <button type="button" className="btn btn-ghost btn-sm" onClick={() => toggleRankSort('nps_estimate')}>
                            估算 NPS{sortIndicator('nps_estimate')}
                          </button>
                          <MetricHint id="nps_estimate" align="right" />
                        </div>
                      </th>
                      <th style={{ minWidth: 196 }}>首要关注</th>
                      <th className="col-action" style={{ width: 88 }}>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sortedProducts.map((p) => {
                      const rank = p.health_rank ?? rankMap.get(p.product_id) ?? 1;
                      const isLinkedRow = linkedProductId === p.product_id;
                      return (
                        <tr
                          key={p.product_id}
                          data-product-id={p.product_id}
                          data-linked={isLinkedRow ? 'true' : undefined}
                          className={[p.is_own ? 'is-own-row' : '', isLinkedRow ? 'is-linked-row' : ''].filter(Boolean).join(' ') || undefined}
                          style={p.is_own ? { fontWeight: 600 } : undefined}
                          onMouseEnter={() => {
                            setLinkedProductId(p.product_id);
                            setLinkedSource('table');
                          }}
                          onMouseLeave={() => {
                            setLinkedProductId((cur) => (cur === p.product_id ? null : cur));
                            setLinkedSource((s) => (s === 'table' ? null : s));
                          }}
                          onFocus={() => {
                            setLinkedProductId(p.product_id);
                            setLinkedSource('table');
                          }}
                          onBlur={() => {
                            setLinkedProductId((cur) => (cur === p.product_id ? null : cur));
                            setLinkedSource((s) => (s === 'table' ? null : s));
                          }}
                        >
                          <td className="mono">{rank}</td>
                          <td style={{ minWidth: 210 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
                              <ProductBadgeAvatar title={p.title} isOwn={p.is_own} rank={rank} size="sm" />
                              <div style={{ minWidth: 0 }}>
                                <div style={{ fontWeight: 500 }}>
                                  {p.title}
                                  {p.is_own && (
                                    <SageBadge variant="verified" style={{ marginLeft: 6 }}>
                                      本品
                                    </SageBadge>
                                  )}
                                </div>
                                <div className="mono" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                                  {p.sku}
                                </div>
                              </div>
                            </div>
                          </td>
                          <td className="mono num" style={{ fontWeight: 500, color: 'var(--chart-blue-1)' }}>
                            {fmtHealth(p.health_score)}
                          </td>
                          <td className="mono num">{fmtRating(p.avg_rating)}</td>
                          <td
                            className="mono num"
                            title={
                              p.countable_samples &&
                              p.public_review_countable_samples &&
                              p.countable_samples !== p.public_review_countable_samples
                                ? `公开已打标 ${p.public_review_countable_samples} 条（与竞品同口径）；全渠道已打标 ${p.countable_samples} 条`
                                : undefined
                            }
                          >
                            {p.public_review_countable_samples ?? p.countable_samples ?? p.samples}
                          </td>
                          <td className="mono num">{fmtNps(p.nps_estimate)}</td>
                          <td style={{ minWidth: 196, fontSize: 'var(--text-xs)', whiteSpace: 'nowrap' }}>
                            {p.safety_alerts > 0 && (
                              <span className="badge badge-danger" style={{ fontSize: 'var(--text-xs)', marginRight: 6, whiteSpace: 'nowrap' }}>
                                安全预警 {p.safety_alerts}
                              </span>
                            )}
                            <span style={{ whiteSpace: 'nowrap' }}>
                              {p.safety_alerts > 0
                                ? p.top_regular_issue ?? p.top_issue ?? '暂无'
                                : p.top_issue ?? '暂无'}
                            </span>
                          </td>
                          <td className="col-action">
                            <div className="os-ranking-actions">
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm os-detail-row-btn"
                                onClick={() => onNavigate(buildRouteWithContext(`/products/${p.product_id}`, filters))}
                              >
                                详情<span className="sr-only">：{p.title}</span> <span aria-hidden="true">→</span>
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}

        {/* TAB 2: 1+10 竞品矩阵 (Wireframe 02 — single (10 款) note, table pagination, unified 高于/低于 + 较好/较差) */}
        {productsViewTab === 'matrix' && (
          <section
            id="competitor-matrix-section"
            ref={matrixSectionRef}
            className={`stack-md ${matrixHighlighted ? 'finding-card-spotlight' : ''}`}
          >
            {sortedDimensions.length === 0 ? (
              <StateView
                kind="insufficient"
                title="样本不足，暂时无法生成对比矩阵"
                message="已归类的评论太少，矩阵暂不出数。可重置筛选或接入更多评论来源扩大样本。"
                actionLabel={hasActiveContextFilters(filters) ? '一键重置筛选' : '扩大数据范围'}
                onAction={hasActiveContextFilters(filters) ? resetFilters : () => onNavigate('/connectors')}
              />
            ) : (
              <div className="stack-md">
                <div className="card stack-sm" data-testid="matrix-action-table">
                  <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                    <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
                      <SageSegmentedControl
                        ariaLabel="对比矩阵查看维度"
                        value={matrixMode}
                        options={MATRIX_MODES.map((mode) => ({ value: mode.key, label: mode.label }))}
                        onChange={setMatrixMode}
                      />
                      <span
                        className="row"
                        style={{ gap: 5, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', flexWrap: 'wrap' }}
                      >
                        <span>竞品中位 = {activeCompCount} 款竞品公开评论中位 · 点击本品数字看原话</span>
                        <MetricHint id="matrix_caliber" />
                        <span>· 两极分化规则</span>
                        <MetricHint id="polarized_rule" />
                      </span>
                    </div>

                    <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                      <div className="slice-filter-group">
                        <span className="slice-filter-label">排序</span>
                        <SageSelect
                          ariaLabel="矩阵维度排序方式"
                          value={matrixSort}
                          options={MATRIX_SORTS.map((s) => ({ value: s.key, label: s.label }))}
                          onChange={(next) => setMatrixSort(next as MatrixSortKey)}
                        />
                      </div>
                      {compMatrixRows.length > 0 && (
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          data-testid="toggle-comp-matrix-details"
                          aria-expanded={showCompDetailTable}
                          onClick={() => setShowCompDetailTable((prev) => !prev)}
                        >
                          {showCompDetailTable ? '收起逐款明细' : `逐款竞品明细 (${compMatrixRows.length})`}
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>维度</th>
                          <th>本品（公开同口径）</th>
                          <th>竞品中位</th>
                          <th>差距</th>
                          <th>推荐专家</th>
                          <th style={{ width: 96 }}>操作</th>
                        </tr>
                      </thead>
                      <tbody>
                        {displayedDimensions.map((dim) => {
                          const isPos = matrixMode === 'positive';
                          const isMention = matrixMode === 'mention';
                          const dm = dimMetricsForOwn(dim);
                          const ownTotalLabels = isMention ? dm.allTotal : dm.ownTotal;
                          const ownMentionRate =
                            ownTotalLabels > 0 ? Math.round((dm.ownSamples / ownTotalLabels) * 1000) / 10 : 0;
                          const ownRate = isPos
                            ? dm.ownPosRate
                            : isMention
                              ? ownMentionRate
                              : dm.ownNegRate;
                          const compMedMention = v.matrix?.competitor_median?.[dim.theme_id]?.mention_rate_pct;
                          const compRate = isPos
                            ? dim.comp_median_pos_rate_pct
                            : isMention
                              ? compMedMention
                              : dim.comp_median_neg_rate_pct;

                          const ownCell = dm.cell;
                          const ownNum = isPos
                            ? dm.ownPosCount
                            : isMention
                              ? dm.ownSamples
                              : dm.ownNegCount;
                          const ownTotal = ownTotalLabels;

                          const cmp = !isMention
                            ? formatComparisonDelta(ownRate, compRate, { higherIsBetter: isPos })
                            : formatComparisonDelta(ownRate, compRate, { higherIsBetter: true });

                          const preferOpp =
                            !dim.is_safety &&
                            (isPos ||
                              (dim.delta_vs_comp_neg_pp !== undefined &&
                                dim.delta_vs_comp_neg_pp <= -10 &&
                                (dim.own_pos_count ?? 0) > 0));
                          const targetExpert = formatSageExpertDisplay(
                            preferOpp
                              ? dim.handoff_target_opp || '叙事'
                              : dim.handoff_target_risk || (dim.is_safety ? '安界' : '质守'),
                            preferOpp
                          );

                          const hasActionableSignal = dim.is_safety
                            ? (dim.own_neg_count ?? 0) > 0
                            : isPos
                              ? (dim.own_pos_count ?? 0) > 0
                              : isMention
                                ? (dim.own_samples ?? 0) > 0
                                : (dim.own_neg_count ?? 0) > 0 || (preferOpp && (dim.own_pos_count ?? 0) > 0);

                          const isPolarized =
                            dim.polarity_state === 'polarized' ||
                            (dim.polarity_state === undefined && Boolean(dim.is_polarized));
                          const isPureAdvantage =
                            dim.polarity_state === 'pure_advantage' ||
                            (dim.polarity_state === undefined && Boolean(dim.is_pure_advantage));

                          return (
                            <tr key={`dim-row-${dim.theme_id}`} data-theme-id={dim.theme_id}>
                              <td>
                                <div className="row" style={{ gap: 5, flexWrap: 'wrap' }}>
                                  {dim.is_safety && <span className="badge badge-danger">P0</span>}
                                  {dim.is_brand_compliance && !dim.is_safety && (
                                    <span className="badge badge-warning" style={{ fontSize: 'var(--text-xs)' }}>
                                      品牌合规
                                    </span>
                                  )}
                                  <strong>{preferOpp ? dim.positive_label || dim.name : dimDisplayName(dim)}</strong>
                                  {isPolarized && (
                                    <span className="badge badge-warning" style={{ fontSize: 'var(--text-xs)' }}>
                                      两极分化
                                    </span>
                                  )}
                                  {isPureAdvantage && matrixMode === 'positive' && cmp?.isBetter && (
                                    <span className="badge badge-success" style={{ fontSize: 'var(--text-xs)' }}>
                                      纯净差异化优势
                                    </span>
                                  )}
                                  {isPureAdvantage && matrixMode === 'positive' && cmp && !cmp.isBetter && (
                                    <span className="badge badge-neutral" style={{ fontSize: 'var(--text-xs)' }}>
                                      观察
                                    </span>
                                  )}
                                </div>
                              </td>
                              <td>
                                {ownProd && ownCell?.insufficient && (ownCell.quotes?.length ?? 0) > 0 ? (
                                  <button
                                    type="button"
                                    className="matrix-cell-btn matrix-cell-insufficient"
                                    style={{ width: 'auto', minWidth: 120 }}
                                    onClick={() => openCell(ownProd, dim, ownCell)}
                                  >
                                    <span className="state-tag state-tag--danger">
                                      <span aria-hidden="true">◔</span>样本不足
                                    </span>
                                    <div style={{ marginTop: 2 }}>{ownCell.samples} 条 · 看原话</div>
                                  </button>
                                ) : ownProd && ownCell && (ownCell.quotes?.length ?? 0) > 0 ? (
                                  <button
                                    type="button"
                                    className="matrix-cell-btn"
                                    style={
                                      dim.is_safety
                                        ? { background: 'var(--status-danger-bg)', color: 'var(--status-danger)', width: 'auto', minWidth: 120 }
                                        : { width: 'auto', minWidth: 120 }
                                    }
                                    onClick={() => openCell(ownProd, dim, ownCell)}
                                  >
                                    <div className="mono" style={{ fontWeight: 500 }}>
                                      {fmtPct(ownRate)}（{ownNum}/{ownTotal}）
                                    </div>
                                    {dm.hasAllChannelDiff && !isMention && (
                                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 1 }}>
                                        全渠道 {fmtPct(isPos ? dm.allPosRate : dm.allNegRate)}（
                                        {isPos ? dm.allPosCount : dm.allNegCount}/{dm.allTotal}）
                                      </div>
                                    )}
                                  </button>
                                ) : (
                                  <span className="mono" style={{ color: 'var(--ink-muted)' }}>
                                    {fmtPct(ownRate)}（{ownNum}/{ownTotal}）
                                  </span>
                                )}
                              </td>
                              <td className="mono">
                                {compRate !== undefined ? <strong>{fmtPct(compRate)}</strong> : '—'}
                              </td>
                              <td style={{ whiteSpace: 'nowrap' }}>
                                {cmp ? (
                                  <span className="row" style={{ gap: 4, flexWrap: 'nowrap' }}>
                                    <span style={{ fontSize: 'var(--text-xs)' }}>{cmp.shortDirectionText}</span>
                                    {!isMention && !cmp.isFlat && (
                                      <span
                                        className={`metric-cmp-tag ${
                                          cmp.qualityTone === 'good'
                                            ? 'metric-cmp-tag--good'
                                            : 'metric-cmp-tag--bad'
                                        }`}
                                      >
                                        {cmp.qualityText}
                                      </span>
                                    )}
                                  </span>
                                ) : (
                                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>暂无竞品基准</span>
                                )}
                              </td>
                              <td style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                                {hasActionableSignal ? targetExpert : '暂无信号'}
                              </td>
                              <td style={{ whiteSpace: 'nowrap' }}>
                                {hasActionableSignal ? (
                                  <button
                                    type="button"
                                    className="btn btn-secondary btn-sm"
                                    data-testid={`matrix-handoff-${dim.theme_id}`}
                                    onClick={() => openDrawerForDimension(dim, preferOpp)}
                                  >
                                    核验 →
                                  </button>
                                ) : (
                                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>—</span>
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>

                  {/* Unified table pagination bar (replaces old 3 stacked expand buttons) */}
                  <div
                    className="row-between"
                    style={{ flexWrap: 'wrap', gap: 8, paddingTop: 4, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}
                    data-testid="matrix-pagination"
                  >
                    <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                      <span>
                        第 {currentMatrixPage} / {totalMatrixPages} 页 · 共 {fullMatrixDimensions.length} 个维度
                        {hiddenNoCompDimensions.length > 0 && !showNoCompDims
                          ? `（另有 ${hiddenNoCompDimensions.length} 个暂无竞品提及）`
                          : ''}
                      </span>
                      {hiddenNoCompDimensions.length > 0 && (
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          data-testid="toggle-no-comp-dims"
                          style={{ padding: '2px 6px', fontSize: 'var(--text-xs)' }}
                          onClick={() => setShowNoCompDims((prev) => !prev)}
                        >
                          {showNoCompDims ? '隐藏无竞品维度' : `含无竞品维度 (+${hiddenNoCompDimensions.length})`}
                        </button>
                      )}
                    </div>
                    {totalMatrixPages > 1 && (
                      <div className="row" style={{ gap: 6 }}>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={currentMatrixPage <= 1}
                          onClick={() => setMatrixPage((pg) => Math.max(1, pg - 1))}
                        >
                          ‹ 上一页
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          disabled={currentMatrixPage >= totalMatrixPages}
                          onClick={() => setMatrixPage((pg) => Math.min(totalMatrixPages, pg + 1))}
                        >
                          下一页 ›
                        </button>
                      </div>
                    )}
                  </div>
                </div>

                {/* Expandable 10-Competitor Row-by-Row Breakdown */}
                {showCompDetailTable && compMatrixRows.length > 0 && (
                  <div className="table-wrap" data-testid="matrix-comp-detail-table">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th style={{ minWidth: 165 }}>竞品商品</th>
                          <th>星级 / 样本</th>
                          {displayedDimensions.map((d) => (
                            <th key={d.theme_id} style={{ minWidth: 120 }}>
                              {d.is_safety ? '⚠ ' : ''}
                              {dimDisplayName(d)}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        <tr className="matrix-median-row">
                          <td>
                            <div style={{ fontWeight: 500, color: 'var(--ink-primary)' }}>{activeCompCount} 款竞品中位基准</div>
                            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                              公开评论提及率中位数
                            </div>
                          </td>
                          <td className="mono" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                            {activeCompCount} 款
                          </td>
                          {displayedDimensions.map((dim) => {
                            const medVal =
                              matrixMode === 'negative'
                                ? dim.comp_median_neg_rate_pct
                                : matrixMode === 'positive'
                                  ? dim.comp_median_pos_rate_pct
                                  : v.matrix?.competitor_median?.[dim.theme_id]?.mention_rate_pct;
                            return (
                              <td key={dim.theme_id}>
                                <div className="matrix-median-val">
                                  <strong className="mono">{medVal !== undefined ? fmtPct(medVal) : '—'}</strong>
                                </div>
                              </td>
                            );
                          })}
                        </tr>
                        {compMatrixRows.map((row) => (
                          <tr key={row.product_id}>
                            <td>
                              <div style={{ fontWeight: 600 }}>{row.title}</div>
                              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>竞品</div>
                            </td>
                            <td className="mono" style={{ whiteSpace: 'nowrap' }}>
                              <strong>{fmtRating(row.avg_rating)}</strong>
                              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>{row.samples} 条</div>
                            </td>
                            {displayedDimensions.map((dim) => {
                              const cell = row.cells[dim.theme_id];
                              if (!cell || cell.samples === 0) {
                                return (
                                  <td key={dim.theme_id}>
                                    <div className="matrix-cell-empty">0.0%（0/{row.samples}）</div>
                                  </td>
                                );
                              }
                              const negCount = cell.negative_count ?? 0;
                              const positiveCount = cell.positive_count ?? 0;
                              const rate =
                                matrixMode === 'negative'
                                  ? cell.overall_neg_rate_pct ?? (negCount / Math.max(1, row.samples)) * 100
                                  : matrixMode === 'positive'
                                    ? cell.overall_pos_rate_pct ?? (positiveCount / Math.max(1, row.samples)) * 100
                                    : cell.mention_rate_pct ?? (cell.samples / Math.max(1, row.samples)) * 100;
                              const cnt =
                                matrixMode === 'negative'
                                  ? negCount
                                  : matrixMode === 'positive'
                                    ? positiveCount
                                    : cell.samples;
                              return (
                                <td key={dim.theme_id}>
                                  <button
                                    type="button"
                                    className="matrix-cell-btn"
                                    onClick={() => openCell(row, dim, cell)}
                                  >
                                    <div className="mono">{fmtPct(rate)}</div>
                                    <div style={{ fontSize: 'var(--text-xs)', marginTop: 2 }}>
                                      {cnt}/{row.samples} 条 · 看原话
                                    </div>
                                  </button>
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </section>
        )}
        {/* TAB 4: 1v1 竞品对比 */}
        {productsViewTab === 'compare' && (
          <section className="stack-sm" aria-label="1v1 竞品对比">
            {ownProd && activeCompareCompetitor ? (
              <Suspense fallback={null}>
                <ProductComparePanel
                  embedded
                  ownProduct={ownProd}
                  competitor={activeCompareCompetitor}
                  allCompetitors={competitorProductsList}
                  rankMap={rankMap}
                  dimensions={v.matrix.dimensions}
                  rows={v.matrix.rows}
                  onChangeCompetitor={setCompareCompId}
                  onOpenCompetitorDetail={(pid) => onNavigate(buildRouteWithContext(`/products/${pid}`, filters))}
                  onOpenDimensionAction={(dim, preferOpp) => openDrawerForDimension(dim, preferOpp)}
                />
              </Suspense>
            ) : (
              <StateView
                kind="empty"
                title="暂无可对比的竞品"
                message="接入至少 1 款本品与 1 款竞品后即可展开 1v1 同口径对比。"
                actionLabel="去添加商品"
                onAction={() => onNavigate('/onboarding')}
              />
            )}
          </section>
        )}

        {/* TAB 5: 提星与类目反超模拟器 */}
        {productsViewTab === 'simulator' && (
          <section className="stack-sm" aria-label="提星与类目反超模拟器">
            {ownProd ? (
              <Suspense fallback={null}>
                <StarLiftSimulator
                  ownProduct={ownProd}
                  allProducts={allProductsRaw}
                  dimensions={v.matrix.dimensions}
                  rows={v.matrix.rows}
                  onDispatchLever={(dim, summaryNote) => {
                    if (dim) {
                      openDrawerForDimension(dim, false);
                      onToast(`已按模拟组合带入重点改善项：${summaryNote}`);
                    } else {
                      onToast(summaryNote);
                    }
                  }}
                  onOpenCompare={(compId) => {
                    setCompareCompId(compId);
                    setProductsViewTab('compare');
                    onNavigate(buildRouteWithContext('/products', filters, { section: 'compare', comp: compId }));
                  }}
                />
              </Suspense>
            ) : (
              <StateView
                kind="empty"
                title="暂无可模拟的本品数据"
                message="接入至少 1 款本品后即可进行提星与类目排名反超推演。"
                actionLabel="去添加商品"
                onAction={() => onNavigate('/onboarding')}
              />
            )}
          </section>
        )}
      </div>

      {cellModal && (
        <Dialog onClose={() => setCellModal(null)} labelledBy="cell-modal-title">
          <div className="drawer-header">
            <div>
              <h2 className="section-title" id="cell-modal-title">
                {cellModal.title}
              </h2>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                {cellModal.cell.insufficient
                  ? `样本不足：仅 ${cellModal.cell.samples} 条，不计算占比 · 以下为全部脱敏原话`
                  : `主题内差评 ${cellModal.cell.negative_count}/${cellModal.cell.samples} 条 · 主题内 95% 置信区间 ${fmtPct(
                      cellModal.cell.ci_pct?.[0] ?? 0
                    )}–${fmtPct(cellModal.cell.ci_pct?.[1] ?? 0)} · 以下为脱敏原话`}
              </div>
            </div>
            <SageIconButton
              icon="close"
              ariaLabel="收起原话弹窗"
              onClick={() => setCellModal(null)}
            />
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
        </>
      )}
    </div>
  );
};
