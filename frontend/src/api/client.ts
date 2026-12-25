import { handleUnauthorized, sessionToken } from './session';
import { isHiddenCalibratedPreviewActive } from '../config/workbenchConfig';

export type DataMode = 'real_only' | 'calibrated_debug';

export function getActiveDataMode(): DataMode {
  return isHiddenCalibratedPreviewActive() ? 'calibrated_debug' : 'real_only';
}

function withDataModeQuery(path: string): string {
  if (!isHiddenCalibratedPreviewActive()) return path;
  if (!path.startsWith('/api/v1/workbench/')) return path;
  if (path.includes('debug_preview=')) return path;
  return `${path}${path.includes('?') ? '&' : '?'}debug_preview=calibrated`;
}

export const PUBLIC_SOURCE_DOMAINS = new Set(['review', 'social', 'qa', 'ai_visibility']);

export function isPrivateSourceDomain(domain?: string | null): boolean {
  if (!domain) return false;
  return !PUBLIC_SOURCE_DOMAINS.has(domain.toLowerCase());
}

export interface DataLineageDataset {
  dataset_code?: string;
  label_cn: string;
  rows: number;
  source_category: 'calibrated_derived' | 'empirical_real';
  domains: string[];
}

export interface DataLineageMeta {
  has_calibrated_derived: boolean;
  active_mode: DataMode | 'full';
  debug_preview_active?: boolean;
  production_mode?: boolean;
  calibrated_domains: string[];
  calibrated_codes?: string[];
  calibrated_datasets: DataLineageDataset[];
  real_datasets: DataLineageDataset[];
  empirical_voices_count: number;
  calibrated_voices_count: number;
  notice_cn: string | null;
}

export interface ExtendedLogisticsScenario {
  connected: boolean;
  is_calibrated: boolean;
  fulfillment_count: number;
  defect_count: number;
  batch_count: number;
  top_issue: string | null;
  headline: string;
  detail: string;
}

export interface ExtendedQaScenario {
  connected: boolean;
  is_calibrated: boolean;
  total_questions: number;
  public_qa_count: number;
  pre_purchase_ticket_count: number;
  headline: string;
  detail: string;
}

export interface ExtendedAiPlatformRate {
  platform: string;
  label: string;
  mentioned: number;
  total: number;
  rate_pct: number;
}

export interface ExtendedAiVisibilityScenario {
  connected: boolean;
  is_calibrated: boolean;
  total_runs: number;
  mentioned_units: number;
  total_units: number;
  visibility_rate_pct: number | null;
  platforms: ExtendedAiPlatformRate[];
  headline: string;
  detail: string;
}

export interface ExtendedScenariosMeta {
  logistics: ExtendedLogisticsScenario;
  qa: ExtendedQaScenario;
  ai_visibility: ExtendedAiVisibilityScenario;
  any_connected: boolean;
}

export interface CountryComparisonRow {
  country_code: string;
  samples: number;
  avg_rating: number | null;
  negative_rate_pct: number | null;
  small_sample?: boolean;
  sample_note_cn?: string | null;
  top_positive_theme: string | null;
  top_positive_count: number;
  top_negative_theme: string | null;
  top_negative_count: number;
}

export interface ListingDiagnosticCell {
  country_code: string;
  selling_point_key: string;
  selling_point_label: string;
  selling_point_cn?: string;
  theme_id: string;
  mentions: number;
  negative_mentions?: number;
  positive_mentions?: number;
  total_reviews: number;
  mention_rate_pct: number;
  positive_rate_pct: number;
  negative_rate_pct: number;
  listing_prominence: number;
  handoff_target: string;
}

export interface ListingDiagnosticsMeta {
  available: boolean;
  over_promises: ListingDiagnosticCell[];
  listing_gaps: ListingDiagnosticCell[];
  is_calibrated: boolean;
  source_note_cn?: string | null;
}

export interface BatchAnomalyRow {
  batch_id: string;
  production_date: string;
  factory_name: string;
  quantity: number;
  defect_count: number;
  observed_total: number;
  defect_rate_pct: number;
  relative_risk_rr: number;
  p_value?: number | null;
  flagged: boolean;
  status_cn: string;
}

export interface BatchAnomaliesMeta {
  available: boolean;
  batches: BatchAnomalyRow[];
  flagged_count: number;
  is_calibrated: boolean;
}

export interface LogisticsMatrixRow {
  country_code: string;
  carrier: string;
  issue_category: string;
  count: number;
  share_pct: number;
  sample_quote: string;
  latest_date: string;
}

export interface LogisticsMatrixMeta {
  available: boolean;
  rows: LogisticsMatrixRow[];
  total_records: number;
  defect_records?: number;
  is_calibrated: boolean;
}

export interface SurveyNpsMeta {
  samples: number;
  promoters: number;
  passives: number;
  detractors: number;
  survey_nps_score: number;
  calibrated_nps_score: number;
  calibrated_ci: [number, number];
  formula_note?: string;
  is_calibrated: boolean;
}

export interface FinancialLossThemeItem {
  theme_id: string;
  theme_name: string;
  return_mentions: number;
  estimated_loss: number;
}

export interface FinancialLossMeta {
  currency: string;
  unit_cost: number;
  return_handling_cost: number;
  warranty_cost: number;
  return_cases: number;
  warranty_est_cases: number;
  estimated_total_loss: number;
  formula_note: string;
  by_theme: FinancialLossThemeItem[];
  is_calibrated: boolean;
}

export interface AdSearchTermItem {
  search_term: string;
  impressions: number;
  clicks: number;
  cost: number;
  purchases: number;
  sales: number;
  currency: string;
  ctr_pct: number;
  cvr_pct: number;
  acos_pct: number | null;
  linked_theme_id: string | null;
  linked_theme_name: string | null;
  linked_negative_count: number;
  is_generic_term?: boolean;
}

export interface AdsPainCrossMeta {
  available: boolean;
  total_rows: number;
  unique_terms?: number;
  total_spend: number;
  total_sales: number;
  overall_acos_pct: number | null;
  leak_terms: AdSearchTermItem[];
  top_converting_terms: AdSearchTermItem[];
  is_calibrated: boolean;
}

export interface ProductExtendedDiagnostics {
  country_comparison: CountryComparisonRow[];
  listing_diagnostics: ListingDiagnosticsMeta;
  batch_anomalies: BatchAnomaliesMeta;
  logistics_matrix: LogisticsMatrixMeta;
  survey_nps: SurveyNpsMeta | null;
  financial_loss: FinancialLossMeta | null;
  ads_pain_cross: AdsPainCrossMeta;
}

export type HandoffItemType = 'risk' | 'improve' | 'logistics' | 'action';

export interface HandoffPayload {
  product_id: string;
  title: string;
  severity: string;
  item_type?: HandoffItemType;
  theme_id?: string;
  confirmed_cause_note?: string;
  selected_quote_ids?: string[];
  expert_name?: string;
  force_duplicate?: boolean;
  duplicate_reason?: string;
}

export interface SavedReportSnippet {
  id: string;
  title: string;
  summary: string;
  scope: string;
  sampleCount: number;
  createdAt: string;
}

export interface ActiveActionSummary {
  action_id: string;
  status: string;
  status_cn: string;
  created_at: string;
  launched_at?: string | null;
  title: string;
}

export interface BaselineSnapshot {
  snapshot_id: string;
  action_id: string;
  product_id: string;
  theme_id: string | null;
  baseline_rate_pct: number | null;
  baseline_avg_rating: number | null;
  baseline_samples: number;
  baseline_public_rate_pct?: number | null;
  baseline_public_numerator?: number | null;
  baseline_public_samples?: number | null;
  baseline_all_channel_rate_pct?: number | null;
  baseline_all_channel_numerator?: number | null;
  baseline_all_channel_samples?: number | null;
  quote_ids?: string[];
  confirmed_cause_note?: string | null;
}

