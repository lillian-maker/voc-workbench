import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  FailureKind,
  getOverview,
  getProducts,
  getQueryQuota,
  getThemes,
  postActionHandoff,
  postSmartQuery,
  QueryFilters,
  QueryQuote,
} from '../api/client';
import { parseHashSearchParams } from '../api/routeParams';
import { useResource } from '../api/useResource';
import { HorizontalBarChart } from '../components/Charts';
import { InlineLabelCorrector } from '../components/InlineLabelCorrector';
import { FailureState, failureToastMessage, rateLimitMessage, StateView } from '../components/StateView';
import { isExecutionCommand } from '../data/mockData';

interface Props {
  initialQuery?: string;
  routeSearch?: string;
  onToast: (msg: string) => void;
  onNavigate: (path: string) => void;
  onLabelCorrected?: () => void;
}

const DOMAIN_CN: Record<string, string> = {
  review: '公开评论',
  return: '退货原因',
  buyer_message: '买家消息',
  service_ticket: '客服工单',
  order: '订单备注',
};

function quotesToCsv(quotes: QueryQuote[]): string {
  const rows: string[][] = [['原话编号', '商品编号', '渠道', '站点', '语种', '星级', '日期', '主题', '情感', '脱敏原话', '中文对照']];
  for (const q of quotes) {
    rows.push([
      q.voice_id,
      q.product_id,
      DOMAIN_CN[q.source_domain] ?? q.source_domain,
      q.country_code ?? '',
      q.source_lang ?? '',
      q.rating !== null ? String(q.rating) : '',
      q.occurred_at ?? '',
      q.theme_name ?? '',
      q.sentiment ?? '',
      q.content_redacted,
      q.translated_zh ?? '',
    ]);
  }
  return rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(',')).join('\n');
}

