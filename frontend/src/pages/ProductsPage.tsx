import React, { useEffect, useMemo, useRef, useState } from 'react';
import { BeforeAfterEffectChart, HorizontalBarChart } from '../components/Charts';
import { Dialog } from '../components/Dialog';
import { InlineLabelCorrector } from '../components/InlineLabelCorrector';
import { RoleLensSwitcher } from '../components/RoleLensSwitcher';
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
  ProductSummary,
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
  onRoleChange?: (role: RolePerspective) => void;
  onSelectFinding?: (finding: FindingItem) => void;
  onDataMutated?: () => void;
  onNavigate: (path: string) => void;
  onToast: (msg: string) => void;
}

type ProductTab = '健康与问题诊断' | '卖点与竞品对比' | '原话明细库' | '口碑与履约';
const PRODUCT_TABS: ProductTab[] = ['健康与问题诊断', '卖点与竞品对比', '原话明细库', '口碑与履约'];

type MatrixMode = 'negative' | 'positive' | 'mention';
const MATRIX_MODES: { key: MatrixMode; label: string; hint: string }[] = [
  { key: 'negative', label: '看短板（负面提及率）', hint: '全量可计数样本口径：本品负面提及率 vs 10 款竞品中位（越低越好）' },
  { key: 'positive', label: '看卖点（好评提及率）', hint: '全量可计数样本口径：本品好评提及率 vs 10 款竞品中位（越高越好）' },
  { key: 'mention', label: '看热度（总提及率）', hint: '占商品全部可计数样本的提及占比 · 识别高频关注维度' },
];

type MatrixSortKey = 'safety_first' | 'lag_max' | 'lead_max' | 'default';
const MATRIX_SORTS: { key: MatrixSortKey; label: string }[] = [
  { key: 'safety_first', label: '安全优先' },
  { key: 'lag_max', label: '落后最大' },
  { key: 'lead_max', label: '领先最大' },
  { key: 'default', label: '高频顺序' },
];

type RankSortKey = 'health_score' | 'avg_rating' | 'samples' | 'nps_estimate';

const DOMAIN_CN: Record<string, string> = {
  review: '公开评论',
  return: '退货原因',
  service_ticket: '客服工单',
  buyer_message: '买家消息',
  order: '订单备注',
};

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

