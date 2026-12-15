import React, { useEffect, useRef, useState } from 'react';
import { postActionHandoff, postSmartQuery, PRIMARY_PRODUCT_ID, QueryQuote } from '../api/client';
import { HorizontalBarChart } from '../components/Charts';
import { EIGHT_REPORTS, isExecutionCommand, SAMPLE_QUOTES } from '../data/mockData';

interface Props {
  initialQuery?: string;
  onToast: (msg: string) => void;
  onNavigate: (path: string) => void;
}

type BudgetTier = 'light' | 'standard' | 'full';

const BUDGET_TIERS: {
  id: BudgetTier;
  name: string;
  sampleScope: string;
  eta: string;
  desc: string;
  costHint: string;
}[] = [
  {
    id: 'light',
    name: '轻享速览',
    sampleScope: '近 30 天抽样 800 条',
    eta: '约 2 分钟',
    desc: '快速验证单品或单站点核心趋势，适合周会前速查。',
    costHint: '低开销 · 每日免费可用',
  },
  {
    id: 'standard',
    name: '标准深挖',
    sampleScope: '近 90 天全量 5,540 条',
    eta: '约 6 分钟',
    desc: '附完整五元组指标、三语原话抽样与 1+10 竞品参照。',
    costHint: '推荐档位 · 纳入月度标准分析包',
  },
  {
    id: 'full',
    name: '全量专项',
    sampleScope: '近 180 天跨平台 + 卖家表交叉',
    eta: '约 15 分钟',
    desc: '联合退货表 (D27) 与工单表 (D24) 做根因归因与批次排查。',
    costHint: '高算力专项 · 需确认预算闸门后启动',
  },
];