export interface HandoffResponse {
  action_id: string;
  app_task_id: string;
  status_cn: string;
  sla_due_at?: string;
  baseline_snapshot?: BaselineSnapshot;
}

export interface QueryQuote {
  voice_id: string;
  product_id: string;
  source_domain: string;
  source_lang?: string | null;
  country_code?: string | null;
  occurred_at?: string | null;
  rating: number | null;
  content_redacted: string;
  translated_zh?: string | null;
  theme_id?: string | null;
  theme_name?: string | null;
  theme_name_raw?: string | null;
  neutral_theme_name?: string | null;
  sentiment?: string | null;
  is_safety?: boolean;
  label_method?: string | null;
  has_star_sentiment_conflict?: boolean;
}

export interface QueryFilters {
  product_id?: string;
  product_scope?: 'own' | 'competitors' | 'all';
  theme_id?: string;
  sentiment?: string;
  country?: string;
  source_domain?: string;
  source_lang?: string;
  rating?: number | 'unrated' | null;
  window_days?: number | null;
  include_vine?: boolean;
  keyword?: string;
  limit?: number;
  page?: number;
  page_size?: number;
}

export interface QueryThemeBucket {
  theme_id: string;
  theme_name?: string;
  name_cn?: string;
  neutral_label?: string;
  count: number;
  negative_count?: number;
  positive_count?: number;
  is_safety?: boolean;
  is_other_bucket?: boolean;
}

export interface QueryAggregations {
  total_matched: number;
  p0_count: number;
  rated_count: number;
  unrated_count: number;
  avg_rating?: number | null;
  sentiment_counts: Record<string, number>;
  theme_distribution: QueryThemeBucket[];
  theme_other_count?: number;
  theme_other_voices?: number;
  source_counts?: Record<string, number>;
  country_counts?: Record<string, number>;
  source_distribution?: { domain: string; label_cn: string; count: number }[];
  country_distribution?: { country_code: string; count: number }[];
}

/**
 * Why a request did not return data. Pages map this to the seller-facing interface
 * states (401 → 未授权, 403 → 无权限, 429 → 已达今日上限, network/5xx → 读取失败).
 */
export type FailureKind =
  | 'unauthorized'
  | 'forbidden'
  | 'rate_limited'
  | 'not_found'
  | 'bad_request'
  | 'server_error'
  | 'timeout'
  | 'offline'
  | 'network';

export function failureKindFromStatus(status: number): FailureKind | undefined {
  if (status < 400) return undefined;
  if (status === 401) return 'unauthorized';
  if (status === 403) return 'forbidden';
  if (status === 429) return 'rate_limited';
  if (status === 404) return 'not_found';
  if (status >= 500) return 'server_error';
  return 'bad_request';
}

export interface ApiResult<T> {
  live: boolean;
  status?: number;
  data?: T;
  kind?: FailureKind;
}

export interface SmartQueryResult {
  live: boolean;
  kind?: FailureKind;
  quotaExceeded?: boolean;
  remaining?: number;
  dailyLimit?: number;
  totalReturned?: number;
  totalMatched?: number;
  page?: number;
  pageSize?: number;
  totalPages?: number;
  hasMore?: boolean;
  aggregations?: QueryAggregations;
  quotes?: QueryQuote[];
}

/** Reads give up after this long so a hung request shows 超时 instead of an endless skeleton. */
export const READ_TIMEOUT_MS = 20_000;
/** Writes include report generation, which computes synchronously on the server. */
export const WRITE_TIMEOUT_MS = 90_000;

export async function fetchWithTimeout(path: string, init: RequestInit, timeoutMs: number): Promise<Response> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(path, { ...init, signal: controller.signal });
    if (res.status === 401) {
      const body = (await res.clone().json().catch(() => ({}))) as { login_url?: string };
      handleUnauthorized(body.login_url);
    }
    return res;
  } finally {
    window.clearTimeout(timer);
  }
}

export function failureKindFromError(err: unknown): FailureKind {
  if (typeof navigator !== 'undefined' && navigator.onLine === false) return 'offline';
  if (err instanceof DOMException && err.name === 'AbortError') return 'timeout';
  return 'network';
}

export function authHeaders(): Record<string, string> {
  const token = sessionToken();
  return token
    ? { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }
    : { 'Content-Type': 'application/json' };
}

export async function postActionHandoff(
  payload: HandoffPayload
): Promise<{
  live: boolean;
  data?: HandoffResponse;
  kind?: FailureKind;
  duplicate?: boolean;
  existingAction?: ActiveActionSummary;
  message?: string;
}> {
  try {
    const res = await fetchWithTimeout(
      '/api/v1/workbench/actions/handoff',
      { method: 'POST', headers: authHeaders(), body: JSON.stringify(payload) },
      WRITE_TIMEOUT_MS
    );
    if (res.status === 409) {
      const body = (await res.json().catch(() => ({}))) as {
        error?: string;
        message?: string;
        existing_action?: ActiveActionSummary;
      };
      return {
        live: true,
        duplicate: body.error === 'duplicate_active_handoff',
        existingAction: body.existing_action,
        message: body.message,
        kind: 'bad_request',
      };
    }
    if (!res.ok) return { live: false, kind: failureKindFromStatus(res.status) };
    const data = (await res.json()) as HandoffResponse;
    invalidateApiCache();
    return { live: true, data };
  } catch (err) {
    return { live: false, kind: failureKindFromError(err) };
  }
}

export const postActionNote = (actionId: string, note: string) =>
  postJson<{ action_id: string; confirmed_cause_note: string; updated: boolean; message?: string }>(
    `/api/v1/workbench/actions/${encodeURIComponent(actionId)}/note`,
    { note }
  );

export const postActionStatus = (actionId: string, appStatus: string, launchedAt?: string) =>
  postJson<{
    action_id: string;
    status: string;
    status_cn: string;
    launched_at?: string | null;
    error?: string;
    message?: string;
  }>(`/api/v1/workbench/actions/${encodeURIComponent(actionId)}/status`, {
    app_status: appStatus,
    ...(launchedAt ? { launched_at: launchedAt } : {}),
  });

export const postActionRetest = (actionId: string, currentRate: number, baselineRate: number) =>
  postJson<{
    action_id: string;
    status: string;
    status_cn?: string;
    is_relapsed?: boolean;
    error?: string;
    message?: string;
  }>(`/api/v1/workbench/actions/${encodeURIComponent(actionId)}/retest`, {
    current_rate: currentRate,
    baseline_rate: baselineRate,
  });

export const postRefreshFreshness = () =>
  postJson<{
    refreshed_sources: { connection_id: string; platform: string; name_cn: string }[];
    refreshed_at: string;
    credits_charged: number;
    data_freshness: DataFreshness;
  }>('/api/v1/workbench/freshness/refresh', {});

