import React, { useCallback, useEffect, useState } from 'react';
import { HorizontalBarChart } from '../components/Charts';
import {
  getProduct,
  getProducts,
  MatrixCell,
  postActionHandoff,
  ProductDetail,
  ProductQuote,
  ProductsView,
} from '../api/client';

interface Props {
  productId?: string;
  onNavigate: (path: string) => void;
  onToast: (msg: string) => void;
}

type ProductTab = '健康改良' | 'NPS' | '主题原话' | '营销卖点' | '物流矩阵' | '竞品品牌';
const PRODUCT_TABS: ProductTab[] = ['健康改良', 'NPS', '主题原话', '营销卖点', '物流矩阵', '竞品品牌'];

type Load<T> = { state: 'loading' } | { state: 'offline' } | { state: 'missing' } | { state: 'ready'; data: T };

const fmtRating = (r: number | null) => (r === null ? '—' : `${r.toFixed(2)}★`);
const fmtNps = (n: number | null) => (n === null ? '—' : `${n > 0 ? '+' : ''}${n.toFixed(1)}`);
const fmtPct = (n: number) => `${n.toFixed(1)}%`;

const QuoteCard: React.FC<{ q: ProductQuote }> = ({ q }) => (
  <div className="quote-card">
    <div className="quote-meta">
      <span>
        <strong>匿名买家</strong> · {q.platform === 'amazon' ? 'Amazon' : q.platform} · {q.lang_cn}
        {q.theme_name ? ` · ${q.theme_name}` : ''}
      </span>
      <span>
        {q.rating !== null ? `${'★'.repeat(q.rating)}${'☆'.repeat(5 - q.rating)}` : ''} · {q.occurred_at}
      </span>
    </div>
    <p className="quote-original">{q.original}</p>
    {q.lang !== 'zh' && q.zh && <p className="quote-zh">{q.zh}</p>}
  </div>
);

const StateBox: React.FC<{ text: string; onRetry?: () => void }> = ({ text, onRetry }) => (
  <div className="card stack-sm" role="status">
    <div style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>{text}</div>
    {onRetry && (
      <div>
        <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
          重新加载
        </button>
      </div>
    )}
  </div>
);

