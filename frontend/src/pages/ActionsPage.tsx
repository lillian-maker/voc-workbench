import React, { useEffect, useMemo, useState } from 'react';
import { getActions, getOverview, LiveAction } from '../api/client';
import { useResource } from '../api/useResource';
import { BeforeAfterEffectChart } from '../components/Charts';
import { findingFromApi } from '../data/findings';
import { EFFECT_REVIEW_ITEMS, FindingItem } from '../data/mockData';
import { FailureState, StateView } from '../components/StateView';
import { useNavigate } from '../a11y/navigate';

interface Props {
  onSelectFinding: (finding: FindingItem) => void;
}

type EvalMode = 'deduct_comp' | 'self_trend' | 'simple_prepost';

const EVAL_MODES: { key: EvalMode; label: string; tip: string }[] = [
  {
    key: 'deduct_comp',
    label: '扣除竞品波动（推荐）',
    tip: '对照同期竞品走势，剔除大盘季节与平台流量波动，还原改良净效果',
  },
  {
    key: 'self_trend',
    label: '自身前后趋势',
    tip: '仅观察本品在动作上线前后的周度连续变化趋势',
  },
  {
    key: 'simple_prepost',
    label: '简单前后对比',
    tip: '直接比较动作上线前与上线后的指标差值',
  },
];

function formatTime(value: string | null | undefined): string {
  return value ? value.replace('T', ' ').slice(0, 16) : '';
}

