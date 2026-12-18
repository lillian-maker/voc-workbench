import { SliceFilters } from './client';

/** Parse query params from the current hash URL (e.g. `#/products/prod_ws_01?country=DE&window_days=30`). */
export function parseHashSearchParams(hashStr?: string): URLSearchParams {
  const raw = (hashStr ?? (typeof window !== 'undefined' ? window.location.hash : '')).replace(/^#/, '');
  const idx = raw.indexOf('?');
  return new URLSearchParams(idx >= 0 ? raw.slice(idx + 1) : '');
}

/** Extract SliceFilters from hash query params. */
export function parseSliceFiltersFromHash(hashStr?: string): SliceFilters {
  const sp = parseHashSearchParams(hashStr);
  const rawWin = sp.get('window_days');
  const win = rawWin && /^\d+$/.test(rawWin) ? Number(rawWin) : null;
  const country = sp.get('country') || null;
  const sourceDomain = sp.get('source_domain') || null;
  const includeVine = sp.get('include_vine') === '1' || sp.get('include_vine') === 'true';
  return {
    window_days: win && win > 0 ? win : null,
    country,
    source_domain: sourceDomain,
    include_vine: includeVine,
  };
}

/** Append active slice filters + optional extra params to a clean hash path (omits empty/default params). */
export function buildRouteWithContext(
  path: string,
  filters?: SliceFilters,
  extras?: Record<string, string | number | null | undefined>
): string {
  const sp = new URLSearchParams();
  if (extras) {
    for (const [k, v] of Object.entries(extras)) {
      if (v !== undefined && v !== null && String(v).trim() !== '') {
        sp.set(k, String(v).trim());
      }
    }
  }
  if (filters) {
    if (filters.window_days && filters.window_days > 0) sp.set('window_days', String(filters.window_days));
    if (filters.country) sp.set('country', filters.country);
    if (filters.source_domain) sp.set('source_domain', filters.source_domain);
    if (filters.include_vine) sp.set('include_vine', '1');
  }
  const qs = sp.toString();
  return qs ? `${path}?${qs}` : path;
}