export const QueryPage: React.FC<Props> = ({ initialQuery = '', routeSearch = '', onToast, onNavigate, onLabelCorrected }) => {
  const initialParams = useMemo(() => parseHashSearchParams(routeSearch), [routeSearch]);
  const [query, setQuery] = useState(() => initialParams.get('q') || initialQuery || '');
  const [remainingToday, setRemainingToday] = useState<number | null>(null);
  const [dailyLimit, setDailyLimit] = useState(100);
  const [liveQuotes, setLiveQuotes] = useState<QueryQuote[] | null>(null);
  const [totalMatched, setTotalMatched] = useState<number>(0);
  const [querying, setQuerying] = useState(false);
  const [queryFailure, setQueryFailure] = useState<{ kind: FailureKind; text: string } | null>(null);
  const [handoffPrompt, setHandoffPrompt] = useState<string | null>(null);
  const [activeQueryTitle, setActiveQueryTitle] = useState('');
  const [inheritedRole, setInheritedRole] = useState<string>(() => initialParams.get('role') || '');

  // Structured multi-filter lab state (inherits context from Overview hash params when present)
  const [productId, setProductId] = useState('');
  const [themeId, setThemeId] = useState('');
  const [sentiment, setSentiment] = useState('');
  const [country, setCountry] = useState(() => initialParams.get('country') || '');
  const [windowDays, setWindowDays] = useState<string>(() => initialParams.get('window_days') || '');
  const [sourceDomain, setSourceDomain] = useState(() => initialParams.get('source_domain') || '');
  const [includeVine, setIncludeVine] = useState<boolean>(
    () => initialParams.get('include_vine') === '1' || initialParams.get('include_vine') === 'true'
  );
  const [rating, setRating] = useState<string>('');
  const [keyword, setKeyword] = useState('');

  const lastAutoQuery = useRef<string | null>(null);
  const queryInputRef = useRef<HTMLInputElement>(null);

  const [overviewRes] = useResource(getOverview);
  const [productsRes] = useResource(getProducts);
  const [themesRes] = useResource(getThemes);

  const setupStage = overviewRes.state === 'ready' ? overviewRes.data.setup_stage : undefined;
  const isFirstUse = setupStage === 'not_started' || setupStage === 'collecting';
  const primaryProductId = overviewRes.state === 'ready' ? overviewRes.data.primary_product_id ?? null : null;
  const availableCountries = overviewRes.state === 'ready' ? overviewRes.data.available_filters?.countries ?? [] : [];
  const allProducts = useMemo(() => {
    if (productsRes.state !== 'ready') return [];
    return [...productsRes.data.own_products, ...productsRes.data.competitor_products];
  }, [productsRes]);
  const allThemes = themesRes.state === 'ready' ? themesRes.data.themes : [];

  const currentFilters = (): QueryFilters => ({
    product_id: productId || undefined,
    theme_id: themeId || undefined,
    sentiment: sentiment || undefined,
    country: country || undefined,
    window_days: windowDays ? Number(windowDays) : undefined,
    source_domain: sourceDomain || undefined,
    include_vine: includeVine || undefined,
    rating: rating ? Number(rating) : undefined,
    keyword: keyword.trim() || undefined,
    limit: 50,
  });

  const runLiveQuery = async (text: string, overrideFilters?: QueryFilters) => {
    const label = text.trim() || '按筛选条件查数';
    setQuerying(true);
    setQueryFailure(null);
    setActiveQueryTitle(label);
    const result = await postSmartQuery(label, overrideFilters ?? currentFilters());
    setQuerying(false);
    if (result.dailyLimit !== undefined) setDailyLimit(result.dailyLimit);
    if (result.quotaExceeded) {
      setRemainingToday(0);
      setLiveQuotes(null);
      setQueryFailure({ kind: 'rate_limited', text: label });
      return;
    }
    if (!result.live || result.kind) {
      setLiveQuotes(null);
      setQueryFailure({ kind: result.kind ?? 'network', text: label });
      return;
    }
    if (result.remaining !== undefined) setRemainingToday(result.remaining);
    const list = result.quotes ?? [];
    setLiveQuotes(list);
    setTotalMatched(result.totalReturned ?? list.length);
    onToast(`已完成即时查数：「${label}」，命中 ${list.length} 条原话`);
  };

  useEffect(() => {
    let cancelled = false;
    void getQueryQuota().then((res) => {
      if (cancelled || !res.data) return;
      setDailyLimit(res.data.daily_limit);
      setRemainingToday((prev) => prev ?? res.data!.remaining);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const sp = parseHashSearchParams(routeSearch);
    const paramQ = sp.get('q') || '';
    const effectiveQ = paramQ || initialQuery || '';
    const paramCountry = sp.get('country') || '';
    const paramWin = sp.get('window_days') || '';
    const paramSource = sp.get('source_domain') || '';
    const paramRole = sp.get('role') || '';
    const paramVine = sp.get('include_vine') === '1' || sp.get('include_vine') === 'true';

    if (paramRole) setInheritedRole(paramRole);
    if (paramCountry) setCountry(paramCountry);
    if (paramWin) setWindowDays(paramWin);
    if (paramSource) setSourceDomain(paramSource);
    if (paramVine) setIncludeVine(true);

    if (effectiveQ) {
      setQuery(effectiveQ);
      const runKey = `${effectiveQ}|${routeSearch}`;
      if (isExecutionCommand(effectiveQ)) {
        setHandoffPrompt(effectiveQ);
      } else if (lastAutoQuery.current !== runKey) {
        lastAutoQuery.current = runKey;
        const inheritedFilters: QueryFilters = {
          country: paramCountry || undefined,
          window_days: paramWin && /^\d+$/.test(paramWin) ? Number(paramWin) : undefined,
          source_domain: paramSource || undefined,
          include_vine: paramVine || undefined,
          limit: 50,
        };
        void runLiveQuery(effectiveQ, inheritedFilters);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialQuery, routeSearch]);

  const handleRunQuery = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = query.trim();
    if (trimmed && isExecutionCommand(trimmed)) {
      setHandoffPrompt(trimmed);
      return;
    }
    setHandoffPrompt(null);
    void runLiveQuery(trimmed || '结构化多维筛选查数');
  };

  const handleResetFilters = () => {
    setProductId('');
    setThemeId('');
    setSentiment('');
    setCountry('');
    setWindowDays('');
    setSourceDomain('');
    setIncludeVine(false);
    setInheritedRole('');
    setRating('');
    setKeyword('');
  };

  const handleExportCsv = () => {
    if (!liveQuotes || liveQuotes.length === 0) return;
    const blob = new Blob(['\ufeff' + quotesToCsv(liveQuotes)], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `客户声音查数原话_${liveQuotes.length}条.csv`;
    link.click();
    URL.revokeObjectURL(url);
    onToast(`已导出 ${liveQuotes.length} 条脱敏原话 CSV。`);
  };

  const liveDistribution = useMemo(() => {
    if (!liveQuotes || liveQuotes.length === 0) return null;
    const total = liveQuotes.length;
    const pos = liveQuotes.filter((q) => (q.sentiment ? q.sentiment === 'positive' : q.rating !== null && q.rating >= 4)).length;
    const neg = liveQuotes.filter((q) => (q.sentiment ? q.sentiment === 'negative' : q.rating !== null && q.rating <= 2)).length;
    const posPct = Math.round((pos / total) * 100);
    const negPct = Math.round((neg / total) * 100);
    const neuPct = Math.max(0, 100 - posPct - negPct);

    const byBucket: Record<string, number> = {};
    for (const q of liveQuotes) {
      const key =
        q.theme_name
          ? q.theme_name
          : q.rating !== null
            ? `${Math.round(q.rating)} 星评价`
            : DOMAIN_CN[q.source_domain] ?? '其他原话';
      byBucket[key] = (byBucket[key] ?? 0) + 1;
    }
    const bars = Object.entries(byBucket)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 8)
      .map(([label, count]) => ({
        label,
        value: Math.round((count / total) * 1000) / 10,
        displayValue: `${((count / total) * 100).toFixed(1)}% (${count}/${total})`,
        highlight: count === Math.max(...Object.values(byBucket)),
      }));
    return { total, posPct, neuPct, negPct, bars };
  }, [liveQuotes]);

  const hasFilters = Boolean(
    productId || themeId || sentiment || country || windowDays || sourceDomain || includeVine || rating || keyword.trim()
  );

  const contextTags: string[] = [];
  if (inheritedRole) contextTags.push(`${inheritedRole}视角`);
  if (windowDays) contextTags.push(`近 ${windowDays} 天`);
  if (country) contextTags.push(`${country} 站`);
  if (sourceDomain) contextTags.push(DOMAIN_CN[sourceDomain] ?? sourceDomain);
  if (includeVine) contextTags.push('含 Vine 评价');

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">智能查数与原话实验室</h1>
          <p className="page-subtitle">
            支持按商品、主题、情感、站点、星级、渠道与关键词组合检索多语种脱敏原话，支持一键导出 CSV 与人工纠错；生成 8 类标准报告请直达「报告中心」。
          </p>
        </div>
        <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
          <span
            className={`badge ${remainingToday === 0 ? 'badge-warning' : 'badge-info'}`}
            style={{ padding: '6px 12px', fontSize: 'var(--text-xs)' }}
          >
            {remainingToday === 0 ? '已达今日上限 · ' : ''}今日即时查数剩余：{remainingToday ?? '—'} / {dailyLimit} 次
          </span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => onNavigate('/reports?new=1&template=1')}
          >
            去报告中心生成深度报告 →
          </button>
        </div>
      </div>

      {/* Query Bar + Structured Filters */}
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
            placeholder="输入查数问题，或直接使用下方多维筛选器（例如：暖芽 Pro 德国站渗漏原话有哪些）"
          />
          <button type="submit" className="btn btn-primary btn-sm" disabled={querying}>
            {querying ? '查数中…' : '立即查数'}
          </button>
        </form>

        {contextTags.length > 0 && (
          <div className="row" style={{ gap: 6, flexWrap: 'wrap' }} data-testid="query-inherited-context">
            <span className="badge badge-info">已承接总览上下文：{contextTags.join(' · ')}</span>
          </div>
        )}

        {/* Structured Multi-Filter Bar */}
        {!isFirstUse && (
          <div className="query-filter-grid" role="region" aria-label="多维原话筛选条件">
            <label className="slice-filter-group">
              <span className="slice-filter-label">时间窗</span>
              <select
                className="slice-select"
                aria-label="按时间窗筛选"
                value={windowDays}
                onChange={(e) => setWindowDays(e.target.value)}
              >
                <option value="">全部时间</option>
                <option value="30">近 30 天</option>
                <option value="90">近 90 天</option>
                <option value="180">近 180 天</option>
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">商品</span>
              <select
                className="slice-select"
                aria-label="按商品筛选"
                value={productId}
                onChange={(e) => setProductId(e.target.value)}
              >
                <option value="">全部监测商品</option>
                {allProducts.map((p) => (
                  <option key={p.product_id} value={p.product_id}>
                    {p.is_own ? '【本品】' : '【竞品】'}
                    {p.title}
                  </option>
                ))}
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">主题</span>
              <select
                className="slice-select"
                aria-label="按主题筛选"
                value={themeId}
                onChange={(e) => setThemeId(e.target.value)}
                style={{ maxWidth: 200 }}
              >
                <option value="">全部 60 个主题</option>
                {allThemes.map((t) => (
                  <option key={t.theme_id} value={t.theme_id}>
                    {t.name_cn}
                  </option>
                ))}
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">情感</span>
              <select
                className="slice-select"
                aria-label="按情感筛选"
                value={sentiment}
                onChange={(e) => setSentiment(e.target.value)}
              >
                <option value="">全部情感</option>
                <option value="negative">负面</option>
                <option value="positive">正面</option>
                <option value="neutral">中性</option>
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">站点</span>
              <select
                className="slice-select"
                aria-label="按站点筛选"
                value={country}
                onChange={(e) => setCountry(e.target.value)}
              >
                <option value="">全部站点</option>
                {(availableCountries.length ? availableCountries : ['US', 'DE', 'JP']).map((c) => (
                  <option key={c} value={c}>
                    {c} 站
                  </option>
                ))}
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">星级</span>
              <select
                className="slice-select"
                aria-label="按星级筛选"
                value={rating}
                onChange={(e) => setRating(e.target.value)}
              >
                <option value="">全部星级</option>
                <option value="1">1 星</option>
                <option value="2">2 星</option>
                <option value="3">3 星</option>
                <option value="4">4 星</option>
                <option value="5">5 星</option>
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">渠道</span>
              <select
                className="slice-select"
                aria-label="按渠道筛选"
                value={sourceDomain}
                onChange={(e) => setSourceDomain(e.target.value)}
              >
                <option value="">全部渠道</option>
                <option value="review">公开评论</option>
                <option value="return">退货原因</option>
                <option value="buyer_message">买家消息</option>
                <option value="service_ticket">客服工单</option>
              </select>
            </label>

            <label className="slice-filter-group">
              <span className="slice-filter-label">关键词</span>
              <input
                type="text"
                className="slice-select"
                aria-label="按原文或译文关键词精确筛选"
                placeholder="如：leak / 漏水 / 37"
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                style={{ width: 150 }}
              />
            </label>

            <div className="row" style={{ gap: 6 }}>
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                disabled={querying}
                onClick={() => void runLiveQuery(query || '按筛选条件检索原话')}
              >
                按条件筛选查数
              </button>
              {hasFilters && (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  style={{ border: '1px solid var(--border-hairline)' }}
                  onClick={handleResetFilters}
                >
                  清空条件
                </button>
              )}
            </div>
          </div>
        )}

        {queryFailure?.kind === 'rate_limited' && (
          <StateView
            kind="rate_limited"
            variant="bar"
            message={rateLimitMessage(dailyLimit)}
            actionLabel="生成报告"
            onAction={() => onNavigate('/reports?new=1&template=1')}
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

        {/* Query Results */}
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
                : '先贴 1 个商品链接或连接店铺，评论入库后即可按自然语言与多维条件检索多语种脱敏原话。接入前不展示示例结果。'
            }
            actionLabel={setupStage === 'collecting' ? '查看建档进度' : '贴商品链接开始'}
            onAction={() => onNavigate('/onboarding')}
            secondaryLabel="去连接数据源"
            onSecondary={() => onNavigate('/connectors')}
          />
        ) : liveQuotes === null ? (
          <div className="card-subtle stack-sm" style={{ padding: 14 }}>
            <strong style={{ fontSize: 'var(--text-sm)' }}>快速开始查数与原话核验</strong>
            <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
              点击上方「立即查数」或选择商品、主题、站点、星级组合后点击「按条件筛选查数」，实时检索脱敏原话、统计分布并导出 CSV。
            </p>
            <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
              {[
                { label: '德国站 1 星差评原话', f: { country: 'DE', rating: 1, limit: 50 } },
                { label: '本品全部退货原因原话', f: { product_id: primaryProductId ?? undefined, source_domain: 'return', limit: 50 } },
                { label: '本品高星好评卖点原话', f: { product_id: primaryProductId ?? undefined, sentiment: 'positive', limit: 50 } },
              ].map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => {
                    setQuery(preset.label);
                    void runLiveQuery(preset.label, preset.f);
                  }}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="stack-md">
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                <strong style={{ fontSize: 'var(--text-base)' }}>即时查数结果：{activeQueryTitle}</strong>
                <span className="badge badge-info">命中 {totalMatched} 条脱敏原话</span>
              </div>
              <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                {liveQuotes.length > 0 && (
                  <button type="button" className="btn btn-secondary btn-sm" onClick={handleExportCsv}>
                    导出当前原话 CSV
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => onNavigate('/reports?new=1&template=1')}
                >
                  基于当前范围生成深度报告 →
                </button>
              </div>
            </div>

            {liveQuotes.length === 0 ? (
              <StateView
                kind="empty"
                variant="inline"
                title="当前条件未命中符合的原话"
                message="可以放宽站点、星级或关键词条件后重新查数。"
                actionLabel="清空条件重查"
                onAction={() => {
                  handleResetFilters();
                  void runLiveQuery('全部最新脱敏原话', { limit: 50 });
                }}
              />
            ) : (
              <>
                {liveDistribution && (
                  <div className="grid-2">
                    <div className="card-subtle stack-sm">
                      <strong style={{ fontSize: 'var(--text-sm)' }}>命中原话情感概览（实时统计）</strong>
                      <div className="tuple-strip">
                        <div className="tuple-item">
                          <span className="tuple-label">正面</span>
                          <span className="tuple-value" style={{ color: 'var(--status-success)' }}>
                            {liveDistribution.posPct}%
                          </span>
                        </div>
                        <div className="tuple-item">
                          <span className="tuple-label">中性</span>
                          <span className="tuple-value">{liveDistribution.neuPct}%</span>
                        </div>
                        <div className="tuple-item">
                          <span className="tuple-label">负面</span>
                          <span className="tuple-value" style={{ color: 'var(--status-danger)' }}>
                            {liveDistribution.negPct}%
                          </span>
                        </div>
                        <div className="tuple-item">
                          <span className="tuple-label">本次样本</span>
                          <span className="tuple-value">{liveDistribution.total} 条</span>
                        </div>
                      </div>
                    </div>
                    <div className="card-subtle">
                      <HorizontalBarChart title="命中原话主题 / 类型分布" data={liveDistribution.bars} maxVal={100} />
                    </div>
                  </div>
                )}

                <div className="stack-sm">
                  {liveQuotes.map((q) => (
                    <div key={q.voice_id} className="quote-card">
                      <div className="quote-meta">
                        <span>
                          <strong>{DOMAIN_CN[q.source_domain] ?? q.source_domain}</strong>
                          {q.country_code ? ` · ${q.country_code} 站` : ''}
                          {q.source_lang ? ` · ${q.source_lang.toUpperCase()}` : ''}
                          {q.theme_name ? ` · ${q.theme_name}` : ''}
                          {q.label_method === 'human' && (
                            <span className="badge badge-success" style={{ marginLeft: 6 }}>人工已纠错</span>
                          )}
                        </span>
                        <span>
                          {q.rating !== null ? `${q.rating}★` : '无星级'}
                          {q.occurred_at ? ` · ${q.occurred_at}` : ''}
                        </span>
                      </div>
                      <p className="quote-original">{q.content_redacted}</p>
                      {q.translated_zh && (
                        <p className="quote-zh">
                          <span style={{ color: 'var(--ink-muted)', marginRight: 6 }}>[机器翻译]</span>
                          {q.translated_zh}
                        </p>
                      )}
                      <InlineLabelCorrector
                        voiceId={q.voice_id}
                        currentThemeId={q.theme_id}
                        currentSentiment={q.sentiment}
                        onCorrected={() => {
                          onLabelCorrected?.();
                          onToast('已人工改判标签并写入，下次查数与总览指标自动同步。');
                        }}
                      />
                    </div>
                  ))}
                </div>
              </>
            )}
          </div>
        )}
      </section>
    </div>
  );
};
