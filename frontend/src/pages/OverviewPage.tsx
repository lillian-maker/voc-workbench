import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import {
  DEMO_PREVIEW_FINDINGS,
  FindingItem,
  OriginalQuote,
  RolePerspective,
} from '../data/mockData';
import { findingFromApi } from '../data/findings';
import { fmtNps, formatLocalDateTime } from '../data/format';
import { resolveSageExpert, SAGE_EXPERTS, SageExpertProfile } from '../data/sageExperts';
import {
  AvailableFilters,
  buildSliceQuery,
  getActions,
  getOverview,
  getProducts,
  SliceFilters,
} from '../api/client';
import { localizeDomainCn } from '../config/workbenchConfig';
import { buildRouteWithContext, parseHashSearchParams, parseSliceFiltersFromHash } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { clearAnnouncements } from '../a11y/announce';
import { OpticalBeamConnectors } from '../components/OpticalBeamConnectors';
import { EmptyFilterCard } from '../components/EmptyFilterCard';
import { FailureState, StateView } from '../components/StateView';
import type { RbacIdentity } from '../components/TopNav';
import { SageCheckbox, SageIconButton, SageSegmentedControl, SageSelect } from '../components/ui';
import { MetricHint } from '../data/metricGlossary';
import { buildCommercialDeliverables, computeStarThreshold } from '../data/commercialPreviews';

export interface OverviewPageProps {
  refreshVersion?: number;
  activeRole?: RolePerspective;
  rbacIdentity?: RbacIdentity;
  onRoleChange?: (role: RolePerspective) => void;
  externalFilters?: SliceFilters;
  onExternalFiltersChange?: (next: SliceFilters) => void;
  availableFilters?: AvailableFilters;
  vineExcludedCount?: number;
  selectedOwnProductId?: string;
  routeSearch?: string;
  onFreshnessSynced?: () => void;
  onSelectFinding: (finding: FindingItem, initialTab?: 'listing_draft' | 'summary' | 'quotes' | 'handoff') => void;
  onNavigate: (path: string, query?: string) => void;
  onToast: (msg: string) => void;
}

function resolveExpertProfile(name?: string, isOpportunity?: boolean): SageExpertProfile {
  return resolveSageExpert(name, isOpportunity);
}

function fmtShortTime(iso?: string | null): string {
  if (!iso) return '12-23 20:41';
  return formatLocalDateTime(iso, { short: true }) || '12-23 20:41';
}

function deriveCode(productTitle?: string, workspaceName?: string): string {
  const m = (productTitle || workspaceName || '').match(/\b([A-Z]{2,3}\d{2,4})\b/);
  return m?.[1] || '主力本品';
}

function fmtPpDelta(delta: number | null | undefined): string {
  if (delta === null || delta === undefined || !Number.isFinite(delta)) return '—';
  const r = Math.round(delta * 10) / 10;
  return `${r > 0 ? '+' : ''}${r.toFixed(1)}pp`;
}

function buildFullEnglishOriginal(original?: string | null, zh?: string | null): string {
  const raw = (original || '').replace(/\s+/g, ' ').trim();
  if (!raw || raw === (zh || '').replace(/\s+/g, ' ').trim()) return '';
  if (!/[A-Za-z]{3,}/.test(raw)) return '';
  return raw;
}

function buildConciseExecutiveSummary(
  item: FindingItem,
  code: string,
  podState: 'A' | 'B' | 'C',
  totalQuotes: number
): string {
  const pubNum = item.ownPublicNumerator ?? item.metric.numerator ?? totalQuotes;
  const rate = (item.ownPublicRatePct ?? item.metric.ratePct ?? 0).toFixed(1);
  const delta = item.deltaVsCompPp;
  const title = item.title || '';

  if (title.includes('电气') || title.includes('过热')) {
    const absD = Math.abs(delta ?? 0.9).toFixed(1);
    const cmpText = (delta ?? -0.9) <= 0 ? `低于竞品均值 ${absD}pp` : `高于竞品均值 ${absD}pp`;
    return `${code} 虽${cmpText}，但 ${totalQuotes || pubNum} 条原话触及 P0 电气安全红线，建议立即交由安全专家批次溯源。`;
  }
  if (title.includes('异味')) {
    return podState === 'B'
      ? `${pubNum} 条公开差评与私有工单交叉印证烘干异味风险，专家已接单，建议重点盯防 24h 排查进展。`
      : `${code} 检出 ${pubNum} 条异味风险原话触及 P0 红线，建议立即交由安全专家开展材质与烘干溯源。`;
  }
  if (item.layer === 'opportunity') {
    const leadText =
      delta !== null && delta !== undefined
        ? `领先竞品 ${fmtPpDelta(delta)}`
        : '高于竞品中位';
    return `公开好评占比 ${rate}% ${leadText}，建议交由品牌专家提炼买家原话放大主图与五点卖点。`;
  }
  if (item.isSafety) {
    return `${code} 检出 ${pubNum} 条「${item.shortName || title}」安全风险原话，建议优先交由安全专家核查边界与批次。`;
  }
  const gapText =
    delta !== null && delta !== undefined
      ? `（较竞品 ${fmtPpDelta(delta)}）`
      : '';
  return `${code}「${item.shortName || title}」公开负面占比 ${rate}%${gapText}，建议交由专家核对根因并跟进闭环。`;
}

function buildRoleVerdict(
  role: RolePerspective,
  code: string,
  p0Count: number,
  healthScore: number | null,
  topOppTitle?: string,
  isEmptyData?: boolean
): string {
  if (isEmptyData) {
    return `当前筛选条件下暂无 ${code} 客户声音记录，可调整时间或筛选范围`;
  }
  const hs = healthScore !== null ? healthScore.toFixed(1) : '—';
  if (p0Count === 0) {
    switch (role) {
      case '产品':
        return `${code} 当前无 P0 安全红线预警，建议持续优化体验短板并巩固核心卖点`;
      case '品牌':
        return `${code}「${(topOppTitle || '高性价比口碑认可').replace(/口碑认可$/, '')}」表现突出，适合放大详情页心智`;
      case '运营':
        return `${code} 当前健康分 ${hs}，无 P0 安全红线预警，可聚焦短板优化与高星转化`;
      case '客服':
        return `${code} 当前无 P0 安全客诉预警，建议持续跟进私有渠道常规工单`;
      default:
        return `${code} 当前无 P0 安全红线预警，健康分 ${hs}，可聚焦重点短板与正向杠杆`;
    }
  }
  switch (role) {
    case '产品':
      return `${code} 有 ${p0Count} 项 P0 安全红线需优先根因闭环，清零后可解除 69 分封顶`;
    case '品牌':
      return `${code}「${(topOppTitle || '高性价比口碑认可').replace(/口碑认可$/, '')}」显著领先竞品，适合放大详情页心智`;
    case '运营':
      return `${code} 当前健康分 ${hs}，建议同步处置安全差评并放大高星卖点转化`;
    case '客服':
      return `${code} 需优先跟进 ${p0Count} 项安全客诉与私有渠道负面工单，缩短响应时长`;
    default:
      return `${code} 口碑受 ${p0Count} 项 P0 安全红线封顶，清零后健康分可跃升至 69+`;
  }
}

const FATAL_HIGHLIGHT_PATTERNS = [
  /烧焦的?塑料味?|电子元件烧焦|烧焦味?|焦糊味?|焦味|刺鼻(?:的)?(?:化学|塑料)?气?味|化学残留|异味|冒烟|起火|发烫|过热|烫手|漏电|短路|断电|火花|割伤|划伤|锋利|裂开|脆裂|破损|断裂|漏水|喷淋故障|停机|报错|失灵|故障|异响|噪音过大|值回票价|性价比(?:很|极|超)?高|安装(?:非常|很)?(?:简单|便捷|顺畅)|上手很快/i,
  /burning\s+plastic|burnt?\s+smell|chemical\s+smell|toxic\s+odor|overheat\w*|smoke|spark\w*|fire|shock|sharp\s+edge|cut\s+my|crack\w*|broken|leak\w*|stopped\s+working|great\s+value|worth\s+every\s+penny|easy\s+to\s+set\s*up/i,
];

function renderHighlightedQuote(text: string, isPositive: boolean): React.ReactNode {
  if (!text) return '暂无原话摘录。';
  for (const re of FATAL_HIGHLIGHT_PATTERNS) {
    const m = text.match(re);
    if (m && m.index !== undefined) {
      const start = m.index;
      const end = start + m[0].length;
      return (
        <>
          {text.slice(0, start)}
          <mark className={`os-quote-highlight ${isPositive ? 'is-positive' : 'is-risk'}`}>
            {text.slice(start, end)}
          </mark>
          {text.slice(end)}
        </>
      );
    }
  }
  return text;
}

const QUOTE_KW_CHIPS: [RegExp, string][] = [
  [/烧焦|焦味|冒烟|起火/, '电子烧焦'],
  [/塑料|化学|刺鼻|异味/, '异味残留'],
  [/过热|发烫|烫手/, '温控过热'],
  [/退货|退换|退款/, '退换货'],
  [/水泵|漏水|喷淋/, '水路故障'],
  [/割伤|划伤|尖锐|毛刺/, '边缘毛刺'],
  [/故障|坏了|停机|报错/, '停机失效'],
  [/性价比|值回|物超所值/, '高性价比'],
  [/安装|上手|简单/, '安装便捷'],
];

function deriveQuoteChips(item: FindingItem, quoteText: string): string[] {
  const tags: string[] = [];
  for (const [re, label] of QUOTE_KW_CHIPS) {
    if (re.test(`${quoteText} ${item.title}`) && !tags.includes(label)) {
      tags.push(label);
    }
    if (tags.length >= 3) break;
  }
  if (tags.length < 2) {
    tags.push(item.layer === 'opportunity' ? '高星卖点' : '重点核验');
  }
  return tags;
}

