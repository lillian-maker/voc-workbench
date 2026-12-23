import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  DEMO_PREVIEW_FINDINGS,
  EFFECT_REVIEW_ITEMS,
  FindingItem,
  isExecutionCommand,
  OriginalQuote,
  OtherScenarioTile,
  RolePerspective,
  ROLES,
  SAMPLE_SCENARIO_TILES,
} from '../data/mockData';
import { findingFromApi } from '../data/findings';
import { fmtNps } from '../data/format';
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
  IsolatedSamplePreview,
  localizeDomainCn,
  WORKBENCH_CONFIG,
} from '../config/workbenchConfig';
import { buildRouteWithContext, parseHashSearchParams, parseSliceFiltersFromHash } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { LENS_KEY, trackEvent } from '../api/events';
import { clearAnnouncements } from '../a11y/announce';
import { DataLineageBar } from '../components/DataLineageBar';
import { LiveActionList } from '../components/LiveActionList';
import { SamplePreviewModal } from '../components/SamplePreviewModal';
import { hasActiveSliceFilters, SliceFilterBar } from '../components/SliceFilterBar';
import { FailureState, failureToastMessage, formatAge, StaleBanner, StateView } from '../components/StateView';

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
  return iso.replace('T', ' ').slice(5, 16);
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

const LANG_SHORT_MAP: Record<string, string> = {
  英语: '英',
  德语: '德',
  日语: '日',
  法语: '法',
  西班牙语: '西',
  意大利语: '意',
  中文: '中',
  瑞典语: '瑞',
  荷兰语: '荷',
  波兰语: '波',
  葡萄牙语: '葡',
  韩语: '韩',
  丹麦语: '丹',
  挪威语: '挪',
  芬兰语: '芬',
  土耳其语: '土',
  俄语: '俄',
  阿拉伯语: '阿',
};

const SITE_TO_LANG: Record<string, string> = {
  US: '英语',
  UK: '英语',
  CA: '英语',
  AU: '英语',
  DE: '德语',
  JP: '日语',
  FR: '法语',
  ES: '西班牙语',
  MX: '西班牙语',
  IT: '意大利语',
  NL: '荷兰语',
  SE: '瑞典语',
  PL: '波兰语',
  BR: '葡萄牙语',
  PT: '葡萄牙语',
  KR: '韩语',
};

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

function formatSiteLangBadge(item: FindingItem): string | null {
  const sites = extractQuoteSites(item);
  const rawLangs = item.langsSummary
    ? item.langsSummary
        .split(/\s*\/\s*/)
        .map((s) => s.trim())
        .filter(Boolean)
    : [];
  const orderedLangs: string[] = [];
  for (const s of sites) {
    const mapped = SITE_TO_LANG[s];
    if (mapped && rawLangs.includes(mapped) && !orderedLangs.includes(mapped)) {
      orderedLangs.push(mapped);
    }
  }
  for (const l of rawLangs) {
    if (!orderedLangs.includes(l)) orderedLangs.push(l);
  }
  const sitePart = sites.join(' / ');
  const langPart =
    orderedLangs.length > 1
      ? orderedLangs.map((l) => LANG_SHORT_MAP[l] ?? l.replace(/语$/, '')).join('/')
      : orderedLangs[0] ?? '';
  if (sitePart && langPart) return `${sitePart} · ${langPart}`;
  if (sitePart) return sitePart;
  if (langPart) return langPart;
  return null;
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
  老板: '聚焦经营风险定级、竞品位次与闭环推进度（精简经营视图，默认展示中文原话并支持按需展开原文）。',
  产品: '聚焦硬件/功能故障根因、样本统计严谨度与 95% 置信区间（完整展开分母拆解与双语原话）。',
  品牌: '聚焦竞品短板反击、纯净正向卖点放大与口碑心智（P0 保底置顶，卖点机会区自动上移并优先展开）。',
  运营: '聚焦星级波动、近 21 天环比升温最快风险、Vine 过滤与可写入详情页的差异化卖点。',
  客服: '聚焦高危安全客诉、私有渠道工单时效与多语种近期 1★ 客诉（按最新反馈倒序，卖点区默认折叠）。',
};

