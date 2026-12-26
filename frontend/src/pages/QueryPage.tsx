import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  FailureKind,
  getOverview,
  getProducts,
  getQueryQuota,
  getThemes,
  getWorkbenchFilters,
  postSmartQuery,
  ProductSummary,
  QueryAggregations,
  QueryFilters,
  QueryQuote,
  SavedReportSnippet,
  SliceFilters,
  themesPath,
} from '../api/client';
import { DOMAIN_LABELS_CN, localizeDomainCn, localizeLangCn } from '../config/workbenchConfig';
import { formatSageExpertDisplay } from '../data/sageExperts';
import { buildRouteWithContext, parseHashSearchParams } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { HorizontalBarChart } from '../components/Charts';
import { DataLineageBar } from '../components/DataLineageBar';
import { EmptyFilterCard } from '../components/EmptyFilterCard';
import { InfoPopover } from '../components/InfoPopover';
import { InlineLabelCorrector } from '../components/InlineLabelCorrector';
import { FailureState, rateLimitMessage, StateView } from '../components/StateView';
import { SageCheckbox, SageSelect } from '../components/ui';
import { findingFromApi } from '../data/findings';
import { MetricHint } from '../data/metricGlossary';
import { FindingItem, isExecutionCommand, RolePerspective } from '../data/mockData';

interface Props {
  initialQuery?: string;
  routeSearch?: string;
  refreshVersion?: number;
  activeRole?: RolePerspective;
  onRoleChange?: (role: RolePerspective) => void;
  externalFilters?: SliceFilters;
  onExternalFiltersChange?: (next: SliceFilters) => void;
  savedSnippetsCount?: number;
  onSelectFinding?: (finding: FindingItem) => void;
  onSaveReportSnippet?: (snippet: Omit<SavedReportSnippet, 'id' | 'createdAt'>) => void;
  onToast: (msg: string) => void;
  onNavigate: (path: string) => void;
  onLabelCorrected?: () => void;
  onDataMutated?: () => void;
}

const HIGHLIGHT_KW_RE =
  /烧焦的?塑料味?|电子元件烧焦|烧焦味?|焦糊味?|焦味|刺鼻(?:的)?(?:化学|塑料)?气?味|化学残留|异味|冒烟|起火|发烫|过热|烫手|漏电|短路|断电|火花|割伤|划伤|锋利|裂开|脆裂|破损|断裂|漏水|喷淋故障|停机|报错|失灵|故障|异响|噪音过大|值回票价|性价比(?:很|极|超)?高|安装(?:非常|很)?(?:简单|便捷|顺畅)|上手很快|burning\s+plastic|burnt?\s+smell|chemical\s+smell|toxic\s+odor|overheat\w*|smoke|spark\w*|fire|shock|sharp\s+edge|cut\s+my|crack\w*|broken|leak\w*|stopped\s+working|great\s+value|worth\s+every\s+penny|easy\s+to\s+set\s*up/i;

function highlightQueryPhrase(text: string, isPositive: boolean): React.ReactNode {
  if (!text) return text;
  const m = text.match(HIGHLIGHT_KW_RE);
  if (!m || m.index === undefined) return text;
  const s = m.index;
  const e = s + m[0].length;
  return (
    <>
      {text.slice(0, s)}
      <mark className={`os-quote-highlight ${isPositive ? 'is-positive' : 'is-risk'}`}>
        {text.slice(s, e)}
      </mark>
      {text.slice(e)}
    </>
  );
}

const DOMAIN_CN: Record<string, string> = DOMAIN_LABELS_CN;

const SCOPE_OWN = '__own__';
const SCOPE_COMP = '__competitors__';
const SCOPE_ALL = '__all__';

function wilsonRangePct(k: number, n: number): [number, number] | null {
  if (n < 10) return null;
  const z = 1.96;
  const p = k / n;
  const denom = 1 + (z * z) / n;
  const center = (p + (z * z) / (2 * n)) / denom;
  const half = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / denom;
  return [Math.max(0, Math.round((center - half) * 1000) / 10), Math.min(100, Math.round((center + half) * 1000) / 10)];
}

function sanitizeCsvCell(raw: unknown): string {
  const s = String(raw ?? '');
  const safe = /^[=+\-@\t\r]/.test(s) ? `'${s}` : s;
  return `"${safe.replace(/"/g, '""')}"`;
}

function quotesToCsv(quotes: QueryQuote[], productById?: Map<string, ProductSummary>): string {
  const sentCn = (s?: string | null) =>
    s === 'negative' ? '负面' : s === 'positive' ? '正面' : s === 'neutral' ? '中性' : '';
  const rows: string[][] = [['原话编号', '商品名称', 'ASIN / SKU', '渠道', '站点', '语种', '星级', '日期', '主题', '情感', '脱敏原话', '中文对照']];
  for (const q of quotes) {
    const prod = productById?.get(q.product_id);
    rows.push([
      q.voice_id,
      prod ? `${prod.is_own ? '【本品】' : '【竞品】'}${prod.title}` : '未命名商品',
      prod?.sku ?? '',
      DOMAIN_CN[q.source_domain] ?? localizeDomainCn(q.source_domain),
      q.country_code ?? '',
      q.source_lang ? localizeLangCn(q.source_lang) : '',
      q.rating !== null ? String(q.rating) : '无星级',
      (q.occurred_at ?? '').slice(0, 10),
      q.theme_name ?? '',
      sentCn(q.sentiment),
      q.content_redacted,
      q.translated_zh ?? '',
    ]);
  }
  return rows.map((r) => r.map(sanitizeCsvCell).join(',')).join('\n');
}

interface ParsedNlFilters {
  productSelection?: string;
  sentiment?: string;
  country?: string;
  windowDays?: string;
  sourceDomain?: string;
  rating?: string;
  keyword?: string;
}

/** Extract structured filter intent from natural-language query so dropdowns & chips stay in sync. */
function parseNlIntent(text: string): ParsedNlFilters {
  const q = text.trim();
  const parsed: ParsedNlFilters = {};
  if (!q) return parsed;
  if (/竞品对比|对比竞品|全部商品|全站/.test(q)) {
    parsed.productSelection = SCOPE_ALL;
  } else if (/竞品/.test(q) && !/本品/.test(q)) {
    parsed.productSelection = SCOPE_COMP;
  } else if (/本品|暖芽/.test(q)) {
    parsed.productSelection = SCOPE_OWN;
  }
  if (/无星级|工单与退货无星/.test(q)) parsed.rating = 'unrated';
  else if (/1\s*星|一星|1★/.test(q)) parsed.rating = '1';
  else if (/2\s*星|二星|两星|2★/.test(q)) parsed.rating = '2';
  else if (/3\s*星|三星|3★/.test(q)) parsed.rating = '3';
  else if (/4\s*星|四星|4★/.test(q)) parsed.rating = '4';
  else if (/5\s*星|五星|5★/.test(q)) parsed.rating = '5';

  if (/差评|负面|痛点|拖累|风险|故障|安全|隐患|客诉/.test(q)) parsed.sentiment = 'negative';
  else if (/好评|正面|卖点|优势|夸/.test(q)) parsed.sentiment = 'positive';

  if (/德国|德站|\bDE\b/i.test(q)) parsed.country = 'DE';
  else if (/日本|日站|\bJP\b/i.test(q)) parsed.country = 'JP';
  else if (/英国|英站|\bUK\b/i.test(q)) parsed.country = 'UK';
  else if (/法国|法站|\bFR\b/i.test(q)) parsed.country = 'FR';
  else if (/加拿大|\bCA\b/i.test(q)) parsed.country = 'CA';
  else if (/美国|美站|\bUS\b/i.test(q)) parsed.country = 'US';

  if (/近\s*30\s*天|本月/.test(q)) parsed.windowDays = '30';
  else if (/近\s*90\s*天/.test(q)) parsed.windowDays = '90';
  else if (/近\s*180\s*天/.test(q)) parsed.windowDays = '180';

  if (/私有渠道|工单与退货/.test(q)) parsed.sourceDomain = 'private_all';
  else if (/社区|社媒|Reddit/i.test(q)) parsed.sourceDomain = 'social';
  else if (/退货/.test(q) && !/风险|安全/.test(q)) parsed.sourceDomain = 'return';
  else if (/工单/.test(q)) parsed.sourceDomain = 'service_ticket';
  else if (/买家消息/.test(q)) parsed.sourceDomain = 'buyer_message';

  return parsed;
}

function hasStructuredNlFilter(parsed: ParsedNlFilters): boolean {
  return Boolean(
    parsed.productSelection ||
      parsed.sentiment ||
      parsed.country ||
      parsed.windowDays ||
      parsed.sourceDomain ||
      parsed.rating ||
      parsed.keyword
  );
}

function isPlainKeywordCandidate(text: string, parsed: ParsedNlFilters): boolean {
  const t = text.trim();
  if (!t || hasStructuredNlFilter(parsed)) return false;
  if (isExecutionCommand(t)) return false;
  if (/^(按当前条件检索原话|按筛选条件检索原话|本品全部脱敏原话|全部负面与高危原话|竞品核心优势与短板|主题下钻[：:]|主题深挖[：:])/.test(t)) {
    return false;
  }
  return t.length <= 24;
}

interface PresetDef {
  label: string;
  productSelection: string;
  themeId?: string;
  sentiment?: string;
  country?: string;
  windowDays?: string;
  sourceDomain?: string;
  rating?: string;
  keyword?: string;
}

function roleQuickPresets(
  role: RolePerspective,
  opts?: { topRiskThemeId?: string; topRiskLabel?: string; topSafetyThemeId?: string; secondarySite?: string }
): PresetDef[] {
  const riskLabel = (opts?.topRiskLabel || '核心故障').slice(0, 4);
  const site2 = opts?.secondarySite || 'DE';
  switch (role) {
    case '产品':
      return [
        { label: `本品${riskLabel}差评`, productSelection: SCOPE_OWN, themeId: opts?.topRiskThemeId, sentiment: 'negative' },
        { label: '全部负面与高危原话', productSelection: SCOPE_OWN, sentiment: 'negative' },
        { label: '私有退货与故障工单', productSelection: SCOPE_OWN, sourceDomain: 'private_all' },
        { label: `${site2} 站 1★ 差评`, productSelection: SCOPE_OWN, country: site2, sourceDomain: 'review', rating: '1' },
      ];
    case '品牌':
      return [
        { label: '本品高星卖点原话', productSelection: SCOPE_OWN, sentiment: 'positive' },
        { label: '本品 vs 竞品好评', productSelection: SCOPE_ALL, sentiment: 'positive' },
        { label: '站外社区真实讨论', productSelection: SCOPE_OWN, sourceDomain: 'social' },
        { label: '1★ 公开差评心智', productSelection: SCOPE_OWN, sourceDomain: 'review', rating: '1' },
      ];
    case '运营':
      return [
        { label: '近30天 1★ 差评', productSelection: SCOPE_OWN, windowDays: '30', sourceDomain: 'review', rating: '1' },
        { label: '详情页可用高星卖点', productSelection: SCOPE_OWN, sentiment: 'positive' },
        { label: `${site2} 站 1★ 差评`, productSelection: SCOPE_OWN, country: site2, sourceDomain: 'review', rating: '1' },
        { label: '本品退货原因原话', productSelection: SCOPE_OWN, sourceDomain: 'return' },
      ];
    case '客服':
      return [
        { label: '全部私有渠道原话', productSelection: SCOPE_OWN, sourceDomain: 'private_all' },
        { label: '无星级私有工单', productSelection: SCOPE_OWN, rating: 'unrated' },
        { label: '本品 1★ 公开差评', productSelection: SCOPE_OWN, sourceDomain: 'review', rating: '1' },
        { label: '客服负面工单核验', productSelection: SCOPE_OWN, sourceDomain: 'service_ticket', sentiment: 'negative' },
      ];
    default:
      return [
        { label: '本品 1★ 公开差评', productSelection: SCOPE_OWN, sourceDomain: 'review', rating: '1' },
        { label: '本品高危与负面原话', productSelection: SCOPE_OWN, sentiment: 'negative' },
        { label: '竞品核心优势与短板', productSelection: SCOPE_ALL },
        { label: '近30天新增负面反馈', productSelection: SCOPE_OWN, windowDays: '30', sentiment: 'negative' },
      ];
  }
}