export async function postSmartQuery(
  query: string,
  productIdOrFilters?: string | QueryFilters
): Promise<SmartQueryResult> {
  try {
    const bodyPayload: Record<string, unknown> = { query };
    if (typeof productIdOrFilters === 'string' && productIdOrFilters) {
      bodyPayload.product_id = productIdOrFilters;
    } else if (productIdOrFilters && typeof productIdOrFilters === 'object') {
      const f = productIdOrFilters;
      if (f.product_id) bodyPayload.product_id = f.product_id;
      if (f.product_scope) bodyPayload.product_scope = f.product_scope;
      if (f.theme_id) bodyPayload.theme_id = f.theme_id;
      if (f.sentiment) bodyPayload.sentiment = f.sentiment;
      if (f.country) bodyPayload.country = f.country;
      if (f.source_domain) bodyPayload.source_domain = f.source_domain;
      if (f.source_lang) bodyPayload.source_lang = f.source_lang;
      if (f.rating !== undefined && f.rating !== null) bodyPayload.rating = f.rating;
      if (f.window_days && f.window_days > 0) bodyPayload.window_days = f.window_days;
      if (f.include_vine) bodyPayload.include_vine = true;
      if (f.keyword) bodyPayload.keyword = f.keyword;
      if (f.limit) bodyPayload.limit = f.limit;
      if (f.page && f.page > 0) bodyPayload.page = f.page;
      if (f.page_size && f.page_size > 0) bodyPayload.page_size = f.page_size;
    }
    if (isHiddenCalibratedPreviewActive()) {
      bodyPayload.debug_preview = 'calibrated';
    }
    const res = await fetchWithTimeout(
      '/api/v1/workbench/query',
      { method: 'POST', headers: authHeaders(), body: JSON.stringify(bodyPayload) },
      READ_TIMEOUT_MS
    );
    if (res.status === 429) {
      const body = (await res.json().catch(() => ({}))) as { daily_limit?: number };
      return { live: true, kind: 'rate_limited', quotaExceeded: true, remaining: 0, dailyLimit: body.daily_limit };
    }
    if (!res.ok) return { live: false, kind: failureKindFromStatus(res.status) };
    const data = (await res.json()) as {
      quota?: { remaining?: number; daily_limit?: number };
      total_returned?: number;
      total_matched?: number;
      page?: number;
      page_size?: number;
      total_pages?: number;
      has_more?: boolean;
      aggregations?: QueryAggregations;
      quotes?: QueryQuote[];
    };
    return {
      live: true,
      remaining: data.quota?.remaining,
      dailyLimit: data.quota?.daily_limit,
      totalReturned: data.total_returned,
      totalMatched: data.total_matched ?? data.aggregations?.total_matched ?? data.total_returned,
      page: data.page ?? 1,
      pageSize: data.page_size ?? 50,
      totalPages: data.total_pages ?? 1,
      hasMore: Boolean(data.has_more),
      aggregations: data.aggregations,
      quotes: Array.isArray(data.quotes) ? data.quotes : [],
    };
  } catch (err) {
    return { live: false, kind: failureKindFromError(err) };
  }
}

export const getQueryQuota = () =>
  getJson<{ query_count: number; daily_limit: number; remaining: number }>('/api/v1/workbench/query/quota');

export type ReportTier = '标准' | '深度' | '全量';

export interface TemplateTierQuote {
  tier: ReportTier;
  label_cn: string;
  available: boolean;
  catalog_credits_price?: number;
  effective_credits_price?: number;
  is_first_free?: boolean;
  pricing_pending_t1?: boolean;
}

export interface TemplateTierInfo {
  template_code: number;
  name_cn: string;
  tiers: TemplateTierQuote[];
  readiness_status?: 'ready' | 'partial' | 'blocked';
  readiness_label_cn?: string;
  readiness_note_cn?: string;
  missing_sources?: string[];
  is_calibrated_derived?: boolean;
}

export interface ReportTemplatesResponse {
  first_report_free_available?: boolean;
  published_reports_count?: number;
  subscription_tier?: string;
  subscription_name_cn?: string;
  pricing_pending_t1?: boolean;
  data_lineage?: DataLineageMeta;
  templates: TemplateTierInfo[];
}

export interface BillingSummary {
  current_subscription_tier: string;
  current_subscription_name_cn: string;
  current_subscription_credits_price: number;
  first_report_free_available: boolean;
  published_reports_count: number;
  total_credits_charged: number;
  pricing_pending_t1: boolean;
  pricing_note: string;
  subscription_tiers: {
    tier_key: string;
    sku_code: string;
    name_cn: string;
    max_own_products: number | null;
    max_competitors_per_own: number | null;
    credits_price: number;
    pricing_pending_t1: boolean;
    is_current: boolean;
  }[];
  report_prices: {
    template_code: number;
    sku_code: string;
    name_cn: string;
    catalog_credits_price: number;
    effective_credits_price: number;
    is_first_free: boolean;
    usd_cost_cap: number;
    pricing_pending_t1: boolean;
  }[];
}

export interface ReportSummary {
  report_id: string;
  template_code: number;
  template_name_cn: string;
  title: string;
  version: number;
  publish_status: string;
  created_at: string;
  published_at: string | null;
}

export interface FiveTuple {
  metric_name: string;
  value: number;
  numerator: number;
  denominator: number;
  ci_low: number;
  ci_high: number;
  object_id?: string;
  time_window?: string;
}

export interface ReportThemeRow {
  theme_id: string;
  name_cn?: string;
  volume: number;
  negative_count: number;
  denominator?: number;
  severity_rate?: number;
  ci_low?: number;
  ci_high?: number;
}

export interface ReportSelfCheckItem {
  id: string;
  name_cn: string;
  passed: boolean;
  detail: string;
}

export interface ReportQuoteRow {
  voice_id: string;
  product_id?: string | null;
  product_title?: string | null;
  product_label?: string | null;
  is_own?: boolean;
  content_redacted: string;
  translated_zh?: string | null;
  platform_label?: string | null;
  source_domain_cn?: string | null;
  country_code?: string | null;
  lang_cn?: string | null;
  occurred_at?: string | null;
  rating?: number | null;
  theme_name?: string | null;
  sentiment?: string | null;
  source_domain?: string | null;
}

export interface ReportBody {
  title: string;
  template_code: number;
  sections: {
    结论摘要: { summary: string; self_check_status?: string };
    关键发现与数据口径: { findings: Array<Record<string, unknown> & { five_tuple?: FiveTuple }> };
    重点主题与原话: {
      themes_by_volume: ReportThemeRow[];
      themes_by_severity_rate: ReportThemeRow[];
      quotes: ReportQuoteRow[];
      template_deep_module?: Record<string, unknown>;
    };
    竞品与市场对照: Record<string, string | number | null>;
    建议动作包: { actions: { title: string; priority?: string; target_owner?: string; handoff_target?: string }[] };
    口径与局限声明: {
      disclaimers: string[];
      self_checks_v12?: ReportSelfCheckItem[];
    };
  };
}

export interface ReportDetail {
  report_id: string;
  template_code: number;
  publish_status: string;
  body: ReportBody;
}

const getCache = new Map<string, ApiResult<unknown>>();
const inflightGet = new Map<string, Promise<ApiResult<unknown>>>();

function cacheKeyFor(rawPath: string): string {
  const fullPath = withDataModeQuery(rawPath);
  const tok = sessionToken() ?? '';
  return `${fullPath}|${tok}`;
}

export function peekCachedGet<T>(rawPath: string): ApiResult<T> | undefined {
  return getCache.get(cacheKeyFor(rawPath)) as ApiResult<T> | undefined;
}

export function invalidateApiCache(prefix?: string): void {
  if (!prefix) {
    getCache.clear();
    return;
  }
  for (const key of Array.from(getCache.keys())) {
    if (key.startsWith(prefix)) getCache.delete(key);
  }
}