const SCENARIO_FOCUS_PARAM: Record<string, string> = {
  'os-logistics': 'logistics',
  'os-qa': 'qa',
  'os-ai-vis': 'ai_visibility',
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
  const [expandedOrigIds, setExpandedOrigIds] = useState<Record<string, boolean>>({});
  const [expandedFullIds, setExpandedFullIds] = useState<Record<string, boolean>>({});
  const [samplePreviewKey, setSamplePreviewKey] = useState<IsolatedSamplePreview['key'] | null>(null);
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
  // Always fetch the full workspace finding set (all: true) so switching between the 5 role lenses
  // re-ranks, restructures KPIs, and expands/collapses instantaneously with zero network flash.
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
  const primaryOwn = ownProductsList[0] ?? null;
  const primaryProductId = stats?.primary_product_id ?? primaryOwn?.product_id ?? null;

  const isBossRole = role === '老板';
  const isProductRole = role === '产品';
  const isBrandRole = role === '品牌';
  const isOpsRole = role === '运营';
  const isCsRole = role === '客服';

  const defaultOppExpandCount = WORKBENCH_CONFIG.defaultOpportunityExpandByRole[role] ?? 3;
  const defaultOppMode: 'collapsed' | 'default' | 'all' =
    isCsRole ? 'collapsed' : 'default';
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

  const scenarioTiles = useMemo<OtherScenarioTile[]>(() => {
    const logistics: OtherScenarioTile = {
      id: 'os-logistics',
      name: '物流与包装破损',
      headline: '未接入',
      metricText: '未接入订单与物流数据，不显示 0',
      status: '未接入',
      detail: '接入订单、退货或物流工单后，按站点和通道计算破损、漏发与时效。',
      targetRoute: '/connectors',
    };
    return [logistics, ...SAMPLE_SCENARIO_TILES];
  }, []);

  const ownProductCount = useMemo(() => {
    if (typeof stats?.own_products_count === 'number') return stats.own_products_count;
    if (productsRes.state === 'ready') return productsRes.data.own_products.length;
    if (stats) return Math.max(0, stats.monitored_products_count - stats.competitor_products_count);
    return 1;
  }, [stats, productsRes]);
  const showPerCardSkuBadge = ownProductCount > 1;

  const headerSubtitle = useMemo(() => {
    if (stats && setupStage === 'not_started') {
      return '还没有监测商品 · 接入数据后，这里按你的角色排序问题，安全项始终置顶。';
    }
    if (stats && setupStage === 'collecting') {
      return `已监测 ${stats.monitored_products_count} 款商品（收集中）· 接入数据后，这里按你的角色排序问题，安全项始终置顶。`;
    }
    if (!stats) {
      return statsRes.state === 'loading'
        ? '正在读取监测范围 · 安全项始终置顶 · 切换视角将自动调整关注重点与信息粒度。'
        : '监测范围暂未读取成功 · 安全项始终置顶 · 切换视角将自动调整关注重点与信息粒度。';
    }
    if (stats.own_sample_breakdown?.summary_cn) {
      return `${stats.own_sample_breakdown.summary_cn} · 安全项始终置顶 · 切换视角将自动调整关注重点与信息粒度`;
    }

    const compProductCount = stats.competitor_products_count;

    if (
      typeof stats.own_review_voices_count === 'number' &&
      typeof stats.own_private_voices_count === 'number' &&
      typeof stats.competitor_voices_count === 'number'
    ) {
      const ownParts: string[] = [];
      if (stats.own_review_voices_count > 0 || stats.own_private_voices_count === 0) {
        ownParts.push(`${stats.own_review_voices_count} 条公开评论`);
      }
      if (stats.own_private_voices_count > 0) {
        ownParts.push(`${stats.own_private_voices_count} 条私有声音`);
      }
      const ownTotal = stats.own_review_voices_count + stats.own_private_voices_count;
      const countableSuffix =
        typeof stats.own_countable_voices_count === 'number'
          ? stats.own_countable_voices_count === ownTotal
            ? `，共 ${stats.own_countable_voices_count} 条已打标可计数`
            : `，其中 ${stats.own_countable_voices_count} 条已打标可计数`
          : '';
      const compReviews = stats.competitor_review_voices_count ?? stats.competitor_voices_count;
      return `本品 ${ownProductCount} 款（已收集 ${ownParts.join(' + ')}${countableSuffix}）· 对比竞品 ${compProductCount} 款（${compReviews} 条公开评论）· 安全项始终置顶 · 切换视角将自动调整关注重点与信息粒度`;
    }

    return `本品 ${ownProductCount} 款 · 对比竞品 ${compProductCount} 款（已收集 ${stats.total_voices.toLocaleString()} 条声音）· 安全项始终置顶 · 切换视角将自动调整关注重点与信息粒度`;
  }, [stats, statsRes.state, setupStage, ownProductCount]);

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
    const topRisk = activeFindings.find((f) => f.layer === 'urgent' && !f.isSafety) ?? activeFindings.find((f) => f.layer === 'urgent');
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
        // Deterministic same-date secondary sort: negative count DESC -> multi-site count DESC -> 1-star count DESC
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

  // PRD v1.2 Item 4: P0 pinned independently WITHOUT stealing regular risk slots (>= 3 regular focus items always shown)
  const urgentItems = useMemo(() => {
    if (firstUse || showAllUrgent) return allUrgentSorted;
    return [...safetyItems, ...nonSafetyUrgent.slice(0, WORKBENCH_CONFIG.minRegularRisksBelowP0)];
  }, [allUrgentSorted, safetyItems, nonSafetyUrgent, firstUse, showAllUrgent]);

  // Brand role renders P0 pinned separately at top, and non-P0 detractors (default 3) in Section 2 below opportunities
  const brandDetractorItems = useMemo(() => {
    if (firstUse || showAllUrgent) return nonSafetyUrgent;
    return nonSafetyUrgent.slice(0, WORKBENCH_CONFIG.minRegularRisksBelowP0);
  }, [nonSafetyUrgent, firstUse, showAllUrgent]);

  // PRD v1.2 Item 5 & 【待定-05】: Ops filters Listing-compliant opportunities (never fall back to generic emotion themes)
  const allOppSorted = useMemo(() => {
    const rawOpps = activeFindings.filter((f) => f.layer === 'opportunity');
    const opsFiltered =
      role === '运营'
        ? rawOpps.filter((f) => f.listingCompliant !== false)
        : rawOpps;
    return [...opsFiltered].sort((a, b) => {
      if (a.roleOrder[role] !== b.roleOrder[role]) return a.roleOrder[role] - b.roleOrder[role];
      return (b.opportunityScore ?? 0) - (a.opportunityScore ?? 0);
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
    if (hasActiveSliceFilters(filters)) {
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

  const effectState: 'empty' | 'waiting_launch' | 'active_attribution' =
    firstUse && showSample
      ? 'active_attribution'
      : totalActionsCount === 0
        ? 'empty'
        : launchedActionsCount === 0
          ? 'waiting_launch'
          : 'active_attribution';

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

  const roleSwitcherControl = (
    <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
      <div className="slice-filter-group">
        <span className="slice-filter-label">视角</span>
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
      {showPerCardSkuBadge && ownProductsList.length > 1 && (
        <label className="slice-filter-group">
          <span className="slice-filter-label">本品</span>
          <select
            className="slice-select"
            aria-label="按本品筛选总览"
            value={selectedOwnProductId}
            onChange={(e) => setSelectedOwnProductId(e.target.value)}
          >
            <option value="">全部本品 ({ownProductsList.length} 款)</option>
            {ownProductsList.map((op) => (
              <option key={op.product_id} value={op.product_id}>
                {op.title} ({op.sku})
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  );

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
    if (typeof stats?.own_review_voices_count === 'number' && typeof stats?.own_countable_private_count === 'number') {
      return `本品已打标可计数样本 = ${stats.own_review_voices_count} 条公开评论 + ${stats.own_countable_private_count} 条私有声音`;
    }
    return '本品已打标可计数样本';
  }, [stats]);

  const countableShort = useMemo(() => {
    const bd = stats?.own_sample_breakdown;
    if (bd) {
      const parts: string[] = [];
      if (bd.public_review > 0) parts.push(`公开评论 ${bd.public_review}`);
      if (bd.public_social > 0) parts.push(`社区 ${bd.public_social}`);
      if (bd.public_qa > 0) parts.push(`问答 ${bd.public_qa}`);
      if (bd.private_labeled > 0) parts.push(`私有 ${bd.private_labeled}`);
      return parts.join(' + ') || null;
    }
    if (typeof stats?.own_review_voices_count === 'number' && typeof stats?.own_countable_private_count === 'number') {
      return `${stats.own_review_voices_count} 公开评论 + ${stats.own_countable_private_count} 私有声音`;
    }
    return null;
  }, [stats]);

  const activeFilterHitSummary = stats
    ? `当前筛选命中：${stats.total_voices} 条样本 · ${allUrgentCount + allOpportunityCount} 项发现`
    : undefined;

  const staleCsChannelText = useMemo(() => {
    const staleList = stats?.data_freshness?.stale_sources ?? [];
    const names = staleList.map((s) => compactSourceName(s.name_cn)).filter(Boolean);
    if (names.length > 0) return names.join(' / ');
    const privateDoms = (stats?.available_filters?.sources ?? [])
      .filter((s) => isPrivateSourceDomain(s.domain) && s.count > 0)
      .map((s) => s.label_cn);
    return privateDoms.length > 0 ? privateDoms.join(' / ') : '私有客服与售后渠道';
  }, [stats?.data_freshness?.stale_sources, stats?.available_filters?.sources]);

  const roleSummaryBar = (
    <div className="role-focus-line" data-testid="role-focus-summary">
      <span>
        <strong>{role}视角</strong>：{ROLE_FOCUS_SUMMARY[role]}
      </span>
      {isCsRole && stats?.data_freshness?.is_stale && (
        <span className="row" style={{ gap: 6, color: 'var(--status-warning)', fontWeight: 600 }}>
          <span>优先关注 {staleCsChannelText} ·</span>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            data-testid="cs-role-sync-btn"
            style={{
              color: 'var(--status-warning)',
              textDecoration: 'underline',
              padding: '2px 6px',
              minHeight: 24,
            }}
            disabled={syncingFreshness}
            onClick={() => void handleRefresh()}
          >
            {syncingFreshness ? '正在同步最新工单…' : '数据已滞后，建议先同步'}
          </button>
        </span>
      )}
    </div>
  );

  const cardCtaLabel = (item: FindingItem): string => {
    if (item.handoffState === 'in_progress') return '查看交接进度与原话 →';
    if (item.handoffState === 'closed_improved') return '查看复测结果与原话 →';
    return '核验并交给专家 →';
  };

  const cardFooterTarget = (item: FindingItem): string => {
    if (item.handoffState === 'in_progress') return `已交给：${item.handoffTarget}`;
    if (item.handoffState === 'closed_improved') return `已闭环：${item.handoffTarget}`;
    return `推荐交给：${item.handoffTarget}`;
  };

  const renderHandoffBadge = (item: FindingItem) => {
    if (item.handoffState === 'in_progress' && item.activeAction) {
      return (
        <span className="badge badge-info">
          已交接 · 进行中（提交于 {fmtShortTime(item.activeAction.created_at)}）
        </span>
      );
    }
    if (item.handoffState === 'closed_improved') {
      return <span className="badge badge-success">已闭环 · 效果追踪中</span>;
    }
    return null;
  };

  // Dynamic metrics computed strictly from real workspace data for role-specific 4-tile KPIs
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
    const p0SiteLabel = p0Sites.length > 0 ? `${p0Sites.slice(0, 3).join(' / ')} 站` : '全站点';

    // Product role: top hardware/functional P1 focus (top 2 non-P0 non-brand-compliance urgent)
    const hwFocusItems = nonSafetyUrgent.filter((f) => !f.isBrandCompliance).slice(0, 2);
    const hwNegCount = hwFocusItems.reduce((acc, f) => acc + f.metric.numerator, 0);
    const hwDenom = stats?.own_countable_voices_count ?? hwFocusItems[0]?.metric.denominator ?? 0;
    const hwNegPct = hwDenom > 0 ? ((hwNegCount / hwDenom) * 100).toFixed(1) : '0.0';
    const hwNamesShort =
      hwFocusItems.length > 0
        ? hwFocusItems.map((f) => `${f.shortName || f.title.slice(0, 6)} ${f.metric.numerator} 条`).join(' + ')
        : '暂无硬件/功能负面';
    const rdActiveCount = allUrgentSorted.filter((f) => f.handoffState === 'in_progress').length;

    // Ops role: fastest rising risk by 21d delta (non-P0 first so KPI 2 does not duplicate KPI 4 P0)
    const fastestNonP0 =
      [...nonSafetyUrgent].sort((a, b) => (b.metric.deltaPp ?? -999) - (a.metric.deltaPp ?? -999))[0] ??
      allUrgentSorted[0] ??
      null;
    const topOpp =
      [...allOppSorted].sort(
        (a, b) => (b.ownPublicRatePct ?? b.metric.ratePct ?? 0) - (a.ownPublicRatePct ?? a.metric.ratePct ?? 0)
      )[0] ?? null;

    // CS role: own private channels breakdown + stale count + multilingual 1-star highlight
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
    const privateLabeledTotal = bd?.private_labeled ?? privateRawTotal;
    const privateBreakdown =
      rawPrivateEntries.length > 0
        ? rawPrivateEntries.map(([dom, cnt]) => `${shortDomainName[dom] ?? localizeDomainCn(dom)} ${cnt}`).join(' · ')
        : privateSources.length > 0
          ? privateSources.map((s) => `${shortDomainName[s.domain] ?? localizeDomainCn(s.domain)} ${s.count}`).join(' · ')
          : '暂无私有渠道记录';
    const privateTotal = privateRawTotal;
    const staleDomainsMap = stats?.data_freshness?.is_stale ? stats?.data_freshness?.stale_domains ?? {} : {};
    const staleDomainEntries = Object.values(staleDomainsMap);
    const maxStaleHours = staleDomainEntries.reduce((m, item) => Math.max(m, item.age_hours ?? 0), 0);
    const stalePrivateBadge =
      staleDomainEntries.length > 0
        ? `${staleDomainEntries.length} 渠道滞后 ${formatAge(maxStaleHours).replace(/前$/, '')}`
        : '全渠道已同步最新';

    // Compute multilingual negative site coverage strictly from REAL negative findings
    const allNegSiteSet = new Set<string>();
    for (const f of allUrgentSorted) {
      for (const s of extractQuoteSites(f)) allNegSiteSet.add(s);
    }
    const visibleNegSiteSet = new Set<string>();
    for (const f of urgentItems) {
      for (const s of extractQuoteSites(f)) visibleNegSiteSet.add(s);
    }
    const negSitesAll = sortSiteCodes(allNegSiteSet);
    const foldedNegSites = negSitesAll.filter((s) => !visibleNegSiteSet.has(s));
    const monitoredCountries = stats?.available_filters?.countries ?? [];
    const zeroNegSites = monitoredCountries.filter((c) => !allNegSiteSet.has(c));

    const nonEnOneStar = allUrgentSorted.find(
      (f) => !f.isSafety && f.quotes.some((q) => q.rating === 1 && q.lang !== 'EN')
    );
    const nonEnSite = nonEnOneStar ? extractQuoteSites(nonEnOneStar).find((s) => s !== 'US') ?? '' : '';
    const nonEnSpecificSub = nonEnOneStar?.subIssues?.[0]?.label?.split(' / ')[0];
    const nonEnHint = nonEnOneStar
      ? `${nonEnSite || '多语'} 站 1★ ${nonEnSpecificSub || nonEnOneStar.shortName || nonEnOneStar.title.slice(0, 6)}`
      : '暂无非英语 1★ 客诉';

    return {
      p0Item,
      p0Pills,
      p0SubIssue,
      p0Date,
      p0SiteLabel,
      hwNegCount,
      hwNegPct,
      hwNamesShort,
      rdActiveCount,
      fastestNonP0,
      topOpp,
      privateTotal,
      privateLabeledTotal,
      privateBreakdown,
      stalePrivateBadge,
      hasStalePrivate: staleDomainEntries.length > 0,
      negSitesAll,
      negSitesStr: negSitesAll.length > 0 ? negSitesAll.join(' / ') : '暂无负面',
      foldedNegSites,
      zeroNegSites,
      nonEnHint,
    };
  }, [safetyItems, nonSafetyUrgent, allUrgentSorted, urgentItems, allOppSorted, stats]);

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

    if (isProductRole) {
      const ownCountable = stats.own_countable_voices_count ?? stats.total_voices;
      return (
        <section className="kpi-pulse-grid" aria-label="经营健康脉搏" data-role="产品">
          <button
            type="button"
            className={`kpi-pulse-tile ${kp.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
            onClick={jumpToP0}
          >
            <span className="kpi-pulse-label">安全预警（P0 硬件隐患）</span>
            <div className="kpi-pulse-value-row">
              <strong
                className="kpi-pulse-value"
                style={{ color: kp.p0_safety_count > 0 ? 'var(--status-danger)' : 'var(--status-success)' }}
              >
                {kp.p0_safety_count} 项
              </strong>
              <span className="badge badge-danger">{roleKpiMetrics.p0SubIssue}</span>
            </div>
            <span className="kpi-pulse-sub">安全项始终置顶 · 点击定位 P0 硬件排查</span>
          </button>

          <button
            type="button"
            className="kpi-pulse-tile"
            onClick={() => jumpToSection('urgent-heading')}
          >
            <span className="kpi-pulse-label">硬件/功能类负面聚焦</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{roleKpiMetrics.hwNegCount} 条</strong>
              <span className="badge badge-warning">占可计数 {roleKpiMetrics.hwNegPct}%</span>
            </div>
            <span className="kpi-pulse-sub">{roleKpiMetrics.hwNamesShort} · 点击定位第 1 区</span>
          </button>

          <button
            type="button"
            className="kpi-pulse-tile"
            onClick={() => onNavigate(productDetailRoute)}
          >
            <span className="kpi-pulse-label">可计数样本与统计口径</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{ownCountable} 条</strong>
              {countableShort && <span className="badge badge-info">{countableShort}</span>}
            </div>
            <span className="kpi-pulse-sub">
              {kp.own_nps_estimate !== null
                ? `估算 NPS ${fmtNps(kp.own_nps_estimate)}（${kp.own_rated_samples ?? primaryOwn?.rated_samples ?? 0} 条含星级）${
                    primaryOwn?.nps_ci
                      ? ` · 95% 置信区间 ${fmtNps(primaryOwn.nps_ci[0])} 至 ${fmtNps(primaryOwn.nps_ci[1])}`
                      : ''
                  }`
                : '点看单品统计明细与 95% 置信区间'}
            </span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={handleActionsKpiClick}>
            <span className="kpi-pulse-label">待研发闭环项</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{roleKpiMetrics.rdActiveCount} 项进行中</strong>
              {kp.relapsed_actions_count > 0 && (
                <span className="badge badge-danger">复发 {kp.relapsed_actions_count}</span>
              )}
            </div>
            <span className="kpi-pulse-sub">
              {totalActionsCount === 0
                ? '研发/品控/安全闭环 · 点击定位 P0 发起交接'
                : `累计交接 ${totalActionsCount} 项 · 已改善 ${kp.improved_actions_count} 项`}
            </span>
          </button>
        </section>
      );
    }

    if (isBrandRole) {
      const brandKpi1Label =
        leadingGap?.lead_mode === 'positive_mention_lead' ? '正向口碑最大领先' : '竞品短板最大领先';
      return (
        <section className="kpi-pulse-grid" aria-label="经营健康脉搏" data-role="品牌">
          <button type="button" className="kpi-pulse-tile" onClick={() => onNavigate(matrixRoute)}>
            <span className="kpi-pulse-label">{brandKpi1Label}</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value" style={{ color: 'var(--status-success)' }}>
                {leadingGap ? `+${leadingGap.advantage_pp.toFixed(1)}pp` : '—'}
              </strong>
              {leadingGap && <span className="badge badge-success">{leadingGap.theme_name}</span>}
            </div>
            <span className="kpi-pulse-sub">
              {leadingGap
                ? leadingGap.lead_mode === 'positive_mention_lead'
                  ? `公开评论同口径：本品正面 ${(leadingGap.own_pos_pct ?? 0).toFixed(1)}% vs 竞品中位 ${(leadingGap.competitor_median_pos_pct ?? 0).toFixed(1)}% · 直达对比矩阵`
                  : `公开评论同口径：本品负面 ${(leadingGap.own_neg_pct ?? 0).toFixed(1)}% vs 竞品中位 ${leadingGap.competitor_median_neg_pct.toFixed(1)}% · 直达对比矩阵`
                : '点击查看 1+10 竞品对比矩阵'}
            </span>
          </button>

          <button
            type="button"
            className="kpi-pulse-tile"
            title={
              primaryOwn?.nps_ci
                ? `95% 置信区间 ${fmtNps(primaryOwn.nps_ci[0])} 至 ${fmtNps(primaryOwn.nps_ci[1])}（点击进入单品页查看完整 NPS 归因）`
                : undefined
            }
            onClick={() => onNavigate(productDetailRoute)}
          >
            <span className="kpi-pulse-label">综合估算 NPS（口碑心智）</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{fmtNps(kp.own_nps_estimate)}</strong>
              {kp.nps_gap_vs_comp !== null && (
                <span className={`badge ${kp.nps_gap_vs_comp >= 0 ? 'badge-success' : 'badge-warning'}`}>
                  较竞品中位数 {kp.nps_gap_vs_comp >= 0 ? '+' : ''}
                  {kp.nps_gap_vs_comp.toFixed(1)}
                </span>
              )}
            </div>
            <span className="kpi-pulse-sub">
              {kp.competitor_nps_median !== null
                ? `竞品中位 ${fmtNps(kp.competitor_nps_median)} · 含星级评价估算（${kp.own_rated_samples ?? primaryOwn?.rated_samples ?? 0} 条）`
                : `含星级评价估算（${kp.own_rated_samples ?? primaryOwn?.rated_samples ?? 0} 条）`}
            </span>
          </button>

          <button
            type="button"
            className="kpi-pulse-tile"
            onClick={() => jumpToSection('opportunity-heading')}
          >
            <span className="kpi-pulse-label">可放大正向卖点</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{allOppSorted.length} 项机会</strong>
              <span className="badge badge-info">
                已默认展开 {opportunityItems.length} 项
              </span>
            </div>
            <span className="kpi-pulse-sub">
              {roleKpiMetrics.topOpp
                ? `最高公开好评 ${
                    roleKpiMetrics.topOpp.ownPublicRatePct != null
                      ? `${roleKpiMetrics.topOpp.ownPublicRatePct.toFixed(2)}%`
                      : roleKpiMetrics.topOpp.metric.rate
                  }（${roleKpiMetrics.topOpp.title}）`
                : '卖点反击机会已置顶展示'}
            </span>
          </button>

          <button
            type="button"
            className={`kpi-pulse-tile ${kp.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
            onClick={jumpToP0}
          >
            <span className="kpi-pulse-label">品牌安全红线（P0 置顶）</span>
            <div className="kpi-pulse-value-row">
              <strong
                className="kpi-pulse-value"
                style={{ color: kp.p0_safety_count > 0 ? 'var(--status-danger)' : 'var(--status-success)' }}
              >
                {kp.p0_safety_count} 项
              </strong>
              <span className="badge badge-danger">高危安全风险</span>
            </div>
            <span className="kpi-pulse-sub">安全项始终置顶 · 点击定位处理</span>
          </button>
        </section>
      );
    }

    if (isOpsRole) {
      const fast = roleKpiMetrics.fastestNonP0;
      return (
        <section className="kpi-pulse-grid" aria-label="经营健康脉搏" data-role="运营">
          <button type="button" className="kpi-pulse-tile" onClick={() => onNavigate(productDetailRoute)}>
            <span className="kpi-pulse-label">本品综合星级波动</span>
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
              健康分 {kp.own_health_score !== null ? kp.own_health_score.toFixed(1) : '—'} · 突出星级预警 · 点击看单品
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
                    fast.ownPublicRatePct != null && fast.ownPublicNumerator != null
                      ? `${fast.ownPublicRatePct.toFixed(2)}% · ${fast.ownPublicNumerator} 条公开评论`
                      : `${fast.metric.rate} · ${fast.metric.numerator} 条`
                  }）· 点击定位`
                : '暂无升温风险'}
            </span>
          </button>

          <button
            type="button"
            className="kpi-pulse-tile"
            onClick={() => jumpToSection('opportunity-heading')}
          >
            <span className="kpi-pulse-label">Listing 卖点反击机会</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{allOppSorted.length} 项</strong>
              {roleKpiMetrics.topOpp && (
                <span className="badge badge-success">
                  最高公开好评{' '}
                  {roleKpiMetrics.topOpp.ownPublicRatePct != null
                    ? `${roleKpiMetrics.topOpp.ownPublicRatePct.toFixed(2)}%`
                    : roleKpiMetrics.topOpp.metric.rate}
                </span>
              )}
            </div>
            <span className="kpi-pulse-sub">
              已默认展开 {opportunityItems.length} 项可写卖点（已自动过滤非合规维度）· 点击定位
            </span>
          </button>

          <button
            type="button"
            className={`kpi-pulse-tile ${kp.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
            onClick={jumpToP0}
          >
            <span className="kpi-pulse-label">安全合规底线（P0 置顶）</span>
            <div className="kpi-pulse-value-row">
              <strong
                className="kpi-pulse-value"
                style={{ color: kp.p0_safety_count > 0 ? 'var(--status-danger)' : 'var(--status-success)' }}
              >
                {kp.p0_safety_count} 项
              </strong>
              <span className="badge badge-danger">防下架 / 安全投诉</span>
            </div>
            <span className="kpi-pulse-sub">安全项始终置顶 · 点击定位处理</span>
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
            <span className="kpi-pulse-label">高危安全客诉（P0 置顶）</span>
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
            <span className="kpi-pulse-sub">{roleKpiMetrics.p0SubIssue} · 点击定位优先响应</span>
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
            <span className="kpi-pulse-sub">
              全量 {roleKpiMetrics.privateBreakdown}
              {roleKpiMetrics.privateLabeledTotal !== roleKpiMetrics.privateTotal
                ? ` · 已打标 ${roleKpiMetrics.privateLabeledTotal} 条`
                : ''}
              {' · '}
              {filters.source_domain === 'private_all' ? '已筛选全部私有渠道' : '点击一键筛选全部私有渠道'}
            </span>
          </button>

          <button
            type="button"
            className="kpi-pulse-tile"
            data-testid="cs-kpi-multilingual-sites"
            onClick={() => {
              if (roleKpiMetrics.foldedNegSites.length > 0) {
                setShowAllUrgent(true);
              }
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
              {roleKpiMetrics.negSitesAll.length > 3
                ? `${roleKpiMetrics.negSitesAll.slice(0, 6).join(' / ')}${roleKpiMetrics.negSitesAll.length > 6 ? ` 等 ${roleKpiMetrics.negSitesAll.length} 站` : ''} · 点击定位全部负面`
                : roleKpiMetrics.foldedNegSites.length > 0
                  ? `含折叠项中的 ${roleKpiMetrics.foldedNegSites.join(' / ')} 站反馈 · 点击展开全部 ${allUrgentCount} 项`
                  : roleKpiMetrics.zeroNegSites.length > 0
                    ? `${roleKpiMetrics.zeroNegSites.join(' / ')} 站当前无负面 · 点击定位`
                    : roleKpiMetrics.negSitesAll.length > 0
                      ? `已展示全部 ${allUrgentCount} 项覆盖站点 · 按最新日期倒序`
                      : '当前筛选范围内暂无多语种负面'}
            </span>
          </button>

          <button type="button" className="kpi-pulse-tile" onClick={handleActionsKpiClick}>
            <span className="kpi-pulse-label">已转交专家跟进</span>
            <div className="kpi-pulse-value-row">
              <strong className="kpi-pulse-value">{kp.active_actions_count} 项进行中</strong>
              {kp.relapsed_actions_count > 0 && (
                <span className="badge badge-danger">复发 {kp.relapsed_actions_count}</span>
              )}
            </div>
            <span className="kpi-pulse-sub">
              {totalActionsCount === 0
                ? '暂无转交 · 点击定位 P0 发起转交'
                : `已改善 ${kp.improved_actions_count} 项 · 累计交接 ${totalActionsCount} 项`}
            </span>
          </button>
        </section>
      );
    }

    // Default: 老板视角（经营全局）
    return (
      <section className="kpi-pulse-grid" aria-label="经营健康脉搏" data-role="老板">
        <button type="button" className="kpi-pulse-tile" onClick={() => onNavigate(productDetailRoute)}>
          <span className="kpi-pulse-label">本品综合星级 · 健康分</span>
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
            健康分 {kp.own_health_score !== null ? kp.own_health_score.toFixed(1) : '—'} · 点击看单品详情
          </span>
        </button>

        <button
          type="button"
          className={`kpi-pulse-tile ${kp.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
          onClick={jumpToP0}
        >
          <span className="kpi-pulse-label">安全预警（P0 置顶）</span>
          <div className="kpi-pulse-value-row">
            <strong
              className="kpi-pulse-value"
              style={{ color: kp.p0_safety_count > 0 ? 'var(--status-danger)' : 'var(--status-success)' }}
            >
              {kp.p0_safety_count} 项
            </strong>
            <span className="badge badge-neutral">
              {roleKpiMetrics.p0Pills.length > 0 ? roleKpiMetrics.p0Pills.join(' · ') : `共 ${kp.urgent_count} 项待处理`}
            </span>
          </div>
          <span className="kpi-pulse-sub">安全项始终置顶 · 点击定位处理</span>
        </button>

        <button
          type="button"
          className="kpi-pulse-tile"
          title={
            primaryOwn?.nps_ci
              ? `95% 置信区间 ${fmtNps(primaryOwn.nps_ci[0])} 至 ${fmtNps(primaryOwn.nps_ci[1])}（点击进入单品页查看完整 NPS 归因）`
              : undefined
          }
          onClick={() => onNavigate(productDetailRoute)}
        >
          <span className="kpi-pulse-label">综合估算 NPS（含星级评价）</span>
          <div className="kpi-pulse-value-row">
            <strong className="kpi-pulse-value">{fmtNps(kp.own_nps_estimate)}</strong>
            {kp.nps_gap_vs_comp !== null && (
              <span className={`badge ${kp.nps_gap_vs_comp >= 0 ? 'badge-success' : 'badge-warning'}`}>
                较竞品中位数 {kp.nps_gap_vs_comp >= 0 ? '+' : ''}
                {kp.nps_gap_vs_comp.toFixed(1)}
              </span>
            )}
          </div>
          <span className="kpi-pulse-sub">
            {kp.competitor_nps_median !== null
              ? `竞品中位 ${fmtNps(kp.competitor_nps_median)} · 含星级评价估算（${kp.own_rated_samples ?? primaryOwn?.rated_samples ?? 0} 条）`
              : `含星级评价估算（${kp.own_rated_samples ?? primaryOwn?.rated_samples ?? 0} 条）`}
          </span>
        </button>

        <button type="button" className="kpi-pulse-tile" onClick={handleActionsKpiClick}>
          <span className="kpi-pulse-label">改良闭环进度（同步自专家）</span>
          <div className="kpi-pulse-value-row">
            <strong className="kpi-pulse-value">{kp.active_actions_count} 项进行中</strong>
            {kp.relapsed_actions_count > 0 && (
              <span className="badge badge-danger">复发 {kp.relapsed_actions_count}</span>
            )}
          </div>
          <span className="kpi-pulse-sub">
            {totalActionsCount === 0
              ? '暂无交接 · 点击定位首条发现发起交接'
              : `已改善 ${kp.improved_actions_count} 项 · 累计交接 ${totalActionsCount} 项`}
          </span>
        </button>
      </section>
    );
  };

  // Unified finding card renderer adapting information granularity to the active role lens
  const renderFindingCard = (item: FindingItem) => {
    const isUrgent = item.layer === 'urgent';
    const totalQuotes = item.totalQuotesCount ?? item.quotes.length;
    const extraQuotes = Math.max(0, totalQuotes - 1);
    const metricTooltip = item.insufficientSample
      ? `样本不足（${item.metric.numerator} / ${item.metric.denominator}），点击核验原话`
      : `${countableHint}；${item.metric.deltaDetail ? `${item.metric.deltaDetail}；` : ''}95% 置信区间 ${item.metric.range95}（点开抽屉查看完整统计明细）`;
    const spotlight = highlightedFindingId === item.id;
    const siteLangBadge = formatSiteLangBadge(item);
    const latestDate = latestQuoteDate(item);
    const channelComposition = formatChannelComposition(item);
    const oneStarCount = countOneStarQuotes(item);
    const quoteSampleSize = item.quotes.length;
    const oneStarPct = quoteSampleSize > 0 ? Math.round((oneStarCount / quoteSampleSize) * 100) : 0;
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
    // Boss role defaults to concise Chinese-only quote summary on cards with on-demand original expand toggle
    const isOrigExpanded = Boolean(expandedOrigIds[item.id]);
    const isFullExpanded = Boolean(expandedFullIds[item.id]);
    const showBossZhOnly = isBossRole && !isOrigExpanded && !item.insufficientSample && Boolean(q0?.zh);
    const isLongQuote = Boolean(
      q0 &&
        (showBossZhOnly
          ? (q0.zh?.length ?? 0) > 120
          : (q0.original?.length ?? 0) > 165 || (q0.zh?.length ?? 0) > 110)
    );
    const showPriorityReasonBadge =
      isUrgent &&
      !isOpsRole &&
      !isCsRole &&
      Boolean(item.priorityReason) &&
      !item.isSafety &&
      !(item.isBrandCompliance && String(item.priorityReason || '').includes('品牌与合规'));

    return (
      <article
        key={item.id}
        data-finding-id={item.id}
        data-handoff-state={item.handoffState ?? 'none'}
        className={`card card-clickable finding-card-compact ${spotlight ? 'finding-card-spotlight' : ''}`}
        data-insufficient={item.insufficientSample ? 'true' : 'false'}
        style={
          isUrgent
            ? { borderLeft: item.isSafety ? '4px solid var(--status-danger)' : '4px solid var(--status-warning)' }
            : { borderTop: '3px solid var(--chart-blue-2)' }
        }
        onClick={() => selectFinding(item)}
      >
        {/* Layer 1: Slim high-SNR role badges (3-4 max) + unified top-right CTA */}
        <div className="row-between" style={{ marginBottom: 6, gap: 8, alignItems: 'flex-start' }}>
          <div className="row" style={{ gap: 6, flexWrap: 'wrap', flex: 1, minWidth: 0 }}>
            {isUrgent ? (
              item.isSafety ? (
                <span className="badge badge-danger">安全置顶 · P0</span>
              ) : item.isBrandCompliance ? (
                <span className="badge badge-warning">P1 品牌与合规风险</span>
              ) : (
                <span className="badge badge-warning">{item.priority} 风险</span>
              )
            ) : (
              <span className={`badge ${item.isDifferentiatedAdvantage ? 'badge-success' : 'badge-info'}`}>
                机会 · {item.sellingPointBadgeCn ?? item.opportunityType ?? item.category}
              </span>
            )}

            {/* Multi-SKU workspaces show per-card SKU; single own-product avoids repeating header SKU on every card */}
            {showPerCardSkuBadge && <span className="badge badge-neutral">{item.sku}</span>}

            {/* Ops lens front-loads 21-day delta */}
            {isOpsRole && !item.insufficientSample && item.metric.delta && (
              <span
                className={`badge ${
                  isUrgent
                    ? (item.metric.deltaPp ?? 0) > 0
                      ? 'badge-danger'
                      : 'badge-neutral'
                    : (item.metric.deltaPp ?? 0) > 0
                      ? 'badge-success'
                      : 'badge-info'
                }`}
              >
                {item.metric.deltaWindowLabel ? `${item.metric.deltaWindowLabel} ` : ''}
                {item.metric.delta}
              </span>
            )}

            {/* Non-Ops & non-CS urgency reason (CS drops competitor benchmark noise; avoid duplicating P1 品牌与合规风险) */}
            {showPriorityReasonBadge && (
              <span className="badge badge-neutral">{item.priorityReason}</span>
            )}

            {/* CS lens highlights latest feedback date */}
            {isCsRole && latestDate && (
              <span className="badge badge-warning">最近：{latestDate}</span>
            )}

            {/* Merged Site + Language badge (eliminates duplicate 覆盖 + 站点 badges) */}
            {siteLangBadge && (
              <span className={`badge ${isCsRole || isOpsRole ? 'badge-info' : 'badge-neutral'}`}>
                {siteLangBadge}
              </span>
            )}

            {renderHandoffBadge(item)}
            {item.insufficientSample && <span className="badge badge-neutral">样本不足</span>}
            {item.isSample && <span className="sample-note">示例数据</span>}
          </div>
          <div className="row" style={{ gap: 6, flexShrink: 0, alignItems: 'center' }}>
            {isLongQuote && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                data-testid={`quote-expand-btn-${item.id}`}
                style={{ padding: '2px 8px', minHeight: 26, fontSize: 11, color: 'var(--ink-muted)' }}
                onClick={(e) => {
                  e.stopPropagation();
                  setExpandedFullIds((prev) => ({ ...prev, [item.id]: !prev[item.id] }));
                }}
              >
                {isFullExpanded ? '收起全文' : '展开全文'}
              </button>
            )}
            {isBossRole && q0 && q0.zh && q0.original && q0.zh !== q0.original && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                style={{ padding: '2px 8px', minHeight: 26, fontSize: 11, color: 'var(--ink-muted)' }}
                onClick={(e) => {
                  e.stopPropagation();
                  setExpandedOrigIds((prev) => ({ ...prev, [item.id]: !prev[item.id] }));
                }}
              >
                {isOrigExpanded ? '收起原文' : '展开原文'}
              </button>
            )}
            <button
              type="button"
              className="btn btn-ghost btn-sm card-link-btn"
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
        </div>

        {/* Layer 2: Focused title + single fact metric line adapted to role rigor */}
        {isUrgent ? (
          (() => {
            // PRD v1.3 P0-02: Whenever comparing against public-review competitor median (non-CS roles) and own workspace
            // mixes private/social channels with public reviews, show apples-to-apples public-review rate as the primary
            // metric next to competitor median so the delta closes 100%, with all-channel rate as transparent secondary line.
            const usePublicApplesToApples =
              !isCsRole &&
              !item.insufficientSample &&
              item.competitorMedianRatePct !== null &&
              item.competitorMedianRatePct !== undefined &&
              item.ownPublicRatePct !== null &&
              item.ownPublicRatePct !== undefined &&
              item.ownPublicNumerator !== null &&
              item.ownPublicNumerator !== undefined &&
              item.ownPublicDenominator !== null &&
              item.ownPublicDenominator !== undefined &&
              item.ownPublicDenominator > 0 &&
              item.ownPublicDenominator !== item.metric.denominator;
            const primaryRateText = item.insufficientSample
              ? '样本不足'
              : usePublicApplesToApples
                ? `${item.ownPublicRatePct!.toFixed(2)}%`
                : item.metric.rate;
            const primaryCiText =
              usePublicApplesToApples && item.ownPublicCiPct
                ? `${item.ownPublicCiPct[0].toFixed(2)}% – ${item.ownPublicCiPct[1].toFixed(2)}%`
                : item.metric.range95;
            return (
              <div className="finding-headline-row" style={{ marginBottom: 8 }}>
                <h3 style={{ margin: 0, fontSize: 'var(--text-md)', fontWeight: 700 }}>{item.title}</h3>
                <div className="finding-metric-inline" title={metricTooltip}>
                  <span
                    className="finding-metric-big"
                    style={{ color: item.isSafety ? 'var(--status-danger)' : 'var(--chart-blue-1)' }}
                  >
                    {primaryRateText}
                  </span>
                  <span className="finding-metric-meta">
                    {usePublicApplesToApples ? (
                      <>
                        {item.metric.rateLabel}（公开同口径）· {item.ownPublicNumerator} / {item.ownPublicDenominator} 条公开评论
                        {!item.insufficientSample && isProductRole && ` · 95% 置信区间 ${primaryCiText}`}
                        {` · 竞品公开评论中位 ${item.competitorMedianRatePct!.toFixed(2)}%`}
                        {` · 全渠道参考 ${item.metric.rate}（${item.metric.numerator} / ${item.metric.denominator}）`}
                        {isProductRole && countableShort && `（${countableShort}）`}
                        {!item.insufficientSample && !isOpsRole && (
                          <>
                            {' · '}
                            {item.metric.deltaWindowLabel ? `${item.metric.deltaWindowLabel} ` : ''}
                            {item.metric.delta}
                          </>
                        )}
                      </>
                    ) : (
                      <>
                        {item.metric.rateLabel} · {item.metric.numerator} / {item.metric.denominator} 条可计数样本
                        {isProductRole && countableShort && `（${countableShort}）`}
                        {!item.insufficientSample && isProductRole && ` · 95% 置信区间 ${item.metric.range95}`}
                        {!item.insufficientSample && !isOpsRole && !isCsRole && (
                          <>
                            {' · '}
                            {item.metric.deltaWindowLabel ? `${item.metric.deltaWindowLabel} ` : ''}
                            {item.metric.delta}
                          </>
                        )}
                        {isCsRole ? (
                          <>
                            {channelComposition && ` · 渠道构成：${channelComposition}`}
                            {item.csStarSummaryCn
                              ? ` · ${item.csStarSummaryCn}`
                              : quoteSampleSize > 0 &&
                                (item.insufficientSample
                                  ? ` · 含 1★ ${oneStarCount} 条`
                                  : ` · 1★ 占比 ${oneStarPct}%（${oneStarCount}/${quoteSampleSize} 条）`)}
                          </>
                        ) : (
                          !item.insufficientSample &&
                          item.competitorMedianRatePct !== null &&
                          item.competitorMedianRatePct !== undefined &&
                          ` · 竞品公开评论中位 ${item.competitorMedianRatePct.toFixed(2)}%`
                        )}
                      </>
                    )}
                  </span>
                </div>
              </div>
            );
          })()
        ) : (
          (() => {
            const usePubOpp =
              !item.insufficientSample &&
              item.ownPublicRatePct !== null &&
              item.ownPublicRatePct !== undefined &&
              item.ownPublicNumerator !== null &&
              item.ownPublicNumerator !== undefined &&
              item.ownPublicDenominator !== null &&
              item.ownPublicDenominator !== undefined &&
              item.ownPublicDenominator > 0;
            const oppPrimaryRate = item.insufficientSample
              ? '样本不足'
              : usePubOpp
                ? `${item.ownPublicRatePct!.toFixed(2)}%`
                : item.metric.rate;
            const oppPrimaryCi =
              usePubOpp && item.ownPublicCiPct
                ? `${item.ownPublicCiPct[0].toFixed(2)}% – ${item.ownPublicCiPct[1].toFixed(2)}%`
                : item.metric.range95;
            const oppCompMed = item.competitorMedianRatePct;
            const oppDelta =
              usePubOpp && oppCompMed !== null && oppCompMed !== undefined
                ? Math.round((item.ownPublicRatePct! - oppCompMed) * 10) / 10
                : null;
            const oppCmpText =
              oppDelta === null
                ? ''
                : Math.abs(oppDelta) <= 0.05
                  ? '（与竞品中位持平）'
                  : oppDelta > 0
                    ? `（高于竞品 ${Math.abs(oppDelta).toFixed(1)}pp · 较好）`
                    : `（低于竞品 ${Math.abs(oppDelta).toFixed(1)}pp · 较差）`;
            return (
              <>
                <h3 style={{ margin: '0 0 6px', fontSize: 'var(--text-base)', fontWeight: 700, lineHeight: 1.45 }}>
                  {item.title}
                </h3>
                <div className="finding-metric-inline" style={{ marginBottom: 4 }} title={metricTooltip}>
                  <span className="finding-metric-big" style={{ color: 'var(--chart-blue-1)' }}>
                    {oppPrimaryRate}
                  </span>
                  <span className="finding-metric-meta">
                    {usePubOpp
                      ? `本品公开好评 · ${item.ownPublicNumerator} / ${item.ownPublicDenominator} 条公开评论`
                      : `${item.metric.rateLabel} · ${item.metric.numerator} / ${item.metric.denominator} 条可计数样本`}
                    {!item.insufficientSample && isProductRole && ` · 95% 置信区间 ${oppPrimaryCi}`}
                    {!isCsRole && oppCompMed !== null && oppCompMed !== undefined
                      ? ` · ${item.competitorCount ? `${item.competitorCount} 款` : ''}竞品好评中位 ${oppCompMed.toFixed(2)}%${oppCmpText}`
                      : ''}
                    {!item.insufficientSample && !isOpsRole && !isCsRole && (
                      <>
                        {' · '}
                        {item.metric.deltaWindowLabel ? `${item.metric.deltaWindowLabel} ` : ''}
                        {item.metric.delta}
                      </>
                    )}
                    {isCsRole && channelComposition && ` · 渠道构成：${channelComposition}`}
                  </span>
                </div>
                {usePubOpp && item.ownPublicDenominator !== item.metric.denominator && (
                  <div style={{ fontSize: 11, color: 'var(--ink-muted)', marginBottom: 8 }}>
                    全渠道参考：{item.metric.rate}（{item.metric.numerator} / {item.metric.denominator} 条可计数样本）
                    {isProductRole && countableShort ? `（${countableShort}）` : ''}
                  </div>
                )}
              </>
            );
          })()
        )}

        {/* Layer 3: Representative quote (Boss concise Chinese-only with on-demand expand; 4-line clamp) */}
        {q0 && (
          <div className="card-subtle" style={{ padding: '7px 10px', fontSize: 'var(--text-xs)', marginBottom: 8 }}>
            <div className="row-between" style={{ color: 'var(--ink-muted)', marginBottom: 2, gap: 6, flexWrap: 'wrap' }}>
              <span className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                <span>
                  {isCsRole && isPrivateChannelQuote(q0)
                    ? `代表原话（${DOMAIN_LABEL_CN[q0.sourceDomain ?? ''] ?? '私有渠道'}）：`
                    : '代表原话：'}
                  {q0.platform} · {q0.langLabel}
                  {q0.rating !== null ? ` · ${q0.rating}★` : ' · 无星级'} · {q0.date}
                </span>
                {q0.hasStarSentimentConflict && (
                  <span className="badge badge-warning" style={{ fontSize: 10 }}>
                    星级与文本情绪存在反差
                  </span>
                )}
              </span>
              <span className="row" style={{ gap: 8 }}>
                {extraQuotes > 0 && (
                  <span style={{ color: 'var(--chart-blue-1)', fontWeight: 600 }}>
                    + 其余 {extraQuotes} 条原话（抽屉核验）
                  </span>
                )}
              </span>
            </div>
            {showBossZhOnly ? (
              <div
                style={{
                  color: 'var(--ink-primary)',
                  ...(isFullExpanded
                    ? {}
                    : {
                        display: '-webkit-box',
                        WebkitLineClamp: WORKBENCH_CONFIG.quoteCollapseLines,
                        WebkitBoxOrient: 'vertical',
                        overflow: 'hidden',
                      }),
                }}
              >
                {q0.zh}
              </div>
            ) : (
              <>
                <div
                  style={{
                    color: 'var(--ink-primary)',
                    ...(isFullExpanded
                      ? {}
                      : {
                          display: '-webkit-box',
                          WebkitLineClamp: WORKBENCH_CONFIG.quoteCollapseLines,
                          WebkitBoxOrient: 'vertical',
                          overflow: 'hidden',
                        }),
                  }}
                >
                  {q0.original}
                </div>
                {q0.zh && q0.zh !== q0.original && (
                  <div
                    style={{
                      color: 'var(--ink-secondary)',
                      marginTop: 2,
                      ...(isFullExpanded
                        ? {}
                        : {
                            display: '-webkit-box',
                            WebkitLineClamp: 3,
                            WebkitBoxOrient: 'vertical',
                            overflow: 'hidden',
                          }),
                    }}
                  >
                    中文对照：{q0.zh}
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {/* Layer 4: Theme x Role decision sentence + unified handoff footer */}
        <div className="row-between" style={{ gap: 8, flexWrap: 'wrap', fontSize: 'var(--text-xs)' }}>
          <span style={{ color: 'var(--chart-blue-6)', fontWeight: 500 }}>
            [{role}建议] {item.roleNote[role]}
          </span>
          <span style={{ color: 'var(--ink-muted)' }}>{cardFooterTarget(item)}</span>
        </div>
      </article>
    );
  };

  const matrixLeadStrip = !firstUse ? (
    <div className="card-subtle overview-matrix-strip" style={{ marginTop: isBrandRole ? 0 : 12, marginBottom: isBrandRole ? 12 : 0 }}>
      <div className="row" style={{ gap: 8, minWidth: 0 }}>
        <span className="badge badge-success">
          {leadingGap?.lead_mode === 'positive_mention_lead' ? '正向口碑领先' : '竞品对比领先'}
        </span>
        <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
          {leadingGap
            ? leadingGap.lead_mode === 'positive_mention_lead'
              ? `「${leadingGap.theme_name}」公开评论同口径：本品正面提及 ${(leadingGap.own_pos_pct ?? 0).toFixed(1)}%${
                  leadingGap.own_pub_labeled_total ? `（分母 ${leadingGap.own_pub_labeled_total} 条公开已打标）` : ''
                }，高于 ${leadingGap.competitor_count} 款竞品中位 ${(leadingGap.competitor_median_pos_pct ?? 0).toFixed(1)}%（领先 +${leadingGap.advantage_pp.toFixed(1)}pp）`
              : `「${leadingGap.theme_name}」公开评论同口径：本品负面提及 ${(leadingGap.own_neg_pct ?? 0).toFixed(1)}%${
                  leadingGap.own_pub_labeled_total ? `（分母 ${leadingGap.own_pub_labeled_total} 条公开已打标）` : ''
                }，低于 ${leadingGap.competitor_count} 款竞品中位 ${leadingGap.competitor_median_neg_pct.toFixed(1)}%（领先 +${leadingGap.advantage_pp.toFixed(1)}pp）`
            : '当前筛选下暂未形成显著正向反击优势，可在商品矩阵查看 1+10 竞品全维度对比'}
        </span>
      </div>
      <button
        type="button"
        className="btn btn-ghost btn-sm"
        onClick={() => onNavigate(buildRouteWithContext('/products', filters, { section: 'matrix' }))}
      >
        查看 1+10 竞品对比矩阵 →
      </button>
    </div>
  ) : null;

  const urgentSection = (
    <section data-section="urgent">
      <div className="section-heading">
        <h2 className="section-title" id="urgent-heading" tabIndex={-1}>
          <span>{URGENT_SECTION_TITLES[role]}</span>
          <span className="badge badge-danger">
            {isBrandRole
              ? showAllUrgent
                ? `共 ${brandDetractorItems.length} 项口碑减分项`
                : `${brandDetractorItems.length} 项重点${
                    nonSafetyUrgent.length > brandDetractorItems.length
                      ? ` / 共 ${nonSafetyUrgent.length} 项`
                      : ''
                  }`
              : showAllUrgent
                ? `共 ${urgentItems.length} 项待处理`
                : `${urgentItems.length} 项重点${
                    allUrgentCount > urgentItems.length ? ` / 共 ${allUrgentCount} 项待处理` : ''
                  }`}
          </span>
        </h2>
        <div className="row" style={{ gap: 8 }}>
          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
            {isOpsRole
              ? '按近 21 天环比增幅与一星冲击排序 · P0 始终置顶'
              : isCsRole
                ? '按最新日期倒序，同日按负面条数降序 · P0 高危安全始终置顶'
                : isBrandRole
                  ? '非安全类口碑减分项（P0 已单独置顶于顶部）'
                  : '安全风险始终置顶 · 点开卡片核验原话并交给专家'}
          </span>
          {!firstUse &&
            stats &&
            (isBrandRole ? remainingBrandDetractorCount > 0 || showAllUrgent : remainingUrgentCount > 0 || showAllUrgent) && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                style={{ border: '1px solid var(--border-hairline)' }}
                onClick={() => setShowAllUrgent((v) => !v)}
              >
                {showAllUrgent
                  ? isBrandRole
                    ? '收起至重点减分项'
                    : '收起至重点风险'
                  : isBrandRole
                    ? `展开其余 ${remainingBrandDetractorCount} 项口碑减分项（共 ${nonSafetyUrgent.length} 项）`
                    : `展开其余 ${remainingUrgentCount} 项低优风险（共 ${allUrgentCount} 项）`}
              </button>
            )}
        </div>
      </div>

      <div className="stack-md">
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
        {(isBrandRole ? brandDetractorItems : urgentItems).map(renderFindingCard)}
      </div>
    </section>
  );

  const opportunitySection = (
    <section data-section="opportunity">
      {isCsRole && oppMode === 'collapsed' && !firstUse ? (
        <div className="card-subtle overview-matrix-strip" data-testid="cs-opp-collapsed-bar">
          <div className="row" style={{ gap: 8, minWidth: 0 }}>
            <h2 className="section-title" id="opportunity-heading" tabIndex={-1} style={{ margin: 0 }}>
              {OPP_SECTION_TITLES[role]}
            </h2>
            <span className="badge badge-info">{allOpportunityCount} 项正向卖点</span>
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
              {allOpportunityCount > 0
                ? '客服视角优先处理客诉，售前答疑参考可按需展开'
                : '当前筛选范围内暂无正向卖点，重置筛选后可查看全部正向口碑'}
            </span>
          </div>
          {allOpportunityCount > 0 && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setOppDisplayOverride('all')}
            >
              展开 {allOpportunityCount} 项正向卖点
            </button>
          )}
        </div>
      ) : (
        <>
          <div className="section-heading">
            <h2 className="section-title" id="opportunity-heading" tabIndex={-1}>
              <span>{OPP_SECTION_TITLES[role]}</span>
              <span className="badge badge-info">
                {oppMode === 'all'
                  ? `共 ${opportunityItems.length} 项机会`
                  : `${opportunityItems.length} 项重点${
                      allOpportunityCount > opportunityItems.length ? ` / 共 ${allOpportunityCount} 项机会` : ''
                    }`}
              </span>
              {isBrandRole && !firstUse && (
                <span className="badge badge-success">品牌主推位 · 已展示前 {opportunityItems.length} 项</span>
              )}
              {isOpsRole && !firstUse && (
                <span className="badge badge-success">详情页合规卖点 · 已展示 {opportunityItems.length} 项</span>
              )}
            </h2>
            <div className="row" style={{ gap: 8 }}>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                按「{role}」视角排序 · 同样支持核验原话并交给专家
              </span>
              {!firstUse && stats && (remainingOppCount > 0 || oppMode === 'all') && (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  style={{ border: '1px solid var(--border-hairline)' }}
                  onClick={() => {
                    if (isCsRole) {
                      setOppDisplayOverride('collapsed');
                    } else {
                      setOppDisplayOverride(oppMode === 'all' ? 'default' : 'all');
                    }
                  }}
                >
                  {isCsRole
                    ? '折叠正向口碑参考'
                    : oppMode === 'all'
                      ? '收起至重点机会'
                      : `展开其余 ${remainingOppCount} 项机会（共 ${allOpportunityCount} 项）`}
                </button>
              )}
            </div>
          </div>

          {/* Brand lens pins the 1+10 competitor-lead summary strip RIGHT AT THE TOP of the promoted opportunities section */}
          {isBrandRole && matrixLeadStrip}

          {!firstUse && statsRes.state === 'ready' && opportunityItems.length === 0 ? (
            <StateView
              kind="empty"
              variant="inline"
              title="当前暂无可展示的正向卖点机会"
              message="随着更多好评与多语种评论入库，系统会自动汇总高频优势主题。"
            />
          ) : (
            <div className="grid-2">{opportunityItems.map(renderFindingCard)}</div>
          )}

          {!isBrandRole && !isCsRole && matrixLeadStrip}
        </>
      )}
    </section>
  );

  return (
    <div className="stack-md">
      {/* Zone 1: 顶部紧凑概览区 */}
      <div className="overview-top-stack">
        <div className="page-header overview-header" style={{ marginBottom: 0 }}>
          <div style={{ minWidth: 0, flex: '1 1 420px' }}>
            <h1 className="page-title">
              {stats?.workspace_name ? `${stats.workspace_name} · 客户声音总览` : '客户声音总览'}
            </h1>
            <p className="page-subtitle">{headerSubtitle}</p>
          </div>

          {!firstUse && (
            <div className="overview-header-actions">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => onNavigate('/onboarding')}
              >
                新增监测商品与建档
              </button>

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
                        多轮与复杂查数前往「查数」页 →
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
            </div>
          )}
        </div>

        {handoffPrompt && (
          <div className="handoff-notice">
            <div>
              <div style={{ fontWeight: 700, color: 'var(--chart-blue-6)', marginBottom: 4 }}>
                检测到执行/撰写需求：「{handoffPrompt}」
              </div>
              <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                客户声音工作台专注查数、原话核验与效果回看，不直接起草文案或对外发送。你可以将当前相关原话与指标一键打包交给 <strong>Sage App 的专家</strong> 完成撰写与审批。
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
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setHandoffPrompt(null)}
              >
                收起
              </button>
            </div>
          </div>
        )}

        {statsRes.state === 'failed' && (
          <FailureState kind={statsRes.kind} what="总览统计" onRetry={reloadStats} variant="bar" />
        )}

        <DataLineageBar lineage={stats?.data_lineage} />

        {freshnessSyncedMsg ? (
          <div
            className="state-view state-view--bar stale-banner-compact"
            role="status"
            data-testid="freshness-synced-bar"
            style={{
              borderLeftColor: 'var(--status-success)',
              background: 'var(--status-success-bg)',
              borderColor: 'var(--status-success-border)',
            }}
          >
            <span className="badge badge-success">已同步</span>
            <strong className="state-view-title">{freshnessSyncedMsg}</strong>
          </div>
        ) : (
          <StaleBanner
            compact
            freshness={stats?.data_freshness}
            refreshing={syncingFreshness}
            onRefresh={() => void handleRefresh()}
          />
        )}

        {/* Merged Perspective & Global Slice Control Bar */}
        {!firstUse && stats && (
          <SliceFilterBar
            compact
            leadingSlot={roleSwitcherControl}
            footerSlot={roleSummaryBar}
            filters={filters}
            available={stats.available_filters}
            vineExcludedCount={stats.vine_excluded_count}
            totalVoicesCount={stats.total_voices}
            hitSummary={activeFilterHitSummary}
            highlightVine={isOpsRole}
            staleDomains={stats.data_freshness?.is_stale ? stats.data_freshness?.stale_domains : undefined}
            syncingFreshness={syncingFreshness}
            onSyncFreshness={() => void handleRefresh()}
            onChange={setFilters}
          />
        )}

        {/* Role-Specific 4-Tile KPI Pulse */}
        {renderRoleKpiGrid()}

        {/* Boss Lens: D24 Estimated Financial Loss Callout (when return & cost tables exist) */}
        {!firstUse && isBossRole && stats?.financial_loss && (
          <div
            className="card-subtle row-between"
            role="region"
            aria-label="退货与质保直接损失估算"
            data-testid="overview-financial-loss"
            style={{
              padding: '10px 14px',
              gap: 10,
              flexWrap: 'wrap',
              borderLeft: '4px solid var(--status-warning)',
            }}
          >
            <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center', minWidth: 0 }}>
              <span className="badge badge-warning">经营损失估算</span>
              {stats.financial_loss.is_calibrated && (
                <span className="badge badge-neutral">预览数据</span>
              )}
              <strong className="mono" style={{ fontSize: 'var(--text-md)', color: 'var(--status-danger)' }}>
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
              style={{ flexShrink: 0 }}
              onClick={() =>
                onNavigate(
                  buildRouteWithContext(
                    primaryProductId ? `/products/${primaryProductId}` : '/products',
                    filters
                  )
                )
              }
            >
              查看单品成本明细 →
            </button>
          </div>
        )}

        {/* Ops Lens: D13 Ad Search Terms x Review Pain-Point Leak Callout */}
        {!firstUse && isOpsRole && stats?.ads_pain_cross?.available && stats.ads_pain_cross.leak_terms.length > 0 && (
          <div
            className="card-subtle row-between"
            role="region"
            aria-label="广告搜索词漏斗预警"
            data-testid="overview-ads-pain-callout"
            style={{
              padding: '10px 14px',
              gap: 10,
              flexWrap: 'wrap',
              borderLeft: '4px solid var(--chart-blue-1)',
            }}
          >
            <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center', minWidth: 0 }}>
              <span className="badge badge-info">广告×口碑交叉诊断</span>
              {stats.ads_pain_cross.is_calibrated && (
                <span className="badge badge-warning">预览数据</span>
              )}
              <strong style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-primary)' }}>
                发现 {stats.ads_pain_cross.leak_terms.length} 个高花费低转化预警词关联高频差评
              </strong>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                总花费 {stats.ads_pain_cross.leak_terms[0]?.currency ?? 'USD'}{' '}
                {stats.ads_pain_cross.total_spend.toLocaleString('en-US', { maximumFractionDigits: 0 })}
                {stats.ads_pain_cross.overall_acos_pct != null
                  ? ` · 综合 ACoS ${stats.ads_pain_cross.overall_acos_pct.toFixed(1)}%`
                  : ''}
              </span>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              style={{ flexShrink: 0 }}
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
              查看广告词与差评对照 →
            </button>
          </div>
        )}
      </div>

      {!firstUse && stats && stats.total_voices === 0 && hasActiveSliceFilters(filters) && (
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
              {roleSwitcherControl}
            </div>
          )}
        </section>
      )}

      {/* Main Decision Flow — dynamically reordered per active role while keeping P0 safety pinned at top */}
      {(!firstUse || showSample) && (
        <div className="stack-lg">
          {isBrandRole ? (
            <>
              {/* Brand lens: P0 Safety Red-Line Pin ALWAYS at top -> Promoted Opportunities (#1) -> Brand Detractors (#2) */}
              {safetyItems.length > 0 && (
                <section data-section="p0-pin" aria-label="P0 安全红线置顶">
                  <div className="section-heading">
                    <h2 className="section-title" id="p0-pin-heading" tabIndex={-1}>
                      <span>P0 安全红线置顶</span>
                      <span className="badge badge-danger">{safetyItems.length} 项高危 · 永不隐藏</span>
                    </h2>
                    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                      任何视角下安全项始终保底置顶，优先处理后再放大品牌卖点
                    </span>
                  </div>
                  <div className="stack-md">{safetyItems.map(renderFindingCard)}</div>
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

          {/* Zone 4: 第三扩展区（有实时数据时自动点亮并附血缘标注；未接入时严格保持待接入态） */}
          <div className="stack-md">
            {!firstUse && stats?.extended_scenarios?.any_connected ? (
              (() => {
                const ext = stats.extended_scenarios;
                const liveCount = [ext.logistics.connected, ext.qa.connected, ext.ai_visibility.connected].filter(
                  Boolean
                ).length;
                const logisticsTarget = primaryProductId
                  ? buildRouteWithContext(`/products/${primaryProductId}`, filters, { tab: '口碑与履约' })
                  : '/products';
                const qaTarget = buildRouteWithContext('/workbench/new', filters, {
                  source_domain: 'service_ticket',
                });
                const aiTarget = '/reports?template=8';
                const liveCards = [
                  {
                    key: 'logistics' as const,
                    name: '物流与包装破损',
                    connected: ext.logistics.connected,
                    isCalibrated: ext.logistics.is_calibrated,
                    empiricalBadge: '真实履约',
                    headline: ext.logistics.headline,
                    detail: ext.logistics.detail,
                    ctaLabel: ext.logistics.connected ? '查看批次与物流矩阵 →' : '去连接数据源 →',
                    onClick: () =>
                      onNavigate(ext.logistics.connected ? logisticsTarget : '/connectors?focus=logistics'),
                  },
                  {
                    key: 'qa' as const,
                    name: '站内问答与售前顾虑',
                    connected: ext.qa.connected,
                    isCalibrated: ext.qa.is_calibrated,
                    empiricalBadge: '真实工单',
                    headline: ext.qa.headline,
                    detail: ext.qa.detail,
                    ctaLabel: ext.qa.connected ? '查售前问答原话 →' : '去连接数据源 →',
                    onClick: () => onNavigate(ext.qa.connected ? qaTarget : '/connectors?focus=qa'),
                  },
                  {
                    key: 'ai_visibility' as const,
                    name: 'AI 搜索口碑可见度',
                    connected: ext.ai_visibility.connected,
                    isCalibrated: ext.ai_visibility.is_calibrated,
                    empiricalBadge: '真实跑测',
                    headline: ext.ai_visibility.headline,
                    detail: ext.ai_visibility.detail,
                    ctaLabel: ext.ai_visibility.connected ? '查看 AI 可见度报告 →' : '去连接数据源 →',
                    onClick: () =>
                      onNavigate(ext.ai_visibility.connected ? aiTarget : '/connectors?focus=ai_visibility'),
                  },
                ];
                return (
                  <section
                    className="card stack-sm"
                    data-testid="overview-extended-live"
                    aria-label="扩展监测场景"
                  >
                    <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                      <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                        <h2 className="section-title">3. 扩展监测场景</h2>
                        <span className="badge badge-success">已接入 {liveCount} / 3 项</span>
                      </div>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => onNavigate('/connectors?focus=extensible')}
                      >
                        管理数据源与扩展能力 →
                      </button>
                    </div>
                    <div className="grid-3">
                      {liveCards.map((card) => (
                        <div
                          key={card.key}
                          className="card-subtle stack-xs"
                          data-testid={`ext-card-${card.key}`}
                          data-connected={card.connected ? 'true' : 'false'}
                          style={{ padding: 14 }}
                        >
                          <div className="row-between" style={{ gap: 6, flexWrap: 'wrap' }}>
                            <strong style={{ fontSize: 'var(--text-sm)' }}>{card.name}</strong>
                            <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
                              {card.connected ? (
                                <>
                                  <span className="badge badge-success">已接入</span>
                                  <span className={`badge ${card.isCalibrated ? 'badge-warning' : 'badge-info'}`}>
                                    {card.isCalibrated ? '预览数据' : card.empiricalBadge}
                                  </span>
                                </>
                              ) : (
                                <span className="badge badge-neutral">未接入</span>
                              )}
                            </div>
                          </div>
                          <div
                            style={{
                              fontSize: 'var(--text-md)',
                              fontWeight: 700,
                              color: card.connected ? 'var(--chart-blue-1)' : 'var(--ink-muted)',
                            }}
                          >
                            {card.headline}
                          </div>
                          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', flex: 1 }}>
                            {card.detail}
                          </div>
                          <div className="row" style={{ paddingTop: 4, gap: 6, flexWrap: 'wrap' }}>
                            <button
                              type="button"
                              className={`btn btn-sm ${card.connected ? 'btn-secondary' : 'btn-ghost'}`}
                              onClick={card.onClick}
                            >
                              {card.ctaLabel}
                            </button>
                            {!card.connected && (
                              <button
                                type="button"
                                className="btn btn-ghost btn-sm"
                                data-testid={`ext-preview-${card.key}`}
                                onClick={() => setSamplePreviewKey(card.key)}
                              >
                                查看示例效果
                              </button>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  </section>
                );
              })()
            ) : (
              <section className="card-subtle" data-testid="overview-extended-unconnected">
                <div className="row-between" style={{ gap: 10, flexWrap: 'wrap' }}>
                  <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                    <h2 className="section-title">3. 扩展监测场景（未接入 0 / 3 项）</h2>
                    <span className="badge badge-neutral">未接入 · 不显示 0</span>
                  </div>
                  <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => onNavigate('/connectors?focus=extensible')}
                    >
                      去连接数据源 →
                    </button>
                  </div>
                </div>
                <div className="row" style={{ marginTop: 10, gap: 8, flexWrap: 'wrap' }}>
                  {scenarioTiles.map((tile) => {
                    const previewKey = (SCENARIO_FOCUS_PARAM[tile.id] ?? 'logistics') as IsolatedSamplePreview['key'];
                    return (
                      <div
                        key={tile.id}
                        className="card row"
                        style={{ padding: '6px 10px', gap: 8, alignItems: 'center', fontSize: 'var(--text-xs)' }}
                      >
                        <strong>{tile.name}</strong>
                        <span style={{ color: 'var(--ink-muted)' }}>未接入</span>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          style={{ padding: '3px 8px', minHeight: 26 }}
                          onClick={() => setSamplePreviewKey(previewKey)}
                        >
                          查看示例效果
                        </button>
                      </div>
                    );
                  })}
                </div>
              </section>
            )}

            {/* 口碑效果回看：严格 3 态条件渲染 */}
            {effectState === 'empty' ? (
              <section className="card-subtle overview-effect-empty-bar" aria-label="口碑效果回看">
                <div className="row" style={{ gap: 8, minWidth: 0 }}>
                  <span className="badge badge-neutral">口碑效果回看 · 0 项进行中</span>
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    尚未交给专家 · 从上方任意发现中点击「核验并交给专家」发起首次交接后，将在此自动追踪 21 天口碑变化
                  </span>
                </div>
                <div className="row" style={{ gap: 6, flexShrink: 0 }}>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={jumpToP0}>
                    定位 P0 安全项
                  </button>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('/actions')}>
                    查看全部 →
                  </button>
                </div>
              </section>
            ) : (
              <section className="card stack-md" aria-label="口碑效果回看">
                <div className="row-between">
                  <div>
                    <h2 className="section-title">
                      <span>口碑效果回看</span>
                      <span className="badge badge-info">进行中 {activeActionsCount} 项</span>
                    </h2>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                      只读同步自 Sage App 专家执行进度与 21 天口碑变化
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => onNavigate('/actions')}
                  >
                    查看全部 →
                  </button>
                </div>

                <div className="grid-2">
                  <div className="stack-sm">
                    <div className="row-between">
                      <strong style={{ fontSize: 'var(--text-sm)' }}>最新交接</strong>
                      <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                        累计 {totalActionsCount} 项
                      </span>
                    </div>
                    <LiveActionList
                      compact
                      limit={3}
                      refreshKey={handoffCount + refreshVersion}
                      emptyActionLabel="定位 P0 安全项"
                      onEmptyAction={jumpToP0}
                    />
                  </div>

                  {firstUse && showSample ? (
                    <div className="stack-sm">
                      <div className="row-between">
                        <strong style={{ fontSize: 'var(--text-sm)' }}>21 天口碑变化</strong>
                        <span className="sample-note">示例数据</span>
                      </div>
                      {EFFECT_REVIEW_ITEMS.map((item) => (
                        <button
                          key={item.id}
                          type="button"
                          className="card-subtle card-clickable card-button"
                          style={{
                            padding: 12,
                            borderColor: item.isRelapsed ? 'var(--status-danger-border)' : 'var(--border-hairline)',
                          }}
                          onClick={() => onNavigate('/actions')}
                        >
                          <div className="row-between" style={{ marginBottom: 6 }}>
                            <span
                              className={`badge ${
                                item.isRelapsed
                                  ? 'badge-danger'
                                  : item.appStatus === '已达标待复检'
                                    ? 'badge-success'
                                    : 'badge-info'
                              }`}
                            >
                              {item.appStatus}
                            </span>
                            <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{item.syncedAt}</span>
                          </div>
                          <div style={{ fontSize: 'var(--text-sm)', fontWeight: 600, marginBottom: 4, lineHeight: 1.4 }}>
                            {item.title}
                          </div>
                          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginBottom: 8 }}>
                            执行专家：{item.expertName}
                          </div>
                          <div className="row-between" style={{ fontSize: 'var(--text-xs)' }}>
                            <span
                              style={{
                                fontWeight: 700,
                                color: item.isRelapsed ? 'var(--status-danger)' : 'var(--status-success)',
                              }}
                            >
                              21天：{item.sentimentDelta21d}
                            </span>
                            <span className="mono" style={{ color: 'var(--ink-secondary)' }}>
                              {item.ratingBefore.toFixed(2)}★ → {item.ratingAfter.toFixed(2)}★
                            </span>
                          </div>
                        </button>
                      ))}
                    </div>
                  ) : effectState === 'waiting_launch' ? (
                    <div className="card-subtle stack-sm" style={{ padding: 14 }}>
                      <div className="row-between">
                        <strong style={{ fontSize: 'var(--text-sm)' }}>21 天口碑归因</strong>
                        <span className="badge badge-neutral">等待专家确认落地</span>
                      </div>
                      <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                        已有 {totalActionsCount} 项交接等待专家在 Sage App 确认落地；落地节点回传后，将在此自动追踪 21 天口碑变化与 +7/+30 天复检结果。
                      </p>
                      <div>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => onNavigate('/actions')}
                        >
                          查看交接状态与周度走势 →
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="card-subtle stack-sm" style={{ padding: 14 }}>
                      <div className="row-between">
                        <strong style={{ fontSize: 'var(--text-sm)' }}>21 天口碑归因</strong>
                        <span className={`badge ${relapsedActionsCount > 0 ? 'badge-danger' : 'badge-success'}`}>
                          已落地追踪 {launchedActionsCount} 项
                        </span>
                      </div>
                      <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                        已完成或进入回看 {launchedActionsCount} 项，其中口碑已改善 {improvedActionsCount} 项
                        {relapsedActionsCount > 0 ? `，复发需重开 ${relapsedActionsCount} 项` : ''}。可在效果回看页查看专项归因曲线与改前/改后原话对比。
                      </p>
                      <div>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => onNavigate('/actions')}
                        >
                          查看专项归因与周度走势 →
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </section>
            )}
          </div>
        </div>
      )}
      <SamplePreviewModal
        previewKey={samplePreviewKey}
        onClose={() => setSamplePreviewKey(null)}
        onGoConnect={() => onNavigate(`/connectors?focus=${samplePreviewKey ?? 'extensible'}`)}
      />
    </div>
  );
};
