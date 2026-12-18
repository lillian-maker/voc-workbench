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
import {
  getOverview,
  getProducts,
  postActionHandoff,
  postRefreshFreshness,
  SliceFilters,
} from '../api/client';
import { buildRouteWithContext } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { LENS_KEY, trackEvent } from '../api/events';
import { clearAnnouncements } from '../a11y/announce';
import { LiveActionList } from '../components/LiveActionList';
import { hasActiveSliceFilters, SliceFilterBar } from '../components/SliceFilterBar';
import { FailureState, failureToastMessage, StaleBanner, StateView } from '../components/StateView';

interface Props {
  refreshVersion?: number;
  onSelectFinding: (finding: FindingItem) => void;
  onNavigate: (path: string, query?: string) => void;
  onToast: (msg: string) => void;
}

function fmtShortTime(iso?: string | null): string {
  if (!iso) return '刚刚';
  return iso.replace('T', ' ').slice(5, 16);
}

function compactSourceName(name: string): string {
  return name.replace(/\s*(独立站|客服工单)$/, '').trim() || name;
}

const ROLE_FOCUS_SUMMARY: Record<RolePerspective, string> = {
  老板: '聚焦经营风险定级、竞品位次与闭环推进度（隐藏统计学明细）。',
  产品: '聚焦硬件/功能故障根因、样本统计严谨度与 95% 稳定区间。',
  品牌: '聚焦口碑心智（NPS）、竞品短板反击机会与跨站点差异（默认展开全部机会项）。',
  运营: '聚焦星级波动、近 21 天环比变化、Vine 过滤与 Listing 卖点优化。',
  客服: '聚焦高危安全客诉、私有渠道工单时效与多语种一星客诉响应优先级。',
};

const ROLE_QUERY_PLACEHOLDER: Record<RolePerspective, string> = {
  老板: '快速问数，如：本月最拖累星级的 3 个问题…',
  产品: '快速问数，如：温控不准与密封渗漏原话汇总…',
  品牌: '快速问数，如：德美日三站好评卖点差异…',
  运营: '快速问数，如：近期一星差评高频词与转化影响…',
  客服: '快速问数，如：近 30 天发烫客诉与高危工单…',
};

const SCENARIO_FOCUS_PARAM: Record<string, string> = {
  'os-logistics': 'logistics',
  'os-qa': 'qa',
  'os-ai-vis': 'ai_visibility',
};

