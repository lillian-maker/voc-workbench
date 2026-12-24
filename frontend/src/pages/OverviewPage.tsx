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
import { hasActiveContextFilters } from '../components/ContextBar';
import { DataLineageBar } from '../components/DataLineageBar';
import { ExpandableQuoteText } from '../components/ExpandableQuoteText';
import { InfoPopover } from '../components/InfoPopover';
import { LiveActionList } from '../components/LiveActionList';
import { formatComparisonDelta } from '../components/MetricCompare';
import { FailureState, failureToastMessage, formatAge, StateView } from '../components/StateView';
import {
  SageBadge,
  SageBadgeVariant,
  SageButton,
  SageCheckbox,
  SageSegmentedControl,
  SageSelect,
  SageSelectOption,
} from '../components/ui';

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

const ROLE_SEGMENT_OPTIONS = ROLES.map((r) => ({ value: r, label: r }));

const TIME_WINDOW_OPTIONS: readonly SageSelectOption[] = [
  { value: '', label: '全部时间' },
  { value: '30', label: '近 30 天' },
  { value: '90', label: '近 90 天' },
  { value: '180', label: '近 180 天' },
];

function fmtShortTime(iso?: string | null): string {
  if (!iso) return '刚刚';
  return formatLocalDateTime(iso, { short: true }) || '刚刚';
}

function compactSourceName(name: string): string {
  return name.replace(/\s*(独立站|客服工单)$/, '').trim() || name;
}

