import React, { useEffect, useRef, useState } from 'react';
import {
  FailureKind,
  getOverview,
  getQueryQuota,
  getReportTemplates,
  postActionHandoff,
  postGenerateReport,
  postSmartQuery,
  QueryQuote,
  ReportTier,
} from '../api/client';
import { useResource } from '../api/useResource';
import { HorizontalBarChart } from '../components/Charts';
import { FailureState, failureToastMessage, rateLimitMessage, StateView } from '../components/StateView';
import { isExecutionCommand } from '../data/mockData';
import { catalogItem, REPORT_CATALOG } from '../data/reportCatalog';

interface Props {
  initialQuery?: string;
  onToast: (msg: string) => void;
  onNavigate: (path: string) => void;
}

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
    desc: '适合周会与月度例行查看，附分子分母、区间与原话抽样。',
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

function initialTemplateCode(): number {
  const q = window.location.hash.split('?')[1];
  const code = q ? Number(new URLSearchParams(q).get('template')) : NaN;
  return REPORT_CATALOG.some((c) => c.code === code) ? code : 1;
}

export const QueryPage: React.FC<Props> = ({ initialQuery = '', onToast, onNavigate }) => {
  const [query, setQuery] = useState(initialQuery || '对比暖芽 Pro 与星护宝续航评价');
  // Unknown until the server answers; a guessed 100 would hide queries already used today.
  const [remainingToday, setRemainingToday] = useState<number | null>(null);
  const [dailyLimit, setDailyLimit] = useState(100);
  const [liveQuotes, setLiveQuotes] = useState<QueryQuote[] | null>(null);
  const [querying, setQuerying] = useState(false);
  const [queryFailure, setQueryFailure] = useState<{ kind: FailureKind; text: string } | null>(null);
  // Each query consumes daily quota, so StrictMode's double effect run must not send it twice.
  const lastAutoQuery = useRef<string | null>(null);
  const queryInputRef = useRef<HTMLInputElement>(null);
  const planRef = useRef<HTMLHeadingElement>(null);

  const runLiveQuery = async (text: string) => {
    setQuerying(true);
    setQueryFailure(null);
    const result = await postSmartQuery(text);
    setQuerying(false);
    if (result.dailyLimit !== undefined) setDailyLimit(result.dailyLimit);
    if (result.quotaExceeded) {
      setRemainingToday(0);
      setLiveQuotes(null);
      setQueryFailure({ kind: 'rate_limited', text });
      return;
    }
    if (!result.live || result.kind) {
      setLiveQuotes(null);
      setQueryFailure({ kind: result.kind ?? 'network', text });
      return;
    }
    if (result.remaining !== undefined) setRemainingToday(result.remaining);
    setLiveQuotes(result.quotes ?? []);
    onToast(`已完成即时查数：「${text}」，命中 ${result.totalReturned ?? 0} 条原话`);
  };

  useEffect(() => {
    let cancelled = false;
    void getQueryQuota().then((res) => {
      if (cancelled || !res.data) return;
      setDailyLimit(res.data.daily_limit);
      // A query that finished first already set a fresher count.
      setRemainingToday((prev) => prev ?? res.data!.remaining);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const goToPlan = () => {
    planRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    planRef.current?.focus();
  };
  const [handoffPrompt, setHandoffPrompt] = useState<string | null>(null);
  const [activeQueryTitle, setActiveQueryTitle] = useState('对比暖芽 Pro 与星护宝续航评价');
  const [selectedCode, setSelectedCode] = useState<number>(initialTemplateCode);
  const [budgetTier, setBudgetTier] = useState<ReportTier>('标准');
  const [overviewRes] = useResource(getOverview);
  const setupStage = overviewRes.state === 'ready' ? overviewRes.data.setup_stage : undefined;
  const isFirstUse = setupStage === 'not_started' || setupStage === 'collecting';
  const primaryProductId = overviewRes.state === 'ready' ? overviewRes.data.primary_product_id ?? null : null;
  const [templatesRes, reloadTemplates] = useResource(getReportTemplates);
  const tierInfo = templatesRes.state === 'ready' ? templatesRes.data.templates : null;
  const firstReportFree = templatesRes.state === 'ready' ? Boolean(templatesRes.data.first_report_free_available) : false;
  const subscriptionName = templatesRes.state === 'ready' ? templatesRes.data.subscription_name_cn : undefined;
  const [generating, setGenerating] = useState(false);
  const [generatedId, setGeneratedId] = useState<string | null>(null);
  const [generateFailure, setGenerateFailure] = useState<FailureKind | null>(null);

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

  const handleGenerate = async () => {
    setGenerating(true);
    setGenerateFailure(null);
    const res = await postGenerateReport(selectedCode, budgetTier);
    setGenerating(false);
    if (res.status === 200 && res.data) {
      setGeneratedId(res.data.report_id);
      const freeNote = res.data.budget?.is_first_free ? '（已享首份免费）' : '';
      onToast(`《${res.data.template_name_cn}》已生成并发布${freeNote}。`);
      reloadTemplates();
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

  useEffect(() => {
    if (initialQuery) {
      setQuery(initialQuery);
      if (isExecutionCommand(initialQuery)) {
        setHandoffPrompt(initialQuery);
      } else {
        setActiveQueryTitle(initialQuery);
        if (lastAutoQuery.current !== initialQuery) {
          lastAutoQuery.current = initialQuery;
          void runLiveQuery(initialQuery);
        }
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialQuery]);

  const selectedTemplate = catalogItem(selectedCode);
  const selectedBudget = BUDGET_TIERS.find((b) => b.id === budgetTier) ?? BUDGET_TIERS[0];

  const handleRunQuery = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) return;
    if (isExecutionCommand(trimmed)) {
      setHandoffPrompt(trimmed);
      return;
    }
    setHandoffPrompt(null);
    setActiveQueryTitle(trimmed);
    void runLiveQuery(trimmed);
  };

  const liveDistribution = React.useMemo(() => {
    if (!liveQuotes || liveQuotes.length === 0) return null;
    const total = liveQuotes.length;
    const pos = liveQuotes.filter((q) => q.rating !== null && q.rating >= 4).length;
    const neg = liveQuotes.filter((q) => q.rating !== null && q.rating <= 2).length;
    const posPct = Math.round((pos / total) * 100);
    const negPct = Math.round((neg / total) * 100);
    const neuPct = Math.max(0, 100 - posPct - negPct);

    const byBucket: Record<string, number> = {};
    for (const q of liveQuotes) {
      const key =
        q.rating !== null
          ? `${Math.round(q.rating)} 星评价`
          : q.source_domain === 'return'
            ? '退货原因'
            : q.source_domain === 'service_ticket'
              ? '客服工单'
              : q.source_domain === 'buyer_message'
                ? '买家消息'
                : '其他原话';
      byBucket[key] = (byBucket[key] ?? 0) + 1;
    }
    const bars = Object.entries(byBucket)
      .sort((a, b) => b[1] - a[1])
      .map(([label, count]) => ({
        label,
        value: Math.round((count / total) * 1000) / 10,
        displayValue: `${((count / total) * 100).toFixed(1)}% (${count}/${total})`,
        highlight: label.startsWith('1 星') || label.startsWith('2 星'),
      }));
    return { total, posPct, neuPct, negPct, bars };
  }, [liveQuotes]);

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">智能查数与深度分析规划</h1>
          <p className="page-subtitle">
            即时查数支持跨站指标与多语种原话检索；如需生成 8 类标准深度报告，请在下方确认 5 关规划卡与三档预算闸门。
          </p>
        </div>
        <div
          className={`badge ${remainingToday === 0 ? 'badge-warning' : 'badge-info'}`}
          style={{ padding: '6px 12px', fontSize: 'var(--text-xs)' }}
        >
          {remainingToday === 0 ? '已达今日上限 · ' : ''}今日即时查数剩余：{remainingToday ?? '—'} / {dailyLimit} 次
        </div>
      </div>

      {/* Instant Smart Query */}
      <section className="card stack-md">
        <form className="query-bar" onSubmit={handleRunQuery} role="search" aria-label="即时查数">
          <span className="badge badge-info" aria-hidden="true">智能查数</span>
          <input
            ref={queryInputRef}
            type="text"
            className="query-input"
            aria-label="输入查数问题"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              if (handoffPrompt) setHandoffPrompt(null);
            }}
            placeholder="输入查数问题（如：暖芽 Pro 德国站渗漏占比、对比星护宝续航）"
          />
          <button type="submit" className="btn btn-primary btn-sm" disabled={querying}>
            {querying ? '查数中…' : '立即查数'}
          </button>
        </form>

        {queryFailure?.kind === 'rate_limited' && (
          <StateView
            kind="rate_limited"
            variant="bar"
            message={rateLimitMessage(dailyLimit)}
            onAction={goToPlan}
          />
        )}
        {queryFailure && queryFailure.kind !== 'rate_limited' && (
          <FailureState
            kind={queryFailure.kind}
            what={`实时查数「${queryFailure.text}」`}
            onRetry={() => void runLiveQuery(queryFailure.text)}
            variant="bar"
          />
        )}

        {handoffPrompt && (
          <div className="handoff-notice">
            <div>
              <div style={{ fontWeight: 700, color: 'var(--chart-blue-6)', marginBottom: 4 }}>
                该指令属于执行/文案撰写：「{handoffPrompt}」
              </div>
              <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                智能查数仅返回统计结果与原始评论，不直接生成草稿。请打包当前查数结果交由 <strong>Sage App 的专家</strong> 执行。
              </p>
            </div>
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
                onToast(
                  result.live && result.data
                    ? `已将查数上下文交给 Sage App 专家，当前状态：${result.data.status_cn}。`
                    : failureToastMessage(result.kind, '本次未能交接。', '请稍后重新交给 Sage App 专家。')
                );
              }}
            >
              交接给 Sage App 专家
            </button>
          </div>
        )}

        {/* Query Result + Lightweight Sentiment */}
        {isFirstUse ? (
          <StateView
            kind={setupStage === 'collecting' ? 'computing' : 'not_connected'}
            tag={setupStage === 'collecting' ? '收集中' : '未接入'}
            title={
              setupStage === 'collecting'
                ? '正在收集第一批评论，到齐后即可查数'
                : '还没有接入你的商品数据，暂无法查数'
            }
            message={
              setupStage === 'collecting'
                ? `当前已监测 ${overviewRes.state === 'ready' ? overviewRes.data.monitored_products_count : 0} 个商品，评论入库后自动开放实时查数与原话检索。接入前这里不展示示例数字。`
                : '先贴 1 个商品链接或连接店铺，评论入库后即可按自然语言查数并检索多语种脱敏原话。接入前不展示示例结果。'
            }
            actionLabel={setupStage === 'collecting' ? '查看建档进度' : '贴商品链接开始'}
            onAction={() => onNavigate('/onboarding')}
            secondaryLabel="去连接店铺"
            onSecondary={() => onNavigate('/connectors')}
          />
        ) : (
        <div className="grid-2">
          <div className="card-subtle stack-md">
            <div className="row-between">
              <strong style={{ fontSize: 'var(--text-sm)' }}>
                {liveQuotes ? `即时查数结果：${activeQueryTitle}` : '即时查数分布'}
              </strong>
              <span className="badge badge-neutral">
                {liveQuotes ? `真实命中 ${liveQuotes.length} 条` : '等待查数'}
              </span>
            </div>

            {querying ? (
              <StateView kind="loading" variant="inline" skeletonRows={3} loadingLabel="正在按工作区真实评论统计分布…" />
            ) : !liveQuotes ? (
              <StateView
                kind="empty"
                variant="inline"
                title="输入问题并点「立即查数」开始检索"
                message="查询只从本工作区的真实脱敏评论与工单中统计；点击「立即查数」才会消耗 1 次今日查询次数。"
                actionLabel="用当前问题查数"
                onAction={() => {
                  const trimmed = query.trim();
                  if (trimmed) {
                    setActiveQueryTitle(trimmed);
                    void runLiveQuery(trimmed);
                  } else {
                    queryInputRef.current?.focus();
                  }
                }}
              />
            ) : !liveDistribution ? (
              <StateView
                kind="empty"
                variant="inline"
                title="本次查询未命中原话"
                message="暂无可绘制的分布统计，请调整问题关键词或范围后重试。"
              />
            ) : (
              <>
                <HorizontalBarChart title="命中原话星级与来源分布" data={liveDistribution.bars} maxVal={100} />
                <div style={{ borderTop: '1px solid var(--border-hairline)', paddingTop: 10 }}>
                  <div className="row-between" style={{ fontSize: 'var(--text-xs)', marginBottom: 6 }}>
                    <span className="muted">轻量情绪分布（当前命中 {liveDistribution.total} 条真实样本）</span>
                    <span className="mono">
                      正向 {liveDistribution.posPct}% · 中性 {liveDistribution.neuPct}% · 负向 {liveDistribution.negPct}%
                    </span>
                  </div>
                  <div aria-hidden="true" style={{ display: 'flex', height: 8, borderRadius: 999, overflow: 'hidden', gap: 2 }}>
                    <div style={{ width: `${liveDistribution.posPct}%`, background: 'var(--chart-blue-1)' }} />
                    <div style={{ width: `${liveDistribution.neuPct}%`, background: 'var(--ink-muted)' }} />
                    <div style={{ width: `${liveDistribution.negPct}%`, background: 'var(--status-danger)' }} />
                  </div>
                </div>
              </>
            )}
          </div>

          <div className="card-subtle stack-sm">
            <div className="row-between">
              <strong style={{ fontSize: 'var(--text-sm)' }}>命中原话抽样（已匿名脱敏）</strong>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                {liveQuotes ? `实时命中 ${liveQuotes.length} 条 · 已脱敏` : '查数后展示真实原话'}
              </span>
            </div>
            {querying && <StateView kind="loading" variant="inline" skeletonRows={3} loadingLabel="正在查数…" />}
            {!querying && !liveQuotes && (
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', padding: '8px 0' }}>
                点击上方「立即查数」后，这里展示命中的多语种脱敏原文与中文对照，不展示无关示例原话。
              </div>
            )}
            {!querying && liveQuotes && liveQuotes.length === 0 && (
              <StateView
                kind="empty"
                variant="inline"
                title="当前条件没有命中原话"
                message="可以换个说法，或去掉站点、语种等限定条件再查。"
                actionLabel="换个问法"
                onAction={() => queryInputRef.current?.focus()}
              />
            )}
            {!querying && liveQuotes &&
              liveQuotes.map((lq) => (
                <div key={lq.voice_id} className="quote-card" style={{ background: 'var(--bg-canvas)' }}>
                  <div className="quote-meta">
                    <span>
                      <strong>匿名买家</strong> · {lq.source_domain}
                      {lq.source_lang ? ` · ${lq.source_lang.toUpperCase()}` : ''}
                    </span>
                    <span>{lq.rating !== null ? `${Math.round(lq.rating)} 星` : '未评分'}</span>
                  </div>
                  <p className="quote-original">{lq.content_redacted}</p>
                  {lq.translated_zh && (
                    <p className="quote-zh">
                      <span style={{ color: 'var(--ink-muted)', marginRight: 6 }}>[机器翻译]</span>
                      {lq.translated_zh}
                    </p>
                  )}
                </div>
              ))}
          </div>
        </div>
        )}
      </section>

      {/* 5-Gate Deep Analysis Plan Card */}
      <section className="card stack-md">
        <div className="row-between">
          <div>
            <h2 className="section-title" ref={planRef} tabIndex={-1} id="deep-plan-heading">
              深度分析 5 关规划卡（覆盖全部 8 类标准报告）
            </h2>
            <p className="page-subtitle">
              启动深度分析前先确认主题模板、样本范围、统计口径、预算档位与输出交接边界，避免盲目跑数。
            </p>
          </div>
          <div className="row" style={{ gap: 8 }}>
            {subscriptionName && <span className="badge badge-neutral">当前订阅：{subscriptionName}</span>}
            {firstReportFree && <span className="badge badge-success">首份报告免费</span>}
            <span className="badge badge-info">5 关确认</span>
          </div>
        </div>

        {/* Gate 1: Report Template */}
        <div className="card-subtle stack-sm">
          <div style={{ fontSize: 'var(--text-xs)', fontWeight: 700, color: 'var(--chart-blue-6)' }}>
            第 1 关 · 选择标准报告模板（8 选 1）
          </div>
          <div className="grid-4" role="group" aria-label="报告模板">
            {REPORT_CATALOG.map((rep) => (
              <button
                key={rep.code}
                type="button"
                aria-pressed={selectedCode === rep.code}
                className="btn btn-secondary btn-sm"
                style={{
                  justifyContent: 'flex-start',
                  textAlign: 'left',
                  whiteSpace: 'normal',
                  padding: '8px 10px',
                  borderColor: selectedCode === rep.code ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                  background: selectedCode === rep.code ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                  color: selectedCode === rep.code ? 'var(--chart-blue-6)' : 'var(--ink-primary)',
                }}
                onClick={() => {
                  setSelectedCode(rep.code);
                  setGeneratedId(null);
                  if (!tierAvailable(rep.code, budgetTier)) setBudgetTier('标准');
                }}
              >
                <div>
                  <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                    {selectedCode === rep.code ? '✓ 已选 · ' : ''}
                    {rep.group}
                  </div>
                  <div style={{ fontWeight: 600 }}>{rep.title}</div>
                </div>
              </button>
            ))}
          </div>
        </div>

        {/* Gates 2, 3, 5 compact grid */}
        <div className="grid-3">
          <div className="card-subtle">
            <div style={{ fontSize: 'var(--text-xs)', fontWeight: 700, color: 'var(--chart-blue-6)', marginBottom: 4 }}>
              第 2 关 · 范围与数据覆盖
            </div>
            <div style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>{selectedTemplate.scope}</div>
            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
              自动排除低样本 (&lt;30 条) 空白格并标明原因
            </div>
          </div>
          <div className="card-subtle">
            <div style={{ fontSize: 'var(--text-xs)', fontWeight: 700, color: 'var(--chart-blue-6)', marginBottom: 4 }}>
              第 3 关 · 指标口径校验
            </div>
            <div style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>五元组统计 + 三语脱敏原话</div>
            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
              每项结论附分子 / 分母 / 95% 稳定区间 / 基线
            </div>
          </div>
          <div className="card-subtle">
            <div style={{ fontSize: 'var(--text-xs)', fontWeight: 700, color: 'var(--chart-blue-6)', marginBottom: 4 }}>
              第 5 关 · 交付与边界
            </div>
            <div style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>输出 6 段式标准报告</div>
            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
              支持 PDF/CSV 导出与一键打包给 Sage App 专家
            </div>
          </div>
        </div>

        {/* Gate 4: 3-Tier Budget Gate */}
        <div className="card-subtle stack-sm">
          <div style={{ fontSize: 'var(--text-xs)', fontWeight: 700, color: 'var(--chart-blue-6)' }}>
            第 4 关 · 选择档位（标准 / 深度 / 全量）
          </div>
          {templatesRes.state === 'loading' && (
            <StateView kind="loading" variant="inline" skeletonRows={1} loadingLabel="正在读取档位可用性…" />
          )}
          {templatesRes.state === 'failed' && (
            <FailureState kind={templatesRes.kind} what="档位可用性" onRetry={reloadTemplates} variant="inline" />
          )}
          <div className="grid-3">
            {BUDGET_TIERS.map((tier) => {
              const active = budgetTier === tier.id;
              const available = tierAvailable(selectedCode, tier.id);
              return (
                <button
                  key={tier.id}
                  type="button"
                  className="card"
                  disabled={!available}
                  aria-pressed={active}
                  style={{
                    textAlign: 'left',
                    cursor: available ? 'pointer' : 'not-allowed',
                    opacity: available ? 1 : 0.55,
                    padding: 14,
                    borderColor: active ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                    background: active ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                  }}
                  onClick={() => {
                    setBudgetTier(tier.id);
                    setGeneratedId(null);
                  }}
                >
                  <div className="row-between" style={{ marginBottom: 4 }}>
                    <strong>
                      {active ? '✓ ' : ''}
                      {tier.id}
                    </strong>
                    <span className="badge badge-neutral">{tier.eta}</span>
                  </div>
                  <div style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--chart-blue-1)', marginBottom: 4 }}>
                    {tier.sampleScope}
                  </div>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', marginBottom: 6 }}>
                    {tier.desc}
                  </div>
                  <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                    {available ? tier.quoteCap : '本报告不提供此档位'}
                  </div>
                  {available && (
                    <div style={{ fontSize: 11, color: 'var(--ink-secondary)', marginTop: 4 }}>
                      {formatBillingLabel(selectedCode, tier.id)}
                    </div>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        {generating && (
          <StateView
            kind="computing"
            title={`正在生成《${selectedTemplate.title}》（${selectedBudget.id}档，${selectedBudget.eta}）`}
            message="六段报告逐段计算，完成后自动发布；可离开本页，稍后在报告中心查看。"
            progress={{ done: 0, total: 1, unit: ' 份报告' }}
          />
        )}
        {!generating && (generateFailure === 'unauthorized' || generateFailure === 'forbidden') && (
          <FailureState kind={generateFailure} what="报告生成" variant="inline" />
        )}
        {!generating && generateFailure && generateFailure !== 'unauthorized' && generateFailure !== 'forbidden' && (
          <StateView
            kind="error"
            variant="inline"
            title="报告未生成：服务暂不可用"
            message="报告没有生成成功，请稍后重试。"
            onAction={() => void handleGenerate()}
          />
        )}
        <div className="row-between">
          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
            当前规划：<strong>{selectedTemplate.title}</strong> · 档位：<strong>{selectedBudget.id}</strong>（{selectedBudget.eta}）·{' '}
            <span>{formatBillingLabel(selectedCode, selectedBudget.id)}</span>
          </div>
          <div className="row">
            {generatedId && (
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => onNavigate(`/reports?id=${generatedId}`)}
              >
                查看报告 →
              </button>
            )}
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
    </div>
  );
};
