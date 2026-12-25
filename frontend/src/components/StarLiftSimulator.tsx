import React, { useEffect, useMemo, useState } from 'react';
import type { MatrixDimension, ProductSummary, ProductsView } from '../api/client';
import { MetricHint } from '../data/metricGlossary';
import { SageBadge, SageCheckbox } from './ui';

export interface StarLiftSimulatorProps {
  ownProduct: ProductSummary;
  allProducts: ProductSummary[];
  dimensions: MatrixDimension[];
  rows: ProductsView['matrix']['rows'];
  onDispatchLever: (dim: MatrixDimension | null, summaryNote: string) => void;
  onOpenCompare: (compId: string) => void;
}

interface SimulatorLever {
  id: string;
  isP0: boolean;
  label: string;
  tag?: string;
  desc: string;
  liftLabel: string;
  starLift: number;
  healthLift: number;
  negCount: number;
  dim: MatrixDimension | null;
}

const CLEAR_P0_ID = '__clear_p0__';

function shortProductName(title: string): string {
  const codeMatch = title.match(/\(([A-Z0-9-]{3,10})\)/);
  if (codeMatch?.[1]) {
    const firstWord = title.trim().split(/\s+/)[0] || '';
    return firstWord ? `${firstWord} ${codeMatch[1]}` : codeMatch[1];
  }
  const words = title.trim().split(/\s+/);
  if (words.length <= 3) return title.trim();
  return words.slice(0, 3).join(' ').replace(/[,;:\-–]+$/, '');
}