export function productDetailPath(productId: string, filters?: ProductDetailQuery): string {
  const qs = new URLSearchParams();
  if (filters?.window_days && filters.window_days > 0) qs.set('window_days', String(filters.window_days));
  if (filters?.country) qs.set('country', filters.country);
  if (filters?.source_domain) qs.set('source_domain', filters.source_domain);
  if (filters?.include_vine) qs.set('include_vine', 'true');
  if (filters?.quote_page && filters.quote_page > 0) qs.set('quote_page', String(filters.quote_page));
  if (filters?.quote_page_size && filters.quote_page_size > 0) qs.set('quote_page_size', String(filters.quote_page_size));
  if (filters?.quote_theme) qs.set('quote_theme', filters.quote_theme);
  if (filters?.quote_sentiment) qs.set('quote_sentiment', filters.quote_sentiment);
  if (filters?.quote_rating) qs.set('quote_rating', filters.quote_rating);
  if (filters?.quote_lang) qs.set('quote_lang', filters.quote_lang);
  if (filters?.quote_source) qs.set('quote_source', filters.quote_source);
  if (filters?.quote_keyword) qs.set('quote_keyword', filters.quote_keyword);
  if (filters?.quote_sort) qs.set('quote_sort', filters.quote_sort);
  const s = qs.toString();
  return `/api/v1/workbench/products/${encodeURIComponent(productId)}${s ? `?${s}` : ''}`;
}

export function themesPath(opts?: { product_scope?: string; product_id?: string }): string {
  const sp = new URLSearchParams();
  if (opts?.product_id) sp.set('product_id', opts.product_id);
  else if (opts?.product_scope) sp.set('product_scope', opts.product_scope);
  const qs = sp.toString();
  return `/api/v1/workbench/themes${qs ? `?${qs}` : ''}`;
}

async function getJson<T>(path: string): Promise<ApiResult<T>> {
  const fullPath = withDataModeQuery(path);
  const key = cacheKeyFor(path);
  const pending = inflightGet.get(key);
  if (pending) return pending as Promise<ApiResult<T>>;

  const req = (async (): Promise<ApiResult<T>> => {
    try {
      const res = await fetchWithTimeout(fullPath, { headers: authHeaders() }, READ_TIMEOUT_MS);
      if (!res.ok) {
        return { live: res.status !== 500 && res.status < 502, status: res.status, kind: failureKindFromStatus(res.status) };
      }
      const data = (await res.json().catch(() => undefined)) as T | undefined;
      if (data === undefined) return { live: true, status: res.status, kind: 'server_error' };
      const ok: ApiResult<T> = { live: true, status: res.status, data };
      getCache.set(key, ok as ApiResult<unknown>);
      return ok;
    } catch (err) {
      return { live: false, kind: failureKindFromError(err) };
    } finally {
      inflightGet.delete(key);
    }
  })();

  inflightGet.set(key, req as Promise<ApiResult<unknown>>);
  return req;
}

async function postJson<T>(
  path: string,
  body: unknown
): Promise<ApiResult<T>> {
  try {
    const res = await fetchWithTimeout(
      path,
      { method: 'POST', headers: authHeaders(), body: JSON.stringify(body) },
      WRITE_TIMEOUT_MS
    );
    const parsed = (await res.json().catch(() => undefined)) as T | undefined;
    if (res.ok) invalidateApiCache();
    return { live: res.status < 500, status: res.status, data: parsed, kind: failureKindFromStatus(res.status) };
  } catch (err) {
    return { live: false, kind: failureKindFromError(err) };
  }
}

async function putJson<T>(
  path: string,
  body: unknown
): Promise<ApiResult<T>> {
  try {
    const res = await fetchWithTimeout(
      path,
      { method: 'PUT', headers: authHeaders(), body: JSON.stringify(body) },
      WRITE_TIMEOUT_MS
    );
    const parsed = (await res.json().catch(() => undefined)) as T | undefined;
    if (res.ok) invalidateApiCache();
    return { live: res.status < 500, status: res.status, data: parsed, kind: failureKindFromStatus(res.status) };
  } catch (err) {
    return { live: false, kind: failureKindFromError(err) };
  }
}

export interface ExchangeResult {
  token?: string;
  expires_at?: string;
  role?: string;
  login_url?: string;
  message?: string;
}

/** Sends no session header: the ticket is the only credential on this call. */
export async function postSsoExchange(ticket: string): Promise<ApiResult<ExchangeResult>> {
  try {
    const res = await fetchWithTimeout(
      '/api/v1/auth/exchange',
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ticket }) },
      READ_TIMEOUT_MS
    );
    const data = (await res.json().catch(() => undefined)) as ExchangeResult | undefined;
    return { live: res.status < 500, status: res.status, data, kind: failureKindFromStatus(res.status) };
  } catch (err) {
    return { live: false, kind: failureKindFromError(err) };
  }
}

export const getReportTemplates = () =>
  getJson<ReportTemplatesResponse>('/api/v1/workbench/reports/templates');

export const getBillingSummary = () =>
  getJson<BillingSummary>('/api/v1/workbench/billing');

export const getReports = () => getJson<{ reports: ReportSummary[] }>('/api/v1/workbench/reports');

export const getReport = (reportId: string) =>
  getJson<ReportDetail>(`/api/v1/workbench/reports/${encodeURIComponent(reportId)}`);

export interface ReportGenerateOptions {
  role_lens?: string;
  window_days?: number | null;
  country?: string | null;
  source_domain?: string | null;
  include_vine?: boolean;
  include_unconnected_plan?: boolean;
  saved_snippets?: { title: string; summary: string }[];
}

export const postGenerateReport = (
  templateCode: number,
  tier: ReportTier,
  opts?: ReportGenerateOptions
) =>
  postJson<{
    report_id?: string;
    template_name_cn?: string;
    publish_status?: string;
    error?: string;
    message?: string;
    failed_checks?: ReportSelfCheckItem[];
    budget?: {
      is_first_free?: boolean;
      credits_charged?: number;
      catalog_credits_price?: number;
    };
  }>('/api/v1/workbench/reports/generate', {
    template_code: templateCode,
    tier,
    ...(opts?.role_lens ? { role_lens: opts.role_lens } : {}),
    ...(opts?.window_days ? { window_days: opts.window_days } : {}),
    ...(opts?.country ? { country: opts.country } : {}),
    ...(opts?.source_domain ? { source_domain: opts.source_domain } : {}),
    ...(opts?.include_vine ? { include_vine: true } : {}),
    ...(opts?.include_unconnected_plan ? { include_unconnected_plan: true } : {}),
    ...(opts?.saved_snippets?.length ? { saved_snippets: opts.saved_snippets } : {}),
    ...(isHiddenCalibratedPreviewActive() ? { debug_preview: 'calibrated' } : {}),
  });

export const postReportAppeal = (reportId: string, reason: string) =>
  postJson<{ appeal_id: string; status_cn: string; error?: string }>(
    `/api/v1/workbench/reports/${encodeURIComponent(reportId)}/appeal`,
    { reason }
  );

export interface AttributionPoint {
  label: string;
  treatment: number | null;
  control: number | null;
  own_samples: number;
  control_samples: number;
  control_small_sample?: boolean;
  control_pooled?: boolean;
  isIntervention?: boolean;
}

export interface ActionAttribution {
  action_id: string;
  product_id: string;
  product_title: string;
  theme_id: string | null;
  theme_name: string | null;
  scope_label: string;
  metric_label: string;
  has_live_series: boolean;
  has_intervention: boolean;
  before_rate_pct: number | null;
  after_rate_pct: number | null;
  own_delta_pp: number | null;
  control_delta_pp: number | null;
  net_delta_pp: number | null;
  before_samples: number;
  after_samples: number;
  before_quotes: OverviewQuote[];
  after_quotes: OverviewQuote[];
  baseline_snapshot?: BaselineSnapshot | null;
  caliber_note_cn?: string | null;
  window_start?: string | null;
  window_end?: string | null;
  private_channel_summary?: {
    total_records?: number;
    samples?: number;
    negative_count?: number;
    positive_count?: number;
    before_count: number;
    after_count: number;
    note_cn: string;
  } | null;
  series: AttributionPoint[];
}