function compactWorkspaceHeading(rawName?: string | null): string {
  if (!rawName || !rawName.trim()) return '客户声音总览';
  const cleaned = rawName.replace(/\s*Launch\s+Workspace$/i, '').replace(/\s+Workspace$/i, '').trim();
  return `${cleaned || rawName.trim()} · 客户声音总览`;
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

function computeEffectiveRatePct(
  ratePct: number | null | undefined,
  numerator: number,
  denominator: number
): number | null | undefined {
  if (ratePct === null || ratePct === undefined) return ratePct;
  if (denominator > 0 && numerator >= 0) {
    const exact = (numerator / denominator) * 100;
    if (Math.abs(exact - ratePct) <= 0.06) {
      return exact;
    }
  }
  return ratePct;
}

const ROLE_FOCUS_SUMMARY: Record<RolePerspective, string> = {
  老板: '聚焦经营风险定级、竞品位次与闭环推进度（紧凑经营视图，展开原文与完整建议在抽屉内查看）。',
  产品: '聚焦硬件/功能故障根因、样本统计严谨度与 95% 置信区间（在数据带与双语原话中展开）。',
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

  const resetAllFilters = () => {
    setSelectedOwnProductId('');
    setFilters({ window_days: null, country: null, source_domain: null, include_vine: false });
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
    const bd = stats.own_sample_breakdown;
    const pubCnt = bd?.public_review ?? 0;
    const allCnt = bd?.labeled_countable ?? stats.own_countable_voices_count ?? stats.total_voices;
    const samplePart =
      pubCnt > 0 && allCnt > 0
        ? ` · 公开同口径 ${pubCnt.toLocaleString('en-US')} / 全渠道 ${allCnt.toLocaleString('en-US')} 条`
        : allCnt > 0
          ? ` · 已打标可计数 ${allCnt.toLocaleString('en-US')} 条`
          : '';
    return `本品 ${ownProductCount} 款 · 对标 ${stats.competitor_products_count} 款竞品${samplePart}`;
  }, [stats, statsRes.state, setupStage, ownProductCount]);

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

  // Phase 1 SageSelect options derived from real available_filters
  const countrySelectOptions = useMemo<SageSelectOption[]>(() => {
    const countries = stats?.available_filters?.countries ?? [];
    const allLabel =
      countries.length > WORKBENCH_CONFIG.maxVisibleSitePills
        ? `全部 ${countries.length} 站`
        : countries.length > 0
          ? `全部 (${countries.join('/')})`
          : '全部站点';
    return [
      { value: '', label: allLabel },
      ...countries.map((c) => ({ value: c, label: `${c} 站` })),
    ];
  }, [stats?.available_filters?.countries]);

  const sourceSelectOptions = useMemo<SageSelectOption[]>(() => {
    const sources = stats?.available_filters?.sources ?? [];
    const staleDomains = stats?.data_freshness?.is_stale ? stats?.data_freshness?.stale_domains : undefined;
    const publicSources = sources.filter((s) => !isPrivateSourceDomain(s.domain));
    const privateSources = sources.filter((s) => isPrivateSourceDomain(s.domain));
    const privateTotal = privateSources.reduce((acc, s) => acc + s.count, 0);
    const out: SageSelectOption[] = [{ value: '', label: '全部渠道' }];
    for (const ps of publicSources) {
      out.push({
        value: ps.domain,
        label: `${ps.label_cn || localizeDomainCn(ps.domain)} (${ps.count})`,
      });
    }
    if (privateTotal > 0) {
      out.push({ value: 'private_all', label: `全部私有渠道 (${privateTotal})` });
    }
    for (const s of privateSources) {
      const lag = staleDomains?.[s.domain] ? ` · ${formatAge(staleDomains[s.domain].age_hours)}` : '';
      out.push({
        value: s.domain,
        label: `${s.label_cn || localizeDomainCn(s.domain)} (${s.count})${lag}`,
      });
    }
    return out;
  }, [stats?.available_filters?.sources, stats?.data_freshness]);

  const ownProductSelectOptions = useMemo<SageSelectOption[]>(() => {
    return [
      { value: '', label: `全部本品 (${ownProductsList.length})` },
      ...ownProductsList.map((op) => ({ value: op.product_id, label: `${op.title} (${op.sku})` })),
    ];
  }, [ownProductsList]);

  const freshnessInfo = useMemo(() => {
    const freshness = stats?.data_freshness;
    const staleSources = freshness?.is_stale ? freshness.stale_sources ?? [] : [];
    const oldestStaleHours = staleSources.some((s) => s.age_hours === null)
      ? null
      : staleSources.length > 0
        ? Math.max(0, ...staleSources.map((s) => s.age_hours ?? 0))
        : freshness?.age_hours ?? null;
    const staleNames = staleSources.map((s) => compactSourceName(s.name_cn)).filter(Boolean).join('、');
    const staleAgeText = formatAge(oldestStaleHours);
    return {
      isStale: Boolean(freshness?.is_stale),
      staleNames,
      staleAgeText,
    };
  }, [stats?.data_freshness]);

  const vineCount = stats?.available_filters?.vine_count ?? 0;
  const vineExcludedCount = stats?.vine_excluded_count ?? 0;
  const excludeVine = !filters.include_vine;
  const vineTooltip = excludeVine
    ? vineCount > 0
      ? `默认勾选：已排除 ${vineExcludedCount || vineCount} 条 Amazon Vine 赠品评价`
      : '默认勾选：排除 Amazon Vine 赠品评价（当前含 0 条）'
    : `已取消排除：当前纳入 ${vineCount} 条 Vine 评价`;
  const vineLabelText =
    vineCount > 0
      ? excludeVine
        ? `已排除 ${vineExcludedCount || vineCount} 条 Vine`
        : `已纳入 ${vineCount} 条 Vine`
      : '排除 Vine';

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
    const p0ShortTokens = p0Pills.map((name) => name.slice(0, 2)).filter(Boolean);
    const p0SubIssue =
      p0ShortTokens.length > 0 ? `${p0ShortTokens.join(' · ')}（全部置顶）` : '暂无安全预警';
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
        <section className="kpi-pulse-grid" aria-label="经营健康脉搏" data-role="产品">
          <button
            type="button"
            className={`kpi-pulse-tile ${kp.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
            onClick={jumpToP0}
          >
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">P0 安全预警</span>
              {kp.p0_safety_count > 0 ? (
                <SageBadge variant="risk">置顶</SageBadge>
              ) : (
                <SageBadge variant="neutral">正常</SageBadge>
              )}
            </div>
            <div className="kpi-pulse-value-row">
              <strong
                className="kpi-pulse-value"
                style={{ color: kp.p0_safety_count > 0 ? 'var(--signal-risk)' : 'var(--signal-verified)' }}
              >
                {kp.p0_safety_count} 项
              </strong>
            </div>
            <span className="kpi-pulse-sub">{roleKpiMetrics.p0SubIssue}</span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={() => jumpToSection('urgent-heading')}>
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">硬件/功能负面</span>
              <SageBadge variant="amber">占 {roleKpiMetrics.hwNegPct}%</SageBadge>
            </div>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{roleKpiMetrics.hwNegCount} 条</strong>
            </div>
            <span className="kpi-pulse-sub">{roleKpiMetrics.hwNamesShort}</span>
          </button>

          <button
            type="button"
            className="kpi-pulse-tile"
            title={
              primaryOwn?.nps_ci
                ? `95% 置信区间 ${fmtNps(primaryOwn.nps_ci[0])} 至 ${fmtNps(primaryOwn.nps_ci[1])}（${ratedCount} 条含星级）`
                : undefined
            }
            onClick={() => onNavigate(productDetailRoute)}
          >
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">可计数样本</span>
              <SageBadge variant="verified">NPS {fmtNps(kp.own_nps_estimate)}</SageBadge>
            </div>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{ownCountable} 条</strong>
            </div>
            <span className="kpi-pulse-sub">
              {primaryOwn?.nps_ci
                ? `95% 区间 ${fmtNps(primaryOwn.nps_ci[0])}~${fmtNps(primaryOwn.nps_ci[1])} · ${ratedCount} 条含星级`
                : `${ratedCount} 条含星级 · 点击看明细`}
            </span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={handleActionsKpiClick}>
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">待研发闭环</span>
              <SageBadge variant={kp.relapsed_actions_count > 0 ? 'risk' : 'neutral'}>
                {kp.relapsed_actions_count > 0
                  ? `复发 ${kp.relapsed_actions_count}`
                  : roleKpiMetrics.rdActiveCount > 0
                    ? '进行中'
                    : '待发起'}
              </SageBadge>
            </div>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{roleKpiMetrics.rdActiveCount} 项</strong>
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
        <section className="kpi-pulse-grid" aria-label="经营健康脉搏" data-role="品牌">
          <button type="button" className="kpi-pulse-tile" onClick={() => onNavigate(matrixRoute)}>
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">正向口碑优势</span>
              <SageBadge variant="verified">{brandGap ? brandGap.qualityText : '对标'}</SageBadge>
            </div>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value" style={{ color: 'var(--signal-verified)' }}>
                {brandGap ? brandGap.shortDirectionText : '—'}
              </strong>
            </div>
            <span className="kpi-pulse-sub">
              {leadingGap ? `${leadingGap.theme_name} · 直达矩阵` : '点击查看 1+10 竞品矩阵'}
            </span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={() => onNavigate(productDetailRoute)}>
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">估算 NPS</span>
              {npsCmp && !npsCmp.isFlat ? (
                <SageBadge variant={npsCmp.qualityTone === 'good' ? 'verified' : 'risk'}>
                  {npsCmp.qualityText}
                </SageBadge>
              ) : (
                <SageBadge variant="neutral">持平</SageBadge>
              )}
            </div>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{fmtNps(kp.own_nps_estimate)}</strong>
            </div>
            <span className="kpi-pulse-sub">
              {kp.competitor_nps_median !== null && kp.own_nps_estimate !== null
                ? `竞品中位 ${fmtNps(kp.competitor_nps_median)}（${fmtNps(kp.own_nps_estimate - kp.competitor_nps_median)}）· ${ratedCount} 条含星级`
                : `${ratedCount} 条含星级`}
            </span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={() => jumpToSection('opportunity-heading')}>
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">可放大正向卖点</span>
              <SageBadge variant="verified">展开 {opportunityItems.length} 项</SageBadge>
            </div>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{allOppSorted.length} 项</strong>
            </div>
            <span className="kpi-pulse-sub">
              {roleKpiMetrics.topOpp
                ? `最高好评 ${
                    roleKpiMetrics.topOpp.ownPublicRatePct != null
                      ? `${roleKpiMetrics.topOpp.ownPublicRatePct.toFixed(1)}%`
                      : roleKpiMetrics.topOpp.metric.rate
                  } · ${roleKpiMetrics.topOpp.title}`
                : '卖点反击机会已置顶'}
            </span>
          </button>

          <button
            type="button"
            className={`kpi-pulse-tile ${kp.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
            onClick={jumpToP0}
          >
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">P0 安全红线</span>
              <SageBadge variant={kp.p0_safety_count > 0 ? 'risk' : 'neutral'}>
                {kp.p0_safety_count > 0 ? '置顶' : '正常'}
              </SageBadge>
            </div>
            <div className="kpi-pulse-value-row">
              <strong
                className="kpi-pulse-value"
                style={{ color: kp.p0_safety_count > 0 ? 'var(--signal-risk)' : 'var(--signal-verified)' }}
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
        <section className="kpi-pulse-grid" aria-label="经营健康脉搏" data-role="运营">
          <button type="button" className="kpi-pulse-tile" onClick={() => onNavigate(productDetailRoute)}>
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">星级 · 健康分</span>
              {kp.rating_delta_30d !== null ? (
                <SageBadge variant={kp.rating_delta_30d >= 0 ? 'verified' : 'risk'}>
                  近30天 {kp.rating_delta_30d >= 0 ? '+' : ''}
                  {kp.rating_delta_30d.toFixed(2)}
                </SageBadge>
              ) : (
                <SageBadge variant="neutral">当期</SageBadge>
              )}
            </div>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">
                {kp.own_avg_rating !== null ? `${kp.own_avg_rating.toFixed(2)}★` : '—'}
              </strong>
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
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">升温最快风险</span>
              <SageBadge variant="amber">近21天</SageBadge>
            </div>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value" style={{ color: 'var(--signal-stale)' }}>
                {fast ? fast.metric.delta : '—'}
              </strong>
            </div>
            <span className="kpi-pulse-sub">
              {fast
                ? `${fast.title} · ${
                    fast.ownPublicRatePct != null
                      ? `${fast.ownPublicRatePct.toFixed(1)}%（${fast.ownPublicNumerator ?? 0} 条）`
                      : `${fast.metric.rate}`
                  }`
                : '暂无升温风险'}
            </span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={() => jumpToSection('opportunity-heading')}>
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">卖点反击机会</span>
              <SageBadge variant="verified">
                {roleKpiMetrics.topOpp
                  ? `好评 ${
                      roleKpiMetrics.topOpp.ownPublicRatePct != null
                        ? `${roleKpiMetrics.topOpp.ownPublicRatePct.toFixed(1)}%`
                        : roleKpiMetrics.topOpp.metric.rate
                    }`
                  : '待发现'}
              </SageBadge>
            </div>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{allOppSorted.length} 项</strong>
            </div>
            <span className="kpi-pulse-sub">已过滤非合规维度 · 点击定位</span>
          </button>

          <button
            type="button"
            className={`kpi-pulse-tile ${kp.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
            onClick={jumpToP0}
          >
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">P0 安全合规</span>
              <SageBadge variant={kp.p0_safety_count > 0 ? 'risk' : 'neutral'}>
                {kp.p0_safety_count > 0 ? '置顶' : '正常'}
              </SageBadge>
            </div>
            <div className="kpi-pulse-value-row">
              <strong
                className="kpi-pulse-value"
                style={{ color: kp.p0_safety_count > 0 ? 'var(--signal-risk)' : 'var(--signal-verified)' }}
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
        <section className="kpi-pulse-grid" aria-label="经营健康脉搏" data-role="客服">
          <button
            type="button"
            className={`kpi-pulse-tile ${kp.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
            onClick={jumpToP0}
          >
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">P0 安全客诉</span>
              <SageBadge variant="risk">
                {roleKpiMetrics.p0Date ? roleKpiMetrics.p0Date.slice(5) : '置顶'}
              </SageBadge>
            </div>
            <div className="kpi-pulse-value-row">
              <strong
                className="kpi-pulse-value"
                style={{ color: kp.p0_safety_count > 0 ? 'var(--signal-risk)' : 'var(--signal-verified)' }}
              >
                {kp.p0_safety_count} 项
              </strong>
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
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">私有渠道待关注</span>
              <SageBadge variant={roleKpiMetrics.hasStalePrivate ? 'amber' : 'verified'}>
                {roleKpiMetrics.stalePrivateBadge}
              </SageBadge>
            </div>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{roleKpiMetrics.privateTotal} 条</strong>
            </div>
            <span className="kpi-pulse-sub">{roleKpiMetrics.privateBreakdown} · 一键筛选</span>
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
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">多语种差评站点</span>
              <SageBadge variant="verified">展开全部</SageBadge>
            </div>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">
                {roleKpiMetrics.negSitesAll.length > 3
                  ? `${roleKpiMetrics.negSitesAll.length} 个站点`
                  : roleKpiMetrics.negSitesStr}
              </strong>
            </div>
            <span className="kpi-pulse-sub">
              {roleKpiMetrics.negSitesAll.slice(0, 6).join(' / ') || '暂无多语种负面'}
            </span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={handleActionsKpiClick}>
            <div className="kpi-pulse-head">
              <span className="kpi-pulse-label">已转交跟进</span>
              <SageBadge variant={kp.relapsed_actions_count > 0 ? 'risk' : 'neutral'}>
                {kp.relapsed_actions_count > 0
                  ? `复发 ${kp.relapsed_actions_count}`
                  : kp.active_actions_count > 0
                    ? '进行中'
                    : '未开始'}
              </SageBadge>
            </div>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{kp.active_actions_count} 项</strong>
            </div>
            <span className="kpi-pulse-sub">
              {totalActionsCount === 0 ? '尚无转交 · 从下方发起' : `已改善 ${kp.improved_actions_count} 项`}
            </span>
          </button>
        </section>
      );
    }

    // Default: Boss perspective
    const npsDiff =
      kp.competitor_nps_median !== null && kp.own_nps_estimate !== null
        ? kp.own_nps_estimate - kp.competitor_nps_median
        : null;
    return (
      <section className="kpi-pulse-grid" aria-label="经营健康脉搏" data-role="老板">
        <button type="button" className="kpi-pulse-tile" onClick={() => onNavigate(productDetailRoute)}>
          <div className="kpi-pulse-head">
            <span className="kpi-pulse-label">星级 · 健康分</span>
            {kp.rating_delta_30d !== null ? (
              <SageBadge variant={kp.rating_delta_30d >= 0 ? 'verified' : 'risk'}>
                近30天 {kp.rating_delta_30d >= 0 ? '+' : ''}
                {kp.rating_delta_30d.toFixed(2)}
              </SageBadge>
            ) : (
              <SageBadge variant="neutral">当期</SageBadge>
            )}
          </div>
          <div className="kpi-pulse-value-row">
            <strong className="kpi-pulse-value">
              {kp.own_avg_rating !== null ? `${kp.own_avg_rating.toFixed(2)}★` : '—'}
            </strong>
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
          <div className="kpi-pulse-head">
            <span className="kpi-pulse-label">P0 安全预警</span>
            <SageBadge variant={kp.p0_safety_count > 0 ? 'risk' : 'neutral'}>
              {kp.p0_safety_count > 0 ? '置顶' : '正常'}
            </SageBadge>
          </div>
          <div className="kpi-pulse-value-row">
            <strong
              className="kpi-pulse-value"
              style={{ color: kp.p0_safety_count > 0 ? 'var(--signal-risk)' : 'var(--signal-verified)' }}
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
          <div className="kpi-pulse-head">
            <span className="kpi-pulse-label">估算 NPS</span>
            {kp.competitor_nps_median !== null && npsCmp && !npsCmp.isFlat ? (
              <SageBadge variant={npsCmp.qualityTone === 'good' ? 'verified' : 'risk'}>
                {npsCmp.qualityText}
              </SageBadge>
            ) : (
              <SageBadge variant="neutral">持平</SageBadge>
            )}
          </div>
          <div className="kpi-pulse-value-row">
            <strong className="kpi-pulse-value">{fmtNps(kp.own_nps_estimate)}</strong>
          </div>
          <span className="kpi-pulse-sub">
            {kp.competitor_nps_median !== null && npsDiff !== null
              ? `竞品中位 ${fmtNps(kp.competitor_nps_median)}（${npsDiff >= 0 ? '+' : ''}${npsDiff.toFixed(1)}）· ${ratedCount} 条含星级`
              : `${ratedCount} 条含星级`}
          </span>
        </button>

        <button type="button" className="kpi-pulse-tile" onClick={handleActionsKpiClick}>
          <div className="kpi-pulse-head">
            <span className="kpi-pulse-label">改良闭环</span>
            <SageBadge variant={kp.relapsed_actions_count > 0 ? 'risk' : 'neutral'}>
              {kp.relapsed_actions_count > 0
                ? `复发 ${kp.relapsed_actions_count}`
                : kp.active_actions_count > 0
                  ? '进行中'
                  : '未开始'}
            </SageBadge>
          </div>
          <div className="kpi-pulse-value-row">
            <strong className="kpi-pulse-value">{kp.active_actions_count} 项</strong>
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

  // Phase 2 Vertical Aligned Metric Grid renderer (4-col fixed for risk rows, 2x2 for 2-col opp cards)
  const renderDeboxedMetricStrip = (opts: {
    ratePct?: number | null;
    rateText?: string;
    rateLabel: string;
    numerator: number;
    denominator: number;
    denominatorUnit: string;
    compMedianPct?: number | null;
    higherIsBetter: boolean;
    allChannelRatePct?: number | null;
    allChannelRateText?: string;
    allChannelNumerator?: number;
    allChannelDenominator?: number;
    extraRefText?: string | null;
    hideComp?: boolean;
    csChannelText?: string | null;
    csStarText?: string | null;
    insufficient?: boolean;
    dangerAccent?: boolean;
    titleTooltip?: string;
    layout?: 'risk-4col' | 'opp-2x2';
  }) => {
    const effRate = computeEffectiveRatePct(opts.ratePct, opts.numerator, opts.denominator);
    const mainDisplay = opts.insufficient
      ? '样本不足'
      : effRate !== null && effRate !== undefined
        ? `${(Math.round((effRate + Number.EPSILON) * 10) / 10).toFixed(1)}%`
        : opts.rateText || '—';

    const cmp =
      !opts.insufficient && !opts.hideComp && effRate !== null && effRate !== undefined
        ? formatComparisonDelta(effRate, opts.compMedianPct, { higherIsBetter: opts.higherIsBetter })
        : null;

    const signedDiffText = cmp
      ? cmp.isFlat
        ? '持平'
        : `${cmp.delta >= 0 ? '+' : ''}${cmp.delta.toFixed(1)}pp`
      : null;

    const hasDistinctAllChannel =
      !opts.insufficient &&
      opts.allChannelDenominator !== undefined &&
      opts.allChannelNumerator !== undefined &&
      opts.allChannelDenominator > 0 &&
      opts.allChannelDenominator !== opts.denominator &&
      ((opts.allChannelRatePct !== null && opts.allChannelRatePct !== undefined) || Boolean(opts.allChannelRateText));

    const allChannelValue = hasDistinctAllChannel
      ? `${
          opts.allChannelRatePct !== null && opts.allChannelRatePct !== undefined
            ? `${opts.allChannelRatePct.toFixed(2)}%`
            : opts.allChannelRateText
        }（${opts.allChannelNumerator}/${opts.allChannelDenominator}）`
      : null;

    const isOpp = opts.layout === 'opp-2x2';
    const col1Label = `${opts.rateLabel}（${opts.denominatorUnit === '公开评论' ? '公开' : '全渠道'}）`;

    return (
      <div
        className={`finding-card-metrics finding-metric-grid ${isOpp ? 'finding-metric-grid--opp' : ''}`}
        data-testid="metric-compare"
        title={opts.titleTooltip}
      >
        <div className="finding-metric-cell">
          <span className="finding-metric-label">{col1Label}</span>
          <div className="finding-metric-valrow">
            <span
              className="finding-metric-rate"
              style={opts.dangerAccent ? { color: 'var(--signal-risk)' } : undefined}
            >
              {mainDisplay}
            </span>
            <span className="finding-metric-denom">
              {opts.numerator}/{opts.denominator}
            </span>
          </div>
        </div>

        {opts.hideComp ? (
          <>
            <div className="finding-metric-cell">
              <span className="finding-metric-label">渠道构成</span>
              <div className="finding-metric-valrow">
                <span className="finding-metric-cs">{opts.csChannelText || '本品全渠道'}</span>
              </div>
            </div>
            <div className="finding-metric-cell">
              <span className="finding-metric-label">1★ 与日期</span>
              <div className="finding-metric-valrow">
                <span className="finding-metric-cs">{opts.csStarText || '—'}</span>
              </div>
            </div>
          </>
        ) : (
          <>
            <div className="finding-metric-cell">
              <span className="finding-metric-label">竞品中位</span>
              <div className="finding-metric-valrow">
                <span className="finding-metric-bench-val">
                  {!opts.insufficient && opts.compMedianPct !== null && opts.compMedianPct !== undefined
                    ? `${opts.compMedianPct.toFixed(1)}%`
                    : '—'}
                </span>
              </div>
            </div>

            <div className="finding-metric-cell">
              <span className="finding-metric-label">对标差值</span>
              <div className="finding-metric-valrow">
                {cmp && signedDiffText ? (
                  <>
                    <span className="finding-metric-gap-val">{signedDiffText}</span>
                    {!cmp.isFlat && (
                      <SageBadge variant={cmp.qualityTone === 'good' ? 'verified' : 'risk'}>
                        {cmp.qualityText}
                      </SageBadge>
                    )}
                  </>
                ) : (
                  <span className="finding-metric-muted">{opts.insufficient ? '暂不对比' : '暂无基准'}</span>
                )}
              </div>
            </div>
          </>
        )}

        <div className="finding-metric-cell">
          <span className="finding-metric-label">{opts.extraRefText && !allChannelValue ? '统计区间' : '全渠道参考'}</span>
          <div className="finding-metric-valrow">
            <span className="finding-metric-ref">
              {allChannelValue ?? (opts.extraRefText ? opts.extraRefText : `${mainDisplay}（${opts.numerator}/${opts.denominator}）`)}
            </span>
          </div>
          {allChannelValue && opts.extraRefText && (
            <span className="finding-metric-extra">{opts.extraRefText}</span>
          )}
        </div>
      </div>
    );
  };

  // 3-Layer De-boxed Risk Card (Top Fused Header -> Borderless Flat Data Strip -> Borderless #F7F9FC Quote Block)
  const renderRiskCard = (item: FindingItem) => {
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
    const csChannelText = channelComposition || '本品全渠道';
    const csStarText = [
      item.csStarSummaryCn || (quoteSampleSize > 0 ? `含 1★ ${oneStarCount}/${quoteSampleSize}` : null),
      latestDate || null,
    ]
      .filter(Boolean)
      .join(' · ');

    const isHandedOff = item.handoffState === 'in_progress' || item.handoffState === 'closed_improved';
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

    const secondaryVariant: SageBadgeVariant = isHandedOff ? 'verified' : 'neutral';
    const quoteLine = q0 ? (q0.zh && q0.zh.trim() ? q0.zh.trim() : q0.original.trim()) : '';
    const quoteMeta = q0
      ? [
          q0.sourceDomain ? localizeDomainCn(q0.sourceDomain) : '公开评论',
          q0.rating ? `${q0.rating}★` : null,
          '典型原话',
        ]
          .filter(Boolean)
          .join(' · ')
      : '';
    const productBilingualOrig =
      isProductRole && q0 && q0.lang !== 'zh' && q0.original && q0.zh && q0.original.trim() !== q0.zh.trim()
        ? q0.original.trim()
        : null;

    return (
      <article
        key={item.id}
        data-finding-id={item.id}
        data-handoff-state={item.handoffState ?? 'none'}
        data-insufficient={item.insufficientSample ? 'true' : 'false'}
        className={`sage-finding-card risk-row-card ${item.isSafety ? 'sage-finding-card--p0 risk-row-card--p0' : 'sage-finding-card--p1'} ${
          spotlight ? 'finding-card-spotlight' : ''
        }`}
        onClick={() => selectFinding(item)}
      >
        {/* 第 1 层：顶部融合行（左徽标+标题+状态，右完整不截断专家归属+操作按钮） */}
        <div className="finding-card-top">
          <div className="finding-card-title-group">
            {item.isSafety ? (
              <SageBadge variant="risk">P0 安全</SageBadge>
            ) : item.isBrandCompliance ? (
              <SageBadge variant="amber">P1 品牌合规</SageBadge>
            ) : (
              <SageBadge variant="amber">{item.priority} 风险</SageBadge>
            )}
            <h3 className="finding-card-title risk-row-title">{item.title}</h3>
            {secondaryChip && <SageBadge variant={secondaryVariant}>{secondaryChip}</SageBadge>}
            {showPerCardSkuBadge && <SageBadge variant="neutral">{item.sku}</SageBadge>}
            {item.isSample && <SageBadge variant="neutral">示例数据</SageBadge>}
          </div>

          <div className="finding-card-actions">
            <span className="finding-card-expert risk-row-who">{cardFooterTarget(item)}</span>
            <SageButton
              variant={isHandedOff ? 'secondary' : 'primary'}
              size="sm"
              className="card-link-btn"
              aria-label={`${cardCtaLabel(item)}：${item.title}`}
              onClick={(e) => {
                e.stopPropagation();
                selectFinding(item);
              }}
            >
              {cardCtaLabel(item)}
            </SageButton>
          </div>
        </div>

        {/* 第 2 层：4 列固定宽度纵向对齐指标网格 */}
        {renderDeboxedMetricStrip({
          layout: 'risk-4col',
          higherIsBetter: false,
          insufficient: item.insufficientSample,
          dangerAccent: item.isSafety,
          ratePct: usePub ? item.ownPublicRatePct : item.metric.ratePct,
          rateText: item.metric.rate,
          rateLabel: item.metric.rateLabel,
          numerator: usePub ? item.ownPublicNumerator! : item.metric.numerator,
          denominator: usePub ? item.ownPublicDenominator! : item.metric.denominator,
          denominatorUnit: usePub ? '公开评论' : '可计数样本',
          compMedianPct: item.competitorMedianRatePct,
          allChannelRatePct: usePub ? item.metric.ratePct : null,
          allChannelRateText: usePub ? item.metric.rate : undefined,
          allChannelNumerator: usePub ? item.metric.numerator : undefined,
          allChannelDenominator: usePub ? item.metric.denominator : undefined,
          extraRefText: extraRef,
          hideComp: isCsRole,
          csChannelText: isCsRole ? csChannelText : null,
          csStarText: isCsRole ? csStarText : null,
          titleTooltip: `${countableHint} · 95% 置信区间 ${primaryCiText}（点开抽屉看完整统计与原话）`,
        })}

        {/* 第 3 层：紧凑无框纯浅底原话块（2 行截断 + 底栏来源与展开全文） */}
        {quoteLine && (
          <ExpandableQuoteText
            text={quoteLine}
            originalText={productBilingualOrig}
            lines={2}
            collapseThreshold={WORKBENCH_CONFIG.quoteCollapseChars.compactRow}
            footerMeta={quoteMeta}
            className="finding-card-quote risk-row-quote"
          />
        )}
      </article>
    );
  };

  // 3-Layer De-boxed Opportunity Card (Identical 3-layer architecture)
  const renderOpportunityCard = (item: FindingItem) => {
    const spotlight = highlightedFindingId === item.id;
    const q0 = item.quotes[0];
    const quoteLine = q0 ? (q0.zh && q0.zh.trim() ? q0.zh.trim() : q0.original.trim()) : '';
    const productBilingualOrig =
      isProductRole && q0 && q0.lang !== 'zh' && q0.original && q0.zh && q0.original.trim() !== q0.zh.trim()
        ? q0.original.trim()
        : null;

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

    let polarityLabel = item.sellingPointBadgeCn ?? item.opportunityType ?? item.category;
    let polarityVariant: SageBadgeVariant = 'verified';
    if (cmp?.isWorse && polarityLabel.includes('差异化')) {
      polarityLabel = '观察（低于竞品）';
      polarityVariant = 'neutral';
    } else if (cmp?.isWorse && polarityLabel === '纯净正向 · 未领先竞品') {
      polarityLabel = '观察（低于竞品）';
      polarityVariant = 'neutral';
    }

    const extraRef =
      isProductRole && !item.insufficientSample
        ? `95% 置信区间 ${
            hasPublic && item.ownPublicCiPct
              ? `${item.ownPublicCiPct[0].toFixed(1)}%–${item.ownPublicCiPct[1].toFixed(1)}%`
              : item.metric.range95
          }`
        : null;

    const oppQuoteMeta = q0
      ? [
          q0.sourceDomain ? localizeDomainCn(q0.sourceDomain) : '公开评论',
          q0.rating ? `${q0.rating}★` : null,
          '典型好评',
        ]
          .filter(Boolean)
          .join(' · ')
      : '';

    return (
      <article
        key={item.id}
        data-finding-id={item.id}
        data-handoff-state={item.handoffState ?? 'none'}
        data-insufficient={item.insufficientSample ? 'true' : 'false'}
        className={`sage-finding-card opp-compact-card ${spotlight ? 'finding-card-spotlight' : ''}`}
        onClick={() => selectFinding(item)}
      >
        {/* 第 1 层：顶部标题行 */}
        <div className="finding-card-top finding-card-top--opp">
          <div className="finding-card-title-group">
            <SageBadge variant={polarityVariant}>{polarityLabel}</SageBadge>
            <h3 className="finding-card-title opp-compact-title">{item.title}</h3>
            {item.handoffState === 'in_progress' && <SageBadge variant="verified">已交接</SageBadge>}
            {item.handoffState === 'closed_improved' && <SageBadge variant="verified">已闭环</SageBadge>}
            {showPerCardSkuBadge && <SageBadge variant="neutral">{item.sku}</SageBadge>}
            {item.isSample && <SageBadge variant="neutral">示例数据</SageBadge>}
          </div>
        </div>

        {/* 第 2 层：2×2 纵向对齐指标网格 */}
        {renderDeboxedMetricStrip({
          layout: 'opp-2x2',
          higherIsBetter: true,
          insufficient: item.insufficientSample,
          ratePct: hasPublic ? item.ownPublicRatePct : item.metric.ratePct,
          rateText: item.metric.rate,
          rateLabel: '好评提及率',
          numerator: hasPublic ? item.ownPublicNumerator! : item.metric.numerator,
          denominator: hasPublic ? item.ownPublicDenominator! : item.metric.denominator,
          denominatorUnit: hasPublic ? '公开评论' : '可计数样本',
          compMedianPct: item.competitorMedianRatePct,
          allChannelRatePct: hasPublic ? item.metric.ratePct : null,
          allChannelRateText: hasPublic ? item.metric.rate : undefined,
          allChannelNumerator: hasPublic ? item.metric.numerator : undefined,
          allChannelDenominator: hasPublic ? item.metric.denominator : undefined,
          extraRefText: extraRef,
        })}

        {/* 第 3 层：紧凑无框纯浅底原话块 */}
        {quoteLine && (
          <ExpandableQuoteText
            text={quoteLine}
            originalText={productBilingualOrig}
            lines={2}
            collapseThreshold={WORKBENCH_CONFIG.quoteCollapseChars.compactCard}
            footerMeta={oppQuoteMeta}
            className="finding-card-quote opp-compact-quote"
          />
        )}

        {/* 底部操作行：左专家归属，右操作按钮 */}
        <div className="opp-card-footer">
          <span className="finding-card-expert opp-compact-who">{cardFooterTarget(item)}</span>
          <SageButton
            variant="secondary"
            size="sm"
            className="card-link-btn"
            aria-label={`${cardCtaLabel(item)}：${item.title}`}
            onClick={(e) => {
              e.stopPropagation();
              selectFinding(item);
            }}
          >
            {cardCtaLabel(item)}
          </SageButton>
        </div>
      </article>
    );
  };

  const matrixLeadStrip = !firstUse
    ? (() => {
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
          <div className="overview-matrix-bar">
            <span className="overview-matrix-bar-text">
              {leadingGap && cmp
                ? `「${leadingGap.theme_name}」${cmp.directionText}（${cmp.qualityText}）`
                : '查看 1+10 全维度竞品对比'}
            </span>
            <SageButton
              variant="inline-link"
              onClick={() => onNavigate(buildRouteWithContext('/products', filters, { section: 'matrix' }))}
            >
              1+10 对比矩阵 →
            </SageButton>
          </div>
        );
      })()
    : null;

  const effectReviewSection = (
    <section className="overview-effect-card" aria-label="口碑效果回看">
      <div className="overview-effect-head">
        <div className="finding-card-title-group">
          <h2 className="section-title">口碑效果回看</h2>
          <SageBadge variant={activeActionsCount > 0 ? 'verified' : 'neutral'}>
            {activeActionsCount} 项进行中
          </SageBadge>
        </div>
        <SageButton variant="secondary" size="sm" onClick={() => onNavigate('/actions')}>
          查看效果回看 →
        </SageButton>
      </div>

      {totalActionsCount === 0 && !(firstUse && showSample) ? (
        <div className="overview-effect-sub">
          交接后自动追踪 +7 / +21 / +30 天口碑变化
        </div>
      ) : firstUse && showSample ? (
        <div className="overview-cards-stack">
          {EFFECT_REVIEW_ITEMS.slice(0, 1).map((item) => (
            <div key={item.id} className="overview-effect-sub">
              <SageBadge variant="neutral">示例数据</SageBadge> {item.title}（{item.sentimentDelta21d}）
            </div>
          ))}
        </div>
      ) : (
        <div>
          <div className="overview-effect-sub" style={{ marginBottom: 12 }}>
            累计交接 {totalActionsCount} 项 · 已落地追踪 {launchedActionsCount} 项 · 已改善 {improvedActionsCount} 项
            {relapsedActionsCount > 0 ? ` · 复发 ${relapsedActionsCount} 项` : ''}
          </div>
          <LiveActionList
            compact
            limit={3}
            refreshKey={handoffCount + refreshVersion}
            emptyActionLabel="定位 P0 安全项"
            onEmptyAction={jumpToP0}
          />
        </div>
      )}
    </section>
  );

  const urgentSection = (
    <section className="overview-section" data-section="urgent">
      <div className="overview-sec-head">
        <h2 className="section-title" id="urgent-heading" tabIndex={-1}>
          <span>{URGENT_SECTION_TITLES[role]}</span>
          <SageBadge variant="risk">
            {isBrandRole
              ? `共 ${nonSafetyUrgent.length} 项`
              : `P0 ${safetyItems.length} · P1 ${p1UrgentCount} · 共 ${allUrgentCount} 项`}
          </SageBadge>
        </h2>
        <div className="overview-sec-tools">
          {!firstUse &&
            stats &&
            (isBrandRole ? remainingBrandDetractorCount > 0 || showAllUrgent : remainingUrgentCount > 0 || showAllUrgent) && (
              <SageButton
                variant="secondary"
                size="sm"
                onClick={() => setShowAllUrgent((v) => !v)}
              >
                {showAllUrgent
                  ? '收起至重点项'
                  : `查看全部 ${isBrandRole ? nonSafetyUrgent.length : allUrgentCount} 项`}
              </SageButton>
            )}
        </div>
      </div>

      <div className="overview-cards-stack">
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
        {(isBrandRole ? brandDetractorItems : urgentItems).map(renderRiskCard)}

        {!firstUse && !showAllUrgent && !isBrandRole && remainingUrgentCount > 0 && (
          <div className="overview-folded-hint">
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

  const opportunitySection = (
    <section className="overview-section" data-section="opportunity">
      <div className="overview-sec-head">
        <h2 className="section-title" id="opportunity-heading" tabIndex={-1}>
          <span>{OPP_SECTION_TITLES[role]}</span>
          <SageBadge variant="verified">共 {allOpportunityCount} 项</SageBadge>
        </h2>
        <div className="overview-sec-tools">
          {!firstUse && stats && (remainingOppCount > 0 || oppMode === 'all' || isCsRole) && (
            <SageButton
              variant="secondary"
              size="sm"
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
            </SageButton>
          )}
        </div>
      </div>

      {isCsRole && oppMode === 'collapsed' && !firstUse ? (
        <div className="overview-cs-collapsed-note" data-testid="cs-opp-collapsed-bar">
          客服视角优先处理客诉；{allOpportunityCount} 项正向卖点可按需展开供售前答疑参考。
        </div>
      ) : !firstUse && statsRes.state === 'ready' && opportunityItems.length === 0 ? (
        <StateView
          kind="empty"
          variant="inline"
          title="当前暂无可展示的正向卖点机会"
          message="随着更多好评与多语种评论入库，系统会自动汇总高频优势主题。"
        />
      ) : (
        <div className="overview-opp-grid">{opportunityItems.map(renderOpportunityCard)}</div>
      )}

      {matrixLeadStrip}
    </section>
  );

  return (
    <div className="overview-canvas">
      {/* 第 1 层（融合页头行）：左侧紧凑单行标题+副标题，右侧轻量问数框 + [查数] + [新增监测] */}
      <div className="page-header-compact overview-header-row" data-testid="page-header-compact">
        <div className="overview-header-titles">
          <div className="overview-title-line">
            <h1 className="page-title" title={stats?.workspace_name ? `${stats.workspace_name} · 客户声音总览` : '客户声音总览'}>
              {compactWorkspaceHeading(stats?.workspace_name)}
            </h1>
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
          </div>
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
                className="overview-query-form"
                onSubmit={handleQuerySubmit}
                role="search"
                aria-label="智能查数"
              >
                <div className="overview-query-box overview-command-search">
                  <svg
                    className="overview-search-icon"
                    width="14"
                    height="14"
                    viewBox="0 0 16 16"
                    fill="none"
                    aria-hidden="true"
                  >
                    <circle cx="7" cy="7" r="4.8" stroke="currentColor" strokeWidth="1.5" />
                    <path d="M10.6 10.6L13.8 13.8" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                  </svg>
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
                  <SageButton type="submit" variant="ghost" size="sm" className="overview-search-submit">
                    查数
                  </SageButton>
                </div>
              </form>

              {queryFocused && (
                <div className="quick-query-popover" role="region" aria-label="快捷查数建议">
                  <div className="row-between" style={{ marginBottom: 8, gap: 8 }}>
                    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--muted-foreground)', fontWeight: 600 }}>
                      快捷查数
                    </span>
                    <SageButton
                      variant="inline-link"
                      onClick={() => {
                        setQueryFocused(false);
                        onNavigate('/workbench/new');
                      }}
                    >
                      前往「查数」页 →
                    </SageButton>
                  </div>
                  <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                    {quickQueryIntents.map((intent) => (
                      <SageButton
                        key={intent.label}
                        variant="secondary"
                        size="sm"
                        onClick={() => {
                          setQuery(intent.query);
                          runQuickQuery(intent.query);
                        }}
                      >
                        {intent.label}
                      </SageButton>
                    ))}
                  </div>
                </div>
              )}
            </div>

            <SageButton variant="secondary" onClick={() => onNavigate('/onboarding')}>
              新增监测
            </SageButton>
          </div>
        )}
      </div>

      {/* 第 2 层（控制区解耦）：透明画布单行工具栏 + 独立 12px 状态微条 */}
      {!firstUse && (
        <div
          className="overview-controls-stack"
          role="region"
          aria-label="视角与数据范围筛选"
          data-testid="unified-context-bar"
          data-context-bar="v2"
        >
          <div className="overview-toolbar">
            <SageSegmentedControl
              options={ROLE_SEGMENT_OPTIONS}
              value={role}
              onChange={switchRole}
              ariaLabel="角色视角切换"
              dataTestId="global-role-switcher"
            />
            <div className="overview-toolbar-filters">
              {showPerCardSkuBadge && ownProductsList.length > 1 && (
                <SageSelect
                  value={selectedOwnProductId}
                  options={ownProductSelectOptions}
                  onChange={setSelectedOwnProductId}
                  ariaLabel="按本品筛选"
                />
              )}
              <SageSelect
                value={filters.window_days ? String(filters.window_days) : ''}
                options={TIME_WINDOW_OPTIONS}
                onChange={(val) =>
                  setFilters({
                    ...filters,
                    window_days: val ? Number(val) : null,
                  })
                }
                ariaLabel="按时间窗筛选"
              />
              <SageSelect
                value={filters.country ?? ''}
                options={countrySelectOptions}
                onChange={(val) => setFilters({ ...filters, country: val || null })}
                ariaLabel="按站点筛选"
              />
              <SageSelect
                value={filters.source_domain ?? ''}
                options={sourceSelectOptions}
                onChange={(val) => setFilters({ ...filters, source_domain: val || null })}
                ariaLabel="按数据渠道筛选"
              />
              <SageCheckbox
                className="slice-vine-toggle"
                checked={excludeVine}
                onChange={(checked) => setFilters({ ...filters, include_vine: !checked })}
                ariaLabel="排除 Vine 赠品评价"
                title={vineTooltip}
                highlighted={isOpsRole}
                label={vineLabelText}
              />
            </div>
          </div>

          <div className="overview-status-line">
            <div className="overview-status-left">
              {freshnessSyncedMsg ? (
                <SageBadge variant="verified" role="status" data-testid="freshness-synced-bar" title={freshnessSyncedMsg}>
                  已同步 · 刚刚更新
                </SageBadge>
              ) : freshnessInfo.isStale ? (
                <div
                  className="overview-stale-inline"
                  data-state="stale"
                  role="status"
                  title={`${freshnessInfo.staleNames || '已连接数据源'}更新于 ${freshnessInfo.staleAgeText}`}
                >
                  <i className="overview-stale-dot" aria-hidden="true" />
                  <span>
                    {freshnessInfo.staleNames || '数据源'} 更新于 {freshnessInfo.staleAgeText}
                  </span>
                  <span aria-hidden="true">·</span>
                  <SageButton
                    variant="inline-link"
                    tone="amber"
                    disabled={syncingFreshness}
                    onClick={() => void handleRefresh()}
                  >
                    {syncingFreshness ? '同步中…' : '立即更新（不扣费）'}
                  </SageButton>
                </div>
              ) : (
                <span className="overview-status-muted">数据源状态正常</span>
              )}

              {hasActiveContextFilters(filters) && (
                <div className="overview-filter-active-group">
                  {activeFilterHitSummary && (
                    <SageBadge variant="verified" data-testid="slice-hit-summary">
                      {activeFilterHitSummary}
                    </SageBadge>
                  )}
                  <SageButton variant="inline-link" onClick={resetAllFilters}>
                    重置筛选
                  </SageButton>
                </div>
              )}
            </div>

            <div className="overview-status-right">
              {stats?.extended_scenarios && (
                <SageButton
                  variant="inline-link"
                  onClick={() => onNavigate('/connectors?tab=extended')}
                  title="物流、售前问答与 AI 搜索可见度扩展能力入口"
                >
                  扩展能力 {extendedLiveCount}/3 →
                </SageButton>
              )}
            </div>
          </div>
        </div>
      )}

      {handoffPrompt && (
        <div className="handoff-notice">
          <div>
            <div style={{ fontWeight: 700, color: 'var(--sage-steel-deep)', marginBottom: 4 }}>
              检测到执行/撰写需求：「{handoffPrompt}」
            </div>
            <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--foreground-secondary)' }}>
              客户声音工作台专注查数、原话核验与效果回看，不直接起草文案或对外发送。你可以将相关原话与指标一键打包交给{' '}
              <strong>Sage App 的专家</strong> 完成撰写与审批。
            </p>
          </div>
          <div className="row" style={{ flexShrink: 0, gap: 8 }}>
            <SageButton
              variant="primary"
              size="sm"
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
            </SageButton>
            <SageButton variant="ghost" size="sm" onClick={() => setHandoffPrompt(null)}>
              收起
            </SageButton>
          </div>
        </div>
      )}

      {statsRes.state === 'failed' && (
        <FailureState kind={statsRes.kind} what="总览统计" onRetry={reloadStats} variant="bar" />
      )}

      {stats?.data_lineage && <DataLineageBar lineage={stats.data_lineage} />}

      {/* 第 3 层：角色专属 4 卡 KPI 指标网格（≥1024px 四列 / <1024px 紧凑 2×2） */}
      {renderRoleKpiGrid()}

      {/* Optional Financial Loss / Ads-Pain Callouts (only when real tables are connected) */}
      {!firstUse && isBossRole && stats?.financial_loss && (
        <div
          className="overview-callout-card"
          role="region"
          aria-label="退货与质保直接损失估算"
          data-testid="overview-financial-loss"
        >
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <SageBadge variant="amber">经营损失估算</SageBadge>
            <strong className="mono" style={{ fontSize: 'var(--text-sm)', color: 'var(--signal-risk)' }}>
              {stats.financial_loss.currency}{' '}
              {stats.financial_loss.estimated_total_loss.toLocaleString('en-US', {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
              })}
            </strong>
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--foreground-secondary)' }}>
              {stats.financial_loss.formula_note}
            </span>
          </div>
          <SageButton
            variant="secondary"
            size="sm"
            onClick={() =>
              onNavigate(
                buildRouteWithContext(primaryProductId ? `/products/${primaryProductId}` : '/products', filters)
              )
            }
          >
            单品成本明细 →
          </SageButton>
        </div>
      )}

      {!firstUse && isOpsRole && stats?.ads_pain_cross?.available && stats.ads_pain_cross.leak_terms.length > 0 && (
        <div
          className="overview-callout-card"
          role="region"
          aria-label="广告搜索词漏斗预警"
          data-testid="overview-ads-pain-callout"
        >
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <SageBadge variant="verified">广告×口碑交叉诊断</SageBadge>
            <strong style={{ fontSize: 'var(--text-xs)' }}>
              发现 {stats.ads_pain_cross.leak_terms.length} 个高花费低转化预警词关联高频差评
            </strong>
          </div>
          <SageButton
            variant="secondary"
            size="sm"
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
          </SageButton>
        </div>
      )}

      {!firstUse && stats && stats.total_voices === 0 && hasActiveContextFilters(filters) && (
        <StateView
          kind="empty"
          variant="inline"
          title="当前筛选范围内暂无符合条件的评价"
          message="当前筛选组合命中 0 条样本，可放宽时间窗、站点或渠道条件查看完整结论。"
          actionLabel="一键重置筛选"
          onAction={resetAllFilters}
        />
      )}

      {firstUse && stats && (
        <section className="overview-cards-stack" aria-label="开始使用">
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
          <div className="overview-effect-card overview-cards-stack">
            <h2 className="section-title">接入后这里会显示什么</h2>
            <ol className="first-use-steps">
              <li>贴 1 个商品链接（Amazon、Shopify 或 Walmart）。系统自动配 3 个竞品，你可以更换。</li>
              <li>连接店铺（可选）。连上后可以看退货原因、买家消息和客服工单。</li>
              <li>首批结论出来后，这里自动显示「现在要你处理」和「值得抓住的机会」，安全问题始终排在最前。</li>
            </ol>
            <div>
              <SageButton
                variant="secondary"
                size="sm"
                aria-expanded={showSample}
                onClick={() => setShowSample((v) => !v)}
              >
                {showSample ? '收起示例总览' : '先看示例总览'}
              </SageButton>
            </div>
          </div>
          {showSample && (
            <div className="overview-sample-note row-between" role="note" style={{ gap: 12 }}>
              <div className="row" style={{ gap: 8 }}>
                <SageBadge variant="neutral">示例数据</SageBadge>
                <span style={{ fontSize: 'var(--text-sm)', color: 'var(--foreground-secondary)' }}>
                  下面是示例商家「暖芽母婴」的总览，只用来展示接入后的样子，不是你的店铺数据。
                </span>
              </div>
              <SageSegmentedControl
                options={ROLE_SEGMENT_OPTIONS}
                value={role}
                onChange={switchRole}
                ariaLabel="角色视角切换"
              />
            </div>
          )}
        </section>
      )}

      {/* 第 4–6 层：主区块呼吸序列（28px 区块间距 · 16px 卡片间距） */}
      {(!firstUse || showSample) && (
        <>
          {isBrandRole ? (
            <>
              {safetyItems.length > 0 && (
                <section className="overview-section" data-section="p0-pin" aria-label="P0 安全红线置顶">
                  <div className="overview-sec-head">
                    <h2 className="section-title" id="p0-pin-heading" tabIndex={-1}>
                      <span>P0 安全红线置顶</span>
                      <SageBadge variant="risk">{safetyItems.length} 项高危</SageBadge>
                    </h2>
                  </div>
                  <div className="overview-cards-stack">{safetyItems.map(renderRiskCard)}</div>
                </section>
              )}
              {opportunitySection}
              {urgentSection}
            </>
          ) : (
            <>
              {urgentSection}
              {opportunitySection}
            </>
          )}
          {effectReviewSection}
        </>
      )}
    </div>
  );
};