export const ActionsPage: React.FC<Props> = ({ onSelectFinding }) => {
  const navigate = useNavigate();
  const [overviewRes] = useResource(getOverview);
  const [actionsRes, reloadActions] = useResource(() => getActions());
  const [selectedActionId, setSelectedActionId] = useState<string | null>(null);
  const [selectedSampleId, setSelectedSampleId] = useState(EFFECT_REVIEW_ITEMS[0].id);
  const [showSampleDemo, setShowSampleDemo] = useState(false);
  const [evalMode, setEvalMode] = useState<EvalMode>('deduct_comp');

  const setupStage = overviewRes.state === 'ready' ? overviewRes.data.setup_stage : undefined;
  const isFirstUse = setupStage === 'not_started' || setupStage === 'collecting';
  const liveFindings = useMemo(
    () => (overviewRes.state === 'ready' && overviewRes.data.findings ? overviewRes.data.findings.map(findingFromApi) : []),
    [overviewRes]
  );

  const actionsData = actionsRes.state === 'ready' ? actionsRes.data : null;
  const liveActions: LiveAction[] = actionsData?.actions ?? [];
  const attribution = actionsData?.attribution;

  useEffect(() => {
    if (!selectedActionId && liveActions.length > 0) {
      setSelectedActionId(liveActions[0].action_id);
    }
  }, [liveActions, selectedActionId]);

  const activeAction = liveActions.find((a) => a.action_id === selectedActionId) ?? liveActions[0] ?? null;
  const activeAttr = activeAction?.action_attribution ?? actionsData?.selected_action_attribution ?? null;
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
          <h1 className="page-title">效果回看（执行同步 · 专项归因 · 周期复检）</h1>
          <p className="page-subtitle">
            只读同步 Sage App 专家的执行进度，选中具体交接动作即可对照「扣除竞品波动」后的改前/改后走势与真实原话变化，P0 安全项按 +7/+30 天复检，常规项按 +30/+90 天复检。
          </p>
        </div>
        <span className="badge badge-neutral">只读同步 · 不在工作台审批或发文</span>
      </div>

      {actionsRes.state === 'failed' && (
        <FailureState kind={actionsRes.kind} what="效果回看数据" onRetry={reloadActions} variant="bar" />
      )}

      {/* Honest first-use guidance */}
      {isFirstUse ? (
        <StateView
          kind={setupStage === 'collecting' ? 'computing' : 'not_connected'}
          tag={setupStage === 'collecting' ? '收集中' : '未接入'}
          title={
            setupStage === 'collecting'
              ? '正在收集评论，暂无法绘制口碑归因曲线'
              : '还没有可回看的口碑归因曲线'
          }
          message="接入商品并将发现交给 Sage App 专家后，这里会按具体动作对应的商品与主题自动对比改前改后口碑变化。接入前不展示示例曲线。"
          actionLabel={setupStage === 'collecting' ? '查看建档进度' : '贴商品链接开始'}
          onAction={() => navigate('/onboarding')}
        />
      ) : (
        <>
          {/* Master-Detail: Select specific handoff action -> view its dedicated attribution */}
          <section className="stack-md" aria-label="按具体交接动作回看效果">
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <h2 className="section-title">已交给 Sage App 专家的动作与专项归因</h2>
              <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                <div className="segmented" role="group" aria-label="归因视角">
                  {EVAL_MODES.map((m) => (
                    <button
                      key={m.key}
                      type="button"
                      title={m.tip}
                      aria-pressed={evalMode === m.key}
                      className={`segmented-btn ${evalMode === m.key ? 'active' : ''}`}
                      style={{ fontSize: 12, padding: '4px 10px' }}
                      onClick={() => setEvalMode(m.key)}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>
                {liveFindings.length > 0 && (
                  <button type="button" className="btn btn-secondary btn-sm" onClick={handleOpenFirstFinding}>
                    查看置顶发现原话
                  </button>
                )}
              </div>
            </div>

            {actionsRes.state === 'loading' ? (
              <StateView kind="loading" skeletonRows={4} loadingLabel="正在读取交接动作与专项归因…" />
            ) : liveActions.length === 0 ? (
              <StateView
                kind="empty"
                variant="inline"
                title="还没有交给 Sage App 专家的动作"
                message="在总览或单品详情中点击「打包交给 Sage App 的专家」后，系统会冻结当下基线，并在本页逐项回看改前/改后口碑变化。"
                actionLabel="去总览挑选问题"
                onAction={() => navigate('/workbench')}
              />
            ) : (
              <div className="action-master-detail">
                {/* Left Master List */}
                <div className="stack-sm" role="group" aria-label="已交接动作列表">
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    共 {liveActions.length} 项交接 · 反弹重开 {actionsData?.relapsed_count ?? 0} 项（点击切换专项归因）
                  </div>
                  {liveActions.map((a) => {
                    const selected = activeAction?.action_id === a.action_id;
                    const isRelapsed = Number(a.is_relapsed) === 1;
                    const delta = a.action_attribution?.net_delta_pp;
                    return (
                      <button
                        key={a.action_id}
                        type="button"
                        aria-pressed={selected}
                        className="card card-clickable card-button"
                        style={{
                          padding: 12,
                          borderColor: selected
                            ? 'var(--chart-blue-1)'
                            : isRelapsed
                              ? 'var(--status-danger-border)'
                              : 'var(--border-hairline)',
                          background: selected ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                        }}
                        onClick={() => setSelectedActionId(a.action_id)}
                      >
                        <div className="row-between" style={{ marginBottom: 4, gap: 6 }}>
                          <div className="row" style={{ gap: 6 }}>
                            <span className={`badge ${a.severity === 'P0' ? 'badge-danger' : a.severity === 'P1' ? 'badge-warning' : 'badge-neutral'}`}>
                              {a.severity}
                            </span>
                            <span className={`badge ${isRelapsed ? 'badge-danger' : a.status === 'improved' ? 'badge-success' : 'badge-info'}`}>
                              {isRelapsed ? '反弹重开' : a.status_cn}
                            </span>
                          </div>
                          <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{formatTime(a.created_at)}</span>
                        </div>
                        <div style={{ fontWeight: 700, fontSize: 'var(--text-sm)', lineHeight: 1.4 }}>{a.title}</div>
                        <div className="row-between" style={{ marginTop: 4, fontSize: 11, color: 'var(--ink-muted)' }}>
                          <span>{a.product_title ?? a.product_id}{a.theme_name ? ` · ${a.theme_name}` : ''}</span>
                          {delta !== null && delta !== undefined && (
                            <strong style={{ color: delta <= 0 ? 'var(--status-success)' : 'var(--status-danger)' }}>
                              净变化 {delta > 0 ? '+' : ''}{delta.toFixed(1)}pp
                            </strong>
                          )}
                        </div>
                      </button>
                    );
                  })}
                </div>

                {/* Right Detail Panel */}
                {activeAction && activeAttr && (
                  <div className="card stack-md" aria-label="选中动作专项归因">
                    <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
                      <div>
                        <div className="row" style={{ gap: 6, marginBottom: 4, flexWrap: 'wrap' }}>
                          <span className={`badge ${activeAction.severity === 'P0' ? 'badge-danger' : 'badge-info'}`}>
                            {activeAction.severity} · {activeAction.status_cn}
                          </span>
                          <span className="badge badge-neutral">专项范围：{activeAttr.scope_label}</span>
                        </div>
                        <h3 style={{ margin: 0, fontSize: 'var(--text-md)' }}>{activeAction.title}</h3>
                      </div>
                      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                        复检计划：{activeAction.severity === 'P0' ? '+7 / +30 天' : '+30 / +90 天'}
                      </span>
                    </div>

                    {activeAttr.baseline_snapshot?.confirmed_cause_note && (
                      <div className="card-subtle" style={{ padding: '8px 12px', fontSize: 'var(--text-xs)' }}>
                        <strong>交接时冻结原因备注：</strong>
                        {activeAttr.baseline_snapshot.confirmed_cause_note}
                      </div>
                    )}

                    <div className="grid-3">
                      <div className="card-subtle">
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>改前冻结基线</div>
                        <div style={{ fontSize: 'var(--text-xl)', fontWeight: 800, color: 'var(--ink-primary)', marginTop: 4 }}>
                          {activeAttr.before_rate_pct !== null ? `${activeAttr.before_rate_pct.toFixed(1)}%` : '—'}
                        </div>
                        <div style={{ fontSize: 11, color: 'var(--ink-muted)', marginTop: 2 }}>
                          样本 {activeAttr.before_samples} 条
                        </div>
                      </div>
                      <div className="card-subtle">
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>改后最新表现</div>
                        <div style={{ fontSize: 'var(--text-xl)', fontWeight: 800, color: 'var(--chart-blue-1)', marginTop: 4 }}>
                          {activeAttr.after_rate_pct !== null ? `${activeAttr.after_rate_pct.toFixed(1)}%` : '等待新评价'}
                        </div>
                        <div style={{ fontSize: 11, color: 'var(--ink-muted)', marginTop: 2 }}>
                          改后样本 {activeAttr.after_samples} 条
                        </div>
                      </div>
                      <div className="card-subtle">
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                          {evalMode === 'deduct_comp' ? '扣除竞品波动净变化' : '自身变化幅度'}
                        </div>
                        <div
                          style={{
                            fontSize: 'var(--text-xl)',
                            fontWeight: 800,
                            marginTop: 4,
                            color:
                              (evalMode === 'deduct_comp' ? activeAttr.net_delta_pp : activeAttr.own_delta_pp) === null
                                ? 'var(--ink-muted)'
                                : ((evalMode === 'deduct_comp' ? activeAttr.net_delta_pp : activeAttr.own_delta_pp) ?? 0) <= 0
                                  ? 'var(--status-success)'
                                  : 'var(--status-danger)',
                          }}
                        >
                          {(() => {
                            const val = evalMode === 'deduct_comp' ? activeAttr.net_delta_pp : activeAttr.own_delta_pp;
                            if (val === null || val === undefined) return '待上线复测';
                            return `${val > 0 ? '+' : ''}${val.toFixed(1)}pp`;
                          })()}
                        </div>
                        <div style={{ fontSize: 11, color: 'var(--ink-muted)', marginTop: 2 }}>
                          负面率下降（负值）代表改善
                        </div>
                      </div>
                    </div>

                    {activeAttr.has_live_series && activeAttr.series.length > 0 && (
                      <BeforeAfterEffectChart
                        title={`${activeAttr.metric_label} · 专项周度走势`}
                        ownLabel="本品该主题负面率"
                        controlLabel="竞品同主题对照"
                        unit="%"
                        series={activeAttr.series}
                        showControl={evalMode === 'deduct_comp'}
                      />
                    )}

                    {/* Before vs After Quotes */}
                    <div className="grid-2">
                      <div className="stack-xs">
                        <strong style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                          改前典型原话（{activeAttr.before_quotes.length} 条）
                        </strong>
                        {activeAttr.before_quotes.length === 0 ? (
                          <div className="card-subtle" style={{ padding: 10, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                            暂无改前原话记录。
                          </div>
                        ) : (
                          activeAttr.before_quotes.map((q) => (
                            <div key={`pre-${q.voice_id}`} className="quote-card">
                              <div className="quote-meta">
                                <span>{q.platform_label} · {q.lang_cn}</span>
                                <span>{q.rating !== null ? `${q.rating}★` : '无星级'} · {q.occurred_at}</span>
                              </div>
                              <p className="quote-original">{q.original}</p>
                              {q.zh && <p className="quote-zh">{q.zh}</p>}
                            </div>
                          ))
                        )}
                      </div>
                      <div className="stack-xs">
                        <strong style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                          改后最新原话（{activeAttr.after_quotes.length} 条）
                        </strong>
                        {activeAttr.after_quotes.length === 0 ? (
                          <div className="card-subtle" style={{ padding: 10, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                            待专家落地并收到新评论后，这里自动展示改后买家原话对照。
                          </div>
                        ) : (
                          activeAttr.after_quotes.map((q) => (
                            <div key={`post-${q.voice_id}`} className="quote-card" style={{ borderLeft: '3px solid var(--status-success)' }}>
                              <div className="quote-meta">
                                <span>{q.platform_label} · {q.lang_cn}</span>
                                <span>{q.rating !== null ? `${q.rating}★` : '无星级'} · {q.occurred_at}</span>
                              </div>
                              <p className="quote-original">{q.original}</p>
                              {q.zh && <p className="quote-zh">{q.zh}</p>}
                            </div>
                          ))
                        )}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}
          </section>

          {/* Workspace overall reputation curve */}
          <section className="card stack-sm" aria-label="本工作区整体口碑走势">
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <div>
                <strong style={{ fontSize: 'var(--text-sm)' }}>本品与竞品对照周度口碑曲线（真实数据）</strong>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                  按工作区真实评论每周计算，空周如实留空不补齐 · 本品整体正向指数{' '}
                  {attribution?.own_positive_pct !== null && attribution?.own_positive_pct !== undefined
                    ? `${attribution.own_positive_pct.toFixed(1)}%`
                    : '样本不足'}
                  ，对照竞品均值{' '}
                  {attribution?.control_positive_pct !== null && attribution?.control_positive_pct !== undefined
                    ? `${attribution.control_positive_pct.toFixed(1)}%`
                    : '暂无'}
                </div>
              </div>
            </div>

            {attribution?.has_live_series && attribution.series.length > 0 ? (
              <BeforeAfterEffectChart
                title="工作区整体周度口碑指数（正向率）"
                ownLabel="本品正向指数"
                controlLabel="竞品对照基线"
                unit="%"
                series={attribution.series}
                showControl={evalMode === 'deduct_comp'}
              />
            ) : (
              <StateView
                kind="empty"
                variant="inline"
                title="暂无可绘制的周度口碑数据"
                message="评论入库后会自动生成本品与竞品对照趋势曲线。"
              />
            )}
          </section>

          {/* Optional collapsible sample preview */}
          <div className="card-subtle stack-sm">
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <div className="row" style={{ gap: 8 }}>
                <span className="sample-note">示例数据</span>
                <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                  想看专家执行落地后的 21 天完整归因回看样式？可手动展开示例，非本店数据。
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
              <div className="action-master-detail" style={{ marginTop: 8 }}>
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
                    title="示例：21 天口碑归因走势"
                    series={activeSample.series}
                    showControl={evalMode === 'deduct_comp'}
                  />
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    复检计划：{activeSample.retestSchedule}
                  </div>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
};
