import React, { useMemo, useState } from 'react';
import { getOverview } from '../api/client';
import { useResource } from '../api/useResource';
import { BeforeAfterEffectChart } from '../components/Charts';
import { findingFromApi } from '../data/findings';
import { EFFECT_REVIEW_ITEMS, FindingItem } from '../data/mockData';
import { LiveActionList } from '../components/LiveActionList';
import { useNavigate } from '../a11y/navigate';

interface Props {
  onSelectFinding: (finding: FindingItem) => void;
}

export const ActionsPage: React.FC<Props> = ({ onSelectFinding }) => {
  const navigate = useNavigate();
  const [selectedId, setSelectedId] = useState(EFFECT_REVIEW_ITEMS[0].id);
  const [chartMethod, setChartMethod] = useState<'DiD 双重差分' | 'ITS 中断时间序列' | '前后对比'>('DiD 双重差分');

  const [overviewRes] = useResource(getOverview);
  const liveFindings = useMemo(
    () => (overviewRes.state === 'ready' && overviewRes.data.findings ? overviewRes.data.findings.map(findingFromApi) : []),
    [overviewRes]
  );

  const activeItem =
    EFFECT_REVIEW_ITEMS.find((i) => i.id === selectedId) ?? EFFECT_REVIEW_ITEMS[0];

  const handleOpenSourceFinding = () => {
    const f = liveFindings.find((x) => x.id === activeItem.findingId) ?? liveFindings[0];
    if (f) onSelectFinding(f);
  };

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">效果回看（执行同步 · 口碑归因 · 周期复检 三合一）</h1>
          <p className="page-subtitle">
            本页只读同步 Sage App 专家的执行进度，并以 DiD / ITS / 前后对比核验 21 天与 +30/+90 天（P0 为 +7/+30 天）口碑变化。
          </p>
        </div>
        <span className="badge badge-neutral">只读同步 · 不在工作台审批或发文</span>
      </div>

      {/* Live handoffs from this workspace */}
      <section className="card stack-sm" aria-label="已交给 Sage App 专家的动作">
        <div className="row-between">
          <h2 className="section-title">已交给 Sage App 专家的动作</h2>
          <span className="badge badge-neutral">实时同步</span>
        </div>
        <LiveActionList emptyActionLabel="去总览挑选问题" onEmptyAction={() => navigate('/workbench')} />
      </section>

      <div className="row-between">
        <h2 className="section-title">归因效果回看</h2>
        <span className="sample-note">示例数据：接入 Sage App 执行回传后替换为真实结果</span>
      </div>

      {/* Summary Strip */}
      <div className="grid-3">
        <div className="card">
          <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>追踪中专家动作</div>
          <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--chart-blue-1)', marginTop: 4 }}>
            {EFFECT_REVIEW_ITEMS.length} 项
          </div>
          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
            含 1 项 P0 安全专项 (+7/+30 天复检)
          </div>
        </div>
        <div className="card">
          <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>21 天平均情绪改善</div>
          <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--status-success)', marginTop: 4 }}>
            +10.2%
          </div>
          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
            已达标项目平均星级提升 +0.29★
          </div>
        </div>
        <div className="card" style={{ borderColor: 'var(--status-danger-border)' }}>
          <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>反弹重开项</div>
          <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--status-danger)', marginTop: 4 }}>
            1 项
          </div>
          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--status-danger)', marginTop: 4 }}>
            德国站 DHL 包装破损率反弹至 3.4%
          </div>
        </div>
      </div>

      <div className="overview-grid" style={{ gridTemplateColumns: '360px minmax(0, 1fr)' }}>
        {/* Left List */}
        <div className="stack-sm" role="group" aria-label="追踪中的专家动作">
          {EFFECT_REVIEW_ITEMS.map((item) => {
            const selected = item.id === activeItem.id;
            return (
              <button
                key={item.id}
                type="button"
                aria-pressed={selected}
                className="card card-clickable card-button"
                style={{
                  padding: 14,
                  borderColor: selected
                    ? 'var(--chart-blue-1)'
                    : item.isRelapsed
                      ? 'var(--status-danger-border)'
                      : 'var(--border-hairline)',
                  background: selected ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                }}
                onClick={() => {
                  setSelectedId(item.id);
                  setChartMethod(item.method);
                }}
              >
                <div className="row-between" style={{ marginBottom: 6 }}>
                  <div className="row" style={{ gap: 6 }}>
                    {item.isP0 && <span className="badge badge-danger">P0 安全</span>}
                    {item.isRelapsed ? (
                      <span className="badge badge-danger">反弹重开</span>
                    ) : (
                      <span className={`badge ${item.appStatus === '已达标待复检' ? 'badge-success' : 'badge-info'}`}>
                        {item.appStatus}
                      </span>
                    )}
                  </div>
                  <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{item.syncedAt}</span>
                </div>
                <div style={{ fontWeight: 700, fontSize: 'var(--text-sm)', marginBottom: 4 }}>
                  {item.title}
                </div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginBottom: 8 }}>
                  {item.sku} · {item.expertName}
                </div>
                <div className="row-between" style={{ fontSize: 'var(--text-xs)' }}>
                  <strong style={{ color: item.isRelapsed ? 'var(--status-danger)' : 'var(--status-success)' }}>
                    {item.sentimentDelta21d}
                  </strong>
                  <span className="mono">{item.ratingBefore.toFixed(2)}★ → {item.ratingAfter.toFixed(2)}★</span>
                </div>
              </button>
            );
          })}
        </div>

        {/* Right Detail */}
        <div className="card stack-md">
          <div className="row-between" style={{ alignItems: 'flex-start' }}>
            <div>
              <div className="row" style={{ gap: 8, marginBottom: 6 }}>
                {activeItem.isP0 && <span className="badge badge-danger">P0 安全复检 (+7/+30 天)</span>}
                {!activeItem.isP0 && <span className="badge badge-neutral">常规复检 (+30/+90 天)</span>}
                {activeItem.isRelapsed && <span className="badge badge-danger">反弹重开</span>}
              </div>
              <h2 style={{ margin: 0, fontSize: 'var(--text-lg)' }}>{activeItem.title}</h2>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                Sage App 接收专家：{activeItem.expertName} · {activeItem.syncedAt}
              </div>
            </div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={handleOpenSourceFinding}>
              查看原发现与原话
            </button>
          </div>

          {activeItem.isRelapsed && activeItem.relapseNote && (
            <div
              style={{
                background: 'var(--status-danger-bg)',
                border: '1px solid var(--status-danger-border)',
                borderRadius: 'var(--radius-sm)',
                padding: '10px 14px',
                fontSize: 'var(--text-sm)',
                color: 'var(--status-danger)',
              }}
            >
              <strong>反弹重开说明：</strong>
              {activeItem.relapseNote}
            </div>
          )}

          {/* Method Switcher & Chart */}
          <div className="card-subtle stack-sm">
            <div className="row-between">
              <strong style={{ fontSize: 'var(--text-sm)' }}>归因效果曲线</strong>
              <div className="segmented" role="group" aria-label="归因方法">
                {(['DiD 双重差分', 'ITS 中断时间序列', '前后对比'] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    aria-pressed={chartMethod === m}
                    className={`segmented-btn ${chartMethod === m ? 'active' : ''}`}
                    style={{ fontSize: 12, padding: '4px 10px' }}
                    onClick={() => setChartMethod(m)}
                  >
                    {m}
                  </button>
                ))}
              </div>
            </div>

            <BeforeAfterEffectChart
              series={activeItem.series}
              showControl={chartMethod === 'DiD 双重差分'}
            />
          </div>

          {/* 5-tuple & Retest Schedule */}
          <div className="tuple-strip">
            <div className="tuple-item">
              <span className="tuple-label">{activeItem.metric.rateLabel}</span>
              <span className="tuple-value" style={{ color: activeItem.isRelapsed ? 'var(--status-danger)' : 'var(--status-success)' }}>
                {activeItem.metric.rate}
              </span>
            </div>
            <div className="tuple-item">
              <span className="tuple-label">分子 / 分母</span>
              <span className="tuple-value">
                {activeItem.metric.numerator} / {activeItem.metric.denominator}
              </span>
            </div>
            <div className="tuple-item">
              <span className="tuple-label">95% 稳定区间</span>
              <span className="tuple-value">{activeItem.metric.range95}</span>
            </div>
            <div className="tuple-item">
              <span className="tuple-label">对比变化</span>
              <span className="tuple-value" style={{ fontFamily: 'var(--font-sans)' }}>
                {activeItem.metric.baseline}
              </span>
            </div>
          </div>

          <div className="card-subtle" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
            <strong>复检计划：</strong>
            {activeItem.retestSchedule}
          </div>
        </div>
      </div>
    </div>
  );
};