export const QueryPage: React.FC<Props> = ({ initialQuery = '', onToast, onNavigate }) => {
  const [query, setQuery] = useState(initialQuery || '对比暖芽 Pro 与星护宝续航评价');
  const [remainingToday, setRemainingToday] = useState(100);
  const [dailyLimit, setDailyLimit] = useState(100);
  const [liveQuotes, setLiveQuotes] = useState<QueryQuote[] | null>(null);
  // Each query consumes daily quota, so StrictMode's double effect run must not send it twice.
  const lastAutoQuery = useRef<string | null>(null);

  const runLiveQuery = async (text: string) => {
    const result = await postSmartQuery(text);
    if (!result.live) {
      setLiveQuotes(null);
      setRemainingToday((n) => Math.max(0, n - 1));
      onToast(`服务暂不可用，先展示示例结果：「${text}」`);
      return;
    }
    if (result.dailyLimit !== undefined) setDailyLimit(result.dailyLimit);
    if (result.quotaExceeded) {
      setRemainingToday(0);
      onToast('今日即时查数次数已用完，明天自动恢复。');
      return;
    }
    if (result.remaining !== undefined) setRemainingToday(result.remaining);
    setLiveQuotes(result.quotes ?? []);
    onToast(`已完成即时查数：「${text}」，命中 ${result.totalReturned ?? 0} 条原话`);
  };
  const [handoffPrompt, setHandoffPrompt] = useState<string | null>(null);
  const [activeQueryTitle, setActiveQueryTitle] = useState('对比暖芽 Pro 与星护宝续航评价');
  const [selectedTemplateId, setSelectedTemplateId] = useState(EIGHT_REPORTS[0].id);
  const [budgetTier, setBudgetTier] = useState<BudgetTier>('standard');
  const [planApproved, setPlanApproved] = useState(false);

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

  const selectedTemplate =
    EIGHT_REPORTS.find((r) => r.id === selectedTemplateId) ?? EIGHT_REPORTS[0];
  const selectedBudget = BUDGET_TIERS.find((b) => b.id === budgetTier) ?? BUDGET_TIERS[1];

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

  const isLeakQuery = activeQueryTitle.includes('渗漏') || activeQueryTitle.includes('密封');
  const quotesToShow = isLeakQuery ? SAMPLE_QUOTES.sealLeak : SAMPLE_QUOTES.batteryTravel;

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">智能查数与深度分析规划</h1>
          <p className="page-subtitle">
            即时查数支持跨站指标与多语种原话检索；如需生成 8 类标准深度报告，请在下方确认 5 关规划卡与三档预算闸门。
          </p>
        </div>
        <div className="badge badge-info" style={{ padding: '6px 12px', fontSize: 'var(--text-xs)' }}>
          今日即时查数剩余：{remainingToday} / {dailyLimit} 次
        </div>
      </div>

      {/* Instant Smart Query */}
      <section className="card stack-md">
        <form className="query-bar" onSubmit={handleRunQuery}>
          <span className="badge badge-info">智能查数</span>
          <input
            type="text"
            className="query-input"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              if (handoffPrompt) setHandoffPrompt(null);
            }}
            placeholder="输入查数问题（如：暖芽 Pro 德国站渗漏占比、对比星护宝续航）"
          />
          <button type="submit" className="btn btn-primary btn-sm">
            立即查数
          </button>
        </form>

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
                const result = await postActionHandoff({
                  product_id: PRIMARY_PRODUCT_ID,
                  title: prompt,
                  severity: 'P2',
                  item_type: 'action',
                });
                onToast(
                  result.live && result.data
                    ? `已将查数上下文交给 Sage App 专家，当前状态：${result.data.status_cn}。`
                    : '服务暂不可用，请稍后重新交给 Sage App 专家。'
                );
              }}
            >
              交接给 Sage App 专家
            </button>
          </div>
        )}

        {/* Query Result + Lightweight Sentiment */}
        <div className="grid-2">
          <div className="card-subtle stack-md">
            <div className="row-between">
              <strong style={{ fontSize: 'var(--text-sm)' }}>即时查数结果：{activeQueryTitle}</strong>
              <span className="badge badge-neutral">样本 857 条</span>
            </div>

            <HorizontalBarChart
              data={
                isLeakQuery
                  ? [
                      { label: '暖芽 Pro (美站)', value: 3.4, displayValue: '3.4% (21/618)', highlight: true },
                      { label: '暖芽 Pro (德站)', value: 3.1, displayValue: '3.1% (11/355)', highlight: true },
                      { label: '暖芽 Pro (日站)', value: 2.4, displayValue: '2.4% (6/245)' },
                      { label: '星护宝 StarCare', value: 1.8, displayValue: '1.8% (17/920)' },
                      { label: '诺贝安 NorCare', value: 1.1, displayValue: '1.1% (3/224)' },
                    ]
                  : [
                      { label: '暖芽 Pro (本品)', value: 91, displayValue: '91% (354/389)', highlight: true },
                      { label: '诺贝安 NorCare', value: 83, displayValue: '83% (93/112)' },
                      { label: '云朵育儿 CloudTot', value: 81, displayValue: '81% (170/210)' },
                      { label: '贝暖家 BabyNest', value: 77, displayValue: '77% (201/261)' },
                      { label: '星护宝 StarCare', value: 64, displayValue: '64% (300/468)' },
                    ]
              }
              maxVal={isLeakQuery ? 5 : 100}
            />

            {/* Lightweight Sentiment */}
            <div style={{ borderTop: '1px solid var(--border-hairline)', paddingTop: 10 }}>
              <div className="row-between" style={{ fontSize: 'var(--text-xs)', marginBottom: 6 }}>
                <span className="muted">轻量情绪分布（当前命中样本）</span>
                <span className="mono">正向 76% · 中性 15% · 负向 9%</span>
              </div>
              <div style={{ display: 'flex', height: 8, borderRadius: 999, overflow: 'hidden', gap: 2 }}>
                <div style={{ width: '76%', background: 'var(--chart-blue-1)' }} />
                <div style={{ width: '15%', background: 'var(--chart-blue-4)' }} />
                <div style={{ width: '9%', background: 'var(--status-danger)' }} />
              </div>
            </div>
          </div>

          <div className="card-subtle stack-sm">
            <div className="row-between">
              <strong style={{ fontSize: 'var(--text-sm)' }}>命中原话抽样（匿名三语）</strong>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                {liveQuotes ? `实时命中 ${liveQuotes.length} 条 · 已脱敏` : '含中文对照'}
              </span>
            </div>
            {liveQuotes && liveQuotes.length === 0 && (
              <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>
                当前条件没有命中原话，可换个说法再查。
              </div>
            )}
            {liveQuotes &&
              liveQuotes.map((lq) => (
                <div key={lq.voice_id} className="quote-card" style={{ background: 'var(--bg-canvas)' }}>
                  <div className="quote-meta">
                    <span>
                      <strong>匿名买家</strong> · {lq.source_domain}
                    </span>
                    <span>{lq.rating ? '★'.repeat(Math.round(lq.rating)) : '未评分'}</span>
                  </div>
                  <p className="quote-original">{lq.content_redacted}</p>
                </div>
              ))}
            {!liveQuotes && quotesToShow.map((q) => (
              <div key={q.id} className="quote-card" style={{ background: 'var(--bg-canvas)' }}>
                <div className="quote-meta">
                  <span>
                    <strong>{q.buyerTag}</strong> · {q.platform}
                  </span>
                  <span>{'★'.repeat(q.rating)} · {q.date}</span>
                </div>
                <p className="quote-original">{q.original}</p>
                <p className="quote-zh">{q.zh}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 5-Gate Deep Analysis Plan Card */}
      <section className="card stack-md">
        <div className="row-between">
          <div>
            <h2 className="section-title">深度分析 5 关规划卡（覆盖全部 8 类标准报告）</h2>
            <p className="page-subtitle">
              启动深度分析前先确认主题模板、样本范围、统计口径、预算档位与输出交接边界，避免盲目跑数。
            </p>
          </div>
          <span className="badge badge-info">5 关确认</span>
        </div>

        {/* Gate 1: Report Template */}
        <div className="card-subtle stack-sm">
          <div style={{ fontSize: 'var(--text-xs)', fontWeight: 700, color: 'var(--chart-blue-6)' }}>
            第 1 关 · 选择标准报告模板（8 选 1）
          </div>
          <div className="grid-4">
            {EIGHT_REPORTS.map((rep) => (
              <button
                key={rep.id}
                type="button"
                className="btn btn-secondary btn-sm"
                style={{
                  justifyContent: 'flex-start',
                  textAlign: 'left',
                  whiteSpace: 'normal',
                  padding: '8px 10px',
                  borderColor: selectedTemplateId === rep.id ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                  background: selectedTemplateId === rep.id ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                  color: selectedTemplateId === rep.id ? 'var(--chart-blue-6)' : 'var(--ink-primary)',
                }}
                onClick={() => {
                  setSelectedTemplateId(rep.id);
                  setPlanApproved(false);
                }}
              >
                <div>
                  <div style={{ fontSize: 10, color: 'var(--ink-muted)' }}>{rep.category}</div>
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
            第 4 关 · 三档预算与算力闸门
          </div>
          <div className="grid-3">
            {BUDGET_TIERS.map((tier) => {
              const active = budgetTier === tier.id;
              return (
                <button
                  key={tier.id}
                  type="button"
                  className="card"
                  style={{
                    textAlign: 'left',
                    cursor: 'pointer',
                    padding: 14,
                    borderColor: active ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                    background: active ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
                  }}
                  onClick={() => {
                    setBudgetTier(tier.id);
                    setPlanApproved(false);
                  }}
                >
                  <div className="row-between" style={{ marginBottom: 4 }}>
                    <strong>{tier.name}</strong>
                    <span className="badge badge-neutral">{tier.eta}</span>
                  </div>
                  <div style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--chart-blue-1)', marginBottom: 4 }}>
                    {tier.sampleScope}
                  </div>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', marginBottom: 6 }}>
                    {tier.desc}
                  </div>
                  <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{tier.costHint}</div>
                </button>
              );
            })}
          </div>
        </div>

        <div className="row-between">
          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
            当前规划：<strong>{selectedTemplate.title}</strong> · 档位：<strong>{selectedBudget.name}</strong>（{selectedBudget.eta}）
          </div>
          <div className="row">
            {planApproved && (
              <button type="button" className="btn btn-secondary" onClick={() => onNavigate('/reports')}>
                前往报告中心查看 →
              </button>
            )}
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setPlanApproved(true);
                onToast(`已确认 5 关规划与「${selectedBudget.name}」闸门，报告《${selectedTemplate.title}》正在生成。`);
              }}
            >
              确认规划并启动深度分析
            </button>
          </div>
        </div>
      </section>
    </div>
  );
};
