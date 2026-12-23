import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  FailureKind,
  FiveTuple,
  getOverview,
  getReport,
  getReports,
  getReportTemplates,
  postActionHandoff,
  postGenerateReport,
  postReportAppeal,
  ReportBody,
  ReportDetail,
  ReportSummary,
  ReportTier,
  SavedReportSnippet,
  TemplateTierInfo,
} from '../api/client';
import { REPORT_TIER_DETAILS } from '../config/workbenchConfig';
import { parseHashSearchParams } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { catalogItem, REPORT_CATALOG, REPORT_GROUPS, ReportGroup } from '../data/reportCatalog';
import { findingFromApi } from '../data/findings';
import { fmtNps } from '../data/format';
import { FindingItem, RolePerspective, ROLES } from '../data/mockData';
import { DataLineageBar } from '../components/DataLineageBar';
import { Dialog } from '../components/Dialog';
import { RoleLensSwitcher } from '../components/RoleLensSwitcher';
import { FailureState, failureToastMessage, StateView } from '../components/StateView';
import { announce } from '../a11y/announce';

interface Props {
  routeSearch?: string;
  refreshVersion?: number;
  activeRole?: RolePerspective;
  onRoleChange?: (role: RolePerspective) => void;
  savedSnippets?: SavedReportSnippet[];
  onRemoveSnippet?: (id: string) => void;
  onSelectFinding?: (finding: FindingItem) => void;
  onDataMutated?: () => void;
  onToast: (msg: string) => void;
  onNavigate: (path: string, query?: string) => void;
}

type LoadState = 'loading' | 'ready' | 'failed';

const ROLE_REPORT_LABELS: Record<RolePerspective, string> = {
  老板: '老板经营摘要版',
  产品: '产品缺陷排查版',
  品牌: '品牌卖点反击版',
  运营: '运营星级复盘版',
  客服: '客服高危客诉版',
};

const ROLE_RECOMMENDED_TEMPLATES: Record<RolePerspective, number[]> = {
  老板: [3, 7],
  产品: [1, 7],
  品牌: [3, 6],
  运营: [4, 5],
  客服: [7, 4],
};

const TEMPLATE_OUTLINES: Record<number, string[]> = {
  1: ['结论摘要与机会优先级', '1+10 竞品共性短板量化（附 95% 置信区间）', '高频卖点与痛点原话抽样', '竞品中位对标拆解', '可交接的改良与新品立项包', '统计口径与样本局限'],
  2: ['目标站点进入可行性摘要', '分站点（US/DE/JP）口碑差距与本地痛点', '各语种买家原话对照', '竞品分站位次矩阵', '本地化合规与卖点行动包', '已接入 vs 待接入季节口径说明'],
  3: ['本品估算 NPS 与 10 款竞品中位对标摘要', '推荐者 / 贬损者结构与 95% 置信区间', '核心拉分与加分主题及原话', '1+10 竞品口碑位次对照', '口碑提升行动包', '星级估算公式与口径说明'],
  4: ['本周星级与情绪变化摘要', '近 21 天升温最快风险与 P0 预警', '高频差评与好评原话抽样', '1+10 竞品周度情绪基线', '止损与卖点运营动作包', '口径与数据新鲜度声明'],
  5: ['卖点差异化与转化诊断摘要', '本品领先卖点 vs 竞品中位短板量化', '可直接复用的高星原话素材', '竞品详情页卖点空位对比', '主图/五点/FAQ 优化动作包', '口径与待接入问答说明'],
  6: ['站外品牌心智联想摘要（需社媒源）', 'Reddit / YouTube / TikTok 声量与情感分布', '站外热议原话与舆情话题', '竞品站外心智占位对比', '品牌公关与内容种草建议', '站外数据源口径声明'],
  7: ['质量事件与安全隐患经营复盘摘要', 'P0 硬件安全红线 + 高频功能/质量缺陷量化', '公开评论 + 退货 + 客服工单原话核验', '竞品质量基线对照', '研发/品控/客服闭环交接清单', '已接入与待接入物流批次说明'],
  8: ['品牌在 4 大 AI 助手品类推荐位次摘要（需 AI 源）', '30 问推荐率与正面/负面提及拆解', 'AI 引用来源与高频联想短语', '竞品 AI 可见度排名对比', 'GEO 内容补齐行动建议', 'AI 平台跑测口径说明'],
};

const BUDGET_TIERS: {
  id: ReportTier;
  sampleScope: string;
  eta: string;
  desc: string;
  quoteCap: string;
}[] = [
  {
    id: '标准',
    sampleScope: `${REPORT_TIER_DETAILS.标准.competitorScope} · ${REPORT_TIER_DETAILS.标准.sampleCap}`,
    eta: '约 3 分钟',
    desc: REPORT_TIER_DETAILS.标准.summary,
    quoteCap: REPORT_TIER_DETAILS.标准.quoteCap,
  },
  {
    id: '深度',
    sampleScope: `${REPORT_TIER_DETAILS.深度.competitorScope} · ${REPORT_TIER_DETAILS.深度.sampleCap}`,
    eta: '约 8 分钟',
    desc: REPORT_TIER_DETAILS.深度.summary,
    quoteCap: REPORT_TIER_DETAILS.深度.quoteCap,
  },
  {
    id: '全量',
    sampleScope: `${REPORT_TIER_DETAILS.全量.competitorScope} · ${REPORT_TIER_DETAILS.全量.sampleCap}`,
    eta: '约 15 分钟',
    desc: REPORT_TIER_DETAILS.全量.summary,
    quoteCap: REPORT_TIER_DETAILS.全量.quoteCap,
  },
];

const METRIC_LABELS: Record<string, string> = {
  calibrated_nps: '推荐意愿（估算 NPS）',
  over_promise_ratio: '卖点过度承诺占比',
  logistics_defect_rate: '物流问题占比',
  ai_search_visibility_rate: 'AI 搜索可见率',
};

const OWNER_LABELS: Record<string, string> = {
  product_rd: '产品研发',
  ops_quality: '运营品控',
};

const REPORT_SECTIONS = [
  { id: 'rpt-sec-1', label: '1. 结论摘要' },
  { id: 'rpt-sec-2', label: '2. 关键发现' },
  { id: 'rpt-sec-3', label: '3. 主题与原话' },
  { id: 'rpt-sec-4', label: '4. 竞品对照' },
  { id: 'rpt-sec-5', label: '5. 建议动作' },
  { id: 'rpt-sec-6', label: '6. 口径与局限' },
];

function metricLabel(name: string): string {
  if (METRIC_LABELS[name]) return METRIC_LABELS[name];
  if (/primary_rate$/.test(name)) return '负面提及率';
  if (/sample_rate$/.test(name)) return '样本覆盖率';
  if (/opportunity/i.test(name)) return '机会综合分';
  return '主题提及率';
}

function findingCardHeading(f: Record<string, unknown>, t: FiveTuple): string {
  const named = String(f.title_cn || f.name || '').trim();
  const mLabel = String(f.metric_label || '').trim();
  if (named && mLabel && !named.includes(mLabel)) return `${named} · ${mLabel}`;
  if (named) return named;
  if (mLabel) return mLabel;
  return metricLabel(t.metric_name);
}

function formatValue(name: string, v: number): string {
  if (name === 'calibrated_nps') return fmtNps(v);
  return `${(v * 100).toFixed(1)}%`;
}

function readHashParam(key: string): string | null {
  const q = window.location.hash.split('?')[1];
  return q ? new URLSearchParams(q).get(key) : null;
}

function formatTime(ts: string | null | undefined): string {
  if (!ts) return '';
  return ts.replace('T', ' ').slice(0, 16);
}

function reportToCsv(body: ReportBody): string {
  const rows: string[][] = [['章节', '内容']];
  const s = body.sections;
  rows.push(['结论摘要', s.结论摘要.summary]);
  s.关键发现与数据口径.findings.forEach((f) => {
    const t = f.five_tuple;
    if (t) {
      const heading = findingCardHeading(f, t);
      const breakdown = f.score_breakdown_cn ? `；${String(f.score_breakdown_cn)}` : '';
      rows.push([
        '关键发现',
        `${heading} ${formatValue(t.metric_name, t.value)}（${t.numerator}/${t.denominator}，95% 置信区间 ${formatValue(t.metric_name, t.ci_low)}–${formatValue(t.metric_name, t.ci_high)}）${breakdown}`,
      ]);
    }
  });
  s.重点主题与原话.themes_by_volume.forEach((t) =>
    rows.push(['重点主题', `${t.name_cn ?? '未命名主题'}：${t.volume} 条，差评 ${t.negative_count} 条`])
  );
  s.重点主题与原话.quotes.forEach((q) => rows.push(['原话', q.content_redacted]));
  Object.entries(s.竞品与市场对照).forEach(([k, v]) => rows.push(['竞品与市场对照', `${k}：${v ?? '暂无'}`]));
  s.建议动作包.actions.forEach((a) => rows.push(['建议动作', `${a.priority ?? ''} ${a.title}`.trim()]));
  s.口径与局限声明.disclaimers.forEach((d) => rows.push(['口径与局限', d]));
  return rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(',')).join('\n');
}

