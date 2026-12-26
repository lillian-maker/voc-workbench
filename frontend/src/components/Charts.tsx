import React, { useId, useState } from 'react';

export interface BarDatum {
  label: string;
  value: number;
  displayValue?: string;
  highlight?: boolean;
  tone?: 'danger' | 'primary' | 'default';
  key?: string;
}

interface DataTableSpec {
  caption: string;
  columns: string[];
  rows: (string | number)[][];
}

const VALUE_LABEL_HALO: React.CSSProperties = {
  paintOrder: 'stroke',
  stroke: '#FFFFFF',
  strokeWidth: 3,
  strokeLinejoin: 'round',
  fontVariantNumeric: 'tabular-nums',
};

/** Compact precision chart frame: title left, inline legend + data toggle right, optional footnote strip. */
const ChartFrame: React.FC<{
  title?: React.ReactNode;
  subtitle?: string;
  headerRight?: React.ReactNode;
  footnote?: React.ReactNode;
  table: DataTableSpec;
  children: React.ReactNode;
}> = ({ title, subtitle, headerRight, footnote, table, children }) => {
  const [showTable, setShowTable] = useState(false);
  const regionId = useId();
  return (
    <div className="chart-frame">
      <div className="chart-frame-head">
        <div className="chart-frame-title-wrap">
          {title ? <div className="chart-title">{title}</div> : <span />}
          {subtitle && <div className="chart-subtitle">{subtitle}</div>}
        </div>
        <div className="chart-frame-right">
          {!showTable && headerRight}
          <button
            type="button"
            className="btn btn-ghost btn-sm chart-toggle"
            aria-expanded={showTable}
            aria-controls={regionId}
            onClick={() => setShowTable((v) => !v)}
          >
            {showTable ? '查看图表' : '查看数据'}
          </button>
        </div>
      </div>
      <div id={regionId} className="chart-frame-body">
        {showTable ? (
          <div className="table-wrap chart-table-scroll">
            <table className="data-table data-table-compact">
              <caption className="sr-only">{table.caption}</caption>
              <thead>
                <tr>
                  {table.columns.map((c) => (
                    <th key={c} scope="col">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {table.rows.map((r, i) => (
                  <tr key={i}>
                    {r.map((cell, j) =>
                      j === 0 ? (
                        <th key={j} scope="row" style={{ fontWeight: 500, background: 'transparent' }}>
                          {cell}
                        </th>
                      ) : (
                        <td key={j} className="mono">
                          {cell}
                        </td>
                      )
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          children
        )}
      </div>
      {footnote && <div className="chart-footnote">{footnote}</div>}
    </div>
  );
};

export const HorizontalBarChart: React.FC<{
  title?: React.ReactNode;
  titleText?: string;
  subtitle?: string;
  headerRight?: React.ReactNode;
  footnote?: React.ReactNode;
  data: BarDatum[];
  maxVal?: number;
  compact?: boolean;
  onRowClick?: (datum: BarDatum, idx: number) => void;
}> = ({ title, titleText, subtitle, headerRight, footnote, data, maxVal, compact = false, onRowClick }) => {
  const max = maxVal ?? Math.max(...data.map((d) => d.value), 1);
  const rowH = compact ? 24 : 28;
  const height = Math.max(36, data.length * rowH + 8);
  const label = titleText || (typeof title === 'string' ? title : '横向柱状图');

  return (
    <ChartFrame
      title={title}
      subtitle={subtitle}
      headerRight={headerRight}
      footnote={footnote}
      table={{
        caption: label,
        columns: ['项目', '数值'],
        rows: data.map((d) => [d.highlight ? `${d.label}（重点）` : d.label, d.displayValue ?? `${d.value}%`]),
      }}
    >
      <svg
        viewBox={`0 0 680 ${height}`}
        style={{ width: '100%', height: 'auto', display: 'block', overflow: 'hidden' }}
        role="img"
        aria-label={`${label}：${data.map((d) => `${d.label} ${d.displayValue ?? `${d.value}%`}`).join('；')}`}
      >
        {data.map((d, idx) => {
          const y = idx * rowH + 6;
          const barW = d.value <= 0 ? 0 : Math.max(4, (d.value / max) * 332);
          const isDanger = d.tone === 'danger';
          const fill = isDanger
            ? 'var(--signal-risk)'
            : d.highlight || d.tone === 'primary'
              ? 'var(--primary)'
              : 'var(--chart-secondary)';
          const safeLabel = String(d.label ?? '');
          return (
            <g
              key={d.key ?? safeLabel ?? idx}
              transform={`translate(0, ${y})`}
              style={onRowClick ? { cursor: 'pointer' } : undefined}
              onClick={onRowClick ? () => onRowClick(d, idx) : undefined}
            >
              <title>
                {onRowClick
                  ? `${safeLabel}：${d.displayValue ?? `${d.value}%`}（点击筛选或下钻）`
                  : `${safeLabel}：${d.displayValue ?? `${d.value}%`}`}
              </title>
              <text
                x={0}
                y={15}
                fontSize={12}
                fill={isDanger ? 'var(--signal-risk)' : onRowClick ? 'var(--primary)' : 'var(--ink-body)'}
                fontWeight={d.highlight || isDanger ? 500 : 400}
              >
                {safeLabel.length > 18 ? `${safeLabel.slice(0, 17)}…` : safeLabel}
              </text>
              <rect x={196} y={6} width={332} height={10} rx={5} fill="var(--surface-pill)" />
              {barW > 0 && (
                <rect
                  x={196}
                  y={6}
                  width={barW}
                  height={10}
                  rx={Math.min(5, barW / 2)}
                  fill={fill}
                />
              )}
              <text
                x={676}
                y={15}
                textAnchor="end"
                fontSize={12}
                fontWeight={500}
                fill={isDanger ? 'var(--signal-risk)' : 'var(--ink-body)'}
                style={{ fontVariantNumeric: 'tabular-nums' }}
                data-chart-axis="true"
              >
                {d.displayValue ?? `${d.value}%`}
              </text>
            </g>
          );
        })}
      </svg>
    </ChartFrame>
  );
};

function computeCleanZeroAxis(values: number[], unit: string): { minV: number; maxV: number; ticks: number[] } {
  const rawMax = Math.max(0, ...values.filter((v) => Number.isFinite(v)));
  const rawMin = values.length > 0 ? Math.min(...values.filter((v) => Number.isFinite(v))) : 0;
  const lockZero = unit === '%' || unit === '条' || rawMin >= 0;
  if (lockZero) {
    if (unit === '%') {
      if (rawMax === 0) return { minV: 0, maxV: 10, ticks: [0, 5, 10] };
      if (rawMax <= 9) return { minV: 0, maxV: 10, ticks: [0, 5, 10] };
      const paddedMax = rawMax * 1.15;
      if (paddedMax <= 18) {
        const top = Math.max(15, Math.ceil(paddedMax / 5) * 5);
        const ticks: number[] = [];
        for (let v = 0; v <= top; v += 5) ticks.push(v);
        return { minV: 0, maxV: top, ticks };
      }
      if (paddedMax <= 40) {
        const top = Math.ceil(paddedMax / 10) * 10;
        const ticks: number[] = [];
        for (let v = 0; v <= top; v += 10) ticks.push(v);
        return { minV: 0, maxV: top, ticks };
      }
      if (paddedMax <= 80) {
        const top = Math.ceil(paddedMax / 20) * 20;
        const ticks: number[] = [];
        for (let v = 0; v <= top; v += 20) ticks.push(v);
        return { minV: 0, maxV: top, ticks };
      }
      const top = Math.min(100, Math.ceil(Math.min(100, paddedMax) / 25) * 25);
      const ticks: number[] = [];
      for (let v = 0; v <= top; v += 25) ticks.push(v);
      return { minV: 0, maxV: top, ticks };
    }
    const paddedMax = rawMax * 1.15;
    const step = paddedMax <= 3 ? 1 : paddedMax <= 8 ? 2 : paddedMax <= 20 ? 5 : Math.ceil(paddedMax / 3 / 5) * 5;
    const top = Math.max(step * 3, Math.ceil(paddedMax / step) * step);
    const ticks: number[] = [];
    for (let v = 0; v <= top; v += step) ticks.push(v);
    return { minV: 0, maxV: top, ticks };
  }
  const minV = Math.floor(rawMin / 5) * 5;
  const maxV = Math.ceil(rawMax / 5) * 5;
  const mid = Math.round((minV + maxV) / 2);
  return { minV, maxV: Math.max(maxV, minV + 5), ticks: [minV, mid, Math.max(maxV, minV + 5)] };
}

export const TrendLineChart: React.FC<{
  title?: string;
  subtitle?: string;
  footnote?: React.ReactNode;
  labels: string[];
  values: number[];
  details?: { numerator: number; denominator: number }[];
  unit?: string;
}> = ({ title, subtitle, footnote, labels, values, details, unit = '' }) => {
  const width = 580;
  const gridLeft = 44;
  const gridRight = width - 16;
  const plotStart = gridLeft + 24;
  const plotEnd = gridRight - 18;
  const padT = 24;
  const padB = 34;
  const height = 204;
  const plotBottom = height - padB;
  const { minV, maxV, ticks } = computeCleanZeroAxis(values, unit);
  const span = Math.max(maxV - minV, 1);
  const label = title || '趋势折线图';

  const pts = values.map((v, i) => {
    const x = plotStart + (i / Math.max(values.length - 1, 1)) * (plotEnd - plotStart);
    const y = padT + (1 - (v - minV) / span) * (plotBottom - padT);
    const det = details?.[i];
    return { x, y, v, label: labels[i], numerator: det?.numerator, denominator: det?.denominator };
  });

  const pathD = pts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');
  const areaD = `${pathD} L ${pts[pts.length - 1].x.toFixed(1)} ${plotBottom} L ${pts[0].x.toFixed(1)} ${plotBottom} Z`;
  const hasDetails = Boolean(details && details.length === values.length);

  return (
    <ChartFrame
      title={title}
      subtitle={subtitle}
      footnote={footnote ?? '口径：按周统计公开同口径样本，空周留空不插值补齐。'}
      table={{
        caption: label,
        columns: hasDetails ? ['周次', '当周分子 / 分母', unit === '条' ? '当周条数' : '当周提及占比'] : ['时间', '数值'],
        rows: pts.map((p) =>
          hasDetails
            ? [
                p.label,
                p.denominator && p.denominator > 0 ? `${p.numerator ?? 0} / ${p.denominator} 条` : '0 / 0 条（无样本）',
                `${p.v}${unit}`,
              ]
            : [p.label, `${p.v}${unit}`]
        ),
      }}
    >
      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: '100%', height: 'auto', display: 'block', overflow: 'hidden' }}
        role="img"
        aria-label={`${label}：${pts
          .map((p) =>
            hasDetails && p.denominator !== undefined
              ? `${p.label} ${p.numerator}/${p.denominator} 条（${p.v}${unit}）`
              : `${p.label} ${p.v}${unit}`
          )
          .join('；')}`}
      >
        {ticks.map((tickVal) => {
          const y = padT + (1 - (tickVal - minV) / span) * (plotBottom - padT);
          return (
            <g key={tickVal}>
              <line
                x1={gridLeft}
                y1={y}
                x2={gridRight}
                y2={y}
                stroke="#E2E8F0"
                strokeWidth={1}
                strokeDasharray={tickVal === minV ? undefined : '3 3'}
              />
              <text x={gridLeft - 8} y={y + 4} textAnchor="end" fontSize={12} fill="#94A3B8" data-chart-axis="true">
                {tickVal}
                {unit}
              </text>
            </g>
          );
        })}
        <path d={areaD} fill="rgba(57, 99, 151, 0.06)" />
        <path d={pathD} fill="none" stroke="var(--primary)" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
        {pts.map((p, idx) => {
          const prevV = idx > 0 ? pts[idx - 1].v : null;
          const nextV = idx < pts.length - 1 ? pts[idx + 1].v : null;
          const isZeroRunInterior =
            pts.length >= 6 && p.v === 0 && idx > 0 && idx < pts.length - 1 && prevV === 0 && nextV === 0;
          const showXTick = pts.length <= 8 || idx === 0 || idx === pts.length - 1 || idx % 2 === 0;
          return (
            <g key={p.label}>
              <circle cx={p.x} cy={p.y} r={3} fill="var(--bg-canvas)" stroke="var(--primary)" strokeWidth={1.8}>
                <title>
                  {hasDetails && p.denominator !== undefined
                    ? `${p.label} 当周：${p.numerator} / ${p.denominator} 条（${p.v}${unit}）`
                    : `${p.label}：${p.v}${unit}`}
                </title>
              </circle>
              {!isZeroRunInterior && (
                <text
                  x={p.x}
                  y={Math.max(14, p.y - 12)}
                  textAnchor="middle"
                  fontSize={12}
                  fontWeight={500}
                  fill="#334155"
                  style={VALUE_LABEL_HALO}
                  data-chart-axis="true"
                  data-chart-value="true"
                >
                  {unit === '%' ? p.v.toFixed(1) : p.v}
                  {unit}
                </text>
              )}
              {showXTick && (
                <text
                  x={p.x}
                  y={plotBottom + 20}
                  textAnchor="middle"
                  fontSize={12}
                  fill="#94A3B8"
                  data-chart-axis="true"
                  data-chart-xaxis="true"
                >
                  {p.label}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </ChartFrame>
  );
};

function segmentedPath(pts: { x: number; y: number | null }[]): string {
  const parts: string[] = [];
  let penDown = false;
  for (const p of pts) {
    if (p.y === null) {
      penDown = false;
      continue;
    }
    parts.push(`${penDown ? 'L' : 'M'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`);
    penDown = true;
  }
  return parts.join(' ');
}

function segmentedAreaPath(pts: { x: number; y: number | null }[], baseY: number): string {
  const segs: { x: number; y: number }[][] = [];
  let cur: { x: number; y: number }[] = [];
  for (const p of pts) {
    if (p.y === null) {
      if (cur.length >= 2) segs.push(cur);
      cur = [];
      continue;
    }
    cur.push({ x: p.x, y: p.y });
  }
  if (cur.length >= 2) segs.push(cur);
  return segs
    .map(
      (s) =>
        `${s.map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`).join(' ')} L ${s[s.length - 1].x.toFixed(1)} ${baseY.toFixed(1)} L ${s[0].x.toFixed(1)} ${baseY.toFixed(1)} Z`
    )
    .join(' ');
}

export const BeforeAfterEffectChart: React.FC<{
  series: {
    label: string;
    treatment: number | null;
    control: number | null;
    ownSamples?: number;
    controlSamples?: number;
    controlSmallSample?: boolean;
    controlPooled?: boolean;
    isIntervention?: boolean;
  }[];
  showControl?: boolean;
  title?: string;
  subtitle?: string;
  headerExtra?: React.ReactNode;
  footnote?: React.ReactNode;
  ownLabel?: string;
  controlLabel?: string;
  unit?: string;
}> = ({
  series,
  showControl = true,
  title = '干预前后口碑走势',
  subtitle,
  headerExtra,
  footnote,
  ownLabel = '本品',
  controlLabel = '竞品中位',
  unit = '',
}) => {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const hasSampleCounts = series.some((s) => s.ownSamples !== undefined);
  const width = 600;
  const gridLeft = 46;
  const gridRight = width - 16;
  const plotXStart = gridLeft + 30;
  const plotXEnd = gridRight - 22;
  const padT = 26;
  const plotH = 144;
  const padB = hasSampleCounts ? 50 : 34;
  const height = padT + plotH + padB;
  const plotBottom = height - padB;
  const numericVals = series
    .flatMap((s) => (showControl ? [s.treatment, s.control] : [s.treatment]))
    .filter((v): v is number => v !== null && v !== undefined && Number.isFinite(v));
  const rawMin = numericVals.length ? Math.min(...numericVals) : 0;
  const rawMax = numericVals.length ? Math.max(...numericVals) : 60;
  let minV = 0;
  let maxV = 60;
  let step = 20;
  if (rawMin < 0) {
    const spanRaw = Math.max(Math.max(0, rawMax) - rawMin, 40);
    step = spanRaw <= 60 ? 20 : spanRaw <= 110 ? 25 : 50;
    minV = Math.max(-100, Math.floor(rawMin / step) * step);
    maxV = Math.min(100, Math.max(0, Math.ceil(rawMax / step) * step));
    if (maxV - minV < step * 2) maxV = Math.min(100, minV + step * 3);
  } else if (rawMin >= 55 && rawMax <= 100) {
    step = 10;
    minV = Math.max(0, Math.floor((rawMin - 12) / 10) * 10);
    maxV = 100;
  } else if (rawMax === 0) {
    minV = 0;
    maxV = 10;
    step = 5;
  } else if (rawMax <= 9) {
    minV = 0;
    maxV = 10;
    step = 5;
  } else if (rawMax <= 18) {
    step = 5;
    minV = 0;
    maxV = Math.ceil(rawMax / 5) * 5 + 5;
  } else if (rawMax <= 35) {
    step = 10;
    minV = 0;
    maxV = Math.min(100, Math.ceil(rawMax / 10) * 10);
  } else {
    step = rawMax <= 80 ? 20 : 25;
    minV = 0;
    maxV = Math.min(100, Math.max(step * 3, Math.ceil(rawMax / step) * step));
  }
  const ticks: number[] = [];
  for (let v = minV; v <= maxV; v += step) ticks.push(v);
  const span = Math.max(maxV - minV, 1);

  const mapX = (idx: number) => plotXStart + (idx / Math.max(series.length - 1, 1)) * (plotXEnd - plotXStart);
  const mapY = (val: number | null) =>
    val === null || val === undefined ? null : padT + (1 - (val - minV) / span) * plotH;

  const tPts = series.map((s, i) => ({ x: mapX(i), y: mapY(s.treatment), ...s }));
  const cPts = series.map((s, i) => ({ x: mapX(i), y: mapY(s.control), ...s }));
  const interventionIdx = series.findIndex((s) => s.isIntervention);
  const interventionX = interventionIdx >= 0 ? mapX(interventionIdx) : null;
  const labelPositions = series.map((_, idx) => {
    const tPt = tPts[idx];
    const cPt = cPts[idx];
    let ownLabelY = tPt.y !== null ? Math.max(14, tPt.y - 12) : plotBottom - 8;
    let ctrlLabelY = cPt.y !== null ? Math.max(14, cPt.y - 12) : plotBottom - 8;
    if (
      showControl &&
      tPt.y !== null &&
      cPt.y !== null &&
      tPt.treatment !== null &&
      cPt.control !== null
    ) {
      const closePair = Math.abs(tPt.y - cPt.y) < 34;
      const ownIsHigherOrEqual = tPt.treatment >= cPt.control;
      if (ownIsHigherOrEqual) {
        ownLabelY = Math.max(14, tPt.y - 12);
        ctrlLabelY = closePair && cPt.y + 16 <= plotBottom - 4 ? cPt.y + 16 : Math.max(14, cPt.y - 12);
      } else {
        ctrlLabelY = Math.max(14, cPt.y - 12);
        ownLabelY = (closePair || tPt.y > cPt.y) && tPt.y + 16 <= plotBottom - 4 ? tPt.y + 16 : Math.max(14, tPt.y - 12);
      }
    }
    return { ownLabelY, ctrlLabelY };
  });
  const hasSmallSampleWeek = series.some(
    (s) =>
      (s.ownSamples !== undefined && s.ownSamples > 0 && s.ownSamples < 5) ||
      (showControl &&
        (Boolean(s.controlSmallSample) ||
          (s.controlSamples !== undefined && s.controlSamples > 0 && s.controlSamples < 5)))
  );
  const hasPooledControlWeek = showControl && series.some((s) => Boolean(s.controlPooled));
  const hoveredPoint = hoveredIdx !== null ? series[hoveredIdx] : null;

  const hasAnyPositiveOwn = tPts.some((pt) => pt.treatment !== null && pt.treatment > 0);
  const tPath = segmentedPath(tPts);
  const tArea = segmentedAreaPath(tPts, height - padB);
  const cPath = segmentedPath(cPts);

  const fmtVal = (v: number) => (unit === '%' ? v.toFixed(1) : String(v));
  const fmtCell = (v: number | null, n?: number) => {
    if (v === null || v === undefined) return '无样本';
    return n !== undefined ? `${fmtVal(v)}${unit}（n=${n}）` : `${fmtVal(v)}${unit}`;
  };
  const columns = showControl ? ['时间点', ownLabel, controlLabel, '备注'] : ['时间点', ownLabel, '备注'];
  const rows = series.map((s) =>
    showControl
      ? [s.label, fmtCell(s.treatment, s.ownSamples), fmtCell(s.control, s.controlSamples), s.isIntervention ? '专家动作落地' : '']
      : [s.label, fmtCell(s.treatment, s.ownSamples), s.isIntervention ? '专家动作落地' : '']
  );

  const inlineLegend = (
    <div className="chart-inline-legend">
      <span className="chart-inline-legend-item">
        <svg width="16" height="8" aria-hidden="true">
          <line x1="0" y1="4" x2="16" y2="4" stroke="var(--primary)" strokeWidth="2" />
          <circle cx="8" cy="4" r="2.5" fill="var(--bg-canvas)" stroke="var(--primary)" strokeWidth="1.5" />
        </svg>
        <span>{ownLabel}</span>
      </span>
      {showControl && (
        <span className="chart-inline-legend-item">
          <svg width="16" height="8" aria-hidden="true">
            <line x1="0" y1="4" x2="16" y2="4" stroke="#7396BB" strokeWidth="1.75" strokeDasharray="3 2" />
            <rect x="6" y="1.5" width="4.5" height="4.5" fill="var(--bg-canvas)" stroke="#7396BB" strokeWidth="1.2" />
          </svg>
          <span>{controlLabel}</span>
        </span>
      )}
      {headerExtra}
    </div>
  );

  const autoFootnote =
    footnote ??
    `口径：公开评论同口径按周聚合${hasSampleCounts ? '，标注 n 为当周样本量' : ''}${
      hasSmallSampleWeek ? (hasPooledControlWeek ? '，* 为单周稀疏或竞品合算值' : '，* 为单周样本 < 5') : ''
    }，空周留空不插值。`;

  return (
    <ChartFrame
      title={title}
      subtitle={subtitle}
      headerRight={inlineLegend}
      footnote={autoFootnote}
      table={{ caption: `${title}数据表`, columns, rows }}
    >
      <div style={{ position: 'relative' }} onMouseLeave={() => setHoveredIdx(null)}>
        {hoveredPoint && (
          <div
            role="tooltip"
            data-testid="effect-chart-tooltip"
            style={{
              position: 'absolute',
              top: 2,
              right: 4,
              zIndex: 4,
              background: 'var(--background)',
              border: '1px solid var(--border-card)',
              borderRadius: 'var(--radius-md)',
              padding: '6px 10px',
              fontSize: 'var(--text-xs)',
              color: 'var(--foreground)',
              boxShadow: 'var(--shadow-window)',
              fontVariantNumeric: 'tabular-nums',
              pointerEvents: 'none',
            }}
          >
            <div style={{ fontWeight: 500, marginBottom: 2 }}>
              {hoveredPoint.label}
              {hoveredPoint.isIntervention ? ' · 专家落地' : ''}
            </div>
            <div>
              {ownLabel}：{fmtCell(hoveredPoint.treatment, hoveredPoint.ownSamples)}
            </div>
            {showControl && (
              <div>
                {controlLabel}：{fmtCell(hoveredPoint.control, hoveredPoint.controlSamples)}
              </div>
            )}
          </div>
        )}
        <svg
          viewBox={`0 0 ${width} ${height}`}
          style={{ width: '100%', height: 'auto', display: 'block', overflow: 'hidden' }}
          role="img"
          aria-label={`${title}：${series
            .map(
              (s) =>
                `${s.label} ${ownLabel} ${fmtCell(s.treatment, s.ownSamples)}${
                  showControl ? `，${controlLabel} ${fmtCell(s.control, s.controlSamples)}` : ''
                }${s.isIntervention ? '（专家落地）' : ''}`
            )
            .join('；')}`}
        >
          {ticks.map((val) => {
            const y = padT + (1 - (val - minV) / span) * plotH;
            return (
              <g key={val}>
                <line
                  x1={gridLeft}
                  y1={y}
                  x2={gridRight}
                  y2={y}
                  stroke="#E2E8F0"
                  strokeWidth={1}
                  strokeDasharray={val === minV ? undefined : '3 3'}
                />
                <text x={gridLeft - 8} y={y + 4} textAnchor="end" fontSize={12} fill="#94A3B8" data-chart-axis="true">
                  {val}
                  {unit}
                </text>
              </g>
            );
          })}
          {interventionX !== null && (() => {
            const flipInterventionLabel = interventionX > gridRight - 72;
            return (
              <g>
                <line
                  x1={interventionX}
                  y1={padT}
                  x2={interventionX}
                  y2={plotBottom}
                  stroke="var(--signal-gate)"
                  strokeWidth={1.5}
                  strokeDasharray="4 3"
                />
                <text
                  x={flipInterventionLabel ? interventionX - 6 : interventionX + 5}
                  textAnchor={flipInterventionLabel ? 'end' : 'start'}
                  y={padT + 10}
                  fontSize={12}
                  fontWeight={500}
                  fill="var(--signal-gate)"
                  style={VALUE_LABEL_HALO}
                  data-chart-axis="true"
                >
                  专家落地
                </text>
              </g>
            );
          })()}
          {showControl && cPath && (
            <>
              <path d={cPath} fill="none" stroke="#7396BB" strokeWidth={1.75} strokeDasharray="4 3" />
              {cPts.map((p, idx) => {
                if (p.y === null || p.control === null) return null;
                const tPt = tPts[idx];
                const ownY = tPt?.y;
                const cLabelY = labelPositions[idx].ctrlLabelY;
                const isSmallCtrl =
                  Boolean(p.controlSmallSample) ||
                  (p.controlSamples !== undefined && p.controlSamples > 0 && p.controlSamples < 5);
                const prevC = idx > 0 ? cPts[idx - 1].control : null;
                const nextC = idx < cPts.length - 1 ? cPts[idx + 1].control : null;
                const hideZeroCtrlLabel =
                  p.control === 0 &&
                  ((tPt?.treatment === 0 && Math.abs((ownY ?? -99) - p.y) < 18) ||
                    (idx > 0 && idx < cPts.length - 1 && prevC === 0 && nextC === 0));
                return (
                  <g key={`c-${p.label}`} opacity={isSmallCtrl ? 0.68 : 1}>
                    <rect
                      x={p.x - 2.5}
                      y={p.y - 2.5}
                      width={5}
                      height={5}
                      fill="var(--bg-canvas)"
                      stroke="#7396BB"
                      strokeWidth={1.5}
                    >
                      <title>{`${p.label} ${controlLabel}：${fmtCell(p.control, p.controlSamples)}`}</title>
                    </rect>
                    {!hideZeroCtrlLabel && (
                      <text
                        x={p.x}
                        y={cLabelY}
                        textAnchor="middle"
                        fontSize={12}
                        fontWeight={400}
                        fill={isSmallCtrl ? 'var(--signal-gate)' : '#94A3B8'}
                        style={VALUE_LABEL_HALO}
                        data-chart-axis="true"
                        data-chart-value="true"
                        data-chart-series="control"
                      >
                        {fmtVal(p.control)}
                        {unit}
                        {isSmallCtrl ? '*' : ''}
                      </text>
                    )}
                  </g>
                );
              })}
            </>
          )}
          {tArea && <path d={tArea} fill="rgba(57, 99, 151, 0.06)" />}
          {tPath && (
            <path d={tPath} fill="none" stroke="var(--primary)" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
          )}
          {tPts.map((p, idx) => {
            const labelY = labelPositions[idx].ownLabelY;
            const isSmallOwn = p.ownSamples !== undefined && p.ownSamples > 0 && p.ownSamples < 5;
            const prevT = idx > 0 ? tPts[idx - 1].treatment : null;
            const nextT = idx < tPts.length - 1 ? tPts[idx + 1].treatment : null;
            const hideZeroOwnLabel =
              p.treatment === 0 &&
              ((hasAnyPositiveOwn && minV === 0) ||
                (idx > 0 && idx < tPts.length - 1 && prevT === 0 && nextT === 0));
            const labelXOffset =
              p.treatment === 0 && nextT !== null && nextT > 0 && (prevT === null || prevT === 0)
                ? -16
                : p.treatment === 0 && prevT !== null && prevT > 0 && (nextT === null || nextT === 0)
                  ? 16
                  : 0;
            return (
              <g
                key={p.label}
                onMouseEnter={() => setHoveredIdx(idx)}
                onFocus={() => setHoveredIdx(idx)}
              >
                {p.y !== null ? (
                  <>
                    <circle
                      cx={p.x}
                      cy={p.y}
                      r={hoveredIdx === idx ? 4.5 : 3}
                      fill={isSmallOwn ? 'var(--bg-canvas)' : 'var(--primary)'}
                      stroke="var(--primary)"
                      strokeWidth={1.6}
                    >
                      <title>{`${p.label} ${ownLabel}：${fmtCell(p.treatment, p.ownSamples)}`}</title>
                    </circle>
                    <circle
                      cx={p.x}
                      cy={p.y}
                      r={12}
                      fill="transparent"
                      style={{ cursor: 'pointer' }}
                      data-testid={`effect-chart-point-${idx}`}
                      onMouseEnter={() => setHoveredIdx(idx)}
                    >
                      <title>{`${p.label} ${ownLabel}：${fmtCell(p.treatment, p.ownSamples)}${showControl ? `；${controlLabel}：${fmtCell(p.control, p.controlSamples)}` : ''}`}</title>
                    </circle>
                    {!hideZeroOwnLabel && (
                      <text
                        x={p.x + labelXOffset}
                        y={labelY}
                        textAnchor="middle"
                        fontSize={12}
                        fontWeight={500}
                        fill={isSmallOwn ? '#94A3B8' : '#17202B'}
                        style={VALUE_LABEL_HALO}
                        data-chart-axis="true"
                        data-chart-value="true"
                        data-chart-series="own"
                      >
                        {fmtVal(p.treatment!)}
                        {unit}
                        {isSmallOwn ? '*' : ''}
                      </text>
                    )}
                  </>
                ) : (
                  <text x={p.x} y={plotBottom - 8} textAnchor="middle" fontSize={12} fill="#94A3B8" data-chart-axis="true">
                    无样本
                  </text>
                )}
                <text
                  x={p.x}
                  y={hasSampleCounts ? plotBottom + 16 : plotBottom + 20}
                  textAnchor="middle"
                  fontSize={12}
                  fill="#94A3B8"
                  data-chart-axis="true"
                  data-chart-xaxis="true"
                >
                  {p.label}
                </text>
                {hasSampleCounts && (
                  <text
                    x={p.x}
                    y={plotBottom + 32}
                    textAnchor="middle"
                    fontSize={12}
                    fill={isSmallOwn ? 'var(--signal-gate)' : '#7396BB'}
                    data-chart-axis="true"
                    data-chart-xaxis="true"
                  >
                    {p.ownSamples ? `n=${p.ownSamples}` : 'n=0'}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>
    </ChartFrame>
  );
};
