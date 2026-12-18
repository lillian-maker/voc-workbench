import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  DEMO_PREVIEW_FINDINGS,
  EFFECT_REVIEW_ITEMS,
  FindingItem,
  isExecutionCommand,
  OtherScenarioTile,
  RolePerspective,
  ROLES,
  SAMPLE_SCENARIO_TILES,
} from '../data/mockData';
import { findingFromApi } from '../data/findings';
import { fmtNps } from '../data/format';
import { getOverview, getProducts, postActionHandoff, SliceFilters } from '../api/client';
import { useResource } from '../api/useResource';
import { LENS_KEY, trackEvent } from '../api/events';
import { LiveActionList } from '../components/LiveActionList';
import { hasActiveSliceFilters, SliceFilterBar } from '../components/SliceFilterBar';
import { FailureState, failureToastMessage, StaleBanner, StateView } from '../components/StateView';

interface Props {
  refreshVersion?: number;
  onSelectFinding: (finding: FindingItem) => void;
  onNavigate: (path: string, query?: string) => void;
  onToast: (msg: string) => void;
}

export const OverviewPage: React.FC<Props> = ({ refreshVersion = 0, onSelectFinding, onNavigate, onToast }) => {
  const [role, setRole] = useState<RolePerspective>('老板');
  const [query, setQuery] = useState('');
  const [queryFocused, setQueryFocused] = useState(false);
  const [handoffPrompt, setHandoffPrompt] = useState<string | null>(null);
  const [otherExpanded, setOtherExpanded] = useState(false);
  const [showAllFindings, setShowAllFindings] = useState(false);
  const [filters, setFilters] = useState<SliceFilters>({
    window_days: null,
    country: null,
    source_domain: null,
    include_vine: false,
  });
  const [handoffCount, setHandoffCount] = useState(0);
  const filtersKey = JSON.stringify(filters);
  const [statsRes, reloadStats] = useResource(
    () => getOverview({ ...filters, all: showAllFindings }),
    [handoffCount, refreshVersion, filtersKey, showAllFindings]
  );
  const stats = statsRes.state === 'ready' ? statsRes.data : null;
  const [refreshRequested, setRefreshRequested] = useState(false);
  const [productsRes] = useResource(() => getProducts(filters), [filtersKey]);
  const [showSample, setShowSample] = useState(false);
  const setupStage = stats?.setup_stage;
  const firstUse = setupStage === 'not_started' || setupStage === 'collecting';
  const primaryOwn =
    productsRes.state === 'ready' ? productsRes.data.own_products[0] ?? null : null;
  const primaryProductId = stats?.primary_product_id ?? primaryOwn?.product_id ?? null;

  // Sample cards belong to the demo seller, so they must not open a drawer that hands off to this workspace.
  const selectFinding = (item: FindingItem): void =>
    firstUse || item.isSample
      ? onToast('这是示例数据。接入你的商品后，就能查看原话并交给 Sage App 的专家。')
      : onSelectFinding(item);

  // NPS lives in the top KPI pulse tile to avoid duplicating it as a peer card in Section 3.
  const scenarioTiles = useMemo<OtherScenarioTile[]>(() => {
    const logistics: OtherScenarioTile = {
      id: 'os-logistics',
      name: '物流与包装破损',
      headline: '未接入',
      metricText: '未接入订单与物流数据，不显示 0',
      status: '未接入',
      detail: '接入订单、退货或物流工单后，按站点和通道计算破损、漏发与时效。',
      targetRoute: '/connectors',
    };
    return [logistics, ...SAMPLE_SCENARIO_TILES];
  }, []);

  const headerSubtitle = useMemo(() => {
    if (stats && setupStage === 'not_started') {
      return '还没有监测商品 · 接入数据后，这里按你的角色排序问题，安全项始终置顶。';
    }
    if (stats && setupStage === 'collecting') {
      return `已监测 ${stats.monitored_products_count} 款商品（收集中）· 接入数据后，这里按你的角色排序问题，安全项始终置顶。`;
    }
    if (!stats) {
      return statsRes.state === 'loading'
        ? '正在读取监测范围 · 视角切换仅调整优先级，安全项始终置顶。'
        : '监测范围暂未读取成功 · 视角切换仅调整优先级，安全项始终置顶。';
    }
    const ownProductCount =
      stats.own_products_count ??
      (productsRes.state === 'ready'
        ? productsRes.data.own_products.length
        : Math.max(0, stats.monitored_products_count - stats.competitor_products_count));
    const compProductCount = stats.competitor_products_count;
    if (productsRes.state === 'ready') {
      const ownSamples = productsRes.data.own_products.reduce((sum, p) => sum + p.samples, 0);
      const compSamples = productsRes.data.competitor_products.reduce((sum, p) => sum + p.samples, 0);
      const extraSignals = Math.max(0, stats.total_voices - ownSamples - compSamples);
      const ownDetail =
        extraSignals > 0
          ? `已收集 ${ownSamples} 条有效评价，另含 ${extraSignals} 条退货/工单`
          : `已收集 ${ownSamples} 条有效评价`;
      return `本品 ${ownProductCount} 款（${ownDetail}）· 对比竞品 ${compProductCount} 款（${compSamples} 条）· 视角切换仅调整优先级，安全项始终置顶`;
    }
    return `本品 ${ownProductCount} 款 · 对比竞品 ${compProductCount} 款（已收集 ${stats.total_voices.toLocaleString()} 条声音）· 视角切换仅调整优先级，安全项始终置顶`;
  }, [stats, statsRes.state, setupStage, productsRes]);

  const quickQueryIntents = useMemo(() => {
    const productName = primaryOwn?.title ?? '主力本品';
    return [
      { label: '近期差评主题', query: `${productName} 近期差评集中在哪些主题` },
      { label: '竞品好评对比', query: `${productName} 与竞品好评对比` },
      { label: '近 30 天渗漏原话', query: `${productName} 近 30 天退货与渗漏原话` },
    ];
  }, [primaryOwn?.title]);

  const handleRefresh = () => {
    setRefreshRequested(true);
    reloadStats();
    onToast('已重新读取最新数据，不扣费。若仍显示过期，请到「连接与设置」检查对应数据源的同步。');
  };

  const focusUrgent = () => document.getElementById('urgent-heading')?.focus();

  const activeFindings = useMemo<FindingItem[]>(() => {
    if (firstUse && showSample) return DEMO_PREVIEW_FINDINGS;
    if (!stats?.findings) return [];
    return stats.findings.map(findingFromApi);
  }, [firstUse, showSample, stats?.findings]);

  const urgentItems = useMemo(() => {
    return [...activeFindings.filter((f) => f.layer === 'urgent')].sort((a, b) => {
      if (a.isSafety && !b.isSafety) return -1;
      if (!a.isSafety && b.isSafety) return 1;
      return a.roleOrder[role] - b.roleOrder[role];
    });
  }, [activeFindings, role]);

  const opportunityItems = useMemo(() => {
    return [...activeFindings.filter((f) => f.layer === 'opportunity')].sort(
      (a, b) => a.roleOrder[role] - b.roleOrder[role]
    );
  }, [activeFindings, role]);

  // Pick a single leading competitor-gap takeaway for the matrix entry bar without repeating the cards.
  const leadingGap = useMemo(() => {
    const gaps = stats?.competitor_gap_opportunities ?? [];
    if (gaps.length === 0) return null;
    const shownThemeIds = new Set(opportunityItems.map((item) => item.themeId).filter(Boolean));
    return gaps.find((g) => !shownThemeIds.has(g.theme_id)) ?? gaps[0];
  }, [stats?.competitor_gap_opportunities, opportunityItems]);

  const totalActionsCount = stats?.kpi_pulse?.total_actions_count ?? stats?.open_action_items ?? 0;
  const activeActionsCount = stats?.kpi_pulse?.active_actions_count ?? stats?.open_action_items ?? 0;
  const hasActionsToExpand = totalActionsCount > 0 || (firstUse && showSample);

  const homeViewSent = useRef(false);
  useEffect(() => {
    if (homeViewSent.current || statsRes.state !== 'ready') return;
    homeViewSent.current = true;
    trackEvent('wb_home_view', {
      lens_selected: LENS_KEY[role],
      p0_count: urgentItems.filter((f) => f.isSafety).length,
      focus_count: urgentItems.length + opportunityItems.length,
    });
    // One event per visit to the overview, once real stats are loaded.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statsRes.state]);

  const switchRole = (next: RolePerspective) => {
    if (next === role) return;
    trackEvent('wb_lens_switch', { from_lens: LENS_KEY[role], to_lens: LENS_KEY[next] });
    setRole(next);
  };

  const runQuickQuery = (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed) return;
    setQueryFocused(false);
    if (isExecutionCommand(trimmed)) {
      setHandoffPrompt(trimmed);
      return;
    }
    setHandoffPrompt(null);
    onNavigate('/workbench/new', trimmed);
  };

  const handleQuerySubmit = (e: React.FormEvent) => {
    e.preventDefault();
    runQuickQuery(query);
  };

  const roleSwitcherControl = (
    <div className="slice-filter-group">
      <span className="slice-filter-label">视角</span>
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
  );

  return (
    <div className="stack-md">
      {/* Zone 1: 顶部紧凑概览区 */}
      <div className="overview-top-stack">
        <div className="page-header overview-header" style={{ marginBottom: 0 }}>
          <div style={{ minWidth: 0, flex: '1 1 420px' }}>
            <h1 className="page-title">
              {stats?.workspace_name ? `${stats.workspace_name} · 客户声音总览` : '客户声音总览'}
            </h1>
            <p className="page-subtitle">{headerSubtitle}</p>
          </div>

          {!firstUse && (
            <div className="overview-header-actions">
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => onNavigate('/onboarding')}
              >
                新增监测商品与建档
              </button>

              <div
                className="quick-query-wrap"
                onBlur={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                    setQueryFocused(false);
                  }
                }}
              >
                <form
                  className="query-bar quick-query-bar"
                  onSubmit={handleQuerySubmit}
                  role="search"
                  aria-label="智能查数"
                >
                  <input
                    type="text"
                    className="query-input"
                    aria-label="输入数据问题"
                    value={query}
                    onFocus={() => setQueryFocused(true)}
                    onKeyDown={(e) => {
                      if (e.key === 'Escape') setQueryFocused(false);
                    }}
                    onChange={(e) => {
                      setQuery(e.target.value);
                      if (handoffPrompt) setHandoffPrompt(null);
                    }}
                    placeholder="快速问数，如：近期差评主题…"
                  />
                  <button type="submit" className="btn btn-primary btn-sm">
                    查数
                  </button>
                </form>

                {queryFocused && (
                  <div className="quick-query-popover" role="region" aria-label="快捷查数建议">
                    <div className="row-between" style={{ marginBottom: 6, gap: 8 }}>
                      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', fontWeight: 600 }}>
                        快捷查数
                      </span>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => {
                          setQueryFocused(false);
                          onNavigate('/workbench/new');
                        }}
                      >
                        多轮与复杂查数前往「查数」页 →
                      </button>
                    </div>
                    <div className="row" style={{ gap: 6 }}>
                      {quickQueryIntents.map((intent) => (
                        <button
                          key={intent.label}
                          type="button"
                          className="btn btn-secondary btn-sm"
                          style={{ fontWeight: 500 }}
                          onClick={() => {
                            setQuery(intent.query);
                            runQuickQuery(intent.query);
                          }}
                        >
                          {intent.label}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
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
                  if (!primaryProductId) {
                    onToast('当前工作区还没有监测商品，请先添加商品后再交接给专家。');
                    return;
                  }
                  const result = await postActionHandoff({
                    product_id: primaryProductId,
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

        {statsRes.state === 'failed' && (
          <FailureState kind={statsRes.kind} what="总览统计" onRetry={reloadStats} variant="bar" />
        )}
        {statsRes.state === 'loading' && refreshRequested && (
          <StateView kind="loading" variant="bar" skeletonRows={1} loadingLabel="正在重新读取总览数据…" />
        )}
        <StaleBanner compact freshness={stats?.data_freshness} onRefresh={handleRefresh} />

        {/* Merged Perspective & Global Slice Control Bar */}
        {!firstUse && stats && (
          <SliceFilterBar
            compact
            leadingSlot={roleSwitcherControl}
            filters={filters}
            available={stats.available_filters}
            vineExcludedCount={stats.vine_excluded_count}
            onChange={setFilters}
          />
        )}

        {/* 4-Tile Executive Health Pulse */}
        {!firstUse && stats?.kpi_pulse && (
          <section className="kpi-pulse-grid" aria-label="经营健康脉搏">
            <button
              type="button"
              className="kpi-pulse-tile"
              onClick={() => onNavigate(primaryOwn ? `/products/${primaryOwn.product_id}` : '/products')}
            >
              <span className="kpi-pulse-label">本品综合星级 · 健康分</span>
              <div className="kpi-pulse-value-row">
                <strong className="kpi-pulse-value">
                  {stats.kpi_pulse.own_avg_rating !== null ? `${stats.kpi_pulse.own_avg_rating.toFixed(2)}★` : '—'}
                </strong>
                {stats.kpi_pulse.rating_delta_30d !== null && (
                  <span
                    className={`badge ${stats.kpi_pulse.rating_delta_30d >= 0 ? 'badge-success' : 'badge-danger'}`}
                  >
                    近30天 {stats.kpi_pulse.rating_delta_30d >= 0 ? '+' : ''}
                    {stats.kpi_pulse.rating_delta_30d.toFixed(2)}
                  </span>
                )}
              </div>
              <span className="kpi-pulse-sub">
                健康分 {stats.kpi_pulse.own_health_score !== null ? stats.kpi_pulse.own_health_score.toFixed(1) : '—'} · 点击看单品详情
              </span>
            </button>

            <button
              type="button"
              className={`kpi-pulse-tile ${stats.kpi_pulse.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
              onClick={focusUrgent}
            >
              <span className="kpi-pulse-label">安全预警（P0 置顶）</span>
              <div className="kpi-pulse-value-row">
                <strong
                  className="kpi-pulse-value"
                  style={{
                    color: stats.kpi_pulse.p0_safety_count > 0 ? 'var(--status-danger)' : 'var(--status-success)',
                  }}
                >
                  {stats.kpi_pulse.p0_safety_count} 项
                </strong>
                <span className="badge badge-neutral">共 {stats.kpi_pulse.urgent_count} 项待处理</span>
              </div>
              <span className="kpi-pulse-sub">安全项始终置顶 · 点击定位处理</span>
            </button>

            <button
              type="button"
              className="kpi-pulse-tile"
              onClick={() => onNavigate(primaryOwn ? `/products/${primaryOwn.product_id}` : '/products')}
            >
              <span className="kpi-pulse-label">综合估算 NPS（公开评论推算）</span>
              <div className="kpi-pulse-value-row">
                <strong className="kpi-pulse-value">{fmtNps(stats.kpi_pulse.own_nps_estimate)}</strong>
                {stats.kpi_pulse.nps_gap_vs_comp !== null && (
                  <span
                    className={`badge ${stats.kpi_pulse.nps_gap_vs_comp >= 0 ? 'badge-success' : 'badge-warning'}`}
                  >
                    较竞品中位数 {stats.kpi_pulse.nps_gap_vs_comp >= 0 ? '+' : ''}
                    {stats.kpi_pulse.nps_gap_vs_comp.toFixed(1)}
                  </span>
                )}
              </div>
              <span className="kpi-pulse-sub">
                {primaryOwn?.nps_ci
                  ? `95% 区间 ${fmtNps(primaryOwn.nps_ci[0])} 至 ${fmtNps(primaryOwn.nps_ci[1])}${
                      stats.kpi_pulse.competitor_nps_median !== null
                        ? ` · 竞品中位 ${fmtNps(stats.kpi_pulse.competitor_nps_median)}`
                        : ''
                    }`
                  : stats.kpi_pulse.competitor_nps_median !== null
                    ? `竞品中位数 ${fmtNps(stats.kpi_pulse.competitor_nps_median)} · 点看 NPS 归因`
                    : '竞品不足 3 款，暂不出中位数对照'}
              </span>
            </button>

            <button type="button" className="kpi-pulse-tile" onClick={() => onNavigate('/actions')}>
              <span className="kpi-pulse-label">改良闭环进度（同步自专家）</span>
              <div className="kpi-pulse-value-row">
                <strong className="kpi-pulse-value">{stats.kpi_pulse.active_actions_count} 项进行中</strong>
                {stats.kpi_pulse.relapsed_actions_count > 0 && (
                  <span className="badge badge-danger">复发 {stats.kpi_pulse.relapsed_actions_count}</span>
                )}
              </div>
              <span className="kpi-pulse-sub">
                已改善 {stats.kpi_pulse.improved_actions_count} 项 · 累计交接 {stats.kpi_pulse.total_actions_count} 项
              </span>
            </button>
          </section>
        )}
      </div>

      {!firstUse && stats && stats.total_voices === 0 && hasActiveSliceFilters(filters) && (
        <StateView
          kind="empty"
          variant="inline"
          title="当前筛选范围内暂无符合条件的评价"
          message="可放宽时间窗、站点或渠道条件查看完整结论。"
          actionLabel="重置筛选"
          onAction={() => setFilters({ window_days: null, country: null, source_domain: null, include_vine: false })}
        />
      )}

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
            <div className="card-subtle row-between" role="note" style={{ gap: 8, padding: 12 }}>
              <div className="row" style={{ gap: 8 }}>
                <span className="sample-note">示例数据</span>
                <span style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                  下面是示例商家「暖芽母婴」的总览，只用来展示接入后的样子，不是你的店铺数据。
                </span>
              </div>
              {roleSwitcherControl}
            </div>
          )}
        </section>
      )}

      {/* Main Decision-Urgency Flow: Zone 2 (Urgent) -> Zone 3 (Opportunities) -> Zone 4 (Secondary & Effect Review) */}
      {(!firstUse || showSample) && (
        <div className="stack-lg">
          {/* Zone 2: 第一核心区 — 1. 现在要你处理 */}
          <section>
            <div className="section-heading">
              <h2 className="section-title" id="urgent-heading" tabIndex={-1}>
                <span>1. 现在要你处理</span>
                <span className="badge badge-danger">
                  {showAllFindings
                    ? `共 ${urgentItems.length} 项`
                    : `${urgentItems.length} 项重点${
                        stats && (stats.all_urgent_count ?? 0) > urgentItems.length
                          ? ` / 共 ${stats.all_urgent_count} 项`
                          : ''
                      }`}
                </span>
              </h2>
              <div className="row" style={{ gap: 8 }}>
                <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  安全风险始终置顶 · 点开卡片查看全部原话与 12 周趋势
                </span>
                {!firstUse &&
                  stats &&
                  ((stats.all_urgent_count ?? 0) + (stats.all_opportunity_count ?? 0) > activeFindings.length ||
                    showAllFindings) && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      style={{ border: '1px solid var(--border-hairline)' }}
                      onClick={() => setShowAllFindings((v) => !v)}
                    >
                      {showAllFindings
                        ? '收起至重点聚焦'
                        : `展开全部发现（共 ${(stats.all_urgent_count ?? 0) + (stats.all_opportunity_count ?? 0)} 项）`}
                    </button>
                  )}
              </div>
            </div>

            <div className="stack-md">
              {!firstUse && statsRes.state === 'loading' && (
                <StateView kind="loading" variant="block" skeletonRows={2} loadingLabel="正在读取本工作区重点发现…" />
              )}
              {!firstUse && statsRes.state === 'ready' && urgentItems.length === 0 && (
                <StateView
                  kind="empty"
                  variant="inline"
                  title="当前暂无需要立刻处理的负面发现"
                  message="已收集的可计数评价中暂无明显负面集中项，系统会持续监测并自动置顶任何安全提醒。"
                />
              )}
              {urgentItems.map((item) => (
                <article
                  key={item.id}
                  className="card card-clickable finding-card-compact"
                  data-insufficient={item.insufficientSample ? 'true' : 'false'}
                  style={{
                    borderLeft: item.isSafety
                      ? '4px solid var(--status-danger)'
                      : '4px solid var(--status-warning)',
                  }}
                  onClick={() => selectFinding(item)}
                >
                  <div className="row-between" style={{ marginBottom: 6 }}>
                    <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                      {item.isSafety ? (
                        <span className="badge badge-danger">安全置顶 · P0</span>
                      ) : (
                        <span className="badge badge-warning">{item.priority} · {item.category}</span>
                      )}
                      {item.priorityReason && !item.isSafety && (
                        <span className="badge badge-neutral">{item.priorityReason}</span>
                      )}
                      {item.insufficientSample && <span className="badge badge-neutral">样本不足</span>}
                      {item.actionStatusLabel && <span className="badge badge-info">{item.actionStatusLabel}</span>}
                      {item.isSample && <span className="sample-note">示例数据</span>}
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

                  <div className="finding-headline-row">
                    <h3 style={{ margin: 0, fontSize: 'var(--text-md)', fontWeight: 700 }}>{item.title}</h3>
                    <div className="finding-metric-inline">
                      <span className="finding-metric-big" style={{ color: item.isSafety ? 'var(--status-danger)' : 'var(--chart-blue-1)' }}>
                        {item.insufficientSample ? '样本不足' : item.metric.rate}
                      </span>
                      <span className="finding-metric-meta">
                        {item.metric.rateLabel} · {item.metric.numerator} / {item.metric.denominator}
                        {!item.insufficientSample && ` · 95% 区间 ${item.metric.range95} · 环比 ${item.metric.delta}`}
                      </span>
                    </div>
                  </div>

                  <p style={{ margin: '6px 0 8px', fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                    {item.summary}
                  </p>

                  {item.quotes.length > 0 && (
                    <div className="card-subtle" style={{ padding: '7px 10px', fontSize: 'var(--text-xs)', marginBottom: 8 }}>
                      <div className="row-between" style={{ color: 'var(--ink-muted)', marginBottom: 2, gap: 6 }}>
                        <span>
                          代表原话：{item.quotes[0].platform} · {item.quotes[0].langLabel}
                          {item.quotes[0].rating !== null ? ` · ${item.quotes[0].rating}★` : ''} · {item.quotes[0].date}
                        </span>
                        {item.quotes.length > 1 && (
                          <span style={{ color: 'var(--chart-blue-1)', fontWeight: 600 }}>
                            + 其余 {item.quotes.length - 1} 条原话在抽屉核验
                          </span>
                        )}
                      </div>
                      <div style={{ color: 'var(--ink-primary)' }}>{item.quotes[0].original}</div>
                      {item.quotes[0].zh && (
                        <div style={{ color: 'var(--ink-secondary)', marginTop: 2 }}>中文对照：{item.quotes[0].zh}</div>
                      )}
                    </div>
                  )}

                  <div className="row-between" style={{ gap: 8, flexWrap: 'wrap', fontSize: 'var(--text-xs)' }}>
                    <span style={{ color: 'var(--chart-blue-6)', fontWeight: 500 }}>
                      [{role}视角关注] {item.roleNote[role]}
                    </span>
                    <span style={{ color: 'var(--ink-muted)' }}>
                      推荐交接：{item.handoffTarget}
                    </span>
                  </div>
                </article>
              ))}
            </div>
          </section>

          {/* Zone 3: 第二核心区 — 2. 值得抓住的机会 */}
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

            {!firstUse && statsRes.state === 'ready' && opportunityItems.length === 0 ? (
              <StateView
                kind="empty"
                variant="inline"
                title="当前暂无可展示的正向卖点机会"
                message="随着更多好评与多语种评论入库，系统会自动汇总高频优势主题。"
              />
            ) : (
              <div className="grid-2">
                {opportunityItems.map((item) => (
                  <article
                    key={item.id}
                    className="card card-clickable finding-card-compact"
                    data-insufficient={item.insufficientSample ? 'true' : 'false'}
                    style={{ borderTop: '3px solid var(--chart-blue-2)' }}
                    onClick={() => selectFinding(item)}
                  >
                    <div className="row-between" style={{ marginBottom: 6, gap: 6, flexWrap: 'wrap' }}>
                      <div className="row" style={{ gap: 6 }}>
                        <span className={`badge ${item.opportunityType === '竞品短板反击' ? 'badge-success' : 'badge-info'}`}>
                          {item.opportunityType ?? item.category}
                        </span>
                        {item.insufficientSample && <span className="badge badge-neutral">样本不足</span>}
                        {item.actionStatusLabel && <span className="badge badge-success">{item.actionStatusLabel}</span>}
                        {item.isSample && <span className="sample-note">示例数据</span>}
                      </div>
                      <span className="badge badge-neutral">{item.sku}</span>
                    </div>
                    <h3 style={{ margin: '0 0 4px', fontSize: 'var(--text-base)', fontWeight: 700, lineHeight: 1.45 }}>
                      {item.title}
                    </h3>
                    <div className="finding-metric-inline" style={{ marginBottom: 6 }}>
                      <span className="finding-metric-big" style={{ color: 'var(--chart-blue-1)' }}>
                        {item.insufficientSample ? '样本不足' : item.metric.rate}
                      </span>
                      <span className="finding-metric-meta">
                        {item.metric.rateLabel} · {item.metric.numerator}/{item.metric.denominator}
                        {!item.insufficientSample && ` · 区间 ${item.metric.range95} · ${item.metric.delta}`}
                      </span>
                    </div>
                    <p style={{ margin: '0 0 8px', fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                      {item.summary}
                    </p>
                    {item.quotes.length > 0 && (
                      <div className="card-subtle" style={{ padding: '6px 10px', fontSize: 'var(--text-xs)', marginBottom: 8 }}>
                        <div className="row-between" style={{ color: 'var(--ink-muted)', marginBottom: 2 }}>
                          <span>
                            {item.quotes[0].platform} · {item.quotes[0].langLabel}
                          </span>
                          {item.quotes.length > 1 && <span>+{item.quotes.length - 1} 条</span>}
                        </div>
                        <div style={{ color: 'var(--ink-primary)' }}>{item.quotes[0].original}</div>
                        {item.quotes[0].zh && (
                          <div style={{ color: 'var(--ink-secondary)', marginTop: 2 }}>中文对照：{item.quotes[0].zh}</div>
                        )}
                      </div>
                    )}
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginBottom: 6 }}>
                      [{role}关注] {item.roleNote[role]}
                    </div>
                    <div className="row-between" style={{ gap: 8 }}>
                      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                        推荐交接：{item.handoffTarget}
                      </span>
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
                    </div>
                  </article>
                ))}
              </div>
            )}

            {/* Single compact 1+10 Competitor Matrix entry strip */}
            {!firstUse && (
              <div className="card-subtle overview-matrix-strip" style={{ marginTop: 12 }}>
                <div className="row" style={{ gap: 8, minWidth: 0 }}>
                  <span className="badge badge-success">竞品对比领先</span>
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    {leadingGap
                      ? `「${leadingGap.theme_name}」本品领先 ${leadingGap.competitor_count} 款竞品中位约 ${leadingGap.advantage_pp.toFixed(1)}pp（竞品中位负面率 ${leadingGap.competitor_median_neg_pct.toFixed(1)}%）`
                      : '在商品页查看本品与竞品在高频主题上的短板、卖点与热度对照'}
                  </span>
                </div>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => onNavigate('/products')}
                >
                  查看 1+10 竞品对比矩阵 →
                </button>
              </div>
            )}
          </section>

          {/* Zone 4: 第三扩展区（降权收纳：3. 其他经营场景 + 口碑效果回看） */}
          <div className="stack-md">
            <section className="card-subtle">
              <div className="row-between" style={{ marginBottom: otherExpanded ? 14 : 0 }}>
                <div className="row" style={{ gap: 8 }}>
                  <h2 className="section-title">3. 其他经营场景</h2>
                  <span className="badge badge-neutral">物流 · 问答 · AI 可见度</span>
                </div>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setOtherExpanded((v) => !v)}
                >
                  {otherExpanded ? '收起摘要' : `展开全部 ${scenarioTiles.length} 项`}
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
                <div className="grid-3">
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

            {/* 口碑效果回看：空态收拢为紧凑单行引导条，有交接记录后再展开 */}
            {!hasActionsToExpand ? (
              <section className="card-subtle overview-effect-empty-bar" aria-label="口碑效果回看">
                <div className="row" style={{ gap: 8, minWidth: 0 }}>
                  <span className="badge badge-neutral">口碑效果回看 · 0 项进行中</span>
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    尚未交接任务给 Sage App 专家 · 从上方发现中发起首次交接后，将在此自动追踪 21 天口碑变化
                  </span>
                </div>
                <div className="row" style={{ gap: 6, flexShrink: 0 }}>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={focusUrgent}>
                    定位 P0 安全项
                  </button>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('/actions')}>
                    查看全部 →
                  </button>
                </div>
              </section>
            ) : (
              <section className="card stack-md" aria-label="口碑效果回看">
                <div className="row-between">
                  <div>
                    <h2 className="section-title">
                      <span>口碑效果回看</span>
                      <span className="badge badge-info">进行中 {activeActionsCount} 项</span>
                    </h2>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                      只读同步自 Sage App 专家执行进度与 21 天口碑变化
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    onClick={() => onNavigate('/actions')}
                  >
                    查看全部 →
                  </button>
                </div>

                <div className="grid-2">
                  <div className="stack-sm">
                    <div className="row-between">
                      <strong style={{ fontSize: 'var(--text-sm)' }}>最新交接</strong>
                      <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                        累计 {totalActionsCount} 项
                      </span>
                    </div>
                    <LiveActionList
                      compact
                      limit={3}
                      refreshKey={handoffCount}
                      emptyActionLabel="定位 P0 安全项"
                      onEmptyAction={focusUrgent}
                    />
                  </div>

                  {firstUse && showSample ? (
                    <div className="stack-sm">
                      <div className="row-between">
                        <strong style={{ fontSize: 'var(--text-sm)' }}>21 天口碑变化</strong>
                        <span className="sample-note">示例数据</span>
                      </div>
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
                  ) : (
                    <div className="card-subtle stack-sm" style={{ padding: 14 }}>
                      <div className="row-between">
                        <strong style={{ fontSize: 'var(--text-sm)' }}>21 天口碑归因</strong>
                        <span className="badge badge-neutral">自动同步回传</span>
                      </div>
                      <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                        专家在 Sage App 完成执行并回传落地节点后，这里自动跟踪 21 天情绪改善与 +7/+30 天复检结果。
                      </p>
                      <div>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => onNavigate('/actions')}
                        >
                          查看专项归因与周度走势 →
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              </section>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