export const OverviewPage: React.FC<Props> = ({ refreshVersion = 0, onSelectFinding, onNavigate, onToast }) => {
  const [role, setRole] = useState<RolePerspective>('老板');
  const [query, setQuery] = useState('');
  const [queryFocused, setQueryFocused] = useState(false);
  const [handoffPrompt, setHandoffPrompt] = useState<string | null>(null);
  const [otherExpanded, setOtherExpanded] = useState(false);
  const [showAllUrgent, setShowAllUrgent] = useState(false);
  const [showAllOppOverride, setShowAllOppOverride] = useState<boolean | null>(null);
  const showAllOpportunities = showAllOppOverride ?? role === '品牌';
  const [filters, setFilters] = useState<SliceFilters>({
    window_days: null,
    country: null,
    source_domain: null,
    include_vine: false,
  });
  const [handoffCount, setHandoffCount] = useState(0);
  const [syncingFreshness, setSyncingFreshness] = useState(false);
  const [freshnessSyncedMsg, setFreshnessSyncedMsg] = useState<string | null>(null);
  const [highlightedFindingId, setHighlightedFindingId] = useState<string | null>(null);
  const [pendingJumpP0, setPendingJumpP0] = useState(false);
  const spotlightTimer = useRef<number | null>(null);
  const syncedTimer = useRef<number | null>(null);

  const filtersKey = JSON.stringify(filters);
  const needAllFindings = showAllUrgent || showAllOpportunities;
  const [statsRes, reloadStats] = useResource(
    () => getOverview({ ...filters, all: needAllFindings }),
    [handoffCount, refreshVersion, filtersKey, needAllFindings]
  );
  const stats = statsRes.state === 'ready' ? statsRes.data : null;
  const [productsRes] = useResource(() => getProducts(filters), [filtersKey]);
  const [showSample, setShowSample] = useState(false);
  const setupStage = stats?.setup_stage;
  const firstUse = setupStage === 'not_started' || setupStage === 'collecting';
  const primaryOwn =
    productsRes.state === 'ready' ? productsRes.data.own_products[0] ?? null : null;
  const primaryProductId = stats?.primary_product_id ?? primaryOwn?.product_id ?? null;

  // Clear any prior transient error announcements once overview data loads cleanly.
  useEffect(() => {
    if (statsRes.state === 'ready') {
      clearAnnouncements();
    }
  }, [statsRes.state]);

  useEffect(() => {
    return () => {
      if (spotlightTimer.current) window.clearTimeout(spotlightTimer.current);
      if (syncedTimer.current) window.clearTimeout(syncedTimer.current);
    };
  }, []);

  // Sample cards belong to the demo seller, so they must not open a drawer that hands off to this workspace.
  const selectFinding = (item: FindingItem): void =>
    firstUse || item.isSample
      ? onToast('这是示例数据。接入你的商品后，就能核验原话并交给专家。')
      : onSelectFinding(item);

  // Section 3 holds only not-yet-connected extensible capabilities (never peer NPS or real KPIs).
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

  // Header split strictly matches BOTH channel filter totals (158 + 10 = 168) AND countable denominator (40).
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

    if (
      typeof stats.own_review_voices_count === 'number' &&
      typeof stats.own_private_voices_count === 'number' &&
      typeof stats.competitor_voices_count === 'number'
    ) {
      const ownParts: string[] = [];
      if (stats.own_review_voices_count > 0 || stats.own_private_voices_count === 0) {
        ownParts.push(`${stats.own_review_voices_count} 条公开评论`);
      }
      if (stats.own_private_voices_count > 0) {
        ownParts.push(`${stats.own_private_voices_count} 条退货/工单/消息`);
      }
      const countableSuffix =
        typeof stats.own_countable_voices_count === 'number'
          ? `，其中 ${stats.own_countable_voices_count} 条已打标可计数`
          : '';
      const compReviews = stats.competitor_review_voices_count ?? stats.competitor_voices_count;
      return `本品 ${ownProductCount} 款（已收集 ${ownParts.join(' + ')}${countableSuffix}）· 对比竞品 ${compProductCount} 款（${compReviews} 条公开评论）· 安全项始终置顶 · 切换视角将自动调整关注重点与信息粒度`;
    }

    return `本品 ${ownProductCount} 款 · 对比竞品 ${compProductCount} 款（已收集 ${stats.total_voices.toLocaleString()} 条声音）· 安全项始终置顶 · 切换视角将自动调整关注重点与信息粒度`;
  }, [stats, statsRes.state, setupStage, productsRes]);

  const quickQueryIntents = useMemo(() => {
    const productName = primaryOwn?.title ?? '主力本品';
    return [
      { label: '近期差评主题', query: `${productName} 近期差评集中在哪些主题` },
      { label: '竞品好评对比', query: `${productName} 与竞品好评对比` },
      { label: '近 30 天渗漏原话', query: `${productName} 近 30 天退货与渗漏原话` },
    ];
  }, [primaryOwn?.title]);

  const activeFindings = useMemo<FindingItem[]>(() => {
    if (firstUse && showSample) return DEMO_PREVIEW_FINDINGS;
    if (!stats?.findings) return [];
    return stats.findings.map(findingFromApi);
  }, [firstUse, showSample, stats?.findings]);

  const urgentItems = useMemo(() => {
    const sorted = [...activeFindings.filter((f) => f.layer === 'urgent')].sort((a, b) => {
      if (a.isSafety && !b.isSafety) return -1;
      if (!a.isSafety && b.isSafety) return 1;
      return a.roleOrder[role] - b.roleOrder[role];
    });
    if (firstUse || showAllUrgent) return sorted;
    const safety = sorted.filter((f) => f.isSafety);
    const nonSafety = sorted.filter((f) => !f.isSafety);
    return [...safety, ...nonSafety.slice(0, Math.max(0, 3 - safety.length))];
  }, [activeFindings, role, firstUse, showAllUrgent]);

  const opportunityItems = useMemo(() => {
    const sorted = [...activeFindings.filter((f) => f.layer === 'opportunity')].sort(
      (a, b) => a.roleOrder[role] - b.roleOrder[role]
    );
    if (firstUse || showAllOpportunities) return sorted;
    return sorted.slice(0, 2);
  }, [activeFindings, role, firstUse, showAllOpportunities]);

  const spotlightFinding = (findingId: string) => {
    setHighlightedFindingId(findingId);
    if (spotlightTimer.current) window.clearTimeout(spotlightTimer.current);
    spotlightTimer.current = window.setTimeout(() => setHighlightedFindingId(null), 2600);
    window.requestAnimationFrame(() => {
      const el = document.querySelector<HTMLElement>(`[data-finding-id="${findingId}"]`);
      if (!el) return;
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      const cta = el.querySelector<HTMLButtonElement>('button.card-link-btn');
      if (cta) cta.focus({ preventScroll: true });
    });
  };

  const jumpToP0 = () => {
    const target = urgentItems.find((f) => f.isSafety) ?? urgentItems[0];
    if (target) {
      spotlightFinding(target.id);
      return;
    }
    if (hasActiveSliceFilters(filters)) {
      setFilters({ window_days: null, country: null, source_domain: null, include_vine: false });
      setShowAllUrgent(true);
      setPendingJumpP0(true);
      onToast('已重置筛选以定位 P0 安全项。');
      return;
    }
    if (!showAllUrgent) {
      setShowAllUrgent(true);
      setPendingJumpP0(true);
      return;
    }
    document.getElementById('urgent-heading')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    document.getElementById('urgent-heading')?.focus();
  };

  useEffect(() => {
    if (!pendingJumpP0 || statsRes.state !== 'ready') return;
    const target = urgentItems.find((f) => f.isSafety) ?? urgentItems[0];
    if (target) {
      setPendingJumpP0(false);
      spotlightFinding(target.id);
    }
  }, [pendingJumpP0, statsRes.state, urgentItems]);

  const handleRefresh = async () => {
    if (syncingFreshness) return;
    setSyncingFreshness(true);
    setFreshnessSyncedMsg(null);
    const prevNames =
      stats?.data_freshness?.stale_sources?.map((s) => compactSourceName(s.name_cn)).join('、') || '已连接数据源';
    const res = await postRefreshFreshness();
    setSyncingFreshness(false);
    if (res.live && res.data) {
      reloadStats();
      const syncedNames =
        res.data.refreshed_sources.length > 0
          ? res.data.refreshed_sources.map((s) => compactSourceName(s.name_cn)).join('、')
          : prevNames;
      setFreshnessSyncedMsg(`已同步至最新（刚刚更新）· ${syncedNames} 数据已刷新，不扣费`);
      if (syncedTimer.current) window.clearTimeout(syncedTimer.current);
      syncedTimer.current = window.setTimeout(() => setFreshnessSyncedMsg(null), 4500);
      return;
    }
    onToast(failureToastMessage(res.kind, '本次未能同步数据源。', '请稍后重试或前往「数据源与设置」检查授权状态。'));
  };

  // Pick a single leading competitor-gap takeaway for the matrix entry bar without repeating the cards.
  const leadingGap = useMemo(() => {
    const gaps = stats?.competitor_gap_opportunities ?? [];
    if (gaps.length === 0) return null;
    const shownThemeIds = new Set(opportunityItems.map((item) => item.themeId).filter(Boolean));
    return gaps.find((g) => !shownThemeIds.has(g.theme_id)) ?? gaps[0];
  }, [stats?.competitor_gap_opportunities, opportunityItems]);

  const allUrgentCount = stats?.all_urgent_count ?? urgentItems.length;
  const remainingUrgentCount = Math.max(0, allUrgentCount - urgentItems.length);
  const allOpportunityCount = stats?.all_opportunity_count ?? opportunityItems.length;
  const remainingOppCount = Math.max(0, allOpportunityCount - opportunityItems.length);

  const totalActionsCount = stats?.kpi_pulse?.total_actions_count ?? stats?.open_action_items ?? 0;
  const activeActionsCount = stats?.kpi_pulse?.active_actions_count ?? stats?.open_action_items ?? 0;
  const launchedActionsCount = stats?.kpi_pulse?.launched_actions_count ?? 0;
  const improvedActionsCount = stats?.kpi_pulse?.improved_actions_count ?? 0;
  const relapsedActionsCount = stats?.kpi_pulse?.relapsed_actions_count ?? 0;

  // 3-state Effect Review: A (0 actions) -> compact empty bar; B (>0 handed off, 0 launched); C (>0 launched or sample)
  const effectState: 'empty' | 'waiting_launch' | 'active_attribution' =
    firstUse && showSample
      ? 'active_attribution'
      : totalActionsCount === 0
        ? 'empty'
        : launchedActionsCount === 0
          ? 'waiting_launch'
          : 'active_attribution';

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
    setShowAllOppOverride(null);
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
    const targetUrl = buildRouteWithContext('/workbench/new', filters, { q: trimmed, role });
    onNavigate(targetUrl, trimmed);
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

  const countableHint =
    typeof stats?.own_review_voices_count === 'number' && typeof stats?.own_countable_private_count === 'number'
      ? `本品可计数样本 = ${stats.own_review_voices_count} 条公开评论 + ${stats.own_countable_private_count} 条退货/买家消息`
      : '本品已打标可计数样本';

  const countableShort =
    typeof stats?.own_review_voices_count === 'number' && typeof stats?.own_countable_private_count === 'number'
      ? `${stats.own_review_voices_count} 公开评论 + ${stats.own_countable_private_count} 退货/消息`
      : null;

  const isProductRole = role === '产品';
  const isBrandRole = role === '品牌';
  const isOpsRole = role === '运营';
  const isCsRole = role === '客服';

  const activeFilterHitSummary = stats
    ? `当前筛选命中：${stats.total_voices} 条样本 · ${allUrgentCount + allOpportunityCount} 项发现`
    : undefined;

  const roleSummaryBar = (
    <div className="role-focus-line" data-testid="role-focus-summary">
      <span>
        <strong>{role}视角</strong>：{ROLE_FOCUS_SUMMARY[role]}
      </span>
      {isCsRole && stats?.data_freshness?.is_stale && (
        <span style={{ color: 'var(--status-warning)', fontWeight: 600 }}>
          优先关注退货原因 / 客服工单 / 买家消息（工单已滞后，建议先同步）
        </span>
      )}
    </div>
  );

  const cardCtaLabel = (item: FindingItem): string => {
    if (item.handoffState === 'in_progress') return '查看交接进度与原话 →';
    if (item.handoffState === 'closed_improved') return '查看复测结果与原话 →';
    return '核验并交给专家 →';
  };

  const cardFooterTarget = (item: FindingItem): string => {
    if (item.handoffState === 'in_progress') return `已交给：${item.handoffTarget}`;
    if (item.handoffState === 'closed_improved') return `已闭环：${item.handoffTarget}`;
    return `推荐交给：${item.handoffTarget}`;
  };

  const renderHandoffBadge = (item: FindingItem) => {
    if (item.handoffState === 'in_progress' && item.activeAction) {
      return (
        <span className="badge badge-info">
          已交接 · 进行中（提交于 {fmtShortTime(item.activeAction.created_at)}）
        </span>
      );
    }
    if (item.handoffState === 'closed_improved') {
      return <span className="badge badge-success">已闭环 · 效果追踪中</span>;
    }
    return null;
  };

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
                    placeholder={ROLE_QUERY_PLACEHOLDER[role]}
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
                    onToast('当前工作区还没有监测商品，请先添加商品后再交给专家。');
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
                      ? `已打包交给专家，当前状态：${result.data.status_cn}。请在 Sage App 中继续起草。`
                      : failureToastMessage(result.kind, '本次未能交给专家。', '请稍后重试。')
                  );
                }}
              >
                打包交给专家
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

        {freshnessSyncedMsg ? (
          <div
            className="state-view state-view--bar stale-banner-compact"
            role="status"
            data-testid="freshness-synced-bar"
            style={{
              borderLeftColor: 'var(--status-success)',
              background: 'var(--status-success-bg)',
              borderColor: 'var(--status-success-border)',
            }}
          >
            <span className="badge badge-success">已同步</span>
            <strong className="state-view-title">{freshnessSyncedMsg}</strong>
          </div>
        ) : (
          <StaleBanner
            compact
            freshness={stats?.data_freshness}
            refreshing={syncingFreshness}
            onRefresh={() => void handleRefresh()}
          />
        )}

        {/* Merged Perspective & Global Slice Control Bar (with per-channel lag labels, hit summary & role focus) */}
        {!firstUse && stats && (
          <SliceFilterBar
            compact
            leadingSlot={roleSwitcherControl}
            footerSlot={roleSummaryBar}
            filters={filters}
            available={stats.available_filters}
            vineExcludedCount={stats.vine_excluded_count}
            totalVoicesCount={stats.total_voices}
            hitSummary={activeFilterHitSummary}
            highlightVine={isOpsRole}
            staleDomains={stats.data_freshness?.is_stale ? stats.data_freshness?.stale_domains : undefined}
            syncingFreshness={syncingFreshness}
            onSyncFreshness={() => void handleRefresh()}
            onChange={setFilters}
          />
        )}

        {/* 4-Tile Executive Health Pulse */}
        {!firstUse && stats?.kpi_pulse && (
          <section className="kpi-pulse-grid" aria-label="经营健康脉搏">
            <button
              type="button"
              className="kpi-pulse-tile"
              onClick={() =>
                onNavigate(
                  buildRouteWithContext(primaryOwn ? `/products/${primaryOwn.product_id}` : '/products', filters)
                )
              }
            >
              <span className="kpi-pulse-label">
                本品综合星级 · 健康分{isOpsRole ? '（运营重点）' : ''}
              </span>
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
                健康分 {stats.kpi_pulse.own_health_score !== null ? stats.kpi_pulse.own_health_score.toFixed(1) : '—'}
                {isOpsRole ? ' · 含近30天波动与筛选口径' : ' · 点击看单品详情'}
              </span>
            </button>

            <button
              type="button"
              className={`kpi-pulse-tile ${stats.kpi_pulse.p0_safety_count > 0 ? 'kpi-pulse-tile--danger' : ''}`}
              onClick={jumpToP0}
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
              title={
                primaryOwn?.nps_ci
                  ? `95% 稳定区间 ${fmtNps(primaryOwn.nps_ci[0])} 至 ${fmtNps(primaryOwn.nps_ci[1])}（点击进入单品页查看完整 NPS 归因）`
                  : undefined
              }
              onClick={() =>
                onNavigate(
                  buildRouteWithContext(primaryOwn ? `/products/${primaryOwn.product_id}` : '/products', filters)
                )
              }
            >
              <span className="kpi-pulse-label">
                综合估算 NPS{isBrandRole ? '（品牌心智重点）' : '（公开评论推算）'}
              </span>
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
                {isProductRole && primaryOwn?.nps_ci
                  ? `95% 稳定区间 ${fmtNps(primaryOwn.nps_ci[0])} 至 ${fmtNps(primaryOwn.nps_ci[1])}${
                      stats.kpi_pulse.competitor_nps_median !== null
                        ? ` · 竞品中位 ${fmtNps(stats.kpi_pulse.competitor_nps_median)}`
                        : ''
                    }`
                  : stats.kpi_pulse.competitor_nps_median !== null
                    ? `竞品中位 ${fmtNps(stats.kpi_pulse.competitor_nps_median)} · 公开评论推算`
                    : '竞品不足 3 款，暂不出中位数对照'}
              </span>
            </button>

            <button
              type="button"
              className="kpi-pulse-tile"
              onClick={() => {
                if (totalActionsCount === 0) {
                  jumpToP0();
                  onToast('当前暂无进行中交接：请从下方任意发现点击「核验并交给专家」发起首次交接。');
                } else {
                  onNavigate('/actions');
                }
              }}
            >
              <span className="kpi-pulse-label">改良闭环进度（同步自专家）</span>
              <div className="kpi-pulse-value-row">
                <strong className="kpi-pulse-value">{stats.kpi_pulse.active_actions_count} 项进行中</strong>
                {stats.kpi_pulse.relapsed_actions_count > 0 && (
                  <span className="badge badge-danger">复发 {stats.kpi_pulse.relapsed_actions_count}</span>
                )}
              </div>
              <span className="kpi-pulse-sub">
                {totalActionsCount === 0
                  ? '暂无交接 · 点击定位首条发现发起交接'
                  : `已改善 ${stats.kpi_pulse.improved_actions_count} 项 · 累计交接 ${stats.kpi_pulse.total_actions_count} 项`}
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

      {/* Main Decision-Urgency Flow */}
      {(!firstUse || showSample) && (
        <div className="stack-lg">
          {/* Zone 2: 第一核心区 — 1. 现在要你处理 */}
          <section>
            <div className="section-heading">
              <h2 className="section-title" id="urgent-heading" tabIndex={-1}>
                <span>1. 现在要你处理</span>
                <span className="badge badge-danger">
                  {showAllUrgent
                    ? `共 ${urgentItems.length} 项待处理`
                    : `${urgentItems.length} 项重点${
                        allUrgentCount > urgentItems.length ? ` / 共 ${allUrgentCount} 项待处理` : ''
                      }`}
                </span>
              </h2>
              <div className="row" style={{ gap: 8 }}>
                <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  安全风险始终置顶 · 点开卡片核验原话并交给专家
                </span>
                {!firstUse && stats && (remainingUrgentCount > 0 || showAllUrgent) && (
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ border: '1px solid var(--border-hairline)' }}
                    onClick={() => setShowAllUrgent((v) => !v)}
                  >
                    {showAllUrgent
                      ? '收起至重点风险'
                      : `展开其余 ${remainingUrgentCount} 项低优风险（共 ${allUrgentCount} 项）`}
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
                  message="已收集的可计数样本中暂无明显负面集中项，系统会持续监测并自动置顶任何安全提醒。"
                />
              )}
              {urgentItems.map((item) => {
                const totalQuotes = item.totalQuotesCount ?? item.quotes.length;
                const extraQuotes = Math.max(0, totalQuotes - 1);
                const metricTooltip = item.insufficientSample
                  ? `样本不足（${item.metric.numerator} / ${item.metric.denominator}），点击核验原话`
                  : `${countableHint}；${item.metric.deltaDetail ? `${item.metric.deltaDetail}；` : ''}95% 稳定区间 ${item.metric.range95}（点开抽屉查看完整统计明细）`;
                const spotlight = highlightedFindingId === item.id;
                return (
                  <article
                    key={item.id}
                    data-finding-id={item.id}
                    data-handoff-state={item.handoffState ?? 'none'}
                    className={`card card-clickable finding-card-compact ${spotlight ? 'finding-card-spotlight' : ''}`}
                    data-insufficient={item.insufficientSample ? 'true' : 'false'}
                    style={{
                      borderLeft: item.isSafety
                        ? '4px solid var(--status-danger)'
                        : '4px solid var(--status-warning)',
                    }}
                    onClick={() => selectFinding(item)}
                  >
                    {/* Layer 1: 头部定位层 + 统一右上角行动 CTA */}
                    <div className="row-between" style={{ marginBottom: 6, gap: 8, alignItems: 'flex-start' }}>
                      <div className="row" style={{ gap: 6, flexWrap: 'wrap', flex: 1, minWidth: 0 }}>
                        {item.isSafety ? (
                          <span className="badge badge-danger">安全置顶 · P0</span>
                        ) : (
                          <span className="badge badge-warning">{item.priority} 风险</span>
                        )}
                        <span className="badge badge-neutral">{item.sku}</span>
                        {item.priorityReason && !item.isSafety && (
                          <span className="badge badge-neutral">{item.priorityReason}</span>
                        )}
                        {item.langsSummary && (
                          <span className={`badge ${isCsRole ? 'badge-info' : 'badge-neutral'}`}>
                            覆盖：{item.langsSummary}
                          </span>
                        )}
                        {isCsRole && item.quotes[0]?.date && (
                          <span className="badge badge-warning">
                            {item.quotes[0].rating === 1 ? '最新 1★ 客诉' : '最新客诉'}：{item.quotes[0].date}
                          </span>
                        )}
                        {renderHandoffBadge(item)}
                        {item.insufficientSample && <span className="badge badge-neutral">样本不足</span>}
                        {item.isSample && <span className="sample-note">示例数据</span>}
                      </div>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm card-link-btn"
                        style={{ flexShrink: 0 }}
                        aria-label={`${cardCtaLabel(item)}：${item.title}`}
                        onClick={(e) => {
                          e.stopPropagation();
                          selectFinding(item);
                        }}
                      >
                        {cardCtaLabel(item)}
                      </button>
                    </div>

                    {/* Layer 2: 精简标题 + 单一事实指标行（同口径竞品对照，不含 95% 区间噪音） */}
                    <div className="finding-headline-row" style={{ marginBottom: 8 }}>
                      <h3 style={{ margin: 0, fontSize: 'var(--text-md)', fontWeight: 700 }}>{item.title}</h3>
                      <div className="finding-metric-inline" title={metricTooltip}>
                        <span
                          className="finding-metric-big"
                          style={{ color: item.isSafety ? 'var(--status-danger)' : 'var(--chart-blue-1)' }}
                        >
                          {item.insufficientSample ? '样本不足' : item.metric.rate}
                        </span>
                        <span className="finding-metric-meta">
                          {item.metric.rateLabel} · {item.metric.numerator} / {item.metric.denominator} 条可计数样本
                          {isProductRole && countableShort && `（${countableShort}）`}
                          {!item.insufficientSample && isProductRole && ` · 95% 稳定区间 ${item.metric.range95}`}
                          {!item.insufficientSample && (
                            <>
                              {' · '}
                              <span style={isOpsRole ? { color: 'var(--chart-blue-6)', fontWeight: 700 } : undefined}>
                                {item.metric.deltaWindowLabel ? `${item.metric.deltaWindowLabel} ` : ''}
                                {item.metric.delta}
                              </span>
                            </>
                          )}
                          {!item.insufficientSample &&
                            item.competitorMedianRatePct !== null &&
                            item.competitorMedianRatePct !== undefined &&
                            ` · 竞品同口径中位 ${item.competitorMedianRatePct.toFixed(2)}%`}
                        </span>
                      </div>
                    </div>

                    {/* Layer 3 & 4: 代表原话 + 精简决策句 */}
                    {item.quotes.length > 0 && (
                      <div className="card-subtle" style={{ padding: '7px 10px', fontSize: 'var(--text-xs)', marginBottom: 8 }}>
                        <div className="row-between" style={{ color: 'var(--ink-muted)', marginBottom: 2, gap: 6 }}>
                          <span>
                            代表原话：{item.quotes[0].platform} · {item.quotes[0].langLabel}
                            {item.quotes[0].rating !== null ? ` · ${item.quotes[0].rating}★` : ''} · {item.quotes[0].date}
                          </span>
                          {extraQuotes > 0 && (
                            <span style={{ color: 'var(--chart-blue-1)', fontWeight: 600 }}>
                              + 其余 {extraQuotes} 条原话在抽屉核验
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
                        [{role}建议] {item.roleNote[role]}
                      </span>
                      <span style={{ color: 'var(--ink-muted)' }}>{cardFooterTarget(item)}</span>
                    </div>
                  </article>
                );
              })}
            </div>
          </section>

          {/* Zone 3: 第二核心区 — 2. 值得抓住的机会（与第 1 区完全统一的右上角 CTA 与交接闭环） */}
          <section>
            <div className="section-heading">
              <h2 className="section-title">
                <span>2. 值得抓住的机会</span>
                <span className="badge badge-info">
                  {showAllOpportunities
                    ? `共 ${opportunityItems.length} 项机会`
                    : `${opportunityItems.length} 项重点${
                        allOpportunityCount > opportunityItems.length ? ` / 共 ${allOpportunityCount} 项机会` : ''
                      }`}
                </span>
                {isBrandRole && !firstUse && (
                  <span className="badge badge-success">品牌视角重点 · 默认全部展开</span>
                )}
              </h2>
              <div className="row" style={{ gap: 8 }}>
                <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  按「{role}」视角排序 · 同样支持核验原话并交给专家
                </span>
                {!firstUse && stats && (remainingOppCount > 0 || showAllOpportunities) && (
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ border: '1px solid var(--border-hairline)' }}
                    onClick={() => setShowAllOppOverride(!showAllOpportunities)}
                  >
                    {showAllOpportunities
                      ? '收起至重点机会'
                      : `展开其余 ${remainingOppCount} 项机会（共 ${allOpportunityCount} 项）`}
                  </button>
                )}
              </div>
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
                {opportunityItems.map((item) => {
                  const totalQuotes = item.totalQuotesCount ?? item.quotes.length;
                  const extraQuotes = Math.max(0, totalQuotes - 1);
                  const metricTooltip = item.insufficientSample
                    ? `样本不足（${item.metric.numerator} / ${item.metric.denominator}），点击核验原话`
                    : `${countableHint}；${item.metric.deltaDetail ? `${item.metric.deltaDetail}；` : ''}95% 稳定区间 ${item.metric.range95}（点开抽屉查看完整统计明细）`;
                  return (
                    <article
                      key={item.id}
                      data-finding-id={item.id}
                      data-handoff-state={item.handoffState ?? 'none'}
                      className="card card-clickable finding-card-compact"
                      data-insufficient={item.insufficientSample ? 'true' : 'false'}
                      style={{ borderTop: '3px solid var(--chart-blue-2)' }}
                      onClick={() => selectFinding(item)}
                    >
                      {/* Layer 1: 头部定位层 + 与第 1 区完全统一的右上角 CTA */}
                      <div className="row-between" style={{ marginBottom: 6, gap: 8, alignItems: 'flex-start' }}>
                        <div className="row" style={{ gap: 6, flexWrap: 'wrap', flex: 1, minWidth: 0 }}>
                          <span className={`badge ${item.opportunityType === '竞品短板反击' ? 'badge-success' : 'badge-info'}`}>
                            机会 · {item.opportunityType ?? item.category}
                          </span>
                          <span className="badge badge-neutral">{item.sku}</span>
                          {item.langsSummary && (
                            <span className={`badge ${isCsRole ? 'badge-info' : 'badge-neutral'}`}>
                              覆盖：{item.langsSummary}
                            </span>
                          )}
                          {renderHandoffBadge(item)}
                          {item.insufficientSample && <span className="badge badge-neutral">样本不足</span>}
                          {item.isSample && <span className="sample-note">示例数据</span>}
                        </div>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm card-link-btn"
                          style={{ flexShrink: 0 }}
                          aria-label={`${cardCtaLabel(item)}：${item.title}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            selectFinding(item);
                          }}
                        >
                          {cardCtaLabel(item)}
                        </button>
                      </div>

                      {/* Layer 2: 精简正向标题 + 单一事实指标行 */}
                      <h3 style={{ margin: '0 0 6px', fontSize: 'var(--text-base)', fontWeight: 700, lineHeight: 1.45 }}>
                        {item.title}
                      </h3>
                      <div className="finding-metric-inline" style={{ marginBottom: 8 }} title={metricTooltip}>
                        <span className="finding-metric-big" style={{ color: 'var(--chart-blue-1)' }}>
                          {item.insufficientSample ? '样本不足' : item.metric.rate}
                        </span>
                        <span className="finding-metric-meta">
                          {item.metric.rateLabel} · {item.metric.numerator} / {item.metric.denominator} 条可计数样本
                          {isProductRole && countableShort && `（${countableShort}）`}
                          {!item.insufficientSample && isProductRole && ` · 95% 稳定区间 ${item.metric.range95}`}
                          {!item.insufficientSample && (
                            <>
                              {' · '}
                              <span style={isOpsRole ? { color: 'var(--chart-blue-6)', fontWeight: 700 } : undefined}>
                                {item.metric.deltaWindowLabel ? `${item.metric.deltaWindowLabel} ` : ''}
                                {item.metric.delta}
                              </span>
                            </>
                          )}
                          {item.competitorPainRatePct !== null &&
                            item.competitorPainRatePct !== undefined &&
                            ` · 同期 ${item.competitorCount ?? ''} 款竞品该主题负面占比中位 ${item.competitorPainRatePct.toFixed(1)}%`}
                        </span>
                      </div>

                      {/* Layer 3 & 4: 代表原话 + 精简决策句 */}
                      {item.quotes.length > 0 && (
                        <div className="card-subtle" style={{ padding: '6px 10px', fontSize: 'var(--text-xs)', marginBottom: 8 }}>
                          <div className="row-between" style={{ color: 'var(--ink-muted)', marginBottom: 2 }}>
                            <span>
                              代表原话：{item.quotes[0].platform} · {item.quotes[0].langLabel}
                              {item.quotes[0].rating !== null ? ` · ${item.quotes[0].rating}★` : ''}
                            </span>
                            {extraQuotes > 0 && (
                              <span style={{ color: 'var(--chart-blue-1)', fontWeight: 600 }}>
                                + 其余 {extraQuotes} 条原话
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
                          [{role}建议] {item.roleNote[role]}
                        </span>
                        <span style={{ color: 'var(--ink-muted)' }}>{cardFooterTarget(item)}</span>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}

            {/* Single compact 1+10 Competitor Matrix entry strip (mathematically rigorous same-polarity benchmark) */}
            {!firstUse && (
              <div className="card-subtle overview-matrix-strip" style={{ marginTop: 12 }}>
                <div className="row" style={{ gap: 8, minWidth: 0 }}>
                  <span className="badge badge-success">竞品对比领先</span>
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    {leadingGap
                      ? `「${leadingGap.theme_name}」本品该主题负面占比 ${(leadingGap.own_neg_pct ?? 0).toFixed(1)}%（${leadingGap.competitor_count} 款竞品中位 ${leadingGap.competitor_median_neg_pct.toFixed(1)}%，领先约 ${leadingGap.advantage_pp.toFixed(1)}pp）`
                      : '在商品页查看本品与竞品在高频主题上的短板、卖点与热度对照'}
                  </span>
                </div>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => onNavigate(buildRouteWithContext('/products', filters, { section: 'matrix' }))}
                >
                  查看 1+10 竞品对比矩阵 →
                </button>
              </div>
            )}
          </section>

          {/* Zone 4: 第三扩展区（严格隔离待接入/演示示例 + 3 态自适应口碑效果回看） */}
          <div className="stack-md">
            <section className="card-subtle">
              <div className="row-between" style={{ marginBottom: otherExpanded ? 12 : 0 }}>
                <div className="row" style={{ gap: 8 }}>
                  <h2 className="section-title">3. 可扩展监测场景（待接入）</h2>
                  <span className="badge badge-neutral">未接入 · 尚无真实数据</span>
                </div>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  aria-expanded={otherExpanded}
                  onClick={() => setOtherExpanded((v) => !v)}
                >
                  {otherExpanded ? '收起演示示例' : '查看演示示例与开通说明'}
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
                      onClick={() =>
                        tile.sample
                          ? setOtherExpanded(true)
                          : onNavigate(`/connectors?focus=${SCENARIO_FOCUS_PARAM[tile.id] ?? 'extensible'}`)
                      }
                    >
                      <span>{tile.name}</span>
                      <span style={{ color: 'var(--ink-muted)' }}>
                        · {tile.sample ? '未接入（可查看演示示例）' : '未接入（接入物流/退货明细后自动监测）'}
                      </span>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="stack-sm">
                  <div className="card row-between" role="note" style={{ padding: '10px 12px', gap: 8 }}>
                    <div className="row" style={{ gap: 8 }}>
                      <span className="badge badge-warning">演示示例 · 非真实店铺数据</span>
                      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                        以下问答与 AI 可见度数字仅用于演示接入后的呈现形态，接入对应数据源前不参与本工作区统计。
                      </span>
                    </div>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => onNavigate('/connectors?focus=extensible')}
                    >
                      前往数据源与设置开通 →
                    </button>
                  </div>
                  <div className="grid-3">
                    {scenarioTiles.map((tile) => (
                      <div key={tile.id} className="card stack-sm" style={{ padding: 14 }}>
                        <div className="row-between" style={{ gap: 6 }}>
                          <strong style={{ fontSize: 'var(--text-sm)' }}>{tile.name}</strong>
                          <span className="row" style={{ gap: 6 }}>
                            {tile.sample && <span className="sample-note">示例数据</span>}
                            <span className="badge badge-neutral">未接入</span>
                          </span>
                        </div>
                        <div style={{ fontSize: 'var(--text-md)', fontWeight: 700, color: 'var(--chart-blue-1)' }}>
                          {tile.sample ? `演示形态：${tile.headline}` : tile.headline}
                        </div>
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                          {tile.metricText}
                        </div>
                        <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', flex: 1 }}>
                          {tile.detail}
                        </div>
                        <div className="row-between" style={{ paddingTop: 4 }}>
                          <button
                            type="button"
                            className="btn btn-secondary btn-sm"
                            onClick={() =>
                              onNavigate(`/connectors?focus=${SCENARIO_FOCUS_PARAM[tile.id] ?? 'extensible'}`)
                            }
                          >
                            去数据源与设置开通
                          </button>
                          {tile.sample && (
                            <button
                              type="button"
                              className="btn btn-ghost btn-sm"
                              onClick={() => onNavigate(tile.targetRoute)}
                            >
                              看示例页 →
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>

            {/* 口碑效果回看：严格 3 态条件渲染（状态 A 空态单行 / 状态 B 已交接待落地 / 状态 C 已落地归因） */}
            {effectState === 'empty' ? (
              <section className="card-subtle overview-effect-empty-bar" aria-label="口碑效果回看">
                <div className="row" style={{ gap: 8, minWidth: 0 }}>
                  <span className="badge badge-neutral">口碑效果回看 · 0 项进行中</span>
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    尚未交给专家 · 从上方任意发现中点击「核验并交给专家」发起首次交接后，将在此自动追踪 21 天口碑变化
                  </span>
                </div>
                <div className="row" style={{ gap: 6, flexShrink: 0 }}>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={jumpToP0}>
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
                      refreshKey={handoffCount + refreshVersion}
                      emptyActionLabel="定位 P0 安全项"
                      onEmptyAction={jumpToP0}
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
                  ) : effectState === 'waiting_launch' ? (
                    <div className="card-subtle stack-sm" style={{ padding: 14 }}>
                      <div className="row-between">
                        <strong style={{ fontSize: 'var(--text-sm)' }}>21 天口碑归因</strong>
                        <span className="badge badge-neutral">等待专家确认落地</span>
                      </div>
                      <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                        已有 {totalActionsCount} 项交接等待专家在 Sage App 确认落地；落地节点回传后，将在此自动追踪 21 天口碑变化与 +7/+30 天复检结果。
                      </p>
                      <div>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => onNavigate('/actions')}
                        >
                          查看交接状态与周度走势 →
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="card-subtle stack-sm" style={{ padding: 14 }}>
                      <div className="row-between">
                        <strong style={{ fontSize: 'var(--text-sm)' }}>21 天口碑归因</strong>
                        <span className={`badge ${relapsedActionsCount > 0 ? 'badge-danger' : 'badge-success'}`}>
                          已落地追踪 {launchedActionsCount} 项
                        </span>
                      </div>
                      <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                        已完成或进入回看 {launchedActionsCount} 项，其中口碑已改善 {improvedActionsCount} 项
                        {relapsedActionsCount > 0 ? `，复发需重开 ${relapsedActionsCount} 项` : ''}。可在效果回看页查看专项归因曲线与改前/改后原话对比。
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