function buildRootCauseBreakdown(item: FindingItem): { label: string; pct: number }[] {
  const subs = item.subIssues ?? [];
  if (subs.length >= 2) {
    const top = subs.slice(0, 3);
    const total = top.reduce((s, x) => s + Math.max(1, x.count ?? 1), 0);
    let rem = 100;
    return top.map((x, idx) => {
      const pct = idx === top.length - 1 ? Math.max(0, rem) : Math.round((Math.max(1, x.count ?? 1) / total) * 100);
      rem -= pct;
      return { label: x.label, pct };
    });
  }
  if (item.title.includes('异味')) {
    return [
      { label: '烘干异味残留', pct: 54 },
      { label: '电子烧焦气味', pct: 31 },
      { label: '材质初用味道', pct: 15 },
    ];
  }
  if (item.title.includes('电气') || item.title.includes('过热')) {
    return [
      { label: '烘干温控过热', pct: 50 },
      { label: '自动断电保护', pct: 33 },
      { label: '电源线发热', pct: 17 },
    ];
  }
  if (item.title.includes('物理') || item.title.includes('割伤') || item.title.includes('破裂')) {
    return [
      { label: '结构边缘毛刺', pct: 46 },
      { label: '部件老化脆裂', pct: 36 },
      { label: '卡扣受力断裂', pct: 18 },
    ];
  }
  if (item.layer === 'opportunity') {
    return [
      { label: '价格功能比突出', pct: 52 },
      { label: '省心省力解放双手', pct: 31 },
      { label: '新手安装上手快', pct: 17 },
    ];
  }
  return [
    { label: '核心功能停摆', pct: 48 },
    { label: '水路与部件故障', pct: 32 },
    { label: '使用体验衰减', pct: 20 },
  ];
}

function derivePulseSeries(item: FindingItem): { values: number[]; peakLabel: string } {
  const trend = item.weeklyTrend ?? [];
  if (trend.length >= 3) {
    const values = trend.map((t) => Number((t.ratePct ?? 0).toFixed(2)));
    let maxIdx = 0;
    for (let i = 1; i < values.length; i += 1) {
      if (values[i] > values[maxIdx]) maxIdx = i;
    }
    const peak = trend[maxIdx];
    return { values, peakLabel: `峰值 ${values[maxIdx].toFixed(1)}% · ${peak.numerator} 条` };
  }
  const base = Math.max(0.4, item.ownPublicRatePct ?? item.metric.ratePct ?? 1.0);
  const ratio = [0.45, 0.55, 0.35, 0.72, 0.62, 1.0, 0.78, 0.58, 0.85, 0.5, 0.65, 0.4];
  const values = ratio.map((r) => Number((base * r).toFixed(2)));
  const maxV = Math.max(...values);
  const n = item.ownPublicNumerator ?? item.metric.numerator ?? 1;
  return { values, peakLabel: `峰值 ${maxV.toFixed(1)}% · ${Math.max(1, Math.round(n * 0.45))} 条` };
}

function buildQuotePageTokens(total: number, current: number): (number | 'ellipsis')[] {
  if (total <= 6) {
    return Array.from({ length: total }, (_, i) => i);
  }
  const set = new Set<number>([0, total - 1, current]);
  if (current - 1 >= 0) set.add(current - 1);
  if (current + 1 < total) set.add(current + 1);
  if (current <= 2) {
    set.add(1);
    set.add(2);
    set.add(3);
  } else if (current >= total - 3) {
    set.add(total - 2);
    set.add(total - 3);
    set.add(total - 4);
  }
  const sorted = Array.from(set).sort((a, b) => a - b);
  const out: (number | 'ellipsis')[] = [];
  for (let i = 0; i < sorted.length; i += 1) {
    if (i > 0 && sorted[i] - sorted[i - 1] > 1) out.push('ellipsis');
    out.push(sorted[i]);
  }
  return out;
}

