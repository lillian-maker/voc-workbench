// Computes WCAG 2.x contrast ratios for the colour pairs the interface actually uses,
// reading values from src/styles/tokens.css. Exits 1 if any pair is below its AA threshold.
// Run: node scripts/contrast_check.mjs
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const css = fs.readFileSync(path.join(root, 'src/styles/tokens.css'), 'utf8');

const tokens = {};
for (const m of css.matchAll(/--([\w-]+):\s*([^;]+);/g)) tokens[m[1]] = m[2].trim();

function resolve(name) {
  let v = tokens[name];
  for (let i = 0; v && v.startsWith('var(') && i < 5; i += 1) v = tokens[v.slice(6, -1)];
  if (!v || !/^#[0-9a-f]{6}$/i.test(v)) throw new Error(`token --${name} is not a 6-digit hex colour: ${v}`);
  return v;
}

function luminance(hex) {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const [r, g, b] = c.map((x) => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function ratio(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// [foreground token, background token, minimum ratio, where it is used]
const TEXT = 4.5;
const UI = 3.0;
const PAIRS = [
  ['ink-primary', 'bg-canvas', TEXT, '正文'],
  ['ink-secondary', 'bg-surface', TEXT, '卡片内说明文字'],
  ['ink-muted', 'bg-canvas', TEXT, '辅助文字（白底）'],
  ['ink-muted', 'bg-surface', TEXT, '辅助文字（浅灰卡片）'],
  ['ink-muted', 'bg-surface-hover', TEXT, '辅助文字（悬停行/表头）'],
  ['ink-muted', 'bg-subtle-blue', TEXT, '辅助文字（选中浅蓝底）'],
  ['ink-subtle', 'bg-canvas', TEXT, '输入框占位文字'],
  ['brand-primary', 'bg-canvas', TEXT, '链接与主色文字'],
  ['brand-primary', 'bg-subtle-blue', TEXT, '导航选中项'],
  ['ink-inverse', 'brand-primary', TEXT, '主按钮文字'],
  ['ink-inverse', 'brand-primary-hover', TEXT, '主按钮悬停文字'],
  ['chart-blue-2', 'bg-surface', TEXT, '进行中状态文字'],
  ['chart-blue-6', 'bg-subtle-blue', TEXT, '矩阵数据格文字'],
  ['status-danger', 'bg-canvas', TEXT, '危险文字（白底）'],
  ['status-danger', 'status-danger-bg', TEXT, '危险标签/错误条'],
  ['status-warning', 'bg-canvas', TEXT, '警示文字（白底）'],
  ['status-warning', 'status-warning-bg', TEXT, '警示标签/过期条'],
  ['status-success', 'bg-canvas', TEXT, '成功文字（白底）'],
  ['status-success', 'status-success-bg', TEXT, '成功标签'],
  ['status-info', 'status-info-bg', TEXT, '信息标签/计算中'],
  ['border-focus', 'bg-canvas', UI, '2px 焦点环'],
  ['border-control', 'bg-canvas', UI, '输入框/下拉框描边'],
  ['chart-blue-1', 'bg-canvas', UI, '图表主线/重点柱'],
  ['chart-blue-3', 'bg-canvas', UI, '图表对照虚线/普通柱'],
  ['chart-comp-line', 'bg-canvas', UI, '图表竞品对照虚线'],
  ['chart-blue-2', 'bg-surface-hover', UI, '进度条'],
  ['status-warning', 'bg-canvas', UI, '图表事件竖线'],
];

let failed = 0;
const rows = PAIRS.map(([fg, bg, min, use]) => {
  const r = ratio(resolve(fg), resolve(bg));
  const ok = r >= min;
  if (!ok) failed += 1;
  return { 前景: `--${fg} ${resolve(fg)}`, 背景: `--${bg} ${resolve(bg)}`, 比值: r.toFixed(2), 要求: min, 结果: ok ? '通过' : '不通过', 用途: use };
});
console.table(rows);
if (failed) {
  console.error(`FAILED: ${failed} colour pair(s) below WCAG AA.`);
  process.exit(1);
}
console.log(`PASSED: all ${rows.length} colour pairs meet WCAG AA.`);