export const StarLiftSimulator: React.FC<StarLiftSimulatorProps> = ({
  ownProduct,
  allProducts,
  dimensions,
  rows,
  onDispatchLever,
  onOpenCompare,
}) => {
  const baseRating = ownProduct.avg_rating ?? 4.21;
  const ratedSamples = Math.max(
    100,
    ownProduct.rated_samples ?? ownProduct.public_review_countable_samples ?? 858
  );
  const ownPublicTotal =
    ownProduct.public_review_countable_samples ??
    ownProduct.countable_samples ??
    ownProduct.samples ??
    858;
  const baseHealth = ownProduct.health_score ?? 57.8;
  const hasSafetyAlerts = ownProduct.safety_alerts > 0;

  const ownRow = useMemo(
    () => rows.find((r) => r.product_id === ownProduct.product_id),
    [rows, ownProduct.product_id]
  );

  const primarySafetyDim = useMemo(
    () =>
      dimensions.find(
        (d) =>
          d.is_safety &&
          (ownRow?.cells?.[d.theme_id]?.public_neg_count ??
            ownRow?.cells?.[d.theme_id]?.negative_count ??
            d.own_public_neg_count ??
            d.own_neg_count ??
            0) > 0
      ) ??
      dimensions.find((d) => d.is_safety) ??
      null,
    [dimensions, ownRow]
  );

  const levers = useMemo<SimulatorLever[]>(() => {
    const items: SimulatorLever[] = [];
    if (hasSafetyAlerts) {
      items.push({
        id: CLEAR_P0_ID,
        isP0: true,
        label: `清零 ${ownProduct.safety_alerts} 项 P0 安全红线`,
        tag: '解除 69 分封顶',
        desc: '恢复 12% 安全扣分并解除 ≤69 健康分天花板',
        liftLabel: '+0.04★ · 解除封顶',
        starLift: 0.04,
        healthLift: 7.5,
        negCount: ownProduct.safety_voice_count ?? ownProduct.safety_alerts,
        dim: primarySafetyDim,
      });
    }

    const denomPublic = Math.max(1, ownProduct.public_review_countable_samples || 858);
    const nonSafetyCandidates = dimensions
      .filter((d) => !d.is_safety)
      .map((dim) => {
        const cell = ownRow?.cells?.[dim.theme_id];
        const negCount =
          cell?.public_neg_count ??
          cell?.negative_count ??
          dim.own_public_neg_count ??
          dim.own_neg_count ??
          0;
        const negRate =
          cell?.public_neg_rate_pct ??
          cell?.overall_neg_rate_pct ??
          dim.own_public_neg_rate_pct ??
          dim.own_neg_rate_pct ??
          (negCount / denomPublic) * 100;
        return { dim, negCount, negRate };
      })
      .filter((item) => item.negCount > 0)
      .sort((a, b) => b.negCount - a.negCount || b.negRate - a.negRate)
      .slice(0, 4);

    nonSafetyCandidates.forEach(({ dim, negCount, negRate }, idx) => {
      const starLift = (negCount * 0.6 * 3.0) / ratedSamples;
      const healthLift = Math.min(18, (negCount / denomPublic) * 100 * 0.65);
      const estResolved = Math.max(1, Math.round(negCount * 0.6));
      items.push({
        id: dim.theme_id,
        isP0: false,
        label: `${dim.name}（${negCount} 条）`,
        tag: idx === 0 ? '头号短板' : idx === 1 ? '第二短板' : '高频短板',
        desc: `公开负面占比 ${negRate.toFixed(1)}% · 保守压降 60%（约化解 ${estResolved} 条负评）`,
        liftLabel: `+${starLift.toFixed(2)}★ / +${healthLift.toFixed(1)} 分`,
        starLift,
        healthLift,
        negCount,
        dim,
      });
    });

    return items;
  }, [
    hasSafetyAlerts,
    ownProduct.safety_alerts,
    ownProduct.safety_voice_count,
    ownProduct.public_review_countable_samples,
    primarySafetyDim,
    dimensions,
    ownRow,
    ratedSamples,
  ]);

  const defaultCheckedIds = useMemo(() => {
    const ids: string[] = [];
    if (hasSafetyAlerts) ids.push(CLEAR_P0_ID);
    const firstDimLever = levers.find((l) => !l.isP0);
    if (firstDimLever) ids.push(firstDimLever.id);
    return ids;
  }, [hasSafetyAlerts, levers]);

  const defaultKey = `${ownProduct.product_id}:${defaultCheckedIds.join(',')}`;
  const [checkedIds, setCheckedIds] = useState<Set<string>>(() => new Set(defaultCheckedIds));

  useEffect(() => {
    setCheckedIds(new Set(defaultCheckedIds));
  }, [defaultKey]);

  const toggleLever = (id: string) => {
    setCheckedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleSelectAll = () => {
    setCheckedIds(new Set(levers.map((l) => l.id)));
  };

  const handleReset = () => {
    setCheckedIds(new Set());
  };

  const checkedLevers = useMemo(
    () => levers.filter((l) => checkedIds.has(l.id)),
    [levers, checkedIds]
  );

  const p0Cleared = hasSafetyAlerts && checkedIds.has(CLEAR_P0_ID);
  const nonP0Checked = checkedLevers.filter((l) => !l.isP0);
  const rawNonP0StarLift = nonP0Checked.reduce((sum, l) => sum + l.starLift, 0);
  const cappedNonP0Rating = Math.min(4.9, baseRating + rawNonP0StarLift);
  const projectedRating = Math.min(
    4.92,
    Number((cappedNonP0Rating + (p0Cleared ? 0.04 : 0)).toFixed(2))
  );

  const nonP0HealthLift = nonP0Checked.reduce((sum, l) => sum + l.healthLift, 0);
  const uncappedBase = Math.max(baseHealth, 66.5) + 7.5;
  const projectedHealth = !hasSafetyAlerts
    ? Math.min(96.0, Number((baseHealth + nonP0HealthLift).toFixed(1)))
    : p0Cleared
      ? Math.min(96.0, Number((uncappedBase + nonP0HealthLift).toFixed(1)))
      : Math.min(69.0, Number((baseHealth + nonP0HealthLift).toFixed(1)));

  const starDelta = Number((projectedRating - baseRating).toFixed(2));
  const healthDelta = Number((projectedHealth - baseHealth).toFixed(1));

  const canonicalRankMap = useMemo(() => {
    const sorted = [...allProducts].sort((a, b) => {
      const hs = (b.health_score ?? -999) - (a.health_score ?? -999);
      if (hs !== 0) return hs;
      const rt = (b.avg_rating ?? -999) - (a.avg_rating ?? -999);
      if (rt !== 0) return rt;
      return a.title.localeCompare(b.title);
    });
    const map = new Map<string, number>();
    sorted.forEach((item, idx) => map.set(item.product_id, idx + 1));
    return map;
  }, [allProducts]);

  const competitors = useMemo(
    () => allProducts.filter((p) => p.product_id !== ownProduct.product_id),
    [allProducts, ownProduct.product_id]
  );

  const totalProducts = Math.max(1, allProducts.length);
  const currentRank =
    ownProduct.health_rank ??
    canonicalRankMap.get(ownProduct.product_id) ??
    1 + competitors.filter((c) => (c.health_score ?? -999) > baseHealth).length;

  const projectedRank =
    1 + competitors.filter((c) => (c.health_score ?? -999) > projectedHealth).length;
  const rankGain = Math.max(0, currentRank - projectedRank);

  const overtakenCompetitors = useMemo(() => {
    if (checkedLevers.length === 0 || projectedHealth <= baseHealth) return [];
    return competitors
      .map((c) => ({
        product: c,
        rank: c.health_rank ?? canonicalRankMap.get(c.product_id) ?? 99,
      }))
      .filter(
        ({ product, rank }) =>
          product.health_score !== null &&
          rank < currentRank &&
          product.health_score < projectedHealth
      )
      .sort((a, b) => a.rank - b.rank);
  }, [checkedLevers.length, projectedHealth, baseHealth, competitors, canonicalRankMap, currentRank]);

  const scaleMin = Math.min(3.8, Number((Math.floor(baseRating * 10) / 10 - 0.1).toFixed(1)));
  const scaleMax = 4.8;
  const toBarPct = (val: number) =>
    Math.max(0, Math.min(100, ((val - scaleMin) / Math.max(0.2, scaleMax - scaleMin)) * 100));

  const crossed45 = baseRating < 4.5 && projectedRating >= 4.5;
  const crossed43 = !crossed45 && baseRating < 4.3 && projectedRating >= 4.3;

  const handleDispatch = () => {
    const primaryLever = checkedLevers[0] ?? null;
    const targetDim = primaryLever?.dim ?? nonP0Checked[0]?.dim ?? primarySafetyDim;
    const leverSummary = checkedLevers.map((l) => l.label.replace(/（\d+ 条）$/, '')).join(' + ');
    const note =
      checkedLevers.length > 0
        ? `提星模拟组合（${leverSummary}）：预期星级 ${baseRating.toFixed(2)}★ → ${projectedRating.toFixed(2)}★，健康分 ${baseHealth.toFixed(1)} → ${projectedHealth.toFixed(1)}，排名 #${currentRank}/${totalProducts} → #${projectedRank}/${totalProducts}。`
        : '请先勾选至少一项改善杠杆后再派发专家。';
    onDispatchLever(targetDim, note);
  };

  return (
    <div className="os-sim-shell" data-testid="star-lift-simulator">
      <div className="os-sim-head">
        <div className="row" style={{ gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
          <h3 className="section-title" style={{ margin: 0 }}>
            提星与类目反超模拟器
          </h3>
          <MetricHint id="star_lift_simulator" />
          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
            勾选真实高频短板，实时推演星级门槛突破与竞品位次反超
          </span>
        </div>
        <div className="row" style={{ gap: 6, alignItems: 'center' }}>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            data-testid="sim-select-all-btn"
            onClick={handleSelectAll}
          >
            一键全选
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            data-testid="sim-reset-btn"
            onClick={handleReset}
          >
            重置
          </button>
        </div>
      </div>

      <div className="os-sim-grid">
        <div className="os-sim-levers" data-testid="sim-levers-list">
          {levers.length === 0 ? (
            <div className="os-compare-empty">当前筛选条件下暂无可模拟的负面短板维度。</div>
          ) : (
            levers.map((lever) => {
              const isChecked = checkedIds.has(lever.id);
              return (
                <div
                  key={lever.id}
                  className={`os-sim-lever-row ${isChecked ? 'is-checked' : ''}`}
                  data-testid={`sim-lever-${lever.id}`}
                  onClick={(e) => {
                    if ((e.target as HTMLElement).closest('label.sage-checkbox')) return;
                    toggleLever(lever.id);
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'flex-start', flex: 1, minWidth: 0 }}>
                    <SageCheckbox
                      checked={isChecked}
                      onChange={() => toggleLever(lever.id)}
                      ariaLabel={lever.label}
                      label={
                        <div className="os-sim-lever-main">
                          <div className="row" style={{ gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
                            <span className="os-sim-lever-title">{lever.label}</span>
                            {lever.tag && (
                              <SageBadge variant={lever.isP0 ? 'risk' : 'neutral'}>{lever.tag}</SageBadge>
                            )}
                          </div>
                          <span className="os-sim-lever-desc">{lever.desc}</span>
                        </div>
                      }
                    />
                  </div>
                  <span className="os-sim-lever-lift">{lever.liftLabel}</span>
                </div>
              );
            })
          )}
        </div>

        <div className="os-sim-outcome-card" data-testid="sim-outcome-card">
          <div className="os-sim-kpi-row">
            <div className="os-sim-kpi-tile" data-testid="sim-projected-rating">
              <span className="os-sim-kpi-lbl">预期星级</span>
              <span className="os-sim-kpi-val is-steel">{projectedRating.toFixed(2)}★</span>
              <span className="os-sim-kpi-sub">
                {baseRating.toFixed(2)}★ → {projectedRating.toFixed(2)}★
                {starDelta > 0 ? ` (+${starDelta.toFixed(2)}★)` : ''}
              </span>
              {crossed45 && <SageBadge variant="verified">突破 4.5★ 流量线</SageBadge>}
              {crossed43 && <SageBadge variant="verified">突破 4.3★ 流量线</SageBadge>}
            </div>

            <div className="os-sim-kpi-tile" data-testid="sim-projected-health">
              <span className="os-sim-kpi-lbl">预期健康分</span>
              <span className="os-sim-kpi-val is-steel">{projectedHealth.toFixed(1)}</span>
              <span className="os-sim-kpi-sub">
                {baseHealth.toFixed(1)} → {projectedHealth.toFixed(1)}
                {healthDelta > 0 ? ` (+${healthDelta.toFixed(1)})` : ''}
              </span>
              {p0Cleared ? (
                <SageBadge variant="verified">解除 69 分封顶</SageBadge>
              ) : hasSafetyAlerts ? (
                <SageBadge variant="risk">受 P0 封顶 ≤69</SageBadge>
              ) : null}
            </div>

            <div className="os-sim-kpi-tile" data-testid="sim-projected-rank">
              <span className="os-sim-kpi-lbl">预期类目排名</span>
              <span className="os-sim-kpi-val is-steel">
                #{projectedRank}/{totalProducts}
              </span>
              <span className="os-sim-kpi-sub">
                #{currentRank}/{totalProducts} → #{projectedRank}/{totalProducts}
                {rankGain > 0 ? ` (升 ${rankGain} 名)` : ''}
              </span>
            </div>
          </div>

          <div className="os-sim-threshold-wrap" data-testid="sim-threshold-bar">
            <div className="row-between" style={{ fontSize: 12, color: '#4D5966' }}>
              <span style={{ fontWeight: 500, color: '#17202B' }}>冲星进度标尺</span>
              <span className="mono">
                当前 {baseRating.toFixed(2)}★ → 预期 {projectedRating.toFixed(2)}★
              </span>
            </div>
            <div
              className="os-sim-threshold-bar"
              role="img"
              aria-label={`当前星级 ${baseRating.toFixed(2)} 星，模拟后预期 ${projectedRating.toFixed(2)} 星`}
            >
              <span
                className="os-sim-threshold-proj"
                style={{ width: `${toBarPct(projectedRating).toFixed(1)}%` }}
              />
              <span
                className="os-sim-threshold-base"
                style={{ width: `${toBarPct(baseRating).toFixed(1)}%` }}
              />
              <span
                aria-hidden="true"
                title="4.3★ 流量门槛"
                style={{
                  position: 'absolute',
                  left: `${toBarPct(4.3).toFixed(1)}%`,
                  top: -3,
                  bottom: -3,
                  width: 2,
                  background: '#2B4C78',
                  borderRadius: 2,
                }}
              />
              <span
                aria-hidden="true"
                title="4.5★ 标杆门槛"
                style={{
                  position: 'absolute',
                  left: `${toBarPct(4.5).toFixed(1)}%`,
                  top: -3,
                  bottom: -3,
                  width: 2,
                  background: '#32598A',
                  borderRadius: 2,
                }}
              />
            </div>
            <div
              className="row-between mono"
              style={{ fontSize: 12, color: '#64748B', gap: 6, flexWrap: 'wrap' }}
            >
              <span>{scaleMin.toFixed(1)}★</span>
              <span style={{ color: projectedRating >= 4.3 ? '#2B4C78' : '#64748B', fontWeight: 500 }}>
                4.3★ 流量线
              </span>
              <span style={{ color: projectedRating >= 4.5 ? '#2B4C78' : '#64748B', fontWeight: 500 }}>
                4.5★ 标杆线
              </span>
              <span>{scaleMax.toFixed(1)}★</span>
            </div>
          </div>

          <div className="stack-xs" data-testid="sim-overtakes-wrap">
            <span style={{ fontSize: 12, fontWeight: 500, color: '#4D5966' }}>
              预计反超竞品（{overtakenCompetitors.length} 款 · 点击直达 1v1 对比）
            </span>
            {overtakenCompetitors.length > 0 ? (
              <div className="os-sim-overtake-chips" data-testid="sim-overtakes-list">
                {overtakenCompetitors.map(({ product, rank }) => (
                  <button
                    key={product.product_id}
                    type="button"
                    className="os-sim-overtake-chip"
                    data-testid={`sim-overtake-${product.product_id}`}
                    onClick={() => onOpenCompare(product.product_id)}
                  >
                    反超 #{rank} {shortProductName(product.title)}
                  </button>
                ))}
              </div>
            ) : (
              <span style={{ fontSize: 12, color: '#64748B' }}>
                {checkedLevers.length === 0
                  ? '勾选左侧改善项，即可实时测算可反超的竞品位次。'
                  : '当前组合暂未反超更高排位竞品，可继续勾选高权重短板或清零 P0 解除 69 分封顶。'}
              </span>
            )}
          </div>

          <div className="os-sim-footer">
            <button
              type="button"
              className="btn btn-primary"
              data-testid="sim-dispatch-btn"
              disabled={checkedLevers.length === 0}
              onClick={handleDispatch}
            >
              按当前组合派发专家改善 →
            </button>
            <p className="os-sim-disclaimer">
              基于本品 {ownPublicTotal.toLocaleString()} 条公开已打标样本静态推演，实际效果以落地后新增评论为准
            </p>
          </div>
        </div>
      </div>
    </div>
  );
};
