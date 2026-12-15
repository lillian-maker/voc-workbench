import React, { useState } from 'react';
import { EIGHT_REPORTS, ReportTemplate } from '../data/mockData';

interface Props {
  onToast: (msg: string) => void;
}

export const ReportsPage: React.FC<Props> = ({ onToast }) => {
  const [selectedCategory, setSelectedCategory] = useState<string>('全部');
  const [activeReport, setActiveReport] = useState<ReportTemplate | null>(EIGHT_REPORTS[0]);
  const [appealTarget, setAppealTarget] = useState<ReportTemplate | null>(null);
  const [appealText, setAppealText] = useState('');

  const categories = ['全部', ...Array.from(new Set(EIGHT_REPORTS.map((r) => r.category)))];
  const visibleReports =
    selectedCategory === '全部'
      ? EIGHT_REPORTS
      : EIGHT_REPORTS.filter((r) => r.category === selectedCategory);

  const handleExportCsv = (report: ReportTemplate) => {
    const rows = [
      ['报告标题', '章节', '摘要'],
      ...report.sections.map((s) => [report.title, s.heading, s.body.replace(/"/g, '""')]),
    ];
    const csv = rows.map((r) => r.map((cell) => `"${cell}"`).join(',')).join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${report.id}.csv`;
    link.click();
    URL.revokeObjectURL(url);
    onToast(`已导出 CSV：《${report.title}》`);
  };

  const handleCopyShareLink = (report: ReportTemplate) => {
    const shareUrl = `${window.location.origin}${window.location.pathname}#/reports?share=${report.id}&mode=readonly`;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(shareUrl).catch(() => {});
    }
    onToast(`已复制只读分享链接（7 天有效）：${report.title}`);
  };

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">标准报告中心（8 类固定模板 · 6 段式阅读）</h1>
          <p className="page-subtitle">
            每份报告统一包含执行摘要、核心发现、五元组拆解、多语种原话、竞品参照与专家交接清单；支持 PDF/CSV 导出、只读链接分享及 3 日内数据异议申诉。
          </p>
        </div>
      </div>

      {/* Category Filter */}
      <div className="row" style={{ gap: 8 }}>
        {categories.map((cat) => (
          <button
            key={cat}
            type="button"
            className={`btn btn-sm ${selectedCategory === cat ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => setSelectedCategory(cat)}
          >
            {cat}
          </button>
        ))}
      </div>

      <div className="overview-grid" style={{ gridTemplateColumns: '360px minmax(0, 1fr)' }}>
        {/* Report List */}
        <div className="stack-sm">
          {visibleReports.map((rep) => {
            const isSelected = activeReport?.id === rep.id;
            return (
              <div
                key={rep.id}
                className="card card-clickable"
                style={{
                  padding: 14,
                  borderColor: isSelected ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                  background: isSelected ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                }}
                onClick={() => setActiveReport(rep)}
              >
                <div className="row-between" style={{ marginBottom: 6 }}>
                  <span className="badge badge-info">{rep.category}</span>
                  <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{rep.updatedAt}</span>
                </div>
                <div style={{ fontWeight: 700, fontSize: 'var(--text-sm)', marginBottom: 4 }}>
                  {rep.title}
                </div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  {rep.scope} · {rep.sampleSize.toLocaleString()} 条样本
                </div>
              </div>
            );
          })}
        </div>

        {/* 6-Section Reader */}
        {activeReport && (
          <article className="card stack-md">
            <div className="row-between" style={{ alignItems: 'flex-start', borderBottom: '1px solid var(--border-hairline)', paddingBottom: 14 }}>
              <div>
                <div className="row" style={{ gap: 8, marginBottom: 6 }}>
                  <span className="badge badge-info">{activeReport.category}</span>
                  <span className="badge badge-neutral">{activeReport.status}</span>
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    更新于 {activeReport.updatedAt} · 样本 {activeReport.sampleSize.toLocaleString()} 条
                  </span>
                </div>
                <h2 style={{ margin: 0, fontSize: 'var(--text-lg)' }}>{activeReport.title}</h2>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                  覆盖范围：{activeReport.scope}
                </div>
              </div>

              <div className="row" style={{ gap: 6 }}>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => onToast(`已生成 PDF 打印视图：《${activeReport.title}》`)}
                >
                  导出 PDF
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => handleExportCsv(activeReport)}
                >
                  导出 CSV
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => handleCopyShareLink(activeReport)}
                >
                  复制只读分享链接
                </button>
                <button
                  type="button"
                  className="btn btn-danger-outline btn-sm"
                  onClick={() => {
                    setAppealTarget(activeReport);
                    setAppealText('');
                  }}
                >
                  3 日内数据异议申诉
                </button>
              </div>
            </div>

            <div className="stack-md">
              {activeReport.sections.map((sec) => (
                <section key={sec.heading} className="card-subtle">
                  <h3 style={{ margin: '0 0 6px', fontSize: 'var(--text-base)', color: 'var(--chart-blue-6)' }}>
                    {sec.heading}
                  </h3>
                  <p style={{ margin: '0 0 8px', fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                    {sec.body}
                  </p>
                  <ul style={{ margin: 0, paddingLeft: 18, fontSize: 'var(--text-xs)', color: 'var(--ink-primary)' }}>
                    {sec.bullets.map((b) => (
                      <li key={b} style={{ marginBottom: 4 }}>
                        {b}
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </div>
          </article>
        )}
      </div>

      {/* 3-Day Appeal Modal */}
      {appealTarget && (
        <div className="modal-overlay" onClick={() => setAppealTarget(null)} role="dialog" aria-modal="true">
          <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-header">
              <div>
                <h3 className="section-title">提交 3 日内数据异议申诉</h3>
                <p className="page-subtitle">针对《{appealTarget.title}》（发布后 72 小时内有效）</p>
              </div>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAppealTarget(null)}>
                关闭
              </button>
            </div>
            <div className="drawer-body stack-sm">
              <label style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>
                请描述存在疑问的指标或样本归类：
              </label>
              <textarea
                rows={4}
                value={appealText}
                onChange={(e) => setAppealText(e.target.value)}
                placeholder="例如：德国站 2 月批次已于 3 月下架，请剔除旧批次后重新核算渗漏占比…"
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
                复核结果将在 1 个工作日内反馈并更新报告版本
              </span>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => {
                  onToast(`已提交《${appealTarget.title}》数据异议申诉，将尽快完成复核。`);
                  setAppealTarget(null);
                }}
              >
                提交申诉
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
