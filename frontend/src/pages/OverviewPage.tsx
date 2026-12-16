import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  EFFECT_REVIEW_ITEMS,
  FindingItem,
  isExecutionCommand,
  OtherScenarioTile,
  OVERVIEW_FINDINGS,
  RolePerspective,
  ROLES,
  SAMPLE_SCENARIO_TILES,
} from '../data/mockData';
import { fmtNps } from '../data/format';
import { getOverview, getProducts, postActionHandoff, PRIMARY_PRODUCT_ID } from '../api/client';
import { useResource } from '../api/useResource';
import { LENS_KEY, trackEvent } from '../api/events';
import { LiveActionList } from '../components/LiveActionList';
import { FailureState, failureToastMessage, StaleBanner, StateView } from '../components/StateView';

interface Props {
  onSelectFinding: (finding: FindingItem) => void;
  onNavigate: (path: string, query?: string) => void;
  onToast: (msg: string) => void;
}

export const OverviewPage: React.FC<Props> = ({ onSelectFinding, onNavigate, onToast }) => {
  const [role, setRole] = useState<RolePerspective>('老板');
  const [query, setQuery] = useState('');
  const [handoffPrompt, setHandoffPrompt] = useState<string | null>(null);
  const [otherExpanded, setOtherExpanded] = useState(false);
  const [handoffCount, setHandoffCount] = useState(0);
  const [statsRes, reloadStats] = useResource(getOverview, [handoffCount]);
  const stats = statsRes.state === 'ready' ? statsRes.data : null;
  const [refreshRequested, setRefreshRequested] = useState(false);
  const [productsRes] = useResource(getProducts);
  const [showSample, setShowSample] = useState(false);
  const setupStage = stats?.setup_stage;
  const firstUse = setupStage === 'not_started' || setupStage === 'collecting';
  // Sample cards belong to the demo seller, so they must not open a drawer that hands off to this workspace.
  const selectFinding = (item: FindingItem): void =>
    firstUse ? onToast('这是示例数据。接入你的商品后，就能查看原话并交给 Sage App 的专家。') : onSelectFinding(item);

  const scenarioTiles = useMemo<OtherScenarioTile[]>(() => {
    const own =
      productsRes.state === 'ready'
        ? productsRes.data.own_products.find((p) => p.product_id === PRIMARY_PRODUCT_ID) ?? null
        : null;
    let nps: OtherScenarioTile;
    if (productsRes.state === 'loading') {
      nps = { id: 'os-nps', name: '推荐意愿 (NPS 估算)', headline: '读取中…', metricText: '正在读取商品数据', status: '读取中', detail: '', targetRoute: `/products/${PRIMARY_PRODUCT_ID}` };
    } else if (productsRes.state === 'failed' || !own) {
      nps = { id: 'os-nps', name: '推荐意愿 (NPS 估算)', headline: '暂未读取', metricText: '商品数据读取失败，这不代表没有数据', status: '读取失败', detail: '点开商品页重试。', targetRoute: `/products/${PRIMARY_PRODUCT_ID}` };
    } else if (own.nps_estimate === null || !own.nps_ci) {
      nps = { id: 'os-nps', name: '推荐意愿 (NPS 估算)', headline: '样本不足', metricText: `仅 ${own.samples} 条评论，不计算推荐值`, status: '关注', detail: own.title, targetRoute: `/products/${PRIMARY_PRODUCT_ID}` };
    } else {
      nps = {
        id: 'os-nps',
        name: '推荐意愿 (NPS 估算)',
        headline: `估算净推荐值 ${fmtNps(own.nps_estimate)}`,
        metricText: `95% 区间 ${fmtNps(own.nps_ci[0])} 至 ${fmtNps(own.nps_ci[1])} · 样本 ${own.samples} 条`,
        status: own.nps_estimate < 0 ? '关注' : '稳健',
        detail: `${own.title}：由公开评论星级与情感推算，是估算值，不是问卷结果。`,
        targetRoute: `/products/${PRIMARY_PRODUCT_ID}`,
      };
    }
    // The product page has no order or logistics source yet, so the overview must not show a rate either.
    const logistics: OtherScenarioTile = {
      id: 'os-logistics',
      name: '物流与包装破损',
      headline: '未接入',
      metricText: '未接入订单与物流数据，不显示 0',
      status: '未接入',
      detail: '接入订单、退货或物流工单后，按站点和通道计算破损、漏发与时效。',
      targetRoute: '/connectors',
    };
    return [nps, logistics, ...SAMPLE_SCENARIO_TILES];
  }, [productsRes]);

  const handleRefresh = () => {
    setRefreshRequested(true);
    reloadStats();
    onToast('已重新读取最新数据，不扣费。若仍显示过期，请到「连接与设置」检查对应数据源的同步。');
  };

  const focusUrgent = () => document.getElementById('urgent-heading')?.focus();

  const urgentItems = useMemo(() => {
    return [...OVERVIEW_FINDINGS.filter((f) => f.layer === 'urgent')].sort((a, b) => {
      if (a.isSafety && !b.isSafety) return -1;
      if (!a.isSafety && b.isSafety) return 1;
      return a.roleOrder[role] - b.roleOrder[role];
    });
  }, [role]);

  const opportunityItems = useMemo(() => {
    return [...OVERVIEW_FINDINGS.filter((f) => f.layer === 'opportunity')].sort(
      (a, b) => a.roleOrder[role] - b.roleOrder[role]
    );
  }, [role]);

  const homeViewSent = useRef(false);
  useEffect(() => {
    if (homeViewSent.current) return;
    homeViewSent.current = true;
    trackEvent('wb_home_view', {
      lens_selected: LENS_KEY[role],
      p0_count: urgentItems.filter((f) => f.isSafety).length,
      focus_count: urgentItems.length + opportunityItems.length,
    });
    // One event per visit to the overview, with the lens it opened on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const switchRole = (next: RolePerspective) => {
    if (next === role) return;
    trackEvent('wb_lens_switch', { from_lens: LENS_KEY[role], to_lens: LENS_KEY[next] });
    setRole(next);
  };

  const handleQuerySubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) return;
    if (isExecutionCommand(trimmed)) {
      setHandoffPrompt(trimmed);
      return;
    }
    setHandoffPrompt(null);
    onNavigate('/workbench/new', trimmed);
  };

  return (
    <div className="stack-lg">
      {/* Header & Role Switcher */}
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">
            {stats?.workspace_name ? `${stats.workspace_name} · 客户声音总览` : '客户声音总览'}
          </h1>
          <p className="page-subtitle">
            {stats && setupStage === 'not_started'
              ? '还没有监测商品 · '
              : stats
              ? `监测 ${stats.monitored_products_count} 个商品（含竞品 ${stats.competitor_products_count} 个）· 已收集 ${stats.total_voices.toLocaleString()} 条评论与脱敏工单，其中差评 ${stats.negative_voices} 条 · `
              : statsRes.state === 'loading'
                ? '正在读取监测范围 · '
                : '监测范围暂未读取成功 · '}
            {firstUse ? '接入数据后，这里按你的角色排序问题，安全项始终置顶。' : '视角切换仅调整排序与解读重点，不隐藏任何数据，安全项始终置顶。'}
          </p>
        </div>
        {(!firstUse || showSample) && (
        <div className="row">
          {!firstUse && (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => onNavigate('/onboarding')}
          >
            查看冷启动引导预览
          </button>
          )}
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
        )}
      </div>

      {statsRes.state === 'failed' && (
        <FailureState kind={statsRes.kind} what="总览统计" onRetry={reloadStats} variant="bar" />
      )}
      {statsRes.state === 'loading' && refreshRequested && (
        <StateView kind="loading" variant="bar" skeletonRows={1} loadingLabel="正在重新读取总览数据…" />
      )}
      <StaleBanner freshness={stats?.data_freshness} onRefresh={handleRefresh} />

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
            <div className="card-subtle row" role="note" style={{ gap: 8, padding: 12 }}>
              <span className="sample-note">示例数据</span>
              <span style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                下面是示例商家「暖芽母婴」的总览，只用来展示接入后的样子，不是你的店铺数据。
              </span>
            </div>
          )}
        </section>
      )}

      {/* Smart Query Bar */}
      {!firstUse && (
      <div className="stack-sm">
        <form className="query-bar" onSubmit={handleQuerySubmit} role="search" aria-label="智能查数">
          <span className="badge badge-info" aria-hidden="true">智能查数</span>
          <input
            type="text"
            className="query-input"
            aria-label="输入数据问题"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              if (handoffPrompt) setHandoffPrompt(null);
            }}
            placeholder="输入数据问题，例如：暖芽 Pro 德国站渗漏原话有哪些？或对比星护宝续航口碑（写作/发邮件请交给 Sage App 专家）"
          />
          <button type="submit" className="btn btn-primary btn-sm">
            查数据与原话
          </button>
        </form>

        <div className="row" style={{ gap: 8, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
          <span>快捷查数：</span>
          {[
            '对比暖芽 Pro 与星护宝续航评价',
            '暖芽 Mini 转接环退货相关原话',
            '帮我写一封德国站致歉邮件',
          ].map((preset) => (
            <button
              key={preset}
              type="button"
              className="btn btn-ghost btn-sm"
              style={{ border: '1px solid var(--border-hairline)', fontWeight: 500 }}
              onClick={() => {
                setQuery(preset);
                if (isExecutionCommand(preset)) {
                  setHandoffPrompt(preset);
                } else {
                  setHandoffPrompt(null);
                  onNavigate('/workbench/new', preset);
                }
              }}
            >
              {preset}
            </button>
          ))}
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
                  const result = await postActionHandoff({
                    product_id: PRIMARY_PRODUCT_ID,
                    title: prompt,
                    severity: 'P2',
                    item_type: 'action',
                  });
                  if (result.live && result.data) setHandoffCount((n) => n + 1);
                  onToast(
                    result.live && result.data
                      ? `已将相关原话与指标交给 Sage App 专家，当前状态：${result.data.status_cn}。请在 Sage App 中继续起草。`
                      : failureToastMessage(result.kind, '本次未能交接。', '请稍后重新交给 Sage App 专家。')
                  );
                }}
              >
                去 Sage App 交给专家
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
      </div>
      )}

      {/* Main 2-Column Layout: 3-Layer Focus + Right-Rail Effect Review */}
      {(!firstUse || showSample) && (
      <div className="overview-grid">
        <div className="stack-lg">
          {/* Layer 1: 现在要你处理 */}
          <section>
            <div className="section-heading">
              <h2 className="section-title" id="urgent-heading" tabIndex={-1}>
                <span>1. 现在要你处理</span>
                <span className="badge badge-danger">{urgentItems.length} 项紧急</span>
              </h2>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                安全风险始终置顶 · 点击卡片查看完整原话并打包交接
              </span>
            </div>

            <div className="stack-md">
              {urgentItems.map((item) => (
                <article
                  key={item.id}
                  className="card card-clickable"
                  style={{
                    borderLeft: item.isSafety
                      ? '4px solid var(--status-danger)'
                      : '4px solid var(--status-warning)',
                  }}
                  onClick={() => selectFinding(item)}
                >
                  <div className="row-between" style={{ marginBottom: 8 }}>
                    <div className="row" style={{ gap: 8 }}>
                      {item.isSafety ? (
                        <span className="badge badge-danger">安全置顶 · P0</span>
                      ) : (
                        <span className="badge badge-warning">{item.priority} · {item.category}</span>
                      )}
                      <span className="badge badge-neutral">{item.sku}</span>
                    </div>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm card-link-btn"
                      aria-label={`查看原话与打包交接：${item.title}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        selectFinding(item);
                      }}
                    >
                      查看原话与打包交接 →
                    </button>
                  </div>

                  <h3 style={{ margin: '0 0 6px', fontSize: 'var(--text-md)', fontWeight: 700 }}>
                    {item.title}
                  </h3>
                  <p style={{ margin: '0 0 12px', fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                    {item.summary}
                  </p>

                  <div className="tuple-strip" style={{ marginBottom: 10 }}>
                    <div className="tuple-item">
                      <span className="tuple-label">{item.metric.rateLabel}</span>
                      <span className="tuple-value" style={{ color: item.isSafety ? 'var(--status-danger)' : 'var(--chart-blue-1)' }}>
                        {item.metric.rate}
                      </span>
                    </div>
                    <div className="tuple-item">
                      <span className="tuple-label">分子 / 分母</span>
                      <span className="tuple-value">
                        {item.metric.numerator} / {item.metric.denominator}
                      </span>
                    </div>
                    <div className="tuple-item">
                      <span className="tuple-label">95% 稳定区间</span>
                      <span className="tuple-value">{item.metric.range95}</span>
                    </div>
                    <div className="tuple-item">
                      <span className="tuple-label">环比变化</span>
                      <span className="tuple-value">{item.metric.delta}</span>
                    </div>
                  </div>

                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--chart-blue-6)', fontWeight: 500 }}>
                    [{role}视角关注] {item.roleNote[role]}
                  </div>
                </article>
              ))}
            </div>
          </section>

          {/* Layer 2: 值得抓住的机会 */}
          <section>
            <div className="section-heading">
              <h2 className="section-title">
                <span>2. 值得抓住的机会</span>
                <span className="badge badge-info">{opportunityItems.length} 项高价值</span>
              </h2>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                按「{role}」视角排序
              </span>
            </div>

            <div className="grid-2">
              {opportunityItems.map((item) => (
                <article
                  key={item.id}
                  className="card card-clickable"
                  style={{ borderTop: '3px solid var(--chart-blue-2)' }}
                  onClick={() => selectFinding(item)}
                >
                  <div className="row-between" style={{ marginBottom: 8 }}>
                    <span className="badge badge-info">{item.category}</span>
                    <span className="badge badge-neutral">{item.sku}</span>
                  </div>
                  <h3 style={{ margin: '0 0 6px', fontSize: 'var(--text-base)', fontWeight: 700, lineHeight: 1.45 }}>
                    {item.title}
                  </h3>
                  <p style={{ margin: '0 0 12px', fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    {item.summary}
                  </p>
                  <div className="tuple-strip" style={{ marginBottom: 10 }}>
                    <div className="tuple-item">
                      <span className="tuple-label">{item.metric.rateLabel}</span>
                      <span className="tuple-value" style={{ color: 'var(--chart-blue-1)' }}>
                        {item.metric.rate}
                      </span>
                    </div>
                    <div className="tuple-item">
                      <span className="tuple-label">样本</span>
                      <span className="tuple-value">
                        {item.metric.numerator}/{item.metric.denominator}
                      </span>
                    </div>
                    <div className="tuple-item">
                      <span className="tuple-label">95% 区间</span>
                      <span className="tuple-value">{item.metric.range95}</span>
                    </div>
                  </div>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginBottom: 8 }}>
                    [{role}关注] {item.roleNote[role]}
                  </div>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm card-link-btn"
                    aria-label={`查看原话：${item.title}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      selectFinding(item);
                    }}
                  >
                    查看原话 →
                  </button>
                </article>
              ))}
            </div>
          </section>

          {/* Layer 3: 其他经营场景 */}
          <section className="card-subtle">
            <div className="row-between" style={{ marginBottom: otherExpanded ? 14 : 0 }}>
              <div className="row" style={{ gap: 8 }}>
                <h2 className="section-title">3. 其他经营场景</h2>
                <span className="badge badge-neutral">NPS · 物流 · 问答 · AI 可见度</span>
              </div>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setOtherExpanded((v) => !v)}
              >
                {otherExpanded ? '收起摘要' : '展开全部 4 项'}
              </button>
            </div>

            {!otherExpanded ? (
              <div className="row" style={{ marginTop: 10, gap: 10 }}>
                {scenarioTiles.map((tile) => (
                  <button
                    key={tile.id}
                    type="button"
                    className="btn btn-secondary btn-sm"
                    style={{ fontWeight: 500 }}
                    onClick={() => onNavigate(tile.targetRoute)}
                  >
                    <span>{tile.name}</span>
                    <strong style={{ color: 'var(--chart-blue-1)' }}>{tile.headline}</strong>
                    {tile.sample && <span className="sample-note">示例数据</span>}
                  </button>
                ))}
              </div>
            ) : (
              <div className="grid-2">
                {scenarioTiles.map((tile) => (
                  <button
                    key={tile.id}
                    type="button"
                    className="card card-clickable card-button"
                    style={{ padding: 14 }}
                    onClick={() => onNavigate(tile.targetRoute)}
                  >
                    <div className="row-between" style={{ marginBottom: 4 }}>
                      <strong style={{ fontSize: 'var(--text-sm)' }}>{tile.name}</strong>
                      <span className="row" style={{ gap: 6 }}>
                        {tile.sample && <span className="sample-note">示例数据</span>}
                        <span
                          className={`badge ${
                            tile.status === '关注'
                              ? 'badge-warning'
                              : tile.status === '机会'
                                ? 'badge-info'
                                : tile.status === '稳健'
                                  ? 'badge-success'
                                  : 'badge-neutral'
                          }`}
                        >
                          {tile.status}
                        </span>
                      </span>
                    </div>
                    <div style={{ fontSize: 'var(--text-md)', fontWeight: 700, color: 'var(--chart-blue-1)', marginBottom: 4 }}>
                      {tile.headline}
                    </div>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginBottom: 6 }}>
                      {tile.metricText}
                    </div>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                      {tile.detail}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </section>
        </div>

        {/* Right Rail: 口碑效果回看 (Read-only synced from Sage App) */}
        <aside className="card stack-md" aria-label="口碑效果回看">
          <div className="row-between">
            <div>
              <h2 className="section-title">口碑效果回看</h2>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                只读同步自 Sage App 专家执行进度
              </div>
            </div>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => onNavigate('/actions')}
            >
              全部 →
            </button>
          </div>

          <div className="stack-sm">
            <div className="row-between">
              <strong style={{ fontSize: 'var(--text-sm)' }}>最新交接</strong>
              {stats && (
                <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                  进行中 {stats.open_action_items} 项
                </span>
              )}
            </div>
            <LiveActionList
              compact
              limit={3}
              refreshKey={handoffCount}
              emptyActionLabel="去挑选要处理的问题"
              onEmptyAction={focusUrgent}
            />
          </div>

          <div className="row-between">
            <strong style={{ fontSize: 'var(--text-sm)' }}>21 天口碑变化</strong>
            <span className="sample-note">示例数据</span>
          </div>

          <div className="stack-sm">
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

          <div
            style={{
              fontSize: 'var(--text-xs)',
              color: 'var(--ink-muted)',
              borderTop: '1px solid var(--border-hairline)',
              paddingTop: 10,
            }}
          >
            提示：如需调整执行方案或审批对外内容，请前往 Sage App 与专家协作，本栏自动回传状态与 21 天口碑变化。
          </div>
        </aside>
      </div>
      )}
    </div>
  );
};
