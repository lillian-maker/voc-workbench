import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  FailureKind,
  getOverview,
  getProducts,
  getQueryQuota,
  getThemes,
  postRefreshFreshness,
  postSmartQuery,
  QueryFilters,
  QueryQuote,
  SavedReportSnippet,
} from '../api/client';
import { buildRouteWithContext, parseHashSearchParams } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { HorizontalBarChart } from '../components/Charts';
import { InlineLabelCorrector } from '../components/InlineLabelCorrector';
import { FailureState, failureToastMessage, formatAge, rateLimitMessage, StateView } from '../components/StateView';
import { findingFromApi } from '../data/findings';
import { FindingItem, isExecutionCommand, RolePerspective } from '../data/mockData';

interface Props {
  initialQuery?: string;
  routeSearch?: string;
  refreshVersion?: number;
  activeRole?: RolePerspective;
  savedSnippetsCount?: number;
  onSelectFinding?: (finding: FindingItem) => void;
  onSaveReportSnippet?: (snippet: Omit<SavedReportSnippet, 'id' | 'createdAt'>) => void;
  onToast: (msg: string) => void;
  onNavigate: (path: string) => void;
  onLabelCorrected?: () => void;
  onDataMutated?: () => void;
}

const DOMAIN_CN: Record<string, string> = {
  review: '公开评论',
  private_all: '全部私有渠道',
  return: '退货原因',
  buyer_message: '买家消息',
  service_ticket: '客服工单',
  order: '订单备注',
};

function wilsonRangePct(k: number, n: number): [number, number] | null {
  if (n < 10) return null;
  const z = 1.96;
  const p = k / n;
  const denom = 1 + (z * z) / n;
  const center = (p + (z * z) / (2 * n)) / denom;
  const half = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / denom;
  return [Math.max(0, Math.round((center - half) * 1000) / 10), Math.min(100, Math.round((center + half) * 1000) / 10)];
}

function quotesToCsv(quotes: QueryQuote[]): string {
  const rows: string[][] = [['原话编号', '商品编号', '渠道', '站点', '语种', '星级', '日期', '主题', '情感', '脱敏原话', '中文对照']];
  for (const q of quotes) {
    rows.push([
      q.voice_id,
      q.product_id,
      DOMAIN_CN[q.source_domain] ?? q.source_domain,
      q.country_code ?? '',
      q.source_lang ?? '',
      q.rating !== null ? String(q.rating) : '',
      q.occurred_at ?? '',
      q.theme_name ?? '',
      q.sentiment ?? '',
      q.content_redacted,
      q.translated_zh ?? '',
    ]);
  }
  return rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(',')).join('\n');
}

function roleQuickPresets(
  role: RolePerspective,
  primaryProductId: string | null
): { label: string; f: QueryFilters }[] {
  const own = primaryProductId ?? undefined;
  switch (role) {
    case '产品':
      return [
        { label: '本品温控与渗漏硬件负面原话', f: { product_id: own, sentiment: 'negative', limit: 50 } },
        { label: '德国站 1 星温控偏差原话', f: { country: 'DE', rating: 1, limit: 50 } },
        { label: '全部私有渠道退货与故障反馈', f: { source_domain: 'private_all', limit: 50 } },
        { label: '本品高星结构体验好评', f: { product_id: own, sentiment: 'positive', limit: 50 } },
      ];
    case '品牌':
      return [
        { label: '本品高星好评卖点原话', f: { product_id: own, sentiment: 'positive', limit: 50 } },
        { label: '美德日三站好评对比', f: { sentiment: 'positive', limit: 50 } },
        { label: '影响口碑心智的 1 星原话', f: { product_id: own, rating: 1, limit: 50 } },
        { label: '日站负面与体验反馈', f: { country: 'JP', sentiment: 'negative', limit: 50 } },
      ];
    case '运营':
      return [
        { label: '近 30 天本品一星差评', f: { product_id: own, window_days: 30, rating: 1, limit: 50 } },
        { label: '可写入 Listing 的本品高星卖点', f: { product_id: own, sentiment: 'positive', limit: 50 } },
        { label: '德国站 1 星差评原话', f: { country: 'DE', rating: 1, limit: 50 } },
        { label: '本品退货原因原话', f: { product_id: own, source_domain: 'return', limit: 50 } },
      ];
    case '客服':
      return [
        { label: '全部私有渠道（退货/工单/消息）', f: { source_domain: 'private_all', limit: 50 } },
        { label: '高危发烫与 1 星客诉原话', f: { product_id: own, rating: 1, limit: 50 } },
        { label: '德国站 1 星差评原话', f: { country: 'DE', rating: 1, limit: 50 } },
        { label: '本品全部退货原因原话', f: { product_id: own, source_domain: 'return', limit: 50 } },
      ];
    default:
      return [
        { label: '本品全部一星差评原话', f: { product_id: own, rating: 1, limit: 50 } },
        { label: '本品高星好评卖点原话', f: { product_id: own, sentiment: 'positive', limit: 50 } },
        { label: '德国站 1 星差评原话', f: { country: 'DE', rating: 1, limit: 50 } },
        { label: '本品全部退货原因原话', f: { product_id: own, source_domain: 'return', limit: 50 } },
      ];
  }
}

