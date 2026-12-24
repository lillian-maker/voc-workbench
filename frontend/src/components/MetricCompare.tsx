import React from 'react';

export interface ComparisonDeltaResult {
  /** Signed difference (own - compMedian), rounded to 1 decimal place. */
  delta: number;
  /** Formatted absolute magnitude without sign, e.g. "0.5pp" or "0.8". */
  absText: string;
  /** Full wording, e.g. "高于竞品 0.5pp" / "低于竞品 0.9pp" / "与竞品中位持平". */
  directionText: string;
  /** Compact wording for tight tables/KPIs, e.g. "高于 0.5pp" / "低于 0.9pp" / "持平". */
  shortDirectionText: string;
  /** Semantic quality text (never relies on +/- sign): "较好" | "较差" | "持平". */
  qualityText: '较好' | '较差' | '持平';
  /** Tone for badge styling. */
  qualityTone: 'good' | 'bad' | 'neutral';
  isBetter: boolean;
  isWorse: boolean;
  isFlat: boolean;
}

/**
 * Single frontend comparison formatter (PRD v1.3 / Stage 2 Work Package 1).
 * Always expresses direction with "高于 / 低于" and judgment with "较好 / 较差",
 * eliminating sign ambiguity such as "领先 −" or "落后 +".
 */
export function formatComparisonDelta(
  ownValue: number | null | undefined,
  compMedianValue: number | null | undefined,
  opts: {
    higherIsBetter: boolean;
    unit?: string;
    decimals?: number;
    flatThreshold?: number;
  }
): ComparisonDeltaResult | null {
  if (
    ownValue === null ||
    ownValue === undefined ||
    compMedianValue === null ||
    compMedianValue === undefined ||
    !Number.isFinite(ownValue) ||
    !Number.isFinite(compMedianValue)
  ) {
    return null;
  }
  const unit = opts.unit ?? 'pp';
  const decimals = opts.decimals ?? 1;
  const flatThreshold = opts.flatThreshold ?? 0.05;
  const factor = Math.pow(10, decimals);
  // Compute delta strictly from displayed rounded values so own_1d - comp_1d == delta with 0.0pp drift
  const ownRounded = Math.round((ownValue + Number.EPSILON) * factor) / factor;
  const compRounded = Math.round((compMedianValue + Number.EPSILON) * factor) / factor;
  const delta = Math.round((ownRounded - compRounded) * factor) / factor;
  const absVal = Math.abs(delta);
  const absText = `${absVal.toFixed(decimals)}${unit}`;

  if (absVal <= flatThreshold) {
    return {
      delta: 0,
      absText: `${(0).toFixed(decimals)}${unit}`,
      directionText: '与竞品中位持平',
      shortDirectionText: '持平',
      qualityText: '持平',
      qualityTone: 'neutral',
      isBetter: false,
      isWorse: false,
      isFlat: true,
    };
  }

  const isHigher = delta > 0;
  const isBetter = opts.higherIsBetter ? isHigher : !isHigher;
  const isWorse = !isBetter;
  return {
    delta,
    absText,
    directionText: `${isHigher ? '高于竞品' : '低于竞品'} ${absText}`,
    shortDirectionText: `${isHigher ? '高于' : '低于'} ${absText}`,
    qualityText: isBetter ? '较好' : '较差',
    qualityTone: isBetter ? 'good' : 'bad',
    isBetter,
    isWorse,
    isFlat: false,
  };
}

export interface MetricCompareProps {
  ratePct?: number | null;
  rateText?: string;
  rateLabel: string;
  numerator: number;
  denominator: number;
  denominatorUnit?: string;
  compMedianPct?: number | null;
  higherIsBetter: boolean;
  allChannelRatePct?: number | null;
  allChannelRateText?: string;
  allChannelNumerator?: number;
  allChannelDenominator?: number;
  /** Optional supplementary reference text on the second line (e.g. 95% CI in Product lens or channel breakdown in Drawer). */
  extraRefText?: string | null;
  /** When true (e.g. Customer Service lens), hides competitor benchmark column and shows csInfoText if provided. */
  hideComp?: boolean;
  csInfoText?: string | null;
  insufficient?: boolean;
  variant?: 'row' | 'card' | 'table';
  dangerAccent?: boolean;
  titleTooltip?: string;
}

