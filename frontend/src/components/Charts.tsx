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

/** Wraps a chart with a "查看数据" switch that replaces the graphic with an equivalent table. */
const ChartFrame: React.FC<{ title?: string; subtitle?: string; table: DataTableSpec; children: React.ReactNode }> = ({
  title,
  subtitle,
  table,
  children,
}) => {
  const [showTable, setShowTable] = useState(false);
  const regionId = useId();
  return (
    <div className="chart-frame">
      <div className="chart-frame-head">
        <div>
          {title ? <div className="chart-title">{title}</div> : <span />}
          {subtitle && (
            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>{subtitle}</div>
          )}
        </div>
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
      <div id={regionId}>
        {showTable ? (
          <div className="table-wrap">
            <table className="data-table">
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
    </div>
  );
};

export const HorizontalBarChart: React.FC<{
  title?: string;
  subtitle?: string;
  data: BarDatum[];
  maxVal?: number;
  onRowClick?: (datum: BarDatum, idx: number) => void;
}> = ({ title, subtitle, data, maxVal, onRowClick }) => {
  const max = maxVal ?? Math.max(...data.map((d) => d.value), 1);
  const rowH = 34;
  const height = data.length * rowH + 16;
  const label = title || '横向柱状图';
  const hatchId = `bar-hatch-${useId().replace(/:/g, '')}`;

  return (
    <ChartFrame
      title={title}
      subtitle={subtitle}
      table={{
        caption: label,
        columns: ['项目', '数值'],
        rows: data.map((d) => [d.highlight ? `${d.label}（重点）` : d.label, d.displayValue ?? `${d.value}%`]),
      }}
    >
      <svg
        viewBox={`0 0 560 ${height}`}
        style={{ width: '100%', height: 'auto', display: 'block' }}
        role="img"
        aria-label={`${label}：${data.map((d) => `${d.label} ${d.displayValue ?? `${d.value}%`}`).join('；')}`}
      >
        {data.map((d, idx) => {
          const y = idx * rowH + 8;
          // Zero values render 0 bar width (never draw a misleading phantom bar for 0-count items)
          const barW = d.value <= 0 ? 0 : Math.max(4, (d.value / max) * 204);
          const isDanger = d.tone === 'danger';
          const fill = isDanger
            ? 'var(--status-danger)'
            : d.highlight || d.tone === 'primary'
              ? 'var(--chart-blue-1)'
              : 'var(--chart-blue-3)';
          const safeLabel = String(d.label ?? '');
          return (
            <g
              key={d.key ?? safeLabel ?? idx}
              transform={`translate(0, ${y})`}
              style={onRowClick ? { cursor: 'pointer' } : undefined}
              onClick={onRowClick ? () => onRowClick(d, idx) : undefined}
            >
              <title>{onRowClick ? `${safeLabel}：${d.displayValue ?? `${d.value}%`}（点击筛选或下钻）` : `${safeLabel}：${d.displayValue ?? `${d.value}%`}`}</title>
              <text
                x={0}
                y={16}
                fontSize={11.5}
                fill={isDanger ? 'var(--status-danger)' : onRowClick ? 'var(--brand-primary)' : 'var(--ink-secondary)'}
                fontWeight={d.highlight || isDanger ? 700 : 500}
              >
                {safeLabel.length > 20 ? `${safeLabel.slice(0, 19)}…` : safeLabel}
              </text>
              <rect x={210} y={6} width={204} height={12} rx={4} fill="var(--bg-surface-hover)" />
              {barW > 0 && (
                <>
                  <rect
                    x={210}
                    y={6}
                    width={barW}
                    height={12}
                    rx={Math.min(4, barW / 2)}
                    fill={fill}
                    stroke={isDanger ? 'var(--status-danger)' : d.highlight ? 'var(--chart-blue-6)' : 'none'}
                    strokeWidth={d.highlight || isDanger ? 1 : 0}
                  />
                  {!d.highlight && !isDanger && (
                    // Diagonal hatching gives non-highlighted bars a pattern, so emphasis does not rely on colour alone.
                    <rect x={210} y={6} width={barW} height={12} rx={Math.min(4, barW / 2)} fill={`url(#${hatchId})`} />
                  )}
                </>
              )}
              <text
                x={554}
                y={16}
                textAnchor="end"
                fontSize={11.5}
                fontWeight={600}
                fill={isDanger ? 'var(--status-danger)' : 'var(--ink-primary)'}
                style={{ fontVariantNumeric: 'tabular-nums' }}
              >
                {d.displayValue ?? `${d.value}%`}
              </text>
            </g>
          );
        })}
        <defs>
          <pattern id={hatchId} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="6" stroke="rgba(255,255,255,0.55)" strokeWidth="2" />
          </pattern>
        </defs>
      </svg>
    </ChartFrame>
  );
};

function computeCleanZeroAxis(values: number[], unit: string): { minV: number; maxV: number; ticks: number[] } {
  const rawMax = Math.max(0, ...values.filter((v) => Number.isFinite(v)));
  const rawMin = values.length > 0 ? Math.min(...values.filter((v) => Number.isFinite(v))) : 0;
  // Percentages and counts must always anchor at 0 (never show negative ticks like -5).
  const lockZero = unit === '%' || unit === '条' || rawMin >= 0;
  if (lockZero) {
    if (unit === '%') {
      if (rawMax === 0) return { minV: 0, maxV: 20, ticks: [0, 10, 20] };
      // Reserve >= 15% top headroom so peak data labels never clip the top border or collide with Y ticks
      const paddedMax = rawMax * 1.15;
      if (paddedMax <= 15) {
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
    // Count or non-negative series: clean integer ticks anchored at 0 with headroom.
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
  labels: string[];
  values: number[];
  details?: { numerator: number; denominator: number }[];
  unit?: string;
}> = ({ title, subtitle, labels, values, details, unit = '' }) => {
  const width = 460;
  const height = 166;
  const padL = 42;
  const padR = 18;
  const padT = 20;
  const padB = 28;
  const { minV, maxV, ticks } = computeCleanZeroAxis(values, unit);
  const span = Math.max(maxV - minV, 1);
  const label = title || '趋势折线图';

  const pts = values.map((v, i) => {
    const x = padL + (i / Math.max(values.length - 1, 1)) * (width - padL - padR);
    const y = padT + (1 - (v - minV) / span) * (height - padT - padB);
    const det = details?.[i];
    return { x, y, v, label: labels[i], numerator: det?.numerator, denominator: det?.denominator };
  });

  const pathD = pts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');
  const areaD = `${pathD} L ${pts[pts.length - 1].x.toFixed(1)} ${height - padB} L ${pts[0].x.toFixed(1)} ${height - padB} Z`;
  const hasDetails = Boolean(details && details.length === values.length);

  return (
    <ChartFrame
      title={title}
      subtitle={subtitle}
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
        style={{ width: '100%', height: 'auto', display: 'block' }}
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
          const y = padT + (1 - (tickVal - minV) / span) * (height - padT - padB);
          return (
            <g key={tickVal}>
              <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="var(--border-hairline)" strokeDasharray="3 3" />
              <text x={padL - 6} y={y + 4} textAnchor="end" fontSize={10} fill="var(--ink-muted)">
                {tickVal}
                {unit}
              </text>
            </g>
          );
        })}
        <path d={areaD} fill="var(--chart-blue-5)" opacity={0.22} />
        <path d={pathD} fill="none" stroke="var(--chart-blue-1)" strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round" />
        {pts.map((p, idx) => {
          const prevV = idx > 0 ? pts[idx - 1].v : null;
          const nextV = idx < pts.length - 1 ? pts[idx + 1].v : null;
          // Sparse zero-label anti-collision: suppress redundant interior 0 labels on dense 12-week series
          const isZeroRunInterior =
            pts.length >= 6 && p.v === 0 && idx > 0 && idx < pts.length - 1 && prevV === 0 && nextV === 0;
          const showXTick = pts.length <= 8 || idx === 0 || idx === pts.length - 1 || idx % 2 === 0;
          return (
            <g key={p.label}>
              <circle cx={p.x} cy={p.y} r={3.8} fill="var(--bg-canvas)" stroke="var(--chart-blue-1)" strokeWidth={2}>
                <title>
                  {hasDetails && p.denominator !== undefined
                    ? `${p.label} 当周：${p.numerator} / ${p.denominator} 条（${p.v}${unit}）`
                    : `${p.label}：${p.v}${unit}`}
                </title>
              </circle>
              {!isZeroRunInterior && (
                <text x={p.x} y={p.y - 8} textAnchor="middle" fontSize={10} fontWeight={600} fill="var(--chart-blue-6)">
                  {unit === '%' ? p.v.toFixed(1) : p.v}
                  {unit}
                </text>
              )}
              {showXTick && (
                <text x={p.x} y={height - 8} textAnchor="middle" fontSize={10} fill="var(--ink-muted)">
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
  ownLabel?: string;
  controlLabel?: string;
  unit?: string;
}> = ({
  series,
  showControl = true,
  title = '干预前后口碑走势',
  subtitle,
  ownLabel = '本品',
  controlLabel = '10 款竞品中位',
  unit = '',
}) => {
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const width = 580;
  const height = 226;
  const padL = 46;
  const padR = 26;
  const padT = 30;
  const padB = 38;
  const numericVals = series
    .flatMap((s) => (showControl ? [s.treatment, s.control] : [s.treatment]))
    .filter((v): v is number => v !== null && v !== undefined && Number.isFinite(v));
  const rawMin = numericVals.length ? Math.min(...numericVals) : 0;
  const rawMax = numericVals.length ? Math.max(...numericVals) : 60;
  let minV = 0;
  let maxV = 60;
  let step = 20;
  if (rawMin < 0) {
    // Signed range (e.g. NPS -100..+100): compute clean round ticks spanning negative to >= 0
    const spanRaw = Math.max(Math.max(0, rawMax) - rawMin, 40);
    step = spanRaw <= 60 ? 20 : spanRaw <= 110 ? 25 : 50;
    minV = Math.max(-100, Math.floor(rawMin / step) * step);
    maxV = Math.min(100, Math.max(0, Math.ceil(rawMax / step) * step));
    if (maxV - minV < step * 2) maxV = Math.min(100, minV + step * 3);
  } else if (rawMin >= 45 && rawMax <= 100) {
    // Adaptive zoom for high positive-rate curves (e.g. 60%-100%) to prevent flat-top visual distortion
    step = 10;
    minV = Math.max(0, Math.floor((rawMin - 10) / 10) * 10);
    maxV = Math.min(100, Math.max(minV + 20, Math.ceil(rawMax / 10) * 10));
  } else {
    // Non-negative range (% rates): lock Y-axis to clean 0-based round-10/20/25 ticks
    step = rawMax <= 30 ? 10 : rawMax <= 80 ? 20 : 25;
    minV = 0;
    maxV = Math.min(100, Math.max(step * 3, Math.ceil(rawMax / step) * step));
  }
  const ticks: number[] = [];
  for (let v = minV; v <= maxV; v += step) ticks.push(v);
  const span = Math.max(maxV - minV, 1);

  const mapX = (idx: number) => padL + (idx / Math.max(series.length - 1, 1)) * (width - padL - padR);
  const mapY = (val: number | null) =>
    val === null || val === undefined ? null : padT + (1 - (val - minV) / span) * (height - padT - padB);

  const tPts = series.map((s, i) => ({ x: mapX(i), y: mapY(s.treatment), ...s }));
  const cPts = series.map((s, i) => ({ x: mapX(i), y: mapY(s.control), ...s }));
  const interventionIdx = series.findIndex((s) => s.isIntervention);
  const interventionX = interventionIdx >= 0 ? mapX(interventionIdx) : null;
  const hasGaps = series.some((s) => s.treatment === null || (showControl && s.control === null));
  const hasSampleCounts = series.some((s) => s.ownSamples !== undefined);
  const hasSmallSampleWeek = series.some(
    (s) =>
      (s.ownSamples !== undefined && s.ownSamples > 0 && s.ownSamples < 5) ||
      (showControl &&
        (Boolean(s.controlSmallSample) ||
          (s.controlSamples !== undefined && s.controlSamples > 0 && s.controlSamples < 5)))
  );
  const hasPooledControlWeek = showControl && series.some((s) => Boolean(s.controlPooled));
  const hoveredPoint = hoveredIdx !== null ? series[hoveredIdx] : null;

  const tPath = segmentedPath(tPts);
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

  return (
    <ChartFrame title={title} subtitle={subtitle} table={{ caption: `${title}数据表`, columns, rows }}>
      <div className="row chart-legend" style={{ marginBottom: 8, flexWrap: 'wrap' }}>
        <span className="row" style={{ gap: 6 }}>
          <svg width="22" height="10" aria-hidden="true">
            <line x1="0" y1="5" x2="22" y2="5" stroke="var(--chart-blue-1)" strokeWidth="2.6" />
            <circle cx="11" cy="5" r="3.5" fill="var(--bg-canvas)" stroke="var(--chart-blue-1)" strokeWidth="2" />
          </svg>
          {ownLabel}（实线 · 圆点）
        </span>
        {showControl && (
          <span className="row" style={{ gap: 6 }}>
            <svg width="22" height="10" aria-hidden="true">
              <line x1="0" y1="5" x2="22" y2="5" stroke="var(--chart-comp-line)" strokeWidth="2" strokeDasharray="5 3" />
              <rect x="8" y="2" width="6" height="6" fill="var(--bg-canvas)" stroke="var(--chart-comp-line)" strokeWidth="1.6" />
            </svg>
            {controlLabel}（虚线 · 方点）
          </span>
        )}
        <span className="row" style={{ gap: 6 }}>
          <svg width="10" height="12" aria-hidden="true">
            <line x1="5" y1="0" x2="5" y2="12" stroke="var(--status-warning)" strokeWidth="2" strokeDasharray="3 2" />
          </svg>
          专家动作落地节点
        </span>
        {hasGaps && (
          <span style={{ color: 'var(--ink-muted)' }}>（空周按无样本留空，不插值补齐）</span>
        )}
        {hasSmallSampleWeek && (
          <span style={{ color: 'var(--status-warning)', fontWeight: 500 }} data-testid="effect-chart-small-sample-legend">
            {hasPooledControlWeek
              ? '（标注 * 为单周样本偏少或竞品周合算值，波动仅供参考）'
              : '（标注 * 为单周样本 < 5，波动仅供参考）'}
          </span>
        )}
      </div>
      <div style={{ position: 'relative' }} onMouseLeave={() => setHoveredIdx(null)}>
        {hoveredPoint && (
          <div
            role="tooltip"
            data-testid="effect-chart-tooltip"
            style={{
              position: 'absolute',
              top: 6,
              right: 8,
              zIndex: 4,
              background: 'var(--background)',
              border: '1px solid var(--border-card)',
              borderRadius: 'var(--radius-md)',
              padding: '8px 12px',
              fontSize: 'var(--text-xs)',
              color: 'var(--foreground)',
              boxShadow: 'var(--shadow-window)',
              fontVariantNumeric: 'tabular-nums',
              pointerEvents: 'none',
            }}
          >
            <div style={{ fontWeight: 700, marginBottom: 2 }}>
              {hoveredPoint.label}
              {hoveredPoint.isIntervention ? ' · 专家落地' : ''}
            </div>
            <div>
              {ownLabel}：{fmtCell(hoveredPoint.treatment, hoveredPoint.ownSamples)}
              {hoveredPoint.ownSamples !== undefined && hoveredPoint.ownSamples > 0 && hoveredPoint.ownSamples < 5 ? '（小样本）' : ''}
            </div>
            {showControl && (
              <div>
                {controlLabel}：{fmtCell(hoveredPoint.control, hoveredPoint.controlSamples)}
                {hoveredPoint.controlPooled
                  ? '（单周稀疏·竞品合算）'
                  : hoveredPoint.controlSmallSample ||
                      (hoveredPoint.controlSamples !== undefined &&
                        hoveredPoint.controlSamples > 0 &&
                        hoveredPoint.controlSamples < 5)
                    ? '（小样本）'
                    : ''}
              </div>
            )}
          </div>
        )}
      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: '100%', height: 'auto', display: 'block' }}
        role="img"
        aria-label={`${title}：${series
          .map((s) => `${s.label} ${ownLabel} ${fmtCell(s.treatment, s.ownSamples)}${showControl ? `，${controlLabel} ${fmtCell(s.control, s.controlSamples)}` : ''}${s.isIntervention ? '（专家落地）' : ''}`)
          .join('；')}`}
      >
        {ticks.map((val) => {
          const y = padT + (1 - (val - minV) / span) * (height - padT - padB);
          return (
            <g key={val}>
              <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="var(--border-hairline)" strokeDasharray={val === 0 ? undefined : '3 3'} />
              <text x={padL - 8} y={y + 4} textAnchor="end" fontSize={10} fill="var(--ink-muted)">
                {val}
                {unit}
              </text>
            </g>
          );
        })}
        {interventionX !== null && (
          <g>
            <line
              x1={interventionX}
              y1={padT}
              x2={interventionX}
              y2={height - padB}
              stroke="var(--status-warning)"
              strokeWidth={1.6}
              strokeDasharray="4 4"
            />
            <text x={interventionX + 4} y={padT + 10} fontSize={10} fontWeight={600} fill="var(--status-warning)">
              专家落地
            </text>
          </g>
        )}
        {showControl && cPath && (
          <>
            <path d={cPath} fill="none" stroke="var(--chart-comp-line)" strokeWidth={2} strokeDasharray="5 4" />
            {cPts.map((p, idx) => {
              if (p.y === null || p.control === null) return null;
              const tPt = tPts[idx];
              const ownY = tPt?.y;
              const placeBelow =
                ownY !== null && ownY !== undefined
                  ? p.y >= ownY
                  : p.y < padT + 14;
              const cLabelY = placeBelow
                ? Math.min(height - padB - 6, p.y + 14)
                : Math.max(12, p.y - 8);
              const isSmallCtrl =
                Boolean(p.controlSmallSample) ||
                (p.controlSamples !== undefined && p.controlSamples > 0 && p.controlSamples < 5);
              // Sparse 0-axis anti-collision: hide interior redundant 0% control labels (especially if own is also 0%)
              const prevC = idx > 0 ? cPts[idx - 1].control : null;
              const nextC = idx < cPts.length - 1 ? cPts[idx + 1].control : null;
              const hideZeroCtrlLabel =
                p.control === 0 &&
                ((tPt?.treatment === 0 && Math.abs((ownY ?? -99) - p.y) < 16) ||
                  (idx > 0 && idx < cPts.length - 1 && prevC === 0 && nextC === 0));
              return (
                <g key={`c-${p.label}`} opacity={isSmallCtrl ? 0.58 : 1}>
                  <rect
                    x={p.x - 3.5}
                    y={p.y - 3.5}
                    width={7}
                    height={7}
                    fill="var(--bg-canvas)"
                    stroke={isSmallCtrl ? 'var(--ink-muted)' : 'var(--chart-comp-line)'}
                    strokeWidth={1.6}
                    strokeDasharray={isSmallCtrl ? '2 1' : undefined}
                  >
                    <title>{`${p.label} ${controlLabel}：${fmtCell(p.control, p.controlSamples)}${p.controlPooled ? '（单周稀疏·竞品合算）' : isSmallCtrl ? '（单周样本偏少，仅供参考）' : ''}`}</title>
                  </rect>
                  {!hideZeroCtrlLabel && (
                    <text
                      x={p.x}
                      y={cLabelY}
                      textAnchor="middle"
                      fontSize={9}
                      fontWeight={500}
                      fill={isSmallCtrl ? 'var(--status-warning)' : 'var(--ink-muted)'}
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
        {tPath && (
          <path d={tPath} fill="none" stroke="var(--chart-blue-1)" strokeWidth={2.6} strokeLinecap="round" strokeLinejoin="round" />
        )}
        {tPts.map((p, idx) => {
          // Place treatment label below point if control point sits right above it (prevents overlap like on 11/26)
          const cPt = cPts[idx];
          const labelBelow =
            p.y !== null &&
            showControl &&
            cPt?.y !== null &&
            cPt.y < p.y &&
            Math.abs(p.y - cPt.y) < 22 &&
            p.y < height - padB - 24;
          const labelY = p.y !== null ? (labelBelow ? p.y + 16 : Math.max(12, p.y - 10)) : height - padB - 8;
          const isSmallOwn = p.ownSamples !== undefined && p.ownSamples > 0 && p.ownSamples < 5;
          // Sparse 0-axis anti-collision for treatment series: keep first, last, non-zero, and transition neighbors
          const prevT = idx > 0 ? tPts[idx - 1].treatment : null;
          const nextT = idx < tPts.length - 1 ? tPts[idx + 1].treatment : null;
          const hideZeroOwnLabel =
            p.treatment === 0 && idx > 0 && idx < tPts.length - 1 && prevT === 0 && nextT === 0;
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
                    r={hoveredIdx === idx ? 5.5 : 4}
                    fill={isSmallOwn ? 'var(--bg-canvas)' : 'var(--chart-blue-1)'}
                    fillOpacity={isSmallOwn ? 1 : 0.2}
                    stroke={isSmallOwn ? 'var(--ink-muted)' : 'var(--chart-blue-1)'}
                    strokeWidth={2}
                    strokeDasharray={isSmallOwn ? '2 1' : undefined}
                    opacity={isSmallOwn ? 0.5 : 1}
                  >
                    <title>{`${p.label} ${ownLabel}：${fmtCell(p.treatment, p.ownSamples)}${isSmallOwn ? '（单周样本 < 5，仅供参考）' : ''}`}</title>
                  </circle>
                  <circle
                    cx={p.x}
                    cy={p.y}
                    r={14}
                    fill="transparent"
                    style={{ cursor: 'pointer' }}
                    data-testid={`effect-chart-point-${idx}`}
                    onMouseEnter={() => setHoveredIdx(idx)}
                  >
                    <title>{`${p.label} ${ownLabel}：${fmtCell(p.treatment, p.ownSamples)}${showControl ? `；${controlLabel}：${fmtCell(p.control, p.controlSamples)}` : ''}`}</title>
                  </circle>
                  {!hideZeroOwnLabel && (
                    <text
                      x={p.x}
                      y={labelY}
                      textAnchor="middle"
                      fontSize={10}
                      fontWeight={isSmallOwn ? 500 : 700}
                      fill={isSmallOwn ? 'var(--ink-muted)' : 'var(--chart-blue-6)'}
                      opacity={isSmallOwn ? 0.65 : 1}
                    >
                      {fmtVal(p.treatment!)}
                      {unit}
                      {isSmallOwn ? '*' : ''}
                    </text>
                  )}
                </>
              ) : (
                <text x={p.x} y={height - padB - 8} textAnchor="middle" fontSize={9} fill="var(--ink-muted)">
                  无样本
                </text>
              )}
              <text x={p.x} y={height - 18} textAnchor="middle" fontSize={10} fill="var(--ink-muted)">
                {p.label}
              </text>
              {hasSampleCounts && (
                <text
                  x={p.x}
                  y={height - 6}
                  textAnchor="middle"
                  fontSize={9}
                  fill={isSmallOwn ? 'var(--status-warning)' : 'var(--ink-muted)'}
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