export interface LiveAction {
  action_id: string;
  product_id?: string;
  product_title?: string;
  theme_id?: string | null;
  theme_name?: string | null;
  title: string;
  severity: string;
  item_type: string;
  status: string;
  status_cn: string;
  retest_schedule_cn?: string;
  sla_due_at: string | null;
  launched_at?: string | null;
  created_at: string;
  is_relapsed: number;
  baseline_snapshot?: BaselineSnapshot | null;
  action_attribution?: ActionAttribution | null;
}

export interface EffectAttribution {
  has_live_series: boolean;
  has_intervention: boolean;
  metric_name_cn?: string;
  control_label_cn?: string;
  own_samples: number;
  own_labeled_samples?: number;
  window_own_samples?: number;
  control_samples: number;
  own_positive_pct: number | null;
  control_positive_pct: number | null;
  own_nps_estimate?: number | null;
  comp_nps_median?: number | null;
  caliber_note_cn?: string | null;
  window_start?: string | null;
  window_end?: string | null;
  private_channel_summary?: {
    total_records?: number;
    samples?: number;
    negative_count?: number;
    positive_count?: number;
    neutral_or_unlabeled_count?: number;
    channels_label_cn?: string;
    before_count: number;
    after_count: number;
    note_cn: string;
  } | null;
  series: AttributionPoint[];
}

export const getActions = (actionId?: string) =>
  getJson<{
    total_actions: number;
    relapsed_count: number;
    actions: LiveAction[];
    attribution?: EffectAttribution;
    selected_action_attribution?: ActionAttribution | null;
  }>(actionId ? `/api/v1/workbench/actions?action_id=${encodeURIComponent(actionId)}` : '/api/v1/workbench/actions');

export interface ThemeCatalogItem {
  theme_id: string;
  name_cn: string;
  neutral_label?: string;
  positive_label?: string;
  dept_owner: string;
  risk_level: string;
  voice_count?: number;
}

export const getThemes = (opts?: { product_scope?: string; product_id?: string }) => {
  const sp = new URLSearchParams();
  if (opts?.product_id) sp.set('product_id', opts.product_id);
  else if (opts?.product_scope) sp.set('product_scope', opts.product_scope);
  const qs = sp.toString();
  return getJson<{ themes: ThemeCatalogItem[] }>(`/api/v1/workbench/themes${qs ? `?${qs}` : ''}`);
};

export const postCorrectLabel = (payload: {
  voice_id: string;
  theme_id: string;
  previous_theme_id?: string | null;
  sentiment?: 'positive' | 'neutral' | 'negative';
  claim_id?: string;
}) =>
  postJson<{
    label_id: string;
    voice_id: string;
    theme_id: string;
    theme_name_cn: string;
    sentiment: string;
    label_method: string;
    updated: boolean;
  }>('/api/v1/workbench/labels/correct', payload);

export interface StaleDomainInfo {
  age_hours: number | null;
  source_names: string[];
}

export interface DataFreshness {
  updated_at: string | null;
  age_hours: number | null;
  stale_after_hours: number;
  is_stale: boolean;
  stale_sources: {
    platform: string;
    name_cn: string;
    last_refreshed_at: string | null;
    age_hours: number | null;
    domains?: string[];
  }[];
  stale_domains?: Record<string, StaleDomainInfo>;
}

export interface WeeklyTrendPoint {
  label: string;
  numerator: number;
  denominator: number;
  rate_pct: number;
}

export interface SourceBreakdownItem {
  domain: string;
  label_cn: string;
  count: number;
}

export interface OverviewQuote {
  voice_id: string;
  lang: string;
  lang_cn: string;
  lang_code: string;
  lang_label: string;
  rating: number | null;
  original: string;
  zh: string;
  occurred_at: string;
  source_domain: string | null;
  platform: string | null;
  platform_label: string;
  theme_name: string | null;
  product_id: string;
  product_title: string;
  sku: string;
  country_code?: string | null;
  has_star_sentiment_conflict?: boolean;
  relation_note?: string;
}

export interface SliceFilters {
  window_days?: number | null;
  country?: string | null;
  source_domain?: string | null;
  include_vine?: boolean;
}

export interface AvailableFilters {
  countries: string[];
  sources: { domain: string; label_cn: string; count: number }[];
  vine_count: number;
  windows: number[];
}

export interface ActiveFilters {
  window_days: number | null;
  country: string | null;
  source_domain: string | null;
  include_vine: boolean;
}

export interface KpiPulse {
  own_avg_rating: number | null;
  rating_delta_30d: number | null;
  own_health_score: number | null;
  p0_safety_count: number;
  p0_safety_pills?: string[];
  urgent_count: number;
  own_nps_estimate: number | null;
  own_nps_ci?: [number, number] | null;
  own_rated_samples?: number;
  own_countable_samples?: number;
  own_public_review_count?: number;
  own_private_count?: number;
  competitor_nps_median: number | null;
  nps_gap_vs_comp: number | null;
  active_actions_count: number;
  launched_actions_count?: number;
  improved_actions_count: number;
  relapsed_actions_count: number;
  total_actions_count: number;
}

export interface OwnSampleBreakdown {
  labeled_countable: number;
  public_review: number;
  public_social: number;
  public_qa: number;
  public_total: number;
  private_labeled: number;
  private_raw_total: number;
  private_breakdown: Record<string, number>;
  private_raw_breakdown?: Record<string, number>;
  raw_total_own_voices: number;
  orders_count: number;
  competitor_review_count: number;
  summary_cn: string;
}

export function buildSliceQuery(filters?: SliceFilters & { all?: boolean }): string {
  if (!filters) return '';
  const qs = new URLSearchParams();
  if (filters.window_days && filters.window_days > 0) qs.set('window_days', String(filters.window_days));
  if (filters.country) qs.set('country', filters.country);
  if (filters.source_domain) qs.set('source_domain', filters.source_domain);
  if (filters.include_vine) qs.set('include_vine', 'true');
  if (filters.all) qs.set('all', '1');
  const s = qs.toString();
  return s ? `?${s}` : '';
}

export interface SubIssueItem {
  label: string;
  count: number;
}

export interface CompetitorGapOpportunity {
  theme_id: string;
  theme_name: string;
  lead_mode?: 'comp_pain_gap' | 'positive_mention_lead';
  competitor_count: number;
  competitor_median_neg_pct: number;
  own_neg_pct: number | null;
  own_pos_pct?: number | null;
  own_pub_labeled_total?: number;
  competitor_median_pos_pct?: number | null;
  advantage_pp: number;
  pain_quotes: OverviewQuote[];
  handoff_target: string;
}

