import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  FailureKind,
  getOverview,
  getProducts,
  getQueryQuota,
  getThemes,
  getWorkbenchFilters,
  isPrivateSourceDomain,
  postRefreshFreshness,
  postSmartQuery,
  ProductSummary,
  QueryAggregations,
  QueryFilters,
  QueryQuote,
  SavedReportSnippet,
} from '../api/client';
import { DOMAIN_LABELS_CN, localizeDomainCn, localizeLangCn } from '../config/workbenchConfig';
import { buildRouteWithContext, parseHashSearchParams } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { HorizontalBarChart } from '../components/Charts';
import { DataLineageBar } from '../components/DataLineageBar';
import { InlineLabelCorrector } from '../components/InlineLabelCorrector';
import { RoleLensSwitcher } from '../components/RoleLensSwitcher';
import { FailureState, failureToastMessage, formatAge, rateLimitMessage, StateView } from '../components/StateView';
import { findingFromApi } from '../data/findings';
import { FindingItem, isExecutionCommand, RolePerspective } from '../data/mockData';

interface Props {
  initialQuery?: string;
  routeSearch?: string;
  refreshVersion?: number;
  activeRole?: RolePerspective;
  onRoleChange?: (role: RolePerspective) => void;
  savedSnippetsCount?: number;
  onSelectFinding?: (finding: FindingItem) => void;
  onSaveReportSnippet?: (snippet: Omit<SavedReportSnippet, 'id' | 'createdAt'>) => void;
  onToast: (msg: string) => void;
  onNavigate: (path: string) => void;
  onLabelCorrected?: () => void;
  onDataMutated?: () => void;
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
  return rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(',')).join('\n');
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
  const riskLabel = opts?.topRiskLabel || '核心痛点';
  const site2 = opts?.secondarySite || 'DE';
  switch (role) {
    case '产品':
      return [
        { label: `本品「${riskLabel}」负面原话核验`, productSelection: SCOPE_OWN, themeId: opts?.topRiskThemeId, sentiment: 'negative' },
        { label: '本品全部高危与负面原话（含无星级工单）', productSelection: SCOPE_OWN, sentiment: 'negative' },
        { label: '全部私有渠道退货与故障工单', productSelection: SCOPE_OWN, sourceDomain: 'private_all' },
        { label: `${site2} 站 1★ 公开差评原话`, productSelection: SCOPE_OWN, country: site2, sourceDomain: 'review', rating: '1' },
      ];
    case '品牌':
      return [
        { label: '本品高星好评卖点原话', productSelection: SCOPE_OWN, sentiment: 'positive' },
        { label: '本品与竞品好评差异对比', productSelection: SCOPE_ALL, sentiment: 'positive' },
        { label: '站外社区讨论真实声音', productSelection: SCOPE_OWN, sourceDomain: 'social' },
        { label: '影响口碑心智的 1★ 公开差评', productSelection: SCOPE_OWN, sourceDomain: 'review', rating: '1' },
      ];
    case '运营':
      return [
        { label: '近 30 天本品 1★ 公开差评', productSelection: SCOPE_OWN, windowDays: '30', sourceDomain: 'review', rating: '1' },
        { label: '可写入详情页的本品高星卖点', productSelection: SCOPE_OWN, sentiment: 'positive' },
        { label: `${site2} 站 1★ 公开差评原话`, productSelection: SCOPE_OWN, country: site2, sourceDomain: 'review', rating: '1' },
        { label: '本品退货原因原话', productSelection: SCOPE_OWN, sourceDomain: 'return' },
      ];
    case '客服':
      return [
        { label: '全部私有渠道（工单 / 退货 / 消息）', productSelection: SCOPE_OWN, sourceDomain: 'private_all' },
        { label: '本品全部无星级私有工单与反馈', productSelection: SCOPE_OWN, rating: 'unrated' },
        { label: '本品 1★ 公开差评核验', productSelection: SCOPE_OWN, sourceDomain: 'review', rating: '1' },
        { label: '本品全部客服工单原话', productSelection: SCOPE_OWN, sourceDomain: 'service_ticket' },
      ];
    default:
      return [
        { label: '本品 1★ 公开差评核验', productSelection: SCOPE_OWN, sourceDomain: 'review', rating: '1' },
        { label: '本品全部高危/负面（含无星级工单）', productSelection: SCOPE_OWN, sentiment: 'negative' },
        { label: '对比竞品核心优势与短板', productSelection: SCOPE_ALL },
        { label: '近 30 天新增负面反馈核验', productSelection: SCOPE_OWN, windowDays: '30', sentiment: 'negative' },
      ];
  }
}

