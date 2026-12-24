import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  DEMO_PREVIEW_FINDINGS,
  EFFECT_REVIEW_ITEMS,
  FindingItem,
  isExecutionCommand,
  OriginalQuote,
  RolePerspective,
  ROLES,
} from '../data/mockData';
import { findingFromApi } from '../data/findings';
import { fmtNps, formatLocalDateTime } from '../data/format';
import {
  getOverview,
  getProducts,
  isPrivateSourceDomain,
  postActionHandoff,
  postRefreshFreshness,
  SliceFilters,
} from '../api/client';
import {
  DOMAIN_LABELS_CN,
  localizeDomainCn,
  WORKBENCH_CONFIG,
} from '../config/workbenchConfig';
import { buildRouteWithContext, parseHashSearchParams, parseSliceFiltersFromHash } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { LENS_KEY, trackEvent } from '../api/events';
import { clearAnnouncements } from '../a11y/announce';
import { ContextBar, hasActiveContextFilters } from '../components/ContextBar';
import { DataLineageBar } from '../components/DataLineageBar';
import { ExpandableQuoteText } from '../components/ExpandableQuoteText';
import { InfoPopover } from '../components/InfoPopover';
import { LiveActionList } from '../components/LiveActionList';
import { formatComparisonDelta, MetricCompare } from '../components/MetricCompare';
import { FailureState, failureToastMessage, formatAge, StateView } from '../components/StateView';

interface Props {
  refreshVersion?: number;
  activeRole?: RolePerspective;
  onRoleChange?: (role: RolePerspective) => void;
  routeSearch?: string;
  onFreshnessSynced?: () => void;
  onSelectFinding: (finding: FindingItem) => void;
  onNavigate: (path: string, query?: string) => void;
  onToast: (msg: string) => void;
}

function fmtShortTime(iso?: string | null): string {
  if (!iso) return '刚刚';
  return formatLocalDateTime(iso, { short: true }) || '刚刚';
}

function compactSourceName(name: string): string {
  return name.replace(/\s*(独立站|客服工单)$/, '').trim() || name;
}

function latestQuoteDate(item: FindingItem): string {
  let latest = '';
  for (const q of item.quotes) {
    if (q.date && q.date > latest) latest = q.date;
  }
  return latest;
}

function extractQuoteSites(item: FindingItem): string[] {
  const sites = new Set<string>();
  for (const q of item.quotes) {
    if (q.countryCode && /^[A-Z]{2}$/.test(q.countryCode)) {
      sites.add(q.countryCode);
      continue;
    }
    const m = q.langLabel.match(/\(([A-Z]{2})\)/) || q.platform.match(/\b([A-Z]{2})\b/);
    if (m?.[1]) sites.add(m[1]);
  }
  return Array.from(sites);
}

function hasOneStarQuote(item: FindingItem): boolean {
  return item.quotes.some((q) => q.rating === 1);
}

function countOneStarQuotes(item: FindingItem): number {
  return item.quotes.filter((q) => q.rating === 1).length;
}

const DOMAIN_LABEL_CN: Record<string, string> = DOMAIN_LABELS_CN;

const SITE_PRIORITY = ['US', 'DE', 'UK', 'JP', 'FR', 'CA', 'IT', 'ES', 'AU', 'NL', 'SE', 'PL'];

function sortSiteCodes(siteSet: Set<string>): string[] {
  return Array.from(siteSet).sort((a, b) => {
    const ia = SITE_PRIORITY.indexOf(a);
    const ib = SITE_PRIORITY.indexOf(b);
    if (ia !== -1 || ib !== -1) {
      return (ia === -1 ? 999 : ia) - (ib === -1 ? 999 : ib);
    }
    return a.localeCompare(b);
  });
}

function isPrivateChannelQuote(q: OriginalQuote): boolean {
  return isPrivateSourceDomain(q.sourceDomain);
}

function formatChannelComposition(item: FindingItem): string {
  if (item.sourceBreakdown && item.sourceBreakdown.length > 0) {
    return item.sourceBreakdown.map((s) => `${s.labelCn} ${s.count}`).join(' · ');
  }
  const counts = new Map<string, number>();
  for (const q of item.quotes) {
    const label = q.sourceDomain ? DOMAIN_LABEL_CN[q.sourceDomain] ?? q.platform : q.platform;
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }
  return Array.from(counts.entries())
    .map(([label, cnt]) => `${label} ${cnt}`)
    .join(' · ');
}

const ROLE_FOCUS_SUMMARY: Record<RolePerspective, string> = {
  老板: '聚焦经营风险定级、竞品位次与闭环推进度（紧凑经营视图，展开原文与完整建议在抽屉内查看）。',
  产品: '聚焦硬件/功能故障根因、样本统计严谨度与 95% 置信区间（在对比行下展示统计区间）。',
  品牌: '聚焦卖点反击机会与口碑心智（P0 固定置顶，正向卖点机会区优先展开）。',
  运营: '聚焦星级波动、近 21 天环比升温最快风险、Vine 过滤与可写入详情页的卖点。',
  客服: '聚焦高危安全客诉、私有渠道工单时效与多语种近期 1★ 客诉（按最新反馈倒序，不展示竞品对比）。',
};

const URGENT_SECTION_TITLES: Record<RolePerspective, string> = {
  老板: '1. 现在要你处理',
  产品: '1. 硬件与功能风险排查',
  品牌: '2. 品牌口碑减分项',
  运营: '1. 影响星级与转化的高优风险',
  客服: '1. 高危与多语种客诉优先响应',
};

const OPP_SECTION_TITLES: Record<RolePerspective, string> = {
  老板: '2. 值得抓住的机会',
  产品: '2. 体验优势与规格留存',
  品牌: '1. 值得抓住的卖点与竞品反击机会',
  运营: '2. 可写入 Listing 的差异化卖点',
  客服: '2. 正向口碑参考',
};