function reportToMarkdown(body: ReportBody): string {
  const s = body.sections;
  const lines: string[] = [
    `# ${body.title}`,
    '',
    '## 1. 结论摘要',
    s.结论摘要.summary,
    '',
    '## 2. 关键发现与数据口径',
  ];
  for (const f of s.关键发现与数据口径.findings) {
    if (f.five_tuple) {
      const t = f.five_tuple;
      const heading = findingCardHeading(f, t);
      const breakdown = f.score_breakdown_cn ? ` · ${String(f.score_breakdown_cn)}` : '';
      lines.push(
        `- ${heading}：${formatValue(t.metric_name, t.value)}（${t.numerator}/${t.denominator}，95% 置信区间 ${formatValue(t.metric_name, t.ci_low)}–${formatValue(t.metric_name, t.ci_high)}）${breakdown}`
      );
    }
  }
  lines.push('', '## 3. 重点主题');
  for (const t of s.重点主题与原话.themes_by_volume.slice(0, 5)) {
    lines.push(`- ${t.name_cn ?? '未命名主题'}：${t.volume} 条，差评 ${t.negative_count} 条`);
  }
  lines.push('', '## 5. 建议动作包');
  for (const a of s.建议动作包.actions) {
    lines.push(`- [${a.priority ?? 'P2'}] ${a.title}`);
  }
  lines.push('', '## 6. 口径与局限声明');
  for (const d of s.口径与局限声明.disclaimers) {
    lines.push(`- ${d}`);
  }
  return lines.join('\n');
}

