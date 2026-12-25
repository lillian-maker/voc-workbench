import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  DataFreshness,
  FindingQuotesPageResponse,
  getFindingQuotes,
  isPrivateSourceDomain,
  OverviewQuote,
  postActionNote,
} from '../api/client';
import { DOMAIN_LABELS_CN, localizeDomainCn } from '../config/workbenchConfig';
import { FeedbackType, postEvent, trackEvent } from '../api/events';
import { formatLocalDateTime } from '../data/format';
import { formatSageExpertDisplay } from '../data/sageExperts';
import { FindingItem, OriginalQuote, RolePerspective } from '../data/mockData';
import { filterSubIssuesForFinding } from '../data/subIssueFilter';
import { TrendLineChart } from './Charts';
import { ExpertAuthLevels, UNIFIED_EXPERT_OPTIONS } from './ConnectExpertModal';
import { Dialog } from './Dialog';
import { InlineLabelCorrector } from './InlineLabelCorrector';
import { LabelFeedback } from './LabelFeedback';
import { ListingDraftView } from './ListingDraftView';
import { MetricCompare } from './MetricCompare';
import { formatAge } from './StateView';
import { SageCheckbox, SageIconButton, SageSelect } from './ui';

export interface HandoffSubmitOptions {
  forceDuplicate?: boolean;
  duplicateReason?: string;
  selectedQuoteIds?: string[];
  expertName?: string;
}

interface Props {
  finding: FindingItem | null;
  /** Page the drawer was opened from, as a stable analytics key. */
  sourcePage: string;
  activeRole?: RolePerspective;
  authLevels?: ExpertAuthLevels;
  refreshVersion?: number;
  freshness?: DataFreshness;
  initialTab?: 'listing_draft' | 'summary' | 'quotes' | 'handoff';
  allFindings?: FindingItem[];
  onClose: () => void;
  onNavigate?: (path: string) => void;
  onToast?: (msg: string) => void;
  onHandoff: (
    finding: FindingItem,
    confirmedCauseNote?: string,
    opts?: HandoffSubmitOptions
  ) => Promise<boolean>;
  onNoteAppended?: () => void;
  onCauseConfirmed?: (findingId: string) => void;
  onLabelCorrected?: () => void;
}

const DOMAIN_CN: Record<string, string> = DOMAIN_LABELS_CN;

const EXPERT_OPTIONS: readonly string[] = UNIFIED_EXPERT_OPTIONS;

function truncateClean(text: string, maxLen = 96): string {
  const s = (text || '').replace(/\s+/g, ' ').trim();
  if (s.length <= maxLen) return s;
  // Prefer complete sentence boundary when within reasonable range
  const head = s.slice(0, maxLen);
  const sentenceEnd = Math.max(head.lastIndexOf('。'), head.lastIndexOf('！'), head.lastIndexOf('？'), head.lastIndexOf('. '));
  if (sentenceEnd >= Math.floor(maxLen * 0.45)) {
    return s.slice(0, sentenceEnd + 1).trim();
  }
  // Never split an ASCII word mid-way: walk back to the nearest whitespace
  if (/[A-Za-z0-9]/.test(s[maxLen] ?? '')) {
    const lastSpace = head.lastIndexOf(' ');
    if (lastSpace > 0) {
      return `${head.slice(0, lastSpace).trimEnd()}…`;
    }
  }
  return `${head.trimEnd()}…`;
}

function dynamicCausePlaceholder(finding: FindingItem, isActiveHandedOff: boolean): string {
  if (isActiveHandedOff) {
    return '例如：补充最新批次原话或站点客诉进展，写入当前交接单';
  }
  if (finding.isSafety) {
    return `例如：已核实「${finding.title}」相关原话与批次信息，建议优先排查对应硬件/材料安全隐患并拟定止损方案`;
  }
  if (finding.layer === 'opportunity') {
    return '例如：已核验多国买家高频好评原话，建议优先提炼到主图与详情页对比卖点';
  }
  return `例如：已核实「${finding.title}」相关批次与多语种反馈，请结合随包原话推进改善`;
}

function adaptRoleNoteForExpert(rawNote: string, defaultExpert: string, effectiveExpert: string): string {
  if (!rawNote || effectiveExpert === defaultExpert) return rawNote;
  let updated = rawNote.split(defaultExpert).join(effectiveExpert);
  for (const exp of UNIFIED_EXPERT_OPTIONS) {
    if (exp !== effectiveExpert && updated.includes(exp)) {
      updated = updated.split(exp).join(effectiveExpert);
    }
  }
  return updated;
}

function fmtSubmittedAt(iso?: string | null): string {
  if (!iso) return '刚刚';
  return formatLocalDateTime(iso, { short: true });
}

function isPrivateQuote(q: OriginalQuote): boolean {
  return isPrivateSourceDomain(q.sourceDomain);
}

function quoteChannelLabel(q: OriginalQuote): string {
  if (q.sourceDomain) return localizeDomainCn(q.sourceDomain);
  return q.platform || '公开评论';
}

function cleanBuyerTag(q: OriginalQuote): string {
  const raw = (q.buyerTag || '匿名买家').trim();
  const parts = raw.split('·').map((s) => s.trim()).filter(Boolean);
  if (parts.length >= 2 && q.langLabel && q.langLabel.includes(parts[parts.length - 1])) {
    return parts.slice(0, -1).join(' · ') || '匿名买家';
  }
  return raw || '匿名买家';
}

function hasValidChineseText(text?: string | null): boolean {
  if (!text) return false;
  const cleaned = text.replace(/\[(?:姓名|订单号|编号已脱敏|邮箱|电话|地址|链接|脱敏|商品型号)\]/g, '');
  return /[\u4e00-\u9fff]/.test(cleaned);
}

/** Return clean Chinese translation text, avoiding repeating English raw text or fake placeholders. */
function safeZhDisplay(q: Pick<OriginalQuote, 'original' | 'zh' | 'lang'>): string | null {
  const zh = (q.zh || '').trim();
  const raw = (q.original || '').trim();
  if (hasValidChineseText(raw) && !/[A-Za-z]{6,}/.test(raw)) {
    return null;
  }
  if (zh && zh !== raw && hasValidChineseText(zh)) {
    return zh;
  }
  return '中文译文待补全';
}

function mapApiQuoteToOriginal(q: OverviewQuote, fallbackTitle: string): OriginalQuote {
  return {
    id: q.voice_id,
    lang: q.lang_code || (q.lang || 'EN').toUpperCase(),
    langLabel: q.lang_label || q.lang_cn || q.lang || '英语',
    platform: q.platform_label || q.platform || '公开评论',
    sourceDomain: q.source_domain ?? undefined,
    countryCode: q.country_code ?? null,
    rating: q.rating,
    date: q.occurred_at,
    buyerTag: '匿名买家',
    original: q.original,
    zh: q.zh,
    sku: q.product_title || fallbackTitle,
    hasStarSentimentConflict: Boolean(q.has_star_sentiment_conflict),
    relationNote: q.relation_note,
  };
}

function renderQuoteRatingAndDate(q: OriginalQuote) {
  const priv = isPrivateQuote(q);
  if (q.rating !== null) {
    return (
      <span>
        <span aria-hidden="true">
          {'★'.repeat(q.rating)}
          {'☆'.repeat(Math.max(0, 5 - q.rating))}
        </span>
        <span className="sr-only">{q.rating} 星</span> · {q.date}
      </span>
    );
  }
  return (
    <span>
      {priv ? quoteChannelLabel(q) : '匿名评分'} · {q.date}
    </span>
  );
}

type DrawerTab = 'listing_draft' | 'summary' | 'quotes' | 'handoff';

const STANDARD_DRAWER_TABS: { key: DrawerTab; label: string }[] = [
  { key: 'summary', label: '概览与趋势' },
  { key: 'quotes', label: '原话核验' },
  { key: 'handoff', label: '交接任务包' },
];

const OPPORTUNITY_DRAWER_TABS: { key: DrawerTab; label: string }[] = [
  { key: 'listing_draft', label: '卖点与合规草案' },
  { key: 'quotes', label: '原话核验' },
  { key: 'handoff', label: '交接任务包' },
];