export const OverviewPage: React.FC<Props> = ({
  refreshVersion = 0,
  activeRole,
  onRoleChange,
  routeSearch = '',
  onFreshnessSynced,
  onSelectFinding,
  onNavigate,
  onToast,
}) => {
  const [internalRole, setInternalRole] = useState<RolePerspective>(activeRole ?? '老板');
  const role = activeRole ?? internalRole;
  const setRole = (next: RolePerspective) => {
    setInternalRole(next);
    onRoleChange?.(next);
  };
  const [query, setQuery] = useState('');
  const [queryFocused, setQueryFocused] = useState(false);
  const [handoffPrompt, setHandoffPrompt] = useState<string | null>(null);
  const [showAllUrgent, setShowAllUrgent] = useState(false);
  const [oppDisplayOverride, setOppDisplayOverride] = useState<'collapsed' | 'default' | 'all' | null>(null);
  const [selectedOwnProductId, setSelectedOwnProductId] = useState<string>('');
  const [filters, setFilters] = useState<SliceFilters>(() => parseSliceFiltersFromHash(routeSearch));
  const [handoffCount, setHandoffCount] = useState(0);
  const [syncingFreshness, setSyncingFreshness] = useState(false);
  const [freshnessSyncedMsg, setFreshnessSyncedMsg] = useState<string | null>(null);
  const [highlightedFindingId, setHighlightedFindingId] = useState<string | null>(null);
  const [pendingJumpP0, setPendingJumpP0] = useState(false);
  const spotlightTimer = useRef<number | null>(null);
  const syncedTimer = useRef<number | null>(null);

  useEffect(() => {
    if (!routeSearch) return;
    const sp = parseHashSearchParams(routeSearch);
    if (sp.has('window_days') || sp.has('country') || sp.has('source_domain') || sp.has('include_vine')) {
      setFilters(parseSliceFiltersFromHash(routeSearch));
    }
  }, [routeSearch]);

  const filtersKey = JSON.stringify(filters);
  const [statsRes, reloadStats] = useResource(
    () => getOverview({ ...filters, all: true }),
    [handoffCount, refreshVersion, filtersKey]
  );
  const stats = statsRes.state === 'ready' ? statsRes.data : null;
  const [productsRes] = useResource(() => getProducts(filters), [refreshVersion, filtersKey]);
  const [showSample, setShowSample] = useState(false);
  const setupStage = stats?.setup_stage;
  const firstUse = setupStage === 'not_started' || setupStage === 'collecting';
  const ownProductsList = productsRes.state === 'ready' ? productsRes.data.own_products : [];
  const compProductsList = productsRes.state === 'ready' ? productsRes.data.competitor_products : [];
  const primaryOwn = ownProductsList[0] ?? null;
  const primaryProductId = stats?.primary_product_id ?? primaryOwn?.product_id ?? null;

  const ownHealthRank = useMemo(() => {
    const allProds = [...ownProductsList, ...compProductsList].filter(
      (p) => typeof p.health_score === 'number'
    );
    if (!primaryOwn || allProds.length === 0) return null;
    const sorted = [...allProds].sort((a, b) => (b.health_score ?? -1) - (a.health_score ?? -1));
    const idx = sorted.findIndex((p) => p.product_id === primaryOwn.product_id);
    return idx >= 0 ? { rank: idx + 1, total: sorted.length } : null;
  }, [ownProductsList, compProductsList, primaryOwn]);

  const isBossRole = role === '老板';
  const isProductRole = role === '产品';
  const isBrandRole = role === '品牌';
  const isOpsRole = role === '运营';
  const isCsRole = role === '客服';

  const defaultOppExpandCount = WORKBENCH_CONFIG.defaultOpportunityExpandByRole[role] ?? 3;
  const defaultOppMode: 'collapsed' | 'default' | 'all' = isCsRole ? 'collapsed' : 'default';
  const oppMode = oppDisplayOverride ?? defaultOppMode;

  useEffect(() => {
    if (statsRes.state === 'ready') {
      clearAnnouncements();
    }
  }, [statsRes.state]);

  useEffect(() => {
    return () => {
      if (spotlightTimer.current) window.clearTimeout(spotlightTimer.current);
      if (syncedTimer.current) window.clearTimeout(syncedTimer.current);
    };
  }, []);

  const selectFinding = (item: FindingItem): void =>
    firstUse || item.isSample
      ? onToast('这是示例数据。接入你的商品后，就能核验原话并交给专家。')
      : onSelectFinding(item);

  const ownProductCount = useMemo(() => {
    if (typeof stats?.own_products_count === 'number') return stats.own_products_count;
    if (productsRes.state === 'ready') return productsRes.data.own_products.length;
    if (stats) return Math.max(0, stats.monitored_products_count - stats.competitor_products_count);
    return 1;
  }, [stats, productsRes]);
  const showPerCardSkuBadge = ownProductCount > 1;

  const activeFindings = useMemo<FindingItem[]>(() => {
    if (firstUse && showSample) return DEMO_PREVIEW_FINDINGS;
    if (!stats?.findings) return [];
    const list = stats.findings.map(findingFromApi);
    if (showPerCardSkuBadge && selectedOwnProductId) {
      return list.filter((f) => f.productId === selectedOwnProductId);
    }
    return list;
  }, [firstUse, showSample, stats?.findings, showPerCardSkuBadge, selectedOwnProductId]);

  const quickQueryIntents = useMemo(() => {
    const productName = primaryOwn?.title ?? '主力本品';
    const topRisk =
      activeFindings.find((f) => f.layer === 'urgent' && !f.isSafety) ??
      activeFindings.find((f) => f.layer === 'urgent');
    const topRiskLabel = topRisk?.shortName || topRisk?.title?.slice(0, 6) || '高频痛点';
    return [
      { label: '近期差评主题', query: `${productName} 近期差评集中在哪些主题` },
      { label: '竞品好评对比', query: `${productName} 与竞品好评对比` },
      { label: `近 30 天「${topRiskLabel}」原话`, query: `${productName} 近 30 天 ${topRisk?.title ?? '高频差评'} 原话` },
    ];
  }, [primaryOwn?.title, activeFindings]);

  const roleQueryPlaceholder = useMemo(() => {
    const topRisk = activeFindings.find((f) => f.layer === 'urgent' && !f.isSafety);
    const topSafety = activeFindings.find((f) => f.isSafety);
    const topRiskName = topRisk?.shortName || topRisk?.title?.slice(0, 6) || '高频故障';
    const topSafetyName = topSafety?.shortName || '高危客诉';
    const sitesCount = stats?.available_filters?.countries?.length ?? 0;
    const map: Record<RolePerspective, string> = {
      老板: '问数：最拖累星级的问题…',
      产品: `问数：${topRiskName}等硬件原话…`,
      品牌: sitesCount > 1 ? `问数：${sitesCount} 国站点好评差异…` : '问数：本品核心好评卖点…',
      运营: '问数：近期 1★ 高频词…',
      客服: `问数：${topSafetyName}与私有工单…`,
    };
    return map[role];
  }, [role, activeFindings, stats?.available_filters?.countries]);

  // Role-driven ordering of ALL urgent findings (P0 safety ALWAYS pinned first!)
  const allUrgentSorted = useMemo(() => {
    const priRank = (p: string) => (p === 'P0' ? 0 : p === 'P1' ? 1 : 2);
    return [...activeFindings.filter((f) => f.layer === 'urgent')].sort((a, b) => {
      if (a.isSafety && !b.isSafety) return -1;
      if (!a.isSafety && b.isSafety) return 1;
      if (role === '老板') {
        const pr = priRank(a.priority) - priRank(b.priority);
        if (pr !== 0) return pr;
        const aPub = a.ownPublicNumerator ?? a.metric.numerator;
        const bPub = b.ownPublicNumerator ?? b.metric.numerator;
        if (bPub !== aPub) return bPub - aPub;
        if (b.metric.numerator !== a.metric.numerator) return b.metric.numerator - a.metric.numerator;
      }
      if (role === '产品') {
        const pr = priRank(a.priority) - priRank(b.priority);
        if (pr !== 0) return pr;
        if (b.metric.numerator !== a.metric.numerator) return b.metric.numerator - a.metric.numerator;
      }
      if (role === '运营') {
        const da = a.metric.deltaPp ?? -999;
        const db = b.metric.deltaPp ?? -999;
        if (db !== da) return db - da;
        const oa = hasOneStarQuote(a) ? 1 : 0;
        const ob = hasOneStarQuote(b) ? 1 : 0;
        if (ob !== oa) return ob - oa;
      }
      if (role === '客服') {
        const la = latestQuoteDate(a);
        const lb = latestQuoteDate(b);
        if (lb !== la) return lb.localeCompare(la);
        if (b.metric.numerator !== a.metric.numerator) return b.metric.numerator - a.metric.numerator;
        const sa = extractQuoteSites(a).length;
        const sb = extractQuoteSites(b).length;
        if (sb !== sa) return sb - sa;
        const oa = countOneStarQuotes(a);
        const ob = countOneStarQuotes(b);
        if (ob !== oa) return ob - oa;
      }
      return a.roleOrder[role] - b.roleOrder[role];
    });
  }, [activeFindings, role]);

  const safetyItems = useMemo(() => allUrgentSorted.filter((f) => f.isSafety), [allUrgentSorted]);
  const nonSafetyUrgent = useMemo(() => allUrgentSorted.filter((f) => !f.isSafety), [allUrgentSorted]);
  const p1UrgentCount = useMemo(
    () => nonSafetyUrgent.filter((f) => f.priority === 'P1').length,
    [nonSafetyUrgent]
  );

  // Stage 2 Wireframe 01: Boss shows P0 + 2 P1 above the fold (compact 5-row default); other roles show P0 + 3 regular.
  const defaultRegularLimit = isBossRole ? 2 : WORKBENCH_CONFIG.minRegularRisksBelowP0;
  const urgentItems = useMemo(() => {
    if (firstUse || showAllUrgent) return allUrgentSorted;
    return [...safetyItems, ...nonSafetyUrgent.slice(0, defaultRegularLimit)];
  }, [allUrgentSorted, safetyItems, nonSafetyUrgent, firstUse, showAllUrgent, defaultRegularLimit]);

  const hiddenP1Items = useMemo(() => {
    if (showAllUrgent) return [];
    const shownIds = new Set(urgentItems.map((u) => u.id));
    return nonSafetyUrgent.filter((f) => f.priority === 'P1' && !shownIds.has(f.id));
  }, [nonSafetyUrgent, urgentItems, showAllUrgent]);

  const brandDetractorItems = useMemo(() => {
    if (firstUse || showAllUrgent) return nonSafetyUrgent;
    return nonSafetyUrgent.slice(0, WORKBENCH_CONFIG.minRegularRisksBelowP0);
  }, [nonSafetyUrgent, firstUse, showAllUrgent]);

  const allOppSorted = useMemo(() => {
    const rawOpps = activeFindings.filter((f) => f.layer === 'opportunity');
    const opsFiltered = role === '运营' ? rawOpps.filter((f) => f.listingCompliant !== false) : rawOpps;
    // P0-1: Exclude items that lag below competitor median ("观察（低于竞品）· 较差") from Overview opportunity focus rail
    const nonLagging = opsFiltered.filter((f) => {
      if (f.competitorMedianRatePct === null || f.competitorMedianRatePct === undefined) return true;
      const ownPos = f.ownPublicRatePct ?? f.metric.ratePct;
      const cmp = formatComparisonDelta(ownPos, f.competitorMedianRatePct, { higherIsBetter: true });
      return !cmp?.isWorse;
    });
    return [...nonLagging].sort((a, b) => {
      if ((b.opportunityScore ?? 0) !== (a.opportunityScore ?? 0)) {
        return (b.opportunityScore ?? 0) - (a.opportunityScore ?? 0);
      }
      return a.roleOrder[role] - b.roleOrder[role];
    });
  }, [activeFindings, role]);

  const opportunityItems = useMemo(() => {
    if (firstUse) return allOppSorted;
    if (oppMode === 'collapsed') return [];
    if (oppMode === 'all') return allOppSorted;
    return allOppSorted.slice(0, Math.max(1, defaultOppExpandCount));
  }, [allOppSorted, firstUse, oppMode, defaultOppExpandCount]);

  const spotlightFinding = (findingId: string) => {
    setHighlightedFindingId(findingId);
    if (spotlightTimer.current) window.clearTimeout(spotlightTimer.current);
    spotlightTimer.current = window.setTimeout(() => setHighlightedFindingId(null), 2600);
    window.requestAnimationFrame(() => {
      const el = document.querySelector<HTMLElement>(`[data-finding-id="${findingId}"]`);
      if (!el) return;
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      const cta = el.querySelector<HTMLButtonElement>('button.card-link-btn');
      if (cta) cta.focus({ preventScroll: true });
    });
  };

  const jumpToP0 = () => {
    const target = safetyItems[0] ?? allUrgentSorted[0];
    if (target) {
      spotlightFinding(target.id);
      return;
    }
    if (hasActiveContextFilters(filters)) {
      setFilters({ window_days: null, country: null, source_domain: null, include_vine: false });
      setShowAllUrgent(true);
      setPendingJumpP0(true);
      onToast('已重置筛选以定位 P0 安全项。');
      return;
    }
    if (!showAllUrgent) {
      setShowAllUrgent(true);
      setPendingJumpP0(true);
      return;
    }
    document.getElementById('urgent-heading')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    document.getElementById('urgent-heading')?.focus();
  };

  const jumpToSection = (id: string) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    el.focus();
  };

  useEffect(() => {
    if (!pendingJumpP0 || statsRes.state !== 'ready') return;
    const target = safetyItems[0] ?? allUrgentSorted[0];
    if (target) {
      setPendingJumpP0(false);
      spotlightFinding(target.id);
    }
  }, [pendingJumpP0, statsRes.state, safetyItems, allUrgentSorted]);

  const handleRefresh = async () => {
    if (syncingFreshness) return;
    setSyncingFreshness(true);
    setFreshnessSyncedMsg(null);
    const prevNames =
      stats?.data_freshness?.stale_sources?.map((s) => compactSourceName(s.name_cn)).join('、') || '已连接数据源';
    const res = await postRefreshFreshness();
    setSyncingFreshness(false);
    if (res.live && res.data) {
      reloadStats();
      onFreshnessSynced?.();
      const syncedNames =
        res.data.refreshed_sources.length > 0
          ? res.data.refreshed_sources.map((s) => compactSourceName(s.name_cn)).join('、')
          : prevNames;
      setFreshnessSyncedMsg(`已同步至最新（刚刚更新）· ${syncedNames} 数据已刷新，不扣费`);
      if (syncedTimer.current) window.clearTimeout(syncedTimer.current);
      syncedTimer.current = window.setTimeout(() => setFreshnessSyncedMsg(null), 4500);
      return;
    }
    onToast(failureToastMessage(res.kind, '本次未能同步数据源。', '请稍后重试或前往「数据源与设置」检查授权状态。'));
  };

  const leadingGap = useMemo(() => {
    const gaps = stats?.competitor_gap_opportunities ?? [];
    if (gaps.length === 0) return null;
    return gaps[0];
  }, [stats?.competitor_gap_opportunities]);

  const allUrgentCount = stats?.all_urgent_count ?? allUrgentSorted.length;
  const remainingUrgentCount = Math.max(0, allUrgentCount - urgentItems.length);
  const remainingBrandDetractorCount = Math.max(0, nonSafetyUrgent.length - brandDetractorItems.length);
  const allOpportunityCount = allOppSorted.length;
  const remainingOppCount = Math.max(0, allOpportunityCount - opportunityItems.length);

  const totalActionsCount = stats?.kpi_pulse?.total_actions_count ?? stats?.open_action_items ?? 0;
  const activeActionsCount = stats?.kpi_pulse?.active_actions_count ?? stats?.open_action_items ?? 0;
  const launchedActionsCount = stats?.kpi_pulse?.launched_actions_count ?? 0;
  const improvedActionsCount = stats?.kpi_pulse?.improved_actions_count ?? 0;
  const relapsedActionsCount = stats?.kpi_pulse?.relapsed_actions_count ?? 0;

  const extendedLiveCount = useMemo(() => {
    const ext = stats?.extended_scenarios;
    if (!ext) return 0;
    return [ext.logistics.connected, ext.qa.connected, ext.ai_visibility.connected].filter(Boolean).length;
  }, [stats?.extended_scenarios]);

  const homeViewSent = useRef(false);
  useEffect(() => {
    if (homeViewSent.current || statsRes.state !== 'ready') return;
    homeViewSent.current = true;
    trackEvent('wb_home_view', {
      lens_selected: LENS_KEY[role],
      p0_count: safetyItems.length,
      focus_count: urgentItems.length + opportunityItems.length,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statsRes.state]);

  const switchRole = (next: RolePerspective) => {
    if (next === role) return;
    trackEvent('wb_lens_switch', { from_lens: LENS_KEY[role], to_lens: LENS_KEY[next] });
    setRole(next);
    setShowAllUrgent(false);
    setOppDisplayOverride(null);
  };

  const runQuickQuery = (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed) return;
    setQueryFocused(false);
    if (isExecutionCommand(trimmed)) {
      setHandoffPrompt(trimmed);
      return;
    }
    setHandoffPrompt(null);
    const targetUrl = buildRouteWithContext('/workbench/new', filters, { q: trimmed, role });
    onNavigate(targetUrl, trimmed);
  };

  const handleQuerySubmit = (e: React.FormEvent) => {
    e.preventDefault();
    runQuickQuery(query);
  };

  const countableHint = useMemo(() => {
    const bd = stats?.own_sample_breakdown;
    if (bd) {
      const parts: string[] = [];
      if (bd.public_review > 0) parts.push(`${bd.public_review} 条公开评论`);
      if (bd.public_social > 0) parts.push(`${bd.public_social} 条社区讨论`);
      if (bd.public_qa > 0) parts.push(`${bd.public_qa} 条站内问答`);
      if (bd.private_labeled > 0) parts.push(`${bd.private_labeled} 条私有声音`);
      return `本品已打标可计数样本（去重原话）= ${bd.labeled_countable} 条（${parts.join(' + ')}）`;
    }
    return '本品已打标可计数样本';
  }, [stats]);

  const compactHeaderSub = useMemo(() => {
    if (stats && setupStage === 'not_started') {
      return '还没有监测商品 · 接入数据后，这里自动显示待处理与机会，安全项始终置顶。';
    }
    if (stats && setupStage === 'collecting') {
      return `已监测 ${stats.monitored_products_count} 款商品（收集中）· 安全项始终置顶`;
    }
    if (!stats) {
      return statsRes.state === 'loading' ? '正在读取监测范围…' : '监测范围暂未读取成功';
    }
    return `本品 ${ownProductCount} 款 · 竞品 ${stats.competitor_products_count} 款 · P0 安全 ${safetyItems.length} 项 · 待处理 ${allUrgentCount} 项 · 进行中 ${activeActionsCount} 项`;
  }, [stats, statsRes.state, setupStage, ownProductCount, safetyItems.length, allUrgentCount, activeActionsCount]);

  const activeFilterHitSummary = stats
    ? `命中 ${stats.total_voices} 条 · ${allUrgentCount + allOpportunityCount} 项`
    : undefined;

  const cardCtaLabel = (item: FindingItem): string => {
    if (item.handoffState === 'in_progress') return '查看交接进度 →';
    if (item.handoffState === 'closed_improved') return '查看复测结果 →';
    return '核验并交给专家 →';
  };

  const cardFooterTarget = (item: FindingItem): string => {
    if (item.handoffState === 'in_progress') return `已交给：${item.handoffTarget}`;
    if (item.handoffState === 'closed_improved') return `已闭环：${item.handoffTarget}`;
    return `推荐交给：${item.handoffTarget}`;
  };

  // Dynamic metrics for role-specific 4-tile KPIs
  const roleKpiMetrics = useMemo(() => {
    const p0Item = safetyItems[0] ?? null;
    const p0Pills =
      stats?.kpi_pulse?.p0_safety_pills && stats.kpi_pulse.p0_safety_pills.length > 0
        ? stats.kpi_pulse.p0_safety_pills
        : safetyItems
            .map((f) => f.shortName || f.title.slice(0, 6))
            .filter(Boolean)
            .slice(0, 3);
    const p0SubIssue = p0Pills.length > 0 ? p0Pills.join(' · ') : '暂无安全预警';
    const p0Date = p0Item ? latestQuoteDate(p0Item) : '';
    const p0Sites = p0Item ? extractQuoteSites(p0Item) : [];
    const p0SiteLabel = p0Sites.length > 0 ? `${p0Sites.slice(0, 3).join('/')} 站` : '全站点';

    const hwFocusItems = nonSafetyUrgent.filter((f) => !f.isBrandCompliance).slice(0, 2);
    const hwNegCount = hwFocusItems.reduce((acc, f) => acc + f.metric.numerator, 0);
    const hwDenom = stats?.own_countable_voices_count ?? hwFocusItems[0]?.metric.denominator ?? 0;
    const hwNegPct = hwDenom > 0 ? ((hwNegCount / hwDenom) * 100).toFixed(1) : '0.0';
    const hwNamesShort =
      hwFocusItems.length > 0
        ? hwFocusItems.map((f) => `${f.shortName || f.title.slice(0, 6)} ${f.metric.numerator} 条`).join(' + ')
        : '暂无硬件/功能负面';
    const rdActiveCount = allUrgentSorted.filter((f) => f.handoffState === 'in_progress').length;

    const fastestNonP0 =
      [...nonSafetyUrgent].sort((a, b) => (b.metric.deltaPp ?? -999) - (a.metric.deltaPp ?? -999))[0] ??
      allUrgentSorted[0] ??
      null;
    const topOpp =
      [...allOppSorted].sort(
        (a, b) => (b.ownPublicRatePct ?? b.metric.ratePct ?? 0) - (a.ownPublicRatePct ?? a.metric.ratePct ?? 0)
      )[0] ?? null;

    const sources = stats?.available_filters?.sources ?? [];
    const privateSources = sources.filter((s) => isPrivateSourceDomain(s.domain));
    const bd = stats?.own_sample_breakdown;
    const shortDomainName: Record<string, string> = {
      return: '退货',
      service_ticket: '工单',
      buyer_message: '买家消息',
      seller_feedback: '卖家反馈',
      order: '订单备注',
      fulfillment: '履约',
    };
    const rawPrivateMap = bd?.private_raw_breakdown ?? {};
    const rawPrivateEntries = Object.entries(rawPrivateMap).filter(([, cnt]) => cnt > 0);
    const privateRawTotal =
      bd?.private_raw_total ?? privateSources.reduce((acc, s) => acc + s.count, 0);
    const privateBreakdown =
      rawPrivateEntries.length > 0
        ? rawPrivateEntries.map(([dom, cnt]) => `${shortDomainName[dom] ?? localizeDomainCn(dom)} ${cnt}`).join(' · ')
        : privateSources.length > 0
          ? privateSources.map((s) => `${shortDomainName[s.domain] ?? localizeDomainCn(s.domain)} ${s.count}`).join(' · ')
          : '暂无私有渠道记录';
    const staleDomainsMap = stats?.data_freshness?.is_stale ? stats?.data_freshness?.stale_domains ?? {} : {};
    const staleDomainEntries = Object.values(staleDomainsMap);
    const maxStaleHours = staleDomainEntries.reduce((m, item) => Math.max(m, item.age_hours ?? 0), 0);
    const stalePrivateBadge =
      staleDomainEntries.length > 0
        ? `${staleDomainEntries.length} 渠道滞后 ${formatAge(maxStaleHours).replace(/前$/, '')}`
        : '全渠道已同步';

    const allNegSiteSet = new Set<string>();
    for (const f of allUrgentSorted) {
      for (const s of extractQuoteSites(f)) allNegSiteSet.add(s);
    }
    const negSitesAll = sortSiteCodes(allNegSiteSet);
    const nonEnOneStar = allUrgentSorted.find(
      (f) => !f.isSafety && f.quotes.some((q) => q.rating === 1 && q.lang !== 'EN')
    );
    const nonEnSite = nonEnOneStar ? extractQuoteSites(nonEnOneStar).find((s) => s !== 'US') ?? '' : '';
    const nonEnHint = nonEnOneStar
      ? `${nonEnSite || '多语'}站 1★ ${nonEnOneStar.shortName || nonEnOneStar.title.slice(0, 6)}`
      : '暂无非英语 1★ 客诉';

    return {
      p0SubIssue,
      p0Date,
      p0SiteLabel,
      hwNegCount,
      hwNegPct,
      hwNamesShort,
      rdActiveCount,
      fastestNonP0,
      topOpp,
      privateTotal: privateRawTotal,
      privateBreakdown,
      stalePrivateBadge,
      hasStalePrivate: staleDomainEntries.length > 0,
      negSitesAll,
      negSitesStr: negSitesAll.length > 0 ? negSitesAll.join(' / ') : '暂无负面',
      nonEnHint,
    };
  }, [safetyItems, nonSafetyUrgent, allUrgentSorted, allOppSorted, stats]);

  const handleActionsKpiClick = () => {
    if (totalActionsCount === 0) {
      jumpToP0();
      onToast('当前暂无进行中交接：请从下方任意发现点击「核验并交给专家」发起首次交接。');
    } else {
      onNavigate('/actions');
    }
  };

  const renderRoleKpiGrid = () => {
    if (firstUse || !stats?.kpi_pulse) return null;
    const kp = stats.kpi_pulse;
    const productDetailRoute = buildRouteWithContext(
      primaryOwn ? `/products/${primaryOwn.product_id}` : '/products',
      filters
    );
    const matrixRoute = buildRouteWithContext('/products', filters, { section: 'matrix' });
    const npsCmp = formatComparisonDelta(kp.own_nps_estimate, kp.competitor_nps_median, {
      higherIsBetter: true,
      unit: '',
    });
    const ratedCount = kp.own_rated_samples ?? primaryOwn?.rated_samples ?? 0;

    if (isProductRole) {
      const ownCountable = stats.own_countable_voices_count ?? stats.total_voices;
      return (
        <section className="kpi-pulse-grid kpi-pulse-grid--compact" aria-label="经营健康脉搏" data-role="产品">
          <button
            type="button"
            className={`kpi-pulse-tile ${kp.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
            onClick={jumpToP0}
          >
            <span className="kpi-pulse-label">P0 安全预警（硬件隐患）</span>
            <div className="kpi-pulse-value-row">
              <strong
                className="kpi-pulse-value"
                style={{ color: kp.p0_safety_count > 0 ? 'var(--status-danger)' : 'var(--status-success)' }}
              >
                {kp.p0_safety_count} 项
              </strong>
            </div>
            <span className="kpi-pulse-sub">{roleKpiMetrics.p0SubIssue}</span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={() => jumpToSection('urgent-heading')}>
            <span className="kpi-pulse-label">硬件/功能类负面聚焦</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{roleKpiMetrics.hwNegCount} 条</strong>
              <span className="badge badge-warning">占可计数 {roleKpiMetrics.hwNegPct}%</span>
            </div>
            <span className="kpi-pulse-sub">{roleKpiMetrics.hwNamesShort}</span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={() => onNavigate(productDetailRoute)}>
            <span className="kpi-pulse-label">可计数样本与统计口径</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{ownCountable} 条</strong>
              <span className="badge badge-info">估算 NPS {fmtNps(kp.own_nps_estimate)}</span>
            </div>
            <span className="kpi-pulse-sub">
              {primaryOwn?.nps_ci
                ? `95% 置信区间 ${fmtNps(primaryOwn.nps_ci[0])} 至 ${fmtNps(primaryOwn.nps_ci[1])}（${ratedCount} 条含星级）`
                : `${ratedCount} 条含星级 · 点击查看单品统计明细`}
            </span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={handleActionsKpiClick}>
            <span className="kpi-pulse-label">待研发闭环项</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{roleKpiMetrics.rdActiveCount} 项</strong>
              {kp.relapsed_actions_count > 0 && <span className="badge badge-danger">复发 {kp.relapsed_actions_count}</span>}
            </div>
            <span className="kpi-pulse-sub">
              {totalActionsCount === 0
                ? '尚无交接 · 从下方定位发起'
                : `累计 ${totalActionsCount} 项 · 已改善 ${kp.improved_actions_count} 项`}
            </span>
          </button>
        </section>
      );
    }

    if (isBrandRole) {
      const brandGap = leadingGap
        ? formatComparisonDelta(
            leadingGap.lead_mode === 'positive_mention_lead' ? leadingGap.own_pos_pct : leadingGap.own_neg_pct,
            leadingGap.lead_mode === 'positive_mention_lead'
              ? leadingGap.competitor_median_pos_pct
              : leadingGap.competitor_median_neg_pct,
            { higherIsBetter: leadingGap.lead_mode === 'positive_mention_lead' }
          )
        : null;
      return (
        <section className="kpi-pulse-grid kpi-pulse-grid--compact" aria-label="经营健康脉搏" data-role="品牌">
          <button type="button" className="kpi-pulse-tile" onClick={() => onNavigate(matrixRoute)}>
            <span className="kpi-pulse-label">正向口碑最大优势</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value" style={{ color: 'var(--status-success)' }}>
                {brandGap ? brandGap.shortDirectionText : '—'}
              </strong>
              {brandGap && <span className="metric-cmp-tag metric-cmp-tag--good">{brandGap.qualityText}</span>}
            </div>
            <span className="kpi-pulse-sub">
              {leadingGap ? `${leadingGap.theme_name} · 直达 1+10 竞品矩阵` : '点击查看 1+10 竞品矩阵'}
            </span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={() => onNavigate(productDetailRoute)}>
            <span className="kpi-pulse-label">估算 NPS（{ratedCount} 条含星级）</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{fmtNps(kp.own_nps_estimate)}</strong>
              {npsCmp && !npsCmp.isFlat && (
                <span className={`metric-cmp-tag ${npsCmp.qualityTone === 'good' ? 'metric-cmp-tag--good' : 'metric-cmp-tag--bad'}`}>
                  {npsCmp.qualityText}
                </span>
              )}
            </div>
            <span className="kpi-pulse-sub">
              {kp.competitor_nps_median !== null && npsCmp
                ? `竞品中位 ${fmtNps(kp.competitor_nps_median)} · ${npsCmp.shortDirectionText}`
                : '公开评论推算'}
            </span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={() => jumpToSection('opportunity-heading')}>
            <span className="kpi-pulse-label">可放大正向卖点</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{allOppSorted.length} 项</strong>
              <span className="badge badge-info">展开 {opportunityItems.length} 项</span>
            </div>
            <span className="kpi-pulse-sub">
              {roleKpiMetrics.topOpp
                ? `最高公开好评 ${
                    roleKpiMetrics.topOpp.ownPublicRatePct != null
                      ? `${roleKpiMetrics.topOpp.ownPublicRatePct.toFixed(1)}%`
                      : roleKpiMetrics.topOpp.metric.rate
                  }（${roleKpiMetrics.topOpp.title}）`
                : '卖点反击机会已置顶'}
            </span>
          </button>

          <button
            type="button"
            className={`kpi-pulse-tile ${kp.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
            onClick={jumpToP0}
          >
            <span className="kpi-pulse-label">P0 安全红线（置顶）</span>
            <div className="kpi-pulse-value-row">
              <strong
                className="kpi-pulse-value"
                style={{ color: kp.p0_safety_count > 0 ? 'var(--status-danger)' : 'var(--status-success)' }}
              >
                {kp.p0_safety_count} 项
              </strong>
            </div>
            <span className="kpi-pulse-sub">{roleKpiMetrics.p0SubIssue}</span>
          </button>
        </section>
      );
    }

    if (isOpsRole) {
      const fast = roleKpiMetrics.fastestNonP0;
      return (
        <section className="kpi-pulse-grid kpi-pulse-grid--compact" aria-label="经营健康脉搏" data-role="运营">
          <button type="button" className="kpi-pulse-tile" onClick={() => onNavigate(productDetailRoute)}>
            <span className="kpi-pulse-label">星级 · 健康分</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">
                {kp.own_avg_rating !== null ? `${kp.own_avg_rating.toFixed(2)}★` : '—'}
              </strong>
              {kp.rating_delta_30d !== null && (
                <span className={`badge ${kp.rating_delta_30d >= 0 ? 'badge-success' : 'badge-danger'}`}>
                  近30天 {kp.rating_delta_30d >= 0 ? '+' : ''}
                  {kp.rating_delta_30d.toFixed(2)}
                </span>
              )}
            </div>
            <span className="kpi-pulse-sub">
              健康分 {kp.own_health_score !== null ? kp.own_health_score.toFixed(1) : '—'}
              {ownHealthRank ? ` · 排名 ${ownHealthRank.rank}/${ownHealthRank.total}` : ''}
            </span>
          </button>

          <button
            type="button"
            className="kpi-pulse-tile"
            onClick={() => (fast ? spotlightFinding(fast.id) : jumpToSection('urgent-heading'))}
          >
            <span className="kpi-pulse-label">近期升温最快风险</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value" style={{ color: 'var(--status-warning)' }}>
                {fast ? fast.metric.delta : '—'}
              </strong>
              <span className="badge badge-warning">近 21 天环比</span>
            </div>
            <span className="kpi-pulse-sub">
              {fast
                ? `${fast.title}（${
                    fast.ownPublicRatePct != null
                      ? `${fast.ownPublicRatePct.toFixed(1)}% · ${fast.ownPublicNumerator ?? 0} 条公开评论`
                      : `${fast.metric.rate}`
                  }）`
                : '暂无升温风险'}
            </span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={() => jumpToSection('opportunity-heading')}>
            <span className="kpi-pulse-label">Listing 卖点反击机会</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{allOppSorted.length} 项</strong>
              {roleKpiMetrics.topOpp && (
                <span className="badge badge-success">
                  最高公开好评{' '}
                  {roleKpiMetrics.topOpp.ownPublicRatePct != null
                    ? `${roleKpiMetrics.topOpp.ownPublicRatePct.toFixed(1)}%`
                    : roleKpiMetrics.topOpp.metric.rate}
                </span>
              )}
            </div>
            <span className="kpi-pulse-sub">已过滤非合规维度 · 点击定位</span>
          </button>

          <button
            type="button"
            className={`kpi-pulse-tile ${kp.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
            onClick={jumpToP0}
          >
            <span className="kpi-pulse-label">P0 安全合规底线</span>
            <div className="kpi-pulse-value-row">
              <strong
                className="kpi-pulse-value"
                style={{ color: kp.p0_safety_count > 0 ? 'var(--status-danger)' : 'var(--status-success)' }}
              >
                {kp.p0_safety_count} 项
              </strong>
            </div>
            <span className="kpi-pulse-sub">{roleKpiMetrics.p0SubIssue}</span>
          </button>
        </section>
      );
    }

    if (isCsRole) {
      return (
        <section className="kpi-pulse-grid kpi-pulse-grid--compact" aria-label="经营健康脉搏" data-role="客服">
          <button
            type="button"
            className={`kpi-pulse-tile ${kp.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
            onClick={jumpToP0}
          >
            <span className="kpi-pulse-label">P0 高危安全客诉</span>
            <div className="kpi-pulse-value-row">
              <strong
                className="kpi-pulse-value"
                style={{ color: kp.p0_safety_count > 0 ? 'var(--status-danger)' : 'var(--status-success)' }}
              >
                {kp.p0_safety_count} 项
              </strong>
              <span className="badge badge-danger">
                {roleKpiMetrics.p0Date ? `${roleKpiMetrics.p0Date} · ${roleKpiMetrics.p0SiteLabel}` : roleKpiMetrics.p0SiteLabel}
              </span>
            </div>
            <span className="kpi-pulse-sub">{roleKpiMetrics.p0SubIssue}</span>
          </button>

          <button
            type="button"
            className="kpi-pulse-tile"
            data-testid="cs-kpi-private-channels"
            onClick={() => {
              setFilters((prev) => ({ ...prev, source_domain: 'private_all' }));
              window.requestAnimationFrame(() => jumpToSection('urgent-heading'));
            }}
          >
            <span className="kpi-pulse-label">私有渠道待关注</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{roleKpiMetrics.privateTotal} 条</strong>
              <span className={`badge ${roleKpiMetrics.hasStalePrivate ? 'badge-warning' : 'badge-success'}`}>
                {roleKpiMetrics.stalePrivateBadge}
              </span>
            </div>
            <span className="kpi-pulse-sub">{roleKpiMetrics.privateBreakdown} · 点击一键筛选</span>
          </button>

          <button
            type="button"
            className="kpi-pulse-tile"
            data-testid="cs-kpi-multilingual-sites"
            onClick={() => {
              setShowAllUrgent(true);
              window.requestAnimationFrame(() => jumpToSection('urgent-heading'));
            }}
          >
            <span className="kpi-pulse-label">多语种差评站点覆盖</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">
                {roleKpiMetrics.negSitesAll.length > 3
                  ? `${roleKpiMetrics.negSitesAll.length} 个站点`
                  : roleKpiMetrics.negSitesStr}
              </strong>
              <span className="badge badge-info">{roleKpiMetrics.nonEnHint}</span>
            </div>
            <span className="kpi-pulse-sub">
              {roleKpiMetrics.negSitesAll.slice(0, 6).join(' / ') || '暂无多语种负面'}
            </span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={handleActionsKpiClick}>
            <span className="kpi-pulse-label">已转交专家跟进</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{kp.active_actions_count} 项</strong>
              {kp.relapsed_actions_count > 0 && <span className="badge badge-danger">复发 {kp.relapsed_actions_count}</span>}
            </div>
            <span className="kpi-pulse-sub">
              {totalActionsCount === 0 ? '尚无转交 · 从下方发起' : `已改善 ${kp.improved_actions_count} 项`}
            </span>
          </button>
        </section>
      );
    }

    // Default: Boss perspective (Wireframe 01_总览_老板视角)
    return (
      <section className="kpi-pulse-grid kpi-pulse-grid--compact" aria-label="经营健康脉搏" data-role="老板">
        <button type="button" className="kpi-pulse-tile" onClick={() => onNavigate(productDetailRoute)}>
          <span className="kpi-pulse-label">星级 · 健康分</span>
          <div className="kpi-pulse-value-row">
            <strong className="kpi-pulse-value">
              {kp.own_avg_rating !== null ? `${kp.own_avg_rating.toFixed(2)}★` : '—'}
            </strong>
            {kp.rating_delta_30d !== null && (
              <span className={`badge ${kp.rating_delta_30d >= 0 ? 'badge-success' : 'badge-danger'}`}>
                近30天 {kp.rating_delta_30d >= 0 ? '+' : ''}
                {kp.rating_delta_30d.toFixed(2)}
              </span>
            )}
          </div>
          <span className="kpi-pulse-sub">
            健康分 {kp.own_health_score !== null ? kp.own_health_score.toFixed(1) : '—'}
            {ownHealthRank ? ` · 排名 ${ownHealthRank.rank}/${ownHealthRank.total}` : ' · 点击看单品详情'}
          </span>
        </button>

        <button
          type="button"
          className={`kpi-pulse-tile ${kp.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
          onClick={jumpToP0}
        >
          <span className="kpi-pulse-label">P0 安全预警</span>
          <div className="kpi-pulse-value-row">
            <strong
              className="kpi-pulse-value"
              style={{ color: kp.p0_safety_count > 0 ? 'var(--status-danger)' : 'var(--status-success)' }}
            >
              {kp.p0_safety_count} 项
            </strong>
          </div>
          <span className="kpi-pulse-sub">{roleKpiMetrics.p0SubIssue}</span>
        </button>

        <button
          type="button"
          className="kpi-pulse-tile"
          title={
            primaryOwn?.nps_ci
              ? `95% 置信区间 ${fmtNps(primaryOwn.nps_ci[0])} 至 ${fmtNps(primaryOwn.nps_ci[1])}（点看单品归因）`
              : undefined
          }
          onClick={() => onNavigate(productDetailRoute)}
        >
          <span className="kpi-pulse-label">估算 NPS（{ratedCount} 条含星级）</span>
          <div className="kpi-pulse-value-row">
            <strong className="kpi-pulse-value">{fmtNps(kp.own_nps_estimate)}</strong>
          </div>
          <span className="kpi-pulse-sub">
            {kp.competitor_nps_median !== null && npsCmp ? (
              <>
                竞品中位 {fmtNps(kp.competitor_nps_median)} · {npsCmp.shortDirectionText}{' '}
                {!npsCmp.isFlat && (
                  <span
                    className={`metric-cmp-tag ${
                      npsCmp.qualityTone === 'good' ? 'metric-cmp-tag--good' : 'metric-cmp-tag--bad'
                    }`}
                  >
                    {npsCmp.qualityText}
                  </span>
                )}
              </>
            ) : (
              '含星级评价估算'
            )}
          </span>
        </button>

        <button type="button" className="kpi-pulse-tile" onClick={handleActionsKpiClick}>
          <span className="kpi-pulse-label">改良闭环</span>
          <div className="kpi-pulse-value-row">
            <strong className="kpi-pulse-value">{kp.active_actions_count} 项</strong>
            {kp.relapsed_actions_count > 0 && <span className="badge badge-danger">复发 {kp.relapsed_actions_count}</span>}
          </div>
          <span className="kpi-pulse-sub">
            {totalActionsCount === 0
              ? '尚无交接 · 从下方发起'
              : `已改善 ${kp.improved_actions_count} 项 · 累计交接 ${totalActionsCount} 项`}
          </span>
        </button>
      </section>
    );
  };

  // Compact Horizontal Risk Row (Wireframe 01 left column) — max 1 clickable button inside clickable row
  const renderRiskRow = (item: FindingItem) => {
    const spotlight = highlightedFindingId === item.id;
    const oneStarCount = countOneStarQuotes(item);
    const quoteSampleSize = item.quotes.length;
    const channelComposition = formatChannelComposition(item);
    const latestDate = latestQuoteDate(item);
    const q0 = isCsRole
      ? [...item.quotes].sort((a, b) => {
          const pa = isPrivateChannelQuote(a) ? 1 : 0;
          const pb = isPrivateChannelQuote(b) ? 1 : 0;
          if (pb !== pa) return pb - pa;
          const oa = a.rating === 1 ? 1 : 0;
          const ob = b.rating === 1 ? 1 : 0;
          if (ob !== oa) return ob - oa;
          return (b.date || '').localeCompare(a.date || '');
        })[0]
      : item.quotes[0];

    const hasPublic =
      !item.insufficientSample &&
      item.ownPublicRatePct !== null &&
      item.ownPublicRatePct !== undefined &&
      item.ownPublicNumerator !== null &&
      item.ownPublicNumerator !== undefined &&
      item.ownPublicDenominator !== null &&
      item.ownPublicDenominator !== undefined &&
      item.ownPublicDenominator > 0;

    const usePub = !isCsRole && hasPublic;
    const primaryCiText =
      usePub && item.ownPublicCiPct
        ? `${item.ownPublicCiPct[0].toFixed(1)}%–${item.ownPublicCiPct[1].toFixed(1)}%`
        : item.metric.range95;
    const extraRef = isProductRole && !item.insufficientSample ? `95% 置信区间 ${primaryCiText}` : null;
    const csInfo = [
      channelComposition ? `渠道：${channelComposition}` : null,
      item.csStarSummaryCn ||
        (quoteSampleSize > 0 ? `含 1★ ${oneStarCount}/${quoteSampleSize} 条` : null),
      latestDate ? `最近 ${latestDate}` : null,
    ]
      .filter(Boolean)
      .join(' · ');

    const secondaryChip =
      item.handoffState === 'in_progress'
        ? `已交接 · ${fmtShortTime(item.activeAction?.created_at)}`
        : item.handoffState === 'closed_improved'
          ? '已闭环'
          : isOpsRole && !item.insufficientSample && item.metric.delta
            ? `${item.metric.deltaWindowLabel || '近21天'} ${item.metric.delta}`
            : !item.isSafety && oneStarCount > 0 && item.metric.numerator > 0
              ? oneStarCount / Math.max(1, quoteSampleSize) >= 0.5
                ? '1★ 占比高'
                : `1★ ${oneStarCount} 条`
              : null;

    const quoteLine = q0 ? (q0.zh && q0.zh.trim() ? q0.zh.trim() : q0.original.trim()) : '';

    return (
      <article
        key={item.id}
        data-finding-id={item.id}
        data-handoff-state={item.handoffState ?? 'none'}
        data-insufficient={item.insufficientSample ? 'true' : 'false'}
        className={`risk-row-card ${item.isSafety ? 'risk-row-card--p0' : ''} ${spotlight ? 'finding-card-spotlight' : ''}`}
        onClick={() => selectFinding(item)}
      >
        <div className="risk-row-identity">
          <div className="risk-row-badges">
            {item.isSafety ? (
              <span className="badge badge-danger">P0 安全</span>
            ) : item.isBrandCompliance ? (
              <span className="badge badge-warning">P1 品牌合规</span>
            ) : (
              <span className="badge badge-warning">{item.priority} 风险</span>
            )}
            {secondaryChip && (
              <span className={`badge ${item.handoffState === 'in_progress' ? 'badge-info' : 'badge-neutral'}`}>
                {secondaryChip}
              </span>
            )}
            {showPerCardSkuBadge && <span className="badge badge-neutral">{item.sku}</span>}
            {item.isSample && <span className="sample-note">示例数据</span>}
          </div>
          <h3 className="risk-row-title">{item.title}</h3>
        </div>

        <MetricCompare
          variant="row"
          higherIsBetter={false}
          insufficient={item.insufficientSample}
          dangerAccent={item.isSafety}
          ratePct={usePub ? item.ownPublicRatePct : item.metric.ratePct}
          rateText={item.metric.rate}
          rateLabel={item.metric.rateLabel}
          numerator={usePub ? item.ownPublicNumerator! : item.metric.numerator}
          denominator={usePub ? item.ownPublicDenominator! : item.metric.denominator}
          denominatorUnit={usePub ? '公开评论' : '可计数样本'}
          compMedianPct={item.competitorMedianRatePct}
          allChannelRatePct={usePub ? item.metric.ratePct : null}
          allChannelRateText={usePub ? item.metric.rate : undefined}
          allChannelNumerator={usePub ? item.metric.numerator : undefined}
          allChannelDenominator={usePub ? item.metric.denominator : undefined}
          extraRefText={extraRef}
          hideComp={isCsRole}
          csInfoText={isCsRole ? csInfo : null}
          titleTooltip={`${countableHint} · 95% 置信区间 ${primaryCiText}（点开抽屉看完整统计与原话）`}
        />

        <div className="risk-row-action">
          <span className="risk-row-who" title={cardFooterTarget(item)}>
            {cardFooterTarget(item)}
          </span>
          <button
            type="button"
            className={`btn btn-sm card-link-btn ${
              item.isSafety && item.handoffState !== 'in_progress' && item.handoffState !== 'closed_improved'
                ? 'btn-primary'
                : 'btn-secondary'
            }`}
            aria-label={`${cardCtaLabel(item)}：${item.title}`}
            onClick={(e) => {
              e.stopPropagation();
              selectFinding(item);
            }}
          >
            {cardCtaLabel(item)}
          </button>
        </div>

        {quoteLine && (
          <ExpandableQuoteText
            text={quoteLine}
            lines={2}
            collapseThreshold={WORKBENCH_CONFIG.quoteCollapseChars.compactRow}
            className="risk-row-quote"
          />
        )}
      </article>
    );
  };

  // Compact Opportunity Card (Wireframe 01 right column) — max 1 clickable button inside clickable card
  const renderOpportunityCard = (item: FindingItem) => {
    const spotlight = highlightedFindingId === item.id;
    const q0 = item.quotes[0];
    const quoteLine = q0 ? (q0.zh && q0.zh.trim() ? q0.zh.trim() : q0.original.trim()) : '';

    const hasPublic =
      !item.insufficientSample &&
      item.ownPublicRatePct !== null &&
      item.ownPublicRatePct !== undefined &&
      item.ownPublicNumerator !== null &&
      item.ownPublicNumerator !== undefined &&
      item.ownPublicDenominator !== null &&
      item.ownPublicDenominator !== undefined &&
      item.ownPublicDenominator > 0;

    const cmp = hasPublic
      ? formatComparisonDelta(item.ownPublicRatePct, item.competitorMedianRatePct, { higherIsBetter: true })
      : null;

    // Stage 2 Work Package 1: Polarity badge never contradicts gap direction
    let polarityLabel = item.sellingPointBadgeCn ?? item.opportunityType ?? item.category;
    let polarityTone = item.isDifferentiatedAdvantage ? 'badge-success' : 'badge-info';
    if (cmp?.isWorse && polarityLabel.includes('差异化')) {
      polarityLabel = '观察（低于竞品）';
      polarityTone = 'badge-neutral';
    } else if (cmp?.isWorse && polarityLabel === '纯净正向 · 未领先竞品') {
      polarityLabel = '观察（低于竞品）';
      polarityTone = 'badge-neutral';
    }

    const extraRef =
      isProductRole && !item.insufficientSample
        ? `95% 置信区间 ${
            hasPublic && item.ownPublicCiPct
              ? `${item.ownPublicCiPct[0].toFixed(1)}%–${item.ownPublicCiPct[1].toFixed(1)}%`
              : item.metric.range95
          }`
        : null;

    return (
      <article
        key={item.id}
        data-finding-id={item.id}
        data-handoff-state={item.handoffState ?? 'none'}
        data-insufficient={item.insufficientSample ? 'true' : 'false'}
        className={`opp-compact-card ${spotlight ? 'finding-card-spotlight' : ''}`}
        onClick={() => selectFinding(item)}
      >
        <div className="row" style={{ gap: 5, flexWrap: 'wrap' }}>
          <span className={`badge ${polarityTone}`}>{polarityLabel}</span>
          {item.handoffState === 'in_progress' && <span className="badge badge-info">已交接</span>}
          {item.handoffState === 'closed_improved' && <span className="badge badge-success">已闭环</span>}
          {showPerCardSkuBadge && <span className="badge badge-neutral">{item.sku}</span>}
          {item.isSample && <span className="sample-note">示例数据</span>}
        </div>

        <h3 className="opp-compact-title">{item.title}</h3>

        <MetricCompare
          variant="card"
          higherIsBetter={true}
          insufficient={item.insufficientSample}
          ratePct={hasPublic ? item.ownPublicRatePct : item.metric.ratePct}
          rateText={item.metric.rate}
          rateLabel="好评提及率"
          numerator={hasPublic ? item.ownPublicNumerator! : item.metric.numerator}
          denominator={hasPublic ? item.ownPublicDenominator! : item.metric.denominator}
          denominatorUnit={hasPublic ? '公开评论' : '可计数样本'}
          compMedianPct={item.competitorMedianRatePct}
          allChannelRatePct={hasPublic ? item.metric.ratePct : null}
          allChannelRateText={hasPublic ? item.metric.rate : undefined}
          allChannelNumerator={hasPublic ? item.metric.numerator : undefined}
          allChannelDenominator={hasPublic ? item.metric.denominator : undefined}
          extraRefText={extraRef}
        />

        {quoteLine && (
          <ExpandableQuoteText
            text={quoteLine}
            lines={3}
            collapseThreshold={WORKBENCH_CONFIG.quoteCollapseChars.compactCard}
            className="opp-compact-quote"
          />
        )}

        <div className="opp-compact-footer">
          <span className="opp-compact-who" title={cardFooterTarget(item)}>
            交给：{item.handoffTarget}
          </span>
          <button
            type="button"
            className="btn btn-secondary btn-sm card-link-btn"
            style={{ flexShrink: 0 }}
            aria-label={`${cardCtaLabel(item)}：${item.title}`}
            onClick={(e) => {
              e.stopPropagation();
              selectFinding(item);
            }}
          >
            {cardCtaLabel(item)}
          </button>
        </div>
      </article>
    );
  };

  const matrixLeadStrip = !firstUse ? (() => {
    const cmp = leadingGap
      ? formatComparisonDelta(
          leadingGap.lead_mode === 'positive_mention_lead' ? leadingGap.own_pos_pct : leadingGap.own_neg_pct,
          leadingGap.lead_mode === 'positive_mention_lead'
            ? leadingGap.competitor_median_pos_pct
            : leadingGap.competitor_median_neg_pct,
          { higherIsBetter: leadingGap.lead_mode === 'positive_mention_lead' }
        )
      : null;
    return (
      <div className="card-subtle overview-matrix-strip" style={{ padding: '8px 10px', marginTop: 8, fontSize: 'var(--text-xs)' }}>
        <div className="row-between" style={{ gap: 6 }}>
          <span style={{ color: 'var(--ink-secondary)' }}>
            {leadingGap && cmp
              ? `「${leadingGap.theme_name}」${cmp.directionText}（${cmp.qualityText}）`
              : '查看 1+10 全维度竞品对比'}
          </span>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            style={{ padding: '2px 6px', flexShrink: 0 }}
            onClick={() => onNavigate(buildRouteWithContext('/products', filters, { section: 'matrix' }))}
          >
            1+10 对比矩阵 →
          </button>
        </div>
      </div>
    );
  })() : null;

  const effectCompactCard = (
    <section
      className="card"
      aria-label="口碑效果回看"
      style={{ padding: '10px 12px', marginTop: 10 }}
    >
      <div className="row-between" style={{ marginBottom: 4 }}>
        <strong style={{ fontSize: 'var(--text-sm)' }}>口碑效果回看</strong>
        <span className={`badge ${activeActionsCount > 0 ? 'badge-info' : 'badge-neutral'}`}>
          {activeActionsCount} 项进行中
        </span>
      </div>
      {totalActionsCount === 0 && !(firstUse && showSample) ? (
        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginBottom: 8 }}>
          交接后自动追踪 +7/+21/+30 天口碑变化
        </div>
      ) : firstUse && showSample ? (
        <div className="stack-xs" style={{ marginBottom: 8 }}>
          {EFFECT_REVIEW_ITEMS.slice(0, 1).map((item) => (
            <div key={item.id} style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
              <span className="sample-note">示例数据</span> · {item.title}（{item.sentimentDelta21d}）
            </div>
          ))}
        </div>
      ) : (
        <div style={{ marginBottom: 8 }}>
          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', marginBottom: 6 }}>
            累计交接 {totalActionsCount} 项 · 已落地追踪 {launchedActionsCount} 项 · 已改善 {improvedActionsCount} 项
            {relapsedActionsCount > 0 ? ` · 复发 ${relapsedActionsCount} 项` : ''}
          </div>
          <LiveActionList
            compact
            limit={2}
            refreshKey={handoffCount + refreshVersion}
            emptyActionLabel="定位 P0 安全项"
            onEmptyAction={jumpToP0}
          />
        </div>
      )}
      <button
        type="button"
        className="btn btn-secondary btn-sm"
        onClick={() => onNavigate('/actions')}
      >
        查看效果回看 →
      </button>
    </section>
  );

  const urgentColumn = (
    <section data-section="urgent">
      <div className="overview-sec-head">
        <h2 className="section-title" id="urgent-heading" tabIndex={-1}>
          <span>{URGENT_SECTION_TITLES[role]}</span>
          <span className="badge badge-danger">
            {isBrandRole
              ? `共 ${nonSafetyUrgent.length} 项`
              : `P0 ${safetyItems.length} · P1 ${p1UrgentCount} · 共 ${allUrgentCount} 项`}
          </span>
        </h2>
        <div className="row" style={{ gap: 8 }}>
          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>P0 固定置顶</span>
          {!firstUse &&
            stats &&
            (isBrandRole ? remainingBrandDetractorCount > 0 || showAllUrgent : remainingUrgentCount > 0 || showAllUrgent) && (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => setShowAllUrgent((v) => !v)}
              >
                {showAllUrgent
                  ? '收起至重点项'
                  : `查看全部 ${isBrandRole ? nonSafetyUrgent.length : allUrgentCount} 项`}
              </button>
            )}
        </div>
      </div>

      <div className="stack-sm">
        {!firstUse && statsRes.state === 'loading' && (
          <StateView kind="loading" variant="block" skeletonRows={2} loadingLabel="正在读取本工作区重点发现…" />
        )}
        {!firstUse && statsRes.state === 'ready' && (isBrandRole ? brandDetractorItems : urgentItems).length === 0 && (
          <StateView
            kind="empty"
            variant="inline"
            title="当前暂无需要立刻处理的负面发现"
            message="已收集的可计数样本中暂无明显负面集中项，系统会持续监测并自动置顶任何安全提醒。"
          />
        )}
        {(isBrandRole ? brandDetractorItems : urgentItems).map(renderRiskRow)}

        {!firstUse && !showAllUrgent && !isBrandRole && remainingUrgentCount > 0 && (
          <div style={{ fontSize: 11, color: 'var(--ink-muted)', paddingTop: 2 }}>
            {hiddenP1Items.length > 0
              ? `+ ${hiddenP1Items.length} 项 P1（${hiddenP1Items
                  .slice(0, 2)
                  .map((x) => x.title)
                  .join('、')}）· 其余 ${Math.max(0, remainingUrgentCount - hiddenP1Items.length)} 项低优风险收在“查看全部”`
              : `+ 其余 ${remainingUrgentCount} 项低优风险收在“查看全部”`}
          </div>
        )}
      </div>
    </section>
  );

  const opportunityColumn = (
    <section data-section="opportunity">
      <div className="overview-sec-head">
        <h2 className="section-title" id="opportunity-heading" tabIndex={-1}>
          <span>{OPP_SECTION_TITLES[role]}</span>
          <span className="badge badge-info">共 {allOpportunityCount} 项</span>
        </h2>
        {!firstUse && stats && (remainingOppCount > 0 || oppMode === 'all' || isCsRole) && (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            style={{ border: '1px solid var(--border-hairline)', padding: '2px 8px' }}
            onClick={() => {
              if (isCsRole) {
                setOppDisplayOverride(oppMode === 'collapsed' ? 'all' : 'collapsed');
              } else {
                setOppDisplayOverride(oppMode === 'all' ? 'default' : 'all');
              }
            }}
          >
            {isCsRole
              ? oppMode === 'collapsed'
                ? `展开 ${allOpportunityCount} 项`
                : '折叠'
              : oppMode === 'all'
                ? '收起'
                : `全部 ${allOpportunityCount} 项`}
          </button>
        )}
      </div>

      {isCsRole && oppMode === 'collapsed' && !firstUse ? (
        <div className="card-subtle" style={{ padding: '10px 12px', fontSize: 'var(--text-xs)' }} data-testid="cs-opp-collapsed-bar">
          <div style={{ color: 'var(--ink-secondary)' }}>
            客服视角优先处理客诉；{allOpportunityCount} 项正向卖点可按需展开供售前答疑参考。
          </div>
        </div>
      ) : !firstUse && statsRes.state === 'ready' && opportunityItems.length === 0 ? (
        <StateView
          kind="empty"
          variant="inline"
          title="当前暂无可展示的正向卖点机会"
          message="随着更多好评与多语种评论入库，系统会自动汇总高频优势主题。"
        />
      ) : (
        <div className="stack-sm">{opportunityItems.map(renderOpportunityCard)}</div>
      )}

      {matrixLeadStrip}
    </section>
  );

  return (
    <div>
      {/* Unified Sticky ContextBar (same DOM across Overview, Products, Product Detail, Query) */}
      {!firstUse && (
        <ContextBar
          role={role}
          onRoleChange={switchRole}
          filters={filters}
          onFiltersChange={setFilters}
          available={stats?.available_filters}
          vineExcludedCount={stats?.vine_excluded_count}
          freshness={stats?.data_freshness}
          syncingFreshness={syncingFreshness}
          freshnessSyncedMsg={freshnessSyncedMsg}
          onSyncFreshness={() => void handleRefresh()}
          ownProducts={showPerCardSkuBadge ? ownProductsList : undefined}
          selectedOwnProductId={selectedOwnProductId}
          onOwnProductChange={setSelectedOwnProductId}
          hitSummary={activeFilterHitSummary}
          highlightVine={isOpsRole}
          trailingSlot={
            stats?.extended_scenarios ? (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                style={{ padding: '2px 8px', fontSize: 11, border: '1px solid var(--border-hairline)' }}
                onClick={() => onNavigate('/connectors?tab=extended')}
                title="物流、售前问答与 AI 搜索可见度扩展能力入口"
              >
                扩展能力 {extendedLiveCount}/3
              </button>
            ) : undefined
          }
        />
      )}

      {/* Compact 1-row Page Header */}
      <div className="page-header-compact" data-testid="page-header-compact">
        <div style={{ minWidth: 0 }}>
          <h1 className="page-title">
            <span>{stats?.workspace_name ? `${stats.workspace_name} · 客户声音总览` : '客户声音总览'}</span>
            <InfoPopover label="查看总览口径与角色说明" title="口径与当前视角说明">
              <div>
                <strong>{role}视角：</strong>
                {ROLE_FOCUS_SUMMARY[role]}
              </div>
              <div style={{ marginTop: 6 }}>{countableHint}</div>
              <div style={{ marginTop: 4 }}>
                主对比一律使用公开评论同口径对比有效竞品中位数；安全风险（P0）在任何视角与筛选下固定置顶。
              </div>
            </InfoPopover>
          </h1>
          <p className="page-subtitle">{compactHeaderSub}</p>
        </div>

        {!firstUse && (
          <div className="overview-header-actions">
            <div
              className="quick-query-wrap"
              onBlur={(e) => {
                if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                  setQueryFocused(false);
                }
              }}
            >
              <form
                className="query-bar quick-query-bar"
                style={{ minWidth: 256 }}
                onSubmit={handleQuerySubmit}
                role="search"
                aria-label="智能查数"
              >
                <input
                  type="text"
                  className="query-input"
                  aria-label="输入数据问题"
                  value={query}
                  onFocus={() => setQueryFocused(true)}
                  onKeyDown={(e) => {
                    if (e.key === 'Escape') setQueryFocused(false);
                  }}
                  onChange={(e) => {
                    setQuery(e.target.value);
                    if (handoffPrompt) setHandoffPrompt(null);
                  }}
                  placeholder={roleQueryPlaceholder}
                />
                <button type="submit" className="btn btn-primary btn-sm">
                  查数
                </button>
              </form>

              {queryFocused && (
                <div className="quick-query-popover" role="region" aria-label="快捷查数建议">
                  <div className="row-between" style={{ marginBottom: 6, gap: 8 }}>
                    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', fontWeight: 600 }}>
                      快捷查数
                    </span>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => {
                        setQueryFocused(false);
                        onNavigate('/workbench/new');
                      }}
                    >
                      前往「查数」页 →
                    </button>
                  </div>
                  <div className="row" style={{ gap: 6 }}>
                    {quickQueryIntents.map((intent) => (
                      <button
                        key={intent.label}
                        type="button"
                        className="btn btn-secondary btn-sm"
                        style={{ fontWeight: 500 }}
                        onClick={() => {
                          setQuery(intent.query);
                          runQuickQuery(intent.query);
                        }}
                      >
                        {intent.label}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>

            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onNavigate('/onboarding')}
            >
              新增监测
            </button>
          </div>
        )}
      </div>

      <div className="stack-md">
        {handoffPrompt && (
          <div className="handoff-notice">
            <div>
              <div style={{ fontWeight: 700, color: 'var(--chart-blue-6)', marginBottom: 4 }}>
                检测到执行/撰写需求：「{handoffPrompt}」
              </div>
              <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                客户声音工作台专注查数、原话核验与效果回看，不直接起草文案或对外发送。你可以将相关原话与指标一键打包交给{' '}
                <strong>Sage App 的专家</strong> 完成撰写与审批。
              </p>
            </div>
            <div className="row" style={{ flexShrink: 0 }}>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={async () => {
                  const prompt = handoffPrompt;
                  setHandoffPrompt(null);
                  if (!primaryProductId) {
                    onToast('当前工作区还没有监测商品，请先添加商品后再交给专家。');
                    return;
                  }
                  const result = await postActionHandoff({
                    product_id: primaryProductId,
                    title: prompt,
                    severity: 'P2',
                    item_type: 'action',
                  });
                  if (result.live && result.data) setHandoffCount((n) => n + 1);
                  onToast(
                    result.live && result.data
                      ? `已打包交给专家，当前状态：${result.data.status_cn}。请在 Sage App 中继续起草。`
                      : failureToastMessage(result.kind, '本次未能交给专家。', '请稍后重试。')
                  );
                }}
              >
                打包交给专家
              </button>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setHandoffPrompt(null)}>
                收起
              </button>
            </div>
          </div>
        )}

        {statsRes.state === 'failed' && (
          <FailureState kind={statsRes.kind} what="总览统计" onRetry={reloadStats} variant="bar" />
        )}

        <DataLineageBar lineage={stats?.data_lineage} />

        {/* Role-Specific 4-Tile KPI Pulse */}
        {renderRoleKpiGrid()}

        {/* Optional Financial Loss / Ads-Pain Callouts (only when real tables are connected) */}
        {!firstUse && isBossRole && stats?.financial_loss && (
          <div
            className="card-subtle row-between"
            role="region"
            aria-label="退货与质保直接损失估算"
            data-testid="overview-financial-loss"
            style={{ padding: '8px 12px', gap: 8, borderLeft: '4px solid var(--status-warning)' }}
          >
            <div className="row" style={{ gap: 8 }}>
              <span className="badge badge-warning">经营损失估算</span>
              <strong className="mono" style={{ fontSize: 'var(--text-sm)', color: 'var(--status-danger)' }}>
                {stats.financial_loss.currency}{' '}
                {stats.financial_loss.estimated_total_loss.toLocaleString('en-US', {
                  minimumFractionDigits: 2,
                  maximumFractionDigits: 2,
                })}
              </strong>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                {stats.financial_loss.formula_note}
              </span>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() =>
                onNavigate(
                  buildRouteWithContext(primaryProductId ? `/products/${primaryProductId}` : '/products', filters)
                )
              }
            >
              单品成本明细 →
            </button>
          </div>
        )}

        {!firstUse && isOpsRole && stats?.ads_pain_cross?.available && stats.ads_pain_cross.leak_terms.length > 0 && (
          <div
            className="card-subtle row-between"
            role="region"
            aria-label="广告搜索词漏斗预警"
            data-testid="overview-ads-pain-callout"
            style={{ padding: '8px 12px', gap: 8, borderLeft: '4px solid var(--chart-blue-1)' }}
          >
            <div className="row" style={{ gap: 8 }}>
              <span className="badge badge-info">广告×口碑交叉诊断</span>
              <strong style={{ fontSize: 'var(--text-xs)' }}>
                发现 {stats.ads_pain_cross.leak_terms.length} 个高花费低转化预警词关联高频差评
              </strong>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() =>
                onNavigate(
                  buildRouteWithContext(
                    primaryProductId ? `/products/${primaryProductId}` : '/products',
                    filters,
                    { tab: '卖点与竞品对比' }
                  )
                )
              }
            >
              查看广告词对照 →
            </button>
          </div>
        )}

        {!firstUse && stats && stats.total_voices === 0 && hasActiveContextFilters(filters) && (
          <StateView
            kind="empty"
            variant="inline"
            title="当前筛选范围内暂无符合条件的评价"
            message="当前筛选组合命中 0 条样本，可放宽时间窗、站点或渠道条件查看完整结论。"
            actionLabel="一键重置筛选"
            onAction={() => {
              setSelectedOwnProductId('');
              setFilters({ window_days: null, country: null, source_domain: null, include_vine: false });
            }}
          />
        )}

        {firstUse && stats && (
          <section className="stack-md" aria-label="开始使用">
            <StateView
              kind={setupStage === 'collecting' ? 'computing' : 'not_connected'}
              tag={setupStage === 'collecting' ? '收集中' : '未接入'}
              title={setupStage === 'collecting' ? '正在收集第一批评论' : '还没有接入你的商品数据'}
              message={
                setupStage === 'collecting'
                  ? `已监测 ${stats.monitored_products_count} 个商品${
                      stats.connected_sources_count ? `，已连接 ${stats.connected_sources_count} 个数据源` : ''
                    }。评论到齐后，这里自动显示结论，通常需要 5–8 分钟。你可以先关掉页面。`
                  : '贴 1 个商品链接就能开始。接入前这里不显示任何数字，也不会扣费。'
              }
              actionLabel={setupStage === 'collecting' ? '查看建档进度' : '贴商品链接开始'}
              onAction={() => onNavigate('/onboarding')}
              secondaryLabel={setupStage === 'collecting' ? '连接更多数据源' : '先连接店铺'}
              onSecondary={() => onNavigate('/connectors')}
            />
            <div className="card stack-sm">
              <h2 className="section-title">接入后这里会显示什么</h2>
              <ol className="first-use-steps">
                <li>贴 1 个商品链接（Amazon、Shopify 或 Walmart）。系统自动配 3 个竞品，你可以更换。</li>
                <li>连接店铺（可选）。连上后可以看退货原因、买家消息和客服工单。</li>
                <li>首批结论出来后，这里自动显示「现在要你处理」和「值得抓住的机会」，安全问题始终排在最前。</li>
              </ol>
              <div>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  aria-expanded={showSample}
                  onClick={() => setShowSample((v) => !v)}
                >
                  {showSample ? '收起示例总览' : '先看示例总览'}
                </button>
              </div>
            </div>
            {showSample && (
              <div className="card-subtle row-between" role="note" style={{ gap: 8, padding: 12 }}>
                <div className="row" style={{ gap: 8 }}>
                  <span className="sample-note">示例数据</span>
                  <span style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                    下面是示例商家「暖芽母婴」的总览，只用来展示接入后的样子，不是你的店铺数据。
                  </span>
                </div>
                <div className="segmented" role="group" aria-label="角色视角切换">
                  {ROLES.map((r) => (
                    <button
                      key={r}
                      type="button"
                      aria-pressed={role === r}
                      className={`segmented-btn ${role === r ? 'active' : ''}`}
                      onClick={() => switchRole(r)}
                    >
                      {r}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </section>
        )}

        {/* Main 2-Column Decision Flow (Wireframe 01) */}
        {(!firstUse || showSample) && (
          <div className="overview-two-col">
            <div className="stack-md">
              {isBrandRole ? (
                <>
                  {safetyItems.length > 0 && (
                    <section data-section="p0-pin" aria-label="P0 安全红线置顶">
                      <div className="overview-sec-head">
                        <h2 className="section-title" id="p0-pin-heading" tabIndex={-1}>
                          <span>P0 安全红线置顶</span>
                          <span className="badge badge-danger">{safetyItems.length} 项高危</span>
                        </h2>
                        <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>P0 固定置顶</span>
                      </div>
                      <div className="stack-sm">{safetyItems.map(renderRiskRow)}</div>
                    </section>
                  )}
                  {opportunityColumn}
                </>
              ) : (
                urgentColumn
              )}
            </div>

            <aside aria-label={isBrandRole ? '品牌口碑减分项与口碑效果回看' : '值得抓住的机会与口碑效果回看'}>
              {isBrandRole ? urgentColumn : opportunityColumn}
              {effectCompactCard}
            </aside>
          </div>
        )}
      </div>
    </div>
  );
};