export interface OverviewFinding {
  finding_id: string;
  layer: 'urgent' | 'opportunity';
  opportunity_type?: '主图卖点放大' | '竞品短板反击';
  priority: 'P0' | 'P1' | 'P2';
  priority_score?: number;
  priority_reason?: string;
  is_safety: boolean;
  product_id: string;
  product_title: string;
  sku: string;
  is_own: boolean;
  theme_id: string;
  theme_name: string;
  short_name?: string;
  negative_label?: string;
  positive_label?: string;
  is_brand_compliance?: boolean;
  counter_quotes_exempt?: boolean;
  polarity_state?: 'pure_advantage' | 'watch_positive' | 'polarized' | 'weakness' | 'neutral';
  polarity_label_cn?: string;
  is_differentiated_advantage?: boolean;
  selling_point_badge_cn?: string;
  within_neg_rate_pct?: number;
  listing_compliant?: boolean;
  opportunity_score?: number;
  rated_count?: number;
  unrated_count?: number;
  one_star_count?: number;
  one_star_share_pct?: number | null;
  cs_star_summary_cn?: string;
  own_public_rate_pct?: number | null;
  own_public_numerator?: number | null;
  own_public_denominator?: number | null;
  own_public_ci_pct?: [number, number] | null;
  comp_benchmark_caliber_cn?: string;
  category: string;
  title: string;
  summary: string;
  langs_summary?: string;
  insufficient_sample: boolean;
  rate_label: string;
  rate_pct: number | null;
  numerator: number;
  denominator: number;
  ci_pct: [number, number] | null;
  delta_pp: number | null;
  delta_text: string;
  delta_window_days?: number;
  delta_window_label?: string;
  delta_detail?: string;
  baseline_text: string;
  competitor_count?: number | null;
  competitor_median_rate_pct?: number | null;
  delta_vs_comp_pp?: number | null;
  competitor_pain_rate_pct?: number | null;
  competitor_pain_quotes?: OverviewQuote[];
  sub_issues?: SubIssueItem[];
  total_quotes_count?: number;
  quotes: OverviewQuote[];
  counter_quotes?: OverviewQuote[];
  weekly_trend?: WeeklyTrendPoint[];
  source_breakdown?: SourceBreakdownItem[];
  label_method_note?: string;
  workflow_step?: number;
  cause_confirmed?: boolean;
  action_status_cn?: string | null;
  handoff_state?: 'none' | 'in_progress' | 'closed_improved';
  active_action?: ActiveActionSummary | null;
  handoff_target: string;
  role_order: Record<string, number>;
  role_note: Record<string, string>;
}

export interface OverviewStats {
  data_freshness?: DataFreshness;
  monitored_products_count: number;
  own_products_count?: number;
  competitor_products_count: number;
  total_voices: number;
  own_voices_count?: number;
  own_review_voices_count?: number;
  own_private_voices_count?: number;
  own_countable_voices_count?: number;
  own_countable_private_count?: number;
  own_sample_breakdown?: OwnSampleBreakdown;
  competitor_voices_count?: number;
  competitor_review_voices_count?: number;
  raw_total_voices?: number;
  negative_voices: number;
  open_action_items: number;
  published_reports: number;
  workspace_name?: string;
  connected_sources_count?: number;
  setup_stage?: 'not_started' | 'collecting' | 'ready';
  primary_goal?: string | null;
  default_role?: string | null;
  primary_product_id?: string | null;
  min_samples?: number;
  findings?: OverviewFinding[];
  all_urgent_count?: number;
  all_opportunity_count?: number;
  competitor_gap_opportunities?: CompetitorGapOpportunity[];
  kpi_pulse?: KpiPulse;
  available_filters?: AvailableFilters;
  active_filters?: ActiveFilters;
  vine_excluded_count?: number;
  data_lineage?: DataLineageMeta;
  extended_scenarios?: ExtendedScenariosMeta;
  financial_loss?: FinancialLossMeta | null;
  ads_pain_cross?: AdsPainCrossMeta | null;
  survey_nps?: SurveyNpsMeta | null;
}

export interface OnboardingGoal {
  key: string;
  label: string;
  desc: string;
}

export interface OnboardingProductItem {
  product_id: string;
  slot_index: number;
  is_own: boolean;
  platform: string;
  platform_label?: string;
  site: string;
  country_code: string;
  sku: string;
  title: string;
  category: string;
  voice_count: number;
  status: 'ready' | 'collecting';
}

export interface OnboardingStatus {
  setup_stage: 'not_started' | 'collecting' | 'ready';
  primary_goal: string | null;
  default_role: string;
  completed_at: string | null;
  monitored_products_count: number;
  own_product: OnboardingProductItem | null;
  first_batch: OnboardingProductItem[];
  ready_products: number;
  total_products: number;
  total_voices: number;
  connected_sources_count: number;
  connected_platforms: string[];
  connected_platforms_cn?: string[];
  goals: OnboardingGoal[];
  collection_trigger: {
    status: string;
    confirmed: boolean;
    confirmation_tag?: string;
    note: string;
  };
}

export interface ParsedProductInfo {
  platform: string;
  site: string;
  country_code: string;
  sku: string;
  suggested_title: string;
  platform_label: string;
}

export interface CompetitorRecommendation {
  product_id: string;
  platform: string;
  platform_label?: string;
  site: string;
  country_code: string;
  sku: string;
  title: string;
  category: string;
  source: string;
}

export interface OnboardingParseResponse {
  parsed?: ParsedProductInfo;
  recommendations?: {
    recommended: CompetitorRecommendation[];
    max_recommendations: number;
    remaining_slots: number;
    public_collection_ready: boolean;
    confirmation_tag: string;
    source_note: string;
  };
  error?: string;
  message?: string;
}

export interface OnboardingSubmitResponse {
  own_product?: {
    product_id: string;
    platform: string;
    site: string;
    country_code: string;
    sku: string;
    title: string;
    slot_index: number;
  };
  competitors?: { product_id: string; platform: string; sku: string; title: string; slot_index: number }[];
  primary_goal?: string;
  default_role?: string;
  setup_stage?: 'not_started' | 'collecting' | 'ready';
  collection_trigger?: { status: string; confirmed: boolean; confirmation_tag: string; note: string };
  progress?: OnboardingStatus;
  error?: string;
  message?: string;
}

export const getOnboardingStatus = () => getJson<OnboardingStatus>('/api/v1/workbench/onboarding');

export const postOnboardingParse = (url: string, category?: string) =>
  postJson<OnboardingParseResponse>('/api/v1/workbench/onboarding/parse', { url, category });

export const postOnboardingSubmit = (payload: {
  own_product: { url?: string; platform?: string; site?: string; country_code?: string; sku?: string; title?: string; category?: string };
  competitors: { url?: string; platform?: string; site?: string; country_code?: string; sku?: string; title?: string; category?: string }[];
  primary_goal: string;
  default_role: string;
  add_as_additional_own?: boolean;
}) => postJson<OnboardingSubmitResponse>('/api/v1/workbench/onboarding/submit', payload);

export interface WorkbenchFiltersResponse {
  setup_stage?: 'not_started' | 'collecting' | 'ready';
  primary_product_id?: string | null;
  connected_sources_count?: number;
  data_freshness?: DataFreshness;
  data_lineage?: DataLineageMeta;
  available_filters: AvailableFilters;
}

export const getWorkbenchFilters = () =>
  getJson<WorkbenchFiltersResponse>('/api/v1/workbench/filters');

export interface FindingQuotesPageResponse {
  total_count: number;
  filtered_count: number;
  page: number;
  page_size: number;
  total_pages: number;
  available_langs: string[];
  available_domains: string[];
  quotes: OverviewQuote[];
}

export const getFindingQuotes = (params: {
  product_id: string;
  theme_id: string;
  sentiment?: 'negative' | 'positive';
  quote_domain?: string;
  lang?: string;
  rating?: string;
  page?: number;
  page_size?: number;
  window_days?: number | null;
  country?: string | null;
  include_vine?: boolean;
}) => {
  const qs = new URLSearchParams();
  qs.set('product_id', params.product_id);
  qs.set('theme_id', params.theme_id);
  if (params.sentiment) qs.set('sentiment', params.sentiment);
  if (params.quote_domain && params.quote_domain !== 'ALL') qs.set('quote_domain', params.quote_domain);
  if (params.lang && params.lang !== 'ALL') qs.set('lang', params.lang);
  if (params.rating && params.rating !== 'ALL') qs.set('rating', params.rating);
  if (params.page && params.page > 0) qs.set('page', String(params.page));
  if (params.page_size && params.page_size > 0) qs.set('page_size', String(params.page_size));
  if (params.window_days && params.window_days > 0) qs.set('window_days', String(params.window_days));
  if (params.country) qs.set('country', params.country);
  if (params.include_vine) qs.set('include_vine', 'true');
  return getJson<FindingQuotesPageResponse>(`/api/v1/workbench/findings/quotes?${qs.toString()}`);
};