export const ProductsPage: React.FC<Props> = ({ productId, onNavigate, onToast }) => {
  const [activeTab, setActiveTab] = useState<ProductTab>('健康改良');
  const [view, setView] = useState<Load<ProductsView>>({ state: 'loading' });
  const [detail, setDetail] = useState<Load<ProductDetail>>({ state: 'loading' });
  const [cellModal, setCellModal] = useState<{ title: string; cell: MatrixCell } | null>(null);
  const [handingOff, setHandingOff] = useState(false);

  const loadView = useCallback(() => {
    setView({ state: 'loading' });
    getProducts().then((res) => setView(res.live && res.data ? { state: 'ready', data: res.data } : { state: 'offline' }));
  }, []);

  const loadDetail = useCallback(() => {
    if (!productId) return;
    setDetail({ state: 'loading' });
    getProduct(productId).then((res) => {
      if (res.status === 404) setDetail({ state: 'missing' });
      else if (res.live && res.data) setDetail({ state: 'ready', data: res.data });
      else setDetail({ state: 'offline' });
    });
  }, [productId]);

  useEffect(() => {
    loadView();
  }, [loadView]);

  useEffect(() => {
    setActiveTab('健康改良');
    loadDetail();
  }, [loadDetail]);

  const handoffTopIssue = async (d: ProductDetail) => {
    const issue = d.themes.find((t) => t.name === d.product.top_issue);
    if (!issue) return;
    setHandingOff(true);
    const result = await postActionHandoff({
      product_id: d.product.product_id,
      title: `${d.product.title}：${issue.name}（差评占比 ${fmtPct(issue.negative_rate_pct)}，${issue.negative_count}/${issue.samples} 条）`,
      severity: d.product.safety_alerts > 0 ? 'P0' : issue.recommendation === '立刻修补' ? 'P1' : 'P2',
      item_type: 'improve',
    });
    setHandingOff(false);
    onToast(
      result.live && result.data
        ? `已交给 Sage App 专家，当前状态：${result.data.status_cn}。进度会同步到效果回看。`
        : '服务暂不可用，本次未能交接，请稍后重试。'
    );
  };

  if (productId) {
    if (detail.state === 'loading') return <StateBox text="正在读取商品数据…" />;
    if (detail.state === 'offline') return <StateBox text="服务暂不可用，商品数据稍后再试。" onRetry={loadDetail} />;
    if (detail.state === 'missing') {
      return (
        <div className="stack-md">
          <StateBox text="没有找到这个商品，它可能已停止监测。" />
          <div>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => onNavigate('/products')}>
              返回商品列表
            </button>
          </div>
        </div>
      );
    }
    const d = detail.data;
    const p = d.product;
    const competitors = view.state === 'ready' ? view.data.competitor_products : [];
    const strengths = d.themes
      .filter((t) => t.samples >= 3 && t.positive_count > 0)
      .sort((a, b) => b.positive_rate_pct - a.positive_rate_pct)
      .slice(0, 6);
    const issues = d.themes.filter((t) => t.negative_count > 0).sort((a, b) => b.negative_count - a.negative_count);

    return (
      <div className="stack-lg">
        <div className="page-header" style={{ marginBottom: 0 }}>
          <div>
            <div className="row" style={{ gap: 8, marginBottom: 6 }}>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('/products')}>
                ← 返回商品列表与 1+10 矩阵
              </button>
              <span className="badge badge-neutral">{p.sku}</span>
              <span className="badge badge-neutral">{p.is_own ? '本品' : `竞品 ${p.slot_index}`}</span>
              {p.safety_alerts > 0 && <span className="badge badge-danger">含 {p.safety_alerts} 项安全提醒</span>}
            </div>
            <h1 className="page-title">{p.title}</h1>
            <p className="page-subtitle">
              健康分 {p.health_score ?? '—'} · 平均星级 {fmtRating(p.avg_rating)} · 样本 {p.samples} 条 ·{' '}
              {d.languages.map((l) => `${l.lang_cn} ${l.samples}`).join(' / ')}
            </p>
          </div>
          {p.is_own && p.top_issue && (
            <button type="button" className="btn btn-primary" disabled={handingOff} onClick={() => void handoffTopIssue(d)}>
              {handingOff ? '交接中…' : '把首要问题交给专家'}
            </button>
          )}
        </div>

        <div className="tabs-bar" role="tablist" aria-label="单品分析维度">
          {PRODUCT_TABS.map((tab) => (
            <button
              key={tab}
              type="button"
              role="tab"
              aria-selected={activeTab === tab}
              className={`tab-btn ${activeTab === tab ? 'active' : ''}`}
              onClick={() => setActiveTab(tab)}
            >
              {tab}
            </button>
          ))}
        </div>

        {p.samples === 0 && <StateBox text="这个商品还没有收集到评论，接入数据后自动计算。" />}

        {p.samples > 0 && activeTab === '健康改良' && (
          <div className="grid-2">
            <div className="card stack-md">
              <h3 className="section-title">健康分与改良建议</h3>
              <div className="tuple-strip">
                <div className="tuple-item">
                  <span className="tuple-label">健康分</span>
                  <span className="tuple-value">{p.health_score ?? '—'}</span>
                </div>
                <div className="tuple-item">
                  <span className="tuple-label">建议</span>
                  <span className="tuple-value" style={{ fontFamily: 'var(--font-sans)' }}>{p.recommendation ?? '—'}</span>
                </div>
                <div className="tuple-item">
                  <span className="tuple-label">差评占比</span>
                  <span className="tuple-value">{fmtPct(p.negative_rate_pct)}</span>
                </div>
                <div className="tuple-item">
                  <span className="tuple-label">95% 稳定区间</span>
                  <span className="tuple-value">
                    {fmtPct(p.negative_rate_ci_pct[0])}–{fmtPct(p.negative_rate_ci_pct[1])}
                  </span>
                </div>
              </div>
              {d.one_star_gap && d.one_star_gap.one_star_reviews > 0 && (
                <div className="card-subtle" style={{ fontSize: 'var(--text-sm)' }}>
                  <strong>一星差评修复空间：</strong>当前一星 {d.one_star_gap.one_star_reviews} 条（
                  {fmtPct(d.one_star_gap.one_star_share * 100)}）。若一半改善到四星，平均星级约从{' '}
                  {d.one_star_gap.current_rating.toFixed(2)}★ 提升到 {d.one_star_gap.projected_rating.toFixed(2)}★。
                </div>
              )}
            </div>
            <div className="card stack-sm">
              <h3 className="section-title">问题主题（按差评条数）</h3>
              {issues.length === 0 ? (
                <div className="sample-note">暂无差评主题。</div>
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>主题</th>
                        <th>差评 / 样本</th>
                        <th>差评占比</th>
                        <th>建议</th>
                      </tr>
                    </thead>
                    <tbody>
                      {issues.map((t) => (
                        <tr key={t.theme_id}>
                          <td>{t.name}</td>
                          <td className="mono">
                            {t.negative_count} / {t.samples}
                          </td>
                          <td className="mono">
                            {fmtPct(t.negative_rate_pct)}
                            <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                              {fmtPct(t.ci_pct[0])}–{fmtPct(t.ci_pct[1])}
                            </div>
                          </td>
                          <td>
                            <span
                              className={`badge ${t.recommendation === '立刻修补' ? 'badge-danger' : t.recommendation === '重点改良' ? 'badge-warning' : 'badge-neutral'}`}
                            >
                              {t.recommendation ?? '持续观察'}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {p.samples > 0 && activeTab === 'NPS' && (
          <div className="stack-md">
            <div className="disclaimer-banner" role="note" aria-label="NPS 估算说明">
              <span className="badge badge-warning">不可关闭说明</span>
              <div>
                <strong>公开评论估算说明：</strong>
                此处净推荐值（NPS）由公开评论星级与情感推算，是<strong>估算值</strong>，不是问卷结果；用于看趋势和竞品相对位置，不能替代正式满意度调研。
              </div>
            </div>
            {d.nps && (
              <div className="grid-3">
                <div className="card">
                  <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>估算净推荐值</div>
                  <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--chart-blue-1)', marginTop: 4 }}>
                    {fmtNps(d.nps.estimate)}
                  </div>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                    95% 区间 {fmtNps(d.nps.ci[0])} 至 {fmtNps(d.nps.ci[1])} · 样本 {d.nps.samples} 条
                  </div>
                </div>
                <div className="card">
                  <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>推荐者（五星）</div>
                  <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, marginTop: 4 }}>
                    {fmtPct((d.nps.promoters / d.nps.samples) * 100)}
                  </div>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                    {d.nps.promoters} / {d.nps.samples}
                  </div>
                </div>
                <div className="card">
                  <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>贬损者（一至三星）</div>
                  <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--status-danger)', marginTop: 4 }}>
                    {fmtPct((d.nps.detractors / d.nps.samples) * 100)}
                  </div>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                    {d.nps.detractors} / {d.nps.samples}
                  </div>
                </div>
              </div>
            )}
            <div className="card">
              <HorizontalBarChart
                title="星级分布"
                data={['5', '4', '3', '2', '1'].map((k) => ({
                  label: `${k} 星`,
                  value: d.rating_distribution[k] ?? 0,
                  displayValue: `${d.rating_distribution[k] ?? 0} 条`,
                  highlight: k === '5',
                }))}
              />
            </div>
          </div>
        )}

        {p.samples > 0 && activeTab === '主题原话' && (
          <div className="card stack-md">
            <h3 className="section-title">多语种原话（差评在前，已匿名脱敏）</h3>
            <div className="stack-sm">
              {d.quotes.map((q) => (
                <QuoteCard key={q.voice_id} q={q} />
              ))}
            </div>
          </div>
        )}

        {p.samples > 0 && activeTab === '营销卖点' && (
          <div className="card">
            {strengths.length === 0 ? (
              <div className="sample-note">好评样本不足 3 条的主题不参与卖点排序，暂无可用卖点。</div>
            ) : (
              <HorizontalBarChart
                title="好评占比最高的主题（样本 ≥ 3 条，可作详情页与投放参考）"
                data={strengths.map((t, i) => ({
                  label: t.name,
                  value: t.positive_rate_pct,
                  displayValue: `${fmtPct(t.positive_rate_pct)}（${t.positive_count}/${t.samples}）`,
                  highlight: i === 0,
                }))}
                maxVal={100}
              />
            )}
          </div>
        )}

        {activeTab === '物流矩阵' && (
          <div className="card stack-sm">
            <h3 className="section-title">站点与物流通道</h3>
            <p style={{ margin: 0, fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
              所需数据源尚未接入，本期暂无结论。接入订单、退货或物流工单后，这里按站点和通道显示破损、漏发与时效。
            </p>
            <div>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => onNavigate('/connectors')}>
                去连接数据源
              </button>
            </div>
          </div>
        )}

        {activeTab === '竞品品牌' && (
          <div className="card">
            {competitors.length === 0 ? (
              <div className="sample-note">暂无竞品数据。</div>
            ) : (
              <HorizontalBarChart
                title="本品与竞品平均星级对比"
                data={[p, ...competitors.filter((c) => c.product_id !== p.product_id)]
                  .filter((c) => c.avg_rating !== null)
                  .map((c) => ({
                    label: c.product_id === p.product_id ? `${c.title}（当前）` : c.title,
                    value: c.avg_rating ?? 0,
                    displayValue: `${fmtRating(c.avg_rating)}（${c.samples} 条）`,
                    highlight: c.product_id === p.product_id,
                  }))}
                maxVal={5}
              />
            )}
          </div>
        )}
      </div>
    );
  }

  if (view.state === 'loading') return <StateBox text="正在读取商品数据…" />;
  if (view.state !== 'ready') return <StateBox text="服务暂不可用，商品数据稍后再试。" onRetry={loadView} />;
  const v = view.data;
  const all = [...v.own_products, ...v.competitor_products];

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">商品健康排行与 1+10 竞品对比矩阵</h1>
          <p className="page-subtitle">
            点击商品进入单品深度页；点击矩阵中的数据格查看对应原话。样本少于 {v.matrix.min_samples} 条的格子不出数，并写明原因。
          </p>
        </div>
      </div>

      <section className="stack-sm">
        <div className="section-heading">
          <h2 className="section-title">
            商品健康排行（本品 {v.own_products.length} 款 · 竞品 {v.competitor_products.length} 款）
          </h2>
        </div>
        {all.length === 0 ? (
          <StateBox text="还没有监测商品。请先在引导页添加本品和竞品。" />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>商品</th>
                  <th>健康分</th>
                  <th>平均星级</th>
                  <th>样本</th>
                  <th>估算 NPS</th>
                  <th>首要问题</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {all.map((p) => (
                  <tr key={p.product_id} style={p.is_own ? { background: 'var(--bg-subtle-blue)' } : undefined}>
                    <td>
                      <div style={{ fontWeight: 700 }}>{p.title}</div>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                        {p.is_own ? '本品' : `竞品 ${p.slot_index}`} · {p.sku}
                      </div>
                    </td>
                    <td className="mono" style={{ fontWeight: 700, color: 'var(--chart-blue-1)' }}>
                      {p.health_score ?? '—'}
                    </td>
                    <td className="mono">{fmtRating(p.avg_rating)}</td>
                    <td className="mono">{p.samples}</td>
                    <td className="mono">{fmtNps(p.nps_estimate)}</td>
                    <td>
                      <div className="row" style={{ gap: 6 }}>
                        {p.safety_alerts > 0 && <span className="badge badge-danger">安全</span>}
                        <span style={{ fontSize: 'var(--text-xs)' }}>{p.top_issue ?? '暂无'}</span>
                      </div>
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => onNavigate(`/products/${p.product_id}`)}
                        aria-label={`查看 ${p.title} 详情`}
                      >
                        单品详情 →
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="stack-sm">
        <div className="section-heading">
          <h2 className="section-title">1+10 竞品对比矩阵（{v.matrix.metric}）</h2>
          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
            数值越低越好 · 点击数据格查看原话
          </span>
        </div>
        {v.matrix.dimensions.length === 0 ? (
          <StateBox text="还没有足够的打标数据生成矩阵。" />
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th style={{ minWidth: 165 }}>商品</th>
                  <th>星级 / 样本</th>
                  {v.matrix.dimensions.map((d) => (
                    <th key={d.theme_id} style={{ minWidth: 130 }}>
                      {d.name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {v.matrix.rows.map((row) => (
                  <tr key={row.product_id} style={row.is_own ? { background: 'var(--bg-subtle-blue)' } : undefined}>
                    <td>
                      <div style={{ fontWeight: 700, color: row.is_own ? 'var(--chart-blue-6)' : 'var(--ink-primary)' }}>
                        {row.title}
                      </div>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>{row.is_own ? '本品' : '竞品'}</div>
                    </td>
                    <td className="mono" style={{ whiteSpace: 'nowrap' }}>
                      <strong>{fmtRating(row.avg_rating)}</strong>
                      <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{row.samples} 条</div>
                    </td>
                    {v.matrix.dimensions.map((dim) => {
                      const cell = row.cells[dim.theme_id];
                      if (!cell || cell.empty_reason) {
                        return (
                          <td key={dim.theme_id}>
                            <div className="matrix-cell-empty">{cell?.empty_reason ?? '暂无相关评论'}</div>
                          </td>
                        );
                      }
                      return (
                        <td key={dim.theme_id}>
                          <button
                            type="button"
                            className="matrix-cell-btn"
                            style={
                              cell.tone === 'bad'
                                ? { background: 'var(--status-danger-bg)', color: 'var(--status-danger)' }
                                : cell.tone === 'warn'
                                  ? { background: 'var(--status-warning-bg)', color: 'var(--status-warning)' }
                                  : undefined
                            }
                            onClick={() => setCellModal({ title: `${row.title} · ${dim.name}`, cell })}
                          >
                            <div>{fmtPct(cell.negative_rate_pct ?? 0)}</div>
                            <div style={{ fontSize: 10, opacity: 0.78, marginTop: 2 }}>
                              {cell.negative_count}/{cell.samples} 条 · 看原话
                            </div>
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {cellModal && (
        <div
          className="modal-overlay"
          onClick={() => setCellModal(null)}
          role="dialog"
          aria-modal="true"
          aria-labelledby="cell-modal-title"
        >
          <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-header">
              <div>
                <h3 className="section-title" id="cell-modal-title">
                  {cellModal.title}
                </h3>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                  差评 {cellModal.cell.negative_count}/{cellModal.cell.samples} 条 · 95% 区间{' '}
                  {fmtPct(cellModal.cell.ci_pct?.[0] ?? 0)}–{fmtPct(cellModal.cell.ci_pct?.[1] ?? 0)} · 以下为抽样原话
                </div>
              </div>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setCellModal(null)}>
                关闭
              </button>
            </div>
            <div className="drawer-body stack-sm">
              {(cellModal.cell.quotes ?? []).map((q) => (
                <QuoteCard key={q.voice_id} q={q} />
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