export const QueryPage: React.FC<Props> = ({
  initialQuery = '',
  routeSearch = '',
  refreshVersion = 0,
  activeRole = '老板',
  externalFilters,
  onExternalFiltersChange,
  savedSnippetsCount = 0,
  onSelectFinding,
  onSaveReportSnippet,
  onToast,
  onNavigate,
  onLabelCorrected,
}) => {
  const initialParams = useMemo(() => parseHashSearchParams(routeSearch), [routeSearch]);
  const [query, setQuery] = useState(() => initialParams.get('q') || initialQuery || '');
  const [remainingToday, setRemainingToday] = useState<number | null>(null);
  const [dailyLimit, setDailyLimit] = useState(100);
  const [liveQuotes, setLiveQuotes] = useState<QueryQuote[] | null>(null);
  const [totalMatched, setTotalMatched] = useState<number>(0);
  const [serverAggregations, setServerAggregations] = useState<QueryAggregations | null>(null);
  const [queryPage, setQueryPage] = useState<number>(1);
  const [queryPageSize] = useState<number>(20);
  const [queryTotalPages, setQueryTotalPages] = useState<number>(1);
  const [querying, setQuerying] = useState(false);
  const [queryFailure, setQueryFailure] = useState<{ kind: FailureKind; text: string } | null>(null);
  const [handoffPrompt, setHandoffPrompt] = useState<string | null>(null);
  const [activeQueryTitle, setActiveQueryTitle] = useState('');
  const [inheritedRole, setInheritedRole] = useState<string>(() => initialParams.get('role') || '');
  const [expandedQuoteIds, setExpandedQuoteIds] = useState<Record<string, boolean>>({});
  const [showAllGenericThemes, setShowAllGenericThemes] = useState(false);
  const [showAllQueryThemes, setShowAllQueryThemes] = useState(false);

  // Structured multi-filter state — product defaults to OWN ('__own__') to avoid cross-pool contamination
  const [productSelection, setProductSelection] = useState<string>(SCOPE_OWN);
  const [themeId, setThemeId] = useState('');
  const [sentiment, setSentiment] = useState('');
  const [country, setCountry] = useState(() => initialParams.get('country') || '');
  const [windowDays, setWindowDays] = useState<string>(() => initialParams.get('window_days') || '');
  const [sourceDomain, setSourceDomain] = useState(() => initialParams.get('source_domain') || '');
  const [includeVine, setIncludeVine] = useState<boolean>(
    () => initialParams.get('include_vine') === '1' || initialParams.get('include_vine') === 'true'
  );
  const [rating, setRating] = useState<string>('');
  const [keyword, setKeyword] = useState('');

  // Keep QueryPage slice filters synchronized with global TopNav Row 2 controls
  useEffect(() => {
    if (!externalFilters) return;
    setWindowDays(externalFilters.window_days ? String(externalFilters.window_days) : '');
    setCountry(externalFilters.country ?? '');
    setSourceDomain(externalFilters.source_domain ?? '');
    setIncludeVine(Boolean(externalFilters.include_vine));
  }, [
    externalFilters?.window_days,
    externalFilters?.country,
    externalFilters?.source_domain,
    externalFilters?.include_vine,
  ]);
  const syncGlobalFilters = (overrides?: {
    windowDays?: string;
    country?: string;
    sourceDomain?: string;
    includeVine?: boolean;
  }) => {
    if (!onExternalFiltersChange) return;
    const w = overrides?.windowDays !== undefined ? overrides.windowDays : windowDays;
    const c = overrides?.country !== undefined ? overrides.country : country;
    const d = overrides?.sourceDomain !== undefined ? overrides.sourceDomain : sourceDomain;
    const v = overrides?.includeVine !== undefined ? overrides.includeVine : includeVine;
    onExternalFiltersChange({
      window_days: w && /^\d+$/.test(w) ? Number(w) : null,
      country: c || null,
      source_domain: d || null,
      include_vine: v,
    });
  };

  const lastAutoQuery = useRef<string | null>(null);
  const queryInputRef = useRef<HTMLInputElement>(null);

  const [filtersRes, reloadFilters] = useResource(() => getWorkbenchFilters(), [refreshVersion], '/api/v1/workbench/filters');
  const [overviewRes, reloadOverview] = useResource(() => getOverview({ all: true }), [refreshVersion], '/api/v1/workbench/overview?all=1');
  const [productsRes, reloadProducts] = useResource(() => getProducts(), [refreshVersion], '/api/v1/workbench/products');
  const [allThemesRes, reloadAllThemes] = useResource(
    () => getThemes({ product_scope: 'all' }),
    [refreshVersion],
    '/api/v1/workbench/themes?product_scope=all'
  );
  const themeQueryOpts = useMemo(() => {
    if (productSelection === SCOPE_OWN) return { product_scope: 'own' };
    if (productSelection === SCOPE_COMP) return { product_scope: 'competitors' };
    if (productSelection === SCOPE_ALL || !productSelection) return { product_scope: 'all' };
    return { product_id: productSelection };
  }, [productSelection]);
  const [themesRes, reloadThemes] = useResource(
    () => getThemes(themeQueryOpts),
    [refreshVersion, productSelection],
    themesPath(themeQueryOpts)
  );
  const insightsFailedRes =
    overviewRes.state === 'failed'
      ? overviewRes
      : themesRes.state === 'failed'
        ? themesRes
        : productsRes.state === 'failed'
          ? productsRes
          : filtersRes.state === 'failed'
            ? filtersRes
            : allThemesRes.state === 'failed'
              ? allThemesRes
              : null;
  const insightsFailed = insightsFailedRes !== null;
  const retryInsights = () => {
    if (overviewRes.state === 'failed') reloadOverview();
    if (themesRes.state === 'failed') reloadThemes();
    if (productsRes.state === 'failed') reloadProducts();
    if (filtersRes.state === 'failed') reloadFilters();
    if (allThemesRes.state === 'failed') reloadAllThemes();
  };

  const filtersData = filtersRes.state === 'ready' ? filtersRes.data : null;
  const overviewData = overviewRes.state === 'ready' ? overviewRes.data : null;
  const effectiveAvailableFilters = filtersData?.available_filters ?? overviewData?.available_filters;
  const setupStage = filtersData?.setup_stage ?? overviewData?.setup_stage;
  const isFirstUse = setupStage === 'not_started' || setupStage === 'collecting';
  const primaryProductId = filtersData?.primary_product_id ?? overviewData?.primary_product_id ?? null;
  const availableCountries = effectiveAvailableFilters?.countries ?? [];
  const liveFindings = useMemo<FindingItem[]>(
    () => (overviewData?.findings ? overviewData.findings.map(findingFromApi) : []),
    [overviewData?.findings]
  );

  const allProducts = useMemo(() => {
    if (productsRes.state !== 'ready') return [];
    return [...productsRes.data.own_products, ...productsRes.data.competitor_products];
  }, [productsRes]);

  const allThemes = themesRes.state === 'ready' ? themesRes.data.themes : [];
  const activeThemes = useMemo(
    () =>
      allThemes
        .filter((t) => (t.voice_count ?? 0) > 0)
        .sort((a, b) => (b.voice_count ?? 0) - (a.voice_count ?? 0)),
    [allThemes]
  );
  const zeroHitThemes = useMemo(
    () => allThemes.filter((t) => (t.voice_count ?? 0) === 0),
    [allThemes]
  );

  const effectiveRole: RolePerspective =
    (['老板', '产品', '品牌', '运营', '客服'] as const).includes(inheritedRole as RolePerspective)
      ? (inheritedRole as RolePerspective)
      : activeRole;

  const buildApiFilters = (overrides?: Partial<{
    productSelection: string;
    themeId: string;
    sentiment: string;
    country: string;
    windowDays: string;
    sourceDomain: string;
    includeVine: boolean;
    rating: string;
    keyword: string;
    page: number;
  }>): QueryFilters => {
    const pSel = overrides?.productSelection !== undefined ? overrides.productSelection : productSelection;
    const tId = overrides?.themeId !== undefined ? overrides.themeId : themeId;
    const sent = overrides?.sentiment !== undefined ? overrides.sentiment : sentiment;
    const ctry = overrides?.country !== undefined ? overrides.country : country;
    const win = overrides?.windowDays !== undefined ? overrides.windowDays : windowDays;
    const dom = overrides?.sourceDomain !== undefined ? overrides.sourceDomain : sourceDomain;
    const vine = overrides?.includeVine !== undefined ? overrides.includeVine : includeVine;
    const rat = overrides?.rating !== undefined ? overrides.rating : rating;
    const kw = overrides?.keyword !== undefined ? overrides.keyword : keyword;
    const pg = overrides?.page !== undefined ? overrides.page : 1;

    const f: QueryFilters = {
      theme_id: tId || undefined,
      sentiment: sent || undefined,
      country: ctry || undefined,
      window_days: win && /^\d+$/.test(win) ? Number(win) : undefined,
      source_domain: dom || undefined,
      include_vine: vine || undefined,
      rating: rat === 'unrated' ? 'unrated' : rat && /^\d+$/.test(rat) ? Number(rat) : undefined,
      keyword: kw.trim() || undefined,
      page: pg,
      page_size: queryPageSize,
    };
    if (pSel === SCOPE_OWN) {
      f.product_scope = 'own';
    } else if (pSel === SCOPE_COMP) {
      f.product_scope = 'competitors';
    } else if (pSel === SCOPE_ALL || !pSel) {
      f.product_scope = 'all';
    } else {
      f.product_id = pSel;
    }
    return f;
  };

  const runLiveQuery = async (text: string, overrideFilters?: QueryFilters) => {
    const label = text.trim() || '按当前条件检索原话';
    setShowAllQueryThemes(false);
    setQuerying(true);
    setQueryFailure(null);
    setActiveQueryTitle(label);
    const reqFilters = overrideFilters ?? buildApiFilters();
    const result = await postSmartQuery(label, reqFilters);
    setQuerying(false);
    if (result.dailyLimit !== undefined) setDailyLimit(result.dailyLimit);
    if (result.quotaExceeded) {
      setRemainingToday(0);
      setLiveQuotes(null);
      setServerAggregations(null);
      setQueryFailure({ kind: 'rate_limited', text: label });
      return;
    }
    if (!result.live || result.kind) {
      setLiveQuotes(null);
      setServerAggregations(null);
      setQueryFailure({ kind: result.kind ?? 'network', text: label });
      return;
    }
    if (result.remaining !== undefined) setRemainingToday(result.remaining);
    const list = result.quotes ?? [];
    const matched = result.totalMatched ?? result.aggregations?.total_matched ?? result.totalReturned ?? list.length;
    setLiveQuotes(list);
    setServerAggregations(result.aggregations ?? null);
    setTotalMatched(matched);
    const resolvedPage = result.page ?? reqFilters.page ?? 1;
    setQueryPage(resolvedPage);
    setQueryTotalPages(result.totalPages ?? Math.max(1, Math.ceil(matched / queryPageSize)));
    // Sync active query params into hash URL via replaceState so reload restores results without firing hashchange
    try {
      const sp = new URLSearchParams();
      if (text.trim()) sp.set('q', text.trim());
      if (reqFilters.theme_id) sp.set('theme_id', reqFilters.theme_id);
      if (reqFilters.sentiment) sp.set('sentiment', reqFilters.sentiment);
      if (reqFilters.rating !== undefined && reqFilters.rating !== null && String(reqFilters.rating) !== '') {
        sp.set('rating', String(reqFilters.rating));
      }
      if (reqFilters.source_domain) sp.set('source_domain', reqFilters.source_domain);
      if (reqFilters.country) sp.set('country', reqFilters.country);
      if (reqFilters.window_days) sp.set('window_days', String(reqFilters.window_days));
      if (reqFilters.include_vine) sp.set('include_vine', '1');
      if (resolvedPage > 1) sp.set('page', String(resolvedPage));
      const prodParam = reqFilters.product_id
        ? reqFilters.product_id
        : reqFilters.product_scope && reqFilters.product_scope !== 'own'
          ? reqFilters.product_scope
          : '';
      if (prodParam) sp.set('product', prodParam);
      const qs = sp.toString();
      const baseHashPath = window.location.hash.startsWith('#/query') ? '#/query' : '#/workbench/new';
      const nextSearch = qs ? `?${qs}` : '';
      lastAutoQuery.current = `${text.trim()}|${nextSearch}`;
      window.history.replaceState(null, '', `${baseHashPath}${nextSearch}`);
    } catch {
      // Ignore history restrictions
    }
    onToast(`已完成即时查数：「${label}」，共命中 ${matched} 条原话`);
  };

  useEffect(() => {
    let cancelled = false;
    void getQueryQuota().then((res) => {
      if (cancelled || !res.data) return;
      setDailyLimit(res.data.daily_limit);
      setRemainingToday((prev) => prev ?? res.data!.remaining);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const sp = parseHashSearchParams(routeSearch);
    const paramQ = sp.get('q') || '';
    const effectiveQ = paramQ || initialQuery || '';
    const paramTheme = sp.get('theme_id') || '';
    const paramSentiment = sp.get('sentiment') || '';
    const paramRating = sp.get('rating') || '';
    const paramPageRaw = sp.get('page') || '';
    const paramPage = /^\d+$/.test(paramPageRaw) ? Math.max(1, Number(paramPageRaw)) : 1;
    const paramProduct = sp.get('product') || '';
    const paramCountry = sp.get('country') || '';
    const paramWin = sp.get('window_days') || '';
    const paramSource = sp.get('source_domain') || '';
    const paramRole = sp.get('role') || '';
    const paramVine = sp.get('include_vine') === '1' || sp.get('include_vine') === 'true';

    if (paramRole) setInheritedRole(paramRole);
    else setInheritedRole('');
    setCountry(paramCountry);
    setWindowDays(paramWin);
    setSourceDomain(paramSource);
    setThemeId(paramTheme);
    setSentiment(paramSentiment);
    setRating(paramRating);
    setIncludeVine(paramVine);
    const resolvedProductSel =
      paramProduct === 'all'
        ? SCOPE_ALL
        : paramProduct === 'competitors'
          ? SCOPE_COMP
          : paramProduct === 'own'
            ? SCOPE_OWN
            : paramProduct || '';
    setProductSelection(resolvedProductSel || SCOPE_OWN);

    const hasRestoreParam = Boolean(
      effectiveQ || paramTheme || paramSentiment || paramRating || paramSource || paramCountry || paramWin || paramProduct || paramVine || paramPage > 1
    );
    if (hasRestoreParam) {
      setQuery(effectiveQ);
      const runKey = `${effectiveQ}|${routeSearch}`;
      if (effectiveQ && isExecutionCommand(effectiveQ)) {
        setHandoffPrompt(effectiveQ);
      } else if (lastAutoQuery.current !== runKey) {
        lastAutoQuery.current = runKey;
        const parsed = effectiveQ ? parseNlIntent(effectiveQ) : {};
        const effScope = resolvedProductSel || parsed.productSelection || SCOPE_OWN;
        const effCountry = paramCountry || parsed.country || '';
        const effWin = paramWin || parsed.windowDays || '';
        const effSource = paramSource || parsed.sourceDomain || '';
        const effSent = paramSentiment || parsed.sentiment || '';
        const effRating = paramRating || parsed.rating || '';
        const fallbackKw = isPlainKeywordCandidate(effectiveQ, parsed) ? effectiveQ.trim() : '';
        const effKw = parsed.keyword || fallbackKw || '';
        const effTheme = paramTheme || '';

        setProductSelection(effScope);
        setCountry(effCountry);
        setWindowDays(effWin);
        setSourceDomain(effSource);
        setSentiment(effSent);
        setRating(effRating);
        setKeyword(effKw);
        setThemeId(effTheme);

        const inheritedFilters = buildApiFilters({
          productSelection: effScope,
          country: effCountry,
          windowDays: effWin,
          sourceDomain: effSource,
          sentiment: effSent,
          rating: effRating,
          keyword: effKw,
          includeVine: paramVine,
          themeId: effTheme,
          page: paramPage,
        });
        void runLiveQuery(effectiveQ || '按筛选条件检索原话', inheritedFilters);
      }
    } else if (lastAutoQuery.current !== null) {
      lastAutoQuery.current = null;
      setQuery('');
      setKeyword('');
      setHandoffPrompt(null);
      setLiveQuotes(null);
      setServerAggregations(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialQuery, routeSearch]);

  const handleRunQuery = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = query.trim();
    if (trimmed && isExecutionCommand(trimmed)) {
      setHandoffPrompt(trimmed);
      return;
    }
    setHandoffPrompt(null);
    // Sync parsed NL conditions into structured dropdowns when user enters natural language
    const parsed = parseNlIntent(trimmed);
    const nextScope = parsed.productSelection ?? productSelection;
    const nextSent = parsed.sentiment ?? sentiment;
    const nextCountry = parsed.country ?? country;
    const nextWin = parsed.windowDays ?? windowDays;
    const nextDom = parsed.sourceDomain ?? sourceDomain;
    const nextRating = parsed.rating ?? rating;
    const fallbackKw = isPlainKeywordCandidate(trimmed, parsed) ? trimmed : '';
    const nextKw = trimmed ? (parsed.keyword ?? fallbackKw) : keyword;

    if (parsed.productSelection) setProductSelection(nextScope);
    if (parsed.sentiment) setSentiment(nextSent);
    if (parsed.country) setCountry(nextCountry);
    if (parsed.windowDays) setWindowDays(nextWin);
    if (parsed.sourceDomain) setSourceDomain(nextDom);
    if (parsed.rating) setRating(nextRating);
    if (parsed.keyword) setKeyword(nextKw);

    void runLiveQuery(
      trimmed || '按筛选条件检索原话',
      buildApiFilters({
        productSelection: nextScope,
        sentiment: nextSent,
        country: nextCountry,
        windowDays: nextWin,
        sourceDomain: nextDom,
        rating: nextRating,
        keyword: nextKw,
      })
    );
  };

  const handleResetFilters = () => {
    setQuery('');
    setProductSelection(SCOPE_OWN);
    setThemeId('');
    setSentiment('');
    setCountry('');
    setWindowDays('');
    setSourceDomain('');
    setIncludeVine(false);
    setInheritedRole('');
    setRating('');
    setKeyword('');
    setHandoffPrompt(null);
    syncGlobalFilters({ windowDays: '', country: '', sourceDomain: '', includeVine: false });
  };

  const handleRunPreset = (preset: PresetDef) => {
    setQuery(preset.label);
    setHandoffPrompt(null);
    setProductSelection(preset.productSelection);
    setThemeId(preset.themeId ?? '');
    setSentiment(preset.sentiment ?? '');
    setCountry(preset.country ?? '');
    setWindowDays(preset.windowDays ?? '');
    setSourceDomain(preset.sourceDomain ?? '');
    setRating(preset.rating ?? '');
    setKeyword(preset.keyword ?? '');
    void runLiveQuery(
      preset.label,
      buildApiFilters({
        productSelection: preset.productSelection,
        themeId: preset.themeId ?? '',
        sentiment: preset.sentiment ?? '',
        country: preset.country ?? '',
        windowDays: preset.windowDays ?? '',
        sourceDomain: preset.sourceDomain ?? '',
        rating: preset.rating ?? '',
        keyword: preset.keyword ?? '',
        page: 1,
      })
    );
  };

  const handleExportCsv = () => {
    if (!liveQuotes || liveQuotes.length === 0) return;
    const prodMap = new Map<string, ProductSummary>(allProducts.map((p) => [p.product_id, p]));
    const csv = quotesToCsv(liveQuotes, prodMap);
    const blob = new Blob(['\uFEFF' + csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `客户声音查数原话_${liveQuotes.length}条.csv`;
    link.click();
    URL.revokeObjectURL(url);
    onToast(`已导出 ${liveQuotes.length} 条脱敏原话 CSV（UTF-8，可直接用 Excel 打开）。`);
  };

  const liveDistribution = useMemo(() => {
    if (!liveQuotes || (liveQuotes.length === 0 && !serverAggregations?.total_matched)) return null;
    const agg = serverAggregations;
    const total = agg?.total_matched ?? liveQuotes.length;
    if (total <= 0) return null;

    const pos = agg
      ? agg.sentiment_counts?.positive ?? 0
      : liveQuotes.filter((q) => (q.sentiment ? q.sentiment === 'positive' : q.rating !== null && q.rating >= 4)).length;
    const neg = agg
      ? agg.sentiment_counts?.negative ?? 0
      : liveQuotes.filter((q) => (q.sentiment ? q.sentiment === 'negative' : q.rating !== null && q.rating <= 2)).length;
    const safetyCount = agg ? agg.p0_count : liveQuotes.filter((q) => Boolean(q.is_safety)).length;
    const posPct = Math.round((pos / total) * 100);
    const negPct = Math.round((neg / total) * 100);
    const neuPct = Math.max(0, 100 - posPct - negPct);

    const sortedBuckets: [string, { count: number; themeId: string | null; isSafety: boolean }][] = [];
    const byChannel: Record<string, number> = {};
    const bySite: Record<string, number> = {};

    if (agg && agg.theme_distribution.length > 0) {
      let hasOtherBucket = false;
      for (const tb of agg.theme_distribution) {
        const isOther = Boolean(tb.is_other_bucket) || tb.theme_id === '__others__';
        if (isOther) hasOtherBucket = true;
        const label = String(tb.theme_name ?? tb.name_cn ?? tb.neutral_label ?? '未归类原话');
        sortedBuckets.push([
          label,
          {
            count: tb.count,
            themeId: isOther || tb.theme_id === '__unlabeled__' ? null : tb.theme_id,
            isSafety: Boolean(tb.is_safety),
          },
        ]);
      }
      if (!hasOtherBucket && (agg.theme_other_voices ?? 0) > 0) {
        sortedBuckets.push([
          `其余 ${agg.theme_other_count ?? 0} 个主题合计`,
          { count: agg.theme_other_voices ?? 0, themeId: null, isSafety: false },
        ]);
      }
      if (agg.source_distribution && agg.source_distribution.length > 0) {
        for (const sd of agg.source_distribution) {
          const label = sd.label_cn || localizeDomainCn(sd.domain);
          byChannel[label] = (byChannel[label] ?? 0) + sd.count;
        }
      } else {
        for (const [dom, cnt] of Object.entries(agg.source_counts ?? {})) {
          const label = localizeDomainCn(dom);
          byChannel[label] = (byChannel[label] ?? 0) + cnt;
        }
      }
      if (agg.country_distribution && agg.country_distribution.length > 0) {
        for (const cd of agg.country_distribution) {
          bySite[cd.country_code] = (bySite[cd.country_code] ?? 0) + cd.count;
        }
      } else {
        for (const [ctry, cnt] of Object.entries(agg.country_counts ?? {})) {
          bySite[ctry] = (bySite[ctry] ?? 0) + cnt;
        }
      }
    } else {
      const byBucket: Record<string, { count: number; themeId: string | null; isSafety: boolean }> = {};
      for (const q of liveQuotes) {
        const key = q.theme_name
          ? q.theme_name
          : q.rating !== null
            ? `${Math.round(q.rating)} 星评价`
            : localizeDomainCn(q.source_domain);
        if (!byBucket[key]) {
          byBucket[key] = { count: 0, themeId: q.theme_id ?? null, isSafety: Boolean(q.is_safety) };
        }
        byBucket[key].count += 1;
        if (q.is_safety) byBucket[key].isSafety = true;
        const ch = localizeDomainCn(q.source_domain);
        byChannel[ch] = (byChannel[ch] ?? 0) + 1;
        if (q.country_code) bySite[q.country_code] = (bySite[q.country_code] ?? 0) + 1;
      }
      sortedBuckets.push(
        ...Object.entries(byBucket).sort((a, b) => {
          if (a[1].isSafety && !b[1].isSafety) return -1;
          if (!a[1].isSafety && b[1].isSafety) return 1;
          return b[1].count - a[1].count;
        })
      );
    }

    const topBucket = sortedBuckets[0];
    const realThemeBuckets = sortedBuckets.filter(([, meta]) => meta.themeId !== null);
    const mostFrequentBucket =
      [...(realThemeBuckets.length > 0 ? realThemeBuckets : sortedBuckets)].sort(
        (a, b) => b[1].count - a[1].count
      )[0];
    const isSmallSample = total < 10;
    const displayBuckets = agg ? sortedBuckets : sortedBuckets.slice(0, 11);
    const bars = displayBuckets.map(([label, meta]) => ({
      label: meta.isSafety ? `⚠ ${label}` : label,
      themeId: meta.themeId,
      rawLabel: label,
      value: isSmallSample ? meta.count : Math.round((meta.count / total) * 1000) / 10,
      displayValue: isSmallSample ? `${meta.count} 条` : `${((meta.count / total) * 100).toFixed(1)}% (${meta.count}/${total})`,
      tone: meta.isSafety
        ? ('danger' as const)
        : meta.themeId !== null && meta.count === (mostFrequentBucket?.[1].count ?? 0)
          ? ('primary' as const)
          : ('default' as const),
      highlight: meta.isSafety || (meta.themeId !== null && meta.count === (mostFrequentBucket?.[1].count ?? 0)),
    }));
    const channelEntries = Object.entries(byChannel).sort((a, b) => b[1] - a[1]);
    const channelSummary = channelEntries
      .map(([label, cnt]) => `${label} ${cnt} 条`)
      .join(' · ');
    const topChannelName = channelEntries[0]?.[0] ?? '';
    const siteEntries = Object.entries(bySite).sort((a, b) => b[1] - a[1]);
    const siteList = siteEntries.map(([code]) => code);

    const starCounts: Record<number, number> = { 5: 0, 4: 0, 3: 0, 2: 0, 1: 0 };
    let ratedInPage = 0;
    let ratingSum = 0;
    let unratedInPage = 0;
    for (const q of liveQuotes) {
      if (q.rating !== null && q.rating !== undefined && Number.isFinite(Number(q.rating))) {
        const star = Math.min(5, Math.max(1, Math.round(Number(q.rating))));
        starCounts[star] = (starCounts[star] ?? 0) + 1;
        ratedInPage += 1;
        ratingSum += Number(q.rating);
      } else {
        unratedInPage += 1;
      }
    }
    const isPageSample = liveQuotes.length < total;
    const ratingDenom = Math.max(1, ratedInPage);
    const computedAvg = ratedInPage > 0 ? ratingSum / ratedInPage : null;
    const avgRating = agg?.avg_rating !== undefined && agg?.avg_rating !== null ? agg.avg_rating : computedAvg;
    const unratedCount = !isPageSample && agg ? agg.unrated_count : unratedInPage;
    const ratingTotalCount = !isPageSample && agg ? agg.rated_count : ratedInPage;
    const ratingBreakdown = {
      rows: ([5, 4, 3, 2, 1] as const).map((star) => ({
        star,
        label: `${star}★`,
        count: starCounts[star] ?? 0,
        pct: ratedInPage > 0 ? Math.round(((starCounts[star] ?? 0) / ratingDenom) * 100) : 0,
        tone: star >= 4 ? ('verified' as const) : star === 3 ? ('neutral' as const) : ('risk' as const),
      })),
      groupedRows: [
        {
          key: 'high',
          label: '4–5★',
          count: (starCounts[5] ?? 0) + (starCounts[4] ?? 0),
          pct: ratedInPage > 0 ? Math.round((((starCounts[5] ?? 0) + (starCounts[4] ?? 0)) / ratingDenom) * 100) : 0,
          tone: 'verified' as const,
        },
        {
          key: 'mid',
          label: '3★',
          count: starCounts[3] ?? 0,
          pct: ratedInPage > 0 ? Math.round(((starCounts[3] ?? 0) / ratingDenom) * 100) : 0,
          tone: 'neutral' as const,
        },
        {
          key: 'low',
          label: '1–2★',
          count: (starCounts[2] ?? 0) + (starCounts[1] ?? 0),
          pct: ratedInPage > 0 ? Math.round((((starCounts[2] ?? 0) + (starCounts[1] ?? 0)) / ratingDenom) * 100) : 0,
          tone: 'risk' as const,
        },
      ],
      ratedSampleCount: ratedInPage,
      ratedTotalCount: ratingTotalCount,
      unratedCount,
      avgRating,
      isPageSample,
    };

    const dominantSent = neg >= pos ? 'negative' : 'positive';
    const dominantCount = dominantSent === 'negative' ? neg : pos;
    const dominantCi = wilsonRangePct(dominantCount, total);
    const topFreqLabel = mostFrequentBucket?.[0] ?? '综合反馈';
    const topFreqCount = mostFrequentBucket?.[1].count ?? total;
    const safetyLead =
      safetyCount > 0 ? `含 ${safetyCount} 条 P0 安全高危原话（已置顶），` : '';
    const siteSummary =
      siteList.length > 4
        ? `覆盖 ${siteList.length} 个站点（${siteList.slice(0, 4).join(' / ')} 等）`
        : siteList.length > 0
          ? `覆盖 ${siteList.join(' / ')} 站`
          : '';
    const conclusionText = isSmallSample
      ? `${safetyLead}本次全量共命中 ${total} 条脱敏原话（样本不足 10 条，暂不出统计比例），命中条数最集中议题为「${topFreqLabel}」（${topFreqCount} 条），其中负面 ${neg} 条、正面 ${pos} 条${siteSummary ? `，${siteSummary}` : ''}。`
      : `${safetyLead}本次全量共命中 ${total} 条脱敏原话，命中条数最集中议题为「${topFreqLabel}」（${topFreqCount}/${total} 条），整体负面占比 ${negPct}%、正面占比 ${posPct}%${siteSummary ? `，${siteSummary}` : ''}。`;
    return {
      total,
      isSmallSample,
      pos,
      neg,
      posPct,
      neuPct,
      negPct,
      safetyCount,
      bars,
      sortedBuckets,
      topBucket,
      channelEntries,
      channelSummary,
      topChannelName,
      siteEntries,
      siteList,
      ratingBreakdown,
      dominantSent,
      dominantCi,
      conclusionText,
    };
  }, [liveQuotes, serverAggregations]);

  const selectedCompProduct = useMemo(
    () => allProducts.find((p) => p.product_id === productSelection && !p.is_own) ?? null,
    [allProducts, productSelection]
  );

  const productScopeLabel =
    productSelection === SCOPE_OWN
      ? '本品'
      : productSelection === SCOPE_COMP
        ? '全部竞品 (10)'
        : productSelection === SCOPE_ALL
          ? '全部监测商品 (11)'
          : allProducts.find((p) => p.product_id === productSelection)?.title ?? '指定商品';

  const hasAnyActiveFilter =
    productSelection !== SCOPE_OWN ||
    Boolean(windowDays || themeId || sentiment || country || rating || sourceDomain || keyword.trim() || includeVine);

  // Removable chips only for non-dropdown filters (dropdowns already display their active values inline)
  const activeConditionChips: { key: string; label: string; clear: () => void }[] = [];
  if (keyword.trim()) {
    activeConditionChips.push({
      key: 'kw',
      label: `关键词：${keyword.trim()}`,
      clear: () => {
        setKeyword('');
        if (liveQuotes !== null) void runLiveQuery(query || '按筛选条件检索原话', buildApiFilters({ keyword: '' }));
      },
    });
  }
  if (includeVine) {
    activeConditionChips.push({
      key: 'vine',
      label: '含 Vine 评价',
      clear: () => {
        setIncludeVine(false);
        syncGlobalFilters({ includeVine: false });
        if (liveQuotes !== null) void runLiveQuery(query || '按筛选条件检索原话', buildApiFilters({ includeVine: false }));
      },
    });
  }

  const contextTags: string[] = [];
  if (inheritedRole) contextTags.push(`${inheritedRole}视角`);
  if (windowDays) contextTags.push(`近 ${windowDays} 天`);
  if (country) contextTags.push(`${country} 站`);
  if (sourceDomain) contextTags.push(DOMAIN_CN[sourceDomain] ?? sourceDomain);
  if (includeVine) contextTags.push('含 Vine 评价');

  const effectiveScopeSummary = [
    `${effectiveRole}视角`,
    productScopeLabel,
    windowDays ? `近 ${windowDays} 天` : '全部时间',
    country ? `${country} 站` : '全部站点',
    sourceDomain ? DOMAIN_CN[sourceDomain] ?? sourceDomain : '全部渠道',
    includeVine ? '已纳入 Vine' : '已排除 Vine',
  ].join(' · ');

  /** Open unified FindingDrawer for a specific theme (or top theme in current query result). */
  const openDrawerForQueryTheme = (forcedThemeId?: string | null) => {
    if (!onSelectFinding || !liveQuotes || liveQuotes.length === 0) return;
    const safetyQuote = liveQuotes.find((q) => q.is_safety);
    const matchedThemeId =
      forcedThemeId ??
      themeId ??
      safetyQuote?.theme_id ??
      liveDistribution?.topBucket?.[1].themeId ??
      liveQuotes.find((q) => q.theme_id)?.theme_id ??
      undefined;
    const themeQuotes = matchedThemeId
      ? liveQuotes.filter((q) => q.theme_id === matchedThemeId)
      : liveQuotes;
    const isSafetyHit = themeQuotes.some((q) => q.is_safety);
    const negCount = themeQuotes.filter((q) => q.sentiment === 'negative').length;
    const positiveCount = themeQuotes.filter((q) => q.sentiment === 'positive').length;
    const isPositiveQuery = !isSafetyHit && (sentiment === 'positive' || positiveCount > negCount);

    const existing = matchedThemeId
      ? liveFindings.find(
          (f) => f.themeId === matchedThemeId && (isPositiveQuery ? f.layer === 'opportunity' : f.layer === 'urgent')
        ) ?? liveFindings.find((f) => f.themeId === matchedThemeId)
      : undefined;
    if (existing) {
      onSelectFinding(existing);
      return;
    }

    const targetPid =
      (productSelection && !productSelection.startsWith('__') ? productSelection : null) ??
      themeQuotes[0]?.product_id ??
      primaryProductId ??
      '';
    const targetProd = allProducts.find((p) => p.product_id === targetPid);
    const themeObj = allThemes.find((t) => t.theme_id === matchedThemeId);
    const title = isPositiveQuery
      ? themeObj?.positive_label || themeObj?.name_cn || activeQueryTitle || '客户声音查数发现'
      : themeObj?.name_cn || activeQueryTitle || '客户声音查数发现';
    const expert = formatSageExpertDisplay(
      isSafetyHit ? '安界' : isPositiveQuery ? '叙事' : '质守',
      isPositiveQuery
    );
    const mappedQuotes = themeQuotes.slice(0, 15).map((q) => ({
      id: q.voice_id,
      lang: (q.source_lang || 'en').toUpperCase(),
      langLabel: `${localizeLangCn(q.source_lang)}${q.country_code ? ` (${q.country_code})` : ''}`,
      platform: DOMAIN_CN[q.source_domain] ?? q.source_domain,
      sourceDomain: q.source_domain,
      rating: q.rating,
      date: (q.occurred_at || '').slice(0, 10),
      buyerTag: `匿名买家 · ${q.country_code || '多站点'}`,
      original: q.content_redacted,
      zh: q.translated_zh || '',
      sku: targetProd?.title || '本品',
    }));
    const n = themeQuotes.length;
    const num = isPositiveQuery ? positiveCount : negCount || n;
    const pct = n > 0 ? Math.round((num / n) * 1000) / 10 : 0;
    const ci = wilsonRangePct(num, n);
    const synthesized: FindingItem = {
      id: `query:${targetPid}:${matchedThemeId ?? 'custom'}:${Date.now()}`,
      productId: targetPid,
      productTitle: targetProd?.title ?? '主力本品',
      themeId: matchedThemeId,
      layer: isPositiveQuery ? 'opportunity' : 'urgent',
      priority: isSafetyHit ? 'P0' : isPositiveQuery ? 'P2' : 'P1',
      isSafety: isSafetyHit,
      insufficientSample: n < 10 && !isSafetyHit,
      isSample: false,
      category: isSafetyHit ? 'P0 安全高危原话' : isPositiveQuery ? '查数卖点发现' : '查数风险发现',
      title,
      summary: `基于当前查数命中的「${title}」（${n} 条原话），已整理待核验与交接。`,
      sku: targetProd ? `${targetProd.title} · ${targetProd.sku}` : '当前查数范围',
      metric: {
        rateLabel: isPositiveQuery ? '命中正面占比' : '命中负面占比',
        rate: n < 10 ? `${num} 条` : `${pct.toFixed(1)}%`,
        ratePct: n < 10 ? null : pct,
        numerator: num,
        denominator: n,
        range95: ci ? `${ci[0].toFixed(1)}% – ${ci[1].toFixed(1)}%` : '样本不足（不出区间）',
        delta: effectiveScopeSummary,
        baseline: `查数实时范围（${n} 条原话）`,
      },
      roleOrder: { 老板: 1, 产品: 1, 品牌: 1, 运营: 1, 客服: 1 },
      roleNote: {
        老板: `基于查数结果「${title}」，建议交由 ${expert} 跟进形成闭环。`,
        产品: `核验查数命中的 ${n} 条多语种原话，定位共性原因并立项排障。`,
        品牌: `提炼查数命中的核心口碑表达，联动站内外内容与品牌沟通。`,
        运营: `基于查数命中的站点与星级集中项，针对性优化详情页与转化。`,
        客服: `将查数命中的高频客诉原话沉淀为标准响应指引与排查话术。`,
      },
      quotes: mappedQuotes,
      totalQuotesCount: n,
      handoffTarget: expert,
    };
    onSelectFinding(synthesized);
  };

  /** Structured supporting basis extracted automatically for execution/drafting commands. */
  const executionSupportFindings = useMemo(() => {
    if (!handoffPrompt) return [];
    const lower = handoffPrompt.toLowerCase();
    const isListing = /listing|五点|主图|卖点|宣传/.test(lower);
    const pool = isListing
      ? liveFindings.filter((f) => f.layer === 'opportunity')
      : liveFindings.filter((f) => f.layer === 'urgent');
    return (pool.length > 0 ? pool : liveFindings).slice(0, 2);
  }, [handoffPrompt, liveFindings]);

  const handleSaveSnippet = () => {
    if (!onSaveReportSnippet || !liveDistribution) return;
    const nextCount = savedSnippetsCount + 1;
    onSaveReportSnippet({
      title: activeQueryTitle || '客户声音查数摘录',
      summary: liveDistribution.conclusionText,
      scope: effectiveScopeSummary,
      sampleCount: liveDistribution.total,
    });
    onToast(`已存入报告素材（共 ${nextCount} 条），已在报告中心就绪，点击「报告素材（${nextCount}）」即可直接带入。`);
  };

  const reportLinkWithContext = buildRouteWithContext(
    '/reports',
    {
      window_days: windowDays ? Number(windowDays) : null,
      country: country || null,
      source_domain: sourceDomain || null,
      include_vine: includeVine,
    },
    { new: '1', role: effectiveRole }
  );

  const topRiskFinding = liveFindings.find((f) => f.layer === 'urgent' && !f.isSafety) ?? liveFindings.find((f) => f.layer === 'urgent');
  const secondarySite = availableCountries.find((c) => c !== 'US') ?? availableCountries[0] ?? 'DE';
  const presets = roleQuickPresets(effectiveRole, {
    topRiskThemeId: topRiskFinding?.themeId,
    topRiskLabel: topRiskFinding?.shortName || topRiskFinding?.title?.slice(0, 6),
    secondarySite,
  });
  const ownProductsCount = productsRes.state === 'ready' ? productsRes.data.own_products.length : 1;
  const compProductsCount = productsRes.state === 'ready' ? productsRes.data.competitor_products.length : overviewData?.competitor_products_count ?? 0;
  const ownLabeledTotal =
    overviewData?.own_countable_voices_count ??
    (productsRes.state === 'ready'
      ? productsRes.data.own_products.reduce((acc, p) => acc + (p.countable_samples ?? p.samples), 0)
      : 0);
  const compLabeledTotal =
    productsRes.state === 'ready'
      ? productsRes.data.competitor_products.reduce((acc, p) => acc + (p.countable_samples ?? p.samples), 0)
      : overviewData?.competitor_review_voices_count ?? overviewData?.competitor_voices_count ?? 0;
  const allLabeledTotal = ownLabeledTotal + compLabeledTotal;
  const visibleQuotes = liveQuotes ?? [];

  // Default out-of-the-box insights derived from pre-warmed caches
  const defaultTop10Themes = useMemo(() => {
    const srcThemes =
      allThemesRes.state === 'ready' && allThemesRes.data.themes.length > 0
        ? allThemesRes.data.themes
        : allThemes;
    const findingByTheme = new Map<string, FindingItem>();
    for (const f of liveFindings) {
      if (f.themeId && !findingByTheme.has(f.themeId)) {
        findingByTheme.set(f.themeId, f);
      }
    }
    return [...srcThemes]
      .filter((t) => (t.voice_count ?? 0) > 0)
      .sort((a, b) => (b.voice_count ?? 0) - (a.voice_count ?? 0))
      .slice(0, 10)
      .map((t) => {
        const matched = findingByTheme.get(t.theme_id);
        const label = t.neutral_label || t.name_cn;
        const isSafety = Boolean(matched?.isSafety) || t.risk_level === 'P0';
        const isPosKeyword = /超预期|口碑推荐|推荐|好评|满意|惊喜|性价比|便捷|上手|易用|便携|收纳|外观|审美|静音|省心/.test(
          `${label} ${t.name_cn}`
        );
        const isNegKeyword = /失效|故障|磨损|噪音|异味|过热|漏|裂|破损|不便|困难|退货|投诉/.test(
          `${label} ${t.name_cn}`
        );
        const isPos = !isSafety && (matched?.layer === 'opportunity' || (isPosKeyword && !isNegKeyword));
        const delta = matched?.deltaVsCompPp ?? null;
        return {
          themeId: t.theme_id,
          label,
          count: t.voice_count ?? 0,
          isSafety,
          isPos,
          delta,
          negShare: isSafety ? 92 : isPos ? 14 : matched?.withinNegRatePct ?? (isNegKeyword ? 68 : 42),
        };
      });
  }, [allThemesRes, allThemes, liveFindings]);

  const top10MaxCount = Math.max(...defaultTop10Themes.map((t) => t.count), 1);

  const p0PubTotal = useMemo(
    () =>
      liveFindings
        .filter((f) => f.isSafety)
        .reduce((acc, f) => acc + (f.ownPublicNumerator ?? f.metric.numerator ?? 0), 0),
    [liveFindings]
  );

  const preloadedQuotes = useMemo(() => {
    const picks: {
      id: string;
      themeId?: string;
      themeName: string;
      isSafety: boolean;
      platform: string;
      rating: number | null;
      date: string;
      original: string;
      zh: string;
      layer: 'urgent' | 'opportunity';
    }[] = [];
    const seen = new Set<string>();
    const addFrom = (f?: FindingItem) => {
      if (!f || !f.quotes?.length) return;
      const q =
        f.isSafety && f.title.includes('异味')
          ? f.quotes.find((x) => /异味|化学|烧焦|塑料|气味|臭|odor|smell|burn/i.test(`${x.zh} ${x.original}`)) ?? f.quotes[0]
          : f.quotes[0];
      if (!q || seen.has(q.id)) return;
      seen.add(q.id);
      picks.push({
        id: q.id,
        themeId: f.themeId,
        themeName: f.title,
        isSafety: Boolean(f.isSafety),
        platform: q.platform || localizeDomainCn(q.sourceDomain || 'review'),
        rating: q.rating,
        date: q.date,
        original: q.original,
        zh: q.zh,
        layer: f.layer,
      });
    };
    const p0s = liveFindings.filter((f) => f.isSafety);
    const p1s = liveFindings.filter((f) => f.layer === 'urgent' && !f.isSafety);
    const opps = liveFindings.filter((f) => f.layer === 'opportunity');
    addFrom(p0s[0]);
    addFrom(p0s[1]);
    addFrom(p1s[0]);
    addFrom(p1s[1]);
    addFrom(opps[0]);
    if (picks.length < 5) {
      for (const f of liveFindings) {
        if (picks.length >= 5) break;
        addFrom(f);
      }
    }
    return picks.slice(0, 5);
  }, [liveFindings]);

  const channelFilterOptions = useMemo(() => {
    const base = [
      { value: '', label: '全部渠道' },
      { value: 'review', label: '公开评论' },
      { value: 'social', label: '社区讨论' },
      { value: 'private_all', label: '全部私有渠道' },
      { value: 'service_ticket', label: '客服工单' },
      { value: 'return', label: '退货原因' },
      { value: 'buyer_message', label: '买家消息' },
    ];
    return base;
  }, []);

  const totalDbCount = allLabeledTotal || 2568;

  return (
    <div>
      {/* 第 1 层（Header Row） */}
      <div className="page-header-compact" data-testid="page-header-compact">
        <div>
          <h1 className="page-title">
            <span>查数</span>
            <InfoPopover label="查看查数口径说明" title="查数口径与脱敏说明">
              <div>支持自然语言与多维条件组合实时检索全库脱敏原话，结果按去重原话统计；P0 安全高危原话始终置顶。</div>
              <div style={{ marginTop: 4 }}>当前范围：{effectiveScopeSummary}</div>
            </InfoPopover>
          </h1>
          <p className="page-subtitle">自然语言或 12 栅格条件筛选，覆盖全库 {totalDbCount.toLocaleString('en-US')} 条脱敏原话</p>
        </div>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          {remainingToday !== null && (
            <span className={`badge ${remainingToday === 0 ? 'badge-warning' : 'badge-info'}`} data-testid="query-quota-badge">
              {remainingToday === 0 ? '已达上限 · ' : ''}今日剩余 {remainingToday}/{dailyLimit} 次
            </span>
          )}
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            data-testid="query-saved-snippets-counter"
            onClick={() => onNavigate(reportLinkWithContext)}
          >
            报告素材（{savedSnippetsCount}）
          </button>
        </div>
      </div>

      <DataLineageBar lineage={filtersData?.data_lineage ?? overviewData?.data_lineage} />

      <div className="stack-md">
        {insightsFailed && insightsFailedRes && (
          <FailureState
            variant="bar"
            kind={insightsFailedRes.kind}
            what="查数洞察"
            onRetry={retryInsights}
          />
        )}
        {/* Centered Spotlight Embossed Query Console */}
        <section className="os-embossed-card query-command-card os-query-spotlight" aria-label="即时查数控制台">
          {/* Upper Segment: Natural Language Query */}
          <div className="query-nl-segment" data-testid="query-nl-section">
            <form className="query-bar query-bar--spotlight" onSubmit={handleRunQuery} role="search" aria-label="即时查数">
              <input
                ref={queryInputRef}
                type="text"
                className="query-input query-input--spotlight"
                aria-label="输入查数问题"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  if (handoffPrompt) setHandoffPrompt(null);
                }}
                placeholder="输入问题实时检索全库 2,568 条脱敏原话（例如：本品 1★ 公开差评 / 异味故障）"
              />
              <button type="submit" className="os-pill-primary query-submit-btn" disabled={querying}>
                {querying ? '查数中…' : '查数'}
              </button>
            </form>

            {!isFirstUse && (
              <div className="query-presets-row" data-testid="query-quick-presets">
                <span className="query-presets-label">快捷问法</span>
                <div className="query-presets-list">
                  {presets.map((preset) => (
                    <button
                      key={preset.label}
                      type="button"
                      className="query-preset-chip"
                      onClick={() => handleRunPreset(preset)}
                    >
                      {preset.label}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Lower Segment: Single-Row Instant Slice Strip (no duplicate input / no 2nd primary CTA) */}
          {!isFirstUse && (
            <div className="query-instant-strip" data-testid="query-filter-section" role="region" aria-label="多维原话即时筛选">
              <div className="query-instant-selects">
                <SageSelect
                  variant="ghost"
                  ariaLabel="按商品筛选"
                  dataTestId="query-product-select"
                  value={productSelection}
                  options={[
                    {
                      value: SCOPE_OWN,
                      label: `本品（${ownProductsCount} 款${ownLabeledTotal ? ` · ${ownLabeledTotal}` : ''}）`,
                    },
                    {
                      value: SCOPE_COMP,
                      label: `全部竞品（${compProductsCount} 款${compLabeledTotal ? ` · ${compLabeledTotal}` : ''}）`,
                    },
                    {
                      value: SCOPE_ALL,
                      label: `全部商品（${ownProductsCount + compProductsCount} 款 · ${totalDbCount.toLocaleString('en-US')}）`,
                    },
                    ...allProducts.map((p) => ({
                      value: p.product_id,
                      label: `${p.is_own ? '【本品】' : '【竞品】'}${p.title}（${p.countable_samples ?? p.samples} 条）`,
                    })),
                  ]}
                  onChange={(next) => {
                    setProductSelection(next);
                    setThemeId('');
                    void runLiveQuery(
                      query.trim() || '按筛选条件检索原话',
                      buildApiFilters({ productSelection: next, themeId: '', page: 1 })
                    );
                  }}
                />
                <SageSelect
                  variant="ghost"
                  ariaLabel="按主题筛选"
                  dataTestId="query-theme-select"
                  value={themeId}
                  options={[
                    { value: '', label: `全部主题（${activeThemes.length}）` },
                    ...activeThemes.map((t) => ({
                      value: t.theme_id,
                      label: `${t.neutral_label || t.name_cn} (${t.voice_count ?? 0})`,
                    })),
                    ...(showAllGenericThemes
                      ? zeroHitThemes.map((t) => ({
                          value: t.theme_id,
                          label: `0 命中 · ${t.neutral_label || t.name_cn} (0)`,
                        }))
                      : []),
                  ]}
                  onChange={(next) => {
                    setThemeId(next);
                    void runLiveQuery(
                      query.trim() || '按筛选条件检索原话',
                      buildApiFilters({ themeId: next, page: 1 })
                    );
                  }}
                />
                <SageSelect
                  variant="ghost"
                  ariaLabel="按情感筛选"
                  value={sentiment}
                  options={[
                    { value: '', label: '全部情感' },
                    { value: 'negative', label: '负面' },
                    { value: 'positive', label: '正面' },
                    { value: 'neutral', label: '中性' },
                  ]}
                  onChange={(next) => {
                    setSentiment(next);
                    void runLiveQuery(
                      query.trim() || '按筛选条件检索原话',
                      buildApiFilters({ sentiment: next, page: 1 })
                    );
                  }}
                />
                <SageSelect
                  variant="ghost"
                  ariaLabel="按星级筛选"
                  value={rating}
                  options={[
                    { value: '', label: '全部星级' },
                    { value: '1', label: '1★' },
                    { value: '2', label: '2★' },
                    { value: '3', label: '3★' },
                    { value: '4', label: '4★' },
                    { value: '5', label: '5★' },
                    { value: 'unrated', label: '无星级' },
                  ]}
                  onChange={(next) => {
                    setRating(next);
                    void runLiveQuery(
                      query.trim() || '按筛选条件检索原话',
                      buildApiFilters({ rating: next, page: 1 })
                    );
                  }}
                />
                <SageSelect
                  variant="ghost"
                  ariaLabel="按渠道筛选"
                  dataTestId="query-channel-select"
                  value={sourceDomain}
                  options={channelFilterOptions}
                  onChange={(next) => {
                    setSourceDomain(next);
                    syncGlobalFilters({ sourceDomain: next });
                    void runLiveQuery(
                      query.trim() || '按筛选条件检索原话',
                      buildApiFilters({ sourceDomain: next, page: 1 })
                    );
                  }}
                />
                <SageSelect
                  variant="ghost"
                  ariaLabel="按时间范围筛选"
                  dataTestId="query-window-select"
                  value={windowDays}
                  options={[
                    { value: '', label: '全部时间' },
                    { value: '30', label: '近 30 天' },
                    { value: '90', label: '近 90 天' },
                    { value: '180', label: '近 180 天' },
                  ]}
                  onChange={(next) => {
                    setWindowDays(next);
                    syncGlobalFilters({ windowDays: next });
                    void runLiveQuery(
                      query.trim() || '按筛选条件检索原话',
                      buildApiFilters({ windowDays: next, page: 1 })
                    );
                  }}
                />
                <SageSelect
                  variant="ghost"
                  ariaLabel="按站点筛选"
                  dataTestId="query-country-select"
                  value={country}
                  options={[
                    {
                      value: '',
                      label: availableCountries.length > 0 ? `全部 ${availableCountries.length} 站` : '全部站点',
                    },
                    ...availableCountries.map((c) => ({ value: c, label: `${c} 站` })),
                  ]}
                  onChange={(next) => {
                    setCountry(next);
                    syncGlobalFilters({ country: next });
                    void runLiveQuery(
                      query.trim() || '按筛选条件检索原话',
                      buildApiFilters({ country: next, page: 1 })
                    );
                  }}
                />
              </div>

              <div className="query-instant-right">
                <SageCheckbox
                  checked={showAllGenericThemes}
                  onChange={setShowAllGenericThemes}
                  label="含 0 命中"
                />
                {(hasAnyActiveFilter || liveQuotes !== null) && (
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => {
                      handleResetFilters();
                      setLiveQuotes(null);
                      setServerAggregations(null);
                    }}
                  >
                    重置
                  </button>
                )}
              </div>
            </div>
          )}

          {activeConditionChips.length > 0 && (
            <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }} data-testid="query-parsed-chips">
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>生效条件：</span>
              {activeConditionChips.map((chip) => (
                <span key={chip.key} className="badge badge-info" style={{ gap: 4 }}>
                  {chip.label}
                  <button
                    type="button"
                    aria-label={`移除条件：${chip.label}`}
                    onClick={chip.clear}
                    style={{
                      background: 'none',
                      border: 0,
                      color: 'inherit',
                      cursor: 'pointer',
                      fontWeight: 500,
                      padding: '0 4px',
                      minWidth: 24,
                      minHeight: 24,
                    }}
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>
          )}

          {queryFailure?.kind === 'rate_limited' && (
            <StateView
              kind="rate_limited"
              variant="bar"
              message={rateLimitMessage(dailyLimit)}
              actionLabel="生成报告"
              onAction={() => onNavigate(reportLinkWithContext)}
            />
          )}
          {queryFailure && queryFailure.kind !== 'rate_limited' && (
            <FailureState
              kind={queryFailure.kind}
              what={`实时查数「${queryFailure.text}」`}
              onRetry={() => void runLiveQuery(queryFailure.text)}
              variant="bar"
            />
          )}

          {/* Structured Execution Boundary Handoff */}
          {handoffPrompt && (
            <div className="handoff-notice stack-sm" data-testid="query-execution-boundary">
              <div className="row-between" style={{ gap: 10, flexWrap: 'wrap', width: '100%' }}>
                <div>
                  <div style={{ fontWeight: 500, color: 'var(--chart-blue-6)', marginBottom: 4 }}>
                    检测到执行/撰写需求：「{handoffPrompt}」
                  </div>
                  <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                    工作台不直接起草文案或对外发信，但已为你提炼最相关的客户声音依据，可直接携带原话交给 <strong>Sage App 专家</strong> 执行。
                  </p>
                </div>
                <div className="row" style={{ gap: 8 }}>
                  {executionSupportFindings[0] && onSelectFinding && (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => {
                        const target = executionSupportFindings[0];
                        setHandoffPrompt(null);
                        onSelectFinding(target);
                      }}
                    >
                      携带上述原话交给 Sage App 专家执行 →
                    </button>
                  )}
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setHandoffPrompt(null)}>
                    收起
                  </button>
                </div>
              </div>
              {executionSupportFindings.length > 0 && (
                <div className="grid-2" style={{ width: '100%' }}>
                  {executionSupportFindings.map((f) => (
                    <div key={f.id} className="card" style={{ padding: 10, fontSize: 'var(--text-xs)' }}>
                      <div className="row-between" style={{ marginBottom: 4 }}>
                        <strong>{f.title}</strong>
                        <span className="badge badge-info">{f.insufficientSample ? '样本不足' : f.metric.rate}</span>
                      </div>
                      <div style={{ color: 'var(--ink-secondary)' }}>
                        {f.quotes[0]?.zh || f.quotes[0]?.original || f.summary}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>

        {/* Query Results */}
        {isFirstUse ? (
          <StateView
            kind={setupStage === 'collecting' ? 'computing' : 'not_connected'}
            tag={setupStage === 'collecting' ? '收集中' : '未接入'}
            title={
              setupStage === 'collecting'
                ? '正在收集第一批评论，到齐后即可查数'
                : '还没有接入你的商品数据，暂无法查数'
            }
            message={
              setupStage === 'collecting'
                ? `当前已监测 ${overviewData?.monitored_products_count ?? 0} 个商品，评论入库后自动开放实时查数与原话检索。接入前这里不展示示例数字。`
                : '先贴 1 个商品链接或连接店铺，评论入库后即可按自然语言与多维条件检索多语种脱敏原话。接入前不展示示例结果。'
            }
            actionLabel={setupStage === 'collecting' ? '查看建档进度' : '贴商品链接开始'}
            onAction={() => onNavigate('/onboarding')}
            secondaryLabel="去连接数据源"
            onSecondary={() => onNavigate('/connectors')}
          />
        ) : liveQuotes === null ? (
          insightsFailed ? null : (
          /* Default Out-of-the-Box Commercial Insights Overview (ZERO blank screen!) */
          <div className="stack-md" data-testid="query-default-insights">
            <div className="grid-12">
              {/* Left col-span-7: Top 6 Theme Volume Stacked Distribution */}
              <section className="col-span-7 os-embossed-card query-insight-card" data-testid="query-top10-card">
                <div className="row-between" style={{ marginBottom: 12 }}>
                  <div className="row" style={{ gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                    <h2 className="cockpit-sec-title" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                      <span>全库 50+ 主题声量 Top 6 分布</span>
                      <MetricHint id="theme_volume_dist" />
                    </h2>
                    <span className="cockpit-queue-count">点击任意条立即下钻</span>
                  </div>
                  <span className="cockpit-queue-count">全库 {totalDbCount.toLocaleString('en-US')} 条</span>
                </div>
                <div className="query-top10-list">
                  {defaultTop10Themes.slice(0, 6).map((t) => {
                    const widthPct = Math.max(6, (t.count / top10MaxCount) * 100);
                    const negW = Math.min(100, Math.max(0, t.negShare));
                    return (
                      <button
                        key={t.themeId}
                        type="button"
                        className="query-top10-row"
                        onClick={() => {
                          setProductSelection(SCOPE_ALL);
                          setThemeId(t.themeId);
                          void runLiveQuery(
                            `主题下钻：${t.label}`,
                            buildApiFilters({ productSelection: SCOPE_ALL, themeId: t.themeId, page: 1 })
                          );
                        }}
                      >
                        <span className="query-top10-label">{t.label}</span>
                        <span className="query-top10-track" aria-hidden="true">
                          <span className="query-top10-bar" style={{ width: `${widthPct}%` }}>
                            <span
                              className={t.isSafety ? 'query-seg-risk' : t.isPos ? 'query-seg-pos' : 'query-seg-neg'}
                              style={{ width: `${t.isPos ? 100 - negW : negW}%` }}
                            />
                            <span
                              className={t.isPos ? 'query-seg-soft' : 'query-seg-pos'}
                              style={{ width: `${t.isPos ? negW : 100 - negW}%` }}
                            />
                          </span>
                        </span>
                        <span className="query-top10-val">{t.count} 条</span>
                      </button>
                    );
                  })}
                </div>
              </section>

              {/* Right col-span-5: 2x2 High-Frequency Topic Drilldowns */}
              <section className="col-span-5 os-embossed-card os-embossed-card--mist query-insight-card" data-testid="query-topics-card">
                <div className="row-between" style={{ marginBottom: 10 }}>
                  <h2 className="cockpit-sec-title">高频专题一键下钻</h2>
                  <span className="cockpit-queue-count">4 个常用场景</span>
                </div>
                <div className="query-topics-grid">
                  <button
                    type="button"
                    className="query-topic-tile"
                    onClick={() =>
                      handleRunPreset({
                        label: 'P0 安全风险原话',
                        productSelection: SCOPE_OWN,
                        sentiment: 'negative',
                        keyword: '',
                      })
                    }
                  >
                    <div className="query-topic-head">
                      <span className="query-topic-title">P0 安全风险原话</span>
                      <span className="sage-badge sage-badge--risk">{p0PubTotal || 21} 条</span>
                    </div>
                    <p className="query-topic-desc">异味、电气过热与物理尖锐风险置顶核验。</p>
                  </button>
                  <button
                    type="button"
                    className="query-topic-tile"
                    onClick={() =>
                      handleRunPreset({
                        label: '1★ 公开低星差评',
                        productSelection: SCOPE_OWN,
                        sourceDomain: 'review',
                        rating: '1',
                      })
                    }
                  >
                    <div className="query-topic-head">
                      <span className="query-topic-title">1★ 公开低星差评</span>
                      <span className="sage-badge sage-badge--neutral">公开评论</span>
                    </div>
                    <p className="query-topic-desc">直击拉低综合星级与 NPS 的核心负面体验。</p>
                  </button>
                  <button
                    type="button"
                    className="query-topic-tile"
                    onClick={() =>
                      handleRunPreset({
                        label: '竞品对比核心短板',
                        productSelection: SCOPE_ALL,
                        sentiment: 'negative',
                      })
                    }
                  >
                    <div className="query-topic-head">
                      <span className="query-topic-title">竞品对比核心短板</span>
                      <span className="sage-badge sage-badge--verified">1+10 对标</span>
                    </div>
                    <p className="query-topic-desc">跨本品与 10 款竞品检索高频负面与共性槽点。</p>
                  </button>
                  <button
                    type="button"
                    className="query-topic-tile"
                    onClick={() =>
                      handleRunPreset({
                        label: '私有渠道负面工单',
                        productSelection: SCOPE_OWN,
                        sourceDomain: 'service_ticket',
                        sentiment: 'negative',
                      })
                    }
                  >
                    <div className="query-topic-head">
                      <span className="query-topic-title">私有渠道负面工单</span>
                      <span className="sage-badge sage-badge--neutral">62 条</span>
                    </div>
                    <p className="query-topic-desc">单独核验客服工单负面原话（67.4%），不混公开。</p>
                  </button>
                </div>
              </section>
            </div>

            {/* Bottom col-span-12: Preloaded 5 Typical Bilingual Quotes */}
            <section className="os-embossed-card query-insight-card" data-testid="query-preloaded-quotes">
              <div className="row-between" style={{ marginBottom: 12 }}>
                <div className="row" style={{ gap: 8, alignItems: 'baseline' }}>
                  <h2 className="cockpit-sec-title">最新典型双语原话精选</h2>
                  <span className="cockpit-queue-count">默认预载 {preloadedQuotes.length} 条高代表样本</span>
                </div>
                <button
                  type="button"
                  className="cockpit-inline-link"
                  onClick={() =>
                    handleRunPreset({
                      label: '本品全部脱敏原话',
                      productSelection: SCOPE_OWN,
                    })
                  }
                >
                  浏览全部原话 →
                </button>
              </div>
              <div className="stack-sm">
                {preloadedQuotes.map((q) => (
                  <div key={q.id} className="quote-card query-preload-card">
                    <div className="quote-meta">
                      <span className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                        {q.isSafety && <span className="sage-badge sage-badge--risk">P0</span>}
                        <span className={`sage-badge ${q.layer === 'opportunity' ? 'sage-badge--verified' : 'sage-badge--neutral'}`}>
                          {q.themeName}
                        </span>
                        <span>{q.platform}</span>
                        {q.rating !== null ? <span>· {q.rating}★</span> : <span>· 无星级</span>}
                        {q.date && <span>· {q.date}</span>}
                      </span>
                      {q.themeId && (
                        <button
                          type="button"
                          className="cockpit-inline-link"
                          style={{ fontSize: 12 }}
                          onClick={() => {
                            setProductSelection(SCOPE_OWN);
                            setThemeId(q.themeId!);
                            void runLiveQuery(
                              `主题深挖：${q.themeName}`,
                              buildApiFilters({ productSelection: SCOPE_OWN, themeId: q.themeId, page: 1 })
                            );
                          }}
                        >
                          按此主题深挖 →
                        </button>
                      )}
                    </div>
                    {q.zh && q.zh !== q.original ? (
                      <>
                        <p className="quote-zh os-query-quote-text is-primary">
                          {highlightQueryPhrase(q.zh, q.layer === 'opportunity')}
                        </p>
                        <p className="quote-original os-query-quote-text is-secondary">
                          {highlightQueryPhrase(q.original, q.layer === 'opportunity')}
                        </p>
                      </>
                    ) : (
                      <p className="quote-zh os-query-quote-text is-primary">
                        {highlightQueryPhrase(q.original, q.layer === 'opportunity')}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </section>
          </div>
          )
        ) : (
          <div className="stack-md">
            {/* Sticky Result Action Bar */}
            <div className="query-sticky-bar" data-testid="query-sticky-summary-bar">
              <strong style={{ fontSize: 'var(--text-base)' }}>
                全库 {totalDbCount.toLocaleString('en-US')} 条 · 当前命中 {totalMatched} 条
              </strong>
              <button
                type="button"
                className="cockpit-inline-link"
                style={{ fontSize: 12 }}
                onClick={() => {
                  setLiveQuotes(null);
                  setServerAggregations(null);
                  lastAutoQuery.current = null;
                  handleResetFilters();
                  try {
                    const baseHashPath = window.location.hash.startsWith('#/query') ? '#/query' : '#/workbench/new';
                    window.history.replaceState(null, '', baseHashPath);
                  } catch {
                    // Ignore history restrictions
                  }
                }}
              >
                返回洞察总览
              </button>
              {liveDistribution && liveDistribution.safetyCount > 0 && (
                <span className="badge badge-danger" data-testid="query-p0-banner">
                  含 {liveDistribution.safetyCount} 条 P0（已置顶）
                </span>
              )}
              {liveDistribution && (
                <div className="query-slice-metrics" data-testid="query-slice-metrics">
                  <span className="query-slice-pill">
                    {liveDistribution.isSmallSample
                      ? `负面 ${liveDistribution.neg} 条 · 正面 ${liveDistribution.pos} 条`
                      : `负面 ${liveDistribution.negPct}% · 正面 ${liveDistribution.posPct}%`}
                  </span>
                  {liveDistribution.topChannelName && (
                    <span className="query-slice-pill">主渠道 {liveDistribution.topChannelName}</span>
                  )}
                  <MetricHint id="query_slice_caliber" />
                </div>
              )}
              <div className="row" style={{ marginLeft: 'auto', gap: 6, flexWrap: 'wrap' }}>
                {selectedCompProduct && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    data-testid="query-compare-1v1-btn"
                    onClick={() =>
                      onNavigate(`/products?section=compare&comp=${encodeURIComponent(selectedCompProduct.product_id)}`)
                    }
                  >
                    与本品 1v1 对比 →
                  </button>
                )}
                {liveQuotes.length > 0 && (
                  <button type="button" className="btn btn-secondary btn-sm" onClick={handleExportCsv}>
                    导出本页 CSV（{liveQuotes.length} 条）
                  </button>
                )}
                {liveDistribution && onSaveReportSnippet && (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    data-testid="query-save-snippet-btn"
                    onClick={handleSaveSnippet}
                  >
                    存为报告素材{savedSnippetsCount > 0 ? ` (${savedSnippetsCount})` : ''}
                  </button>
                )}
                {liveDistribution && onSelectFinding && (
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    data-testid="query-handoff-drawer-btn"
                    onClick={() => openDrawerForQueryTheme()}
                  >
                    按主题交给专家
                  </button>
                )}
              </div>
            </div>

            {liveQuotes.length === 0 ? (
              <EmptyFilterCard
                embossed
                subject="脱敏原话"
                detail="该范围内没有命中的原话样本，可调整筛选条件或一键恢复全量查数。"
                filters={{
                  window_days: windowDays && /^\d+$/.test(windowDays) ? Number(windowDays) : null,
                  country: country || null,
                  source_domain: sourceDomain || null,
                  include_vine: includeVine,
                }}
                onReset={() => {
                  handleResetFilters();
                  void runLiveQuery('本品全部脱敏原话', { product_scope: 'own', limit: 20 });
                }}
                testId="query-empty-state"
                resetTestId="query-empty-reset-btn"
              />
            ) : (
              <>
                {/* 2 Equal-Width Cards: 结论摘要 | 主题分布 (Wireframe 05) */}
                {liveDistribution && (() => {
                  const displayedBars = showAllQueryThemes
                    ? liveDistribution.bars
                    : liveDistribution.bars.slice(0, 6);
                  const isThemesExpanded = showAllQueryThemes && liveDistribution.bars.length > 6;
                  const useCompactBars = displayedBars.length !== 6 && displayedBars.length !== 5;
                  const rb = liveDistribution.ratingBreakdown;
                  const topSites = liveDistribution.siteEntries.slice(0, 4);
                  const siteDenom = Math.max(
                    1,
                    liveDistribution.siteEntries.reduce((acc, [, cnt]) => acc + cnt, 0)
                  );
                  return (
                  <div className="grid-12" data-testid="query-4part-answer">
                    <div className="col-span-5 cockpit-card stack-sm" style={{ padding: '16px 20px' }}>
                      <div className="row-between">
                        <strong style={{ fontSize: 'var(--text-sm)' }}>结论摘要（{effectiveRole}视角）</strong>
                        <InfoPopover label="查看当前查数统计口径" title="当前查数统计口径" align="right">
                          <div>渠道构成：{liveDistribution.channelSummary}</div>
                          <div style={{ marginTop: 4 }}>
                            {includeVine ? '已纳入 Vine 评价' : '已排除 Vine 赠品评价'}
                          </div>
                          {liveDistribution.dominantCi && (
                            <div style={{ marginTop: 4 }}>
                              主情绪 95% 置信区间 {liveDistribution.dominantCi[0].toFixed(1)}%–
                              {liveDistribution.dominantCi[1].toFixed(1)}%
                            </div>
                          )}
                        </InfoPopover>
                      </div>
                      <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-primary)', lineHeight: 1.55 }}>
                        {liveDistribution.conclusionText}
                      </p>
                      <div className="tuple-strip">
                        <div className="tuple-item">
                          <span className="tuple-label">正面</span>
                          <span className="tuple-value" style={{ color: 'var(--signal-verified)' }}>
                            {liveDistribution.isSmallSample ? `${liveDistribution.pos} 条` : `${liveDistribution.posPct}%`}
                          </span>
                        </div>
                        <div className="tuple-item">
                          <span className="tuple-label">中性</span>
                          <span className="tuple-value">
                            {liveDistribution.isSmallSample
                              ? `${Math.max(0, liveDistribution.total - liveDistribution.pos - liveDistribution.neg)} 条`
                              : `${liveDistribution.neuPct}%`}
                          </span>
                        </div>
                        <div className="tuple-item">
                          <span className="tuple-label">负面</span>
                          <span className="tuple-value" style={{ color: 'var(--signal-risk)' }}>
                            {liveDistribution.isSmallSample ? `${liveDistribution.neg} 条` : `${liveDistribution.negPct}%`}
                          </span>
                        </div>
                        <div className="tuple-item">
                          <span className="tuple-label">样本</span>
                          <span className="tuple-value">{liveDistribution.total} 条</span>
                        </div>
                      </div>
                      {liveDistribution.channelEntries.length > 0 && (
                        <div className="query-channel-mix" data-testid="query-channel-mix">
                          <div className="query-channel-mix-head">
                            <span className="query-channel-mix-lbl">渠道构成</span>
                            <span className="query-channel-mix-text">
                              {liveDistribution.channelEntries
                                .slice(0, 3)
                                .map(([lbl, cnt]) => `${lbl} ${cnt} (${Math.round((cnt / Math.max(1, liveDistribution.total)) * 100)}%)`)
                                .join(' · ')}
                            </span>
                          </div>
                          <div className="query-channel-bar" aria-hidden="true">
                            {liveDistribution.channelEntries.slice(0, 3).map(([lbl, cnt], idx) => (
                              <span
                                key={lbl}
                                className={`query-channel-seg is-ch-${idx}`}
                                style={{ width: `${Math.max(4, (cnt / Math.max(1, liveDistribution.total)) * 100)}%` }}
                              />
                            ))}
                          </div>
                        </div>
                      )}
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                        口径：{includeVine ? '含 Vine' : '已排除 Vine'}
                        {effectiveRole === '产品' && liveDistribution.dominantCi
                          ? ` · 95% 置信区间 ${liveDistribution.dominantCi[0].toFixed(1)}%–${liveDistribution.dominantCi[1].toFixed(1)}%`
                          : ''}
                      </div>
                    </div>

                    <div className="col-span-7 cockpit-card query-dist-card" style={{ padding: '16px 20px' }}>
                      <HorizontalBarChart
                        compact={useCompactBars}
                        scrollMaxHeight={isThemesExpanded ? 176 : undefined}
                        footnote={
                          isThemesExpanded
                            ? `已展开全部 ${liveDistribution.bars.length} 项 · 卡片内可上下滚动，点击单主题下钻`
                            : undefined
                        }
                        titleText="主题分布"
                        title={
                          <span className="query-dist-title-group">
                            <span>主题分布</span>
                            <MetricHint id="theme_volume_dist" align="right" />
                            {liveDistribution.bars.length > 6 && (
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                data-testid="query-themes-toggle"
                                style={{ minHeight: 24, padding: '2px 8px', fontSize: 12, color: 'var(--primary)' }}
                                onClick={() => setShowAllQueryThemes((v) => !v)}
                              >
                                {showAllQueryThemes ? '收起至 Top 6' : `展开全部 ${liveDistribution.bars.length} 项 ›`}
                              </button>
                            )}
                          </span>
                        }
                        headerRight={
                          <span className="query-dist-hint">
                            {liveDistribution.isSmallSample ? '样本不足 10 条，仅展示条数' : '点击单主题下钻'}
                          </span>
                        }
                        data={displayedBars}
                        maxVal={liveDistribution.isSmallSample ? Math.max(liveDistribution.total, 1) : undefined}
                        onRowClick={(item) => {
                          const bar = liveDistribution.bars.find((b) => b.label === item.label);
                          if (bar?.themeId) {
                            setThemeId(bar.themeId);
                            void runLiveQuery(
                              `${activeQueryTitle} · ${bar.rawLabel}`,
                              buildApiFilters({ themeId: bar.themeId })
                            );
                          }
                        }}
                      />

                      {displayedBars.length <= 4 && (
                        <div className="query-focus-breakdown" data-testid="query-rating-site-breakdown">
                          <div className="query-focus-col">
                            <div className="query-focus-col-head">
                              <span className="query-focus-col-title">星级分布</span>
                              <span className="query-focus-col-meta">
                                {rb.avgRating !== null ? `均星 ${rb.avgRating.toFixed(2)}★` : '暂无星级'}
                                {rb.isPageSample ? ` · 本页 ${rb.ratedSampleCount} 条` : ''}
                              </span>
                            </div>
                            <div className="query-mini-rows">
                              {(displayedBars.length === 4 ? rb.groupedRows : rb.rows).map((row) => (
                                <div key={'star' in row ? row.star : row.key} className="query-mini-row">
                                  <span className="query-mini-lbl">{row.label}</span>
                                  <div className="query-mini-track" aria-hidden="true">
                                    {row.count > 0 && (
                                      <span
                                        className={`query-mini-fill is-${row.tone}`}
                                        style={{ width: `${Math.max(4, row.pct)}%` }}
                                      />
                                    )}
                                  </div>
                                  <span className={`query-mini-val${row.count === 0 ? ' is-zero' : ''}`}>
                                    {row.count > 0 ? `${row.count} (${row.pct}%)` : '0'}
                                  </span>
                                </div>
                              ))}
                            </div>
                            {rb.unratedCount > 0 && (
                              <div className="query-focus-foot">另有 {rb.unratedCount} 条无星级样本</div>
                            )}
                          </div>

                          <div className="query-focus-col">
                            <div className="query-focus-col-head">
                              <span className="query-focus-col-title">覆盖站点</span>
                              <span className="query-focus-col-meta">
                                共 {liveDistribution.siteEntries.length} 站
                              </span>
                            </div>
                            {topSites.length > 0 ? (
                              <div className="query-mini-rows">
                                {(displayedBars.length === 4 ? topSites.slice(0, 3) : topSites).map(([code, cnt], idx) => {
                                  const pct = Math.round((cnt / siteDenom) * 100);
                                  return (
                                    <div key={code} className="query-mini-row">
                                      <span className="query-mini-lbl">{code}</span>
                                      <div className="query-mini-track" aria-hidden="true">
                                        <span
                                          className={`query-mini-fill ${idx === 0 ? 'is-verified' : 'is-site-sub'}`}
                                          style={{ width: `${Math.max(4, pct)}%` }}
                                        />
                                      </div>
                                      <span className="query-mini-val">
                                        {cnt} ({pct}%)
                                      </span>
                                    </div>
                                  );
                                })}
                              </div>
                            ) : (
                              <div className="query-focus-foot">当前筛选未包含站点标签</div>
                            )}
                            <div className="query-focus-foot">
                              {rb.ratedTotalCount > 0
                                ? `含星样本 ${rb.ratedTotalCount} / ${liveDistribution.total} 条`
                                : '命中站点占比按全量口径统计'}
                            </div>
                          </div>
                        </div>
                      )}

                      {displayedBars.length === 5 && (
                        <div className="query-focus-footer" data-testid="query-rating-site-footer">
                          <span className="query-focus-footer-item">
                            {rb.avgRating !== null ? `均星 ${rb.avgRating.toFixed(2)}★` : '无星级'}
                          </span>
                          {topSites.length > 0 && (
                            <span className="query-focus-footer-item">
                              站点：{topSites.map(([code, cnt]) => `${code} ${cnt}`).join(' · ')}
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                  );
                })()}

                {/* 20/page Desensitized Quotes with actions inside card border (Wireframe 05) */}
                <div className="stack-sm">
                  <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                    <h2 className="section-title" style={{ margin: 0 }} data-testid="query-pagination-summary">
                      脱敏原话
                    </h2>
                    <div className="row" style={{ gap: 8, alignItems: 'center' }}>
                      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                        第 {queryPage}/{queryTotalPages} 页 · 每页 20 条（本页 {visibleQuotes.length} 条）
                      </span>
                      {queryTotalPages > 1 && (
                        <>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={queryPage <= 1 || querying}
                            onClick={() =>
                              void runLiveQuery(activeQueryTitle || query, buildApiFilters({ page: Math.max(1, queryPage - 1) }))
                            }
                          >
                            ‹ 上一页
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={queryPage >= queryTotalPages || querying}
                            onClick={() =>
                              void runLiveQuery(activeQueryTitle || query, buildApiFilters({ page: Math.min(queryTotalPages, queryPage + 1) }))
                            }
                          >
                            下一页 ›
                          </button>
                        </>
                      )}
                    </div>
                  </div>

                  {visibleQuotes.map((q) => {
                    const isPrivate = q.source_domain && q.source_domain !== 'review';
                    const chLabel = DOMAIN_CN[q.source_domain] ?? localizeDomainCn(q.source_domain);
                    const isExpanded = Boolean(expandedQuoteIds[q.voice_id]);
                    const isLong =
                      (q.content_redacted?.length ?? 0) > 180 || (q.translated_zh?.length ?? 0) > 120;
                    return (
                      <div key={q.voice_id} className="quote-card" data-testid="query-quote-card">
                        <div className="quote-meta">
                          <span>
                            {q.is_safety && (
                              <span className="badge badge-danger" style={{ marginRight: 6, fontSize: 'var(--text-xs)' }}>
                                P0
                              </span>
                            )}
                            {q.has_star_sentiment_conflict && (
                              <span className="badge badge-warning" style={{ marginRight: 6, fontSize: 'var(--text-xs)' }}>
                                星级与文本存在反差
                              </span>
                            )}
                            <strong>{chLabel}</strong>
                            {q.country_code ? ` · ${q.country_code}` : ''}
                            {q.source_lang ? ` · ${localizeLangCn(q.source_lang)}` : ''}
                            {q.theme_name ? ` · ${q.theme_name}` : ''}
                          </span>
                          <span>
                            {q.rating !== null ? `${q.rating}★ · ` : isPrivate ? '无星级渠道 · ' : '无星级 · '}
                            {(q.occurred_at || '').slice(0, 10)}
                          </span>
                        </div>
                        {q.translated_zh && q.translated_zh !== q.content_redacted ? (
                          <>
                            <p className={`quote-zh is-primary ${!isExpanded && isLong ? 'quote-clamp-2' : ''}`}>
                              {q.translated_zh}
                            </p>
                            <p className={`quote-original is-secondary ${!isExpanded && isLong ? 'quote-clamp-2' : ''}`}>
                              {q.content_redacted}
                            </p>
                          </>
                        ) : (
                          <p className={`quote-zh is-primary ${!isExpanded && isLong ? 'quote-clamp-2' : ''}`}>
                            {q.content_redacted}
                          </p>
                        )}
                        <div className="quote-card-ops">
                          <div style={{ marginRight: 'auto', display: 'flex', gap: 6, alignItems: 'center' }}>
                            {isLong && (
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                style={{ fontSize: 'var(--text-xs)', padding: '2px 6px', minHeight: 24, color: 'var(--ink-muted)' }}
                                onClick={() =>
                                  setExpandedQuoteIds((prev) => ({ ...prev, [q.voice_id]: !prev[q.voice_id] }))
                                }
                              >
                                {isExpanded ? '收起全文' : '展开全文'}
                              </button>
                            )}
                          </div>
                          <InlineLabelCorrector
                            voiceId={q.voice_id}
                            currentThemeId={q.theme_id}
                            currentSentiment={q.sentiment}
                            onCorrected={() => {
                              onLabelCorrected?.();
                              void runLiveQuery(activeQueryTitle || query);
                            }}
                          />
                          {q.theme_id && onSelectFinding && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              style={{ fontSize: 12 }}
                              onClick={() => openDrawerForQueryTheme(q.theme_id)}
                            >
                              交给专家 →
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
