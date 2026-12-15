import React from 'react';

export interface BarDatum {
  label: string;
  value: number;
  displayValue?: string;
  highlight?: boolean;
}

export const HorizontalBarChart: React.FC<{
  title?: string;
  data: BarDatum[];
  maxVal?: number;
}> = ({ title, data, maxVal }) => {
  const max = maxVal ?? Math.max(...data.map((d) => d.value), 1);
  const rowH = 34;
  const height = data.length * rowH + 16;

  return (
    <div>
      {title && (
        <div style={{ fontSize: 'var(--text-sm)', fontWeight: 600, marginBottom: 8, color: 'var(--ink-primary)' }}>
          {title}
        </div>
      )}
      <svg
        viewBox={`0 0 520 ${height}`}
        style={{ width: '100%', height: 'auto', display: 'block' }}
        role="img"
        aria-label={title || '横向柱状图'}
      >
        {data.map((d, idx) => {
          const y = idx * rowH + 8;
          const barW = Math.max(4, (d.value / max) * 280);
          const fill = d.highlight
            ? 'var(--chart-blue-1)'
            : idx % 2 === 0
              ? 'var(--chart-blue-3)'
              : 'var(--chart-blue-4)';
          return (
            <g key={d.label} transform={`translate(0, ${y})`}>
              <text
                x={0}
                y={16}
                fontSize={12}
                fill="var(--ink-secondary)"
                fontWeight={d.highlight ? 700 : 500}
              >
                {d.label.length > 14 ? `${d.label.slice(0, 13)}…` : d.label}
              </text>
              <rect
                x={148}
                y={4}
                width={280}
                height={16}
                rx={4}
                fill="var(--bg-surface-hover)"
              />
              <rect x={148} y={4} width={barW} height={16} rx={4} fill={fill} />
              <text
                x={438}
                y={16}
                fontSize={12}
                fontWeight={600}
                fill="var(--ink-primary)"
              >
                {d.displayValue ?? `${d.value}%`}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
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

  const pts = values.map((v, i) => {
    const x = padL + (i / Math.max(values.length - 1, 1)) * (width - padL - padR);
    const y = padT + (1 - (v - minV) / span) * (height - padT - padB);
    return { x, y, v, label: labels[i] };
  });

  const pathD = pts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');
  const areaD = `${pathD} L ${pts[pts.length - 1].x.toFixed(1)} ${height - padB} L ${pts[0].x.toFixed(1)} ${height - padB} Z`;

  return (
    <div>
      {title && (
        <div style={{ fontSize: 'var(--text-sm)', fontWeight: 600, marginBottom: 8, color: 'var(--ink-primary)' }}>
          {title}
        </div>
      )}
      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: '100%', height: 'auto', display: 'block' }} role="img" aria-label={title || '趋势折线图'}>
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
    </div>
  );
};

export const BeforeAfterEffectChart: React.FC<{
  series: { label: string; treatment: number; control: number; isIntervention?: boolean }[];
  showControl?: boolean;
}> = ({ series, showControl = true }) => {
  const width = 560;
  const height = 200;
  const padL = 40;
  const padR = 20;
  const padT = 24;
  const padB = 30;
  const allVals = series.flatMap((s) => (showControl ? [s.treatment, s.control] : [s.treatment]));
  const minV = Math.min(...allVals) - 6;
  const maxV = Math.max(...allVals) + 6;
  const span = Math.max(maxV - minV, 1);

  const mapPt = (val: number, idx: number) => ({
    x: padL + (idx / Math.max(series.length - 1, 1)) * (width - padL - padR),
    y: padT + (1 - (val - minV) / span) * (height - padT - padB),
  });

  const tPts = series.map((s, i) => ({ ...mapPt(s.treatment, i), ...s }));
  const cPts = series.map((s, i) => ({ ...mapPt(s.control, i), ...s }));
  const interventionIdx = series.findIndex((s) => s.isIntervention);
  const interventionX = interventionIdx >= 0 ? tPts[interventionIdx].x : null;

  const tPath = tPts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');
  const cPath = cPts.map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(' ');

  return (
    <div>
      <div className="row" style={{ marginBottom: 8, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
        <span className="row" style={{ gap: 6 }}>
          <span style={{ width: 12, height: 3, background: 'var(--chart-blue-1)', display: 'inline-block' }} />
          本品口碑指数
        </span>
        {showControl && (
          <span className="row" style={{ gap: 6 }}>
            <span style={{ width: 12, height: 2, background: 'var(--chart-blue-4)', display: 'inline-block', borderTop: '1px dashed var(--chart-blue-4)' }} />
            同品类对照基线
          </span>
        )}
        <span className="row" style={{ gap: 6 }}>
          <span style={{ width: 10, height: 10, borderLeft: '2px dashed var(--status-warning)', display: 'inline-block' }} />
          专家动作落地节点
        </span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: '100%', height: 'auto', display: 'block' }} role="img" aria-label="干预前后效果对比图">
        {[0, 0.5, 1].map((t) => {
          const y = padT + t * (height - padT - padB);
          const val = Math.round(maxV - t * span);
          return (
            <g key={t}>
              <line x1={padL} y1={y} x2={width - padR} y2={y} stroke="var(--border-hairline)" />
              <text x={padL - 8} y={y + 4} textAnchor="end" fontSize={10} fill="var(--ink-muted)">
                {val}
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
        {showControl && (
          <path d={cPath} fill="none" stroke="var(--chart-blue-4)" strokeWidth={2} strokeDasharray="5 4" />
        )}
        <path d={tPath} fill="none" stroke="var(--chart-blue-1)" strokeWidth={2.6} strokeLinecap="round" strokeLinejoin="round" />
        {tPts.map((p) => (
          <g key={p.label}>
            <circle cx={p.x} cy={p.y} r={4} fill="var(--bg-canvas)" stroke="var(--chart-blue-1)" strokeWidth={2} />
            <text x={p.x} y={p.y - 8} textAnchor="middle" fontSize={10} fontWeight={700} fill="var(--chart-blue-6)">
              {p.treatment}
            </text>
            <text x={p.x} y={height - 8} textAnchor="middle" fontSize={11} fill="var(--ink-muted)">
              {p.label}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
};
