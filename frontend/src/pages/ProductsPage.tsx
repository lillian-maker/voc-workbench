import React, { useState } from 'react';
import { HorizontalBarChart, TrendLineChart } from '../components/Charts';
import {
  COMPARISON_MATRIX_1_PLUS_10,
  FindingItem,
  MATRIX_DIMENSIONS,
  OriginalQuote,
  OVERVIEW_FINDINGS,
  PRODUCTS_HEALTH,
  SAMPLE_QUOTES,
} from '../data/mockData';

interface Props {
  productId?: string;
  onNavigate: (path: string) => void;
  onSelectFinding: (finding: FindingItem) => void;
}

type ProductTab = '健康改良' | 'NPS' | '主题原话' | '营销卖点' | '物流矩阵' | '竞品品牌';
const PRODUCT_TABS: ProductTab[] = ['健康改良', 'NPS', '主题原话', '营销卖点', '物流矩阵', '竞品品牌'];

export const ProductsPage: React.FC<Props> = ({ productId, onNavigate, onSelectFinding }) => {
  const [activeTab, setActiveTab] = useState<ProductTab>('健康改良');
  const [cellQuoteModal, setCellQuoteModal] = useState<{
    title: string;
    sampleCount: number;
    quotes: OriginalQuote[];
  } | null>(null);

  const selectedProduct = productId
    ? PRODUCTS_HEALTH.find((p) => p.id === productId) ?? PRODUCTS_HEALTH[0]
    : null;

  if (selectedProduct) {
    const relatedFinding =
      OVERVIEW_FINDINGS.find((f) => f.sku === selectedProduct.name) ?? OVERVIEW_FINDINGS[0];

    return (
      <div className="stack-lg">
        <div className="page-header" style={{ marginBottom: 0 }}>
          <div>
            <div className="row" style={{ gap: 8, marginBottom: 6 }}>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('/products')}>
                ← 返回商品列表与 1+10 矩阵
              </button>
              <span className="badge badge-neutral">{selectedProduct.skuCode}</span>
              {selectedProduct.safetyAlerts > 0 && (
                <span className="badge badge-danger">含 {selectedProduct.safetyAlerts} 项安全提醒</span>
              )}
            </div>
            <h1 className="page-title">{selectedProduct.name}</h1>
            <p className="page-subtitle">
              健康分 {selectedProduct.healthScore} · 综合评分 {selectedProduct.rating.toFixed(2)}★ · 样本量 {selectedProduct.reviewCount.toLocaleString()} 条
            </p>
          </div>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => onSelectFinding(relatedFinding)}
          >
            打开核心发现并交接专家
          </button>
        </div>

        {/* 6 Secondary Tabs */}
        <div className="tabs-bar" role="tablist">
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

        {activeTab === '健康改良' && (
          <div className="grid-2">
            <div className="card">
              <TrendLineChart
                title="近 6 月商品健康分趋势"
                labels={['11月', '12月', '1月', '2月', '3月', '4月']}
                values={selectedProduct.trend}
                unit="分"
              />
            </div>
            <div className="card stack-md">
              <h3 className="section-title">重点改良项与五元组核验</h3>
              <div className="card-subtle">
                <div className="row-between" style={{ marginBottom: 4 }}>
                  <strong>首要待改良点</strong>
                  <span className="badge badge-danger">优先排查</span>
                </div>
                <div style={{ fontSize: 'var(--text-sm)', marginBottom: 8 }}>{selectedProduct.topIssue}</div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  占比 3.12%（38 / 1,218 · 95% 稳定区间 2.21%–4.26%）
                </div>
              </div>
              <div className="card-subtle">
                <div className="row-between" style={{ marginBottom: 4 }}>
                  <strong>核心正向护城河</strong>
                  <span className="badge badge-success">持续放大</span>
                </div>
                <div style={{ fontSize: 'var(--text-sm)' }}>{selectedProduct.topStrength}</div>
              </div>
            </div>
          </div>
        )}

        {activeTab === 'NPS' && (
          <div className="stack-md">
            {/* Non-dismissible estimate disclaimer */}
            <div className="disclaimer-banner" role="note" aria-label="NPS 估算免责声明">
              <span className="badge badge-warning">不可关闭说明</span>
              <div>
                <strong>公开评论估算说明：</strong>
                此处展示的净推荐值（NPS）是基于多站点公开评论星级与推荐语义计算得到的<strong>估算值</strong>，并非直接用户抽样问卷结果；用于观察月度趋势与竞品相对位次，不可替代正式客户满意度调研。
              </div>
            </div>

            <div className="grid-3">
              <div className="card">
                <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>估算净推荐值 (NPS)</div>
                <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--chart-blue-1)', marginTop: 4 }}>
                  +{selectedProduct.npsEstimate}
                </div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--status-success)', marginTop: 4 }}>
                  环比上月 +3.2 · 领先品类均值 +12
                </div>
              </div>
              <div className="card">
                <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>估算推荐者占比</div>
                <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--ink-primary)', marginTop: 4 }}>
                  63.2%
                </div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                  1,795 / 2,840 · 95% 区间 61.4%–65.0%
                </div>
              </div>
              <div className="card">
                <div className="muted" style={{ fontSize: 'var(--text-xs)' }}>估算贬损者占比</div>
                <div style={{ fontSize: 'var(--text-2xl)', fontWeight: 800, color: 'var(--status-danger)', marginTop: 4 }}>
                  15.2%
                </div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 4 }}>
                  432 / 2,840 · 主要集中在渗漏与转接环说明
                </div>
              </div>
            </div>
          </div>
        )}

        {activeTab === '主题原话' && (
          <div className="card stack-md">
            <h3 className="section-title">三语种主题原话库（英语 / 德语 / 日语）</h3>
            <div className="stack-sm">
              {[...SAMPLE_QUOTES.sealLeak, ...SAMPLE_QUOTES.batteryTravel].map((q) => (
                <div key={q.id} className="quote-card">
                  <div className="quote-meta">
                    <span>
                      <strong>{q.buyerTag}</strong> · {q.platform} · {q.langLabel}
                    </span>
                    <span>
                      {'★'.repeat(q.rating)}
                      {'☆'.repeat(5 - q.rating)} · {q.date}
                    </span>
                  </div>
                  <p className="quote-original">{q.original}</p>
                  <p className="quote-zh">{q.zh}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {activeTab === '营销卖点' && (
          <div className="card">
            <HorizontalBarChart
              title="高频正向卖点提及占比（可用于详情页与投放参考）"
              data={[
                { label: '单次充电续航 5 次', value: 91, displayValue: '91% (389条)', highlight: true },
                { label: '37°C/45°C 精准控温', value: 88, displayValue: '88% (412条)', highlight: true },
                { label: '琥珀柔光静音夜奶', value: 86, displayValue: '86% (196条)' },
                { label: '婴儿车杯架适配', value: 82, displayValue: '82% (154条)' },
                { label: 'USB-C 充电宝补电', value: 79, displayValue: '79% (138条)' },
              ]}
              maxVal={100}
            />
          </div>
        )}

        {activeTab === '物流矩阵' && (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>站点与物流通道</th>
                  <th>样本量</th>
                  <th>外盒压损提及率</th>
                  <th>配件漏发提及率</th>
                  <th>时效满意率</th>
                  <th>状态</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td><strong>美国站 · 美东 FBA</strong></td>
                  <td className="mono">620</td>
                  <td className="mono">1.45% (9/620)</td>
                  <td className="mono">0.32% (2/620)</td>
                  <td className="mono">94.8%</td>
                  <td><span className="badge badge-success">稳健</span></td>
                </tr>
                <tr>
                  <td><strong>德国站 · DHL 末端</strong></td>
                  <td className="mono">529</td>
                  <td className="mono" style={{ color: 'var(--status-danger)', fontWeight: 700 }}>3.40% (18/529)</td>
                  <td className="mono">0.57% (3/529)</td>
                  <td className="mono">88.1%</td>
                  <td><span className="badge badge-danger">破损反弹</span></td>
                </tr>
                <tr>
                  <td><strong>日本站 · 黑猫宅急便</strong></td>
                  <td className="mono">384</td>
                  <td className="mono">0.78% (3/384)</td>
                  <td className="mono">0.26% (1/384)</td>
                  <td className="mono">97.4%</td>
                  <td><span className="badge badge-success">优秀</span></td>
                </tr>
              </tbody>
            </table>
          </div>
        )}

        {activeTab === '竞品品牌' && (
          <div className="card">
            <HorizontalBarChart
              title="同品类核心竞品「电池续航」正向率对比"
              data={[
                { label: '暖芽 Pro (本品)', value: 91, displayValue: '91%', highlight: true },
                { label: '诺贝安 NorCare', value: 83, displayValue: '83%' },
                { label: '云朵育儿 CloudTot', value: 81, displayValue: '81%' },
                { label: '安润母婴 PureDrop', value: 79, displayValue: '79%' },
                { label: '贝暖家 BabyNest', value: 77, displayValue: '77%' },
                { label: '星护宝 StarCare', value: 64, displayValue: '64%' },
              ]}
              maxVal={100}
            />
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">商品健康排行与 1+10 竞品对比矩阵</h1>
          <p className="page-subtitle">
            点击任意本品行进入 6 维单品深度页；点击 1+10 矩阵任意有效单元格直接查看对应原话，空白格均明示原因。
          </p>
        </div>
      </div>

      {/* Health Leaderboard */}
      <section className="stack-sm">
        <div className="section-heading">
          <h2 className="section-title">本品健康排行榜（暖芽母婴在售 3 款）</h2>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>商品名称</th>
                <th>健康分</th>
                <th>综合评分</th>
                <th>评论样本</th>
                <th>估算 NPS</th>
                <th>首要待改良项</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {PRODUCTS_HEALTH.map((p) => (
                <tr key={p.id}>
                  <td>
                    <div style={{ fontWeight: 700 }}>{p.name}</div>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>{p.skuCode}</div>
                  </td>
                  <td>
                    <span className="mono" style={{ fontWeight: 700, color: 'var(--chart-blue-1)', fontSize: 'var(--text-md)' }}>
                      {p.healthScore}
                    </span>
                  </td>
                  <td className="mono">{p.rating.toFixed(2)}★</td>
                  <td className="mono">{p.reviewCount.toLocaleString()}</td>
                  <td className="mono">+{p.npsEstimate}</td>
                  <td>
                    <div className="row" style={{ gap: 6 }}>
                      {p.safetyAlerts > 0 && <span className="badge badge-danger">安全</span>}
                      <span style={{ fontSize: 'var(--text-xs)' }}>{p.topIssue}</span>
                    </div>
                  </td>
                  <td>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => onNavigate(`/products/${p.id}`)}
                    >
                      单品详情 →
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* 1+10 Comparison Matrix */}
      <section className="stack-sm">
        <div className="section-heading">
          <h2 className="section-title">1+10 便携调奶器竞品对比矩阵</h2>
          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
            点击蓝色数据格展开原始评论 · 虚线格为低样本或未覆盖站点说明
          </span>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th style={{ minWidth: 165 }}>品牌 / 型号</th>
                <th>星级 / 样本</th>
                {MATRIX_DIMENSIONS.map((d) => (
                  <th key={d.key} style={{ minWidth: 138 }}>
                    {d.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {COMPARISON_MATRIX_1_PLUS_10.map((row) => (
                <tr
                  key={row.id}
                  style={row.isSelf ? { background: 'var(--bg-subtle-blue)' } : undefined}
                >
                  <td>
                    <div style={{ fontWeight: 700, color: row.isSelf ? 'var(--chart-blue-6)' : 'var(--ink-primary)' }}>
                      {row.brand}
                    </div>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>{row.product}</div>
                  </td>
                  <td className="mono" style={{ whiteSpace: 'nowrap' }}>
                    <strong>{row.rating.toFixed(2)}★</strong>
                    <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{row.samples} 条</div>
                  </td>
                  {MATRIX_DIMENSIONS.map((dim) => {
                    const cell = row.cells[dim.key];
                    if (cell.emptyReason) {
                      return (
                        <td key={dim.key}>
                          <div className="matrix-cell-empty">{cell.emptyReason}</div>
                        </td>
                      );
                    }
                    return (
                      <td key={dim.key}>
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
                          onClick={() =>
                            setCellQuoteModal({
                              title: `${row.brand} · ${dim.label}（${cell.value}）`,
                              sampleCount: cell.sampleCount ?? 0,
                              quotes: cell.quotes ?? SAMPLE_QUOTES.batteryTravel,
                            })
                          }
                        >
                          <div>{cell.value}</div>
                          <div style={{ fontSize: 10, opacity: 0.78, marginTop: 2 }}>
                            {cell.sampleCount} 条 · 点看原话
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
      </section>

      {/* Cell Quotes Modal */}
      {cellQuoteModal && (
        <div className="modal-overlay" onClick={() => setCellQuoteModal(null)} role="dialog" aria-modal="true">
          <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-header">
              <div>
                <h3 className="section-title">{cellQuoteModal.title}</h3>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                  共 {cellQuoteModal.sampleCount} 条相关评论 · 以下为抽样原话（已匿名脱敏）
                </div>
              </div>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setCellQuoteModal(null)}>
                关闭
              </button>
            </div>
            <div className="drawer-body stack-sm">
              {cellQuoteModal.quotes.map((q) => (
                <div key={q.id} className="quote-card">
                  <div className="quote-meta">
                    <span>
                      <strong>{q.buyerTag}</strong> · {q.platform} · {q.langLabel}
                    </span>
                    <span>{'★'.repeat(q.rating)} · {q.date}</span>
                  </div>
                  <p className="quote-original">{q.original}</p>
                  <p className="quote-zh">{q.zh}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
