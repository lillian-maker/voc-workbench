import React, { useEffect, useMemo, useState } from 'react';
import type { MatrixCell, MatrixDimension, ProductQuote, ProductSummary, ProductsView } from '../api/client';
import { localizeDomainCn } from '../config/workbenchConfig';
import { fmtNps } from '../data/format';
import { MetricHint } from '../data/metricGlossary';
import { Dialog } from './Dialog';
import { ProductBadgeAvatar } from './ProductBadgeAvatar';
import { SageBadge, SageIconButton, SageSegmentedControl, SageSelect } from './ui';

export interface ProductComparePanelProps {
  ownProduct: ProductSummary;
  competitor: ProductSummary;
  allCompetitors: ProductSummary[];
  rankMap: Map<string, number>;
  dimensions: MatrixDimension[];
  rows: ProductsView['matrix']['rows'];
  onChangeCompetitor: (productId: string) => void;
  onOpenCompetitorDetail: (productId: string) => void;
  onOpenDimensionAction: (dim: MatrixDimension, preferOpp: boolean) => void;
  embedded?: boolean;
  onClose?: () => void;
}

export type ProductCompareDrawerProps = Omit<ProductComparePanelProps, 'embedded'> & {
  onClose: () => void;
};

type CompareMode = 'lag' | 'lead';

function shortProductName(title: string): string {
  const codeMatch = title.match(/\(([A-Z0-9-]{3,10})\)/);
  if (codeMatch?.[1]) {
    const firstWord = title.trim().split(/\s+/)[0] || '';
    return firstWord ? `${firstWord} ${codeMatch[1]}` : codeMatch[1];
  }
  const words = title.trim().split(/\s+/);
  if (words.length <= 3) return title.trim();
  return `${words.slice(0, 3).join(' ')}`.replace(/[,;:\-–]+$/, '');
}

function fmtHealth(v: number | null | undefined): string {
  return v !== null && v !== undefined && Number.isFinite(v) ? v.toFixed(1) : '—';
}

function fmtRating(v: number | null | undefined): string {
  return v !== null && v !== undefined && Number.isFinite(v) ? `${v.toFixed(2)}★` : '—';
}

function fmtSigned(diff: number, suffix = ''): string {
  const rounded = Number(diff.toFixed(1));
  if (Object.is(rounded, -0) || rounded === 0) return `0.0${suffix}`;
  return `${rounded > 0 ? '+' : ''}${rounded.toFixed(1)}${suffix}`;
}

function pickQuote(cell: MatrixCell | undefined, preferSent: 'negative' | 'positive'): ProductQuote | null {
  const quotes = cell?.quotes ?? [];
  if (quotes.length === 0) return null;
  const matched = quotes.find((q) => (q.sentiment || '').toLowerCase() === preferSent);
  return matched ?? quotes[0];
}

function formatQuoteMeta(q: ProductQuote): string {
  const channel = localizeDomainCn(q.source_domain) || q.platform || '公开评论';
  const star = q.rating !== null && q.rating !== undefined ? `${q.rating}★` : '无星级';
  const date = (q.occurred_at || '').slice(0, 10);
  return [channel, star, date].filter(Boolean).join(' · ');
}

interface ComparedDimension {
  dim: MatrixDimension;
  ownRate: number;
  compRate: number;
  ownCount: number;
  compCount: number;
  diff: number;
  ownCell?: MatrixCell;
  compCell?: MatrixCell;
}