export const QueryPage: React.FC<Props> = ({
  initialQuery = '',
  routeSearch = '',
  refreshVersion = 0,
  activeRole = '老板',
  onRoleChange,
  savedSnippetsCount = 0,
  onSelectFinding,
  onSaveReportSnippet,
  onToast,
  onNavigate,
  onLabelCorrected,
  onDataMutated,
}) => {
  const initialParams = useMemo(() => parseHashSearchParams(routeSearch), [routeSearch]);
  const [query, setQuery] = useState(() => initialParams.get('q') || initialQuery || '');
  const [remainingToday, setRemainingToday] = useState<number | null>(null);
  const [dailyLimit, setDailyLimit] = useState(100);
  const [liveQuotes, setLiveQuotes] = useState<QueryQuote[] | null>(null);
  const [totalMatched, setTotalMatched] = useState<number>(0);
  const [serverAggregations, setServerAggregations] = useState<QueryAggregations | null>(null);
  const [queryPage, setQueryPage] = useState<number>(1);
  const [queryPageSize] = useState<number>(50);
  const [queryTotalPages, setQueryTotalPages] = useState<number>(1);
  const [querying, setQuerying] = useState(false);
  const [queryFailure, setQueryFailure] = useState<{ kind: FailureKind; text: string } | null>(null);
  const [handoffPrompt, setHandoffPrompt] = useState<string | null>(null);
  const [activeQueryTitle, setActiveQueryTitle] = useState('');
  const [inheritedRole, setInheritedRole] = useState<string>(() => initialParams.get('role') || '');
  const [showAllQuotes, setShowAllQuotes] = useState(false);
  const [expandedQuoteIds, setExpandedQuoteIds] = useState<Record<string, boolean>>({});
  const [showAllGenericThemes, setShowAllGenericThemes] = useState(false);
  const [syncingFreshness, setSyncingFreshness] = useState(false);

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

  const lastAutoQuery = useRef<string | null>(null);
  const queryInputRef = useRef<HTMLInputElement>(null);

  const [filtersRes, reloadFilters] = useResource(() => getWorkbenchFilters(), [refreshVersion]);
  const [overviewRes, reloadOverviewRaw] = useResource(() => getOverview({ all: true }), [refreshVersion]);
  const reloadOverview = () => {
    reloadFilters();
    reloadOverviewRaw();
  };
  const [productsRes] = useResource(() => getProducts(), [refreshVersion]);
  const themeQueryOpts = useMemo(() => {
    if (productSelection === SCOPE_OWN) return { product_scope: 'own' };
    if (productSelection === SCOPE_COMP) return { product_scope: 'competitors' };
    if (productSelection === SCOPE_ALL || !productSelection) return { product_scope: 'all' };
    return { product_id: productSelection };
  }, [productSelection]);
  const [themesRes] = useResource(
    () => getThemes(themeQueryOpts),
    [refreshVersion, productSelection]
  );

  const filtersData = filtersRes.state === 'ready' ? filtersRes.data : null;
  const overviewData = overviewRes.state === 'ready' ? overviewRes.data : null;
  const filtersReady = Boolean(filtersData || overviewData);
  const effectiveAvailableFilters = filtersData?.available_filters ?? overviewData?.available_filters;
  const setupStage = filtersData?.setup_stage ?? overviewData?.setup_stage;
  const isFirstUse = setupStage === 'not_started' || setupStage === 'collecting';
  const primaryProductId = filtersData?.primary_product_id ?? overviewData?.primary_product_id ?? null;
  const availableCountries = effectiveAvailableFilters?.countries ?? [];
  const availableSourceCounts = useMemo(() => {
    const map: Record<string, number> = {};
    for (const s of effectiveAvailableFilters?.sources ?? []) {
      map[s.domain] = s.count;
    }
    return map;
  }, [effectiveAvailableFilters?.sources]);
  const privateSourcesTotal = useMemo(
    () =>
      (effectiveAvailableFilters?.sources ?? [])
        .filter((s) => isPrivateSourceDomain(s.domain))
        .reduce((acc, s) => acc + s.count, 0),
    [effectiveAvailableFilters?.sources]
  );
  const connectedSourceCount = useMemo(() => {
    const activeDomCount = (effectiveAvailableFilters?.sources ?? []).filter((s) => s.count > 0).length;
    return Math.max(activeDomCount, filtersData?.connected_sources_count ?? overviewData?.connected_sources_count ?? 0);
  }, [effectiveAvailableFilters?.sources, filtersData?.connected_sources_count, overviewData?.connected_sources_count]);
  const dataFreshness = filtersData?.data_freshness ?? overviewData?.data_freshness;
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

  const handleRoleSwitch = (nextRole: RolePerspective) => {
    setInheritedRole('');
    onRoleChange?.(nextRole);
  };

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
    setQuerying(true);
    setQueryFailure(null);
    setShowAllQuotes(false);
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
    setQueryPage(result.page ?? reqFilters.page ?? 1);
    setQueryTotalPages(result.totalPages ?? Math.max(1, Math.ceil(matched / queryPageSize)));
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
    const paramCountry = sp.get('country') || '';
    const paramWin = sp.get('window_days') || '';
    const paramSource = sp.get('source_domain') || '';
    const paramRole = sp.get('role') || '';
    const paramVine = sp.get('include_vine') === '1' || sp.get('include_vine') === 'true';

    if (paramRole) setInheritedRole(paramRole);
    if (paramCountry) setCountry(paramCountry);
    if (paramWin) setWindowDays(paramWin);
    if (paramSource) setSourceDomain(paramSource);
    if (paramVine) setIncludeVine(true);

    if (effectiveQ) {
      setQuery(effectiveQ);
      const runKey = `${effectiveQ}|${routeSearch}`;
      if (isExecutionCommand(effectiveQ)) {
        setHandoffPrompt(effectiveQ);
      } else if (lastAutoQuery.current !== runKey) {
        lastAutoQuery.current = runKey;
        const parsed = parseNlIntent(effectiveQ);
        const effScope = parsed.productSelection ?? SCOPE_OWN;
        const effCountry = paramCountry || parsed.country || '';
        const effWin = paramWin || parsed.windowDays || '';
        const effSource = paramSource || parsed.sourceDomain || '';
        const effSent = parsed.sentiment || '';
        const effRating = parsed.rating || '';
        const effKw = parsed.keyword || '';

        setProductSelection(effScope);
        if (effCountry) setCountry(effCountry);
        if (effWin) setWindowDays(effWin);
        if (effSource) setSourceDomain(effSource);
        if (effSent) setSentiment(effSent);
        if (effRating) setRating(effRating);
        if (effKw) setKeyword(effKw);

        const inheritedFilters = buildApiFilters({
          productSelection: effScope,
          country: effCountry,
          windowDays: effWin,
          sourceDomain: effSource,
          sentiment: effSent,
          rating: effRating,
          keyword: effKw,
          includeVine: paramVine,
          themeId: '',
        });
        void runLiveQuery(effectiveQ, inheritedFilters);
      }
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
    const nextKw = parsed.keyword ?? keyword;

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

  const handleSyncFreshness = async () => {
    if (syncingFreshness) return;
    setSyncingFreshness(true);
    const res = await postRefreshFreshness();
    setSyncingFreshness(false);
    if (res.live && res.data) {
      reloadOverview();
      onDataMutated?.();
      onToast('已同步最新数据源（不扣费），当前查数范围滞后提示已更新。');
      return;
    }
    onToast(failureToastMessage(res.kind, '本次未能同步数据源。'));
  };

  const handleExportCsv = () => {
    if (!liveQuotes || liveQuotes.length === 0) return;
    const prodMap = new Map<string, ProductSummary>(allProducts.map((p) => [p.product_id, p]));
    const blob = new Blob(['\ufeff' + quotesToCsv(liveQuotes, prodMap)], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `客户声音查数原话_${liveQuotes.length}条.csv`;
    link.click();
    URL.revokeObjectURL(url);
    onToast(`已导出 ${liveQuotes.length} 条脱敏原话 CSV。`);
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
      highlight: meta.isSafety || (meta.themeId !== null && meta.count === (mostFrequentBucket?.[1].count ?? 0)),
    }));
    const channelSummary = Object.entries(byChannel)
      .sort((a, b) => b[1] - a[1])
      .map(([label, cnt]) => `${label} ${cnt} 条`)
      .join(' · ');
    const siteList = Object.keys(bySite);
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
      channelSummary,
      siteList,
      dominantSent,
      dominantCi,
      conclusionText,
    };
  }, [liveQuotes, serverAggregations]);

  const hasFilters = Boolean(
    productSelection !== SCOPE_OWN ||
      themeId ||
      sentiment ||
      country ||
      windowDays ||
      sourceDomain ||
      includeVine ||
      rating ||
      keyword.trim() ||
      query.trim()
  );

  const productScopeLabel =
    productSelection === SCOPE_OWN
      ? '本品'
      : productSelection === SCOPE_COMP
        ? '全部竞品 (10)'
        : productSelection === SCOPE_ALL
          ? '全部监测商品 (11)'
          : allProducts.find((p) => p.product_id === productSelection)?.title ?? '指定商品';

  // Removable active condition chips
  const activeConditionChips: { key: string; label: string; clear: () => void }[] = [];
  if (productSelection !== SCOPE_OWN) {
    activeConditionChips.push({
      key: 'scope',
      label: `商品：${productScopeLabel}`,
      clear: () => {
        setProductSelection(SCOPE_OWN);
        if (liveQuotes !== null) void runLiveQuery(query || '按筛选条件检索原话', buildApiFilters({ productSelection: SCOPE_OWN }));
      },
    });
  }
  if (windowDays) {
    activeConditionChips.push({
      key: 'win',
      label: `近 ${windowDays} 天`,
      clear: () => {
        setWindowDays('');
        if (liveQuotes !== null) void runLiveQuery(query || '按筛选条件检索原话', buildApiFilters({ windowDays: '' }));
      },
    });
  }
  if (themeId) {
    const tObj = allThemes.find((t) => t.theme_id === themeId);
    activeConditionChips.push({
      key: 'theme',
      label: `主题：${tObj?.neutral_label ?? tObj?.name_cn ?? themeId}`,
      clear: () => {
        setThemeId('');
        if (liveQuotes !== null) void runLiveQuery(query || '按筛选条件检索原话', buildApiFilters({ themeId: '' }));
      },
    });
  }
  if (sentiment) {
    activeConditionChips.push({
      key: 'sent',
      label: `情感：${sentiment === 'negative' ? '负面' : sentiment === 'positive' ? '正面' : '中性'}`,
      clear: () => {
        setSentiment('');
        if (liveQuotes !== null) void runLiveQuery(query || '按筛选条件检索原话', buildApiFilters({ sentiment: '' }));
      },
    });
  }
  if (country) {
    activeConditionChips.push({
      key: 'country',
      label: `${country} 站`,
      clear: () => {
        setCountry('');
        if (liveQuotes !== null) void runLiveQuery(query || '按筛选条件检索原话', buildApiFilters({ country: '' }));
      },
    });
  }
  if (rating) {
    activeConditionChips.push({
      key: 'rating',
      label: rating === 'unrated' ? '无星级（工单/退货/社媒）' : `${rating} 星`,
      clear: () => {
        setRating('');
        if (liveQuotes !== null) void runLiveQuery(query || '按筛选条件检索原话', buildApiFilters({ rating: '', page: 1 }));
      },
    });
  }
  if (sourceDomain) {
    activeConditionChips.push({
      key: 'domain',
      label: DOMAIN_CN[sourceDomain] ?? sourceDomain,
      clear: () => {
        setSourceDomain('');
        if (liveQuotes !== null) void runLiveQuery(query || '按筛选条件检索原话', buildApiFilters({ sourceDomain: '' }));
      },
    });
  }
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
    const expert = isSafetyHit
      ? '产品安全与客诉响应专家'
      : isPositiveQuery
        ? '商品卖点与内容策划专家'
        : '品控与产品改良专家';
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
    onSaveReportSnippet({
      title: activeQueryTitle || '客户声音查数摘录',
      summary: liveDistribution.conclusionText,
      scope: effectiveScopeSummary,
      sampleCount: liveDistribution.total,
    });
    onToast(`已保存到报告素材库（当前共 ${savedSnippetsCount + 1} 条素材），前往报告中心即可勾选带入。`);
  };

  const reportLinkWithContext = buildRouteWithContext(
    '/reports',
    {
      window_days: windowDays ? Number(windowDays) : null,
      country: country || null,
      source_domain: sourceDomain || null,
      include_vine: includeVine,
    },
    { template: '1', role: effectiveRole }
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
  // Do NOT hide the last 1-3 quotes behind a fold: expand automatically when <= 8 quotes
  const quoteFoldLimit = 8;
  const visibleQuotes = liveQuotes
    ? showAllQuotes || liveQuotes.length <= quoteFoldLimit
      ? liveQuotes
      : liveQuotes.slice(0, quoteFoldLimit)
    : [];

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <div className="row" style={{ gap: 8, marginBottom: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('/workbench')}>
              ← 返回总览
            </button>
            {onRoleChange && <RoleLensSwitcher activeRole={effectiveRole} onChange={handleRoleSwitch} />}
          </div>
          <h1 className="page-title">智能查数与原话实验室</h1>
          <p className="page-subtitle">
            支持自然语言与多维筛选实时查数，自动同步筛选条件并输出脱敏原话与口径说明，可直接交给专家或存入报告素材。
          </p>
        </div>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <span
            className={`badge ${remainingToday === 0 ? 'badge-warning' : 'badge-info'}`}
            style={{ padding: '6px 12px', fontSize: 'var(--text-xs)' }}
          >
            {remainingToday === 0 ? '已达今日上限 · ' : ''}今日即时查数剩余：{remainingToday ?? '—'} / {dailyLimit} 次
          </span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            data-testid="query-saved-snippets-counter"
            onClick={() => onNavigate(reportLinkWithContext)}
          >
            已存报告素材 ({savedSnippetsCount}) · 去报告中心 →
          </button>
        </div>
      </div>

      <DataLineageBar lineage={filtersData?.data_lineage ?? overviewData?.data_lineage} />

      {/* Effective Data Scope + Freshness Bar */}
      {!isFirstUse && (
        <div
          className="card-subtle row-between"
          data-testid="query-effective-scope"
          style={{ padding: '8px 12px', gap: 8, flexWrap: 'wrap', fontSize: 'var(--text-xs)' }}
        >
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <span className="badge badge-info">生效数据范围</span>
            <span style={{ color: 'var(--ink-secondary)', fontWeight: 500 }}>{effectiveScopeSummary}</span>
          </div>
          {dataFreshness?.is_stale ? (
            <div className="row" style={{ gap: 6, flexWrap: 'wrap', color: 'var(--status-warning)' }}>
              <span>
                {dataFreshness.stale_sources.map((s) => s.name_cn.replace(/\s*(独立站|客服工单)$/, '')).join('、')} 更新于{' '}
                {formatAge(
                  dataFreshness.stale_sources.length > 0
                    ? dataFreshness.stale_sources.some((s) => s.age_hours === null)
                      ? null
                      : Math.max(0, ...dataFreshness.stale_sources.map((s) => s.age_hours ?? 0))
                    : dataFreshness.age_hours
                )}
              </span>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                style={{ color: 'var(--status-warning)', textDecoration: 'underline', minHeight: 24 }}
                disabled={syncingFreshness}
                onClick={() => void handleSyncFreshness()}
              >
                {syncingFreshness ? '同步中…' : '立即同步（不扣费）'}
              </button>
            </div>
          ) : (
            <span className="badge badge-success">
              {connectedSourceCount > 0 ? `已接入渠道已同步（${connectedSourceCount} 源）` : '已接入渠道已同步'}
            </span>
          )}
        </div>
      )}

      {/* Query Bar + Unified Structured Filters */}
      <section className="card stack-md">
        <form className="query-bar" onSubmit={handleRunQuery} role="search" aria-label="即时查数">
          <span className="badge badge-info" aria-hidden="true">智能查数</span>
          <input
            ref={queryInputRef}
            type="text"
            className="query-input"
            aria-label="输入查数问题"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              if (handoffPrompt) setHandoffPrompt(null);
            }}
            placeholder="输入查数问题或配合下方条件筛选（例如：本品近 30 天 1★ 差评或全部负面工单）"
          />
          <button type="submit" className="btn btn-primary btn-sm" disabled={querying}>
            {querying ? '查数中…' : '立即查数'}
          </button>
          {hasFilters && (
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              style={{ border: '1px solid var(--border-hairline)' }}
              onClick={handleResetFilters}
            >
              重置条件
            </button>
          )}
        </form>

        {contextTags.length > 0 && (
          <div className="row" style={{ gap: 6, flexWrap: 'wrap' }} data-testid="query-inherited-context">
            <span className="badge badge-info">已承接总览上下文：{contextTags.join(' · ')}</span>
          </div>
        )}

        {/* Active removable condition pills (keeps NL + structured filters 100% synced) */}
        {activeConditionChips.length > 0 && (
          <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }} data-testid="query-parsed-chips">
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>当前生效条件：</span>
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
                    fontWeight: 700,
                    padding: '0 2px',
                  }}
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        )}

        {/* Structured Multi-Filter Bar (no duplicate submit button) */}
        {!isFirstUse && (
          <div className="query-filter-grid" role="region" aria-label="多维原话筛选条件">
            <label className="slice-filter-group">
              <span className="slice-filter-label">商品</span>
              <select
                className="slice-select"
                aria-label="按商品筛选"
                data-testid="query-product-select"
                value={productSelection}
                onChange={(e) => {
                  setProductSelection(e.target.value);
                  setThemeId('');
                }}
              >
                <option value={SCOPE_OWN}>
                  本品（{ownProductsCount} 款{ownLabeledTotal ? ` · ${ownLabeledTotal} 条已打标` : ''}）
                </option>
                <option value={SCOPE_COMP}>
                  全部竞品（{compProductsCount} 款{compLabeledTotal ? ` · ${compLabeledTotal} 条已打标` : ''}）
                </option>
                <option value={SCOPE_ALL}>
                  全部监测商品（{ownProductsCount + compProductsCount} 款{allLabeledTotal ? ` · ${allLabeledTotal} 条已打标` : ''}）
                </option>
                {allProducts.map((p) => (
                  <option key={p.product_id} value={p.product_id}>
                    {p.is_own ? '【本品】' : '【竞品】'}
                    {p.title}（{p.countable_samples ?? p.samples} 条已打标）
                  </option>
                ))}
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">时间窗</span>
              <select
                className="slice-select"
                aria-label="按时间窗筛选"
                value={windowDays}
                onChange={(e) => setWindowDays(e.target.value)}
              >
                <option value="">全部时间</option>
                <option value="30">近 30 天</option>
                <option value="90">近 90 天</option>
                <option value="180">近 180 天</option>
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">主题</span>
              <select
                className="slice-select"
                aria-label="按主题筛选"
                data-testid="query-theme-select"
                value={themeId}
                onChange={(e) => setThemeId(e.target.value)}
                style={{ maxWidth: 210 }}
              >
                <option value="">全部有数据主题（{activeThemes.length} 个）</option>
                {activeThemes.map((t) => (
                  <option key={t.theme_id} value={t.theme_id}>
                    {t.neutral_label || t.name_cn} ({t.voice_count ?? 0})
                  </option>
                ))}
                {showAllGenericThemes && zeroHitThemes.length > 0 && (
                  <optgroup label={`其余 0 命中泛品类主题（${zeroHitThemes.length} 个）`}>
                    {zeroHitThemes.map((t) => (
                      <option key={t.theme_id} value={t.theme_id}>
                        {t.neutral_label || t.name_cn} (0)
                      </option>
                    ))}
                  </optgroup>
                )}
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">情感</span>
              <select
                className="slice-select"
                aria-label="按情感筛选"
                value={sentiment}
                onChange={(e) => setSentiment(e.target.value)}
              >
                <option value="">全部情感</option>
                <option value="negative">负面</option>
                <option value="positive">正面</option>
                <option value="neutral">中性</option>
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">站点</span>
              <select
                className="slice-select"
                aria-label="按站点筛选"
                disabled={!filtersReady}
                value={country}
                onChange={(e) => setCountry(e.target.value)}
              >
                <option value="">{filtersReady ? `全部站点（${availableCountries.length} 站）` : '站点加载中…'}</option>
                {availableCountries.map((c) => (
                  <option key={c} value={c}>
                    {c} 站
                  </option>
                ))}
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">星级</span>
              <select
                className="slice-select"
                aria-label="按星级筛选"
                value={rating}
                onChange={(e) => setRating(e.target.value)}
              >
                <option value="">全部星级</option>
                <option value="1">1 星</option>
                <option value="2">2 星</option>
                <option value="3">3 星</option>
                <option value="4">4 星</option>
                <option value="5">5 星</option>
                <option value="unrated">无星级（工单 / 退货 / 社媒）</option>
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">渠道</span>
              <select
                className="slice-select"
                aria-label="按渠道筛选"
                disabled={!filtersReady}
                value={sourceDomain}
                onChange={(e) => setSourceDomain(e.target.value)}
              >
                <option value="">{filtersReady ? '全部已接入渠道' : '渠道加载中…'}</option>
                {filtersReady &&
                  (['review', 'social', 'private_all', 'service_ticket', 'seller_feedback', 'return', 'buyer_message', 'order', 'fulfillment'] as const).map(
                    (dom) => {
                      const cnt = dom === 'private_all' ? privateSourcesTotal : availableSourceCounts[dom] ?? 0;
                      const label = DOMAIN_CN[dom] ?? localizeDomainCn(dom);
                      const hasData = cnt > 0;
                      return (
                        <option key={dom} value={dom} disabled={!hasData && sourceDomain !== dom}>
                          {cnt > 0 ? `${label} (${cnt})` : `${label} (未接入)`}
                        </option>
                      );
                    }
                  )}
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">关键词</span>
              <input
                type="text"
                className="slice-select"
                aria-label="按原文或译文关键词精确筛选"
                placeholder="如：leak / 故障 / 异味"
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                style={{ width: 150 }}
              />
            </label>

            <label className="check-label" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
              <input
                type="checkbox"
                checked={!includeVine}
                onChange={(e) => setIncludeVine(!e.target.checked)}
                style={{ accentColor: 'var(--chart-blue-1)', width: 24, height: 24 }}
              />
              <span>排除 Vine 赠品评价</span>
            </label>

            {zeroHitThemes.length > 0 && (
              <label className="check-label" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                <input
                  type="checkbox"
                  checked={showAllGenericThemes}
                  onChange={(e) => setShowAllGenericThemes(e.target.checked)}
                  style={{ accentColor: 'var(--chart-blue-1)', width: 24, height: 24 }}
                />
                <span>展开全部 {allThemes.length} 个主题</span>
              </label>
            )}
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
                <div style={{ fontWeight: 700, color: 'var(--chart-blue-6)', marginBottom: 4 }}>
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
          <div className="card-subtle stack-sm" style={{ padding: 14 }}>
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 6 }}>
              <strong style={{ fontSize: 'var(--text-sm)' }}>
                {effectiveRole}视角 · 快捷问数入口
              </strong>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                点击快捷问题自动联动筛选条件并输出脱敏原话与统计口径
              </span>
            </div>
            <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
              {presets.map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => handleRunPreset(preset)}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="stack-md">
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <strong style={{ fontSize: 'var(--text-base)' }}>即时查数结果：{activeQueryTitle}</strong>
                <span className="badge badge-info">命中 {totalMatched} 条脱敏原话</span>
                {liveDistribution && liveDistribution.safetyCount > 0 && (
                  <span className="badge badge-danger" data-testid="query-p0-banner">
                    含 {liveDistribution.safetyCount} 条 P0 安全高危原话（已置顶）
                  </span>
                )}
              </div>
              {liveQuotes.length > 0 && (
                <button type="button" className="btn btn-secondary btn-sm" onClick={handleExportCsv}>
                  导出当前原话 CSV
                </button>
              )}
            </div>

            {liveQuotes.length === 0 ? (
              <StateView
                kind="empty"
                variant="inline"
                title="当前条件未命中符合的原话"
                message="当前筛选组合命中 0 条样本，未输出任何百分比；可以放宽站点、渠道、星级或关键词后重新查数。"
                actionLabel="一键重置筛选"
                onAction={() => {
                  handleResetFilters();
                  void runLiveQuery('本品全部脱敏原话', { product_scope: 'own', limit: 50 });
                }}
              />
            ) : (
              <>
                {/* 1. 结论摘要与统计口径 + 主题分布（点击单主题可直接下钻或交给专家） */}
                {liveDistribution && (
                  <div className="card stack-md" data-testid="query-4part-answer">
                    <div className="stack-xs">
                      <span className="badge badge-info" style={{ alignSelf: 'flex-start' }}>
                        结论摘要（{effectiveRole}视角）
                      </span>
                      <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-primary)', fontWeight: 500 }}>
                        {liveDistribution.conclusionText}
                      </p>
                    </div>

                    <div className="grid-2">
                      <div className="card-subtle stack-sm">
                        <strong style={{ fontSize: 'var(--text-sm)' }}>统计口径与情感概览</strong>
                        <div className="tuple-strip">
                          <div className="tuple-item">
                            <span className="tuple-label">正面</span>
                            <span className="tuple-value" style={{ color: 'var(--status-success)' }}>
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
                            <span className="tuple-value" style={{ color: 'var(--status-danger)' }}>
                              {liveDistribution.isSmallSample ? `${liveDistribution.neg} 条` : `${liveDistribution.negPct}%`}
                            </span>
                          </div>
                          <div className="tuple-item">
                            <span className="tuple-label">本次样本</span>
                            <span className="tuple-value">{liveDistribution.total} 条</span>
                          </div>
                        </div>
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                          渠道构成：{liveDistribution.channelSummary} · {includeVine ? '含 Vine' : '已排除 Vine'}
                          {effectiveRole === '产品' && liveDistribution.dominantCi && (
                            <>
                              {' · '}
                              主情绪 95% 置信区间 {liveDistribution.dominantCi[0].toFixed(1)}% –{' '}
                              {liveDistribution.dominantCi[1].toFixed(1)}%
                            </>
                          )}
                          {dataFreshness?.is_stale && ' · 提示：部分私有渠道存在滞后'}
                        </div>
                      </div>

                      <div className="card-subtle stack-xs">
                        <HorizontalBarChart
                          title={
                            liveDistribution.isSmallSample
                              ? '命中主题条数分布（样本不足 10 条，仅展示条数）'
                              : '命中原话主题分布（点击单主题可精准下钻或派单）'
                          }
                          data={liveDistribution.bars}
                          maxVal={liveDistribution.isSmallSample ? liveDistribution.total : 100}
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
                        {liveDistribution.bars.length > 1 && onSelectFinding && (
                          <div className="row" style={{ gap: 6, flexWrap: 'wrap', paddingTop: 4 }}>
                            <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>按单主题精准派单：</span>
                            {liveDistribution.bars.slice(0, 3).map((b) =>
                              b.themeId ? (
                                <button
                                  key={b.themeId}
                                  type="button"
                                  className="btn btn-ghost btn-sm"
                                  style={{ border: '1px solid var(--border-hairline)', fontSize: 11, padding: '2px 8px' }}
                                  onClick={() => openDrawerForQueryTheme(b.themeId)}
                                >
                                  {b.rawLabel} →
                                </button>
                              ) : null
                            )}
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                )}

                {/* 2. 可核验脱敏原话引用（全量聚合 + 后端分页吐出；P0 始终置顶） */}
                <div className="stack-sm">
                  <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                    <strong style={{ fontSize: 'var(--text-sm)' }} data-testid="query-pagination-summary">
                      脱敏原话核验（共命中 {totalMatched} 条，当前第 {queryPage} / {queryTotalPages} 页，展示本页 {visibleQuotes.length} / {liveQuotes.length} 条）
                    </strong>
                    <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                      {liveQuotes.length > quoteFoldLimit && (
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          style={{ border: '1px solid var(--border-hairline)' }}
                          onClick={() => setShowAllQuotes((v) => !v)}
                        >
                          {showAllQuotes ? `收起至前 ${quoteFoldLimit} 条` : `展开本页全部 ${liveQuotes.length} 条`}
                        </button>
                      )}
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
                            ← 上一页
                          </button>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            disabled={queryPage >= queryTotalPages || querying}
                            onClick={() =>
                              void runLiveQuery(activeQueryTitle || query, buildApiFilters({ page: Math.min(queryTotalPages, queryPage + 1) }))
                            }
                          >
                            下一页 →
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
                      <div key={q.voice_id} className="quote-card">
                        <div className="quote-meta">
                          <span>
                            {q.is_safety && (
                              <span className="badge badge-danger" style={{ marginRight: 6, fontSize: 11 }}>
                                P0 安全
                              </span>
                            )}
                            {q.has_star_sentiment_conflict && (
                              <span className="badge badge-warning" style={{ marginRight: 6, fontSize: 11 }}>
                                星级与文本情绪存在反差
                              </span>
                            )}
                            <strong>{chLabel}</strong>
                            {q.country_code ? ` · ${q.country_code} 站` : ''}
                            {q.source_lang ? ` · ${localizeLangCn(q.source_lang)}` : ''}
                            {q.theme_name ? ` · ${q.theme_name}` : ''}
                            {q.sentiment ? ` · ${q.sentiment === 'negative' ? '负面' : q.sentiment === 'positive' ? '正面' : '中性'}` : ''}
                          </span>
                          <span>
                            {q.rating !== null ? `${q.rating}★ · ` : isPrivate ? '无星级渠道 · ' : '无星级 · '}
                            {(q.occurred_at || '').slice(0, 10)}
                          </span>
                        </div>
                        <p className={`quote-original ${!isExpanded && isLong ? 'quote-clamp' : ''}`}>
                          {q.content_redacted}
                        </p>
                        {q.translated_zh && q.translated_zh !== q.content_redacted && (
                          <p className={`quote-zh ${!isExpanded && isLong ? 'quote-clamp-3' : ''}`}>
                            <span style={{ color: 'var(--ink-muted)', marginRight: 6 }}>[中文对照]</span>
                            {q.translated_zh}
                          </p>
                        )}
                        <div className="row-between" style={{ gap: 8, flexWrap: 'wrap', marginTop: 4 }}>
                          <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                            <InlineLabelCorrector
                              voiceId={q.voice_id}
                              currentThemeId={q.theme_id}
                              currentSentiment={q.sentiment}
                              onCorrected={() => {
                                onLabelCorrected?.();
                                void runLiveQuery(activeQueryTitle || query);
                              }}
                            />
                            {isLong && (
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                style={{ fontSize: 11, padding: '2px 8px', minHeight: 24, color: 'var(--ink-muted)' }}
                                onClick={() =>
                                  setExpandedQuoteIds((prev) => ({ ...prev, [q.voice_id]: !prev[q.voice_id] }))
                                }
                              >
                                {isExpanded ? '收起全文' : '展开全文'}
                              </button>
                            )}
                          </div>
                          {q.theme_id && onSelectFinding && (
                            <button
                              type="button"
                              className="btn btn-ghost btn-sm"
                              style={{ border: '1px solid var(--border-hairline)', fontSize: 12 }}
                              onClick={() => openDrawerForQueryTheme(q.theme_id)}
                            >
                              按该主题交给专家 →
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* 3. 行动转化（放在原话核验后，收敛为清晰的 2 个动作） */}
                {liveDistribution && (
                  <div
                    className="card-subtle row-between"
                    style={{ padding: '12px 14px', gap: 10, flexWrap: 'wrap' }}
                    data-testid="query-action-bar"
                  >
                    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                      <strong>下一步行动：</strong>
                      {liveDistribution.bars.length > 1 && !themeId
                        ? `当前结果含多个主题，点击右侧将默认围绕首位主题「${liveDistribution.topBucket?.[0] ?? ''}」拉起核验抽屉，或先点击上方分布条下钻单主题。`
                        : '可直接携带当前核验原话交给对应专家，或存入报告素材库用于生成经营报告。'}
                    </span>
                    <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                      {onSelectFinding && (
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          data-testid="query-handoff-drawer-btn"
                          onClick={() => openDrawerForQueryTheme()}
                        >
                          核验并交给专家 →
                        </button>
                      )}
                      {onSaveReportSnippet && (
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          data-testid="query-save-snippet-btn"
                          onClick={handleSaveSnippet}
                        >
                          保存到报告素材{savedSnippetsCount > 0 ? `（已存 ${savedSnippetsCount} 条）` : ''}
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </section>
    </div>
  );
};