export const ReportsPage: React.FC<Props> = ({
  routeSearch = '',
  refreshVersion = 0,
  activeRole = '老板',
  onRoleChange,
  savedSnippets = [],
  onRemoveSnippet,
  onSelectFinding,
  onDataMutated,
  onToast,
  onNavigate,
}) => {
  const hashParams = useMemo(() => parseHashSearchParams(routeSearch), [routeSearch]);
  const initialTplParam = Number(readHashParam('template'));
  const hasExplicitTplParam = REPORT_CATALOG.some((c) => c.code === initialTplParam);
  const roleDefaultCode = (ROLE_RECOMMENDED_TEMPLATES[activeRole] ?? [3, 7])[0];
  const initialTemplate = hasExplicitTplParam ? initialTplParam : roleDefaultCode;
  const openWorkspaceParam = Boolean(readHashParam('new') === '1' || readHashParam('template'));
  const [userPickedTemplate, setUserPickedTemplate] = useState<boolean>(hasExplicitTplParam);

  const [group, setGroup] = useState<'全部' | ReportGroup>('全部');
  const [reports, setReports] = useState<ReportSummary[]>([]);
  const [listState, setListState] = useState<LoadState>('loading');
  const [listFailure, setListFailure] = useState<FailureKind>('network');
  const [activeId, setActiveId] = useState<string | null>(readHashParam('id'));
  const [detail, setDetail] = useState<ReportDetail | null>(null);
  const [detailState, setDetailState] = useState<LoadState | 'empty' | 'missing'>('empty');
  const [detailFailure, setDetailFailure] = useState<FailureKind>('network');
  const [detailNonce, setDetailNonce] = useState(0);
  const [appealOpen, setAppealOpen] = useState(false);
  const [appealText, setAppealText] = useState('');
  const [appealSubmitting, setAppealSubmitting] = useState(false);

  // Right-canvas mode: 'workspace' (template preview & generator) vs 'reader' (published report)
  const [canvasMode, setCanvasMode] = useState<'workspace' | 'reader'>(
    readHashParam('id') && !openWorkspaceParam ? 'reader' : 'workspace'
  );
  const [selectedCode, setSelectedCode] = useState<number>(initialTemplate);
  const [budgetTier, setBudgetTier] = useState<ReportTier>('标准');
  const [reportRole, setReportRole] = useState<RolePerspective>(() => {
    const paramRole = hashParams.get('role');
    if (paramRole && (ROLES as readonly string[]).includes(paramRole)) return paramRole as RolePerspective;
    return activeRole;
  });
  const [windowDays, setWindowDays] = useState<string>(() => hashParams.get('window_days') || '');
  const [country, setCountry] = useState<string>(() => hashParams.get('country') || '');
  const [sourceDomain, setSourceDomain] = useState<string>(() => hashParams.get('source_domain') || '');
  const [includeUnconnectedPlan, setIncludeUnconnectedPlan] = useState(false);
  const [selectedSnippetIds, setSelectedSnippetIds] = useState<Record<string, boolean>>({});
  const [showAllReportQuotes, setShowAllReportQuotes] = useState(false);
  const [expandedReportQuotes, setExpandedReportQuotes] = useState<Record<string, boolean>>({});
  const [showSampleStructure, setShowSampleStructure] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [generateFailure, setGenerateFailure] = useState<FailureKind | null>(null);

  const [templatesRes, reloadTemplates] = useResource(getReportTemplates, [refreshVersion]);
  const [overviewRes] = useResource(() => getOverview({ all: true }), [refreshVersion]);

  useEffect(() => {
    const paramRole = hashParams.get('role');
    if (!paramRole) setReportRole(activeRole);
    if (!userPickedTemplate) {
      const topRec = (ROLE_RECOMMENDED_TEMPLATES[activeRole] ?? [3, 7])[0];
      setSelectedCode(topRec);
    }
  }, [activeRole, hashParams, userPickedTemplate]);

  // Default-check any newly saved query snippets so users can selectively check/uncheck them
  useEffect(() => {
    if (savedSnippets.length === 0) return;
    setSelectedSnippetIds((prev) => {
      const next = { ...prev };
      for (const s of savedSnippets) {
        if (next[s.id] === undefined) next[s.id] = true;
      }
      return next;
    });
  }, [savedSnippets]);

  const overviewData = overviewRes.state === 'ready' ? overviewRes.data : null;
  const primaryProductId = overviewData?.primary_product_id ?? null;
  const liveFindings = useMemo<FindingItem[]>(
    () => (overviewData?.findings ? overviewData.findings.map(findingFromApi) : []),
    [overviewData?.findings]
  );

  const tierInfo: TemplateTierInfo[] | null =
    templatesRes.state === 'ready' ? templatesRes.data.templates : null;
  const firstReportFree = templatesRes.state === 'ready' ? Boolean(templatesRes.data.first_report_free_available) : false;
  const subscriptionName = templatesRes.state === 'ready' ? templatesRes.data.subscription_name_cn : undefined;

  const templateMeta = (code: number): TemplateTierInfo | undefined =>
    tierInfo?.find((t) => t.template_code === code);

  const readinessOf = (code: number) => {
    const info = templateMeta(code);
    if (!info && templatesRes.state === 'loading') {
      return {
        status: 'loading',
        label: '检测中…',
        note: '正在检查当前工作区的数据源就绪状态…',
        missing: [] as string[],
        isCalibrated: false,
      };
    }
    const status =
      info?.readiness_status ??
      (code === 6 || code === 8 ? 'blocked' : code === 2 || code === 5 || code === 7 ? 'partial' : 'ready');
    const label =
      info?.readiness_label_cn ??
      (status === 'blocked'
        ? '需先接入数据源'
        : status === 'partial'
          ? '部分维度待接入'
          : '数据就绪 · 可生成');
    const note =
      info?.readiness_note_cn ??
      (status === 'blocked'
        ? '所需外部数据源尚未接入，当前仅提供示例结构预览。'
        : status === 'partial'
          ? '已具备基础口碑数据，可先基于已有维度生成。'
          : '已具备公开评论、竞品与私有渠道数据，可直接生成。');
    const missing = info?.missing_sources ?? [];
    const isCalibrated = Boolean(info?.is_calibrated_derived);
    return { status, label, note, missing, isCalibrated };
  };

  const selectedTemplate = catalogItem(selectedCode);
  const selectedReadiness = readinessOf(selectedCode);
  const selectedBudget = BUDGET_TIERS.find((b) => b.id === budgetTier) ?? BUDGET_TIERS[0];
  const recommendedCodes = ROLE_RECOMMENDED_TEMPLATES[activeRole] ?? [3, 7];

  const findTierQuote = (code: number, tier: ReportTier) => {
    const info = templateMeta(code);
    return info?.tiers.find((t) => t.tier === tier);
  };

  const tierAvailable = (code: number, tier: ReportTier): boolean => {
    const q = findTierQuote(code, tier);
    return q ? q.available : true;
  };

  const formatBillingLabel = (code: number, tier: ReportTier): string => {
    const q = findTierQuote(code, tier);
    if (!q) return '超预算不扣费';
    if (q.is_first_free) return '试用首份免扣点数（0 点）';
    if (q.pricing_pending_t1 || (q.catalog_credits_price ?? 0) === 0) {
      return '测试期 0 点（正式定价待定，超预算不扣费）';
    }
    return `预计消耗 ${q.effective_credits_price ?? q.catalog_credits_price} 点（超预算不扣费）`;
  };

  const loadList = useCallback(async (selectId?: string) => {
    setListState('loading');
    const res = await getReports();
    if (!res.data || res.kind) {
      setListFailure(res.kind ?? 'network');
      setListState('failed');
      return;
    }
    setReports(res.data.reports);
    setListState('ready');
    if (selectId) {
      setActiveId(selectId);
      setCanvasMode('reader');
    } else if (hasExplicitTplParam && readHashParam('new') !== '1') {
      const matched = res.data.reports.find((r) => r.template_code === initialTplParam);
      if (matched) {
        setActiveId(matched.report_id);
        setCanvasMode('reader');
      } else {
        setCanvasMode('workspace');
      }
    } else if (res.data.reports.length > 0 && !openWorkspaceParam) {
      const preferred =
        recommendedCodes
          .map((code) => res.data?.reports.find((r) => r.template_code === code))
          .find(Boolean) ?? res.data.reports[0];
      setActiveId((cur) => cur ?? preferred?.report_id ?? null);
      setCanvasMode('reader');
    } else if (res.data.reports.length === 0) {
      setActiveId(null);
      setCanvasMode('workspace');
    }
  }, [openWorkspaceParam, hasExplicitTplParam, initialTplParam, recommendedCodes]);

  useEffect(() => {
    void loadList();
  }, [loadList, refreshVersion]);

  useEffect(() => {
    setShowAllReportQuotes(false);
    if (!activeId) {
      setDetail(null);
      setDetailState('empty');
      return;
    }
    let cancelled = false;
    setDetailState('loading');
    void getReport(activeId).then((res) => {
      if (cancelled) return;
      if (res.data && !res.kind) {
        setDetail(res.data);
        setDetailState('ready');
        announce(`报告已打开：${res.data.body.title}`);
      } else {
        setDetail(null);
        setDetailFailure(res.kind ?? 'network');
        setDetailState(res.kind === 'not_found' ? 'missing' : 'failed');
      }
    });
    return () => {
      cancelled = true;
    };
  }, [activeId, detailNonce]);

  const checkedSnippets = useMemo(
    () => savedSnippets.filter((s) => selectedSnippetIds[s.id] !== false),
    [savedSnippets, selectedSnippetIds]
  );

  const handleGenerate = async () => {
    if (selectedReadiness.status === 'blocked') {
      onToast(`《${selectedTemplate.title}》所需数据源尚未接入，请先前往「数据源与设置」开通。`);
      return;
    }
    setGenerating(true);
    setGenerateFailure(null);
    const res = await postGenerateReport(selectedCode, budgetTier, {
      role_lens: reportRole,
      window_days: windowDays ? Number(windowDays) : null,
      country: country || null,
      source_domain: sourceDomain || null,
      include_unconnected_plan: includeUnconnectedPlan,
      saved_snippets: checkedSnippets.map((s) => ({ title: s.title, summary: s.summary })),
    });
    setGenerating(false);
    if (res.status === 200 && res.data?.report_id) {
      const freeNote = res.data.budget?.is_first_free ? '（首份试用免扣点数）' : '';
      onToast(`《${res.data.template_name_cn ?? selectedTemplate.title}》（${ROLE_REPORT_LABELS[reportRole]}）已生成并发布${freeNote}。`);
      reloadTemplates();
      onDataMutated?.();
      window.history.replaceState(null, '', `#/reports?id=${res.data.report_id}`);
      await loadList(res.data.report_id);
      return;
    }
    if (res.status === 402) {
      onToast('该档位超出本报告的预算上限，已取消，不扣费。请换低一档。');
      return;
    }
    if (res.status === 422) {
      const failedNames = res.data?.failed_checks?.map((c) => c.name_cn).join('、');
      onToast(
        failedNames
          ? `发布前自检拦截（不扣费）：${failedNames}。请补齐对应数据后重试。`
          : res.data?.message || '数据自检未通过，报告未发布（不扣费）。请补充数据后重试。'
      );
      return;
    }
    if (res.kind === 'unauthorized' || res.kind === 'forbidden') {
      setGenerateFailure(res.kind);
      return;
    }
    if (!res.live) setGenerateFailure('server_error');
    onToast(res.live ? '报告生成失败，请稍后重试。' : '服务暂不可用，报告未生成。');
  };

  const openWorkspaceFor = (code: number) => {
    setUserPickedTemplate(true);
    setSelectedCode(code);
    if (code === 4 && !windowDays) setWindowDays('30');
    setShowSampleStructure(false);
    if (!tierAvailable(code, budgetTier)) setBudgetTier('标准');
    setCanvasMode('workspace');
  };

  const latestByCode = useMemo(() => {
    const map = new Map<number, ReportSummary[]>();
    reports.forEach((r) => {
      const list = map.get(r.template_code) ?? [];
      list.push(r);
      map.set(r.template_code, list);
    });
    return map;
  }, [reports]);

  // Sort left catalog so activeRole's recommended reports appear in exact priority order at top-left
  const visibleCatalog = useMemo(() => {
    const base = REPORT_CATALOG.filter((c) => group === '全部' || c.group === group);
    return [...base].sort((a, b) => {
      const ra = recommendedCodes.indexOf(a.code);
      const rb = recommendedCodes.indexOf(b.code);
      const ia = ra === -1 ? 999 : ra;
      const ib = rb === -1 ? 999 : rb;
      if (ia !== ib) return ia - ib;
      return a.code - b.code;
    });
  }, [group, recommendedCodes]);

  const activeSummary = reports.find((r) => r.report_id === activeId) ?? null;

  const handleExportCsv = () => {
    if (!detail) return;
    const blob = new Blob(['\ufeff' + reportToCsv(detail.body)], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${detail.body.title}.csv`;
    link.click();
    URL.revokeObjectURL(url);
    onToast(`已导出 CSV：《${detail.body.title}》`);
  };

  const handleCopyMarkdown = () => {
    if (!detail) return;
    const md = reportToMarkdown(detail.body);
    void navigator.clipboard?.writeText(md).catch(() => undefined);
    onToast(`已复制结构化 Markdown 摘要：《${detail.body.title}》`);
  };

  const handleCopyLink = () => {
    if (!detail) return;
    const url = `${window.location.origin}${window.location.pathname}#/reports?id=${detail.report_id}`;
    void navigator.clipboard?.writeText(url).catch(() => undefined);
    onToast('已复制报告链接，仅本工作区成员登录后可打开。');
  };

  const handleSubmitAppeal = async () => {
    if (!detail || !appealText.trim()) return;
    setAppealSubmitting(true);
    const res = await postReportAppeal(detail.report_id, appealText.trim());
    setAppealSubmitting(false);
    if (res.status === 201 && res.data) {
      onToast(`申诉${res.data.status_cn}。`);
      setAppealOpen(false);
      setAppealText('');
      return;
    }
    if (res.data?.error === 'appeal_window_closed') {
      onToast('该报告发布已超过 72 小时，申诉通道已关闭。');
      return;
    }
    if (res.kind === 'unauthorized' || res.kind === 'forbidden' || !res.live) {
      onToast(failureToastMessage(res.kind, '申诉未提交。'));
      return;
    }
    onToast('申诉未提交成功，请检查内容后重试。');
  };

  const handleInspectTheme = (themeId: string) => {
    const matched = liveFindings.find((f) => f.themeId === themeId);
    if (matched && onSelectFinding) {
      onSelectFinding(matched);
      return;
    }
    if (primaryProductId) {
      onNavigate(`/products/${primaryProductId}`);
    } else {
      onNavigate('/products');
    }
  };

  const handleHandoffAction = async (title: string, priority?: string) => {
    const matched = liveFindings.find((f) => title.includes(f.title));
    if (matched && onSelectFinding) {
      onSelectFinding(matched);
      return;
    }
    const severity = priority && /^P[0-3]$/.test(priority) ? priority : 'P2';
    const findings = detail?.body.sections.关键发现与数据口径.findings ?? [];
    const reportObjId = findings.find((f) => f.five_tuple)?.five_tuple?.object_id;
    const targetProductId =
      (reportObjId && reportObjId !== 'workspace_overall' ? reportObjId : null) ?? primaryProductId;
    if (!targetProductId) {
      onToast('当前工作区还没有监测商品，请先添加商品后再交给专家。');
      return;
    }
    const res = await postActionHandoff({
      product_id: targetProductId,
      title,
      severity,
      item_type: 'action',
    });
    if (res.duplicate) {
      onToast(res.message ?? '该议题已有进行中的交接记录，无需重复提交。');
      return;
    }
    if (res.live && res.data) {
      onDataMutated?.();
      onToast(`已交给专家，当前状态：${res.data.status_cn}。进度已同步至效果回看。`);
      return;
    }
    onToast(failureToastMessage(res.kind, '本次未能交给专家。'));
  };

  const scrollToSection = (secId: string) => {
    const el = document.getElementById(secId);
    el?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const renderBody = (body: ReportBody) => {
    const s = body.sections;
    const findings = s.关键发现与数据口径.findings.filter((f) => f.five_tuple);
    const topThemes = s.重点主题与原话.themes_by_volume.slice(0, 5);
    const riskThemes = s.重点主题与原话.themes_by_severity_rate.slice(0, 5);
    const bench = Object.entries(s.竞品与市场对照);
    return (
      <div className="stack-md">
        <nav className="report-toc no-print" aria-label="报告六段目录">
          {REPORT_SECTIONS.map((sec) => (
            <button
              key={sec.id}
              type="button"
              className="btn btn-ghost btn-sm"
              style={{ border: '1px solid var(--border-hairline)', fontSize: 12 }}
              onClick={() => scrollToSection(sec.id)}
            >
              {sec.label}
            </button>
          ))}
        </nav>

        <section id="rpt-sec-1" className="card-subtle">
          <h3 className="report-section-title">1. 结论摘要</h3>
          <p className="report-text">{s.结论摘要.summary}</p>
        </section>

        <section id="rpt-sec-2" className="card-subtle">
          <h3 className="report-section-title">2. 关键发现与数据口径</h3>
          {findings.length === 0 ? (
            <p className="muted report-text">本期没有可计数的发现。</p>
          ) : (
            <div className="stack-sm">
              {findings.map((f, i) => {
                const t = f.five_tuple!;
                const titleCn = String(f.title_cn || f.name || '').trim();
                const metricLbl = String(f.metric_label || metricLabel(t.metric_name)).trim();
                const breakdownCn = f.score_breakdown_cn ? String(f.score_breakdown_cn) : null;
                const tierCn = f.tier_cn ? String(f.tier_cn) : null;
                return (
                  <div key={i} className="card stack-xs" style={{ padding: '10px 12px' }}>
                    {(titleCn || tierCn || breakdownCn) && (
                      <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                        <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                          {titleCn && (
                            <strong style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-primary)' }}>
                              {titleCn}
                            </strong>
                          )}
                          {tierCn && <span className="badge badge-info">{tierCn}</span>}
                        </div>
                        {breakdownCn && (
                          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                            {breakdownCn}
                          </span>
                        )}
                      </div>
                    )}
                    <div className="tuple-strip">
                      <div className="tuple-item">
                        <span className="tuple-label">{metricLbl}</span>
                        <span className="tuple-value">{formatValue(t.metric_name, t.value)}</span>
                      </div>
                      <div className="tuple-item">
                        <span className="tuple-label">分子 / 分母</span>
                        <span className="tuple-value">
                          {t.numerator} / {t.denominator}
                        </span>
                      </div>
                      <div className="tuple-item">
                        <span className="tuple-label">95% 置信区间</span>
                        <span className="tuple-value">
                          {formatValue(t.metric_name, t.ci_low)} – {formatValue(t.metric_name, t.ci_high)}
                        </span>
                      </div>
                      <div className="tuple-item">
                        <span className="tuple-label">统计窗口</span>
                        <span className="tuple-value">{t.time_window ?? '全部时间'}</span>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        <section id="rpt-sec-3" className="card-subtle">
          <div className="row-between" style={{ marginBottom: 6 }}>
            <h3 className="report-section-title" style={{ margin: 0 }}>3. 重点主题与原话</h3>
            {primaryProductId && (
              <button
                type="button"
                className="btn btn-ghost btn-sm no-print"
                onClick={() => onNavigate(`/products/${primaryProductId}`)}
              >
                前往商品页核验完整主题 →
              </button>
            )}
          </div>
          <div className="grid-2">
            <div>
              <div className="report-subtitle">按提及量</div>
              {topThemes.length === 0 && <p className="muted report-text">暂无主题数据。</p>}
              <ul className="report-list">
                {topThemes.map((t) => (
                  <li key={t.theme_id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
                    <span>
                      {t.name_cn ?? '未命名主题'} · {t.volume} 条，差评 {t.negative_count} 条
                    </span>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm no-print"
                      style={{ fontSize: 11, padding: '2px 6px', minHeight: 24 }}
                      onClick={() => handleInspectTheme(t.theme_id)}
                    >
                      核验原话 →
                    </button>
                  </li>
                ))}
              </ul>
            </div>
            <div>
              <div className="report-subtitle">按差评率（占同期去重已打标样本）</div>
              <ul className="report-list">
                {riskThemes.map((t) => (
                  <li key={t.theme_id}>
                    {t.name_cn ?? '未命名主题'} · {((t.severity_rate ?? 0) * 100).toFixed(1)}%
                    {t.denominator
                      ? `（${t.negative_count}/${t.denominator}）`
                      : `（${t.negative_count}/${t.volume}）`}
                    {t.ci_low !== undefined && t.ci_high !== undefined
                      ? ` · 95% 置信区间 ${(t.ci_low * 100).toFixed(1)}%–${(t.ci_high * 100).toFixed(1)}%`
                      : ''}
                  </li>
                ))}
              </ul>
            </div>
          </div>
          {s.重点主题与原话.template_deep_module && (
            <div className="card stack-xs" data-testid="report-deep-module" style={{ marginTop: 10, padding: 12 }}>
              <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                <strong style={{ fontSize: 'var(--text-sm)' }}>
                  专项深度模块：{String(s.重点主题与原话.template_deep_module.module_title ?? '模板专项拆解')}
                </strong>
                {typeof s.重点主题与原话.template_deep_module.social_total_posts === 'number' && (
                  <span className="badge badge-info">
                    站外社区声量 {String(s.重点主题与原话.template_deep_module.social_total_posts)} 条
                  </span>
                )}
              </div>
              {Array.isArray(s.重点主题与原话.template_deep_module.brand_association_keywords) &&
                s.重点主题与原话.template_deep_module.brand_association_keywords.length > 0 && (
                  <div className="row" style={{ gap: 6, flexWrap: 'wrap', fontSize: 'var(--text-xs)' }}>
                    <span style={{ color: 'var(--ink-muted)' }}>品牌高频联想词：</span>
                    {(
                      s.重点主题与原话.template_deep_module.brand_association_keywords as {
                        theme_id?: string;
                        keyword_cn?: string;
                        term?: string;
                        positive_mentions?: number;
                        total_mentions?: number;
                        count?: number;
                      }[]
                    )
                      .map((kw, idx) => {
                        const label = (kw.keyword_cn ?? kw.term ?? '').trim();
                        const cnt = kw.positive_mentions ?? kw.total_mentions ?? kw.count;
                        if (!label) return null;
                        return (
                          <span key={`${kw.theme_id ?? label}-${idx}`} className="badge badge-neutral">
                            {label}
                            {cnt !== undefined && cnt !== null ? `（${cnt}）` : ''}
                          </span>
                        );
                      })
                      .filter(Boolean)}
                  </div>
                )}
              {Array.isArray(s.重点主题与原话.template_deep_module.controversy_topics) &&
                s.重点主题与原话.template_deep_module.controversy_topics.length > 0 && (
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    <strong>核心争议与风险聚焦：</strong>
                    {(
                      s.重点主题与原话.template_deep_module.controversy_topics as {
                        theme_name?: string;
                        topic?: string;
                        negative?: number;
                        negative_count?: number;
                        positive?: number;
                        positive_count?: number;
                      }[]
                    )
                      .map((ct) => {
                        const topicName = (ct.theme_name ?? ct.topic ?? '').trim();
                        if (!topicName) return '';
                        const negN = ct.negative ?? ct.negative_count ?? 0;
                        const posN = ct.positive ?? ct.positive_count ?? 0;
                        return `${topicName}（负 ${negN} / 正 ${posN}）`;
                      })
                      .filter(Boolean)
                      .join(' · ')}
                  </div>
                )}
              {typeof s.重点主题与原话.template_deep_module.competitor_mindshare_note === 'string' &&
                s.重点主题与原话.template_deep_module.competitor_mindshare_note && (
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    {s.重点主题与原话.template_deep_module.competitor_mindshare_note}
                  </div>
                )}
              {Array.isArray(s.重点主题与原话.template_deep_module.competitor_mindshare) &&
                s.重点主题与原话.template_deep_module.competitor_mindshare.length > 0 && (
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    <strong>站外竞品心智对比：</strong>
                    {(s.重点主题与原话.template_deep_module.competitor_mindshare as { brand?: string; mentions?: number }[])
                      .filter((cm) => Boolean(cm.brand))
                      .map((cm) => `${cm.brand}（${cm.mentions ?? 0} 次）`)
                      .join(' · ')}
                  </div>
                )}
              {Array.isArray(s.重点主题与原话.template_deep_module.sites ?? s.重点主题与原话.template_deep_module.site_rows) &&
                ((s.重点主题与原话.template_deep_module.sites ?? s.重点主题与原话.template_deep_module.site_rows) as unknown[]).length > 0 && (
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    <strong>多站点对比摘要：</strong>
                    {(
                      (s.重点主题与原话.template_deep_module.sites ??
                        s.重点主题与原话.template_deep_module.site_rows) as {
                        country_code?: string;
                        samples?: number;
                        avg_rating?: number | null;
                        negative_rate_pct?: number | null;
                        small_sample?: boolean;
                      }[]
                    )
                      .filter((sr) => Boolean(sr.country_code))
                      .slice(0, 8)
                      .map(
                        (sr) =>
                          `${sr.country_code} 站（${sr.samples ?? 0} 条${sr.avg_rating != null ? ` · ${sr.avg_rating}★` : ''}${
                            sr.negative_rate_pct != null ? ` · 差评 ${sr.negative_rate_pct}%` : sr.small_sample ? ' · 小样本' : ''
                          }）`
                      )
                      .join(' · ')}
                  </div>
                )}
              {Array.isArray(s.重点主题与原话.template_deep_module.competitor_rankings) &&
                s.重点主题与原话.template_deep_module.competitor_rankings.length > 0 && (
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    <strong>竞品公开口碑对比：</strong>
                    {(
                      s.重点主题与原话.template_deep_module.competitor_rankings as {
                        title?: string;
                        samples?: number;
                        avg_rating?: number | null;
                        negative_rate_pct?: number | null;
                      }[]
                    )
                      .filter((cr) => Boolean(cr.title))
                      .map(
                        (cr) =>
                          `${cr.title}（${cr.samples ?? 0} 条 · ${cr.avg_rating ?? '—'}★ · 差评率 ${cr.negative_rate_pct ?? 0}%）`
                      )
                      .join(' · ')}
                  </div>
                )}
              {Array.isArray(s.重点主题与原话.template_deep_module.selling_points) &&
                s.重点主题与原话.template_deep_module.selling_points.length > 0 && (
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    <strong>纯净正向卖点矩阵：</strong>
                    {(
                      s.重点主题与原话.template_deep_module.selling_points as {
                        theme_name?: string;
                        own_pos_rate_pct?: number;
                        own_pos_count?: number;
                        own_pub_labeled_n?: number;
                        comp_median_pos_pct?: number | null;
                        selling_point_badge_cn?: string;
                        comparison_text_cn?: string | null;
                      }[]
                    )
                      .filter((sp) => Boolean(sp.theme_name))
                      .map(
                        (sp) =>
                          `${sp.theme_name}${sp.selling_point_badge_cn ? `［${sp.selling_point_badge_cn}］` : ''}（本品好评 ${sp.own_pos_rate_pct ?? 0}% · ${sp.own_pos_count ?? 0}/${sp.own_pub_labeled_n ?? 0}${
                            sp.comp_median_pos_pct != null ? ` vs 竞品中位 ${sp.comp_median_pos_pct}%` : ''
                          }${sp.comparison_text_cn ? ` · ${sp.comparison_text_cn}` : ''}）`
                      )
                      .join(' · ')}
                  </div>
                )}
              {Array.isArray(s.重点主题与原话.template_deep_module.quality_themes) &&
                s.重点主题与原话.template_deep_module.quality_themes.length > 0 && (
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    <strong>核心质量缺陷与安全事件：</strong>
                    {(
                      s.重点主题与原话.template_deep_module.quality_themes as {
                        theme_name?: string;
                        is_safety?: boolean;
                        negative_count?: number;
                        rate_pct?: number;
                      }[]
                    )
                      .filter((qt) => Boolean(qt.theme_name))
                      .map(
                        (qt) =>
                          `${qt.is_safety ? '[P0] ' : ''}${qt.theme_name}（${qt.negative_count ?? 0} 条 · ${qt.rate_pct ?? 0}%）`
                      )
                      .join(' · ')}
                  </div>
                )}
              {Array.isArray(s.重点主题与原话.template_deep_module.weekly_movers) &&
                s.重点主题与原话.template_deep_module.weekly_movers.length > 0 && (
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    <strong>近期重点波动议题：</strong>
                    {(s.重点主题与原话.template_deep_module.weekly_movers as { theme_name?: string; delta_text?: string }[])
                      .filter((wm) => Boolean(wm.theme_name))
                      .map((wm) => `${wm.theme_name}（${wm.delta_text ?? ''}）`)
                      .join(' · ')}
                  </div>
                )}
              {typeof s.重点主题与原话.template_deep_module.enhancement_note === 'string' &&
                s.重点主题与原话.template_deep_module.enhancement_note && (
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    {s.重点主题与原话.template_deep_module.enhancement_note}
                  </div>
                )}
            </div>
          )}

          <div className="row-between" style={{ marginTop: 10, marginBottom: 6, flexWrap: 'wrap', gap: 6 }}>
            <div className="report-subtitle" style={{ margin: 0 }}>
              原话抽样（已脱敏，共 {s.重点主题与原话.quotes.length} 条）
            </div>
            {s.重点主题与原话.quotes.length > 15 && (
              <button
                type="button"
                className="btn btn-ghost btn-sm no-print"
                style={{ border: '1px solid var(--border-hairline)', fontSize: 11 }}
                onClick={() => setShowAllReportQuotes((v) => !v)}
              >
                {showAllReportQuotes ? '收起至前 15 条' : `展开全部 ${s.重点主题与原话.quotes.length} 条原话`}
              </button>
            )}
          </div>
          <div className="stack-sm">
            {(showAllReportQuotes ? s.重点主题与原话.quotes : s.重点主题与原话.quotes.slice(0, 15)).map((q) => {
              const isLongQuote =
                (q.content_redacted?.length ?? 0) > 160 || (q.translated_zh?.length ?? 0) > 140;
              const isExpanded = Boolean(expandedReportQuotes[q.voice_id]);
              return (
                <div key={q.voice_id} className="quote-card">
                  <div className="quote-meta">
                    <span>
                      {(q.product_label || q.product_title) && (
                        <span
                          className={`badge ${q.is_own === false ? 'badge-neutral' : 'badge-info'}`}
                          style={{ marginRight: 6, fontSize: 11 }}
                        >
                          {q.product_label || `${q.is_own === false ? '竞品' : '本品'} · ${q.product_title}`}
                        </span>
                      )}
                      <strong>{q.source_domain_cn || q.platform_label || '公开评论'}</strong>
                      {q.country_code ? ` · ${q.country_code} 站` : ''}
                      {q.lang_cn ? ` · ${q.lang_cn}` : ''}
                      {q.theme_name ? ` · ${q.theme_name}` : ''}
                    </span>
                    <span>
                      {q.rating !== null && q.rating !== undefined ? `${q.rating}★ · ` : '无星级 · '}
                      {(q.occurred_at || '').slice(0, 10)}
                    </span>
                  </div>
                  <p className={`quote-original${isLongQuote && !isExpanded ? ' quote-clamp-3' : ''}`}>
                    {q.content_redacted}
                  </p>
                  {q.translated_zh && q.translated_zh !== q.content_redacted && (
                    <p className={`quote-zh${isLongQuote && !isExpanded ? ' quote-clamp-3' : ''}`}>
                      <span style={{ color: 'var(--ink-muted)', marginRight: 6 }}>[中文对照]</span>
                      {q.translated_zh}
                    </p>
                  )}
                  {isLongQuote && (
                    <div style={{ marginTop: 4 }}>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm no-print"
                        style={{ padding: '2px 6px', fontSize: 11, minHeight: 26 }}
                        onClick={() =>
                          setExpandedReportQuotes((prev) => ({
                            ...prev,
                            [q.voice_id]: !prev[q.voice_id],
                          }))
                        }
                      >
                        {isExpanded ? '收起全文' : '展开全文'}
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>

        <section id="rpt-sec-4" className="card-subtle">
          <h3 className="report-section-title">4. 竞品与市场对照</h3>
          {bench.length === 0 ? (
            <p className="muted report-text">本期没有竞品对照数据。</p>
          ) : (
            <div className="tuple-strip">
              {bench.map(([k, v]) => (
                <div key={k} className="tuple-item">
                  <span className="tuple-label">{k}</span>
                  <span className="tuple-value">{v ?? '暂无'}</span>
                </div>
              ))}
            </div>
          )}
        </section>

        <section id="rpt-sec-5" className="card-subtle">
          <h3 className="report-section-title">5. 建议动作包</h3>
          {s.建议动作包.actions.length === 0 ? (
            <p className="muted report-text">本期没有建议动作。</p>
          ) : (
            <div className="stack-sm">
              {s.建议动作包.actions.map((a) => (
                <div key={a.title} className="row-between report-action">
                  <div>
                    <span className="badge badge-warning" style={{ marginRight: 8 }}>
                      优先级 {a.priority ?? 'P2'}
                    </span>
                    <span className="report-text">{a.title}</span>
                    {(a.handoff_target || (a.target_owner && OWNER_LABELS[a.target_owner])) && (
                      <span className="muted" style={{ marginLeft: 8, fontSize: 'var(--text-xs)' }}>
                        推荐交给：{a.handoff_target || (a.target_owner ? OWNER_LABELS[a.target_owner] : '')}
                      </span>
                    )}
                  </div>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm no-print"
                    aria-label={`核验并交给专家：${a.title}`}
                    onClick={() => void handleHandoffAction(a.title, a.priority)}
                  >
                    核验并交给专家 →
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        <section id="rpt-sec-6" className="card-subtle">
          <h3 className="report-section-title">6. 口径与局限声明</h3>
          <ul className="report-list">
            {s.口径与局限声明.disclaimers.map((d) => (
              <li key={d}>{d}</li>
            ))}
          </ul>
          {s.口径与局限声明.self_checks_v12 && s.口径与局限声明.self_checks_v12.length > 0 && (
            <div style={{ marginTop: 10, paddingTop: 10, borderTop: '1px solid var(--border-hairline)' }} data-testid="report-self-checks-receipt">
              <div className="row" style={{ gap: 6, marginBottom: 6 }}>
                <span className="badge badge-success">
                  发布前 {s.口径与局限声明.self_checks_v12.filter((c) => c.passed).length} / {s.口径与局限声明.self_checks_v12.length} 项机器自检已通过
                </span>
              </div>
              <ul className="report-list" style={{ fontSize: 'var(--text-xs)' }}>
                {s.口径与局限声明.self_checks_v12.map((chk) => (
                  <li key={chk.id}>
                    <strong>{chk.passed ? '✓' : '✗'} {chk.name_cn}</strong>：{chk.detail}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      </div>
    );
  };

  const readinessBadgeClass = (status: string) =>
    status === 'ready' ? 'badge-success' : status === 'partial' ? 'badge-warning' : 'badge-neutral';

  const connectorFocusForTemplate = (code: number) =>
    code === 8 ? '/connectors?focus=ai_visibility' : '/connectors?focus=extensible';

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <div className="row" style={{ gap: 8, marginBottom: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('/workbench')}>
              ← 返回总览
            </button>
            {onRoleChange && <RoleLensSwitcher activeRole={activeRole} onChange={onRoleChange} />}
          </div>
          <h1 className="page-title">报告中心</h1>
          <p className="page-subtitle">
            8 类标准报告按 4 组管理，依据数据源就绪度与角色受众生成结构化分析，支持一键复制 Markdown 摘要及导出 CSV / PDF。
          </p>
        </div>
        {/* Single clear toggle ONLY when user is reading a published report (zero duplicate buttons on cold start) */}
        {canvasMode === 'reader' && (
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => setCanvasMode('workspace')}
          >
            新建深度报告
          </button>
        )}
      </div>

      <DataLineageBar
        lineage={templatesRes.state === 'ready' ? templatesRes.data.data_lineage : overviewData?.data_lineage}
      />

      <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }} role="group" aria-label="报告分组">
          {(['全部', ...REPORT_GROUPS] as const).map((g) => (
            <button
              key={g}
              type="button"
              aria-pressed={group === g}
              className={`btn btn-sm ${group === g ? 'btn-primary' : 'btn-secondary'}`}
              onClick={() => setGroup(g)}
            >
              {g}
            </button>
          ))}
        </div>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          {subscriptionName && <span className="badge badge-neutral">当前订阅：{subscriptionName}</span>}
          {savedSnippets.length > 0 && (
            <span className="badge badge-info" data-testid="reports-saved-snippets-badge">
              已收集查数素材 {savedSnippets.length} 条
            </span>
          )}
        </div>
      </div>

      {listState === 'failed' && (
        <FailureState kind={listFailure} what="报告列表" onRetry={() => void loadList()} variant="bar" />
      )}

      <div className="overview-grid" style={{ gridTemplateColumns: '360px minmax(0, 1fr)' }}>
        {/* Left Catalog: 8 templates with real readiness badges & role recommendations */}
        <section className="stack-sm" aria-label="报告目录">
          {listState === 'loading' && <StateView kind="loading" skeletonRows={5} loadingLabel="正在读取报告…" />}
          {listState === 'ready' &&
            visibleCatalog.map((c) => {
              const list = latestByCode.get(c.code) ?? [];
              const rd = readinessOf(c.code);
              const isRec = recommendedCodes.includes(c.code);
              const isSelectedTpl = canvasMode === 'workspace' && selectedCode === c.code;
              return (
                <div
                  key={c.code}
                  className="card stack-xs"
                  data-template-code={c.code}
                  data-readiness={rd.status}
                  style={{
                    padding: 14,
                    borderColor: isSelectedTpl ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                    background: isSelectedTpl ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                  }}
                >
                  <div className="row-between" style={{ gap: 6, flexWrap: 'wrap' }}>
                    <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
                      <span className="badge badge-neutral">{c.group}</span>
                      {isRec && <span className="badge badge-info">推荐 · {activeRole}</span>}
                      {rd.isCalibrated && rd.status !== 'blocked' && (
                        <span className="badge badge-warning">预览数据</span>
                      )}
                    </div>
                    <span className={`badge ${readinessBadgeClass(rd.status)}`}>{rd.label}</span>
                  </div>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{
                      justifyContent: 'flex-start',
                      textAlign: 'left',
                      padding: '2px 0',
                      fontWeight: 700,
                      fontSize: 'var(--text-sm)',
                      color: 'var(--ink-primary)',
                      whiteSpace: 'normal',
                    }}
                    onClick={() => openWorkspaceFor(c.code)}
                  >
                    {c.title}
                  </button>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>{c.scope}</div>

                  {list.length > 0 ? (
                    <div className="stack-xs" style={{ marginTop: 4 }}>
                      {list.slice(0, 2).map((r) => {
                        const selected = canvasMode === 'reader' && r.report_id === activeId;
                        return (
                          <button
                            key={r.report_id}
                            type="button"
                            className="btn btn-secondary btn-sm"
                            aria-pressed={selected}
                            style={{
                              justifyContent: 'space-between',
                              borderColor: selected ? 'var(--chart-blue-1)' : undefined,
                              background: selected ? 'var(--bg-subtle-blue)' : undefined,
                            }}
                            onClick={() => {
                              setActiveId(r.report_id);
                              setCanvasMode('reader');
                              window.history.replaceState(null, '', `#/reports?id=${r.report_id}`);
                            }}
                          >
                            <span>查看第 {r.version} 版</span>
                            <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{formatTime(r.created_at)}</span>
                          </button>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="row-between" style={{ marginTop: 4, gap: 6 }}>
                      <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                        {rd.status === 'blocked' ? '未接入所需数据源' : '点击配置并生成'}
                      </span>
                      {rd.status === 'blocked' ? (
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          style={{ border: '1px solid var(--border-hairline)', fontSize: 11 }}
                          onClick={() => openWorkspaceFor(c.code)}
                        >
                          查看示例结构
                        </button>
                      ) : (
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          style={{ fontSize: 11 }}
                          aria-label={`${rd.status === 'partial' ? '配置已有维度' : '配置生成'}：${c.title}`}
                          onClick={() => openWorkspaceFor(c.code)}
                        >
                          {rd.status === 'partial' ? '配置已有维度' : '配置生成'}
                        </button>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
        </section>

        {/* Right 65% Main Canvas: Template Workspace (cold start / configuring) OR Published Report Reader */}
        <article className="card stack-md" aria-label={canvasMode === 'workspace' ? '报告模板工作台' : '报告正文'}>
          {canvasMode === 'workspace' ? (
            <div className="stack-md" data-testid="report-template-workspace">
              <div
                className="row-between"
                style={{ borderBottom: '1px solid var(--border-hairline)', paddingBottom: 12, flexWrap: 'wrap', gap: 10 }}
              >
                <div>
                  <div className="row" style={{ gap: 6, marginBottom: 6, flexWrap: 'wrap' }}>
                    <span className="badge badge-neutral">{selectedTemplate.group}</span>
                    <span className={`badge ${readinessBadgeClass(selectedReadiness.status)}`} data-testid="workspace-readiness-badge">
                      {selectedReadiness.label}
                    </span>
                    {selectedReadiness.isCalibrated && selectedReadiness.status !== 'blocked' && (
                      <span className="badge badge-warning">预览数据</span>
                    )}
                    {recommendedCodes.includes(selectedCode) && (
                      <span className="badge badge-info">{activeRole}视角推荐报告</span>
                    )}
                    {firstReportFree && selectedReadiness.status !== 'blocked' && (
                      <span className="badge badge-success">试用首份免扣点数</span>
                    )}
                  </div>
                  <h2 style={{ margin: 0, fontSize: 'var(--text-lg)' }}>《{selectedTemplate.title}》</h2>
                  <p className="page-subtitle" style={{ marginTop: 4 }}>
                    {selectedTemplate.scope}
                  </p>
                </div>
                {reports.length > 0 && activeId && (
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => setCanvasMode('reader')}
                  >
                    返回已生成报告
                  </button>
                )}
              </div>

              {/* Readiness Checklist Box */}
              <div
                className="card-subtle stack-xs"
                style={{
                  padding: 12,
                  borderLeft: `4px solid ${
                    selectedReadiness.status === 'ready'
                      ? 'var(--status-success)'
                      : selectedReadiness.status === 'partial'
                        ? 'var(--status-warning)'
                        : 'var(--border-strong)'
                  }`,
                }}
              >
                <strong style={{ fontSize: 'var(--text-sm)' }}>数据就绪检查</strong>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                  {selectedReadiness.note}
                </div>
                {selectedReadiness.missing.length > 0 && (
                  <div className="row" style={{ gap: 6, flexWrap: 'wrap', marginTop: 4 }}>
                    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>待补齐数据源：</span>
                    {selectedReadiness.missing.map((m) => (
                      <span key={m} className="badge badge-neutral">
                        {m}
                      </span>
                    ))}
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      style={{ color: 'var(--brand-primary)', minHeight: 24, padding: '2px 6px' }}
                      onClick={() => onNavigate(connectorFocusForTemplate(selectedCode))}
                    >
                      去数据源开通 →
                    </button>
                  </div>
                )}
              </div>

              {/* Template 6-Section Outline Preview */}
              <div className="card-subtle stack-xs" style={{ padding: 12 }}>
                <strong style={{ fontSize: 'var(--text-sm)' }}>报告大纲结构（6 段固定框架）</strong>
                <ol style={{ margin: '4px 0 0', paddingLeft: 18, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '4px 16px' }}>
                  {(TEMPLATE_OUTLINES[selectedCode] ?? TEMPLATE_OUTLINES[1]).map((sec) => (
                    <li key={sec}>{sec}</li>
                  ))}
                </ol>
              </div>

              {/* Blocked Template Path: NO generate button — only Sample Preview & Go to Connectors */}
              {selectedReadiness.status === 'blocked' ? (
                <div className="stack-md" data-testid="report-blocked-panel">
                  <div className="row" style={{ gap: 10, flexWrap: 'wrap' }}>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => onNavigate(connectorFocusForTemplate(selectedCode))}
                    >
                      去数据源开通 →
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      aria-expanded={showSampleStructure}
                      onClick={() => setShowSampleStructure((v) => !v)}
                    >
                      {showSampleStructure ? '收起示例结构预览' : '查看示例结构'}
                    </button>
                  </div>
                  {showSampleStructure && (
                    <div className="card-subtle stack-sm" role="note" style={{ padding: 12 }}>
                      <div className="row-between">
                        <strong style={{ fontSize: 'var(--text-sm)' }}>《{selectedTemplate.title}》示例结构预览</strong>
                        <span className="sample-note">示例结构 · 非本店数据</span>
                      </div>
                      <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                        开通对应数据源并入库真实样本后，本报告将自动填充量化五元组（数值、分子分母、95% 置信区间、统计窗口与对比基准）、脱敏原话抽样及可交接专家动作包；未接入前不生成虚构数据。
                      </p>
                    </div>
                  )}
                </div>
              ) : (
                <>
                  {/* Audience + Data Scope Configuration */}
                  <div className="card-subtle stack-sm" style={{ padding: 12 }} data-testid="report-audience-config">
                    <div className="slice-filter-group">
                      <span className="slice-filter-label">报告受众视角</span>
                      <div className="segmented" role="group" aria-label="报告受众视角">
                        {ROLES.map((r) => (
                          <button
                            key={r}
                            type="button"
                            aria-pressed={reportRole === r}
                            className={`segmented-btn ${reportRole === r ? 'active' : ''}`}
                            onClick={() => setReportRole(r)}
                          >
                            {ROLE_REPORT_LABELS[r]}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
                      <label className="slice-filter-group">
                        <span className="slice-filter-label">时间窗</span>
                        <select
                          className="slice-select"
                          aria-label="报告时间窗"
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
                        <span className="slice-filter-label">站点</span>
                        <select
                          className="slice-select"
                          aria-label="报告站点范围"
                          value={country}
                          onChange={(e) => setCountry(e.target.value)}
                        >
                          <option value="">全部站点</option>
                          {(overviewData?.available_filters?.countries ?? ['US', 'DE', 'JP']).map((c) => (
                            <option key={c} value={c}>
                              {c} 站
                            </option>
                          ))}
                        </select>
                      </label>
                      <label className="slice-filter-group">
                        <span className="slice-filter-label">渠道</span>
                        <select
                          className="slice-select"
                          aria-label="报告渠道范围"
                          value={sourceDomain}
                          onChange={(e) => setSourceDomain(e.target.value)}
                        >
                          <option value="">全部渠道</option>
                          <option value="review">公开评论</option>
                          <option value="private_all">全部私有渠道</option>
                          <option value="return">退货原因</option>
                          <option value="service_ticket">客服工单</option>
                          <option value="buyer_message">买家消息</option>
                        </select>
                      </label>
                      <label className="check-label" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                        <input
                          type="checkbox"
                          checked={includeUnconnectedPlan}
                          onChange={(e) => setIncludeUnconnectedPlan(e.target.checked)}
                          style={{ accentColor: 'var(--chart-blue-1)', width: 24, height: 24 }}
                        />
                        <span>附带待接入场景说明（与已验证数据隔离）</span>
                      </label>
                    </div>
                    {overviewData?.data_freshness?.is_stale && (
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--status-warning)' }}>
                        新鲜度提示：部分私有渠道存在滞后，生成的报告将在「口径与局限声明」中自动标注滞后状态。
                      </div>
                    )}
                  </div>

                  {/* Always-visible Saved Query Snippets Slot in Right Workspace */}
                  <div
                    className="card-subtle stack-xs"
                    data-testid="reports-saved-snippets"
                    style={{
                      padding: '10px 14px',
                      borderLeft: savedSnippets.length > 0 ? '4px solid var(--brand-primary)' : '4px solid var(--border-strong)',
                    }}
                  >
                    <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
                      <strong
                        style={{
                          fontSize: 'var(--text-xs)',
                          color: savedSnippets.length > 0 ? 'var(--chart-blue-6)' : 'var(--ink-primary)',
                        }}
                      >
                        {savedSnippets.length > 0
                          ? `已存查数素材（已勾选 ${checkedSnippets.length} / ${savedSnippets.length} 条导入本次报告）`
                          : '已存查数素材（0 条）'}
                      </strong>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        style={{ color: 'var(--brand-primary)', minHeight: 24, padding: '2px 6px' }}
                        onClick={() => onNavigate('/workbench/new')}
                      >
                        {savedSnippets.length > 0 ? '去查数补充素材 →' : '去查数收集素材 →'}
                      </button>
                    </div>
                    {savedSnippets.length === 0 ? (
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                        在「查数」保存关键结论与脱敏原话后，可在此一键勾选并写入报告口径与参考声明。
                      </div>
                    ) : (
                      <div className="stack-xs" data-testid="report-snippet-selector">
                        {savedSnippets.map((sn) => {
                          const checked = selectedSnippetIds[sn.id] !== false;
                          return (
                            <div
                              key={sn.id}
                              className="row-between"
                              style={{ gap: 8, fontSize: 'var(--text-xs)', padding: '4px 0' }}
                            >
                              <label className="check-label" style={{ gap: 8, flex: 1 }}>
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  onChange={(e) =>
                                    setSelectedSnippetIds((prev) => ({ ...prev, [sn.id]: e.target.checked }))
                                  }
                                  style={{ accentColor: 'var(--chart-blue-1)', width: 24, height: 24 }}
                                />
                                <span>
                                  <strong>{sn.title}</strong>（{sn.sampleCount} 条 · {sn.scope}）
                                </span>
                              </label>
                              {onRemoveSnippet && (
                                <button
                                  type="button"
                                  className="btn btn-ghost btn-sm"
                                  aria-label={`移除素材：${sn.title}`}
                                  onClick={() => onRemoveSnippet(sn.id)}
                                  style={{ fontSize: 11, minHeight: 24, padding: '2px 6px' }}
                                >
                                  移除
                                </button>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* Budget Tier Selection */}
                  <div className="stack-xs">
                    <div style={{ fontSize: 'var(--text-xs)', fontWeight: 700, color: 'var(--ink-secondary)' }}>
                      分析深度档位与计费说明
                    </div>
                    <div className="grid-3" data-testid="report-tier-selector">
                      {BUDGET_TIERS.map((tier) => {
                        const available = tierAvailable(selectedCode, tier.id);
                        const selected = budgetTier === tier.id;
                        return (
                          <button
                            key={tier.id}
                            type="button"
                            disabled={!available || generating}
                            aria-pressed={selected}
                            className="card card-clickable card-button"
                            style={{
                              padding: 12,
                              opacity: available ? 1 : 0.55,
                              borderColor: selected ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                              background: selected ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                            }}
                            onClick={() => setBudgetTier(tier.id)}
                          >
                            <div className="row-between" style={{ marginBottom: 4 }}>
                              <strong style={{ fontSize: 'var(--text-sm)' }}>{tier.id}档</strong>
                              <span className="badge badge-neutral">{tier.eta}</span>
                            </div>
                            <div style={{ fontSize: 11, color: 'var(--ink-secondary)', marginBottom: 6 }}>
                              {tier.sampleScope} · {tier.quoteCap}
                            </div>
                            <div style={{ fontSize: 11, color: 'var(--chart-blue-6)', fontWeight: 600 }}>
                              {available ? formatBillingLabel(selectedCode, tier.id) : '本报告不提供此档位'}
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  {generating && (
                    <StateView
                      kind="computing"
                      variant="bar"
                      title={`正在生成《${selectedTemplate.title}》（${selectedBudget.id}档，${selectedBudget.eta}）`}
                      message="六段报告逐段计算并执行数据自检，完成后自动打开正文。"
                      progress={{ done: 0, total: 1, unit: '份报告' }}
                    />
                  )}

                  {generateFailure && (
                    <FailureState
                      kind={generateFailure}
                      what={`生成《${selectedTemplate.title}》`}
                      onRetry={() => void handleGenerate()}
                      variant="bar"
                    />
                  )}

                  <div className="row-between" style={{ flexWrap: 'wrap', gap: 10, paddingTop: 4 }}>
                    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                      已选：<strong>《{selectedTemplate.title}》</strong> · {ROLE_REPORT_LABELS[reportRole]} · {selectedBudget.id}档 ·{' '}
                      {formatBillingLabel(selectedCode, budgetTier)}
                    </span>
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={generating || !tierAvailable(selectedCode, budgetTier)}
                      onClick={() => void handleGenerate()}
                    >
                      {generating ? '生成中…' : '确认规划并生成报告'}
                    </button>
                  </div>
                </>
              )}
            </div>
          ) : (
            <>
              {detailState === 'loading' && <StateView kind="loading" skeletonRows={8} loadingLabel="正在读取报告正文…" />}
              {detailState === 'failed' && (
                <FailureState kind={detailFailure} what="报告正文" onRetry={() => setDetailNonce((n) => n + 1)} />
              )}
              {detailState === 'missing' && (
                <StateView
                  kind="empty"
                  title="没有找到这份报告"
                  message="它可能已被删除或链接有误。可以从左侧选择其他模板重新配置生成。"
                  actionLabel="返回报告配置工作台"
                  onAction={() => setCanvasMode('workspace')}
                />
              )}
              {detailState === 'empty' && listState !== 'failed' && (
                <StateView
                  kind="empty"
                  title="请从左侧选择一份报告或模板"
                  message="点击左侧任意已生成报告查看正文，或切换到报告配置工作台生成新报告。"
                  actionLabel="打开报告配置工作台"
                  onAction={() => setCanvasMode('workspace')}
                />
              )}
              {detailState === 'ready' && detail && (
                <>
                  <div
                    className="row-between"
                    style={{
                      alignItems: 'flex-start',
                      borderBottom: '1px solid var(--border-hairline)',
                      paddingBottom: 14,
                      flexWrap: 'wrap',
                      gap: 10,
                    }}
                  >
                    <div>
                      <div className="row" style={{ gap: 8, marginBottom: 6 }}>
                        <span className="badge badge-info">{catalogItem(detail.template_code).group}</span>
                        <span className="badge badge-neutral">
                          {detail.publish_status === 'published' ? '已发布' : '未发布'}
                        </span>
                        {activeSummary && (
                          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                            生成于 {formatTime(activeSummary.created_at)}
                          </span>
                        )}
                      </div>
                      <h2 style={{ margin: 0, fontSize: 'var(--text-lg)' }}>{detail.body.title}</h2>
                    </div>
                    <div className="row no-print" style={{ gap: 6, flexWrap: 'wrap' }}>
                      <button type="button" className="btn btn-secondary btn-sm" onClick={handleCopyMarkdown}>
                        复制 Markdown 摘要
                      </button>
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => window.print()}>
                        导出 PDF
                      </button>
                      <button type="button" className="btn btn-secondary btn-sm" onClick={handleExportCsv}>
                        导出 CSV
                      </button>
                      <button type="button" className="btn btn-secondary btn-sm" onClick={handleCopyLink}>
                        复制链接
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger-outline btn-sm"
                        title="报告发布后 72 小时内如对数据口径或样本归类有疑问，可提交人工复核"
                        onClick={() => {
                          setAppealOpen(true);
                          setAppealText('');
                        }}
                      >
                        数据异议申诉
                      </button>
                    </div>
                  </div>
                  {/* Always-accessible Saved Query Snippets Entry Bar even in Reader mode */}
                  <div
                    className="card-subtle row-between no-print"
                    data-testid="reports-saved-snippets-bar"
                    style={{ padding: '8px 12px', gap: 8, flexWrap: 'wrap' }}
                  >
                    <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                      <strong>查数素材勾选池：</strong>
                      {savedSnippets.length > 0
                        ? `已存 ${savedSnippets.length} 条查数素材，可带入新报告配置`
                        : '当前 0 条已存素材；可在「查数」保存原话片段后一键带入新报告'}
                    </span>
                    <div className="row" style={{ gap: 6 }}>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        style={{ color: 'var(--brand-primary)', minHeight: 24, padding: '2px 8px' }}
                        onClick={() => onNavigate('/workbench/new')}
                      >
                        去查数收集素材 →
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        style={{ minHeight: 24, padding: '2px 8px' }}
                        onClick={() => setCanvasMode('workspace')}
                      >
                        {savedSnippets.length > 0 ? '勾选并生成新报告' : '打开报告配置'}
                      </button>
                    </div>
                  </div>
                  {renderBody(detail.body)}
                </>
              )}
            </>
          )}
        </article>
      </div>

      {appealOpen && detail && (
        <Dialog onClose={() => setAppealOpen(false)} labelledBy="appeal-title">
          <div className="drawer-header">
            <div>
              <h2 className="section-title" id="appeal-title">
                提交数据异议申诉
              </h2>
              <p className="page-subtitle">针对《{detail.body.title}》，发布后 72 小时内可申请数据口径复核</p>
            </div>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAppealOpen(false)} aria-label="关闭申诉（Esc）">
              关闭
            </button>
          </div>
          <div className="drawer-body stack-sm">
            <label htmlFor="appeal-text" style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>
              请描述有疑问的指标或样本归类：
            </label>
            <textarea
              id="appeal-text"
              rows={4}
              value={appealText}
              onChange={(e) => setAppealText(e.target.value)}
              placeholder="例如：某站点旧批次已下架或存在异常数据，请核查口径后重新核算"
              style={{
                width: '100%',
                padding: 10,
                borderRadius: 'var(--radius-sm)',
                border: '1px solid var(--border-control)',
                resize: 'vertical',
              }}
            />
          </div>
          <div className="drawer-footer">
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
              申诉内容会先脱敏再保存，1 个工作日内反馈复核结果
            </span>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!appealText.trim() || appealSubmitting}
              onClick={() => void handleSubmitAppeal()}
            >
              {appealSubmitting ? '提交中…' : '提交申诉'}
            </button>
          </div>
        </Dialog>
      )}
    </div>
  );
};
