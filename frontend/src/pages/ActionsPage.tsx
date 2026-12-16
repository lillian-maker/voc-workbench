import React, { useMemo, useState } from 'react';
import { getActions, getOverview } from '../api/client';
import { useResource } from '../api/useResource';
import { BeforeAfterEffectChart } from '../components/Charts';
import { findingFromApi } from '../data/findings';
import { EFFECT_REVIEW_ITEMS, FindingItem } from '../data/mockData';
import { LiveActionList } from '../components/LiveActionList';
import { FailureState, StateView } from '../components/StateView';
import { useNavigate } from '../a11y/navigate';

interface Props {
  onSelectFinding: (finding: FindingItem) => void;
}

export const ActionsPage: React.FC<Props> = ({ onSelectFinding }) => {
  const navigate = useNavigate();
  const [overviewRes] = useResource(getOverview);
  const [actionsRes, reloadActions] = useResource(getActions);
  const [selectedSampleId, setSelectedSampleId] = useState(EFFECT_REVIEW_ITEMS[0].id);
  const [showSampleDemo, setShowSampleDemo] = useState(false);
  const [chartMethod, setChartMethod] = useState<'DiD 双重差分' | 'ITS 中断时间序列' | '前后对比'>('DiD 双重差分');

  const setupStage = overviewRes.state === 'ready' ? overviewRes.data.setup_stage : undefined;
  const isFirstUse = setupStage === 'not_started' || setupStage === 'collecting';
  const liveFindings = useMemo(
    () => (overviewRes.state === 'ready' && overviewRes.data.findings ? overviewRes.data.findings.map(findingFromApi) : []),
    [overviewRes]
  );

  const actionsData = actionsRes.state === 'ready' ? actionsRes.data : null;
  const liveActions = actionsData?.actions ?? [];
  const attribution = actionsData?.attribution;

  const activeSample =
    EFFECT_REVIEW_ITEMS.find((i) => i.id === selectedSampleId) ?? EFFECT_REVIEW_ITEMS[0];

  const handleOpenFirstFinding = () => {
    const f = liveFindings[0];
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

      {actionsRes.state === 'failed' && (
        <FailureState kind={actionsRes.kind} what="效果回看数据" onRetry={reloadActions} variant="bar" />
      )}

      {/* Live handoffs from this workspace */}
      <section className="card stack-sm" aria-label="已交给 Sage App 专家的动作">
        <div className="row-between">
          <h2 className="section-title">已交给 Sage App 专家的动作</h2>
          <span className="badge badge-neutral">实时同步</span>
        </div>
        <LiveActionList
          emptyActionLabel={isFirstUse ? '贴商品链接开始' : '去总览挑选问题'}
          onEmptyAction={() => navigate(isFirstUse ? '/onboarding' : '/workbench')}
        />
      </section>

      {/* Honest live attribution or first-use guidance */}
      {isFirstUse ? (
        <StateView
          kind={setupStage === 'collecting' ? 'computing' : 'not_connected'}
          tag={setupStage === 'collecting' ? '收集中' : '未接入'}
          title={
            setupStage === 'collecting'
              ? '正在收集评论，暂无法绘制口碑归因曲线'
              : '还没有可回看的口碑归因曲线'
          }
          message="接入商品并将发现交给 Sage App 专家后，这里会按本品与竞品真实评论自动生成周度口碑走势与 21 天归因回看。接入前不展示示例曲线。"
          actionLabel={setupStage === 'collecting' ? '查看建档进度' : '贴商品链接开始'}
          onAction={() => navigate('/onboarding')}
        />
      ) : (
        <section className="stack-md" aria-label="真实口碑走势与归因回看">
          <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
            <h2 className="section-title">本工作区口碑走势与归因回看</h2>
            <div className="row" style={{ gap: 8 }}>
              <span className="badge badge-info">
                {attribution?.has_intervention ? '已同步专家落地节点' : '真实周度口碑走势 · 等待 App 落地回传'}
              </span>
              {liveFindings.length > 0 && (
                <button type="button" className="btn btn-secondary btn-sm" onClick={handleOpenFirstFinding}>
                  查看置顶发现原话
                </button>
              )}
            </div>
          </div>

          {/* Real summary strip */}
          <div className="grid-3">
            <div className="card">
              <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>本工作区交接动作</div>
              <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--chart-blue-1)', marginTop: 4 }}>
                {liveActions.length} 项
              </div>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                含 {liveActions.filter((a) => a.severity === 'P0').length} 项 P0 安全专项 (+7/+30 天复检)
              </div>
            </div>
            <div className="card">
              <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>本品当前口碑指数（正向率）</div>
              <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--chart-blue-1)', marginTop: 4 }}>
                {attribution?.own_positive_pct !== null && attribution?.own_positive_pct !== undefined
                  ? `${attribution.own_positive_pct.toFixed(1)}%`
                  : '样本不足'}
              </div>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                对照竞品均值{' '}
                {attribution?.control_positive_pct !== null && attribution?.control_positive_pct !== undefined
                  ? `${attribution.control_positive_pct.toFixed(1)}%`
                  : '暂无'}{' '}
                · 本品样本 {attribution?.own_samples ?? 0} 条
              </div>
            </div>
            <div
              className="card"
              style={{
                borderColor: (actionsData?.relapsed_count ?? 0) > 0 ? 'var(--status-danger-border)' : 'var(--border-hairline)',
              }}
            >
              <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>反弹重开项</div>
              <div
                style={{
                  fontSize: 'var(--text-2xl)',
                  fontWeight: 800,
                  color: (actionsData?.relapsed_count ?? 0) > 0 ? 'var(--status-danger)' : 'var(--status-success)',
                  marginTop: 4,
                }}
              >
                {actionsData?.relapsed_count ?? 0} 项
              </div>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                复检未达标时自动重开并提醒二次排查
              </div>
            </div>
          </div>

          {/* Live weekly reputation series chart */}
          <div className="card stack-sm">
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <div>
                <strong style={{ fontSize: 'var(--text-sm)' }}>本品与竞品对照周度口碑曲线（真实数据）</strong>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                  {attribution?.has_intervention
                    ? '已依据 Sage App 回传的专家落地时间自动标注干预竖线。'
                    : '由本工作区真实评论按周计算；待 Sage App 回传专家执行落地时间后，自动标注干预竖线并输出 21 天归因差值。'}
                </div>
              </div>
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

            {attribution?.has_live_series && attribution.series.length > 0 ? (
              <BeforeAfterEffectChart
                series={attribution.series}
                showControl={chartMethod === 'DiD 双重差分'}
              />
            ) : (
              <StateView
                kind="empty"
                variant="inline"
                title="暂无可绘制的周度口碑数据"
                message="评论入库后会自动生成本品与竞品对照趋势曲线。"
              />
            )}
          </div>

          {/* Optional collapsible sample preview for 21-day attribution layout */}
          <div className="card-subtle stack-sm">
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <div className="row" style={{ gap: 8 }}>
                <span className="sample-note">示例数据</span>
                <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                  想看 Sage App 专家执行落地后的 21 天归因回看样式？可手动展开示例，非本店数据。
                </span>
              </div>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                aria-expanded={showSampleDemo}
                onClick={() => setShowSampleDemo((v) => !v)}
              >
                {showSampleDemo ? '收起归因示例' : '查看 21 天归因示例'}
              </button>
            </div>

            {showSampleDemo && (
              <div className="overview-grid" style={{ gridTemplateColumns: '320px minmax(0, 1fr)', marginTop: 8 }}>
                <div className="stack-sm" role="group" aria-label="示例归因案例">
                  {EFFECT_REVIEW_ITEMS.map((item) => {
                    const selected = item.id === activeSample.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        aria-pressed={selected}
                        className="card card-clickable card-button"
                        style={{
                          padding: 12,
                          borderColor: selected ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                          background: selected ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                        }}
                        onClick={() => setSelectedSampleId(item.id)}
                      >
                        <div className="row-between" style={{ marginBottom: 4 }}>
                          <span className="sample-note">示例数据</span>
                          <span className="badge badge-neutral">{item.appStatus}</span>
                        </div>
                        <div style={{ fontWeight: 700, fontSize: 'var(--text-xs)' }}>{item.title}</div>
                        <div style={{ fontSize: 11, color: 'var(--ink-muted)', marginTop: 4 }}>
                          21天：{item.sentimentDelta21d} · {item.ratingBefore.toFixed(2)}★ → {item.ratingAfter.toFixed(2)}★
                        </div>
                      </button>
                    );
                  })}
                </div>
                <div className="card stack-sm">
                  <div className="row-between">
                    <strong style={{ fontSize: 'var(--text-sm)' }}>{activeSample.title}（示例）</strong>
                    <span className="sample-note">示例数据</span>
                  </div>
                  <BeforeAfterEffectChart
                    series={activeSample.series}
                    showControl={chartMethod === 'DiD 双重差分'}
                  />
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    复检计划：{activeSample.retestSchedule}
                  </div>
                </div>
              </div>
            )}
          </div>
        </section>
      )}
    </div>
  );
};
