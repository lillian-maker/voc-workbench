import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  getReport,
  getReports,
  postActionHandoff,
  postReportAppeal,
  PRIMARY_PRODUCT_ID,
  ReportBody,
  ReportDetail,
  ReportSummary,
} from '../api/client';
import { catalogItem, REPORT_CATALOG, REPORT_GROUPS, ReportGroup } from '../data/reportCatalog';

interface Props {
  onToast: (msg: string) => void;
  onNavigate: (path: string, query?: string) => void;
}

type LoadState = 'loading' | 'ready' | 'offline';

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

function metricLabel(name: string): string {
  if (METRIC_LABELS[name]) return METRIC_LABELS[name];
  if (/primary_rate$/.test(name)) return '差评占比';
  if (/sample_rate$/.test(name)) return '样本覆盖率';
  return '核心指标';
}

function formatValue(name: string, v: number): string {
  if (name === 'calibrated_nps') return v.toFixed(1);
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
        `${metricLabel(t.metric_name)} ${formatValue(t.metric_name, t.value)}（${t.numerator}/${t.denominator}，95% 区间 ${formatValue(t.metric_name, t.ci_low)}–${formatValue(t.metric_name, t.ci_high)}）`,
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

export const ReportsPage: React.FC<Props> = ({ onToast, onNavigate }) => {
  const [group, setGroup] = useState<'全部' | ReportGroup>('全部');
  const [reports, setReports] = useState<ReportSummary[]>([]);
  const [listState, setListState] = useState<LoadState>('loading');
  const [activeId, setActiveId] = useState<string | null>(readHashParam('id'));
  const [detail, setDetail] = useState<ReportDetail | null>(null);
  const [detailState, setDetailState] = useState<LoadState | 'empty'>('empty');
  const [appealOpen, setAppealOpen] = useState(false);
  const [appealText, setAppealText] = useState('');
  const [appealSubmitting, setAppealSubmitting] = useState(false);

  const loadList = useCallback(async () => {
    setListState('loading');
    const res = await getReports();
    if (!res.data) {
      setListState('offline');
      return;
    }
    setReports(res.data.reports);
    setListState('ready');
    setActiveId((cur) => cur ?? res.data?.reports[0]?.report_id ?? null);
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
      if (res.data) {
        setDetail(res.data);
        setDetailState('ready');
      } else {
        setDetail(null);
        setDetailState(res.status === 404 ? 'empty' : 'offline');
      }
    });
    return () => {
      cancelled = true;
    };
  }, [activeId]);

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
    onToast(res.live ? '申诉未提交成功，请检查内容后重试。' : '服务暂不可用，申诉未提交，请稍后重试。');
  };

  const handleHandoffAction = async (title: string, priority?: string) => {
    const severity = priority && /^P[0-3]$/.test(priority) ? priority : 'P2';
    const res = await postActionHandoff({
      product_id: PRIMARY_PRODUCT_ID,
      title,
      severity,
      item_type: 'action',
    });
    onToast(
      res.live && res.data
        ? `已交给 Sage App 专家，当前状态：${res.data.status_cn}。`
        : '服务暂不可用，本次未能交接，请稍后重试。'
    );
  };

  const renderBody = (body: ReportBody) => {
    const s = body.sections;
    const findings = s.关键发现与数据口径.findings.filter((f) => f.five_tuple);
    const topThemes = s.重点主题与原话.themes_by_volume.slice(0, 5);
    const riskThemes = s.重点主题与原话.themes_by_severity_rate.slice(0, 5);
    const bench = Object.entries(s.竞品与市场对照);
    return (
      <div className="stack-md">
        <section className="card-subtle">
          <h3 className="report-section-title">1. 结论摘要</h3>
          <p className="report-text">{s.结论摘要.summary}</p>
        </section>

        <section className="card-subtle">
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
                      <span className="tuple-label">95% 稳定区间</span>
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

        <section className="card-subtle">
          <h3 className="report-section-title">3. 重点主题与原话</h3>
          <div className="grid-2">
            <div>
              <div className="report-subtitle">按提及量</div>
              {topThemes.length === 0 && <p className="muted report-text">暂无主题数据。</p>}
              <ul className="report-list">
                {topThemes.map((t) => (
                  <li key={t.theme_id}>
                    {t.name_cn ?? '未命名主题'} · {t.volume} 条，差评 {t.negative_count} 条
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
                      ? `（${(t.ci_low * 100).toFixed(1)}%–${(t.ci_high * 100).toFixed(1)}%）`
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

        <section className="card-subtle">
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

        <section className="card-subtle">
          <h3 className="report-section-title">5. 建议动作包</h3>
          {s.建议动作包.actions.length === 0 ? (
            <p className="muted report-text">本期没有建议动作。</p>
          ) : (
            <div className="stack-sm">
              {s.建议动作包.actions.map((a) => (
                <div key={a.title} className="row-between report-action">
                  <div>
                    <span className="badge badge-warning" style={{ marginRight: 8 }}>
                      {a.priority ?? 'P2'}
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
                    className="btn btn-secondary btn-sm"
                    onClick={() => void handleHandoffAction(a.title, a.priority)}
                  >
                    交给 Sage App 专家
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="card-subtle">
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
            8 类标准报告，统一六段式阅读：结论、发现与口径、主题与原话、竞品对照、建议动作、口径与局限。支持导出与发布后 72 小时内申诉。
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => onNavigate('/workbench/new')}>
          新建深度分析
        </button>
      </div>

      <div className="row" style={{ gap: 8 }} role="tablist" aria-label="报告分组">
        {(['全部', ...REPORT_GROUPS] as const).map((g) => (
          <button
            key={g}
            type="button"
            role="tab"
            aria-selected={group === g}
            className={`btn btn-sm ${group === g ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setGroup(g)}
          >
            {g}
          </button>
        ))}
      </div>

      {listState === 'offline' && (
        <div className="handoff-notice" role="alert">
          <span>服务暂不可用，无法读取报告。</span>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => void loadList()}>
            重试
          </button>
        </div>
      )}

      <div className="overview-grid" style={{ gridTemplateColumns: '360px minmax(0, 1fr)' }}>
        <div className="stack-sm" aria-label="报告列表">
          {listState === 'loading' && <div className="card muted">正在读取报告…</div>}
          {visibleCatalog.map((c) => {
            const list = latestByCode.get(c.code) ?? [];
            if (list.length === 0) {
              return (
                <div key={c.code} className="card" style={{ padding: 14 }}>
                  <div className="row-between" style={{ marginBottom: 6 }}>
                    <span className="badge badge-neutral">{c.group}</span>
                    <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>未生成</span>
                  </div>
                  <div style={{ fontWeight: 700, fontSize: 'var(--text-sm)', marginBottom: 4 }}>{c.title}</div>
                  <div className="row-between" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    <span>{c.scope}</span>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => onNavigate(`/workbench/new?template=${c.code}`)}
                    >
                      去生成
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
        </div>

        <article className="card stack-md" aria-live="polite">
          {detailState === 'loading' && <div className="muted">正在读取报告正文…</div>}
          {detailState === 'offline' && <div className="muted">服务暂不可用，无法读取报告正文。</div>}
          {detailState === 'empty' && (
            <div className="stack-sm">
              <h2 className="section-title">还没有选中的报告</h2>
              <p className="muted report-text">从左侧选择一份已生成的报告，或去查数页新建深度分析。</p>
            </div>
          )}
          {detailState === 'ready' && detail && (
            <>
              <div
                className="row-between"
                style={{ alignItems: 'flex-start', borderBottom: '1px solid var(--border-hairline)', paddingBottom: 14 }}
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
                <div className="row no-print" style={{ gap: 6 }}>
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
        <div className="modal-overlay" onClick={() => setAppealOpen(false)} role="dialog" aria-modal="true" aria-labelledby="appeal-title">
          <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-header">
              <div>
                <h3 className="section-title" id="appeal-title">
                  提交数据异议申诉
                </h3>
                <p className="page-subtitle">针对《{detail.body.title}》，发布后 72 小时内有效</p>
              </div>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAppealOpen(false)}>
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
                  border: '1px solid var(--border-strong)',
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
          </div>
        </div>
      )}
    </div>
  );
};