export interface ExpertAuthApiState {
  l1_summary: boolean;
  l2_quotes_metrics: boolean;
  l3_product_matrix: boolean;
  l4_auto_effect_sync: boolean;
  updated_at?: string | null;
}

export const getExpertAuth = () =>
  getJson<ExpertAuthApiState>('/api/v1/workbench/expert-auth');

export const putExpertAuth = (payload: {
  l1_summary: boolean;
  l2_quotes_metrics: boolean;
  l3_product_matrix: boolean;
  l4_auto_effect_sync: boolean;
}) => putJson<ExpertAuthApiState>('/api/v1/workbench/expert-auth', payload);

export const getOverview = (filters?: SliceFilters & { all?: boolean }) =>
  getJson<OverviewStats>(`/api/v1/workbench/overview${buildSliceQuery(filters)}`);

export const getFindings = (filters?: SliceFilters & { all?: boolean }) =>
  getJson<{ primary_product_id: string | null; min_samples: number; findings: OverviewFinding[] }>(
    `/api/v1/workbench/findings${buildSliceQuery(filters)}`
  );

export interface ProductSummary {
  product_id: string;
  title: string;
  is_own: boolean;
  slot_index: number;
  platform: string;
  platform_label?: string;
  site: string;
  country_code: string;
  sku: string;
  category: string | null;
  samples: number;
  total_voices?: number;
  countable_samples?: number;
  rated_samples?: number;
  public_review_count?: number;
  orders_count?: number;
  return_count?: number;
  return_rate_numerator?: number;
  return_rate_denominator?: number;
  ticket_count?: number;
  return_rate_pct?: number | null;
  avg_rating: number | null;
  negative_count: number;
  negative_rate_pct: number;
  negative_rate_ci_pct: [number, number];
  health_score: number | null;
  health_weight_note_cn?: string | null;
  health_has_return_data?: boolean;
  health_ranking_caliber_cn?: string | null;
  public_p0_count?: number;
  private_p0_count?: number;
  health_rank?: number | null;
  total_ranked?: number | null;
  rating_rank?: number | null;
  competitor_avg_rating_median?: number | null;
  recommendation: string | null;
  nps_estimate: number | null;
  nps_ci: [number, number] | null;
  nps_formula_cn?: string | null;
  top_issue: string | null;
  top_regular_issue?: string | null;
  top_strength: string | null;
  safety_alerts: number;
  safety_voice_count?: number;
  public_review_countable_samples?: number;
  open_actions: number;
}

export interface ProductQuote {
  voice_id: string;
  lang: string;
  lang_cn: string;
  rating: number | null;
  original: string;
  zh: string;
  occurred_at: string;
  source_domain: string;
  platform: string;
  country_code?: string | null;
  theme_id?: string | null;
  theme_name: string | null;
  theme_name_raw?: string | null;
  neutral_theme_name?: string | null;
  sentiment?: string | null;
  is_safety?: boolean;
  label_method?: string | null;
  has_star_sentiment_conflict?: boolean;
}

export interface MatrixCell {
  samples: number;
  product_total_labels?: number;
  is_safety?: boolean;
  empty_reason?: string;
  negative_count?: number;
  negative_rate_pct?: number;
  overall_neg_rate_pct?: number;
  overall_neg_ci_pct?: [number, number];
  public_total_countable?: number;
  public_neg_count?: number;
  public_pos_count?: number;
  public_neg_rate_pct?: number;
  public_pos_rate_pct?: number;
  within_theme_neg_rate_pct?: number;
  positive_count?: number;
  positive_rate_pct?: number;
  overall_pos_rate_pct?: number;
  overall_pos_ci_pct?: [number, number];
  within_theme_pos_rate_pct?: number;
  positive_ci_pct?: [number, number];
  positive_tone?: 'good' | 'ok' | 'low';
  mention_rate_pct?: number;
  delta_vs_comp_neg_pp?: number;
  delta_vs_comp_pos_pp?: number;
  is_differentiated_advantage?: boolean;
  selling_point_badge_cn?: string;
  ci_pct?: [number, number];
  tone?: 'ok' | 'warn' | 'bad';
  insufficient?: boolean;
  quotes?: ProductQuote[];
}

export interface CompetitorMedianCell {
  insufficient: boolean;
  competitor_count: number;
  empty_reason?: string;
  overall_neg_rate_pct?: number;
  overall_pos_rate_pct?: number;
  within_theme_neg_rate_pct?: number | null;
  negative_rate_pct?: number;
  positive_rate_pct?: number;
  mention_rate_pct?: number;
}

export interface MatrixDimension {
  theme_id: string;
  name: string;
  positive_label?: string;
  neutral_label?: string;
  is_safety?: boolean;
  is_brand_compliance?: boolean;
  polarity_state?: 'pure_advantage' | 'watch_positive' | 'polarized' | 'weakness' | 'neutral';
  polarity_label_cn?: string;
  is_pure_advantage?: boolean;
  is_differentiated_advantage?: boolean;
  selling_point_badge_cn?: string;
  is_polarized?: boolean;
  has_competitor_data?: boolean;
  comp_nonzero_count?: number;
  total_mentions?: number;
  handoff_target_risk?: string;
  handoff_target_opp?: string;
  own_neg_rate_pct?: number;
  own_pos_rate_pct?: number;
  own_neg_count?: number;
  own_pos_count?: number;
  own_samples?: number;
  own_total_labels?: number;
  own_public_total?: number;
  own_public_neg_count?: number;
  own_public_pos_count?: number;
  own_public_neg_rate_pct?: number;
  own_public_pos_rate_pct?: number;
  own_within_neg_rate_pct?: number;
  own_within_pos_rate_pct?: number;
  comp_median_neg_rate_pct?: number;
  comp_median_pos_rate_pct?: number;
  comp_within_neg_rate_pct?: number | null;
  comp_count?: number;
  delta_vs_comp_neg_pp?: number;
  delta_vs_comp_pos_pp?: number;
}

export interface ProductsView {
  data_freshness?: DataFreshness;
  data_lineage?: DataLineageMeta;
  own_products: ProductSummary[];
  competitor_products: ProductSummary[];
  available_filters?: AvailableFilters;
  active_filters?: ActiveFilters;
  vine_excluded_count?: number;
  matrix: {
    metric: string;
    caliber_note?: string;
    min_samples: number;
    dimensions: MatrixDimension[];
    competitor_median?: Record<string, CompetitorMedianCell>;
    rows: {
      product_id: string;
      title: string;
      is_own: boolean;
      avg_rating: number | null;
      samples: number;
      rated_samples?: number;
      cells: Record<string, MatrixCell>;
    }[];
  };
}