const QuoteCard: React.FC<{ q: ProductQuote }> = ({ q }) => {
  const isPrivate = Boolean(q.source_domain && q.source_domain !== 'review');
  const channelText = DOMAIN_CN[q.source_domain] ?? (q.platform === 'amazon' ? 'Amazon' : q.platform);
  return (
    <div className="quote-card">
      <div className="quote-meta">
        <span>
          {q.is_safety && (
            <span className="badge badge-danger" style={{ marginRight: 6, fontSize: 11 }}>
              P0 安全
            </span>
          )}
          <strong>匿名买家</strong> · {channelText} · {q.lang_cn}
          {q.theme_name ? ` · ${q.theme_name}` : ''}
        </span>
        <span>
          {q.rating !== null ? (
            <>
              <span aria-hidden="true">{`${'★'.repeat(q.rating)}${'☆'.repeat(5 - q.rating)}`}</span>
              <span className="sr-only">{q.rating} 星</span>
              {' · '}
            </>
          ) : isPrivate ? null : (
            <span>匿名评分 · </span>
          )}
          {q.occurred_at}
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
  onRoleChange,
  onSelectFinding,
  onDataMutated,
  onNavigate,
  onToast,
}) => {
  const [activeTab, setActiveTab] = useState<ProductTab>('健康与问题诊断');
  const [matrixMode, setMatrixMode] = useState<MatrixMode>('negative');
  const [matrixSort, setMatrixSort] = useState<MatrixSortKey>('safety_first');
  const [showNoCompDims, setShowNoCompDims] = useState(false);
  const [showCompDetailTable, setShowCompDetailTable] = useState(false);
  const [rankSort, setRankSort] = useState<{ key: RankSortKey; dir: 'desc' | 'asc' }>({
    key: 'health_score',
    dir: 'desc',
  });
  const [matrixHighlighted, setMatrixHighlighted] = useState(false);
  const [syncingFreshness, setSyncingFreshness] = useState(false);
  const [showNpsCiManual, setShowNpsCiManual] = useState(false);

  // Single-product Quote library filters
  const [quoteThemeFilter, setQuoteThemeFilter] = useState<string>('');
  const [quoteSentFilter, setQuoteSentFilter] = useState<string>('');
  const [quoteRatingFilter, setQuoteRatingFilter] = useState<string>('');
  const [quoteLangFilter, setQuoteLangFilter] = useState<string>('');
  const [quoteKeyword, setQuoteKeyword] = useState<string>('');
  const [quoteSort, setQuoteSort] = useState<'date_desc' | 'rating_asc'>('date_desc');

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

  // Sync inherited filters whenever hash query params change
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
    setQuoteKeyword('');
    setQuoteSort('date_desc');
    setShowNpsCiManual(false);
    if (productId) {
      window.scrollTo({ top: 0, behavior: 'auto' });
    }
  }, [productId]);

  const resetFilters = () =>
    setFilters({ window_days: null, country: null, source_domain: null, include_vine: false });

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
    const targetExpert = preferOpp
      ? dim.handoff_target_opp || '商品卖点与内容策划专家'
      : dim.handoff_target_risk || (dim.is_safety ? '产品安全与客诉响应专家' : '品控与产品改良专家');
    const rateVal = preferOpp ? dim.own_pos_rate_pct ?? 0 : dim.own_neg_rate_pct ?? 0;
    const compMed = preferOpp ? dim.comp_median_pos_rate_pct : dim.comp_median_neg_rate_pct;
    const delta = preferOpp ? dim.delta_vs_comp_pos_pp : dim.delta_vs_comp_neg_pp;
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
        delta !== undefined
          ? preferOpp
            ? `领先竞品中位 +${Math.abs(delta).toFixed(1)}pp`
            : delta > 0
              ? `差于竞品中位 +${delta.toFixed(1)}pp`
              : `优于竞品中位 ${Math.abs(delta).toFixed(1)}pp`
          : undefined,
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
    const targetExpert = theme.is_safety
      ? '产品安全与客诉响应专家'
      : preferOpp
        ? '商品卖点与内容策划专家'
        : '品控与产品改良专家';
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
    const competitors = view.state === 'ready' ? view.data.competitor_products : [];
    const tabId = (tab: ProductTab) => `product-tab-${PRODUCT_TABS.indexOf(tab)}`;
    const panelId = 'product-tab-panel';
    const viewInsufficient = (tab: ProductTab) => () => setActiveTab(tab);

    // Tab 1: P0 safety always pinned row #1, then negative_count DESC
    const issues = d.themes
      .filter((t) => t.negative_count > 0)
      .sort((a, b) => {
        if (a.is_safety && !b.is_safety) return -1;
        if (!a.is_safety && b.is_safety) return 1;
        return b.negative_count - a.negative_count;
      });

    // Tab 2: Positive selling points ordered by overall_pos_rate_pct DESC
    const strengths = d.themes
      .filter((t) => t.positive_count > 0 && !t.is_safety)
      .sort((a, b) => (b.overall_pos_rate_pct ?? 0) - (a.overall_pos_rate_pct ?? 0))
      .slice(0, 6);

    // Tab 2 right: Competitors + own product sorted by avg_rating DESC
    const ownProducts = view.state === 'ready' ? view.data.own_products : [];
    const seenRankIds = new Set<string>();
    const ratingRankingRows = [p, ...ownProducts, ...competitors]
      .filter((c) => {
        if (seenRankIds.has(c.product_id)) return false;
        seenRankIds.add(c.product_id);
        return c.avg_rating !== null;
      })
      .sort((a, b) => (b.avg_rating ?? 0) - (a.avg_rating ?? 0));

    const showCiInline = activeRole === '产品';
    const ratedTotal = d.nps?.samples ?? 0;
    const countableTotal = p.countable_samples ?? p.samples;
    const hasSafetyP0 = (p.safety_alerts ?? 0) > 0 || issues.some((t) => t.is_safety);
    const langTotal = d.languages.reduce((acc, l) => acc + l.samples, 0);

    const hasQuoteFilters = Boolean(
      quoteThemeFilter || quoteSentFilter || quoteRatingFilter || quoteLangFilter || quoteKeyword.trim()
    );

    const filteredQuotes = d.quotes
      .filter((q) => {
        if (quoteThemeFilter === '__unlabeled__') {
          if (q.theme_id) return false;
        } else if (quoteThemeFilter && q.theme_id !== quoteThemeFilter) {
          return false;
        }
        if (quoteSentFilter && q.sentiment !== quoteSentFilter) return false;
        if (quoteRatingFilter === 'unrated') {
          if (q.rating !== null) return false;
        } else if (quoteRatingFilter && String(q.rating) !== quoteRatingFilter) {
          return false;
        }
        if (quoteLangFilter && q.lang !== quoteLangFilter) return false;
        if (quoteKeyword.trim()) {
          const kw = quoteKeyword.trim().toLowerCase();
          const hay = `${q.original} ${q.zh} ${q.theme_name ?? ''}`.toLowerCase();
          if (!hay.includes(kw)) return false;
        }
        return true;
      })
      .sort((a, b) => {
        if (quoteSort === 'rating_asc') {
          const ra = a.rating === null ? 0.5 : a.rating;
          const rb = b.rating === null ? 0.5 : b.rating;
          if (ra !== rb) return ra - rb;
        }
        return (b.occurred_at || '').localeCompare(a.occurred_at || '');
      });

    const npsDeltaVsComp =
      d.nps && d.nps.comp_median_nps !== null && d.nps.comp_median_nps !== undefined
        ? Math.round((d.nps.estimate - d.nps.comp_median_nps) * 10) / 10
        : null;

    return (
      <div className="stack-lg" data-testid="product-detail-page">
        <div className="page-header" style={{ marginBottom: 0 }}>
          <div>
            <div
              className="row"
              data-testid="product-detail-breadcrumb"
              style={{ gap: 8, marginBottom: 8, flexWrap: 'wrap', alignItems: 'center' }}
            >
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
              <span className="badge badge-neutral">
                {p.is_own ? '本品' : `竞品 ${p.slot_index}`}
                {p.health_rank && p.total_ranked ? ` · 健康分第 ${p.health_rank}/${p.total_ranked} 名` : ''}
              </span>
              {hasSafetyP0 && (
                <span className="badge badge-danger">
                  P0 安全预警 · {p.safety_voice_count ?? p.safety_alerts} 条高危原话
                </span>
              )}
              {onRoleChange && <RoleLensSwitcher activeRole={activeRole} onChange={onRoleChange} />}
            </div>
            <h1 className="page-title">{p.title}</h1>
            <p className="page-subtitle">
              健康分 {fmtHealth(p.health_score)} · 平均星级 {fmtRating(p.avg_rating)}
              {ratedTotal > 0 ? `（${ratedTotal} 条含星级评分）` : ''} ·{' '}
              {p.is_own ? `全渠道可计数样本 ${countableTotal} 条` : `该竞品样本 ${countableTotal} 条（公开评论）`}
              {d.languages.length > 0
                ? `（${d.languages.map((l) => `${l.lang_cn} ${l.samples}`).join(' / ')}，共 ${langTotal} 条）`
                : ''}
            </p>
          </div>
          {p.is_own && (hasSafetyP0 || p.top_issue) && (
            <button
              type="button"
              className="btn btn-primary"
              data-testid="product-detail-header-cta"
              onClick={() => openDrawerForTopIssue(d)}
            >
              {hasSafetyP0 ? '优先处理 P0 安全项 →' : '核验首要问题并交给专家 →'}
            </button>
          )}
        </div>

        {p.is_own && view.state === 'ready' && (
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
          hitSummary={
            p.is_own
              ? `当前单品命中：${p.samples} 条全渠道可计数样本`
              : `当前竞品命中：${p.samples} 条公开评论`
          }
          staleDomains={
            p.is_own && view.state === 'ready' && view.data.data_freshness?.is_stale
              ? view.data.data_freshness.stale_domains
              : undefined
          }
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

          {/* TAB 1: 健康与问题诊断 */}
          {p.samples > 0 && activeTab === '健康与问题诊断' && (
            <div className="grid-detail-left-narrow">
              <div className="card stack-md">
                <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <h3 className="section-title">{p.is_own ? '健康分与改良建议' : '竞品健康分与拆解摘要'}</h3>
                  {(p.health_rank ?? 0) > 0 && (p.total_ranked ?? 0) > 0 ? (
                    <span className="badge badge-info" data-testid="detail-health-rank">
                      在 {p.total_ranked} 款监测商品中排第 {p.health_rank} / {p.total_ranked} 名
                    </span>
                  ) : null}
                </div>
                <div className="tuple-strip">
                  <div className="tuple-item">
                    <span className="tuple-label">健康分（满分 100）</span>
                    <span className="tuple-value">{fmtHealth(p.health_score)}</span>
                  </div>
                  <div className="tuple-item">
                    <span className="tuple-label">{p.is_own ? '综合定级' : '竞品健康定级'}</span>
                    <span className="tuple-value" style={{ fontFamily: 'var(--font-sans)' }}>
                      {p.is_own ? (p.recommendation ?? '—') : competitorOverallTier(p.recommendation)}
                    </span>
                  </div>
                  <div
                    className="tuple-item"
                    title={`95% 置信区间 ${fmtPct(p.negative_rate_ci_pct[0])}–${fmtPct(p.negative_rate_ci_pct[1])}`}
                  >
                    <span className="tuple-label">低星差评占比（1–2★ / 含星级）</span>
                    <span className="tuple-value">
                      {fmtPct(p.negative_rate_pct)}
                      {ratedTotal > 0 ? `（${Math.round((p.negative_rate_pct / 100) * ratedTotal)}/${ratedTotal}）` : ''}
                    </span>
                  </div>
                  {showCiInline ? (
                    <div className="tuple-item">
                      <span className="tuple-label">差评占比 95% 置信区间</span>
                      <span className="tuple-value">
                        {fmtPct(p.negative_rate_ci_pct[0])}–{fmtPct(p.negative_rate_ci_pct[1])}
                      </span>
                    </div>
                  ) : null}
                  {p.is_own && (p.return_count ?? 0) > 0 && p.return_rate_pct != null ? (
                    <div className="tuple-item">
                      <span className="tuple-label">关联退货占比（已计入健康分）</span>
                      <span className="tuple-value">
                        {fmtPct(p.return_rate_pct)}（{p.return_rate_numerator ?? p.return_count}/
                        {p.return_rate_denominator ?? p.samples} 条本品声量）
                      </span>
                    </div>
                  ) : null}
                </div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  {p.is_own
                    ? '健康分口径：平均星级（45%）+ 好评率（35%）+ 退货控制（20%）并扣减 P0 安全与 P1 高优风险。'
                    : '竞品健康分口径：基于公开评论平均星级与好评率计算并扣减高危差评风险，与本品同榜对标。'}
                </div>
                {d.one_star_gap && d.one_star_gap.one_star_reviews > 0 ? (
                  <div className="card-subtle" style={{ fontSize: 'var(--text-sm)' }}>
                    {p.is_own ? (
                      <>
                        <strong>一星差评修复空间：</strong>当前一星 {d.one_star_gap.one_star_reviews} 条（
                        {fmtPct(d.one_star_gap.one_star_share * 100)}）。若一半改善到四星，平均星级约从{' '}
                        {d.one_star_gap.current_rating.toFixed(2)}★ 提升到 {d.one_star_gap.projected_rating.toFixed(2)}★。
                      </>
                    ) : (
                      <>
                        <strong>竞品一星差评分布：</strong>该竞品当前一星 {d.one_star_gap.one_star_reviews} 条（
                        {fmtPct(d.one_star_gap.one_star_share * 100)}），可对照右侧短板与「原话明细库」提炼主图/详情页反击切入点。
                      </>
                    )}
                  </div>
                ) : null}
              </div>

              <div className="card stack-sm" style={{ minWidth: 0 }}>
                <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <h3 className="section-title">
                    {p.is_own
                      ? '问题主题诊断（P0 安全置顶 · 全量样本提及率口径）'
                      : '竞品短板与反击切入点（全量样本提及率口径）'}
                  </h3>
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    {p.is_own
                      ? `分母为本品全渠道可计数样本 ${countableTotal} 条`
                      : `分母为该竞品样本 ${countableTotal} 条（公开评论）`}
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
                          <th>主题与高频子问题</th>
                          <th>负面提及率</th>
                          <th>{p.is_own ? '风险分级' : '短板定级'}</th>
                          <th>行动</th>
                        </tr>
                      </thead>
                      <tbody>
                        {issues.map((t) => {
                          const overallNeg =
                            t.overall_neg_rate_pct ?? (t.negative_count / Math.max(1, countableTotal)) * 100;
                          const delta = t.delta_vs_comp_neg_pp;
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
                          return (
                            <tr key={t.theme_id} data-theme-id={t.theme_id}>
                              <td>
                                <div style={{ fontWeight: 600 }}>
                                  {t.is_safety && (
                                    <span className="badge badge-danger" style={{ marginRight: 6 }}>
                                      P0 安全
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
                              <td
                                className="mono"
                                title={`主题内负面浓度 ${fmtPct(
                                  t.within_theme_neg_rate_pct ?? (t.negative_count / Math.max(1, t.samples)) * 100
                                )}（${t.negative_count}/${t.samples}）`}
                              >
                                <div style={{ fontWeight: 700, whiteSpace: 'nowrap' }}>
                                  {fmtPct(overallNeg)}（{t.negative_count}/{countableTotal}）
                                </div>
                                <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                                  {p.is_own && t.comp_median_overall_neg_pct != null && delta != null
                                    ? `竞品中位 ${fmtPct(t.comp_median_overall_neg_pct)}（${
                                        delta > 0.05
                                          ? `落后 +${delta.toFixed(1)}pp`
                                          : delta < -0.05
                                            ? `领先 ${Math.abs(delta).toFixed(1)}pp`
                                            : '持平'
                                      }）`
                                    : `主题内负面浓度 ${fmtPct(
                                        t.within_theme_neg_rate_pct ?? (t.negative_count / Math.max(1, t.samples)) * 100
                                      )}（${t.negative_count}/${t.samples}）`}
                                </div>
                                {showCiInline && (
                                  <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                                    主题内 95% 置信区间 {fmtPct(t.ci_pct[0])}–{fmtPct(t.ci_pct[1])}
                                  </div>
                                )}
                              </td>
                              <td style={{ whiteSpace: 'nowrap' }}>
                                <span className={`badge ${tierBadgeClass}`}>{displayTier}</span>
                                {t.is_polarized && (
                                  <div style={{ fontSize: 11, color: 'var(--ink-muted)', marginTop: 3 }}>
                                    {t.positive_count} 好评 / {t.negative_count} 差评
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
                                    核验并交给专家 →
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
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 2: 卖点与竞品对比 */}
          {p.samples > 0 && activeTab === '卖点与竞品对比' && (
            <div className="grid-detail-right-narrow">
              <div className="card stack-sm" style={{ minWidth: 0 }}>
                <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <h3 className="section-title">{p.is_own ? '核心卖点维度与竞品对比' : '竞品主要好评卖点'}</h3>
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    {p.is_own ? `全量可计数样本口径（${countableTotal} 条）` : `该竞品样本口径（${countableTotal} 条）`}
                  </span>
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
                          <th>正向卖点</th>
                          <th>{p.is_own ? '本品好评提及率' : '该竞品好评提及率'}</th>
                          <th>{p.is_own ? '竞品负面中位' : '同组负面中位'}</th>
                          <th>口碑状态</th>
                          <th>行动</th>
                        </tr>
                      </thead>
                      <tbody>
                        {strengths.map((t) => {
                          const posRate =
                            t.overall_pos_rate_pct ?? (t.positive_count / Math.max(1, countableTotal)) * 100;
                          const compNeg = t.comp_median_overall_neg_pct;
                          const ownNeg =
                            t.overall_neg_rate_pct ?? (t.negative_count / Math.max(1, countableTotal)) * 100;
                          const leadNeg = compNeg != null ? Math.round((compNeg - ownNeg) * 10) / 10 : null;
                          return (
                            <tr key={`str-${t.theme_id}`}>
                              <td style={{ fontWeight: 600 }}>{t.positive_label || t.name}</td>
                              <td className="mono">
                                <strong>{fmtPct(posRate)}</strong>
                                <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                                  {t.positive_count}/{countableTotal} 条好评
                                </div>
                              </td>
                              <td className="mono">
                                {compNeg != null ? fmtPct(compNeg) : '—'}
                                {leadNeg != null && leadNeg > 0.05 && (
                                  <div style={{ fontSize: 11, color: 'var(--status-success)' }}>
                                    {p.is_own ? `本品负面低 ${leadNeg.toFixed(1)}pp` : `该竞品负面低 ${leadNeg.toFixed(1)}pp`}
                                  </div>
                                )}
                              </td>
                              <td>
                                {t.is_polarized ? (
                                  <span className="badge badge-warning">
                                    两极分化（{t.positive_count} 好评 / {t.negative_count} 差评）
                                  </span>
                                ) : (
                                  <span className="badge badge-success">
                                    {p.is_own ? '纯净差异化优势' : '稳定好评卖点'}
                                  </span>
                                )}
                              </td>
                              <td style={{ whiteSpace: 'nowrap' }}>
                                <div style={{ display: 'flex', flexDirection: 'column', gap: 4, alignItems: 'flex-start' }}>
                                  <button
                                    type="button"
                                    className="btn btn-ghost btn-sm"
                                    style={{ border: '1px solid var(--border-hairline)', padding: '3px 8px', fontSize: 12 }}
                                    onClick={() => {
                                      setQuoteThemeFilter(t.theme_id);
                                      setQuoteSentFilter('positive');
                                      setQuoteRatingFilter('');
                                      setActiveTab('原话明细库');
                                    }}
                                  >
                                    看好评原话
                                  </button>
                                  {p.is_own && (
                                    <button
                                      type="button"
                                      className="btn btn-secondary btn-sm"
                                      style={{ padding: '3px 8px', fontSize: 12 }}
                                      onClick={() => openDrawerForProductTheme(d, t, 'opportunity')}
                                    >
                                      交给专家 →
                                    </button>
                                  )}
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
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
                    title={p.is_own ? '本品与竞品平均星级排行（从高到低）' : '该竞品在监测组中的平均星级位次'}
                    subtitle={
                      p.rating_rank && p.total_ranked && p.avg_rating !== null
                        ? `${p.is_own ? '本品' : '该竞品'} ${p.avg_rating.toFixed(2)}★，位列第 ${p.rating_rank} / ${p.total_ranked} 名${
                            p.competitor_avg_rating_median != null
                              ? `，${
                                  p.avg_rating > p.competitor_avg_rating_median
                                    ? '高于'
                                    : p.avg_rating < p.competitor_avg_rating_median
                                      ? '低于'
                                      : '持平'
                                } 10 款竞品中位 ${p.competitor_avg_rating_median.toFixed(2)}★`
                              : ''
                          }`
                        : undefined
                    }
                    data={ratingRankingRows.map((c, idx) => ({
                      label: `${idx + 1}. ${
                        c.is_own
                          ? `${c.title}（本品）`
                          : c.product_id === p.product_id
                            ? `${c.title}（当前竞品）`
                            : c.title
                      }`,
                      value: c.avg_rating ?? 0,
                      displayValue: `${fmtRating(c.avg_rating)}（${c.product_id === p.product_id && ratedTotal > 0 ? ratedTotal : c.samples} 条评分）`,
                      highlight: c.product_id === p.product_id,
                    }))}
                    maxVal={5}
                  />
                )}
              </div>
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
                    共命中 {filteredQuotes.length} / {d.quotes.length} 条原话
                    {(d.unlabeled_count ?? 0) > 0
                      ? `（含 ${d.unlabeled_count} 条待归类）`
                      : p.is_own
                        ? '（全渠道已完整归类）'
                        : '（全部已完整归类）'}
                  </div>
                </div>
                <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                  <input
                    type="search"
                    className="slice-select"
                    aria-label="按关键词检索原话"
                    placeholder="搜原文/译文关键词…"
                    value={quoteKeyword}
                    onChange={(e) => setQuoteKeyword(e.target.value)}
                    style={{ width: 170 }}
                  />
                  <select
                    className="slice-select"
                    aria-label="按主题筛选单品原话"
                    value={quoteThemeFilter}
                    onChange={(e) => setQuoteThemeFilter(e.target.value)}
                  >
                    <option value="">全部主题</option>
                    {d.themes.map((t) => (
                      <option key={t.theme_id} value={t.theme_id}>
                        {t.neutral_label || t.name} ({t.samples})
                      </option>
                    ))}
                    {(d.unlabeled_count ?? 0) > 0 && (
                      <option value="__unlabeled__">待归类 ({d.unlabeled_count})</option>
                    )}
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
                    {p.is_own && <option value="unrated">无星级（私有渠道）</option>}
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
                  <select
                    className="slice-select"
                    aria-label="原话排序方式"
                    value={quoteSort}
                    onChange={(e) => setQuoteSort(e.target.value as 'date_desc' | 'rating_asc')}
                  >
                    <option value="date_desc">按最新日期降序</option>
                    <option value="rating_asc">按星级从低到高</option>
                  </select>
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
                  }}
                />
              ) : (
                <div className="stack-sm">
                  {filteredQuotes.map((q) => {
                    const matchedTheme = d.themes.find((t) => t.theme_id === q.theme_id);
                    return (
                      <div key={q.voice_id} className="stack-xs">
                        <QuoteCard q={q} />
                        <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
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
                              className="btn btn-ghost btn-sm"
                              style={{ border: '1px solid var(--border-hairline)', fontSize: 12 }}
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
                        </div>
                      </div>
                    );
                  })}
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
                  <div className="grid-3">
                    <div className="card" data-testid="detail-nps-card">
                      <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>估算净推荐值 (NPS)</div>
                      <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--chart-blue-1)', marginTop: 4 }}>
                        {fmtNps(d.nps.estimate)}
                      </div>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', marginTop: 4 }}>
                        {d.nps.comp_median_nps !== null && d.nps.comp_median_nps !== undefined ? (
                          <>
                            对比 10 款竞品中位 <strong>{fmtNps(d.nps.comp_median_nps)}</strong>
                            {npsDeltaVsComp !== null && (
                              <span>
                                （{npsDeltaVsComp >= 0 ? `领先 +${npsDeltaVsComp.toFixed(1)}` : `落后 ${Math.abs(npsDeltaVsComp).toFixed(1)}`}）
                              </span>
                            )}
                          </>
                        ) : (
                          `含星级评分样本 ${d.nps.samples} 条`
                        )}
                      </div>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                        {showCiInline || showNpsCiManual ? (
                          <span>
                            95% 置信区间 {fmtNps(d.nps.ci[0])} 至 {fmtNps(d.nps.ci[1])} · 样本 {d.nps.samples} 条
                          </span>
                        ) : (
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            style={{ padding: '2px 0', minHeight: 24, color: 'var(--brand-primary)' }}
                            onClick={() => setShowNpsCiManual(true)}
                          >
                            展开 95% 置信区间与公式明细
                          </button>
                        )}
                      </div>
                    </div>
                    <div className="card">
                      <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>推荐者（5 星）</div>
                      <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, marginTop: 4 }}>
                        {fmtPct((d.nps.promoters / d.nps.samples) * 100)}
                      </div>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                        {d.nps.promoters} / {d.nps.samples} 条含星级评价
                      </div>
                    </div>
                    <div className="card">
                      <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>贬损者（1–3 星）</div>
                      <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--status-danger)', marginTop: 4 }}>
                        {fmtPct((d.nps.detractors / d.nps.samples) * 100)}
                      </div>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                        {d.nps.detractors} / {d.nps.samples} 条 · 中立者（4 星）{d.nps.passives ?? 0} 条
                      </div>
                    </div>
                  </div>

                  {d.nps.weekly_trend && d.nps.weekly_trend.length > 0 && (
                    <div className="card">
                      <BeforeAfterEffectChart
                        title="周度星级估算 NPS 趋势（基于有评价周次）"
                        ownLabel={p.is_own ? '本品周度估算 NPS' : '该竞品周度估算 NPS'}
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
                </>
              )}
              {p.samples > 0 && (
                <div className="card">
                  <HorizontalBarChart
                    title="星级分布"
                    subtitle="点击任意星级条可直接跳转「原话明细库」查看对应原话"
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
              <div className="card stack-sm">
                <h3 className="section-title">站点与物流履约通道</h3>
                {p.is_own ? (
                  <StateView
                    kind="not_connected"
                    title="未接入仓储履约与承运商物流追踪数据"
                    message={`当前已接入基础订单与退货原因（${p.return_count ?? 0} 条），尚未接入仓储履约时效、承运商轨迹与破损理赔明细；接入后按站点与通道展示破损、漏发与时效矩阵（未接入时不显示 0）。`}
                    actionLabel="去连接数据源 →"
                    onAction={() => onNavigate('/connectors?focus=logistics')}
                  />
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
        </div>
      </div>
    );
  }

  // ==================== PRODUCTS LIST & 1+10 MATRIX VIEW (Module 2) ====================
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
  const allProductsRaw: ProductSummary[] = [...v.own_products, ...v.competitor_products];
  const totalSamplesInSlice = allProductsRaw.reduce((acc, item) => acc + (item.samples || 0), 0);

  // Compute canonical health rank descending map
  const healthOrderIds = [...allProductsRaw]
    .sort((a, b) => (b.health_score ?? -999) - (a.health_score ?? -999))
    .map((x) => x.product_id);
  const rankMap = new Map<string, number>();
  healthOrderIds.forEach((pid, idx) => rankMap.set(pid, idx + 1));

  // Interactive table sort (defaults to health_score DESC)
  const sortedProducts = [...allProductsRaw].sort((a, b) => {
    const getVal = (item: ProductSummary): number => {
      if (rankSort.key === 'health_score') return item.health_score ?? -999;
      if (rankSort.key === 'avg_rating') return item.avg_rating ?? -999;
      if (rankSort.key === 'samples') return item.samples ?? 0;
      return item.nps_estimate ?? -999;
    };
    const diff = getVal(a) - getVal(b);
    return rankSort.dir === 'desc' ? -diff : diff;
  });

  const toggleRankSort = (key: RankSortKey) => {
    setRankSort((prev) =>
      prev.key === key ? { key, dir: prev.dir === 'desc' ? 'asc' : 'desc' } : { key, dir: 'desc' }
    );
  };

  // Sort dimensions per active quick sort mode (P0 always #1 in safety_first)
  const sortedDimensions = [...v.matrix.dimensions].sort((a, b) => {
    if (matrixSort === 'safety_first') {
      if (a.is_safety && !b.is_safety) return -1;
      if (!a.is_safety && b.is_safety) return 1;
      return (b.total_mentions ?? 0) - (a.total_mentions ?? 0);
    }
    if (matrixSort === 'lead_max') {
      if (a.is_safety && !b.is_safety) return -1;
      if (!a.is_safety && b.is_safety) return 1;
      const da = a.delta_vs_comp_neg_pp ?? 999;
      const db = b.delta_vs_comp_neg_pp ?? 999;
      return da - db;
    }
    if (matrixSort === 'lag_max') {
      if (a.is_safety && !b.is_safety) return -1;
      if (!a.is_safety && b.is_safety) return 1;
      const da = a.delta_vs_comp_neg_pp ?? -999;
      const db = b.delta_vs_comp_neg_pp ?? -999;
      return db - da;
    }
    return 0;
  });

  const primaryDimensions = sortedDimensions.filter((d) => d.is_safety || d.has_competitor_data !== false);
  const hiddenNoCompDimensions = sortedDimensions.filter((d) => !d.is_safety && d.has_competitor_data === false);
  const displayedDimensions = showNoCompDims ? sortedDimensions : primaryDimensions;

  const ownProd = v.own_products[0] ?? null;
  const ownMatrixRow = ownProd ? v.matrix.rows.find((r) => r.product_id === ownProd.product_id) : undefined;
  const compMatrixRows = v.matrix.rows.filter((r) => !r.is_own);

  const dimDisplayName = (dim: MatrixDimension) =>
    matrixMode === 'positive'
      ? dim.positive_label || dim.name
      : matrixMode === 'mention'
        ? dim.neutral_label || dim.name
        : dim.name;

  const sortIndicator = (key: RankSortKey) => (rankSort.key === key ? (rankSort.dir === 'desc' ? ' ↓' : ' ↑') : '');

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <div className="row" style={{ gap: 8, marginBottom: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => onNavigate(buildRouteWithContext('/workbench', filters))}
            >
              ← 返回总览
            </button>
            {onRoleChange && <RoleLensSwitcher activeRole={activeRole} onChange={onRoleChange} />}
          </div>
          <h1 className="page-title">商品健康排行与 1+10 竞品对比矩阵</h1>
          <p className="page-subtitle">
            全量可计数样本提及率对比 10 款竞品中位基准；P0 安全维度强制置顶，有信号的维度支持直接核验原话并交给专家。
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
        hitSummary={`当前筛选命中：${totalSamplesInSlice} 条样本 · ${displayedDimensions.length} 个主对比维度`}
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

      {/* SECTION 1: 商品健康排行 */}
      <section className="stack-sm">
        <div className="section-heading" style={{ flexWrap: 'wrap', gap: 6 }}>
          <div>
            <h2 className="section-title">
              商品健康排行（本品 {v.own_products.length} 款 · 竞品 {v.competitor_products.length} 款）
            </h2>
            <p style={{ margin: '2px 0 0', fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
              满分 100 分（星级均值 45% + 好评率 35% + 退货控制 20% − 安全预警扣分）· 默认按健康分从高到低排行，点击表头可切换排序
            </p>
          </div>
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
          <div className="table-wrap">
            <table className="data-table" data-testid="products-health-ranking-table">
              <thead>
                <tr>
                  <th style={{ width: 92 }}>排名</th>
                  <th>商品</th>
                  <th aria-sort={rankSort.key === 'health_score' ? (rankSort.dir === 'desc' ? 'descending' : 'ascending') : 'none'}>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => toggleRankSort('health_score')}>
                      健康分{sortIndicator('health_score')}
                    </button>
                  </th>
                  <th aria-sort={rankSort.key === 'avg_rating' ? (rankSort.dir === 'desc' ? 'descending' : 'ascending') : 'none'}>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => toggleRankSort('avg_rating')}>
                      平均星级{sortIndicator('avg_rating')}
                    </button>
                  </th>
                  <th aria-sort={rankSort.key === 'samples' ? (rankSort.dir === 'desc' ? 'descending' : 'ascending') : 'none'}>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => toggleRankSort('samples')}>
                      可计数样本{sortIndicator('samples')}
                    </button>
                  </th>
                  <th aria-sort={rankSort.key === 'nps_estimate' ? (rankSort.dir === 'desc' ? 'descending' : 'ascending') : 'none'}>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => toggleRankSort('nps_estimate')}>
                      估算 NPS{sortIndicator('nps_estimate')}
                    </button>
                  </th>
                  <th>首要关注问题</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {sortedProducts.map((p) => {
                  const rank = p.health_rank ?? rankMap.get(p.product_id) ?? 1;
                  const totalRanked = p.total_ranked ?? allProductsRaw.length;
                  return (
                    <tr
                      key={p.product_id}
                      data-product-id={p.product_id}
                      style={p.is_own ? { background: 'var(--bg-subtle-blue)' } : undefined}
                    >
                      <td>
                        <span className={`badge ${p.is_own ? 'badge-info' : 'badge-neutral'}`}>
                          {p.is_own ? `本品 · 第 ${rank}/${totalRanked} 名` : `第 ${rank} 名`}
                        </span>
                      </td>
                      <td>
                        <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                          <span style={{ fontWeight: 700 }}>{p.title}</span>
                          {p.is_own && p.safety_alerts > 0 && (
                            <span className="badge badge-danger">⚠ P0 安全</span>
                          )}
                        </div>
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                          {p.is_own ? '主力本品' : `竞品 ${p.slot_index}`} · {p.sku}
                        </div>
                      </td>
                      <td className="mono" style={{ fontWeight: 700, color: 'var(--chart-blue-1)' }}>
                        {fmtHealth(p.health_score)}
                      </td>
                      <td className="mono">{fmtRating(p.avg_rating)}</td>
                      <td className="mono">{p.countable_samples ?? p.samples}</td>
                      <td className="mono">{fmtNps(p.nps_estimate)}</td>
                      <td>
                        <div className="row" style={{ gap: 6 }}>
                          {!p.is_own && p.safety_alerts > 0 && <span className="badge badge-danger">⚠ 安全</span>}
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
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* SECTION 2: 1+10 竞品对比矩阵（单一主表去重 + 可展开 10 款竞品明细） */}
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
          <div className="row" style={{ gap: 14, flexWrap: 'wrap', alignItems: 'center' }}>
            <div className="row" style={{ gap: 6, alignItems: 'center' }}>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', fontWeight: 600 }}>查看维度：</span>
              <div className="segmented" role="group" aria-label="对比矩阵查看维度">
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
            </div>
            <div
              className="row"
              style={{ gap: 6, alignItems: 'center', paddingLeft: 12, borderLeft: '1px solid var(--border-hairline)' }}
            >
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', fontWeight: 600 }}>排序方式：</span>
              <div className="segmented" role="group" aria-label="矩阵维度排序方式">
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
          <div className="stack-md">
            {/* Primary deduplicated 1+10 Dimension Decision Matrix */}
            <div className="card stack-sm" data-testid="matrix-action-table">
              <div className="row-between" style={{ flexWrap: 'wrap', gap: 6 }}>
                <strong style={{ fontSize: 'var(--text-sm)' }}>
                  本品 vs 10 款竞品中位（
                  {matrixMode === 'positive'
                    ? '全量好评提及率'
                    : matrixMode === 'mention'
                      ? '全量总提及率'
                      : '全量负面提及率'}
                  ）
                </strong>
                <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  点击本品数字可抽样看原话；有行动信号的维度可直接拉起统一抽屉交给专家
                </span>
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>监测维度</th>
                      <th>本品全量提及率（点击看原话）</th>
                      <th>10 款竞品中位</th>
                      <th>相对竞品差值</th>
                      <th>推荐动作与专家</th>
                    </tr>
                  </thead>
                  <tbody>
                    {displayedDimensions.map((dim) => {
                      const isPos = matrixMode === 'positive';
                      const isMention = matrixMode === 'mention';
                      const ownTotalLabels = dim.own_total_labels ?? ownProd?.countable_samples ?? ownProd?.samples ?? 0;
                      const ownMentionRate =
                        ownTotalLabels > 0 ? Math.round(((dim.own_samples ?? 0) / ownTotalLabels) * 1000) / 10 : 0;
                      const ownRate = isPos
                        ? dim.own_pos_rate_pct ?? 0
                        : isMention
                          ? ownMentionRate
                          : dim.own_neg_rate_pct ?? 0;
                      const compMedMention = v.matrix.competitor_median?.[dim.theme_id]?.mention_rate_pct;
                      const compRate = isPos
                        ? dim.comp_median_pos_rate_pct
                        : isMention
                          ? compMedMention
                          : dim.comp_median_neg_rate_pct;
                      const delta = isPos
                        ? dim.delta_vs_comp_pos_pp
                        : isMention
                          ? compRate !== undefined
                            ? Math.round((ownRate - compRate) * 10) / 10
                            : undefined
                          : dim.delta_vs_comp_neg_pp;

                      const ownCell = ownMatrixRow?.cells[dim.theme_id];
                      const ownNum = isPos
                        ? dim.own_pos_count ?? 0
                        : isMention
                          ? dim.own_samples ?? 0
                          : dim.own_neg_count ?? 0;
                      const ownTotal = ownTotalLabels;
                      const withinRate = isPos
                        ? dim.own_within_pos_rate_pct
                        : dim.own_within_neg_rate_pct;

                      const isLead = delta !== undefined && (isPos ? delta >= 0 : delta <= 0);
                      const gapLabel =
                        delta === undefined
                          ? '暂无竞品数据'
                          : Math.abs(delta) < 0.05
                            ? '与竞品中位持平'
                            : isMention
                              ? delta > 0
                                ? `高于竞品 +${delta.toFixed(1)}pp`
                                : `低于竞品 ${Math.abs(delta).toFixed(1)}pp`
                              : isPos
                                ? delta > 0
                                  ? `领先竞品 +${delta.toFixed(1)}pp`
                                  : `落后竞品 ${Math.abs(delta).toFixed(1)}pp`
                                : delta < 0
                                  ? `领先竞品 ${Math.abs(delta).toFixed(1)}pp（负面更低）`
                                  : `落后竞品 +${delta.toFixed(1)}pp（负面更高）`;

                      const preferOpp =
                        !dim.is_safety &&
                        (isPos ||
                          (dim.delta_vs_comp_neg_pp !== undefined &&
                            dim.delta_vs_comp_neg_pp <= -10 &&
                            (dim.own_pos_count ?? 0) > 0));
                      const targetExpert = preferOpp
                        ? dim.handoff_target_opp || '商品卖点与内容策划专家'
                        : dim.handoff_target_risk ||
                          (dim.is_safety ? '产品安全与客诉响应专家' : '品控与产品改良专家');

                      const hasActionableSignal = dim.is_safety
                        ? (dim.own_neg_count ?? 0) > 0
                        : isPos
                          ? (dim.own_pos_count ?? 0) > 0
                          : isMention
                            ? (dim.own_samples ?? 0) > 0
                            : (dim.own_neg_count ?? 0) > 0 || (preferOpp && (dim.own_pos_count ?? 0) > 0);

                      const isPolarized = (dim.own_pos_count ?? 0) >= 3 && (dim.own_neg_count ?? 0) >= 3;

                      return (
                        <tr key={`dim-row-${dim.theme_id}`} data-theme-id={dim.theme_id}>
                          <td>
                            <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                              {dim.is_safety && <span className="badge badge-danger">P0 安全</span>}
                              <strong>{preferOpp ? dim.positive_label || dim.name : dimDisplayName(dim)}</strong>
                              {isPolarized && (
                                <span className="badge badge-warning" style={{ fontSize: 11 }}>
                                  两极分化
                                </span>
                              )}
                            </div>
                          </td>
                          <td>
                            {ownProd && ownCell?.insufficient && (ownCell.quotes?.length ?? 0) > 0 ? (
                              <button
                                type="button"
                                className="matrix-cell-btn matrix-cell-insufficient"
                                style={{ width: 'auto', minWidth: 130 }}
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
                                    ? { background: 'var(--status-danger-bg)', color: 'var(--status-danger)', width: 'auto', minWidth: 130 }
                                    : { width: 'auto', minWidth: 130 }
                                }
                                onClick={() => openCell(ownProd, dim, ownCell)}
                              >
                                <div className="mono" style={{ fontWeight: 700 }}>
                                  {fmtPct(ownRate)}（{ownNum}/{ownTotal}）
                                </div>
                                {withinRate !== undefined && (dim.own_samples ?? 0) > 0 && !isMention && (
                                  <div style={{ fontSize: 11, color: 'var(--ink-muted)', marginTop: 2 }}>
                                    主题内{isPos ? '好评' : '负面'}浓度 {fmtPct(withinRate)}（{ownNum}/{dim.own_samples}）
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
                            {compRate !== undefined ? (
                              <>
                                <strong>{fmtPct(compRate)}</strong>
                                <span style={{ fontSize: 11, color: 'var(--ink-muted)', marginLeft: 4 }}>
                                  （{dim.comp_count ?? compMatrixRows.length} 款）
                                </span>
                              </>
                            ) : (
                              '暂无竞品数据'
                            )}
                          </td>
                          <td>
                            <span
                              className={`badge ${
                                delta === undefined || isMention
                                  ? 'badge-neutral'
                                  : dim.is_safety && delta > 0
                                    ? 'badge-danger'
                                    : isLead
                                      ? 'badge-success'
                                      : 'badge-danger'
                              }`}
                            >
                              {gapLabel}
                            </span>
                          </td>
                          <td>
                            {hasActionableSignal ? (
                              <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                                <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                                  {targetExpert}
                                </span>
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  data-testid={`matrix-handoff-${dim.theme_id}`}
                                  onClick={() => openDrawerForDimension(dim, preferOpp)}
                                >
                                  核验并交给专家 →
                                </button>
                              </div>
                            ) : (
                              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                                本品暂无行动信号
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <div className="row-between" style={{ flexWrap: 'wrap', gap: 8, paddingTop: 4 }}>
                {hiddenNoCompDimensions.length > 0 ? (
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    data-testid="toggle-no-comp-dims"
                    style={{ border: '1px solid var(--border-hairline)' }}
                    onClick={() => setShowNoCompDims((prev) => !prev)}
                  >
                    {showNoCompDims
                      ? `收起 ${hiddenNoCompDimensions.length} 个暂无竞品提及的维度`
                      : `展开 ${hiddenNoCompDimensions.length} 个暂无竞品提及的维度（${hiddenNoCompDimensions.map((d) => d.neutral_label || d.name).join('、')}）`}
                  </button>
                ) : (
                  <span />
                )}
                {compMatrixRows.length > 0 && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    data-testid="toggle-comp-matrix-details"
                    aria-expanded={showCompDetailTable}
                    onClick={() => setShowCompDetailTable((prev) => !prev)}
                  >
                    {showCompDetailTable
                      ? '收起 10 款竞品逐行对比明细'
                      : `展开 10 款竞品逐行对比明细（共 ${compMatrixRows.length} 款）`}
                  </button>
                )}
              </div>
            </div>

            {/* Expandable 10-Competitor Row-by-Row Breakdown (no duplicate own-summary noise when collapsed) */}
            {showCompDetailTable && compMatrixRows.length > 0 && (
              <div className="table-wrap" data-testid="matrix-comp-detail-table">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th style={{ minWidth: 165 }}>竞品商品</th>
                      <th>星级 / 样本</th>
                      {displayedDimensions.map((d) => (
                        <th key={d.theme_id} style={{ minWidth: 128 }}>
                          {d.is_safety ? '⚠ ' : ''}
                          {dimDisplayName(d)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    <tr className="matrix-median-row">
                      <td>
                        <div style={{ fontWeight: 700, color: 'var(--ink-primary)' }}>10 款竞品中位基准</div>
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                          全量样本提及率中位数
                        </div>
                      </td>
                      <td className="mono" style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                        {compMatrixRows.length} 款竞品
                      </td>
                      {displayedDimensions.map((dim) => {
                        const medVal =
                          matrixMode === 'negative'
                            ? dim.comp_median_neg_rate_pct
                            : matrixMode === 'positive'
                              ? dim.comp_median_pos_rate_pct
                              : v.matrix.competitor_median?.[dim.theme_id]?.mention_rate_pct;
                        return (
                          <td key={dim.theme_id}>
                            <div className="matrix-median-val">
                              <strong className="mono">{medVal !== undefined ? fmtPct(medVal) : '—'}</strong>
                              <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                                {dim.comp_count ?? compMatrixRows.length} 款中位
                              </span>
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
                          <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{row.samples} 条</div>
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
                                <div style={{ fontSize: 11, marginTop: 2 }}>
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
