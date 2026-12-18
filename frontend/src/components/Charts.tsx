import React, { useId, useState } from 'react';

export interface BarDatum {
  label: string;
  value: number;
  displayValue?: string;
  highlight?: boolean;
}

interface DataTableSpec {
  caption: string;
  columns: string[];
  rows: (string | number)[][];
}

/** Wraps a chart with a "查看数据" switch that replaces the graphic with an equivalent table. */
const ChartFrame: React.FC<{ title?: string; table: DataTableSpec; children: React.ReactNode }> = ({
  title,
  table,
  children,
}) => {
  const [showTable, setShowTable] = useState(false);
  const regionId = useId();
  return (
    <div className="chart-frame">
      <div className="chart-frame-head">
        {title ? <div className="chart-title">{title}</div> : <span />}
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
  data: BarDatum[];
  maxVal?: number;
}> = ({ title, data, maxVal }) => {
  const max = maxVal ?? Math.max(...data.map((d) => d.value), 1);
  const rowH = 34;
  const height = data.length * rowH + 16;
  const label = title || '横向柱状图';
  const hatchId = `bar-hatch-${useId().replace(/:/g, '')}`;

  return (
    <ChartFrame
      title={title}
      table={{
        caption: label,
        columns: ['项目', '数值'],
        rows: data.map((d) => [d.highlight ? `${d.label}（重点）` : d.label, d.displayValue ?? `${d.value}%`]),
      }}
    >
      <svg
        viewBox={`0 0 520 ${height}`}
        style={{ width: '100%', height: 'auto', display: 'block' }}
        role="img"
        aria-label={`${label}：${data.map((d) => `${d.label} ${d.displayValue ?? `${d.value}%`}`).join('；')}`}
      >
        {data.map((d, idx) => {
          const y = idx * rowH + 8;
          const barW = Math.max(4, (d.value / max) * 280);
          const fill = d.highlight ? 'var(--chart-blue-1)' : 'var(--chart-blue-3)';
          return (
            <g key={d.label} transform={`translate(0, ${y})`}>
              <text x={0} y={16} fontSize={12} fill="var(--ink-secondary)" fontWeight={d.highlight ? 700 : 500}>
                {d.highlight ? '▶ ' : ''}
                {d.label.length > 13 ? `${d.label.slice(0, 12)}…` : d.label}
              </text>
              <rect x={148} y={4} width={280} height={16} rx={4} fill="var(--bg-surface-hover)" />
              <rect
                x={148}
                y={4}
                width={barW}
                height={16}
                rx={4}
                fill={fill}
                stroke={d.highlight ? 'var(--chart-blue-6)' : 'none'}
                strokeWidth={d.highlight ? 1.5 : 0}
              />
              {!d.highlight && (
                // Diagonal hatching gives non-highlighted bars a pattern, so emphasis does not rely on colour alone.
                <rect x={148} y={4} width={barW} height={16} rx={4} fill={`url(#${hatchId})`} />
              )}
              <text x={438} y={16} fontSize={12} fontWeight={600} fill="var(--ink-primary)">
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

export const TrendLineChart: React.FC<{
  title?: string;
  labels: string[];
  values: number[];
  unit?: string;
}> = ({ title, labels, values, unit = '' }) => {
  const width = 460;
  const height = 160;
  const padL = 36;
  const padR = 18;
  const padT = 18;
  const padB = 28;
  const minV = Math.min(...values) - 5;
  const maxV = Math.max(...values) + 5;
  const span = Math.max(maxV - minV, 1);
  const label = title || '趋势折线图';

  const pts = values.map((v, i) => {
    const x = padL + (i / Math.max(values.length - 1, 1)) * (width - padL - padR);
    const y = padT + (1 - (v - minV) / span) * (height - padT - padB);
    return { x, y, v, label: labels[i] };
  });

  const pathD = pts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');
  const areaD = `${pathD} L ${pts[pts.length - 1].x.toFixed(1)} ${height - padB} L ${pts[0].x.toFixed(1)} ${height - padB} Z`;

  return (
    <ChartFrame
      title={title}
      table={{ caption: label, columns: ['时间', '数值'], rows: pts.map((p) => [p.label, `${p.v}${unit}`]) }}
    >
      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: '100%', height: 'auto', display: 'block' }}
        role="img"
        aria-label={`${label}：${pts.map((p) => `${p.label} ${p.v}${unit}`).join('；')}`}
      >
        {[0, 0.5, 1].map((t) => {
          const y = padT + t * (height - padT - padB);
          const val = Math.round(maxV - t * span);
          return (
            <g key={t}>
              <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="var(--border-hairline)" strokeDasharray="3 3" />
              <text x={padL - 6} y={y + 4} textAnchor="end" fontSize={10} fill="var(--ink-muted)">
                {val}
              </text>
            </g>
          );
        })}
        <path d={areaD} fill="var(--chart-blue-5)" opacity={0.22} />
        <path d={pathD} fill="none" stroke="var(--chart-blue-1)" strokeWidth={2.5} strokeLinecap="round" strokeLinejoin="round" />
        {pts.map((p) => (
          <g key={p.label}>
            <circle cx={p.x} cy={p.y} r={3.8} fill="var(--bg-canvas)" stroke="var(--chart-blue-1)" strokeWidth={2} />
            <text x={p.x} y={p.y - 8} textAnchor="middle" fontSize={10} fontWeight={600} fill="var(--chart-blue-6)">
              {p.v}
              {unit}
            </text>
            <text x={p.x} y={height - 8} textAnchor="middle" fontSize={10} fill="var(--ink-muted)">
              {p.label}
            </text>
          </g>
        ))}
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
  series: { label: string; treatment: number | null; control: number | null; isIntervention?: boolean }[];
  showControl?: boolean;
  title?: string;
  ownLabel?: string;
  controlLabel?: string;
  unit?: string;
}> = ({
  series,
  showControl = true,
  title = '干预前后口碑走势',
  ownLabel = '本品',
  controlLabel = '同品类对照基线',
  unit = '',
}) => {
  const width = 560;
  const height = 200;
  const padL = 42;
  const padR = 20;
  const padT = 24;
  const padB = 30;
  const numericVals = series
    .flatMap((s) => (showControl ? [s.treatment, s.control] : [s.treatment]))
    .filter((v): v is number => v !== null && v !== undefined && Number.isFinite(v));
  const rawMin = numericVals.length ? Math.min(...numericVals) : 0;
  const rawMax = numericVals.length ? Math.max(...numericVals) : 100;
  const minV = Math.max(0, rawMin - 6);
  const maxV = Math.min(100, Math.max(rawMax + 6, minV + 10));
  const span = Math.max(maxV - minV, 1);

  const mapX = (idx: number) => padL + (idx / Math.max(series.length - 1, 1)) * (width - padL - padR);
  const mapY = (val: number | null) =>
    val === null || val === undefined ? null : padT + (1 - (val - minV) / span) * (height - padT - padB);

  const tPts = series.map((s, i) => ({ x: mapX(i), y: mapY(s.treatment), ...s }));
  const cPts = series.map((s, i) => ({ x: mapX(i), y: mapY(s.control), ...s }));
  const interventionIdx = series.findIndex((s) => s.isIntervention);
  const interventionX = interventionIdx >= 0 ? mapX(interventionIdx) : null;
  const hasGaps = series.some((s) => s.treatment === null || (showControl && s.control === null));

  const tPath = segmentedPath(tPts);
  const cPath = segmentedPath(cPts);

  const fmtCell = (v: number | null) => (v === null || v === undefined ? '无样本' : `${v}${unit}`);
  const columns = showControl ? ['时间点', ownLabel, controlLabel, '备注'] : ['时间点', ownLabel, '备注'];
  const rows = series.map((s) =>
    showControl
      ? [s.label, fmtCell(s.treatment), fmtCell(s.control), s.isIntervention ? '专家动作落地' : '']
      : [s.label, fmtCell(s.treatment), s.isIntervention ? '专家动作落地' : '']
  );

  return (
    <ChartFrame title={title} table={{ caption: `${title}数据表`, columns, rows }}>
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
              <line x1="0" y1="5" x2="22" y2="5" stroke="var(--chart-blue-3)" strokeWidth="2" strokeDasharray="5 3" />
              <rect x="8" y="2" width="6" height="6" fill="var(--bg-canvas)" stroke="var(--chart-blue-3)" strokeWidth="1.6" />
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
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        style={{ width: '100%', height: 'auto', display: 'block' }}
        role="img"
        aria-label={`${title}：${series
          .map((s) => `${s.label} ${ownLabel} ${fmtCell(s.treatment)}${showControl ? `，${controlLabel} ${fmtCell(s.control)}` : ''}${s.isIntervention ? '（专家落地）' : ''}`)
          .join('；')}`}
      >
        {[0, 0.5, 1].map((t) => {
          const y = padT + t * (height - padT - padB);
          const val = Math.round(maxV - t * span);
          return (
            <g key={t}>
              <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="var(--border-hairline)" />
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
            <path d={cPath} fill="none" stroke="var(--chart-blue-3)" strokeWidth={2} strokeDasharray="5 4" />
            {cPts.map((p) =>
              p.y === null ? null : (
                <rect
                  key={`c-${p.label}`}
                  x={p.x - 3.5}
                  y={p.y - 3.5}
                  width={7}
                  height={7}
                  fill="var(--bg-canvas)"
                  stroke="var(--chart-blue-3)"
                  strokeWidth={1.6}
                />
              )
            )}
          </>
        )}
        {tPath && (
          <path d={tPath} fill="none" stroke="var(--chart-blue-1)" strokeWidth={2.6} strokeLinecap="round" strokeLinejoin="round" />
        )}
        {tPts.map((p) => (
          <g key={p.label}>
            {p.y !== null ? (
              <>
                <circle cx={p.x} cy={p.y} r={4} fill="var(--bg-canvas)" stroke="var(--chart-blue-1)" strokeWidth={2} />
                <text x={p.x} y={p.y - 8} textAnchor="middle" fontSize={10} fontWeight={700} fill="var(--chart-blue-6)">
                  {p.treatment}
                  {unit}
                </text>
              </>
            ) : (
              <text x={p.x} y={height - padB - 6} textAnchor="middle" fontSize={9} fill="var(--ink-muted)">
                无样本
              </text>
            )}
            <text x={p.x} y={height - 8} textAnchor="middle" fontSize={11} fill="var(--ink-muted)">
              {p.label}
            </text>
          </g>
        ))}
      </svg>
    </ChartFrame>
  );
};