export interface ProductThemeRow {
  theme_id: string;
  name: string;
  positive_label?: string;
  neutral_label?: string;
  short_name?: string;
  is_safety?: boolean;
  is_brand_compliance?: boolean;
  is_generic_emotion?: boolean;
  polarity_state?: 'pure_advantage' | 'watch_positive' | 'polarized' | 'weakness' | 'neutral';
  polarity_label_cn?: string;
  is_pure_advantage?: boolean;
  is_differentiated_advantage?: boolean;
  selling_point_badge_cn?: string;
  is_polarized?: boolean;
  samples: number;
  total_countable?: number;
  public_total_countable?: number;
  public_negative_count?: number;
  public_positive_count?: number;
  public_neg_count?: number;
  public_pos_count?: number;
  public_neg_rate_pct?: number;
  public_pos_rate_pct?: number;
  negative_count: number;
  positive_count: number;
  overall_neg_rate_pct?: number;
  overall_neg_ci_pct?: [number, number];
  overall_pos_rate_pct?: number;
  overall_pos_ci_pct?: [number, number];
  within_theme_neg_rate_pct?: number;
  within_theme_pos_rate_pct?: number;
  comp_median_overall_neg_pct?: number | null;
  comp_median_overall_pos_pct?: number | null;
  delta_vs_comp_neg_pp?: number | null;
  delta_vs_comp_pos_pp?: number | null;
  negative_rate_pct: number;
  ci_pct: [number, number];
  positive_rate_pct: number;
  recommendation: string | null;
  risk_tier?: string;
  sub_issues?: SubIssueItem[];
}

export interface ProductDetail {
  product: ProductSummary;
  rating_distribution: Record<string, number>;
  one_star_gap: {
    one_star_reviews: number;
    one_star_share: number;
    current_rating: number;
    estimated_star_lift: number;
    projected_rating: number;
  } | null;
  nps: {
    estimate: number;
    ci: [number, number];
    samples: number;
    promoters: number;
    passives?: number;
    detractors: number;
    formula_cn?: string;
    comp_median_nps?: number | null;
    nps_gap_vs_comp?: number | null;
    weekly_trend?: { label: string; nps: number | null; avg_rating: number | null; samples: number }[];
  } | null;
  themes: ProductThemeRow[];
  unlabeled_count?: number;
  languages: { lang: string; lang_cn: string; samples: number }[];
  quotes: ProductQuote[];
  total_quotes_count?: number;
  filtered_quotes_count?: number;
  quote_page?: number;
  quote_page_size?: number;
  quote_total_pages?: number;
  channel_breakdown?: Record<string, number>;
  public_review_count?: number;
  private_voice_count?: number;
  orders_count?: number;
  available_filters?: AvailableFilters;
  active_filters?: ActiveFilters;
  vine_excluded_count?: number;
  data_lineage?: DataLineageMeta;
  extended_diagnostics?: ProductExtendedDiagnostics;
}

export interface ProductDetailQuery extends SliceFilters {
  quote_page?: number;
  quote_page_size?: number;
  quote_theme?: string;
  quote_sentiment?: string;
  quote_rating?: string;
  quote_lang?: string;
  quote_source?: string;
  quote_keyword?: string;
  quote_sort?: string;
}

export const getProducts = (filters?: SliceFilters) =>
  getJson<ProductsView>(`/api/v1/workbench/products${buildSliceQuery(filters)}`);

export const getProduct = (productId: string, filters?: ProductDetailQuery) => {
  const qs = new URLSearchParams();
  if (filters?.window_days && filters.window_days > 0) qs.set('window_days', String(filters.window_days));
  if (filters?.country) qs.set('country', filters.country);
  if (filters?.source_domain) qs.set('source_domain', filters.source_domain);
  if (filters?.include_vine) qs.set('include_vine', 'true');
  if (filters?.quote_page && filters.quote_page > 0) qs.set('quote_page', String(filters.quote_page));
  if (filters?.quote_page_size && filters.quote_page_size > 0) qs.set('quote_page_size', String(filters.quote_page_size));
  if (filters?.quote_theme) qs.set('quote_theme', filters.quote_theme);
  if (filters?.quote_sentiment) qs.set('quote_sentiment', filters.quote_sentiment);
  if (filters?.quote_rating) qs.set('quote_rating', filters.quote_rating);
  if (filters?.quote_lang) qs.set('quote_lang', filters.quote_lang);
  if (filters?.quote_source) qs.set('quote_source', filters.quote_source);
  if (filters?.quote_keyword) qs.set('quote_keyword', filters.quote_keyword);
  if (filters?.quote_sort) qs.set('quote_sort', filters.quote_sort);
  const s = qs.toString();
  return getJson<ProductDetail>(`/api/v1/workbench/products/${encodeURIComponent(productId)}${s ? `?${s}` : ''}`);
};

export interface PlatformConnection {
  platform: string;
  name_cn: string;
  category: string;
  mode: 'approval' | 'oauth' | 'planned' | 'public' | 'relay' | 'token';
  note_cn: string;
  unlocks_cn: string[];
  state_cn: string;
  owned_records: number;
  public_reviews: number;
  structured_rows?: number;
  structured_label_cn?: string | null;
  connection: {
    connection_id: string;
    status: string;
    status_cn: string;
    account_masked: string;
    scopes: string[];
    last_refreshed_at: string | null;
    disconnected_at: string | null;
    disconnect_policy: string;
    inbound_address?: string | null;
  } | null;
}

export interface UploadDataset {
  dataset_code: string;
  name_cn: string;
  group: 'amazon' | 'seller';
  required_columns: string[];
}

export interface UploadRecord {
  upload_id: string;
  dataset_code: string;
  name_cn: string;
  filename: string;
  accepted_rows: number;
  rejected_rows: number;
  stripped_columns: string[];
  status: 'imported' | 'withdrawn';
  created_at: string;
  withdrawn_at: string | null;
}

export interface UploadResult {
  upload_id?: string;
  accepted_rows?: number;
  rejected_rows?: number;
  row_errors?: { row: number; column: string; code: string; message_cn: string }[];
  stripped_columns?: string[];
  error?: string;
  missing_columns?: string[];
}

export const getConnections = () =>
  getJson<{
    platforms: PlatformConnection[];
    domain_counts?: Record<string, number>;
    data_lineage?: DataLineageMeta;
    extended_scenarios?: ExtendedScenariosMeta;
  }>('/api/v1/workbench/connections');

export const postDisconnect = (connectionId: string, deleteData: boolean) =>
  postJson<{ purged_records?: number; status_cn?: string; error?: string }>(
    `/api/v1/workbench/connections/${encodeURIComponent(connectionId)}/disconnect`,
    { delete_data: deleteData }
  );

export const postRelaySetup = (region: 'na' | 'eu' | 'fe') =>
  postJson<{ connection_id?: string; inbound_address?: string; status?: string; error?: string }>(
    '/api/v1/workbench/connections/amazon-messages/relay',
    { region }
  );

export const postTokenConnect = (apiToken: string) =>
  postJson<{ connection_id?: string; channels?: number; webhook_path?: string; error?: string }>(
    '/api/v1/workbench/connections/edesk',
    { api_token: apiToken }
  );

export interface SyncResult {
  error?: string;
  complete?: boolean;
  stored?: number;
  requested?: number;
  rows_loaded?: number;
  pending?: number;
}

export const postConnectionSync = (connectionId: string) =>
  postJson<SyncResult>(`/api/v1/workbench/connections/${encodeURIComponent(connectionId)}/sync`, {});

export const getUploads = () =>
  getJson<{ datasets: UploadDataset[]; uploads: UploadRecord[]; hidden_calibrated_uploads_count?: number }>(
    '/api/v1/workbench/uploads'
  );

export const postUpload = (datasetCode: string, filename: string, csvText: string) =>
  postJson<UploadResult>('/api/v1/workbench/uploads', {
    dataset_code: datasetCode,
    filename,
    csv_text: csvText,
  });

export const postWithdrawUpload = (uploadId: string) =>
  postJson<{ removed_rows?: number; error?: string }>(
    `/api/v1/workbench/uploads/${encodeURIComponent(uploadId)}/withdraw`,
    {}
  );