const WORKFLOW_STEPS = [
  { step: 1, label: '1. 发现' },
  { step: 2, label: '2. 核验判断' },
  { step: 3, label: '3. 交给专家' },
  { step: 4, label: '4. 口碑回看' },
];

export const FindingDrawer: React.FC<Props> = ({
  finding,
  sourcePage,
  activeRole = '老板',
  authLevels,
  refreshVersion: _refreshVersion = 0,
  freshness,
  initialTab = 'summary',
  allFindings,
  onClose,
  onNavigate,
  onToast,
  onHandoff,
  onNoteAppended,
  onCauseConfirmed,
  onLabelCorrected,
}) => {
  const [activeTab, setActiveTab] = useState<DrawerTab>('summary');
  const [statDetailsOpen, setStatDetailsOpen] = useState(activeRole === '产品');
  const [domainFilter, setDomainFilter] = useState<string>('ALL');
  const [langFilter, setLangFilter] = useState<string>('ALL');
  const [ratingFilter, setRatingFilter] = useState<string>('ALL');
  const [quotePage, setQuotePage] = useState<number>(1);
  const [pagedQuotesData, setPagedQuotesData] = useState<FindingQuotesPageResponse | null>(null);
  const [loadingQuotesPage, setLoadingQuotesPage] = useState(false);
  const [expandedQuoteIds, setExpandedQuoteIds] = useState<Record<string, boolean>>({});
  const [showTranslation, setShowTranslation] = useState(true);
  const [selectedQuoteIds, setSelectedQuoteIds] = useState<string[]>([]);
  const selectedQuotesCacheRef = useRef<Map<string, OriginalQuote>>(new Map());
  const [selectedExpert, setSelectedExpert] = useState<string>('');
  const [confirmedCause, setConfirmedCause] = useState(Boolean(finding?.causeConfirmed));
  const [rejectedCause, setRejectedCause] = useState(false);
  const [confirmingQuick, setConfirmingQuick] = useState(false);
  const [causeNote, setCauseNote] = useState('');
  const [appendingNote, setAppendingNote] = useState(false);
  const [noteStatusMsg, setNoteStatusMsg] = useState<string | null>(null);
  const [showForceReopen, setShowForceReopen] = useState(false);
  const [duplicateReason, setDuplicateReason] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const submittingRef = useRef(false);
  const liveFreshness: DataFreshness | null = freshness ?? null;
  const trackedId = useRef<string | null>(null);
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const bodyRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setActiveTab(initialTab);
    setStatDetailsOpen(activeRole === '产品');
    setDomainFilter('ALL');
    setLangFilter('ALL');
    setRatingFilter('ALL');
    setQuotePage(1);
    setPagedQuotesData(null);
    setExpandedQuoteIds({});
    setCauseNote('');
    setNoteStatusMsg(null);
    setShowForceReopen(false);
    setDuplicateReason('');
    setSubmitting(false);
    setSubmitError(null);
    submittingRef.current = false;
    setConfirmedCause(Boolean(finding?.causeConfirmed));
    setRejectedCause(false);
    selectedQuotesCacheRef.current = new Map();
    if (!finding) {
      trackedId.current = null;
      setSelectedQuoteIds([]);
      setSelectedExpert('');
      return;
    }
    for (const q of finding.quotes) {
      selectedQuotesCacheRef.current.set(q.id, q);
    }
    const normalizedTarget = formatSageExpertDisplay(finding.handoffTarget, finding.layer === 'opportunity');
    setSelectedExpert(normalizedTarget);
    setSelectedQuoteIds(finding.quotes.slice(0, 3).map((q) => q.id));
    if (trackedId.current === finding.id) return;
    trackedId.current = finding.id;
    trackEvent('wb_evidence_drawer_open', {
      source_page: sourcePage,
      metric_name: finding.metric.rateLabel,
      evidence_count: finding.quotes.length,
      is_translated: showTranslation,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [finding?.id, finding?.causeConfirmed, activeRole]);

  useEffect(() => {
    if (!finding || activeTab !== 'quotes' || finding.isSample || !finding.productId || !finding.themeId) {
      return;
    }
    let cancelled = false;
    setLoadingQuotesPage(true);
    const sentimentParam: 'positive' | 'negative' = finding.layer === 'opportunity' ? 'positive' : 'negative';
    void getFindingQuotes({
      product_id: finding.productId,
      theme_id: finding.themeId,
      sentiment: sentimentParam,
      quote_domain: domainFilter !== 'ALL' ? domainFilter : undefined,
      lang: langFilter !== 'ALL' ? langFilter : undefined,
      rating: ratingFilter !== 'ALL' ? ratingFilter : undefined,
      page: quotePage,
      page_size: 20,
    }).then((res) => {
      if (cancelled) return;
      setLoadingQuotesPage(false);
      if (res.live && res.data) {
        setPagedQuotesData(res.data);
        for (const rawQ of res.data.quotes) {
          const mapped = mapApiQuoteToOriginal(rawQ, finding.productTitle || finding.sku);
          selectedQuotesCacheRef.current.set(mapped.id, mapped);
        }
      }
    });
    return () => {
      cancelled = true;
    };
  }, [finding?.id, finding?.productId, finding?.themeId, finding?.layer, finding?.isSample, activeTab, domainFilter, langFilter, ratingFilter, quotePage]);

  const availableDomains = useMemo(() => {
    if (pagedQuotesData && pagedQuotesData.available_domains.length > 0) {
      return pagedQuotesData.available_domains;
    }
    if (!finding) return [];
    const seen = new Set<string>();
    for (const q of finding.quotes) {
      seen.add(q.sourceDomain || 'review');
    }
    return Array.from(seen);
  }, [finding, pagedQuotesData]);

  const availableLangs = useMemo(() => {
    if (pagedQuotesData && pagedQuotesData.available_langs.length > 0) {
      return pagedQuotesData.available_langs;
    }
    if (!finding) return [];
    return Array.from(new Set(finding.quotes.map((q) => q.lang).filter(Boolean)));
  }, [finding, pagedQuotesData]);

  const normalizedDefaultExpert = useMemo(() => {
    if (!finding) return '';
    return formatSageExpertDisplay(finding.handoffTarget, finding.layer === 'opportunity');
  }, [finding]);

  const expertChoices = useMemo(() => {
    if (!normalizedDefaultExpert) return EXPERT_OPTIONS;
    return EXPERT_OPTIONS.includes(normalizedDefaultExpert)
      ? EXPERT_OPTIONS
      : [normalizedDefaultExpert, ...EXPERT_OPTIONS];
  }, [normalizedDefaultExpert]);

  const serverPagedQuotes: OriginalQuote[] | null = useMemo(() => {
    if (!finding || !pagedQuotesData) return null;
    return pagedQuotesData.quotes.map((q) => mapApiQuoteToOriginal(q, finding.productTitle || finding.sku));
  }, [pagedQuotesData, finding]);

  if (!finding) return null;

  const isActiveHandedOff = finding.handoffState === 'in_progress' && Boolean(finding.activeAction);
  const isClosedImproved = finding.handoffState === 'closed_improved';
  const lifecycleStep = Math.max(
    finding.workflowStep ?? 1,
    isClosedImproved ? 4 : isActiveHandedOff ? 3 : confirmedCause ? 2 : 1
  );
  // Sync visual focus step when user navigates to Tab 2 (quotes -> step 2) or Tab 3 (handoff -> step 3)
  const currentStep =
    isClosedImproved || isActiveHandedOff
      ? lifecycleStep
      : activeTab === 'handoff'
        ? Math.max(lifecycleStep, 3)
        : activeTab === 'quotes'
          ? Math.max(lifecycleStep, 2)
          : lifecycleStep;
  const langOptions = ['ALL', ...availableLangs];
  const filteredQuotes =
    serverPagedQuotes !== null
      ? serverPagedQuotes
      : finding.quotes.filter((q) => {
          if (domainFilter !== 'ALL' && (q.sourceDomain || 'review') !== domainFilter) return false;
          if (langFilter !== 'ALL' && q.lang !== langFilter) return false;
          if (ratingFilter === 'NONE' && q.rating !== null) return false;
          if (ratingFilter !== 'ALL' && ratingFilter !== 'NONE' && String(q.rating) !== ratingFilter) return false;
          return true;
        });
  const totalPages = pagedQuotesData?.total_pages ?? 1;
  const filteredTotalCount = pagedQuotesData?.filtered_count ?? filteredQuotes.length;
  const trend = finding.weeklyTrend ?? [];
  const counterQuotes = finding.counterQuotes ?? [];
  const sources = finding.sourceBreakdown ?? [];
  const subIssues = filterSubIssuesForFinding(finding.subIssues, {
    layer: finding.layer,
    themeId: finding.themeId,
    isSafety: finding.isSafety,
  });
  const compPainQuotes = finding.competitorPainQuotes ?? [];
  const totalQuotes = pagedQuotesData?.total_count ?? finding.totalQuotesCount ?? finding.quotes.length;
  const isOpportunity = finding.layer === 'opportunity';
  const cleanedPriorityReason = (() => {
    if (!finding.priorityReason) return '';
    const parts = finding.priorityReason
      .split('·')
      .map((s) => s.trim())
      .filter(Boolean)
      .filter((s) => !(finding.isSafety && (s === '安全风险置顶' || s === '硬件/人身安全置顶')));
    return parts.join(' · ');
  })();
  const effectiveExpert = selectedExpert || normalizedDefaultExpert;
  const actionsTargetRoute = finding.activeAction?.action_id
    ? `/actions?action_id=${encodeURIComponent(finding.activeAction.action_id)}`
    : '/actions';

  const trendSubtitle = (() => {
    if (trend.length === 0) return undefined;
    if (finding.insufficientSample) {
      return `按单周样本条数统计；全周期合计 ${finding.metric.numerator}/${finding.metric.denominator} 条（样本不足，不展示占比）`;
    }
    // Highlight the most recent non-zero peak week so users see why weekly % differs from full-period %.
    const nonZero = trend.filter((pt) => pt.numerator > 0 && pt.denominator > 0);
    if (nonZero.length === 0) {
      return `按单周样本计算；全周期合计 ${finding.metric.numerator}/${finding.metric.denominator} = ${finding.metric.rate}`;
    }
    const peak = nonZero.reduce((best, pt) => (pt.ratePct >= best.ratePct ? pt : best), nonZero[0]);
    return `按单周样本计算；${peak.label} 当周 ${peak.numerator}/${peak.denominator} 条 = ${peak.ratePct}%，全周期合计 ${finding.metric.numerator}/${finding.metric.denominator} = ${finding.metric.rate}`;
  })();

  const showBaselineDeltaDetail = Boolean(
    finding.metric.deltaDetail &&
      finding.metric.deltaDetail.trim() &&
      finding.metric.deltaDetail.trim() !== finding.metric.baseline.trim()
  );

  const switchTab = (next: DrawerTab) => {
    setActiveTab(next);
    bodyRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const toggleQuoteSelection = (quoteId: string) => {
    setSelectedQuoteIds((prev) =>
      prev.includes(quoteId) ? prev.filter((id) => id !== quoteId) : [...prev, quoteId]
    );
  };

  const handleAppendNote = async () => {
    if (!finding.activeAction) return;
    const text = causeNote.trim();
    if (!text) {
      setNoteStatusMsg('请先填写需要补充的原话或说明。');
      return;
    }
    setAppendingNote(true);
    setNoteStatusMsg(null);
    const res = await postActionNote(finding.activeAction.action_id, text);
    setAppendingNote(false);
    if (res.live && res.data?.updated) {
      setCauseNote('');
      setNoteStatusMsg('已追加到当前交接单，未重复建单。');
      onNoteAppended?.();
      return;
    }
    setNoteStatusMsg('本次未能追加说明，请稍后重试。');
  };

  const handleFeedback = (type: FeedbackType) => {
    if (type === 'confirm_cause') {
      setConfirmedCause(true);
      setRejectedCause(false);
      onCauseConfirmed?.(finding.id);
    } else if (type === 'wrong_cause') {
      setConfirmedCause(false);
      setRejectedCause(true);
    }
  };

  const handleQuickConfirm = async () => {
    setConfirmingQuick(true);
    const res = await postEvent('wb_label_feedback', {
      claim_id: finding.id,
      theme_id: finding.themeId,
      feedback_type: 'confirm_cause',
    });
    setConfirmingQuick(false);
    if (res.accepted) {
      setConfirmedCause(true);
      setRejectedCause(false);
      onCauseConfirmed?.(finding.id);
    }
  };

  const drawerTabs =
    finding?.layer === 'opportunity' || initialTab === 'listing_draft'
      ? OPPORTUNITY_DRAWER_TABS
      : STANDARD_DRAWER_TABS;

  const onTabKeyDown = (e: React.KeyboardEvent, idx: number) => {
    const last = drawerTabs.length - 1;
    let next = -1;
    if (e.key === 'ArrowRight') next = idx === last ? 0 : idx + 1;
    else if (e.key === 'ArrowLeft') next = idx === 0 ? last : idx - 1;
    else if (e.key === 'Home') next = 0;
    else if (e.key === 'End') next = last;
    if (next < 0) return;
    e.preventDefault();
    const key = drawerTabs[next].key;
    switchTab(key);
    tabRefs.current[key]?.focus();
  };

  const submitPrimaryHandoff = async (extra?: { forceDuplicate?: boolean; duplicateReason?: string }) => {
    if (submittingRef.current) return;
    if (rejectedCause && !extra?.forceDuplicate) return;
    if (authLevels && !authLevels.l1Summary) return;
    submittingRef.current = true;
    setSubmitting(true);
    setSubmitError(null);
    if (!confirmedCause && !finding.isSample) {
      setConfirmedCause(true);
      onCauseConfirmed?.(finding.id);
      void postEvent('wb_label_feedback', {
        claim_id: finding.id,
        theme_id: finding.themeId,
        feedback_type: 'confirm_cause',
      });
    }
    try {
      const ok = await onHandoff(finding, causeNote.trim() || undefined, {
        ...extra,
        selectedQuoteIds: selectedQuoteIds.length > 0 ? selectedQuoteIds : finding.quotes.slice(0, 3).map((q) => q.id),
        expertName: activeTab === 'listing_draft' ? formatSageExpertDisplay('立言', true) : effectiveExpert,
      });
      if (!ok) {
        setSubmitError('交接提交未成功，已保留你的补充说明，请检查网络或权限后重试。');
      }
    } catch {
      setSubmitError('交接提交出现异常，已保留你的补充说明，请稍后重试。');
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  };

  const selectedQuotesPreview = selectedQuoteIds
    .map((id) => selectedQuotesCacheRef.current.get(id) ?? finding.quotes.find((q) => q.id === id))
    .filter((q): q is OriginalQuote => Boolean(q));
  const hasSelectedPrivateQuotes = selectedQuotesPreview.some(isPrivateQuote);
  const stalePrivateSources = liveFreshness?.is_stale ? liveFreshness.stale_sources ?? [] : [];
  const stalePrivateAgeHours =
    stalePrivateSources.length > 0
      ? stalePrivateSources.some((s) => s.age_hours === null)
        ? null
        : Math.max(0, ...stalePrivateSources.map((s) => s.age_hours ?? 0))
      : liveFreshness?.age_hours ?? null;
  const stalePrivateAgeText = formatAge(stalePrivateAgeHours);
  const effectiveRoleActionText = adaptRoleNoteForExpert(
    finding.roleNote[activeRole],
    normalizedDefaultExpert,
    effectiveExpert
  );
  const l1Disabled = Boolean(authLevels && !authLevels.l1Summary);
  const l2Disabled = Boolean(authLevels && !authLevels.l2QuotesMetrics);

  const firstQuote = finding.quotes[0];
  const firstQuoteChecked = firstQuote ? selectedQuoteIds.includes(firstQuote.id) : false;

  // Split full product title and ASIN cleanly so product title clamps to 1 line and ASIN NEVER truncates
  const skuParts = (finding.sku || '').split('·').map((s) => s.trim()).filter(Boolean);
  const extractedAsin =
    skuParts.find((part) => /^B0[A-Z0-9]{6,}$/i.test(part) || /^[A-Z0-9_-]{6,}$/.test(part)) ||
    (skuParts.length > 1 ? skuParts[skuParts.length - 1] : finding.sku || '');
  const displayProductName =
    finding.productTitle ||
    (skuParts.length > 1 ? skuParts.slice(0, -1).join(' · ') : finding.sku || '');
  const hasPublicCaliber =
    !finding.insufficientSample &&
    finding.ownPublicRatePct !== null &&
    finding.ownPublicRatePct !== undefined &&
    finding.ownPublicNumerator !== null &&
    finding.ownPublicNumerator !== undefined &&
    finding.ownPublicDenominator !== null &&
    finding.ownPublicDenominator !== undefined &&
    finding.ownPublicDenominator > 0;
  const sourceBreakdownText =
    sources.length > 0 ? sources.map((s) => `${s.labelCn} ${s.count}`).join(' / ') : null;

  return (
    <Dialog variant="drawer" onClose={onClose} labelledBy="finding-drawer-title">
      <div className="drawer-header drawer-header--compact" data-testid="drawer-header">
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="row-between" style={{ gap: 6, flexWrap: 'nowrap', marginBottom: 2 }}>
            <div className="row" style={{ gap: 6, flexWrap: 'wrap', minWidth: 0 }}>
              {finding.isSafety ? (
                <span className="badge badge-danger">P0 安全</span>
              ) : isOpportunity ? (
                <span className={`badge ${finding.isDifferentiatedAdvantage ? 'badge-success' : 'badge-info'}`}>
                  机会 · {finding.sellingPointBadgeCn ?? finding.opportunityType ?? finding.category}
                </span>
              ) : (
                <span className="badge badge-warning">
                  {finding.category.startsWith(finding.priority)
                    ? finding.category
                    : `${finding.priority} 风险`}
                </span>
              )}
              {rejectedCause && !isActiveHandedOff ? (
                <span className="badge badge-warning">已标记判断有误</span>
              ) : confirmedCause && !isActiveHandedOff ? (
                <span className="badge badge-success">已确认原因</span>
              ) : (
                finding.actionStatusLabel && <span className="badge badge-info">{finding.actionStatusLabel}</span>
              )}
            </div>
            <SageIconButton
              icon="close"
              ariaLabel="收起核验抽屉"
              dataTestId="finding-drawer-close-btn"
              onClick={onClose}
            />
          </div>

          <h2 id="finding-drawer-title" className="drawer-title-text">
            {finding.title}
          </h2>
          {displayProductName && (
            <div className="drawer-product-line" title={displayProductName}>
              {displayProductName}
            </div>
          )}
          {extractedAsin && (
            <div className="drawer-asin-line" data-testid="drawer-asin">
              {extractedAsin}
            </div>
          )}

          <div style={{ marginTop: 6 }} data-testid="drawer-header-subtitle">
            <MetricCompare
              variant="row"
              higherIsBetter={isOpportunity}
              insufficient={finding.insufficientSample}
              dangerAccent={finding.isSafety}
              ratePct={hasPublicCaliber ? finding.ownPublicRatePct : finding.metric.ratePct}
              rateText={finding.metric.rate}
              rateLabel={isOpportunity ? '好评提及率' : finding.metric.rateLabel}
              numerator={hasPublicCaliber ? finding.ownPublicNumerator! : finding.metric.numerator}
              denominator={hasPublicCaliber ? finding.ownPublicDenominator! : finding.metric.denominator}
              denominatorUnit={hasPublicCaliber ? '公开评论' : '可计数样本'}
              compMedianPct={finding.competitorMedianRatePct}
              allChannelRatePct={hasPublicCaliber ? finding.metric.ratePct : null}
              allChannelRateText={hasPublicCaliber ? finding.metric.rate : undefined}
              allChannelNumerator={hasPublicCaliber ? finding.metric.numerator : undefined}
              allChannelDenominator={hasPublicCaliber ? finding.metric.denominator : undefined}
              extraRefText={sourceBreakdownText || cleanedPriorityReason || null}
            />
          </div>
        </div>
      </div>

      {/* Pinned compact 4-step lifecycle progress strip + unnumbered 3-view tabs */}
      <div className="drawer-subbar drawer-subbar--compact">
        <nav aria-label="发现处理 4 步进度">
          <ol className="drawer-stepper drawer-stepper--compact">
            {WORKFLOW_STEPS.map((s) => {
              const isStep2Rejected = s.step === 2 && rejectedCause && !isActiveHandedOff && !isClosedImproved;
              const done =
                (s.step === 1 && (currentStep > 1 || confirmedCause || rejectedCause)) ||
                (s.step === 2 && (confirmedCause || currentStep >= 3) && !isStep2Rejected) ||
                (s.step === 3 && (currentStep >= 4 || isClosedImproved)) ||
                (s.step === 4 && isClosedImproved);
              const tabFocusStep =
                activeTab === 'handoff' ? 3 : activeTab === 'quotes' ? 2 : confirmedCause ? 2 : 1;
              const isLifecycleActive = !done && (isStep2Rejected || s.step === currentStep);
              const isCurrentViewFocus = s.step === tabFocusStep;
              const active = isLifecycleActive || isCurrentViewFocus;
              let stateText = '';
              if (isStep2Rejected) {
                stateText = '已标记有误';
              } else if (done) {
                stateText = s.step === 4 ? '已改善' : '✓';
              } else if (s.step === 3 && isActiveHandedOff) {
                stateText = finding.actionStatusLabel ? `已交接` : '已交接';
              } else if (active) {
                stateText = '当前步骤';
              }
              return (
                <li
                  key={s.step}
                  className={`drawer-step ${done ? 'is-done' : ''}${active ? ' is-active' : ''}`}
                  aria-current={isCurrentViewFocus || isLifecycleActive ? 'step' : undefined}
                >
                  <span className="drawer-step-label">{s.label}</span>
                  {stateText && (
                    <span
                      className="drawer-step-state"
                      style={isStep2Rejected ? { color: 'var(--status-warning)', fontWeight: 600 } : undefined}
                    >
                      {stateText}
                    </span>
                  )}
                </li>
              );
            })}
          </ol>
        </nav>

        <div className="tabs-bar drawer-tabs" role="tablist" aria-label="发现核验分区">
          {drawerTabs.map((t, idx) => (
            <button
              key={t.key}
              ref={(el) => {
                tabRefs.current[t.key] = el;
              }}
              id={`drawer-tab-${t.key}`}
              type="button"
              role="tab"
              aria-selected={activeTab === t.key}
              aria-controls="drawer-tabpanel"
              tabIndex={activeTab === t.key ? 0 : -1}
              className={`tab-btn ${activeTab === t.key ? 'active' : ''}`}
              onClick={() => switchTab(t.key)}
              onKeyDown={(e) => onTabKeyDown(e, idx)}
            >
              {t.key === 'quotes' ? `${t.label}（${totalQuotes}）` : t.label}
            </button>
          ))}
        </div>
      </div>

      <div
        ref={bodyRef}
        id="drawer-tabpanel"
        role="tabpanel"
        aria-labelledby={`drawer-tab-${activeTab}`}
        className="drawer-body stack-md"
      >
        {isActiveHandedOff && finding.activeAction && activeTab !== 'handoff' && (
          <div
            className="card-subtle row-between"
            role="status"
            style={{
              padding: '10px 14px',
              gap: 8,
              border: '1px solid var(--border-steel-subtle)',
              background: 'var(--primary-soft)',
              flexWrap: 'wrap',
            }}
          >
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--chart-blue-6)', fontWeight: 600 }}>
              该议题已于 {fmtSubmittedAt(finding.activeAction.created_at)} 交给 {normalizedDefaultExpert}（进行中 · {finding.activeAction.status_cn}）
            </span>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => {
                switchTab('handoff');
                window.setTimeout(() => document.getElementById('cause-note-input')?.focus(), 60);
              }}
            >
              追加补充说明 / 新原话 →
            </button>
          </div>
        )}

        {activeTab === 'listing_draft' && (
          <ListingDraftView
            findings={allFindings && allFindings.length > 0 ? allFindings : [finding]}
            onCopySuccess={onToast}
          />
        )}

        {activeTab === 'summary' && (
          <>
            {effectiveRoleActionText && (
              <div
                className="card-subtle"
                style={{
                  padding: '10px 14px',
                  fontSize: 'var(--text-xs)',
                  border: '1px solid var(--border-steel-subtle)',
                  background: 'var(--primary-soft)',
                }}
                data-testid="drawer-role-advice"
              >
                <strong style={{ color: 'var(--chart-blue-6)' }}>[{activeRole}建议] </strong>
                <span style={{ color: 'var(--ink-secondary)' }}>{effectiveRoleActionText}</span>
              </div>
            )}

            {subIssues.length > 0 && (
              <div className="card-subtle stack-xs" style={{ padding: 12 }} data-testid="drawer-sub-issues">
                <div style={{ fontSize: 'var(--text-xs)', fontWeight: 500, color: 'var(--ink-secondary)' }}>
                  {isOpportunity ? '高频具体卖点拆解' : '高频具体子问题拆解'}
                </div>
                <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                  {subIssues.map((si) => (
                    <span key={si.label} className="badge badge-info">
                      {si.label} · {si.count} 条
                    </span>
                  ))}
                </div>
              </div>
            )}

            {/* Role-aware Collapsible Statistical Caliber Details */}
            <div className="card-subtle stack-xs" style={{ padding: 12 }} data-testid="drawer-stat-details">
              <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                <span style={{ fontSize: 'var(--text-xs)', fontWeight: 500, color: 'var(--ink-secondary)' }}>
                  {finding.insufficientSample
                    ? '统计口径明细（当前样本不足，仅展示条数与原话，不出比例）'
                    : '统计口径明细（样本拆分 · 统计时间窗 · 95% 置信区间）'}
                </span>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  aria-expanded={statDetailsOpen}
                  data-testid="drawer-stat-toggle"
                  onClick={() => setStatDetailsOpen((v) => !v)}
                >
                  {statDetailsOpen
                    ? '收起统计口径明细'
                    : finding.insufficientSample
                      ? '展开统计口径明细'
                      : '展开统计口径与 95% 置信区间'}
                </button>
              </div>
              {statDetailsOpen && (
                <>
                  <div className="tuple-strip">
                    <div className="tuple-item">
                      <span className="tuple-label">{finding.metric.rateLabel}</span>
                      <span className="tuple-value" style={{ color: 'var(--chart-blue-1)', fontSize: 'var(--text-md)' }}>
                        {finding.insufficientSample ? '样本不足' : finding.metric.rate}
                      </span>
                    </div>
                    <div className="tuple-item">
                      <span className="tuple-label">{finding.insufficientSample ? '相关条数 / 总样本' : '分子 / 分母'}</span>
                      <span className="tuple-value">
                        {finding.metric.numerator} / {finding.metric.denominator}
                      </span>
                    </div>
                    {!finding.insufficientSample && (
                      <>
                        <div className="tuple-item">
                          <span className="tuple-label">95% 置信区间</span>
                          <span className="tuple-value">{finding.metric.range95}</span>
                        </div>
                        <div className="tuple-item">
                          <span className="tuple-label">{finding.metric.deltaWindowLabel || '变化幅度'}</span>
                          <span className="tuple-value">{finding.metric.delta}</span>
                        </div>
                      </>
                    )}
                    <div className="tuple-item">
                      <span className="tuple-label">对照基线</span>
                      <span className="tuple-value" style={{ fontFamily: 'var(--font-sans)', fontWeight: 600 }}>
                        {finding.metric.baseline}
                      </span>
                    </div>
                  </div>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                    <span>
                      <strong>来源构成：</strong>
                      {sources.length > 0 ? sources.map((s) => `${s.labelCn} ${s.count} 条`).join(' · ') : '公开评论'}
                    </span>
                    {showBaselineDeltaDetail && <span>{finding.metric.deltaDetail}</span>}
                    <span>
                      <strong>打标方式：</strong>
                      {finding.labelMethodNote ?? '模型打标（已排除规则兜底，支持人工纠正回写）'}
                    </span>
                  </div>
                </>
              )}
            </div>

            {trend.length > 0 && (
              <div className="card-subtle" style={{ padding: 12 }} data-testid="drawer-trend-chart">
                <TrendLineChart
                  title={
                    finding.insufficientSample
                      ? '近 12 周相关原话条数趋势（样本不足，不展示占比）'
                      : '近 12 周提及占比趋势'
                  }
                  subtitle={trendSubtitle}
                  labels={trend.map((pt) => pt.label)}
                  values={trend.map((pt) => (finding.insufficientSample ? pt.numerator : pt.ratePct))}
                  details={trend.map((pt) => ({ numerator: pt.numerator, denominator: pt.denominator }))}
                  unit={finding.insufficientSample ? '条' : '%'}
                />
              </div>
            )}

            {firstQuote && (
              <div className="stack-xs" data-testid="drawer-preview-quote">
                <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <span style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-muted)' }}>
                    {totalQuotes <= 1
                      ? '代表原话（共 1 条 · 已匿名脱敏）'
                      : `代表原话预览（已匿名脱敏 · 已勾选 ${selectedQuoteIds.length} 条随包附带）`}
                  </span>
                  {totalQuotes >= 2 && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => switchTab('quotes')}
                    >
                      查看并筛选全部 {totalQuotes} 条原话 →
                    </button>
                  )}
                </div>
                <div
                  className="quote-card"
                  style={totalQuotes <= 1 && firstQuoteChecked ? { borderColor: 'var(--chart-blue-3)' } : undefined}
                >
                  <div className="quote-meta">
                    <span className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                      {totalQuotes <= 1 && (
                        <SageCheckbox
                          checked={firstQuoteChecked}
                          onChange={() => toggleQuoteSelection(firstQuote.id)}
                          ariaLabel={`勾选随包附带原话：${firstQuote.date}`}
                          label="随包附带"
                        />
                      )}
                      {isPrivateQuote(firstQuote) ? (
                        <>
                          <span className="badge badge-warning">{quoteChannelLabel(firstQuote)}</span>
                          <span>
                            <strong>{cleanBuyerTag(firstQuote)}</strong> · {firstQuote.langLabel}
                          </span>
                        </>
                      ) : (
                        <span>
                          <strong>{cleanBuyerTag(firstQuote)}</strong> · {quoteChannelLabel(firstQuote)} ·{' '}
                          {firstQuote.langLabel}
                        </span>
                      )}
                    </span>
                    {renderQuoteRatingAndDate(firstQuote)}
                  </div>
                  {safeZhDisplay(firstQuote) ? (
                    <>
                      <p className={`quote-zh is-primary ${!expandedQuoteIds[`preview-${firstQuote.id}`] && (safeZhDisplay(firstQuote) ?? '').length > 200 ? 'quote-clamp-3' : ''}`}>
                        {safeZhDisplay(firstQuote)}
                      </p>
                      <p className={`quote-original is-secondary ${!expandedQuoteIds[`preview-${firstQuote.id}`] && firstQuote.original.length > 260 ? 'quote-clamp-3' : ''}`}>
                        {firstQuote.original}
                      </p>
                    </>
                  ) : (
                    <p className={`quote-original ${!expandedQuoteIds[`preview-${firstQuote.id}`] && firstQuote.original.length > 260 ? 'quote-clamp-3' : ''}`}>
                      {firstQuote.original}
                    </p>
                  )}
                  {(firstQuote.original.length > 260 || (safeZhDisplay(firstQuote) ?? '').length > 200) && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      style={{ marginTop: 4, padding: '2px 6px', fontSize: 'var(--text-xs)' }}
                      onClick={() =>
                        setExpandedQuoteIds((prev) => ({
                          ...prev,
                          [`preview-${firstQuote.id}`]: !prev[`preview-${firstQuote.id}`],
                        }))
                      }
                    >
                      {expandedQuoteIds[`preview-${firstQuote.id}`] ? '收起全文' : '展开全文'}
                    </button>
                  )}
                </div>
              </div>
            )}

            <LabelFeedback
              key={finding.id}
              claimId={finding.id}
              themeId={finding.themeId}
              voiceId={!finding.isSample ? firstQuote?.id : undefined}
              currentSentiment={isOpportunity ? 'positive' : 'negative'}
              initialState={rejectedCause ? 'wrong_cause' : confirmedCause ? 'confirm_cause' : 'none'}
              onSubmitted={handleFeedback}
              onLabelCorrected={() => {
                setRejectedCause(false);
                onLabelCorrected?.();
              }}
            />
          </>
        )}

        {activeTab === 'quotes' && (
          <>
            <div className="stack-sm">
              <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                <span style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-muted)' }}>
                  多语种原话核验（已匿名脱敏 · 外语原话附中文参考译文 · 勾选随任务包附带的代表原话）
                </span>
                <span className="badge badge-info" data-testid="drawer-selected-quotes-count">
                  已勾选 {selectedQuoteIds.length} / {totalQuotes} 条随包原话
                </span>
              </div>

              {/* Multi-dim filter bar: Channel + Language/Site + Star Rating + Chinese Toggle */}
              <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <SageSelect
                  ariaLabel="按渠道筛选抽屉原话"
                  value={domainFilter}
                  options={[
                    { value: 'ALL', label: '全部渠道' },
                    ...availableDomains.map((dom) => ({ value: dom, label: DOMAIN_CN[dom] ?? dom })),
                  ]}
                  onChange={(next) => {
                    setDomainFilter(next);
                    setQuotePage(1);
                  }}
                />

                <div className="segmented" role="group" aria-label="按语种与站点筛选原话">
                  {langOptions.map((code) => (
                    <button
                      key={code}
                      type="button"
                      className={`segmented-btn ${langFilter === code ? 'active' : ''}`}
                      aria-pressed={langFilter === code}
                      onClick={() => {
                        setLangFilter(code);
                        setQuotePage(1);
                      }}
                    >
                      {code === 'ALL' ? '全部' : code}
                    </button>
                  ))}
                </div>

                <SageSelect
                  ariaLabel="按星级筛选抽屉原话"
                  value={ratingFilter}
                  options={[
                    { value: 'ALL', label: '全部星级' },
                    { value: '1', label: '1★' },
                    { value: '2', label: '2★' },
                    { value: '3', label: '3★' },
                    { value: '4', label: '4★' },
                    { value: '5', label: '5★' },
                    { value: 'NONE', label: '无星级（私有渠道）' },
                  ]}
                  onChange={(next) => {
                    setRatingFilter(next);
                    setQuotePage(1);
                  }}
                />

                <SageCheckbox
                  checked={showTranslation}
                  onChange={setShowTranslation}
                  label="中文对照"
                />
              </div>

              {loadingQuotesPage ? (
                <div className="card-subtle" style={{ padding: 12, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  正在加载全量原话分页…
                </div>
              ) : filteredQuotes.length === 0 ? (
                <div className="card-subtle row-between" style={{ padding: 12, gap: 8 }}>
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    当前筛选条件（渠道 / 语种 / 星级）未命中原话。
                  </span>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => {
                      setDomainFilter('ALL');
                      setLangFilter('ALL');
                      setRatingFilter('ALL');
                      setQuotePage(1);
                    }}
                  >
                    重置原话筛选
                  </button>
                </div>
              ) : (
                <div className="stack-sm">
                  {filteredQuotes.map((q) => {
                    const checked = selectedQuoteIds.includes(q.id);
                    const priv = isPrivateQuote(q);
                    const zhText = safeZhDisplay(q);
                    const isLong = q.original.length > 260 || (zhText ?? '').length > 200;
                    const isExpanded = Boolean(expandedQuoteIds[q.id]);
                    return (
                      <div
                        key={q.id}
                        className="quote-card"
                        style={checked ? { borderColor: 'var(--chart-blue-3)' } : undefined}
                      >
                        <div className="quote-meta">
                          <span className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                            <SageCheckbox
                              checked={checked}
                              onChange={() => toggleQuoteSelection(q.id)}
                              ariaLabel={`勾选随包附带原话：${q.date}`}
                              label="随包附带"
                            />
                            {priv ? (
                              <>
                                <span className="badge badge-warning">{quoteChannelLabel(q)}</span>
                                <span>
                                  <strong>{cleanBuyerTag(q)}</strong> · {q.langLabel}
                                </span>
                              </>
                            ) : (
                              <span>
                                <strong>{cleanBuyerTag(q)}</strong> · {quoteChannelLabel(q)} · {q.langLabel}
                              </span>
                            )}
                          </span>
                          {renderQuoteRatingAndDate(q)}
                        </div>
                        {showTranslation && zhText ? (
                          <>
                            <p className={`quote-zh is-primary ${!isExpanded && isLong ? 'quote-clamp-2' : ''}`}>{zhText}</p>
                            <p className={`quote-original is-secondary ${!isExpanded && isLong ? 'quote-clamp-2' : ''}`}>{q.original}</p>
                          </>
                        ) : (
                          <p className={`quote-original ${!isExpanded && isLong ? 'quote-clamp-2' : ''}`}>{q.original}</p>
                        )}
                        {isLong && (
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            style={{ marginTop: 4, padding: '2px 6px', fontSize: 'var(--text-xs)' }}
                            onClick={() =>
                              setExpandedQuoteIds((prev) => ({ ...prev, [q.id]: !prev[q.id] }))
                            }
                          >
                            {isExpanded ? '收起全文' : '展开全文'}
                          </button>
                        )}
                        {!finding.isSample && (
                          <InlineLabelCorrector
                            voiceId={q.id}
                            currentThemeId={finding.themeId}
                            currentSentiment={isOpportunity ? 'positive' : 'negative'}
                            claimId={finding.id}
                            onCorrected={() => {
                              setRejectedCause(false);
                              onLabelCorrected?.();
                            }}
                          />
                        )}
                      </div>
                    );
                  })}
                  {totalPages > 1 && (
                    <div
                      className="row-between"
                      data-testid="drawer-quotes-pagination"
                      style={{
                        paddingTop: 8,
                        borderTop: '1px solid var(--border-hairline)',
                        fontSize: 'var(--text-xs)',
                        color: 'var(--ink-muted)',
                      }}
                    >
                      <span>
                        共 {filteredTotalCount} 条命中原话 · 第 {quotePage} / {totalPages} 页
                      </span>
                      <div className="row" style={{ gap: 6 }}>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          disabled={quotePage <= 1 || loadingQuotesPage}
                          onClick={() => setQuotePage((p) => Math.max(1, p - 1))}
                        >
                          上一页
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          disabled={quotePage >= totalPages || loadingQuotesPage}
                          onClick={() => setQuotePage((p) => Math.min(totalPages, p + 1))}
                        >
                          下一页
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>

            {compPainQuotes.length > 0 && (
              <section aria-label="竞品短板对照原话">
                <div style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--status-warning)', marginBottom: 8 }}>
                  竞品痛点对照原话（可供主图对比参考）
                </div>
                <div className="stack-sm">
                  {compPainQuotes.map((q) => (
                    <div key={`comp-${q.id}`} className="quote-card" style={{ border: '1px solid var(--signal-gate-border)' }}>
                      <div className="quote-meta">
                        <span>
                          <strong>{q.sku}</strong> · {quoteChannelLabel(q)} · {q.langLabel}
                        </span>
                        {renderQuoteRatingAndDate(q)}
                      </div>
                      {showTranslation && safeZhDisplay(q) ? (
                        <>
                          <p className="quote-zh is-primary">{safeZhDisplay(q)}</p>
                          <p className="quote-original is-secondary">{q.original}</p>
                        </>
                      ) : (
                        <p className="quote-original">{q.original}</p>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            )}

            <section aria-label="反面原话">
              <div style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-muted)', marginBottom: 8 }}>
                反面原话（相反看法 · 辅助平衡判断）
              </div>
              {finding.counterQuotesExempt || (finding.isSafety && !finding.isBrandCompliance) ? (
                <div className="card-subtle" data-testid="p0-counter-exempt-note" style={{ padding: 10, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  P0 硬件/人身安全红线项免展示反面好评，避免稀释高危风险处置优先级。
                </div>
              ) : counterQuotes.length === 0 ? (
                <div className="card-subtle" style={{ padding: 10, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  该商品当前暂无相反情绪原话。
                </div>
              ) : (
                <div className="stack-sm">
                  {counterQuotes.map((q) => (
                    <div key={`counter-${q.id}`} className="quote-card" style={{ border: '1px solid var(--border-steel-subtle)' }}>
                      <div className="quote-meta">
                        <span>
                          <strong>{cleanBuyerTag(q)}</strong> · {quoteChannelLabel(q)} · {q.langLabel}
                          {q.relationNote ? ` · ${q.relationNote}` : ''}
                        </span>
                        {renderQuoteRatingAndDate(q)}
                      </div>
                      {showTranslation && safeZhDisplay(q) ? (
                        <>
                          <p className="quote-zh is-primary">{safeZhDisplay(q)}</p>
                          <p className="quote-original is-secondary">{q.original}</p>
                        </>
                      ) : (
                        <p className="quote-original">{q.original}</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>
          </>
        )}

        {activeTab === 'handoff' && (
          <>
            {rejectedCause && !isActiveHandedOff && (
              <div
                className="card-subtle row-between"
                role="alert"
                data-testid="drawer-rejected-handoff-guard"
                style={{
                  padding: '10px 14px',
                  gap: 8,
                  border: '1px solid var(--signal-gate-border)',
                  background: 'var(--signal-gate-bg)',
                  flexWrap: 'wrap',
                }}
              >
                <span style={{ fontSize: 'var(--text-xs)', color: 'var(--status-warning)', fontWeight: 600 }}>
                  已标记判断有误，纠正标签或恢复确认后方可交接。
                </span>
                <div className="row" style={{ gap: 6 }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => switchTab('summary')}
                  >
                    返回概览纠正标签
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ border: '1px solid var(--border-hairline)' }}
                    disabled={confirmingQuick}
                    onClick={() => void handleQuickConfirm()}
                  >
                    {confirmingQuick ? '恢复中…' : '恢复确认原因'}
                  </button>
                </div>
              </div>
            )}

            {isActiveHandedOff && finding.activeAction ? (
              <div
                className="card-subtle stack-sm"
                role="region"
                aria-label="已交接防重提示"
                style={{ border: '1px solid var(--border-steel-subtle)', background: 'var(--primary-soft)' }}
              >
                <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <strong style={{ fontSize: 'var(--text-sm)', color: 'var(--chart-blue-6)' }}>
                    该议题已于 {fmtSubmittedAt(finding.activeAction.created_at)} 交给 {normalizedDefaultExpert}（进行中 · {finding.activeAction.status_cn}）
                  </strong>
                  <span className="badge badge-info">防重拦截 · 进行中</span>
                </div>
                <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                  同一议题已有进行中的交接单，禁止无提示重复建单。你可以在下方追加补充说明与新原话，或前往效果回看跟踪进展。
                </p>
                <div>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ border: '1px solid var(--border-hairline)' }}
                    onClick={() => setShowForceReopen((v) => !v)}
                  >
                    {showForceReopen ? '收起重新发起选项' : '仍需重新发起新交接单…'}
                  </button>
                </div>

                {showForceReopen && (
                  <div className="card stack-xs" style={{ padding: 12, marginTop: 4 }}>
                    <label htmlFor="reopen-reason-input" style={{ fontSize: 'var(--text-xs)', fontWeight: 600 }}>
                      二次确认：请填写重新发起新交接单的原因（例如新批次/新站点突发）
                    </label>
                    <input
                      id="reopen-reason-input"
                      type="text"
                      value={duplicateReason}
                      onChange={(e) => setDuplicateReason(e.target.value)}
                      placeholder="例如：欧洲站新批次出现同类故障，需单独建单跟进"
                      style={{
                        width: '100%',
                        padding: '6px 10px',
                        borderRadius: 'var(--radius-sm)',
                        border: '1px solid var(--border-control)',
                        fontSize: 'var(--text-xs)',
                      }}
                    />
                    <div>
                      <button
                        type="button"
                        className="btn btn-danger-outline btn-sm"
                        disabled={!duplicateReason.trim() || submitting}
                        onClick={() =>
                          void submitPrimaryHandoff({
                            forceDuplicate: true,
                            duplicateReason: duplicateReason.trim(),
                          })
                        }
                      >
                        {submitting ? '提交中…' : '确认重新发起交接'}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="card-subtle stack-sm" data-testid="handoff-package-preview">
                <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <strong style={{ fontSize: 'var(--text-sm)' }}>交接任务包预览（提交后将冻结当下基线快照）</strong>
                  <span className="badge badge-neutral">优先级：{finding.priority}</span>
                </div>
                <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
                  <div className="slice-filter-group" style={{ fontSize: 'var(--text-xs)' }}>
                    <span className="slice-filter-label">目标 Sage App 专家</span>
                    <SageSelect
                      ariaLabel="选择目标 Sage App 专家"
                      value={effectiveExpert}
                      options={expertChoices.map((exp) => ({
                        value: exp,
                        label: exp === normalizedDefaultExpert ? `${exp}（推荐）` : exp,
                      }))}
                      onChange={setSelectedExpert}
                    />
                  </div>
                  <span className="badge badge-info">
                    已选随包原话：{selectedQuoteIds.length} 条
                  </span>
                  {finding.quotes.length >= 2 && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      style={{ fontSize: 'var(--text-xs)' }}
                      onClick={() => switchTab('quotes')}
                    >
                      调整勾选原话 →
                    </button>
                  )}
                </div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', lineHeight: 1.55 }}>
                  <div>
                    <strong>冻结指标：</strong>
                    {(() => {
                      const hasPub =
                        !finding.insufficientSample &&
                        finding.ownPublicRatePct !== null &&
                        finding.ownPublicRatePct !== undefined &&
                        finding.ownPublicNumerator !== null &&
                        finding.ownPublicNumerator !== undefined &&
                        finding.ownPublicDenominator !== null &&
                        finding.ownPublicDenominator !== undefined &&
                        finding.ownPublicDenominator > 0;
                      if (hasPub) {
                        const pubCiText = finding.ownPublicCiPct
                          ? `${finding.ownPublicCiPct[0].toFixed(2)}% – ${finding.ownPublicCiPct[1].toFixed(2)}%`
                          : finding.metric.range95;
                        return (
                          <>
                            {`${finding.ownPublicRatePct!.toFixed(2)}%（公开同口径 ${finding.ownPublicNumerator} / ${finding.ownPublicDenominator} 条 · 95% 置信区间 ${pubCiText}）`}
                            {finding.ownPublicDenominator !== finding.metric.denominator && (
                              <span style={{ display: 'block', color: 'var(--ink-muted)', marginTop: 2 }}>
                                全渠道同步冻结：{finding.metric.rate}（{finding.metric.numerator} / {finding.metric.denominator} 条可计数样本）
                              </span>
                            )}
                          </>
                        );
                      }
                      return (
                        <>
                          {finding.insufficientSample ? '样本不足' : finding.metric.rate}（{finding.metric.numerator} /{' '}
                          {finding.metric.denominator} 条可计数样本 · 95% 置信区间 {finding.metric.range95}）
                        </>
                      );
                    })()}
                  </div>
                  <div>
                    <strong>[{activeRole}视角建议动作]：</strong>
                    {effectiveRoleActionText}
                  </div>
                </div>
                {!l2Disabled && selectedQuotesPreview.length > 0 && (
                  <div
                    className="stack-xs"
                    style={{ paddingTop: 6, borderTop: '1px solid var(--border-hairline)' }}
                    data-testid="handoff-selected-quotes-summary"
                  >
                    <div style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-muted)' }}>
                      随包附带原话摘要（共 {selectedQuotesPreview.length} 条 · 已脱敏）
                    </div>
                    {selectedQuotesPreview.slice(0, 4).map((q) => {
                      const zhClean = safeZhDisplay(q);
                      const previewText =
                        zhClean && zhClean !== '中文译文待补全' ? zhClean : truncateClean(q.original, 110);
                      return (
                        <div
                          key={`preview-${q.id}`}
                          style={{
                            fontSize: 'var(--text-xs)',
                            color: 'var(--ink-secondary)',
                            background: 'var(--bg-canvas)',
                            padding: '6px 10px',
                            borderRadius: 'var(--radius-sm)',
                            border: '1px solid var(--border-hairline)',
                          }}
                        >
                          <div style={{ color: 'var(--ink-muted)', marginBottom: 2 }}>
                            {quoteChannelLabel(q)} · {q.langLabel} · {q.rating !== null ? `${q.rating}★` : '无星级'} · {q.date}
                          </div>
                          <div className="quote-clamp-3" title={previewText}>
                            {previewText}
                          </div>
                        </div>
                      );
                    })}
                    {selectedQuotesPreview.length > 4 && (
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                        另含 {selectedQuotesPreview.length - 4} 条已勾选原话将随包发送
                      </div>
                    )}
                  </div>
                )}
                {hasSelectedPrivateQuotes && liveFreshness?.is_stale && (
                  <div
                    data-testid="drawer-private-stale-hint"
                    style={{ fontSize: 'var(--text-xs)', color: 'var(--status-warning)', fontWeight: 500 }}
                  >
                    注：随包
                    {stalePrivateSources.length > 0
                      ? stalePrivateSources.map((s) => s.name_cn).join('、')
                      : '私有渠道'}
                    数据同步于 {stalePrivateAgeText}，建议更新数据源后再派单。
                  </div>
                )}
              </div>
            )}

            {l1Disabled && (
              <div
                className="card-subtle"
                role="alert"
                style={{
                  padding: '10px 14px',
                  fontSize: 'var(--text-xs)',
                  color: 'var(--status-danger)',
                  border: '1px solid var(--signal-risk-border)',
                  background: 'var(--signal-risk-bg)',
                }}
              >
                当前已关闭 L1 基础交接授权，已暂停新建派单。请先在右上角「Sage App 专家」重新开启 L1 后提交。
              </div>
            )}

            {l2Disabled && !l1Disabled && (
              <div
                className="card-subtle"
                role="status"
                style={{
                  padding: '10px 14px',
                  fontSize: 'var(--text-xs)',
                  color: 'var(--status-warning)',
                  border: '1px solid var(--signal-gate-border)',
                  background: 'var(--signal-gate-bg)',
                }}
              >
                提示：当前已关闭 L2 原话与指标包授权，本次交接仅发送基础摘要，不会随包附带上述原话片段。
              </div>
            )}

            {authLevels && !authLevels.l4AutoEffectSync && (
              <div
                className="card-subtle"
                role="status"
                style={{
                  padding: '10px 14px',
                  fontSize: 'var(--text-xs)',
                  color: 'var(--status-warning)',
                  border: '1px solid var(--signal-gate-border)',
                  background: 'var(--signal-gate-bg)',
                }}
              >
                提示：当前在「Sage App 专家」中关闭了 L4 自动回传，交接后需在「效果回看」手动登记落地节点以追踪 21 天口碑变化。
              </div>
            )}

            <div className="card-subtle stack-xs" style={{ padding: 12 }}>
              <label htmlFor="cause-note-input" style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>
                {isActiveHandedOff
                  ? '追加补充说明 / 新原话（写入当前交接单并自动脱敏，不重复建单）：'
                  : '补充原因核实备注（可选，随交接包发给专家并自动脱敏）：'}
              </label>
              <textarea
                id="cause-note-input"
                rows={3}
                value={causeNote}
                onChange={(e) => {
                  setCauseNote(e.target.value);
                  if (noteStatusMsg) setNoteStatusMsg(null);
                }}
                placeholder={dynamicCausePlaceholder(finding, isActiveHandedOff)}
                style={{
                  width: '100%',
                  padding: 10,
                  borderRadius: 'var(--radius-sm)',
                  border: '1px solid var(--border-control)',
                  fontFamily: 'var(--font-sans)',
                  fontSize: 'var(--text-sm)',
                }}
              />
              {isActiveHandedOff && (
                <div className="row" style={{ gap: 8, alignItems: 'center' }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    disabled={appendingNote}
                    onClick={() => void handleAppendNote()}
                  >
                    {appendingNote ? '提交中…' : '追加补充说明 / 新原话'}
                  </button>
                  {noteStatusMsg && (
                    <span role="status" style={{ fontSize: 'var(--text-xs)', color: 'var(--chart-blue-6)' }}>
                      {noteStatusMsg}
                    </span>
                  )}
                </div>
              )}
            </div>

            <div className="card-subtle" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
              <strong>边界说明：</strong>
              确认交接会将上述脱敏原话与指标包推送至 Sage App 的「{effectiveExpert}」，由专家在 App 内完成方案起草与审批；本工作台不生成草稿，也不直接执行对外操作。
            </div>
          </>
        )}
      </div>

      {activeTab === 'listing_draft' && (
        <div className="listing-guardrail-bar" data-testid="listing-physical-guardrail">
          <span>写前物理拦截：仅生成可复制草案与原话依据，绝不自动写入线上店铺。</span>
        </div>
      )}

      {submitError && (
        <div role="alert" className="drawer-inline-error" data-testid="drawer-submit-error">
          {submitError}
        </div>
      )}

      <div className="drawer-footer">
        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          {confirmedCause && <span className="badge badge-success">原因已确认</span>}

          {rejectedCause && !isActiveHandedOff ? (
            <span
              style={{ fontSize: 'var(--text-xs)', color: 'var(--status-warning)', fontWeight: 600 }}
              data-testid="drawer-footer-rejected-hint"
            >
              已标记判断有误，纠正标签或恢复确认后方可交接
            </span>
          ) : (
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
              {isActiveHandedOff
                ? `已交给：${normalizedDefaultExpert}（${finding.activeAction?.status_cn}）`
                : isClosedImproved
                  ? `已闭环：${normalizedDefaultExpert}`
                  : activeTab === 'listing_draft'
                    ? `交给：${formatSageExpertDisplay('立言', true)}（5 点草案 · ${totalQuotes} 条原话）`
                    : `交给：${effectiveExpert}（附 ${l2Disabled ? 0 : selectedQuoteIds.length} 条原话）`}
            </span>
          )}
        </div>

        {isActiveHandedOff ? (
          <div className="row" style={{ gap: 8 }}>
            {activeTab !== 'handoff' && (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  switchTab('handoff');
                  window.setTimeout(() => document.getElementById('cause-note-input')?.focus(), 60);
                }}
              >
                追加补充说明 / 新原话
              </button>
            )}
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => onNavigate?.(actionsTargetRoute)}
            >
              前往效果回看查看进度
            </button>
          </div>
        ) : activeTab === 'listing_draft' ? (
          <button
            type="button"
            className="btn btn-primary"
            disabled={rejectedCause || l1Disabled || submitting}
            data-testid="listing-confirm-handoff-btn"
            onClick={() => void submitPrimaryHandoff()}
          >
            {submitting ? '提交中…' : '确认交接立言继续深化 →'}
          </button>
        ) : activeTab !== 'handoff' ? (
          <button
            type="button"
            className="btn btn-primary"
            disabled={rejectedCause}
            data-testid="drawer-next-handoff-btn"
            onClick={() => switchTab('handoff')}
          >
            {`下一步：预览交接包（附 ${l2Disabled ? 0 : selectedQuoteIds.length} 条原话）→`}
          </button>
        ) : (
          <button
            type="button"
            className="btn btn-primary"
            disabled={rejectedCause || l1Disabled || submitting}
            data-testid="drawer-confirm-handoff-btn"
            onClick={() => void submitPrimaryHandoff()}
          >
            {submitting ? '提交中…' : '确认交给专家'}
          </button>
        )}
      </div>
    </Dialog>
  );
};