/**
 * Single unified comparison display component used across Overview, Drawer,
 * Product Detail tables, Competitor Matrix, and Reports.
 *
 * Structure:
 * - Main metric (public apples-to-apples, numerator/denominator)
 * - Competitor median
 * - Gap: 高于 / 低于竞品 x.xpp + 较好 / 较差 pill
 * - Second line (small muted): 全渠道参考 X.X%（a/b）
 */
export const MetricCompare: React.FC<MetricCompareProps> = ({
  ratePct,
  rateText,
  rateLabel,
  numerator,
  denominator,
  denominatorUnit = '公开评论',
  compMedianPct,
  higherIsBetter,
  allChannelRatePct,
  allChannelRateText,
  allChannelNumerator,
  allChannelDenominator,
  extraRefText,
  hideComp = false,
  csInfoText,
  insufficient = false,
  variant = 'row',
  dangerAccent = false,
  titleTooltip,
}) => {
  // Avoid double-rounding (e.g. 21/858 = 2.44755% -> backend 2.45 -> 2.5%) when exact numerator/denominator match ratePct
  const effectiveRatePct = (() => {
    if (ratePct === null || ratePct === undefined) return ratePct;
    if (denominator > 0 && numerator >= 0) {
      const exact = (numerator / denominator) * 100;
      if (Math.abs(exact - ratePct) <= 0.06) {
        return exact;
      }
    }
    return ratePct;
  })();

  const mainDisplay = insufficient
    ? '样本不足'
    : effectiveRatePct !== null && effectiveRatePct !== undefined
      ? `${(Math.round((effectiveRatePct + Number.EPSILON) * 10) / 10).toFixed(1)}%`
      : rateText || '—';

  const cmp =
    !insufficient && !hideComp && effectiveRatePct !== null && effectiveRatePct !== undefined
      ? formatComparisonDelta(effectiveRatePct, compMedianPct, { higherIsBetter })
      : null;

  const hasDistinctAllChannel =
    !insufficient &&
    allChannelDenominator !== undefined &&
    allChannelNumerator !== undefined &&
    allChannelDenominator > 0 &&
    allChannelDenominator !== denominator &&
    (allChannelRatePct !== null && allChannelRatePct !== undefined || Boolean(allChannelRateText));

  const allChannelDisplay = hasDistinctAllChannel
    ? `全渠道参考 ${
        allChannelRatePct !== null && allChannelRatePct !== undefined
          ? `${allChannelRatePct.toFixed(2)}%`
          : allChannelRateText
      }（${allChannelNumerator}/${allChannelDenominator}）`
    : null;

  const refParts = [allChannelDisplay, extraRefText].filter((s): s is string => Boolean(s && s.trim()));

  return (
    <div
      className={`metric-cmp metric-cmp--${variant}`}
      data-testid="metric-compare"
      title={titleTooltip}
    >
      <div className="metric-cmp-main">
        <span
          className="metric-cmp-val mono"
          style={dangerAccent ? { color: 'var(--status-danger)' } : undefined}
        >
          {mainDisplay}
        </span>
        <span className="metric-cmp-sub" style={{ whiteSpace: 'nowrap' }}>
          {rateLabel} · {numerator}/{denominator} {denominatorUnit}
        </span>
      </div>

      {hideComp ? (
        <div className="metric-cmp-cs">{csInfoText || '按本品全渠道客诉统计'}</div>
      ) : (
        <>
          <div className="metric-cmp-bench">
            <span className="metric-cmp-bench-lb">竞品中位</span>
            <strong className="metric-cmp-bench-val mono">
              {!insufficient && compMedianPct !== null && compMedianPct !== undefined
                ? `${compMedianPct.toFixed(1)}%`
                : '—'}
            </strong>
          </div>

          <div className="metric-cmp-gap">
            {cmp ? (
              <>
                <span className="metric-cmp-gap-dir">
                  {variant === 'card' ? cmp.shortDirectionText : cmp.directionText}
                </span>
                {!cmp.isFlat && (
                  <span
                    className={`metric-cmp-tag ${
                      cmp.qualityTone === 'good'
                        ? 'metric-cmp-tag--good'
                        : 'metric-cmp-tag--bad'
                    }`}
                  >
                    {cmp.qualityText}
                  </span>
                )}
              </>
            ) : (
              <span className="muted" style={{ fontSize: 'var(--text-xs)' }}>
                {insufficient ? '暂不对比' : '暂无竞品基准'}
              </span>
            )}
          </div>
        </>
      )}

      {refParts.length > 0 && (
        <div className="metric-cmp-ref">{refParts.join(' · ')}</div>
      )}
    </div>
  );
};
