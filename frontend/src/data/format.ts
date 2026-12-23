/** One formatter per metric so every page prints the same number the same way. */
export const fmtNps = (n: number | null) => (n === null ? '—' : `${n > 0 ? '+' : ''}${n.toFixed(1)}`);

/**
 * Format backend UTC timestamps (e.g. SQLite `2026-12-23 08:00:02` or ISO `...Z`)
 * strictly in the user's local browser timezone as `YYYY-MM-DD HH:mm` (or `MM-DD HH:mm`).
 */
export function formatLocalDateTime(ts?: string | null, opts?: { short?: boolean }): string {
  if (!ts) return '';
  const trimmed = ts.trim();
  if (!trimmed) return '';
  let iso = trimmed;
  if (/^\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}/.test(trimmed)) {
    iso = `${trimmed.replace(' ', 'T')}Z`;
  } else if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(trimmed) && !/[zZ]|[+-]\d{2}:?\d{2}$/.test(trimmed)) {
    iso = `${trimmed}Z`;
  }
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) {
    const raw = trimmed.replace('T', ' ');
    return opts?.short ? raw.slice(5, 16) : raw.slice(0, 16);
  }
  const pad = (v: number) => String(v).padStart(2, '0');
  const full = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  return opts?.short ? full.slice(5) : full;
}