export const ProductComparePanel: React.FC<ProductComparePanelProps> = ({
  ownProduct,
  competitor,
  allCompetitors,
  rankMap,
  dimensions,
  rows,
  onChangeCompetitor,
  onOpenCompetitorDetail,
  onOpenDimensionAction,
  embedded = false,
  onClose,
}) => {
  const [mode, setMode] = useState<CompareMode>('lag');
  const [selectedThemeId, setSelectedThemeId] = useState<string>('');

  const ownRow = useMemo(
    () => rows.find((r) => r.product_id === ownProduct.product_id),
    [rows, ownProduct.product_id]
  );
  const compRow = useMemo(
    () => rows.find((r) => r.product_id === competitor.product_id),
    [rows, competitor.product_id]
  );

  const compRank = competitor.health_rank ?? rankMap.get(competitor.product_id) ?? null;
  const ownRank = ownProduct.health_rank ?? rankMap.get(ownProduct.product_id) ?? null;

  const lagList = useMemo<ComparedDimension[]>(() => {
    const items: ComparedDimension[] = [];
    for (const dim of dimensions) {
      const oc = ownRow?.cells[dim.theme_id];
      const cc = compRow?.cells[dim.theme_id];
      const ownRate = Number((oc?.overall_neg_rate_pct ?? 0).toFixed(1));
      const compRate = Number((cc?.overall_neg_rate_pct ?? 0).toFixed(1));
      if (ownRate === 0 && compRate === 0) continue;
      items.push({
        dim,
        ownRate,
        compRate,
        ownCount: oc?.negative_count ?? 0,
        compCount: cc?.negative_count ?? 0,
        diff: Number((ownRate - compRate).toFixed(1)),
        ownCell: oc,
        compCell: cc,
      });
    }
    return items
      .sort((a, b) => b.diff - a.diff || (a.dim.is_safety === b.dim.is_safety ? 0 : a.dim.is_safety ? -1 : 1))
      .slice(0, 6);
  }, [dimensions, ownRow, compRow]);

  const leadList = useMemo<ComparedDimension[]>(() => {
    const items: ComparedDimension[] = [];
    for (const dim of dimensions) {
      const oc = ownRow?.cells[dim.theme_id];
      const cc = compRow?.cells[dim.theme_id];
      const ownRate = Number((oc?.overall_pos_rate_pct ?? 0).toFixed(1));
      const compRate = Number((cc?.overall_pos_rate_pct ?? 0).toFixed(1));
      if (ownRate === 0 && compRate === 0) continue;
      items.push({
        dim,
        ownRate,
        compRate,
        ownCount: oc?.positive_count ?? 0,
        compCount: cc?.positive_count ?? 0,
        diff: Number((ownRate - compRate).toFixed(1)),
        ownCell: oc,
        compCell: cc,
      });
    }
    return items.sort((a, b) => b.diff - a.diff || b.ownRate - a.ownRate).slice(0, 6);
  }, [dimensions, ownRow, compRow]);

  const activeList = mode === 'lag' ? lagList : leadList;

  useEffect(() => {
    setSelectedThemeId(activeList[0]?.dim.theme_id ?? '');
  }, [mode, competitor.product_id, activeList]);

  const selectedItem = activeList.find((x) => x.dim.theme_id === selectedThemeId) ?? activeList[0] ?? null;
  const maxBarRate = useMemo(() => {
    let maxVal = 4;
    for (const item of activeList) {
      if (item.ownRate > maxVal) maxVal = item.ownRate;
      if (item.compRate > maxVal) maxVal = item.compRate;
    }
    return maxVal;
  }, [activeList]);

  const ownShort = shortProductName(ownProduct.title);
  const compShort = shortProductName(competitor.title);

  const healthDiff =
    ownProduct.health_score !== null && competitor.health_score !== null
      ? ownProduct.health_score - competitor.health_score
      : null;
  const ratingDiff =
    ownProduct.avg_rating !== null && competitor.avg_rating !== null
      ? ownProduct.avg_rating - competitor.avg_rating
      : null;
  const npsDiff =
    ownProduct.nps_estimate !== null && competitor.nps_estimate !== null
      ? ownProduct.nps_estimate - competitor.nps_estimate
      : null;

  const summarySentence = useMemo(() => {
    const parts: string[] = [];
    if (healthDiff !== null) {
      const verb = healthDiff > 0 ? '领先' : healthDiff < 0 ? '落后' : '持平';
      parts.push(
        healthDiff === 0
          ? '本品综合健康分与该竞品持平'
          : `本品综合健康分${verb} ${Math.abs(healthDiff).toFixed(1)} 分`
      );
    }
    const topLags = lagList.filter((x) => x.diff > 0).slice(0, 2);
    if (topLags.length > 0) {
      parts.push(`主要拉分项为「${topLags.map((x) => x.dim.name.replace(/与.*$/, '')).join(' / ')}」`);
    }
    const topLead = leadList.find((x) => x.diff > 0);
    if (topLead) {
      parts.push(`最强可反击卖点为「${topLead.dim.positive_label || topLead.dim.name}」（+${topLead.diff.toFixed(1)}pp）`);
    }
    return parts.length > 0 ? `${parts.join('；')}。` : '当前筛选范围内两款商品暂无足够同口径对标维度。';
  }, [healthDiff, lagList, leadList]);

  const competitorOptions = useMemo(
    () =>
      allCompetitors
        .slice()
        .sort(
          (a, b) =>
            (a.health_rank ?? rankMap.get(a.product_id) ?? 99) -
            (b.health_rank ?? rankMap.get(b.product_id) ?? 99)
        )
        .map((c) => {
          const r = c.health_rank ?? rankMap.get(c.product_id);
          return {
            value: c.product_id,
            label: `${r ? `#${r} ` : ''}${shortProductName(c.title)}`,
            subtitle: `健康分 ${fmtHealth(c.health_score)} · 星级 ${fmtRating(c.avg_rating)}`,
          };
        }),
    [allCompetitors, rankMap]
  );

  const preferSent: 'negative' | 'positive' = mode === 'lag' ? 'negative' : 'positive';
  const ownQuote = pickQuote(selectedItem?.ownCell, preferSent);
  const compQuote = pickQuote(selectedItem?.compCell, preferSent);
  const selectedDimLabel = selectedItem
    ? mode === 'lag'
      ? selectedItem.dim.name
      : selectedItem.dim.positive_label || selectedItem.dim.name
    : '';
  const selectedShortLabel = selectedDimLabel.length > 10 ? `${selectedDimLabel.slice(0, 10)}…` : selectedDimLabel;

  const kpiSection = (
    <section aria-label="核心指标并排对比" className="os-compare-section">
      <div className="os-compare-kpi-grid" data-testid="compare-kpi-grid">
        <div className="os-compare-kpi-cell">
          <span className="os-compare-kpi-lbl">
            综合健康分 <MetricHint id="health_score" />
          </span>
          <div className="os-compare-kpi-pair">
            <span className="os-compare-kpi-own">{fmtHealth(ownProduct.health_score)}</span>
            <span className="os-compare-kpi-sep">/</span>
            <span className="os-compare-kpi-comp">{fmtHealth(competitor.health_score)}</span>
          </div>
          {healthDiff !== null && (
            <span className={`os-compare-delta ${healthDiff < 0 ? 'is-risk' : 'is-lead'}`}>
              {fmtSigned(healthDiff, ' 分')}
            </span>
          )}
        </div>

        <div className="os-compare-kpi-cell">
          <span className="os-compare-kpi-lbl">
            平均星级 <MetricHint id="avg_rating" />
          </span>
          <div className="os-compare-kpi-pair">
            <span className="os-compare-kpi-own">{fmtRating(ownProduct.avg_rating)}</span>
            <span className="os-compare-kpi-sep">/</span>
            <span className="os-compare-kpi-comp">{fmtRating(competitor.avg_rating)}</span>
          </div>
          {ratingDiff !== null && (
            <span className={`os-compare-delta ${ratingDiff < 0 ? 'is-risk' : 'is-lead'}`}>
              {fmtSigned(ratingDiff, '★')}
            </span>
          )}
        </div>

        <div className="os-compare-kpi-cell">
          <span className="os-compare-kpi-lbl">
            估算 NPS <MetricHint id="nps_estimate" />
          </span>
          <div className="os-compare-kpi-pair">
            <span className="os-compare-kpi-own">{fmtNps(ownProduct.nps_estimate)}</span>
            <span className="os-compare-kpi-sep">/</span>
            <span className="os-compare-kpi-comp">{fmtNps(competitor.nps_estimate)}</span>
          </div>
          {npsDiff !== null && (
            <span className={`os-compare-delta ${npsDiff < 0 ? 'is-risk' : 'is-lead'}`}>
              {fmtSigned(npsDiff, '')}
            </span>
          )}
        </div>

        <div className="os-compare-kpi-cell">
          <span className="os-compare-kpi-lbl">P0 安全预警</span>
          <div className="os-compare-kpi-pair">
            <span className={`os-compare-kpi-own ${ownProduct.safety_alerts > 0 ? 'is-risk-text' : ''}`}>
              {ownProduct.safety_alerts} 项
            </span>
            <span className="os-compare-kpi-sep">/</span>
            <span className="os-compare-kpi-comp">{competitor.safety_alerts} 项</span>
          </div>
          <span className="os-compare-sub">
            排名 {ownRank ? `#${ownRank}` : '—'} vs {compRank ? `#${compRank}` : '—'}
          </span>
        </div>
      </div>
      <p className="os-compare-summary" data-testid="compare-summary-text">
        {summarySentence}
      </p>
    </section>
  );

  const dimsSection = (
    <section aria-label="核心维度差值拆解" className="os-compare-section">
      <div className="os-compare-sec-head">
        <SageSegmentedControl
          ariaLabel="对比维度视图"
          dataTestId="compare-mode-segmented"
          value={mode}
          options={[
            { value: 'lag', label: '拉分短板（负面差值）' },
            { value: 'lead', label: '领先卖点（好评差值）' },
          ]}
          onChange={(next) => setMode(next as CompareMode)}
        />
        <div className="os-compare-bar-legend">
          <span><i className={`os-compare-legend-dot ${mode === 'lag' ? 'is-own-lag' : 'is-own-lead'}`} />本品</span>
          <span><i className="os-compare-legend-dot is-comp" />竞品</span>
          <MetricHint id="matrix_caliber" align="right" />
        </div>
      </div>

      {activeList.length === 0 ? (
        <div className="os-compare-empty">当前模式下暂无可对比的非零维度样本。</div>
      ) : (
        <div className="os-compare-dim-list" data-testid="compare-dim-list">
          {activeList.map((item) => {
            const isSelected = selectedItem?.dim.theme_id === item.dim.theme_id;
            const displayLabel =
              mode === 'lag' ? item.dim.name : item.dim.positive_label || item.dim.name;
            const isNegativeDiff = mode === 'lag' ? item.diff > 0 : item.diff < 0;
            const ownPctW = `${Math.max(item.ownRate > 0 ? 3 : 0, (item.ownRate / maxBarRate) * 100)}%`;
            const compPctW = `${Math.max(item.compRate > 0 ? 3 : 0, (item.compRate / maxBarRate) * 100)}%`;
            return (
              <button
                key={item.dim.theme_id}
                type="button"
                className={`os-compare-dim-row ${isSelected ? 'is-selected' : ''}`}
                data-testid={`compare-dim-${item.dim.theme_id}`}
                aria-pressed={isSelected}
                onClick={() => setSelectedThemeId(item.dim.theme_id)}
              >
                <div className="os-compare-dim-title">
                  <span>{displayLabel}</span>
                  {item.dim.is_safety && <SageBadge variant="risk">P0</SageBadge>}
                </div>
                <div className="os-compare-bars">
                  <div className="os-compare-bar-line">
                    <span className="os-compare-bar-track">
                      <span
                        className={`os-compare-bar-fill ${mode === 'lag' && item.dim.is_safety ? 'is-safety' : 'is-own'}`}
                        style={{ width: ownPctW }}
                      />
                    </span>
                    <span className="os-compare-bar-val">
                      {item.ownRate.toFixed(1)}% ({item.ownCount})
                    </span>
                  </div>
                  <div className="os-compare-bar-line">
                    <span className="os-compare-bar-track">
                      <span className="os-compare-bar-fill is-comp" style={{ width: compPctW }} />
                    </span>
                    <span className="os-compare-bar-val is-muted">
                      {item.compRate.toFixed(1)}% ({item.compCount})
                    </span>
                  </div>
                </div>
                <span className={`os-compare-delta os-compare-dim-delta ${isNegativeDiff ? 'is-risk' : 'is-lead'}`}>
                  {fmtSigned(item.diff, 'pp')}
                </span>
              </button>
            );
          })}
        </div>
      )}
    </section>
  );

  const quotesSection = selectedItem ? (
    <section aria-label="代表原话并排对照" className="os-compare-section os-compare-quotes-sec">
      <div className="os-compare-sec-head">
        <span className="os-compare-sec-title">
          「{selectedDimLabel}」代表原话对照
        </span>
        <span className="os-compare-sec-hint">
          公开评论去重已打标 <MetricHint id="public_labeled_samples" align="right" />
        </span>
      </div>
      <div className={`os-compare-quotes-grid ${embedded ? 'is-stacked' : ''}`} data-testid="compare-quotes-grid">
        <div className="os-compare-quote-card">
          <div className="os-compare-quote-head">
            <SageBadge variant="verified">本品 · {ownShort}</SageBadge>
            <span className="os-compare-quote-meta">
              {ownQuote ? formatQuoteMeta(ownQuote) : '暂无样本'}
            </span>
          </div>
          <p className="os-compare-quote-text">
            {ownQuote ? (ownQuote.zh || ownQuote.original) : '该维度暂无对应原话样本'}
          </p>
        </div>
        <div className="os-compare-quote-card">
          <div className="os-compare-quote-head">
            <SageBadge variant="neutral">竞品 · {compShort}</SageBadge>
            <span className="os-compare-quote-meta">
              {compQuote ? formatQuoteMeta(compQuote) : '暂无样本'}
            </span>
          </div>
          <p className="os-compare-quote-text">
            {compQuote ? (compQuote.zh || compQuote.original) : '该维度暂无对应原话样本'}
          </p>
        </div>
      </div>
    </section>
  ) : null;

  if (embedded) {
    const ownScoreVal = Math.max(0, ownProduct.health_score ?? 0);
    const compScoreVal = Math.max(0, competitor.health_score ?? 0);
    const tugTotal = ownScoreVal + compScoreVal > 0 ? ownScoreVal + compScoreVal : 1;
    const ownTugPct = (ownScoreVal / tugTotal) * 100;
    const compTugPct = 100 - ownTugPct;

    return (
      <div className="os-compare-embedded" data-testid="products-compare-panel">
        <div className="os-compare-vs-hero" data-testid="compare-vs-hero">
          <div className="os-compare-side is-own">
            <ProductBadgeAvatar title={ownProduct.title} isOwn rank={ownRank} size="md" />
            <div className="os-compare-side-meta">
              <div className="os-compare-side-name">
                <span>{ownShort}</span>
                <SageBadge variant="verified">本品</SageBadge>
              </div>
              <div className="os-compare-side-sub">
                排名 {ownRank ? `#${ownRank}` : '—'} · {fmtRating(ownProduct.avg_rating)} · 健康分{' '}
                {fmtHealth(ownProduct.health_score)}
              </div>
            </div>
          </div>

          <div className="os-compare-vs-center">
            <span className="os-compare-vs-badge">VS</span>
            <div
              className="os-compare-score-tug"
              aria-label={`健康分对比：本品 ${fmtHealth(ownProduct.health_score)} 对 竞品 ${fmtHealth(competitor.health_score)}`}
            >
              <span className="os-compare-tug-own" style={{ width: `${ownTugPct.toFixed(1)}%` }} />
              <span className="os-compare-tug-comp" style={{ width: `${compTugPct.toFixed(1)}%` }} />
            </div>
            {healthDiff !== null && (
              <span className={`os-compare-delta ${healthDiff < 0 ? 'is-risk' : 'is-lead'}`}>
                {fmtSigned(healthDiff, ' 分')}
              </span>
            )}
          </div>

          <div className="os-compare-side is-comp">
            <ProductBadgeAvatar title={competitor.title} rank={compRank} size="md" />
            <div className="os-compare-side-meta" style={{ flex: 1, minWidth: 0 }}>
              <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <SageSelect
                  ariaLabel="选择对标竞品"
                  dataTestId="compare-competitor-select"
                  value={competitor.product_id}
                  options={competitorOptions}
                  onChange={onChangeCompetitor}
                />
                <div className="os-compare-embedded-actions">
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    data-testid="compare-open-detail-btn"
                    onClick={() => onOpenCompetitorDetail(competitor.product_id)}
                  >
                    查看竞品详情 →
                  </button>
                  {selectedItem && (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      data-testid="compare-handoff-btn"
                      onClick={() => onOpenDimensionAction(selectedItem.dim, mode === 'lead')}
                    >
                      交给专家处理「{selectedShortLabel}」→
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>

        {kpiSection}

        <div className="os-compare-split">
          <div className="os-compare-split-left">{dimsSection}</div>
          <div className="os-compare-split-right">{quotesSection}</div>
        </div>
      </div>
    );
  }

  return (
    <>
      <div className="os-compare-head">
        <div className="os-compare-head-left">
          <div className="os-card-eyebrow">1v1 公开评论同口径对标</div>
          <h2 id="compare-drawer-title" className="os-compare-title">
            {ownShort}
            <span className="os-compare-vs">vs</span>
            {compRank ? `#${compRank} ` : ''}
            {compShort}
          </h2>
        </div>
        <div className="os-compare-head-right">
          <SageSelect
            ariaLabel="切换对标竞品"
            dataTestId="compare-competitor-select"
            value={competitor.product_id}
            options={competitorOptions}
            onChange={onChangeCompetitor}
          />
          {onClose && (
            <SageIconButton
              icon="close"
              ariaLabel="关闭 1v1 对比抽屉"
              title="关闭"
              dataTestId="compare-drawer-close"
              onClick={onClose}
            />
          )}
        </div>
      </div>

      <div className="os-compare-body">
        {kpiSection}
        {dimsSection}
        {quotesSection}
      </div>

      <div className="os-compare-foot">
        <button
          type="button"
          className="btn btn-secondary"
          data-testid="compare-open-detail-btn"
          onClick={() => onOpenCompetitorDetail(competitor.product_id)}
        >
          查看竞品详情 →
        </button>
        {selectedItem && (
          <button
            type="button"
            className="btn btn-primary"
            data-testid="compare-handoff-btn"
            onClick={() => {
              onClose?.();
              onOpenDimensionAction(selectedItem.dim, mode === 'lead');
            }}
          >
            交给专家处理「{selectedShortLabel}」→
          </button>
        )}
      </div>
    </>
  );
};

export const ProductCompareDrawer: React.FC<ProductCompareDrawerProps> = (props) => (
  <Dialog
    variant="drawer"
    panelClassName="drawer-panel os-compare-drawer"
    labelledBy="compare-drawer-title"
    onClose={props.onClose}
  >
    <ProductComparePanel {...props} embedded={false} />
  </Dialog>
);
