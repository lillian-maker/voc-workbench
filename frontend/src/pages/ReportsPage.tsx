import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  FailureKind,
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
} from '../api/client';
import { parseHashSearchParams } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { catalogItem, REPORT_CATALOG, REPORT_GROUPS, ReportGroup } from '../data/reportCatalog';
import { findingFromApi } from '../data/findings';
import { fmtNps } from '../data/format';
import { FindingItem, RolePerspective, ROLES } from '../data/mockData';
import { Dialog } from '../components/Dialog';
import { FailureState, failureToastMessage, StateView } from '../components/StateView';
import { announce } from '../a11y/announce';

interface Props {
  routeSearch?: string;
  refreshVersion?: number;
  activeRole?: RolePerspective;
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

const BUDGET_TIERS: {
  id: ReportTier;
  sampleScope: string;
  eta: string;
  desc: string;
  quoteCap: string;
}[] = [
  {
    id: '标准',
    sampleScope: '近 30 天本品与竞品全部声音',
    eta: '约 3 分钟',
    desc: '适合周会与月度例行查看，附分子分母、95% 置信区间与原话抽样。',
    quoteCap: '最多引用 15 条原话',
  },
  {
    id: '深度',
    sampleScope: '近 90 天，加深 1+10 竞品对照',
    eta: '约 8 分钟',
    desc: '主题细分到子问题，竞品逐个对照。',
    quoteCap: '最多引用 40 条原话',
  },
  {
    id: '全量',
    sampleScope: '近 180 天跨平台，联合退货表与工单表',
    eta: '约 15 分钟',
    desc: '做根因归因与批次排查。',
    quoteCap: '最多引用 100 条原话',
  },
];

const METRIC_LABELS: Record<string, string> = {
  calibrated_nps: '推荐意愿（估算）',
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
  if (/primary_rate$/.test(name)) return '差评占比';
  if (/sample_rate$/.test(name)) return '样本覆盖率';
  return '核心指标';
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
      rows.push([
        '关键发现',
        `${metricLabel(t.metric_name)} ${formatValue(t.metric_name, t.value)}（${t.numerator}/${t.denominator}，95% 置信区间 ${formatValue(t.metric_name, t.ci_low)}–${formatValue(t.metric_name, t.ci_high)}）`,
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
      lines.push(
        `- ${metricLabel(t.metric_name)}：${formatValue(t.metric_name, t.value)}（${t.numerator}/${t.denominator}，95% 置信区间 ${formatValue(t.metric_name, t.ci_low)}–${formatValue(t.metric_name, t.ci_high)}）`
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
  savedSnippets = [],
  onRemoveSnippet,
  onSelectFinding,
  onDataMutated,
  onToast,
  onNavigate,
}) => {
  const hashParams = useMemo(() => parseHashSearchParams(routeSearch), [routeSearch]);
  const initialTplParam = Number(readHashParam('template'));
  const initialTemplate = REPORT_CATALOG.some((c) => c.code === initialTplParam) ? initialTplParam : 1;
  const openGeneratorOnMount = Boolean(readHashParam('new') === '1' || readHashParam('template'));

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

  // Structured generator options (inherits global role + optional query context)
  const [generatorOpen, setGeneratorOpen] = useState<boolean>(openGeneratorOnMount);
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
  const [generating, setGenerating] = useState(false);
  const [generateFailure, setGenerateFailure] = useState<FailureKind | null>(null);
  const [templatesRes, reloadTemplates] = useResource(getReportTemplates, [refreshVersion]);
  const [overviewRes] = useResource(() => getOverview({ all: true }), [refreshVersion]);

  useEffect(() => {
    const paramRole = hashParams.get('role');
    if (!paramRole) setReportRole(activeRole);
  }, [activeRole, hashParams]);

  const overviewData = overviewRes.state === 'ready' ? overviewRes.data : null;
  const primaryProductId = overviewData?.primary_product_id ?? null;
  const liveFindings = useMemo<FindingItem[]>(
    () => (overviewData?.findings ? overviewData.findings.map(findingFromApi) : []),
    [overviewData?.findings]
  );

  const tierInfo = templatesRes.state === 'ready' ? templatesRes.data.templates : null;
  const firstReportFree = templatesRes.state === 'ready' ? Boolean(templatesRes.data.first_report_free_available) : false;
  const subscriptionName = templatesRes.state === 'ready' ? templatesRes.data.subscription_name_cn : undefined;
  const selectedTemplate = catalogItem(selectedCode);
  const selectedBudget = BUDGET_TIERS.find((b) => b.id === budgetTier) ?? BUDGET_TIERS[0];

  const findTierQuote = (code: number, tier: ReportTier) => {
    const info = tierInfo?.find((t) => t.template_code === code);
    return info?.tiers.find((t) => t.tier === tier);
  };

  const tierAvailable = (code: number, tier: ReportTier): boolean => {
    const q = findTierQuote(code, tier);
    return q ? q.available : true;
  };

  const formatBillingLabel = (code: number, tier: ReportTier): string => {
    const q = findTierQuote(code, tier);
    if (!q) return '按价目表计费，超预算不扣费';
    if (q.is_first_free) return '首份报告免费（0 点）';
    if (q.pricing_pending_t1 || (q.catalog_credits_price ?? 0) === 0) {
      return '按价目表计 0 点（正式定价待定，超预算不扣费）';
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
    } else {
      setActiveId((cur) => cur ?? res.data?.reports[0]?.report_id ?? null);
    }
  }, []);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  useEffect(() => {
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

  const handleGenerate = async () => {
    setGenerating(true);
    setGenerateFailure(null);
    const res = await postGenerateReport(selectedCode, budgetTier, {
      role_lens: reportRole,
      window_days: windowDays ? Number(windowDays) : null,
      country: country || null,
      source_domain: sourceDomain || null,
      include_unconnected_plan: includeUnconnectedPlan,
      saved_snippets: savedSnippets.map((s) => ({ title: s.title, summary: s.summary })),
    });
    setGenerating(false);
    if (res.status === 200 && res.data) {
      const freeNote = res.data.budget?.is_first_free ? '（已享首份免费）' : '';
      onToast(`《${res.data.template_name_cn}》（${ROLE_REPORT_LABELS[reportRole]}）已生成并发布${freeNote}。`);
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
      onToast('数据自检未通过，报告未发布。请补充数据后重试。');
      return;
    }
    if (res.kind === 'unauthorized' || res.kind === 'forbidden') {
      setGenerateFailure(res.kind);
      return;
    }
    if (!res.live) setGenerateFailure('server_error');
    onToast(res.live ? '报告生成失败，请稍后重试。' : '服务暂不可用，报告未生成。');
  };

  const openGeneratorFor = (code: number) => {
    setSelectedCode(code);
    if (!tierAvailable(code, budgetTier)) setBudgetTier('标准');
    setGeneratorOpen(true);
    window.scrollTo({ top: 0, behavior: 'smooth' });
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

  const visibleCatalog = REPORT_CATALOG.filter((c) => group === '全部' || c.group === group);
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
    // Prefer opening unified Module A1 FindingDrawer when the action matches a live workspace finding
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
                return (
                  <div key={i} className="tuple-strip">
                    <div className="tuple-item">
                      <span className="tuple-label">{metricLabel(t.metric_name)}</span>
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
                      <span className="tuple-value">{t.time_window ?? '近 30 天'}</span>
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
              <div className="report-subtitle">按差评率</div>
              <ul className="report-list">
                {riskThemes.map((t) => (
                  <li key={t.theme_id}>
                    {t.name_cn ?? '未命名主题'} · {((t.severity_rate ?? 0) * 100).toFixed(1)}%
                    {t.ci_low !== undefined && t.ci_high !== undefined
                      ? `（95% 置信区间 ${(t.ci_low * 100).toFixed(1)}%–${(t.ci_high * 100).toFixed(1)}%）`
                      : ''}
                  </li>
                ))}
              </ul>
            </div>
          </div>
          <div className="report-subtitle" style={{ marginTop: 10 }}>
            原话抽样（已脱敏，{s.重点主题与原话.quotes.length} 条）
          </div>
          <div className="stack-sm">
            {s.重点主题与原话.quotes.slice(0, 6).map((q) => (
              <div key={q.voice_id} className="quote-card">
                <p className="quote-original">{q.content_redacted}</p>
              </div>
            ))}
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
                    {a.target_owner && OWNER_LABELS[a.target_owner] && (
                      <span className="muted" style={{ marginLeft: 8, fontSize: 'var(--text-xs)' }}>
                        建议负责：{OWNER_LABELS[a.target_owner]}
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
        </section>
      </div>
    );
  };

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">报告中心</h1>
          <p className="page-subtitle">
            8 类标准报告按 4 组管理，支持按 5 角色受众视角与数据范围生成，严格复用总览统一口径，支持一键复制 Markdown 摘要、导出 CSV/PDF 与 72 小时申诉。
          </p>
        </div>
        <button
          type="button"
          className="btn btn-primary"
          aria-expanded={generatorOpen}
          onClick={() => setGeneratorOpen((v) => !v)}
        >
          {generatorOpen ? '收起新建报告面板' : '新建深度报告'}
        </button>
      </div>

      {/* Saved query snippets banner */}
      {savedSnippets.length > 0 && (
        <div
          className="card-subtle stack-xs"
          data-testid="reports-saved-snippets"
          style={{ padding: '10px 14px', borderLeft: '4px solid var(--brand-primary)' }}
        >
          <div className="row-between" style={{ gap: 8, flexWrap: 'wrap' }}>
            <strong style={{ fontSize: 'var(--text-xs)', color: 'var(--chart-blue-6)' }}>
              已从「查数」保存 {savedSnippets.length} 条报告素材（新建报告时将自动写入报告口径与参考声明）
            </strong>
            {!generatorOpen && (
              <button type="button" className="btn btn-primary btn-sm" onClick={() => setGeneratorOpen(true)}>
                立即带入生成报告 →
              </button>
            )}
          </div>
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            {savedSnippets.map((sn) => (
              <span key={sn.id} className="badge badge-info" style={{ gap: 6 }}>
                <span>
                  {sn.title}（{sn.sampleCount} 条）
                </span>
                {onRemoveSnippet && (
                  <button
                    type="button"
                    aria-label={`移除素材：${sn.title}`}
                    onClick={() => onRemoveSnippet(sn.id)}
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
                )}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Streamlined 2-Step Role-Aware Report Generator */}
      {generatorOpen && (
        <section className="card stack-md" aria-label="新建深度报告" style={{ borderColor: 'var(--chart-blue-3)' }}>
          <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
            <div>
              <h2 className="section-title">2 步生成标准深度报告</h2>
              <p className="page-subtitle">
                选报告模板、受众视角与数据范围后直接生成，系统自动完成数据自检与脱敏发布；超预算上限或未通过自检严格不扣费。
              </p>
            </div>
            <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
              {subscriptionName && <span className="badge badge-neutral">当前订阅：{subscriptionName}</span>}
              {firstReportFree && <span className="badge badge-success">首份报告免费</span>}
            </div>
          </div>

          {/* Role Audience + Slice Scope + Unconnected Scenario Plan */}
          <div className="card-subtle stack-sm" style={{ padding: 12 }} data-testid="report-audience-config">
            <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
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
                <span>附带待接入场景规划说明（严格隔离于已验证统计）</span>
              </label>
            </div>
            {overviewData?.data_freshness?.is_stale && (
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--status-warning)' }}>
                新鲜度提示：部分私有渠道存在滞后，生成的报告将在「口径与局限声明」中自动标注滞后状态。
              </div>
            )}
          </div>

          <div>
            <div style={{ fontSize: 'var(--text-xs)', fontWeight: 700, color: 'var(--ink-secondary)', marginBottom: 8 }}>
              第 1 步：选择报告类型（4 组 8 类）
            </div>
            <div className="grid-4" role="group" aria-label="报告模板">
              {REPORT_CATALOG.map((item) => {
                const selected = item.code === selectedCode;
                return (
                  <button
                    key={item.code}
                    type="button"
                    aria-pressed={selected}
                    className="card card-clickable card-button"
                    style={{
                      padding: 12,
                      borderColor: selected ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                      background: selected ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                    }}
                    onClick={() => {
                      setSelectedCode(item.code);
                      if (!tierAvailable(item.code, budgetTier)) setBudgetTier('标准');
                    }}
                  >
                    <div className="row-between" style={{ marginBottom: 4 }}>
                      <span className="badge badge-neutral">{item.group}</span>
                      {(latestByCode.get(item.code)?.length ?? 0) > 0 && (
                        <span style={{ fontSize: 11, color: 'var(--status-success)', fontWeight: 600 }}>已有历史版</span>
                      )}
                    </div>
                    <div style={{ fontWeight: 700, fontSize: 'var(--text-sm)', marginBottom: 4 }}>{item.title}</div>
                    <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{item.scope}</div>
                  </button>
                );
              })}
            </div>
          </div>

          <div>
            <div style={{ fontSize: 'var(--text-xs)', fontWeight: 700, color: 'var(--ink-secondary)', marginBottom: 8 }}>
              第 2 步：选择分析深度档位与计费确认
            </div>
            <div className="grid-3">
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
                      padding: 14,
                      opacity: available ? 1 : 0.55,
                      borderColor: selected ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                      background: selected ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                    }}
                    onClick={() => setBudgetTier(tier.id)}
                  >
                    <div className="row-between" style={{ marginBottom: 4 }}>
                      <strong style={{ fontSize: 'var(--text-base)' }}>{tier.id}档</strong>
                      <span className="badge badge-neutral">{tier.eta}</span>
                    </div>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', marginBottom: 6 }}>
                      {tier.sampleScope} · {tier.quoteCap}
                    </div>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--chart-blue-6)', fontWeight: 600 }}>
                      {available ? formatBillingLabel(selectedCode, tier.id) : '本报告不提供此档位（超出预算上限）'}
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
              message="六段报告逐段计算并执行数据自检，完成后自动在下方打开正文。"
              progress={{ done: 0, total: 1, unit: '份报告' }}
            />
          )}

          {generateFailure && (
            <FailureState kind={generateFailure} what={`生成《${selectedTemplate.title}》`} onRetry={() => void handleGenerate()} variant="bar" />
          )}

          <div className="row-between" style={{ flexWrap: 'wrap', gap: 10 }}>
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
              已选：<strong>《{selectedTemplate.title}》</strong> · {ROLE_REPORT_LABELS[reportRole]} · {selectedBudget.id}档 ·{' '}
              {formatBillingLabel(selectedCode, budgetTier)}
            </span>
            <div className="row" style={{ gap: 8 }}>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setGeneratorOpen(false)}>
                收起
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={generating || !tierAvailable(selectedCode, budgetTier)}
                onClick={() => void handleGenerate()}
              >
                {generating ? '生成中…' : '确认规划并生成报告'}
              </button>
            </div>
          </div>
        </section>
      )}

      <div className="row" style={{ gap: 8 }} role="group" aria-label="报告分组">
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

      {listState === 'failed' && (
        <FailureState kind={listFailure} what="报告列表" onRetry={() => void loadList()} variant="bar" />
      )}

      <div className="overview-grid" style={{ gridTemplateColumns: '360px minmax(0, 1fr)' }}>
        <section className="stack-sm" aria-label="报告列表">
          {listState === 'loading' && <StateView kind="loading" skeletonRows={5} loadingLabel="正在读取报告…" />}
          {listState === 'ready' &&
            visibleCatalog.map((c) => {
              const list = latestByCode.get(c.code) ?? [];
              if (list.length === 0) {
                return (
                  <div key={c.code} className="card" style={{ padding: 14 }}>
                    <div className="row-between" style={{ marginBottom: 6 }}>
                      <span className="badge badge-neutral">{c.group}</span>
                      <span style={{ fontSize: 12, color: 'var(--ink-muted)' }}>未生成</span>
                    </div>
                    <div style={{ fontWeight: 700, fontSize: 'var(--text-sm)', marginBottom: 4 }}>{c.title}</div>
                    <div className="row-between" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                      <span>{c.scope}</span>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        aria-label={`立即生成：${c.title}`}
                        onClick={() => openGeneratorFor(c.code)}
                      >
                        立即生成
                      </button>
                    </div>
                  </div>
                );
              }
              return list.map((r) => {
                const selected = r.report_id === activeId;
                return (
                  <button
                    key={r.report_id}
                    type="button"
                    className="card card-clickable report-list-item"
                    aria-pressed={selected}
                    style={{
                      borderColor: selected ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                      background: selected ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                    }}
                    onClick={() => {
                      setActiveId(r.report_id);
                      window.history.replaceState(null, '', `#/reports?id=${r.report_id}`);
                    }}
                  >
                    <div className="row-between" style={{ marginBottom: 6 }}>
                      <span className="badge badge-info">{c.group}</span>
                      <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{formatTime(r.created_at)}</span>
                    </div>
                    <div style={{ fontWeight: 700, fontSize: 'var(--text-sm)', marginBottom: 4 }}>{r.title}</div>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                      第 {r.version} 版 · {r.publish_status === 'published' ? '已发布' : '未发布'}
                    </div>
                  </button>
                );
              });
            })}
        </section>

        <article className="card stack-md" aria-label="报告正文">
          {detailState === 'loading' && <StateView kind="loading" skeletonRows={8} loadingLabel="正在读取报告正文…" />}
          {detailState === 'failed' && (
            <FailureState kind={detailFailure} what="报告正文" onRetry={() => setDetailNonce((n) => n + 1)} />
          )}
          {detailState === 'missing' && (
            <StateView
              kind="empty"
              title="没有找到这份报告"
              message="它可能已被删除或链接有误。可以从左侧选择其他报告或立即新建。"
              actionLabel="新建深度报告"
              onAction={() => setGeneratorOpen(true)}
            />
          )}
          {detailState === 'empty' && listState !== 'failed' && (
            <StateView
              kind="empty"
              title={listState === 'ready' && reports.length === 0 ? '还没有生成过报告' : '还没有选中的报告'}
              message={
                listState === 'ready' && reports.length === 0
                  ? '点击「新建深度报告」，2 步即可生成首份免费标准报告。'
                  : '从左侧选择一份已生成的报告，或点击「新建深度报告」。'
              }
              actionLabel="新建深度报告"
              onAction={() => setGeneratorOpen(true)}
            />
          )}
          {detailState === 'ready' && detail && (
            <>
              <div
                className="row-between"
                style={{ alignItems: 'flex-start', borderBottom: '1px solid var(--border-hairline)', paddingBottom: 14, flexWrap: 'wrap', gap: 10 }}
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
                    onClick={() => {
                      setAppealOpen(true);
                      setAppealText('');
                    }}
                  >
                    数据异议申诉
                  </button>
                </div>
              </div>
              {renderBody(detail.body)}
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
              <p className="page-subtitle">针对《{detail.body.title}》，发布后 72 小时内有效</p>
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
              placeholder="例如：德国站旧批次已下架，请剔除后重新核算渗漏占比"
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