export const QueryPage: React.FC<Props> = ({
  initialQuery = '',
  routeSearch = '',
  refreshVersion = 0,
  activeRole = '老板',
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
  const [querying, setQuerying] = useState(false);
  const [queryFailure, setQueryFailure] = useState<{ kind: FailureKind; text: string } | null>(null);
  const [handoffPrompt, setHandoffPrompt] = useState<string | null>(null);
  const [activeQueryTitle, setActiveQueryTitle] = useState('');
  const [inheritedRole, setInheritedRole] = useState<string>(() => initialParams.get('role') || '');
  const [showAllQuotes, setShowAllQuotes] = useState(false);
  const [syncingFreshness, setSyncingFreshness] = useState(false);

  // Structured multi-filter lab state
  const [productId, setProductId] = useState('');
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

  const [overviewRes, reloadOverview] = useResource(() => getOverview({ all: true }), [refreshVersion]);
  const [productsRes] = useResource(() => getProducts(), [refreshVersion]);
  const [themesRes] = useResource(getThemes);

  const overviewData = overviewRes.state === 'ready' ? overviewRes.data : null;
  const setupStage = overviewData?.setup_stage;
  const isFirstUse = setupStage === 'not_started' || setupStage === 'collecting';
  const primaryProductId = overviewData?.primary_product_id ?? null;
  const availableCountries = overviewData?.available_filters?.countries ?? [];
  const dataFreshness = overviewData?.data_freshness;
  const liveFindings = useMemo<FindingItem[]>(
    () => (overviewData?.findings ? overviewData.findings.map(findingFromApi) : []),
    [overviewData?.findings]
  );

  const allProducts = useMemo(() => {
    if (productsRes.state !== 'ready') return [];
    return [...productsRes.data.own_products, ...productsRes.data.competitor_products];
  }, [productsRes]);
  const allThemes = themesRes.state === 'ready' ? themesRes.data.themes : [];
  const effectiveRole: RolePerspective =
    (['老板', '产品', '品牌', '运营', '客服'] as const).includes(inheritedRole as RolePerspective)
      ? (inheritedRole as RolePerspective)
      : activeRole;

  const currentFilters = (): QueryFilters => ({
    product_id: productId || undefined,
    theme_id: themeId || undefined,
    sentiment: sentiment || undefined,
    country: country || undefined,
    window_days: windowDays ? Number(windowDays) : undefined,
    source_domain: sourceDomain || undefined,
    include_vine: includeVine || undefined,
    rating: rating ? Number(rating) : undefined,
    keyword: keyword.trim() || undefined,
    limit: 50,
  });

  const runLiveQuery = async (text: string, overrideFilters?: QueryFilters) => {
    const label = text.trim() || '按筛选条件查数';
    setQuerying(true);
    setQueryFailure(null);
    setShowAllQuotes(false);
    setActiveQueryTitle(label);
    const result = await postSmartQuery(label, overrideFilters ?? currentFilters());
    setQuerying(false);
    if (result.dailyLimit !== undefined) setDailyLimit(result.dailyLimit);
    if (result.quotaExceeded) {
      setRemainingToday(0);
      setLiveQuotes(null);
      setQueryFailure({ kind: 'rate_limited', text: label });
      return;
    }
    if (!result.live || result.kind) {
      setLiveQuotes(null);
      setQueryFailure({ kind: result.kind ?? 'network', text: label });
      return;
    }
    if (result.remaining !== undefined) setRemainingToday(result.remaining);
    const list = result.quotes ?? [];
    setLiveQuotes(list);
    setTotalMatched(result.totalReturned ?? list.length);
    onToast(`已完成即时查数：「${label}」，命中 ${list.length} 条原话`);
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
        const inheritedFilters: QueryFilters = {
          country: paramCountry || undefined,
          window_days: paramWin && /^\d+$/.test(paramWin) ? Number(paramWin) : undefined,
          source_domain: paramSource || undefined,
          include_vine: paramVine || undefined,
          limit: 50,
        };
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
    void runLiveQuery(trimmed || '结构化多维筛选查数');
  };

  const handleResetFilters = () => {
    setProductId('');
    setThemeId('');
    setSentiment('');
    setCountry('');
    setWindowDays('');
    setSourceDomain('');
    setIncludeVine(false);
    setInheritedRole('');
    setRating('');
    setKeyword('');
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
    const blob = new Blob(['\ufeff' + quotesToCsv(liveQuotes)], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `客户声音查数原话_${liveQuotes.length}条.csv`;
    link.click();
    URL.revokeObjectURL(url);
    onToast(`已导出 ${liveQuotes.length} 条脱敏原话 CSV。`);
  };

  const liveDistribution = useMemo(() => {
    if (!liveQuotes || liveQuotes.length === 0) return null;
    const total = liveQuotes.length;
    const pos = liveQuotes.filter((q) => (q.sentiment ? q.sentiment === 'positive' : q.rating !== null && q.rating >= 4)).length;
    const neg = liveQuotes.filter((q) => (q.sentiment ? q.sentiment === 'negative' : q.rating !== null && q.rating <= 2)).length;
    const posPct = Math.round((pos / total) * 100);
    const negPct = Math.round((neg / total) * 100);
    const neuPct = Math.max(0, 100 - posPct - negPct);

    const byBucket: Record<string, number> = {};
    const byChannel: Record<string, number> = {};
    const bySite: Record<string, number> = {};
    for (const q of liveQuotes) {
      const key = q.theme_name
        ? q.theme_name
        : q.rating !== null
          ? `${Math.round(q.rating)} 星评价`
          : DOMAIN_CN[q.source_domain] ?? '其他原话';
      byBucket[key] = (byBucket[key] ?? 0) + 1;
      const ch = DOMAIN_CN[q.source_domain] ?? q.source_domain;
      byChannel[ch] = (byChannel[ch] ?? 0) + 1;
      if (q.country_code) bySite[q.country_code] = (bySite[q.country_code] ?? 0) + 1;
    }
    const sortedBuckets = Object.entries(byBucket).sort((a, b) => b[1] - a[1]);
    const topBucket = sortedBuckets[0];
    const bars = sortedBuckets.slice(0, 8).map(([label, count]) => ({
      label,
      value: Math.round((count / total) * 1000) / 10,
      displayValue: `${((count / total) * 100).toFixed(1)}% (${count}/${total})`,
      highlight: count === (topBucket?.[1] ?? 0),
    }));
    const channelSummary = Object.entries(byChannel)
      .sort((a, b) => b[1] - a[1])
      .map(([label, cnt]) => `${label} ${cnt} 条`)
      .join(' · ');
    const siteList = Object.keys(bySite);
    const dominantSent = neg >= pos ? 'negative' : 'positive';
    const dominantCount = dominantSent === 'negative' ? neg : pos;
    const dominantCi = wilsonRangePct(dominantCount, total);
    const conclusionText =
      total < 10
        ? `本次共命中 ${total} 条脱敏原话（样本不足 10 条，暂不出统计比例），最集中议题为「${topBucket?.[0] ?? '综合反馈'}」（${topBucket?.[1] ?? total} 条），其中负面 ${neg} 条、正面 ${pos} 条${siteList.length ? `，涉及站点 ${siteList.join(' / ')}` : ''}。`
        : `本次共命中 ${total} 条脱敏原话，最集中议题为「${topBucket?.[0] ?? '综合反馈'}」（${topBucket?.[1] ?? 0}/${total} 条），整体负面占比 ${negPct}%、正面占比 ${posPct}%${siteList.length ? `，覆盖 ${siteList.join(' / ')} 站` : ''}。`;
    return {
      total,
      pos,
      neg,
      posPct,
      neuPct,
      negPct,
      bars,
      topBucket,
      channelSummary,
      siteList,
      dominantSent,
      dominantCi,
      conclusionText,
    };
  }, [liveQuotes]);

  const hasFilters = Boolean(
    productId || themeId || sentiment || country || windowDays || sourceDomain || includeVine || rating || keyword.trim()
  );

  const contextTags: string[] = [];
  if (inheritedRole) contextTags.push(`${inheritedRole}视角`);
  if (windowDays) contextTags.push(`近 ${windowDays} 天`);
  if (country) contextTags.push(`${country} 站`);
  if (sourceDomain) contextTags.push(DOMAIN_CN[sourceDomain] ?? sourceDomain);
  if (includeVine) contextTags.push('含 Vine 评价');

  const effectiveScopeSummary = [
    `${effectiveRole}视角`,
    windowDays ? `近 ${windowDays} 天` : '全部时间',
    country ? `${country} 站` : '全部站点',
    sourceDomain ? DOMAIN_CN[sourceDomain] ?? sourceDomain : '全部渠道',
    includeVine ? '已纳入 Vine' : '默认排除 Vine',
  ].join(' · ');

  /** Build a real FindingItem from live query results and open Module A1 unified FindingDrawer. */
  const openDrawerFromQueryResult = () => {
    if (!onSelectFinding || !liveQuotes || liveQuotes.length === 0) return;
    const matchedThemeId = themeId || liveQuotes.find((q) => q.theme_id)?.theme_id || undefined;
    const isPositiveQuery = sentiment === 'positive' || (liveDistribution && liveDistribution.pos > liveDistribution.neg);
    const existing = matchedThemeId
      ? liveFindings.find(
          (f) => f.themeId === matchedThemeId && (isPositiveQuery ? f.layer === 'opportunity' : f.layer === 'urgent')
        )
      : undefined;
    if (existing) {
      onSelectFinding(existing);
      return;
    }
    const targetPid = productId || liveQuotes[0]?.product_id || primaryProductId || '';
    const targetProd = allProducts.find((p) => p.product_id === targetPid);
    const title = activeQueryTitle || '客户声音查数发现';
    const expert = isPositiveQuery ? '商品卖点与内容策划专家' : '品控与产品改良专家';
    const mappedQuotes = liveQuotes.slice(0, 15).map((q) => ({
      id: q.voice_id,
      lang: (q.source_lang || 'en').toUpperCase(),
      langLabel: `${q.source_lang === 'de' ? '德语' : q.source_lang === 'ja' ? '日语' : '英语'}${q.country_code ? ` (${q.country_code})` : ''}`,
      platform: DOMAIN_CN[q.source_domain] ?? q.source_domain,
      sourceDomain: q.source_domain,
      rating: q.rating,
      date: (q.occurred_at || '').slice(0, 10),
      buyerTag: `匿名买家 · ${q.country_code || '多站点'}`,
      original: q.content_redacted,
      zh: q.translated_zh || '',
      sku: targetProd?.title || '本品',
    }));
    const n = liveQuotes.length;
    const num = isPositiveQuery ? liveDistribution?.pos ?? n : liveDistribution?.neg ?? n;
    const pct = n > 0 ? Math.round((num / n) * 1000) / 10 : 0;
    const ci = wilsonRangePct(num, n);
    const synthesized: FindingItem = {
      id: `query:${targetPid}:${matchedThemeId ?? 'custom'}:${Date.now()}`,
      productId: targetPid,
      productTitle: targetProd?.title ?? '主力本品',
      themeId: matchedThemeId,
      layer: isPositiveQuery ? 'opportunity' : 'urgent',
      priority: isPositiveQuery ? 'P2' : 'P1',
      isSafety: false,
      insufficientSample: n < 10,
      isSample: false,
      category: isPositiveQuery ? '查数卖点发现' : '查数风险发现',
      title,
      summary: liveDistribution?.conclusionText ?? `查数命中 ${n} 条脱敏原话，已整理待核验与交接。`,
      sku: targetProd ? `${targetProd.title} · ${targetProd.sku}` : '当前查数范围',
      metric: {
        rateLabel: isPositiveQuery ? '命中正面占比' : '命中负面占比',
        rate: n < 10 ? '样本不足' : `${pct.toFixed(1)}%`,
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
      totalQuotesCount: totalMatched,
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
    onToast(`已保存到报告素材库（当前共 ${savedSnippetsCount + 1} 条素材），前往报告中心即可一键带入。`);
  };

  const reportLinkWithContext = buildRouteWithContext(
    '/reports',
    {
      window_days: windowDays ? Number(windowDays) : null,
      country: country || null,
      source_domain: sourceDomain || null,
      include_vine: includeVine,
    },
    { new: '1', template: '1', role: effectiveRole }
  );

  const presets = roleQuickPresets(effectiveRole, primaryProductId);
  const visibleQuotes = liveQuotes ? (showAllQuotes ? liveQuotes : liveQuotes.slice(0, 5)) : [];

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">智能查数与原话实验室</h1>
          <p className="page-subtitle">
            支持自然语言与多维筛选实时查数，每次回答强制输出「结论摘要 + 统计口径 + 可核验原话 + 行动转化」，可直接交给专家或存入报告素材。
          </p>
        </div>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          <span
            className={`badge ${remainingToday === 0 ? 'badge-warning' : 'badge-info'}`}
            style={{ padding: '6px 12px', fontSize: 'var(--text-xs)' }}
          >
            {remainingToday === 0 ? '已达今日上限 · ' : ''}今日即时查数剩余：{remainingToday ?? '—'} / {dailyLimit} 次
          </span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => onNavigate(reportLinkWithContext)}
          >
            去报告中心生成深度报告{savedSnippetsCount > 0 ? `（含 ${savedSnippetsCount} 条素材）` : ''} →
          </button>
        </div>
      </div>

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
            <span className="badge badge-success">全渠道已同步最新</span>
          )}
        </div>
      )}

      {/* Query Bar + Structured Filters */}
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
            placeholder="输入查数问题，或直接使用下方多维筛选器（例如：暖芽 Pro 德国站渗漏原话有哪些）"
          />
          <button type="submit" className="btn btn-primary btn-sm" disabled={querying}>
            {querying ? '查数中…' : '立即查数'}
          </button>
        </form>

        {contextTags.length > 0 && (
          <div className="row" style={{ gap: 6, flexWrap: 'wrap' }} data-testid="query-inherited-context">
            <span className="badge badge-info">已承接总览上下文：{contextTags.join(' · ')}</span>
          </div>
        )}

        {/* Structured Multi-Filter Bar */}
        {!isFirstUse && (
          <div className="query-filter-grid" role="region" aria-label="多维原话筛选条件">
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
              <span className="slice-filter-label">商品</span>
              <select
                className="slice-select"
                aria-label="按商品筛选"
                value={productId}
                onChange={(e) => setProductId(e.target.value)}
              >
                <option value="">全部监测商品</option>
                {allProducts.map((p) => (
                  <option key={p.product_id} value={p.product_id}>
                    {p.is_own ? '【本品】' : '【竞品】'}
                    {p.title}
                  </option>
                ))}
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">主题</span>
              <select
                className="slice-select"
                aria-label="按主题筛选"
                value={themeId}
                onChange={(e) => setThemeId(e.target.value)}
                style={{ maxWidth: 200 }}
              >
                <option value="">全部 60 个主题</option>
                {allThemes.map((t) => (
                  <option key={t.theme_id} value={t.theme_id}>
                    {t.name_cn}
                  </option>
                ))}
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
                value={country}
                onChange={(e) => setCountry(e.target.value)}
              >
                <option value="">全部站点</option>
                {(availableCountries.length ? availableCountries : ['US', 'DE', 'JP']).map((c) => (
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
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">渠道</span>
              <select
                className="slice-select"
                aria-label="按渠道筛选"
                value={sourceDomain}
                onChange={(e) => setSourceDomain(e.target.value)}
              >
                <option value="">全部渠道</option>
                <option value="review">公开评论</option>
                <option value="private_all">全部私有渠道</option>
                <option value="return">退货原因</option>
                <option value="service_ticket">客服工单</option>
                <option value="buyer_message">买家消息</option>
                <option value="order">订单备注</option>
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">关键词</span>
              <input
                type="text"
                className="slice-select"
                aria-label="按原文或译文关键词精确筛选"
                placeholder="如：leak / 漏水 / 37"
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                style={{ width: 150 }}
              />
            </label>

            <div className="row" style={{ gap: 6 }}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={querying}
                onClick={() => void runLiveQuery(query || '按筛选条件检索原话')}
              >
                按条件筛选查数
              </button>
              {hasFilters && (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  style={{ border: '1px solid var(--border-hairline)' }}
                  onClick={handleResetFilters}
                >
                  清空条件
                </button>
              )}
            </div>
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

        {/* Structured Execution Boundary Handoff: extracts real voice basis instead of bare refusal */}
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
                {effectiveRole}视角 · 快捷查数与原话核验
              </strong>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                点击快捷问数或按上方条件检索，每次自动输出 4 段可行动结论
              </span>
            </div>
            <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
              {presets.map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => {
                    setQuery(preset.label);
                    void runLiveQuery(preset.label, preset.f);
                  }}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="stack-md">
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                <strong style={{ fontSize: 'var(--text-base)' }}>即时查数结果：{activeQueryTitle}</strong>
                <span className="badge badge-info">命中 {totalMatched} 条脱敏原话</span>
              </div>
              <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                {liveQuotes.length > 0 && (
                  <button type="button" className="btn btn-secondary btn-sm" onClick={handleExportCsv}>
                    导出当前原话 CSV
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => onNavigate(reportLinkWithContext)}
                >
                  基于当前范围生成深度报告 →
                </button>
              </div>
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
                  void runLiveQuery('全部最新脱敏原话', { limit: 50 });
                }}
              />
            ) : (
              <>
                {/* 4-Part Closed-Loop Card: ① 结论摘要 + ② 统计口径 + ④ 行动转化 */}
                {liveDistribution && (
                  <div className="card stack-md" data-testid="query-4part-answer">
                    <div className="stack-xs">
                      <span className="badge badge-info" style={{ alignSelf: 'flex-start' }}>
                        ① 结论摘要（{effectiveRole}视角）
                      </span>
                      <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-primary)', fontWeight: 500 }}>
                        {liveDistribution.conclusionText}
                      </p>
                    </div>

                    <div className="grid-2">
                      <div className="card-subtle stack-sm">
                        <strong style={{ fontSize: 'var(--text-sm)' }}>② 统计口径与情感概览</strong>
                        <div className="tuple-strip">
                          <div className="tuple-item">
                            <span className="tuple-label">正面</span>
                            <span className="tuple-value" style={{ color: 'var(--status-success)' }}>
                              {liveDistribution.total < 10 ? `${liveDistribution.pos} 条` : `${liveDistribution.posPct}%`}
                            </span>
                          </div>
                          <div className="tuple-item">
                            <span className="tuple-label">中性</span>
                            <span className="tuple-value">
                              {liveDistribution.total < 10
                                ? `${Math.max(0, liveDistribution.total - liveDistribution.pos - liveDistribution.neg)} 条`
                                : `${liveDistribution.neuPct}%`}
                            </span>
                          </div>
                          <div className="tuple-item">
                            <span className="tuple-label">负面</span>
                            <span className="tuple-value" style={{ color: 'var(--status-danger)' }}>
                              {liveDistribution.total < 10 ? `${liveDistribution.neg} 条` : `${liveDistribution.negPct}%`}
                            </span>
                          </div>
                          <div className="tuple-item">
                            <span className="tuple-label">本次样本</span>
                            <span className="tuple-value">{liveDistribution.total} 条</span>
                          </div>
                        </div>
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                          渠道构成：{liveDistribution.channelSummary} · {includeVine ? '含 Vine' : '默认排除 Vine'}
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
                      <div className="card-subtle">
                        <HorizontalBarChart title="命中原话主题 / 类型分布" data={liveDistribution.bars} maxVal={100} />
                      </div>
                    </div>

                    {/* ④ 行动转化按钮栏 */}
                    <div
                      className="card-subtle row-between"
                      style={{ padding: '10px 12px', gap: 8, flexWrap: 'wrap' }}
                      data-testid="query-action-bar"
                    >
                      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                        <strong>④ 行动转化：</strong>可直接打包当前命中的脱敏原话交给专家，或存为报告素材沉淀到经营汇报。
                      </span>
                      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                        {onSelectFinding && (
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            data-testid="query-handoff-drawer-btn"
                            onClick={openDrawerFromQueryResult}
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
                            保存到报告素材
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                )}

                {/* ③ 可核验原话引用 */}
                <div className="stack-sm">
                  <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                    <strong style={{ fontSize: 'var(--text-sm)' }}>
                      ③ 可核验脱敏原话引用（展示 {visibleQuotes.length} / {liveQuotes.length} 条）
                    </strong>
                    {liveQuotes.length > 5 && (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        style={{ border: '1px solid var(--border-hairline)' }}
                        onClick={() => setShowAllQuotes((v) => !v)}
                      >
                        {showAllQuotes ? '收起至前 5 条代表原话' : `展开全部 ${liveQuotes.length} 条原话`}
                      </button>
                    )}
                  </div>

                  {visibleQuotes.map((q) => {
                    const isPrivate = q.source_domain && q.source_domain !== 'review';
                    return (
                      <div key={q.voice_id} className="quote-card">
                        <div className="quote-meta">
                          <span>
                            <strong>{DOMAIN_CN[q.source_domain] ?? q.source_domain}</strong>
                            {q.country_code ? ` · ${q.country_code} 站` : ''}
                            {q.theme_name ? ` · ${q.theme_name}` : ''}
                            {q.sentiment ? ` · ${q.sentiment === 'negative' ? '负面' : q.sentiment === 'positive' ? '正面' : '中性'}` : ''}
                          </span>
                          <span>
                            {q.rating !== null
                              ? `${q.rating}★`
                              : isPrivate
                                ? DOMAIN_CN[q.source_domain] ?? '私有渠道'
                                : '匿名评分'}{' '}
                            · {(q.occurred_at || '').slice(0, 10)}
                          </span>
                        </div>
                        <p className="quote-original">{q.content_redacted}</p>
                        {q.translated_zh && (
                          <p className="quote-zh">
                            <span style={{ color: 'var(--ink-muted)', marginRight: 6 }}>[中文对照]</span>
                            {q.translated_zh}
                          </p>
                        )}
                        <InlineLabelCorrector
                          voiceId={q.voice_id}
                          currentThemeId={q.theme_id}
                          currentSentiment={q.sentiment}
                          onCorrected={() => {
                            onLabelCorrected?.();
                            void runLiveQuery(activeQueryTitle || query);
                          }}
                        />
                      </div>
                    );
                  })}
                </div>
              </>
            )}
          </div>
        )}
      </section>
    </div>
  );
};