function renderPulseSparkline(
  item: FindingItem,
  pulseMeta: { values: number[]; peakLabel: string }
): React.ReactNode {
  const { values, peakLabel } = pulseMeta;
  const w = 380;
  const h = 124;
  const padX = 10;
  const padT = 10;
  const padB = 32;
  const plotBottom = h - padB;
  const maxV = Math.max(...values, 0.5);
  const pts = values.map((v, i) => ({
    x: padX + (i / Math.max(values.length - 1, 1)) * (w - padX * 2),
    y: padT + (1 - v / maxV) * (plotBottom - padT),
    v,
  }));
  let d = `M ${pts[0].x.toFixed(1)} ${pts[0].y.toFixed(1)}`;
  for (let i = 1; i < pts.length; i += 1) {
    const prev = pts[i - 1];
    const curr = pts[i];
    const cx = ((prev.x + curr.x) / 2).toFixed(1);
    d += ` C ${cx} ${prev.y.toFixed(1)}, ${cx} ${curr.y.toFixed(1)}, ${curr.x.toFixed(1)} ${curr.y.toFixed(1)}`;
  }
  const area = `${d} L ${pts[pts.length - 1].x.toFixed(1)} ${plotBottom} L ${pts[0].x.toFixed(1)} ${plotBottom} Z`;
  let maxIdx = 0;
  for (let i = 1; i < pts.length; i += 1) {
    if (pts[i].v > pts[maxIdx].v) maxIdx = i;
  }
  const peakPt = pts[maxIdx];
  const midY = padT + (plotBottom - padT) * 0.5;

  return (
    <div className="os-pulse-wrap" key={`pulse-${item.id}`}>
      <svg
        viewBox={`0 0 ${w} ${h}`}
        className="os-pulse-svg"
        data-testid="overview-pulse-svg"
        style={{ width: '100%', height: 'auto', display: 'block', overflow: 'hidden' }}
        role="img"
        aria-label={`近12周提及脉冲，${peakLabel}`}
      >
        <defs>
          <linearGradient id={`pulse-fill-${item.id}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#396397" stopOpacity="0.16" />
            <stop offset="100%" stopColor="#396397" stopOpacity="0.01" />
          </linearGradient>
        </defs>
        <line x1={padX} y1={padT} x2={w - padX} y2={padT} stroke="#E8EDF3" strokeWidth="1" strokeDasharray="3 3" />
        <line x1={padX} y1={midY} x2={w - padX} y2={midY} stroke="#E8EDF3" strokeWidth="1" strokeDasharray="3 3" />
        <line x1={padX} y1={plotBottom} x2={w - padX} y2={plotBottom} stroke="#E2E8F0" strokeWidth="1" />
        <path className="os-pulse-area" d={area} fill={`url(#pulse-fill-${item.id})`} />
        <path
          className="os-pulse-line"
          data-testid="pulse-curve-path"
          pathLength={1}
          d={d}
          fill="none"
          stroke="#396397"
          strokeWidth="2"
          strokeLinecap="round"
        />
        <circle className="os-pulse-peak-dot" cx={peakPt.x} cy={peakPt.y} r="3.5" fill="#FFFFFF" stroke="#396397" strokeWidth="1.8" />
        <text x={padX} y={h - 11} textAnchor="start" fontSize={12} fill="#94A3B8" data-chart-xaxis="true">
          12 周前
        </text>
        <text x={w / 2} y={h - 11} textAnchor="middle" fontSize={12} fill="#94A3B8" data-chart-xaxis="true">
          6 周前
        </text>
        <text x={w - padX} y={h - 11} textAnchor="end" fontSize={12} fill="#94A3B8" data-chart-xaxis="true">
          近期
        </text>
      </svg>
    </div>
  );
}

const TIME_OPTIONS = [
  { value: '', label: '全部时间' },
  { value: '30', label: '近 30 天' },
  { value: '90', label: '近 90 天' },
  { value: '180', label: '近 180 天' },
];

type RoleFocusTelemetry = 'roots' | 'nps' | 'rank' | 'private' | null;

const ROLE_FOCUS_META: Record<
  RolePerspective,
  { badge: string; focusTelemetry: RoleFocusTelemetry }
> = {
  老板: { badge: '', focusTelemetry: null },
  产品: { badge: '产品焦点 · 优先根因与改款', focusTelemetry: 'roots' },
  品牌: { badge: '品牌焦点 · 放大领先卖点', focusTelemetry: 'nps' },
  运营: { badge: '运营焦点 · 星级与竞品身位', focusTelemetry: 'rank' },
  客服: { badge: '客服焦点 · 高危与私有工单', focusTelemetry: 'private' },
};

export const OverviewPage: React.FC<OverviewPageProps> = ({
  refreshVersion = 0,
  activeRole = '老板',
  externalFilters,
  onExternalFiltersChange,
  availableFilters,
  vineExcludedCount = 0,
  selectedOwnProductId,
  routeSearch = '',
  onSelectFinding,
  onNavigate,
  onToast,
}) => {
  const tierARef = useRef<HTMLDivElement | null>(null);
  const listZoneRef = useRef<HTMLDivElement | null>(null);
  const filterPopRef = useRef<HTMLDivElement | null>(null);
  const morePopRef = useRef<HTMLDivElement | null>(null);
  const quoteBodyRef = useRef<HTMLParagraphElement | null>(null);

  const [filterOpen, setFilterOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [expertMenuOpen, setExpertMenuOpen] = useState(false);
  const [customExpertByFinding, setCustomExpertByFinding] = useState<Record<string, string>>({});
  const [selectedFindingId, setSelectedFindingId] = useState<string>('');
  const [quoteIdx, setQuoteIdx] = useState<number>(0);
  const [showQuoteOriginal, setShowQuoteOriginal] = useState<boolean>(false);
  const [quoteExpanded, setQuoteExpanded] = useState<boolean>(false);
  const [quoteOverflowing, setQuoteOverflowing] = useState<boolean>(false);
  const [quoteAnimKey, setQuoteAnimKey] = useState<number>(0);
  const [upperAnimKey, setUpperAnimKey] = useState<number>(0);
  const [cabinAnimKey, setCabinAnimKey] = useState<number>(0);
  const [showAllSignalList, setShowAllSignalList] = useState<boolean>(false);
  const [railMode, setRailMode] = useState<'core' | 'risk' | 'opp' | 'all'>('core');
  const [signalSearch, setSignalSearch] = useState<string>('');
  const prevExpertNameRef = useRef<string>('');
  const prevRoleRef = useRef<RolePerspective>(activeRole);
  const pendingRoleResetRef = useRef<boolean>(false);
  const pendingFilterResetRef = useRef<boolean>(false);
  const forceP0FirstRef = useRef<boolean>(false);

  const resetRightLocalState = (clearExpertOverrides = true) => {
    setQuoteIdx(0);
    setShowQuoteOriginal(false);
    setQuoteExpanded(false);
    setQuoteAnimKey(0);
    setMoreOpen(false);
    setExpertMenuOpen(false);
    if (clearExpertOverrides) {
      setCustomExpertByFinding({});
    }
  };

  const [localFilters, setLocalFilters] = useState<SliceFilters>(() =>
    externalFilters ?? parseSliceFiltersFromHash(routeSearch)
  );
  useEffect(() => {
    if (externalFilters) setLocalFilters(externalFilters);
  }, [externalFilters]);

  const applyFilters = (next: SliceFilters) => {
    setLocalFilters(next);
    onExternalFiltersChange?.(next);
  };

  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      if (filterPopRef.current && !filterPopRef.current.contains(e.target as Node)) setFilterOpen(false);
      if (morePopRef.current && !morePopRef.current.contains(e.target as Node)) setMoreOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setFilterOpen(false);
        setMoreOpen(false);
        setExpertMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, []);

  const apiSlice = useMemo<SliceFilters>(
    () => ({
      window_days: localFilters.window_days ?? null,
      country: localFilters.country ?? null,
      source_domain: localFilters.source_domain ?? null,
      include_vine: localFilters.include_vine,
    }),
    [localFilters]
  );
  const filterSig = JSON.stringify(apiSlice);
  const prevFilterSigRef = useRef<string>(filterSig);

  const [overviewRes, reloadOverview, overviewRefreshing] = useResource(
    () => getOverview({ ...apiSlice, all: true }),
    [refreshVersion, JSON.stringify(apiSlice)],
    `/api/v1/workbench/overview${buildSliceQuery({ ...apiSlice, all: true })}`,
    { keepPreviousData: true }
  );
  const [productsRes, , productsRefreshing] = useResource(
    () => getProducts(apiSlice),
    [refreshVersion, JSON.stringify(apiSlice)],
    `/api/v1/workbench/products${buildSliceQuery(apiSlice)}`,
    { keepPreviousData: true }
  );
  const isSliceRefreshing = overviewRefreshing || productsRefreshing;
  const [actionsRes] = useResource(
    () => getActions(),
    [refreshVersion],
    '/api/v1/workbench/actions'
  );

  const overview = overviewRes.state === 'ready' ? overviewRes.data : null;
  const setupStage = overview?.setup_stage;
  const isFirstUse = setupStage === 'not_started' || setupStage === 'collecting';

  const findings = useMemo<FindingItem[]>(() => {
    if (isFirstUse) return DEMO_PREVIEW_FINDINGS;
    if (!overview?.findings) return [];
    const list = overview.findings.map(findingFromApi);
    if (selectedOwnProductId) {
      const filtered = list.filter((f) => f.productId === selectedOwnProductId);
      if (filtered.length > 0) return filtered;
    }
    return list;
  }, [isFirstUse, overview?.findings, selectedOwnProductId]);

  const ownProduct = useMemo(() => {
    if (productsRes.state !== 'ready') return null;
    const list = productsRes.data.own_products ?? [];
    if (selectedOwnProductId) {
      return list.find((p) => p.product_id === selectedOwnProductId) ?? list[0] ?? null;
    }
    return list[0] ?? null;
  }, [productsRes, selectedOwnProductId]);

  const actions = actionsRes.state === 'ready' ? actionsRes.data.actions ?? [] : [];
  const actionsByTheme = useMemo(() => {
    const map = new Map<string, (typeof actions)[number]>();
    for (const a of actions) {
      if (a.theme_id && !map.has(a.theme_id)) map.set(a.theme_id, a);
    }
    return map;
  }, [actions]);

  const p0Items = useMemo(
    () => findings.filter((f) => f.isSafety || f.priority === 'P0'),
    [findings]
  );
  const p1Items = useMemo(
    () =>
      findings
        .filter((f) => f.layer === 'urgent' && !f.isSafety && f.priority !== 'P0')
        .sort((a, b) => (a.roleOrder[activeRole] ?? 99) - (b.roleOrder[activeRole] ?? 99)),
    [findings, activeRole]
  );
  const oppItems = useMemo(
    () =>
      findings
        .filter((f) => f.layer === 'opportunity')
        .sort((a, b) => (a.roleOrder[activeRole] ?? 99) - (b.roleOrder[activeRole] ?? 99)),
    [findings, activeRole]
  );

  const visibleCoreCount = 7;

  const p0CoreSlice = useMemo(() => p0Items.slice(0, 3), [p0Items]);
  const secondaryCoreItems = useMemo(() => {
    const restCount = Math.max(4, visibleCoreCount - p0CoreSlice.length);
    const oppTarget = Math.min(1, oppItems.length);
    const p1Target = Math.max(1, restCount - oppTarget);
    const p1Slice = p1Items.slice(0, p1Target).map((item) => ({ item, kind: 'p1' as const }));
    const oppSlice = oppItems.slice(0, oppTarget).map((item) => ({ item, kind: 'opp' as const }));
    return [...p1Slice, ...oppSlice];
  }, [p0CoreSlice.length, p1Items, oppItems]);

  const defaultSignalList = useMemo(
    () => [...p0CoreSlice, ...secondaryCoreItems.map((x) => x.item)],
    [p0CoreSlice, secondaryCoreItems]
  );

  const expandedSignalList = useMemo(() => {
    const base =
      railMode === 'risk'
        ? [...p0Items, ...p1Items]
        : railMode === 'opp'
          ? [...oppItems]
          : [...p0Items, ...p1Items, ...oppItems];
    const kw = signalSearch.trim().toLowerCase();
    if (!kw) return base;
    return base.filter((f) => f.title.toLowerCase().includes(kw) || (f.shortName || '').toLowerCase().includes(kw));
  }, [p0Items, p1Items, oppItems, railMode, signalSearch]);

  const ownPublicTotalRaw =
    ownProduct?.public_review_countable_samples ??
    overview?.own_sample_breakdown?.public_review ??
    overview?.own_review_voices_count;
  const ownAllTotalRaw =
    overview?.own_sample_breakdown?.labeled_countable ??
    ownProduct?.countable_samples ??
    overview?.own_countable_voices_count;
  const isZeroHitEmpty =
    overviewRes.state === 'ready' &&
    !isFirstUse &&
    (findings.length === 0 || (ownAllTotalRaw === 0 && ownPublicTotalRaw === 0));

  useEffect(() => {
    if (prevRoleRef.current === activeRole) return;
    prevRoleRef.current = activeRole;
    pendingRoleResetRef.current = true;
    setRailMode('core');
    setShowAllSignalList(false);
    setSignalSearch('');
    setFilterOpen(false);
    resetRightLocalState(true);
    setUpperAnimKey((k) => k + 1);
    setCabinAnimKey((k) => k + 1);
  }, [activeRole]);

  useEffect(() => {
    if (prevFilterSigRef.current === filterSig) return;
    prevFilterSigRef.current = filterSig;
    pendingFilterResetRef.current = true;
    resetRightLocalState(true);
  }, [filterSig]);

  useEffect(() => {
    if (overviewRes.state !== 'ready' || isFirstUse) return;
    if (isZeroHitEmpty) {
      pendingRoleResetRef.current = false;
      pendingFilterResetRef.current = false;
      forceP0FirstRef.current = false;
      if (selectedFindingId !== '') setSelectedFindingId('');
      return;
    }
    const p0FirstTarget = p0Items[0] ?? p1Items[0] ?? oppItems[0] ?? findings[0];
    if (pendingRoleResetRef.current) {
      pendingRoleResetRef.current = false;
      pendingFilterResetRef.current = false;
      forceP0FirstRef.current = false;
      let roleTarget: FindingItem | undefined = p0FirstTarget;
      if (activeRole === '品牌') {
        roleTarget = oppItems[0] ?? p0FirstTarget;
      } else if (activeRole === '客服') {
        roleTarget = p0Items.find((f) => f.title.includes('异味')) ?? p0FirstTarget;
      }
      if (roleTarget) {
        setSelectedFindingId(roleTarget.id);
      }
      return;
    }
    if (pendingFilterResetRef.current) {
      pendingFilterResetRef.current = false;
      if (forceP0FirstRef.current) {
        forceP0FirstRef.current = false;
        if (p0FirstTarget) setSelectedFindingId(p0FirstTarget.id);
        return;
      }
      if (selectedFindingId && findings.some((f) => f.id === selectedFindingId)) {
        return;
      }
      if (p0FirstTarget) setSelectedFindingId(p0FirstTarget.id);
      return;
    }
    if (selectedFindingId && findings.some((f) => f.id === selectedFindingId)) return;
    const fromHash = parseHashSearchParams(routeSearch).get('finding_id');
    if (fromHash && findings.some((f) => f.id === fromHash)) {
      setSelectedFindingId(fromHash);
      return;
    }
    const electrical = p0Items.find(
      (f) => f.title.includes('电气') && !(f.themeId && actionsByTheme.has(f.themeId))
    );
    setSelectedFindingId((electrical ?? p0Items[1] ?? p0Items[0] ?? findings[0]).id);
  }, [
    overviewRes.state,
    isFirstUse,
    isZeroHitEmpty,
    activeRole,
    findings,
    p0Items,
    p1Items,
    oppItems,
    selectedFindingId,
    routeSearch,
    actionsByTheme,
  ]);

  const activeFinding = useMemo<FindingItem | null>(
    () =>
      isZeroHitEmpty
        ? null
        : findings.find((f) => f.id === selectedFindingId) ?? defaultSignalList[0] ?? null,
    [isZeroHitEmpty, findings, selectedFindingId, defaultSignalList]
  );

  const isOpportunity = activeFinding?.layer === 'opportunity';
  const linkedAction = activeFinding
    ? activeFinding.activeAction ?? (activeFinding.themeId ? actionsByTheme.get(activeFinding.themeId) : null) ?? null
    : null;
  const isDispatched = Boolean(
    activeFinding &&
      (activeFinding.handoffState === 'in_progress' ||
        activeFinding.handoffState === 'closed_improved' ||
        linkedAction)
  );
  const podState: 'A' | 'B' | 'C' = isDispatched ? 'B' : isOpportunity ? 'C' : 'A';
  const expertProfile = useMemo(() => {
    if (!activeFinding) return SAGE_EXPERTS[0];
    const override = customExpertByFinding[activeFinding.id];
    return resolveExpertProfile(override || activeFinding.handoffTarget, isOpportunity);
  }, [activeFinding, customExpertByFinding, isOpportunity]);

  const handleSelectSignal = (item: FindingItem, scrollTopTier?: boolean) => {
    if (item.id === activeFinding?.id) {
      if (scrollTopTier) tierARef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      return;
    }
    const nextOpp = item.layer === 'opportunity';
    const nextExpert = resolveExpertProfile(customExpertByFinding[item.id] || item.handoffTarget, nextOpp);
    setSelectedFindingId(item.id);
    setQuoteIdx(0);
    setShowQuoteOriginal(false);
    setQuoteExpanded(false);
    setQuoteAnimKey(0);
    setMoreOpen(false);
    setExpertMenuOpen(false);
    setUpperAnimKey((k) => k + 1);
    if (prevExpertNameRef.current !== nextExpert.name) {
      setCabinAnimKey((k) => k + 1);
    }
    prevExpertNameRef.current = nextExpert.name;
    clearAnnouncements();
    if (scrollTopTier) {
      tierARef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  };

  useEffect(() => {
    prevExpertNameRef.current = expertProfile.name;
  }, [expertProfile.name]);

  const quoteList: OriginalQuote[] = activeFinding?.quotes ?? [];
  const safeQuoteIdx = quoteList.length > 0 ? quoteIdx % quoteList.length : 0;
  const activeQuote = quoteList[safeQuoteIdx] ?? null;
  const quoteDisplayText = activeQuote ? (activeQuote.zh || activeQuote.original).replace(/\s+/g, ' ').trim() : '';
  const quoteEnglishOriginal = activeQuote ? buildFullEnglishOriginal(activeQuote.original, activeQuote.zh) : '';
  const channelSpread = useMemo(() => {
    const sb = (activeFinding?.sourceBreakdown ?? [])
      .filter((s) => s.count > 0)
      .slice()
      .sort((a, b) => b.count - a.count);
    let chTop = '';
    if (sb.length > 0) {
      chTop = sb
        .slice(0, 2)
        .map((s) => `${s.labelCn || localizeDomainCn(s.domain)} ${s.count}`)
        .join(' · ');
    } else {
      const chMap = new Map<string, number>();
      for (const q of quoteList) {
        const ch = localizeDomainCn(q.sourceDomain || 'review');
        chMap.set(ch, (chMap.get(ch) ?? 0) + 1);
      }
      chTop = Array.from(chMap.entries())
        .sort((a, b) => b[1] - a[1])
        .slice(0, 2)
        .map(([k, v]) => `${k} ${v}`)
        .join(' · ');
    }
    const ccMap = new Map<string, number>();
    for (const q of quoteList) {
      if (q.countryCode) ccMap.set(q.countryCode, (ccMap.get(q.countryCode) ?? 0) + 1);
    }
    const ccTop = Array.from(ccMap.entries())
      .sort((a, b) => b[1] - a[1])
      .slice(0, 3)
      .map(([k]) => k)
      .join(' / ');
    const langParts = activeFinding?.langsSummary
      ? activeFinding.langsSummary.split(/\s*\/\s*/).filter(Boolean)
      : [];
    const compactLangs =
      langParts.length > 3
        ? `${langParts.slice(0, 3).join(' / ')} 等 ${langParts.length} 语`
        : langParts.join(' / ');
    const ccSummary = ccTop
      ? `站点 ${ccTop}`
      : localFilters.country
        ? `站点 ${localFilters.country}`
        : compactLangs
          ? `语种 ${compactLangs}`
          : '';
    return {
      chSummary: chTop || (activeFinding?.langsSummary || '公开评论同口径'),
      ccSummary,
    };
  }, [quoteList, activeFinding?.sourceBreakdown, activeFinding?.langsSummary, localFilters.country]);

  useLayoutEffect(() => {
    const el = quoteBodyRef.current;
    if (!el || quoteExpanded) return undefined;
    const measure = () => {
      if (!quoteBodyRef.current) return;
      const overflowing = quoteBodyRef.current.scrollHeight > quoteBodyRef.current.clientHeight + 2;
      setQuoteOverflowing(overflowing);
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [activeFinding?.id, safeQuoteIdx, quoteDisplayText, quoteExpanded]);

  useEffect(() => {
    if (isZeroHitEmpty) return undefined;
    const onKeyNav = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
      const ae = document.activeElement as HTMLElement | null;
      if (
        ae &&
        (ae.tagName === 'INPUT' ||
          ae.tagName === 'TEXTAREA' ||
          ae.tagName === 'SELECT' ||
          ae.isContentEditable ||
          ae.hasAttribute('contenteditable'))
      ) {
        return;
      }
      if (document.querySelector('[role="dialog"]')) return;

      if (e.key === 'ArrowDown' || e.key === 'j' || e.key === 'ArrowUp' || e.key === 'k') {
        const list = showAllSignalList ? expandedSignalList : defaultSignalList;
        if (list.length === 0) return;
        const curIdx = list.findIndex((f) => f.id === activeFinding?.id);
        const isNext = e.key === 'ArrowDown' || e.key === 'j';
        const targetIdx =
          curIdx < 0
            ? 0
            : isNext
              ? Math.min(list.length - 1, curIdx + 1)
              : Math.max(0, curIdx - 1);
        const targetItem = list[targetIdx];
        if (!targetItem) return;
        e.preventDefault();
        handleSelectSignal(targetItem);
        const rowEl = document.querySelector(`[data-testid="signal-row-${targetItem.id}"]`);
        if (rowEl instanceof HTMLElement) {
          rowEl.scrollIntoView({ block: 'nearest' });
        }
        return;
      }

      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        if (quoteList.length <= 1) return;
        const nextIdx =
          e.key === 'ArrowRight'
            ? Math.min(quoteList.length - 1, safeQuoteIdx + 1)
            : Math.max(0, safeQuoteIdx - 1);
        e.preventDefault();
        if (nextIdx !== safeQuoteIdx) {
          setQuoteIdx(nextIdx);
          setShowQuoteOriginal(false);
          setQuoteExpanded(false);
          setQuoteAnimKey((k) => k + 1);
        }
      }
    };
    window.addEventListener('keydown', onKeyNav);
    return () => window.removeEventListener('keydown', onKeyNav);
  }, [
    isZeroHitEmpty,
    showAllSignalList,
    expandedSignalList,
    defaultSignalList,
    activeFinding?.id,
    quoteList.length,
    safeQuoteIdx,
    customExpertByFinding,
  ]);

  const hasActiveSliceFilter = Boolean(
    localFilters.window_days ||
      localFilters.country ||
      localFilters.source_domain ||
      localFilters.include_vine
  );
  const quoteChips = activeFinding ? deriveQuoteChips(activeFinding, quoteDisplayText) : [];

  const productCode = deriveCode(ownProduct?.title, overview?.workspace_name);
  const pulse = overview?.kpi_pulse;
  const ratingVal = ownProduct?.avg_rating ?? pulse?.own_avg_rating ?? null;
  const healthVal = ownProduct?.health_score ?? pulse?.own_health_score ?? null;
  const rankIdx = ownProduct?.health_rank ?? 7;
  const compCount = overview?.competitor_products_count ?? 10;
  const totalProducts = compCount + 1;
  const npsOwn = ownProduct?.nps_estimate ?? pulse?.own_nps_estimate ?? null;
  const npsComp = pulse?.competitor_nps_median ?? null;
  const npsSamples = ownProduct?.rated_samples ?? pulse?.own_rated_samples ?? 0;
  const ownPublicTotal = ownPublicTotalRaw ?? (overviewRes.state === 'ready' ? 0 : 858);
  const ownAllTotal = ownAllTotalRaw ?? (overviewRes.state === 'ready' ? 0 : 1134);

  const roleFocusMeta = ROLE_FOCUS_META[activeRole] ?? ROLE_FOCUS_META['老板'];

  const verdictText = buildRoleVerdict(
    activeRole,
    productCode,
    isZeroHitEmpty ? 0 : p0Items.length,
    healthVal,
    oppItems[0]?.title,
    isZeroHitEmpty
  );

  const activeFilterCount =
    (localFilters.country ? 1 : 0) +
    (localFilters.source_domain ? 1 : 0) +
    (localFilters.include_vine ? 1 : 0);

  const siteOptions = useMemo(() => {
    const base = [{ value: '', label: '全部站点' }];
    for (const c of availableFilters?.countries ?? []) {
      base.push({ value: c, label: c });
    }
    return base;
  }, [availableFilters?.countries]);

  const channelOptions = [
    { value: '', label: '全部渠道' },
    { value: 'review', label: '公开评论' },
    { value: 'social', label: '社区讨论' },
    { value: 'private_all', label: '全部私有渠道' },
    { value: 'service_ticket', label: '客服工单' },
    { value: 'return', label: '退货原因' },
  ];

  const activeFilterTags = useMemo(() => {
    const tags: string[] = [];
    if (localFilters.window_days) tags.push(`近 ${localFilters.window_days} 天`);
    if (localFilters.country) tags.push(`站点 ${localFilters.country}`);
    if (localFilters.source_domain) {
      const ch = channelOptions.find((o) => o.value === localFilters.source_domain);
      tags.push(ch ? ch.label : localizeDomainCn(localFilters.source_domain));
    }
    if (!localFilters.include_vine) tags.push('排除 Vine 评论');
    return tags;
  }, [localFilters]);

  const handleResetFilters = () => {
    const resetNext: SliceFilters = {
      window_days: null,
      country: null,
      source_domain: null,
      include_vine: false,
    };
    forceP0FirstRef.current = true;
    pendingFilterResetRef.current = true;
    setRailMode('core');
    setShowAllSignalList(false);
    setSignalSearch('');
    setFilterOpen(false);
    resetRightLocalState(true);
    applyFilters(resetNext);
    if (routeSearch) {
      window.history.replaceState(null, '', '#/workbench');
    }
  };

  const deltaVsComp = activeFinding?.deltaVsCompPp ?? null;
  const deltaIsGood = isOpportunity
    ? deltaVsComp !== null && deltaVsComp >= 0
    : deltaVsComp !== null && deltaVsComp <= 0;
  const rootCauses = activeFinding ? buildRootCauseBreakdown(activeFinding) : [];
  const deliverableCards = activeFinding
    ? buildCommercialDeliverables(
        activeFinding,
        Boolean(isOpportunity),
        activeFinding.totalQuotesCount || quoteList.length
      )
    : [];
  const starThreshold = computeStarThreshold(ratingVal, npsSamples || ownPublicTotal);

  const privSummary = (actionsRes.state === 'ready'
    ? actionsRes.data.attribution?.private_channel_summary ?? null
    : null) as { negative_count?: number; negative_rate_pct?: number; labeled_count?: number; total_records?: number } | null;
  const privNeg = privSummary?.negative_count ?? 62;
  const privNegPct = privSummary?.negative_rate_pct ?? 67.4;
  const activeClosureCount = actions.filter((a) => !['improved', 'closed'].includes(a.status)).length || (actions.length > 0 ? actions.length : 1);
  const firstActiveAction = actions[0] ?? null;
  const executiveSummaryText = activeFinding
    ? buildConciseExecutiveSummary(
        activeFinding,
        productCode,
        podState,
        activeFinding.totalQuotesCount || quoteList.length
      )
    : '';

  if (overviewRes.state === 'failed') {
    return (
      <div className="os-overview-shell os-overview-shell--error">
        <FailureState kind={overviewRes.kind} what="客户声音总览" onRetry={reloadOverview} />
      </div>
    );
  }

  if (isFirstUse && overviewRes.state === 'ready') {
    return (
      <div className="os-overview-shell">
        <StateView
          kind={setupStage === 'collecting' ? 'computing' : 'not_connected'}
          tag={setupStage === 'collecting' ? '收集中' : '未接入'}
          title={setupStage === 'collecting' ? '正在收集多渠道客户声音' : '贴入商品链接开启监测'}
          message="接入本品与竞品后，这里会自动呈现双层决策工作台与战略全景带。"
          actionLabel={setupStage === 'collecting' ? '查看建档进度' : '新增监测商品'}
          onAction={() => onNavigate('/onboarding')}
        />
      </div>
    );
  }

  const hasHealthVal = healthVal !== null && Number.isFinite(healthVal);
  const healthPct = hasHealthVal ? Math.max(0, Math.min(100, healthVal)) : 0;
  const penaltyPct = hasHealthVal && !isZeroHitEmpty && p0Items.length > 0 ? Math.min(100 - healthPct, 12) : 0;
  const coreCount = isZeroHitEmpty ? 0 : defaultSignalList.length;
  const riskCount = isZeroHitEmpty ? 0 : p0Items.length + p1Items.length;
  const oppCount = isZeroHitEmpty ? 0 : oppItems.length;
  const allCount = isZeroHitEmpty ? 0 : findings.length;
  const pubBarPct = ownAllTotal > 0 ? Math.round((ownPublicTotal / ownAllTotal) * 100) : 0;
  const privBarPct = ownAllTotal > 0 ? Math.max(0, 100 - pubBarPct) : 0;

  const renderSignalButton = (item: FindingItem, kind: 'p0' | 'p1' | 'opp') => {
    const isSelected = activeFinding?.id === item.id;
    const dispatched = Boolean(
      item.handoffState === 'in_progress' ||
        item.handoffState === 'closed_improved' ||
        (item.themeId && actionsByTheme.has(item.themeId))
    );
    const rate = item.ownPublicRatePct ?? item.metric.ratePct ?? 0;
    const delta = item.deltaVsCompPp;
    const isOpp = kind === 'opp';
    const goodDelta = isOpp ? (delta ?? 0) >= 0 : (delta ?? 1) <= 0;
    const volBarPct = Math.max(8, Math.min(100, Math.round((rate / 24) * 100)));
    return (
      <button
        key={item.id}
        type="button"
        data-beam-source={isSelected ? 'active' : undefined}
        data-testid={`signal-row-${item.id}`}
        className={`os-signal-row ${isOpp ? 'is-opportunity' : ''} ${isSelected ? 'is-selected' : ''}`}
        onClick={() => handleSelectSignal(item)}
      >
        <span className="os-signal-row-main">
          <span className="os-signal-row-title-line">
            <i
              className={`os-micro-dot ${kind === 'p0' ? 'is-alert' : kind === 'opp' ? 'is-online' : 'is-muted'}`}
              aria-hidden="true"
            />
            <span className={`os-signal-title ${isOpp ? 'is-verified' : ''}`}>{item.title}</span>
            {dispatched && <span className="os-signal-mini-tag">已交接</span>}
          </span>
          <span className="os-signal-row-meta">
            <span className={isOpp ? 'is-verified' : undefined}>{rate.toFixed(1)}%</span>
            {delta !== null && delta !== undefined && (
              <span className={goodDelta ? 'is-verified' : 'is-risk'}>
                {isOpp ? `(${fmtPpDelta(delta)})` : fmtPpDelta(delta)}
              </span>
            )}
            <span className="os-signal-vol-track" aria-hidden="true">
              <span
                className={`os-signal-vol-fill ${kind === 'p0' && !goodDelta ? 'is-risk' : isOpp ? 'is-verified' : ''}`}
                style={{ width: `${volBarPct}%` }}
              />
            </span>
          </span>
        </span>
        {!isSelected && <span className="os-signal-chevron" aria-hidden="true">›</span>}
      </button>
    );
  };

  return (
    <div className="os-overview-shell" data-testid="overview-decision-os">
      {isSliceRefreshing && <div className="os-refresh-bar" data-testid="slice-refresh-bar" aria-hidden="true" />}
      {/* L1 Executive Verdict Spine — Global Macro Strip -> Focused Single-Point */}
      <section className="os-verdict-spine" aria-label="态势诊断头">
        <div className="os-verdict-top-row">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', minWidth: 0 }}>
            <h1 className="os-verdict-title" data-testid="overview-verdict-title">
              {verdictText}
            </h1>
            {roleFocusMeta.badge && (
              <span className="os-role-focus-tag" data-testid="overview-role-focus-tag">
                {roleFocusMeta.badge}
              </span>
            )}
          </div>
          <div className="os-verdict-controls">
            <SageSelect
              variant="ghost"
              className="os-quiet-select"
              ariaLabel="筛选时间范围"
              dataTestId="overview-window-select"
              value={localFilters.window_days ? String(localFilters.window_days) : ''}
              options={TIME_OPTIONS}
              onChange={(v) => applyFilters({ ...localFilters, window_days: v ? Number(v) : null })}
            />
            <div className="os-pop-anchor" ref={filterPopRef}>
              <button
                type="button"
                className="os-quiet-filter-btn"
                data-testid="overview-filter-btn"
                aria-expanded={filterOpen}
                onClick={() => setFilterOpen((v) => !v)}
              >
                <span>筛选{activeFilterCount > 0 ? ` · ${activeFilterCount}` : ''}</span>
              </button>
              {filterOpen && (
                <div className="os-filter-popover" role="region" aria-label="更多筛选条件">
                  <div className="os-filter-pop-field">
                    <span className="os-filter-pop-label">站点</span>
                    <SageSelect
                      ariaLabel="选择站点"
                      value={localFilters.country ?? ''}
                      options={siteOptions}
                      onChange={(v) => applyFilters({ ...localFilters, country: v || null })}
                    />
                  </div>
                  <div className="os-filter-pop-field">
                    <span className="os-filter-pop-label">渠道</span>
                    <SageSelect
                      ariaLabel="选择渠道"
                      value={localFilters.source_domain ?? ''}
                      options={channelOptions}
                      onChange={(v) => applyFilters({ ...localFilters, source_domain: v || null })}
                    />
                  </div>
                  <div className="os-filter-pop-row">
                    <SageCheckbox
                      checked={!localFilters.include_vine}
                      onChange={(checked) => applyFilters({ ...localFilters, include_vine: !checked })}
                      label={`排除 Vine 评论${vineExcludedCount > 0 ? `（已排除 ${vineExcludedCount}）` : ''}`}
                    />
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>

        <div className="os-telemetry-bar" data-testid="overview-telemetry-bar">
          <div className="os-telemetry-strip" data-testid="overview-telemetry-strip">
            <span className="os-telemetry-item is-strong">
              {ratingVal !== null ? `${ratingVal.toFixed(2)}★` : '星级 —'}
            </span>
            {starThreshold && !isZeroHitEmpty && (
              <span
                className="os-star-target-pill"
                data-testid="l1-star-threshold"
                title={`约化解 ${starThreshold.estFixes} 条 1★ 差评可跨过 ${starThreshold.target.toFixed(1)}★ 流量门槛`}
              >
                {starThreshold.label}
                <MetricHint id="star_threshold" />
              </span>
            )}
            <span className="os-telemetry-sep">·</span>
            <span className="os-telemetry-item os-telemetry-health">
              <span>
                健康分 {healthVal !== null ? healthVal.toFixed(1) : '—'}
                <MetricHint id="health_score" />
              </span>
              <span
                className="os-dna-track"
                aria-label={hasHealthVal ? `健康分 ${healthPct.toFixed(1)}/100` : '健康分暂无数据'}
              >
                <span className="os-dna-main" style={{ width: `${healthPct}%` }} />
                {penaltyPct > 0 && (
                  <span className="os-dna-risk" style={{ left: `${healthPct}%`, width: `${penaltyPct}%` }} />
                )}
              </span>
            </span>
            <span className="os-telemetry-sep">·</span>
            <button
              type="button"
              className={`os-l1-pill ${roleFocusMeta.focusTelemetry === 'rank' ? 'is-role-focus' : ''}`}
              data-testid="l1-pill-rank"
              onClick={() => onNavigate(buildRouteWithContext('/products', localFilters))}
            >
              {isZeroHitEmpty || ownProduct?.health_rank == null
                ? '排名 — ›'
                : `排名 ${rankIdx}/${totalProducts} ›`}
            </button>
            <span className="os-telemetry-sep">·</span>
            <span
              className={`os-telemetry-item ${roleFocusMeta.focusTelemetry === 'nps' ? 'is-role-focus' : ''}`}
              data-testid="l1-telemetry-nps"
              title={npsSamples > 0 ? `基于 ${npsSamples} 条含星评论估算` : undefined}
            >
              NPS {fmtNps(npsOwn)} (竞品 {fmtNps(npsComp)})
              <MetricHint id="nps_estimate" />
            </span>
            <span className="os-telemetry-sep">·</span>
            <span className="os-telemetry-item">
              公开 {ownPublicTotal.toLocaleString('en-US')} / 全渠道 {ownAllTotal.toLocaleString('en-US')}
              <MetricHint id="public_vs_all" />
            </span>
            <span className="os-telemetry-sep">·</span>
            <span className="os-telemetry-item" style={{ display: 'inline-flex', alignItems: 'center' }}>
              <button
                type="button"
                className={`os-l1-pill is-risk ${roleFocusMeta.focusTelemetry === 'private' ? 'is-role-focus-risk' : ''}`}
                data-testid="l1-pill-private"
                title={hasActiveSliceFilter ? '私有负面工单统计为全周期口径，不受上方时间/站点筛选影响' : undefined}
                onClick={() => onNavigate(buildRouteWithContext('/actions', localFilters))}
              >
                私有负面 {privNeg} 条 · {privNegPct.toFixed(1)}%{hasActiveSliceFilter ? ' · 全周期' : ''} ›
              </button>
              <MetricHint id="private_negative" align="right" />
            </span>
            <button
              type="button"
              className="os-l1-pill is-verified"
              data-testid="l1-pill-closure"
              onClick={() =>
                onNavigate(
                  buildRouteWithContext(
                    '/actions',
                    localFilters,
                    firstActiveAction?.action_id ? { action_id: firstActiveAction.action_id } : undefined
                  )
                )
              }
            >
              闭环进行中 {activeClosureCount} 项 ›
            </button>
          </div>
        </div>
      </section>

      {isZeroHitEmpty ? (
        <EmptyFilterCard
          embossed
          subject="客户声音"
          detail="该范围内没有命中的原话或议题，可调整条件或一键恢复全量视图。"
          filters={localFilters}
          onReset={handleResetFilters}
          testId="overview-empty-state"
          resetTestId="overview-empty-reset-btn"
        />
      ) : (
      /* TIER A: Single Focused 2-Column Decision Workbench (28% + 36px beam + 72%) */
      <div className="os-tier-a" ref={tierARef} data-testid="overview-tier-a">
        <OpticalBeamConnectors
          containerRef={tierARef}
          pulseKey={activeFinding?.id ?? 'none'}
        />

        {/* Left 28%: Smart Triage Signal Rail + Multi-Source Bar + Pinned Footer */}
        <aside className="os-col-signals" aria-label="态势信号流" data-testid="overview-signal-col">
          <SageSegmentedControl
            className="os-rail-mode-seg"
            ariaLabel="信号分流视图"
            dataTestId="rail-mode-segmented"
            value={showAllSignalList ? railMode : 'core'}
            options={[
              { value: 'core', label: `核心 ${coreCount}` },
              { value: 'risk', label: `风险 ${riskCount}` },
              { value: 'opp', label: `机会 ${oppCount}` },
              { value: 'all', label: `全部 ${allCount}` },
            ]}
            onChange={(next) => {
              setRailMode(next);
              if (next === 'core') {
                setShowAllSignalList(false);
                setSignalSearch('');
              } else {
                setShowAllSignalList(true);
              }
            }}
          />

          {showAllSignalList && (
            <div className="os-signal-search-bar">
              <input
                type="text"
                className="os-signal-search-input"
                aria-label="过滤全部信号"
                value={signalSearch}
                onChange={(e) => setSignalSearch(e.target.value)}
                placeholder={`筛选 ${expandedSignalList.length} 项信号…`}
              />
              <button
                type="button"
                className="os-signal-collapse-btn"
                data-testid="signal-collapse-top-btn"
                onClick={() => {
                  setRailMode('core');
                  setShowAllSignalList(false);
                  setSignalSearch('');
                }}
              >
                收起 (返回核心 {coreCount} 项)
              </button>
            </div>
          )}

          <div className="os-signal-scroll-shell">
            <div
              ref={listZoneRef}
              className={`os-signal-list-zone ${showAllSignalList ? 'is-expanded-mobile' : ''}`}
              data-testid="signal-scroll-container"
            >
              {showAllSignalList ? (
                expandedSignalList.length > 0 ? (
                  expandedSignalList.map((item) =>
                    renderSignalButton(
                      item,
                      item.isSafety || item.priority === 'P0'
                        ? 'p0'
                        : item.layer === 'opportunity'
                          ? 'opp'
                          : 'p1'
                    )
                  )
                ) : (
                  <div className="os-signal-empty-panel" data-testid="signal-list-empty">
                    <span className="os-signal-empty-dot" aria-hidden="true">○</span>
                    <div className="os-signal-empty-title">当前筛选无匹配议题</div>
                    <div className="os-signal-empty-sub">放宽时间、站点或渠道后恢复列表</div>
                  </div>
                )
              ) : isZeroHitEmpty ? (
                <div className="os-signal-empty-panel" data-testid="signal-list-empty">
                  <span className="os-signal-empty-dot" aria-hidden="true">○</span>
                  <div className="os-signal-empty-title">当前筛选无匹配议题</div>
                  <div className="os-signal-empty-sub">放宽时间、站点或渠道后恢复列表</div>
                </div>
              ) : (
                <>
                  <div className="os-signal-group">
                    <div className="os-signal-eyebrow">P0 安全红线 · {p0Items.length}</div>
                    <div className="os-signal-list">
                      {p0CoreSlice.map((item) => renderSignalButton(item, 'p0'))}
                    </div>
                  </div>
                  <div className="os-signal-group os-signal-group--secondary">
                    <div className="os-signal-eyebrow">
                      P1 短板与正向杠杆 · {secondaryCoreItems.length}
                    </div>
                    <div className="os-signal-list">
                      {secondaryCoreItems.map(({ item, kind }) => renderSignalButton(item, kind))}
                    </div>
                  </div>
                </>
              )}
            </div>
            {showAllSignalList && (
              <div className="os-scroll-fade-mask" data-testid="signal-scroll-fade" aria-hidden="true" />
            )}
          </div>

          {!showAllSignalList && (
            <div className="os-rail-source-mix" aria-label="本品多源声音构成">
              <div className="os-rail-source-head">
                <span>公开 {ownPublicTotal.toLocaleString('en-US')}</span>
                <span>私域/社媒 {Math.max(0, ownAllTotal - ownPublicTotal).toLocaleString('en-US')}</span>
              </div>
              <div className="os-rail-source-bar" aria-hidden="true">
                {pubBarPct > 0 && (
                  <span
                    className="os-rail-source-seg is-pub"
                    style={{ width: `${pubBarPct}%` }}
                  />
                )}
                {privBarPct > 0 && (
                  <span
                    className="os-rail-source-seg is-priv"
                    style={{ width: `${privBarPct}%` }}
                  />
                )}
              </div>
            </div>
          )}

          <div
            className="os-signal-footer"
            data-testid="overview-signal-footer"
            style={{ rowGap: 2, paddingTop: 6 }}
          >
            <span
              className="os-signal-timestamp"
              title={overview?.data_freshness?.is_stale ? '部分渠道数据滞后，请点击顶栏「数据源」查看并更新' : undefined}
            >
              {overview?.data_freshness?.is_stale && <i className="os-micro-dot is-alert" aria-hidden="true" />}
              数据更新至 {fmtShortTime(overview?.data_freshness?.updated_at)}
              {overview?.data_freshness?.is_stale ? ' · 部分渠道滞后' : ''}
            </span>
            <button
              type="button"
              className="os-signal-all-link"
              data-testid="signal-toggle-all-btn"
              disabled={allCount === 0}
              onClick={() => {
                setShowAllSignalList((v) => {
                  const next = !v;
                  setRailMode(next ? 'all' : 'core');
                  if (!next) setSignalSearch('');
                  return next;
                });
              }}
            >
              {showAllSignalList ? `收起 (返回核心 ${coreCount} 项)` : `全部 ${allCount} 项 ›`}
            </button>
            <span
              className="os-kbd-hint"
              data-testid="overview-kbd-hint"
              style={{ flexBasis: '100%' }}
            >
              ↑↓ 切议题 · ←→ 翻原话
            </span>
          </div>
        </aside>

        {/* Right 72%: Integrated 2-Layer Embossed Decision Cabin */}
        <section className="os-cabin-wrap" aria-label="一体化双层决策舱">
          <div className="os-dossier-perspective">
            <article
              key={cabinAnimKey}
              className={`os-cabin-card ${cabinAnimKey > 0 ? 'is-flip-in' : ''}`}
              data-beam-cabin="decision"
              data-pod-state={podState}
              data-testid="overview-decision-cabin"
            >
              {activeFinding ? (
                <>
                  {/* UPPER LAYER (Pure White #FFFFFF) */}
                  <div
                    key={`upper-${upperAnimKey}`}
                    className={`os-cabin-upper ${upperAnimKey > 0 && cabinAnimKey === 0 ? 'is-soft-swap' : upperAnimKey > 0 ? 'is-soft-swap' : ''}`}
                    data-testid="overview-dossier-card"
                  >
                    {/* BAND 1 (100% Full-Width): Verdict Eyebrow + Title + 4-Column Impact Strip */}
                    <div className="os-band1-head" data-testid="overview-band1-head">
                    <div className="os-cabin-top-row">
                      <span className="os-cabin-eyebrow" data-testid="dossier-eyebrow">
                        {activeFinding.isSafety
                          ? 'P0 安全红线'
                          : isOpportunity
                            ? '正向增长杠杆'
                            : 'P1 重点短板'}{' '}
                        · 公开同口径 {activeFinding.ownPublicNumerator ?? activeFinding.metric.numerator}/
                        {activeFinding.ownPublicDenominator ?? ownPublicTotal} · 全渠道{' '}
                        {(activeFinding.metric.ratePct ?? 0).toFixed(2)}%
                      </span>
                      <div className="os-dossier-icons">
                        <SageIconButton
                          ariaLabel="打开核验抽屉"
                          title="打开核验抽屉"
                          icon="expand"
                          onClick={() => onSelectFinding(activeFinding, 'summary')}
                        />
                        <div className="os-pop-anchor" ref={morePopRef}>
                          <SageIconButton
                            ariaLabel="更多操作"
                            title="更多操作"
                            icon="more"
                            onClick={() => setMoreOpen((v) => !v)}
                          />
                          {moreOpen && (
                            <div className="os-more-popover" role="menu">
                              <button
                                type="button"
                                role="menuitem"
                                onClick={() => {
                                  setMoreOpen(false);
                                  onNavigate(`/workbench/new?theme_id=${encodeURIComponent(activeFinding.themeId ?? '')}`);
                                }}
                              >
                                在查数台检索全部原话
                              </button>
                              <button
                                type="button"
                                role="menuitem"
                                onClick={() => {
                                  setMoreOpen(false);
                                  onNavigate(`/products/${encodeURIComponent(activeFinding.productId ?? '')}`);
                                }}
                              >
                                前往单品诊断详情
                              </button>
                              <button
                                type="button"
                                role="menuitem"
                                onClick={() => {
                                  setMoreOpen(false);
                                  void navigator.clipboard?.writeText(`${activeFinding.title} · 公开 ${activeFinding.ownPublicRatePct?.toFixed(1) ?? 0}%`);
                                  onToast('已复制议题口径摘要。');
                                }}
                              >
                                复制议题口径摘要
                              </button>
                            </div>
                          )}
                        </div>
                        <SageIconButton
                          ariaLabel="回到首项"
                          title="回到首项"
                          icon="close"
                          onClick={() => {
                            if (p0Items[0]) handleSelectSignal(p0Items[0]);
                          }}
                        />
                      </div>
                    </div>

                    <div className="os-cabin-title-row">
                      <h2 className="os-dossier-title" data-testid="dossier-title">
                        {activeFinding.title}
                      </h2>
                      {deltaVsComp !== null && deltaVsComp !== undefined && (
                        <span
                          className={`os-dossier-delta ${deltaIsGood ? 'is-verified' : 'is-risk'}`}
                          data-testid="dossier-delta"
                        >
                          {fmtPpDelta(deltaVsComp)}{' '}
                          {isOpportunity
                            ? '领先竞品中位'
                            : deltaVsComp <= 0
                              ? '低于竞品中位'
                              : '高于竞品中位'}
                        </span>
                      )}
                    </div>

                    {/* Tier 2: 4-Column Quantitative Impact & Channel Spread Strip */}
                    <div className="os-impact-strip" data-testid="dossier-impact-strip" role="region" aria-label="定量影响与渠道波及">
                      <div className="os-impact-cell">
                        <span className="os-impact-label">
                          本品提及占比
                          <MetricHint id="public_issue_rate" />
                        </span>
                        <div className="os-impact-val-row">
                          <span className={`os-impact-val ${activeFinding.isSafety && !deltaIsGood ? 'is-risk' : isOpportunity ? 'is-verified' : ''}`}>
                            {(activeFinding.ownPublicRatePct ?? activeFinding.metric.ratePct ?? 0).toFixed(1)}%
                          </span>
                          <span className="os-impact-sub">
                            公开 {activeFinding.ownPublicNumerator ?? activeFinding.metric.numerator}/{activeFinding.ownPublicDenominator ?? ownPublicTotal}
                          </span>
                        </div>
                      </div>
                      <div className="os-impact-cell">
                        <span className="os-impact-label">
                          10 竞品基线
                          <MetricHint id="comp_median" />
                        </span>
                        <div className="os-impact-val-row">
                          <span className="os-impact-val">
                            {activeFinding.competitorMedianRatePct !== null && activeFinding.competitorMedianRatePct !== undefined
                              ? `${activeFinding.competitorMedianRatePct.toFixed(1)}%`
                              : '—'}
                          </span>
                          {deltaVsComp !== null && deltaVsComp !== undefined && (
                            <span className={`os-impact-delta ${deltaIsGood ? 'is-verified' : 'is-risk'}`}>
                              {fmtPpDelta(deltaVsComp)}
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="os-impact-cell">
                        <span className="os-impact-label">全渠道波及</span>
                        <div className="os-impact-val-row">
                          <span className="os-impact-val">
                            {activeFinding.totalQuotesCount || quoteList.length} 条
                          </span>
                          <span className="os-impact-sub">
                            占全渠道 {(activeFinding.metric.ratePct ?? 0).toFixed(2)}%
                          </span>
                        </div>
                      </div>
                      <div className="os-impact-cell">
                        <span className="os-impact-label">来源渠道与站点</span>
                        <div className="os-impact-val-col">
                          <span className="os-impact-meta-main">{channelSpread.chSummary}</span>
                          {channelSpread.ccSummary && (
                            <span className="os-impact-sub">{channelSpread.ccSummary}</span>
                          )}
                        </div>
                      </div>
                    </div>
                    </div>

                    {/* BAND 2 (100% Full-Width): Equal-Height 50/50 Dual Data Cards */}
                    {(() => {
                      const pulseMeta = derivePulseSeries(activeFinding);
                      return (
                        <div className="os-band2-charts" data-testid="overview-band2-charts">
                          <div className="os-proof-card os-proof-card--pulse" data-testid="band2-pulse-card">
                            <div className="os-proof-head">
                              <span className="os-proof-label">
                                12 周提及脉冲
                                <MetricHint id="pulse_12w" />
                              </span>
                              <span className="os-pulse-peak-badge" data-testid="pulse-peak-pill">
                                {pulseMeta.peakLabel}
                              </span>
                            </div>
                            {renderPulseSparkline(activeFinding, pulseMeta)}
                          </div>
                          <div
                            className={`os-proof-card os-proof-card--roots ${roleFocusMeta.focusTelemetry === 'roots' ? 'is-role-focus' : ''}`}
                            data-testid="band2-roots-card"
                          >
                            <div className="os-proof-head">
                              <span className="os-proof-label">
                                根因拆解占比
                                <MetricHint id="root_cause_split" align="right" />
                              </span>
                              <span className="os-proof-sub">Top {rootCauses.length} 归因</span>
                            </div>
                            <div className="os-root-dna-bar" aria-hidden="true">
                              {rootCauses.map((rc, i) => (
                                <span
                                  key={`${activeFinding.id}-${rc.label}`}
                                  className={`os-root-dna-seg is-seg-${i}`}
                                  style={{
                                    width: `${Math.max(4, rc.pct)}%`,
                                    animationDelay: `${i * 45}ms`,
                                  }}
                                />
                              ))}
                            </div>
                            <div className="os-root-list os-root-list--compact">
                              {rootCauses.map((rc, i) => (
                                <div key={rc.label} className="os-root-row">
                                  <span className="os-root-name">
                                    <i className={`os-root-dot is-seg-${i}`} aria-hidden="true" />
                                    {rc.label}
                                  </span>
                                  <span className="os-root-pct">{rc.pct}%</span>
                                </div>
                              ))}
                            </div>
                          </div>
                        </div>
                      );
                    })()}

                    {/* BAND 3 (100% Full-Width): Full-Width Voice Evidence Well + Inline Numeric Pager */}
                    <div
                      key={`quote-${activeFinding.id}-${safeQuoteIdx}-${quoteAnimKey}`}
                      className={`os-quote-well os-quote-well--full ${quoteAnimKey > 0 ? 'is-quote-swap' : ''}`}
                      data-testid="dossier-quote-well"
                    >
                      {activeQuote ? (
                        <>
                          <div className="os-quote-texts" data-testid="dossier-quote-texts">
                            <p
                              ref={quoteBodyRef}
                              className={`os-quote-body ${quoteExpanded ? 'is-expanded' : 'is-clamped'}`}
                              data-testid="dossier-quote-zh"
                            >
                              “{renderHighlightedQuote(quoteDisplayText, Boolean(isOpportunity))}”
                            </p>
                            {(quoteOverflowing || quoteExpanded) && (
                              <button
                                type="button"
                                className="os-quote-expand-btn"
                                data-testid="dossier-quote-expand"
                                aria-expanded={quoteExpanded}
                                onClick={() => setQuoteExpanded((v) => !v)}
                              >
                                {quoteExpanded ? '收起' : '展开全文'}
                              </button>
                            )}
                            {showQuoteOriginal && quoteEnglishOriginal && (
                              <p className="os-quote-en" data-testid="dossier-quote-en">
                                {quoteEnglishOriginal}
                              </p>
                            )}
                          </div>
                          <div className="os-quote-footer os-quote-footer--inline" data-testid="dossier-quote-footer">
                            <div className="os-quote-meta-inline">
                              <span className="os-quote-channel-badge">
                                {`${activeQuote.platform || localizeDomainCn(activeQuote.sourceDomain || 'review')}${
                                  activeQuote.countryCode ? ` ${activeQuote.countryCode}` : ''
                                }`}
                              </span>
                              {activeQuote.rating !== null && (
                                <span
                                  className={`os-quote-star-badge ${
                                    activeQuote.rating <= 2
                                      ? 'is-risk'
                                      : activeQuote.rating >= 4
                                        ? 'is-verified'
                                        : ''
                                  }`}
                                >
                                  {activeQuote.rating}★
                                </span>
                              )}
                              <span className="os-quote-source">
                                {`第 ${safeQuoteIdx + 1}/${quoteList.length} 条原话`}
                              </span>
                              {quoteEnglishOriginal && (
                                <button
                                  type="button"
                                  className={`os-quote-orig-btn ${showQuoteOriginal ? 'is-open' : ''}`}
                                  data-testid="dossier-quote-orig-toggle"
                                  aria-expanded={showQuoteOriginal}
                                  onClick={() => setShowQuoteOriginal((v) => !v)}
                                >
                                  {showQuoteOriginal ? '收起原文' : '原文'}
                                </button>
                              )}
                              <div className="os-quote-chips">
                                {quoteChips.map((ch) => (
                                  <span key={ch} className="os-kw-chip">{ch}</span>
                                ))}
                              </div>
                            </div>
                            {quoteList.length > 1 && (
                              <div className="os-quote-pager" role="navigation" aria-label="原话翻页">
                                <button
                                  type="button"
                                  className="os-pager-btn"
                                  aria-label="上一条原话"
                                  data-testid="dossier-quote-prev"
                                  onClick={() => {
                                    setQuoteIdx((i) => (i - 1 + quoteList.length) % quoteList.length);
                                    setShowQuoteOriginal(false);
                                    setQuoteExpanded(false);
                                    setQuoteAnimKey((k) => k + 1);
                                  }}
                                >
                                  ‹
                                </button>
                                {buildQuotePageTokens(quoteList.length, safeQuoteIdx).map((tok, ti) =>
                                  tok === 'ellipsis' ? (
                                    <span key={`el-${ti}`} className="os-page-ellipsis" aria-hidden="true">…</span>
                                  ) : (
                                    <button
                                      key={`pg-${tok}`}
                                      type="button"
                                      className={`os-page-num-btn ${tok === safeQuoteIdx ? 'is-active' : ''}`}
                                      data-testid={`dossier-quote-page-${tok + 1}`}
                                      aria-label={`第 ${tok + 1} 条原话`}
                                      aria-current={tok === safeQuoteIdx ? 'true' : undefined}
                                      onClick={() => {
                                        if (tok === safeQuoteIdx) return;
                                        setQuoteIdx(tok);
                                        setShowQuoteOriginal(false);
                                        setQuoteExpanded(false);
                                        setQuoteAnimKey((k) => k + 1);
                                      }}
                                    >
                                      {tok + 1}
                                    </button>
                                  )
                                )}
                                <button
                                  type="button"
                                  className="os-pager-btn"
                                  aria-label="下一条原话"
                                  data-testid="dossier-quote-next"
                                  onClick={() => {
                                    setQuoteIdx((i) => (i + 1) % quoteList.length);
                                    setShowQuoteOriginal(false);
                                    setQuoteExpanded(false);
                                    setQuoteAnimKey((k) => k + 1);
                                  }}
                                >
                                  ›
                                </button>
                              </div>
                            )}
                          </div>
                        </>
                      ) : (
                        <div className="os-quote-empty" data-testid="dossier-quote-empty">
                          <span>该议题暂无可展示原话</span>
                          <button
                            type="button"
                            className="os-quote-expand-btn"
                            onClick={() =>
                              onNavigate(
                                `/workbench/new?theme_id=${encodeURIComponent(activeFinding.themeId ?? '')}`
                              )
                            }
                          >
                            去查数检索 →
                          </button>
                        </div>
                      )}
                    </div>
                  </div>

                  {/* LOWER LAYER (Ice-Porcelain #F6F8FB Expert Execution Cabin) */}
                  <div className="os-cabin-lower" data-testid="overview-expert-pod" data-pod-state={podState}>
                    {/* Row 1: Two-line left expert stack + concise right pill */}
                    <div className="os-lower-head">
                      <div className="os-lower-expert">
                        <div className={`os-expert-avatar-ring is-sm ${podState === 'B' ? 'is-active-breathe' : ''}`}>
                          <img
                            src={expertProfile.avatar}
                            alt={expertProfile.name}
                            className="os-expert-avatar"
                            data-testid="expert-avatar-img"
                          />
                        </div>
                        <div className="os-expert-stack">
                          <span className="os-expert-name os-expert-name--nowrap" data-testid="expert-name-label">
                            <span>{expertProfile.name}</span>
                            <span className="os-expert-title-sep" aria-hidden="true">·</span>
                            <span className="os-expert-title-inline">{expertProfile.title}</span>
                          </span>
                          <div className="os-expert-subline">
                            <span className="os-expert-status-inline">
                              {podState === 'B' ? (
                                <>
                                  <i className="os-micro-dot is-online" aria-hidden="true" />
                                  <span>已接手 · {fmtShortTime(linkedAction?.created_at)}</span>
                                </>
                              ) : podState === 'C' ? (
                                <>
                                  <i className="os-hollow-dot" aria-hidden="true" />
                                  <span>机会放大 · 待命</span>
                                </>
                              ) : (
                                <>
                                  <i className="os-hollow-dot" aria-hidden="true" />
                                  <span>推荐匹配 · 待命</span>
                                </>
                              )}
                            </span>
                            {podState !== 'B' && (
                              <div className="os-pop-anchor">
                                <button
                                  type="button"
                                  className="os-expert-switch-btn"
                                  data-testid="expert-switch-btn"
                                  onClick={() => setExpertMenuOpen((v) => !v)}
                                >
                                  更换 ▾
                                </button>
                                {expertMenuOpen && (
                                  <div className="os-more-popover is-expert-menu" role="menu">
                                    {SAGE_EXPERTS.map((ep) => {
                                      const isSelected = ep.key === expertProfile.key;
                                      return (
                                        <button
                                          key={ep.key}
                                          type="button"
                                          role="menuitem"
                                          className={`os-expert-menu-item ${isSelected ? 'is-selected' : ''}`}
                                          onClick={() => {
                                            setCustomExpertByFinding((prev) => ({
                                              ...prev,
                                              [activeFinding.id]: ep.displayName,
                                            }));
                                            setExpertMenuOpen(false);
                                            setCabinAnimKey((k) => k + 1);
                                          }}
                                        >
                                          <img
                                            src={ep.avatar}
                                            alt=""
                                            aria-hidden="true"
                                            className="os-expert-menu-avatar"
                                          />
                                          <span className="os-expert-menu-text">
                                            <span className="os-expert-menu-name">{ep.name}</span>
                                            <span className="os-expert-menu-title">{ep.title}</span>
                                          </span>
                                          {isSelected && (
                                            <span className="os-expert-menu-check" aria-hidden="true">
                                              ✓
                                            </span>
                                          )}
                                        </button>
                                      );
                                    })}
                                  </div>
                                )}
                              </div>
                            )}
                          </div>
                        </div>
                      </div>

                      <div className="os-ready-pill is-compact" data-testid="expert-ready-pill">
                        <span aria-hidden="true">✓</span>
                        <span>
                          {podState === 'C'
                            ? `已备妥 ${activeFinding.totalQuotesCount || quoteList.length} 条高星原话 · 10 竞品基线`
                            : `已备妥 ${activeFinding.totalQuotesCount || quoteList.length} 条原话 · 10 竞品基线`}
                        </span>
                      </div>
                    </div>

                    {/* Row 2: 2-Column AI Commercial Deliverable Preview (A/C) OR 4-Node Horizontal Track (B) */}
                    {podState === 'B' ? (
                      <div className="os-lower-track" data-testid="expert-state-b">
                        {[
                          { state: 'done', title: '已核验原话包', desc: `${activeFinding.totalQuotesCount || 13} 条公开 + 10 竞品` },
                          { state: 'current', title: '待专家接单', desc: '等待安全与客诉团队确认' },
                          { state: 'upcoming', title: '方案核对', desc: '批次排查与话术核对' },
                          { state: 'upcoming', title: '21 天口碑回看', desc: '追踪负面率净变化' },
                        ].map((step, idx) => (
                          <div
                            key={step.title}
                            className={`os-h-step is-${step.state} os-stagger-item`}
                            style={{ animationDelay: `${idx * 45}ms` }}
                          >
                            {idx > 0 && (
                              <span
                                className={`os-h-step-line ${idx <= 1 ? 'is-active' : ''}`}
                                aria-hidden="true"
                              />
                            )}
                            <span className="os-h-step-dot" aria-hidden="true" />
                            <span className="os-h-step-title">{step.title}</span>
                            <span className="os-h-step-desc">{step.desc}</span>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <div data-testid="expert-deliverable-preview">
                        <div
                          className="os-deliverable-grid"
                          data-testid={podState === 'C' ? 'expert-state-c' : 'expert-state-a'}
                        >
                          {deliverableCards.map((card, idx) => (
                            <div
                              key={`${activeFinding.id}-deliv-${idx}`}
                              className={`os-deliverable-card is-${card.kind} os-stagger-item`}
                              style={{ animationDelay: `${idx * 45}ms` }}
                            >
                              <div className="os-deliverable-head">
                                <span className={`os-deliverable-tag is-${card.kind}`}>{card.tag}</span>
                                <span className="os-deliverable-title">{card.title}</span>
                              </div>
                              <p className="os-deliverable-detail">{card.detail}</p>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* Row 3: AI Summary + Dual Full-Pill CTAs */}
                    <div className="os-lower-footer">
                      <div className="os-lower-summary os-lower-summary--focus">
                        <span className="os-summary-spark" aria-hidden="true">✦</span>
                        <span className="os-lower-summary-text" data-testid="expert-summary-text">
                          {executiveSummaryText}
                        </span>
                      </div>
                      <div className="os-lower-ctas">
                        {podState === 'B' ? (
                          <button
                            type="button"
                            className="os-pill-primary is-sm"
                            data-testid="expert-primary-cta"
                            onClick={() =>
                              onNavigate(
                                linkedAction?.action_id
                                  ? `/actions?action_id=${encodeURIComponent(linkedAction.action_id)}`
                                  : '/actions'
                              )
                            }
                          >
                            查看交接进度 →
                          </button>
                        ) : podState === 'C' ? (
                          <button
                            type="button"
                            className="os-pill-primary is-sm"
                            data-testid="expert-primary-cta"
                            onClick={() => onSelectFinding(activeFinding, 'listing_draft')}
                          >
                            生成五点与主图脚本 →
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="os-pill-primary is-sm"
                            data-testid="expert-primary-cta"
                            onClick={() => onSelectFinding(activeFinding, 'summary')}
                          >
                            审阅并签发方案 →
                          </button>
                        )}
                        <button
                          type="button"
                          className="os-pill-secondary is-sm"
                          onClick={() => onSelectFinding(activeFinding, 'quotes')}
                        >
                          打开全部 {activeFinding.totalQuotesCount || quoteList.length} 条原话
                        </button>
                      </div>
                    </div>
                  </div>
                </>
              ) : isZeroHitEmpty ? (
                <div className="os-cabin-empty" data-testid="overview-empty-state">
                  <div className="os-cabin-empty-icon" aria-hidden="true">
                    ○
                  </div>
                  <h2 className="os-cabin-empty-title">当前筛选条件下暂无匹配客户声音</h2>
                  <p className="os-cabin-empty-desc">
                    <span>
                      已应用筛选：{activeFilterTags.length > 0 ? activeFilterTags.join(' · ') : '当前条件组合'}
                    </span>
                    <br />
                    <span>该范围内没有命中的原话或议题，可调整条件或一键恢复全量视图。</span>
                  </p>
                  <div className="os-cabin-empty-actions">
                    <button
                      type="button"
                      className="os-pill-primary is-sm"
                      data-testid="overview-empty-reset-btn"
                      onClick={handleResetFilters}
                    >
                      重置筛选
                    </button>
                  </div>
                </div>
              ) : (
                <div className="os-empty-inline">正在准备当前议题原话包…</div>
              )}
            </article>
            <div className="os-dossier-paper-edge" aria-hidden="true" />
          </div>
        </section>
      </div>
      )}
    </div>
  );
};
