export const PRIMARY_PRODUCT_ID = 'prod_ws_01';

export type HandoffItemType = 'risk' | 'improve' | 'logistics' | 'action';

export interface HandoffPayload {
  product_id: string;
  title: string;
  severity: string;
  item_type?: HandoffItemType;
  theme_id?: string;
}

export interface HandoffResponse {
  action_id: string;
  app_task_id: string;
  status_cn: string;
  sla_due_at?: string;
}

export interface QueryQuote {
  voice_id: string;
  product_id: string;
  source_domain: string;
  rating: number | null;
  content_redacted: string;
}

export interface SmartQueryResult {
  live: boolean;
  quotaExceeded?: boolean;
  remaining?: number;
  dailyLimit?: number;
  totalReturned?: number;
  quotes?: QueryQuote[];
}

const DEFAULT_TOKEN = 'sage_internal_dev_token';

function authHeaders(): Record<string, string> {
  return {
    'Content-Type': 'application/json',
    Authorization: `Bearer ${DEFAULT_TOKEN}`,
  };
}

export async function postActionHandoff(
  payload: HandoffPayload
): Promise<{ live: boolean; data?: HandoffResponse }> {
  try {
    const res = await fetch('/api/v1/workbench/actions/handoff', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify(payload),
    });
    if (!res.ok) return { live: false };
    const data = (await res.json()) as HandoffResponse;
    return { live: true, data };
  } catch {
    return { live: false };
  }
}

export async function postSmartQuery(
  query: string,
  productId: string = PRIMARY_PRODUCT_ID
): Promise<SmartQueryResult> {
  try {
    const res = await fetch('/api/v1/workbench/query', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({ query, product_id: productId }),
    });
    if (res.status === 429) {
      const body = (await res.json()) as { daily_limit?: number };
      return { live: true, quotaExceeded: true, remaining: 0, dailyLimit: body.daily_limit };
    }
    if (!res.ok) return { live: false };
    const data = (await res.json()) as {
      quota?: { remaining?: number; daily_limit?: number };
      total_returned?: number;
      quotes?: QueryQuote[];
    };
    return {
      live: true,
      remaining: data.quota?.remaining,
      dailyLimit: data.quota?.daily_limit,
      totalReturned: data.total_returned,
      quotes: Array.isArray(data.quotes) ? data.quotes : [],
    };
  } catch {
    return { live: false };
  }
}

export type ReportTier = '标准' | '深度' | '全量';

export interface TemplateTierInfo {
  template_code: number;
  name_cn: string;
  tiers: { tier: ReportTier; label_cn: string; available: boolean }[];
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
  time_window?: string;
}

export interface ReportThemeRow {
  theme_id: string;
  name_cn?: string;
  volume: number;
  negative_count: number;
  severity_rate?: number;
  ci_low?: number;
  ci_high?: number;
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
      quotes: { voice_id: string; content_redacted: string }[];
    };
    竞品与市场对照: Record<string, string | number | null>;
    建议动作包: { actions: { title: string; priority?: string; target_owner?: string }[] };
    口径与局限声明: { disclaimers: string[] };
  };
}

export interface ReportDetail {
  report_id: string;
  template_code: number;
  publish_status: string;
  body: ReportBody;
}

async function getJson<T>(path: string): Promise<{ live: boolean; status?: number; data?: T }> {
  try {
    const res = await fetch(path, { headers: authHeaders() });
    if (!res.ok) return { live: res.status !== 500 && res.status < 502, status: res.status };
    return { live: true, status: res.status, data: (await res.json()) as T };
  } catch {
    return { live: false };
  }
}

async function postJson<T>(
  path: string,
  body: unknown
): Promise<{ live: boolean; status?: number; data?: T }> {
  try {
    const res = await fetch(path, {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify(body),
    });
    const parsed = (await res.json().catch(() => undefined)) as T | undefined;
    return { live: res.status < 500, status: res.status, data: parsed };
  } catch {
    return { live: false };
  }
}

export const getReportTemplates = () =>
  getJson<{ templates: TemplateTierInfo[] }>('/api/v1/workbench/reports/templates');

export const getReports = () => getJson<{ reports: ReportSummary[] }>('/api/v1/workbench/reports');

export const getReport = (reportId: string) =>
  getJson<ReportDetail>(`/api/v1/workbench/reports/${encodeURIComponent(reportId)}`);

export const postGenerateReport = (templateCode: number, tier: ReportTier) =>
  postJson<{ report_id: string; template_name_cn: string; publish_status: string }>(
    '/api/v1/workbench/reports/generate',
    { template_code: templateCode, tier }
  );

export const postReportAppeal = (reportId: string, reason: string) =>
  postJson<{ appeal_id: string; status_cn: string; error?: string }>(
    `/api/v1/workbench/reports/${encodeURIComponent(reportId)}/appeal`,
    { reason }
  );

export interface LiveAction {
  action_id: string;
  title: string;
  severity: string;
  item_type: string;
  status: string;
  status_cn: string;
  sla_due_at: string | null;
  created_at: string;
  is_relapsed: number;
}

export const getActions = () =>
  getJson<{ total_actions: number; relapsed_count: number; actions: LiveAction[] }>(
    '/api/v1/workbench/actions'
  );

export interface OverviewStats {
  monitored_products_count: number;
  competitor_products_count: number;
  total_voices: number;
  negative_voices: number;
  open_action_items: number;
  published_reports: number;
}

export const getOverview = () => getJson<OverviewStats>('/api/v1/workbench/overview');

export interface ProductSummary {
  product_id: string;
  title: string;
  is_own: boolean;
  slot_index: number;
  platform: string;
  site: string;
  country_code: string;
  sku: string;
  category: string | null;
  samples: number;
  avg_rating: number | null;
  negative_count: number;
  negative_rate_pct: number;
  negative_rate_ci_pct: [number, number];
  health_score: number | null;
  recommendation: string | null;
  nps_estimate: number | null;
  nps_ci: [number, number] | null;
  top_issue: string | null;
  top_strength: string | null;
  safety_alerts: number;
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
  theme_name: string | null;
}

export interface MatrixCell {
  samples: number;
  empty_reason?: string;
  negative_count?: number;
  negative_rate_pct?: number;
  ci_pct?: [number, number];
  tone?: 'ok' | 'warn' | 'bad';
  quotes?: ProductQuote[];
}

export interface ProductsView {
  own_products: ProductSummary[];
  competitor_products: ProductSummary[];
  matrix: {
    metric: string;
    min_samples: number;
    dimensions: { theme_id: string; name: string }[];
    rows: {
      product_id: string;
      title: string;
      is_own: boolean;
      avg_rating: number | null;
      samples: number;
      cells: Record<string, MatrixCell>;
    }[];
  };
}

export interface ProductThemeRow {
  theme_id: string;
  name: string;
  samples: number;
  negative_count: number;
  positive_count: number;
  negative_rate_pct: number;
  ci_pct: [number, number];
  positive_rate_pct: number;
  recommendation: string | null;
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
  nps: { estimate: number; ci: [number, number]; samples: number; promoters: number; detractors: number } | null;
  themes: ProductThemeRow[];
  languages: { lang: string; lang_cn: string; samples: number }[];
  quotes: ProductQuote[];
}

export const getProducts = () => getJson<ProductsView>('/api/v1/workbench/products');

export const getProduct = (productId: string) =>
  getJson<ProductDetail>(`/api/v1/workbench/products/${encodeURIComponent(productId)}`);

export interface PlatformConnection {
  platform: string;
  name_cn: string;
  category: string;
  mode: 'approval' | 'oauth' | 'planned' | 'public';
  note_cn: string;
  unlocks_cn: string[];
  state_cn: string;
  owned_records: number;
  public_reviews: number;
  connection: {
    connection_id: string;
    status: string;
    status_cn: string;
    account_masked: string;
    scopes: string[];
    last_refreshed_at: string | null;
    disconnected_at: string | null;
    disconnect_policy: string;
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

export const getConnections = () => getJson<{ platforms: PlatformConnection[] }>('/api/v1/workbench/connections');

export const postDisconnect = (connectionId: string, deleteData: boolean) =>
  postJson<{ purged_records?: number; status_cn?: string; error?: string }>(
    `/api/v1/workbench/connections/${encodeURIComponent(connectionId)}/disconnect`,
    { delete_data: deleteData }
  );

export const getUploads = () =>
  getJson<{ datasets: UploadDataset[]; uploads: UploadRecord[] }>('/api/v1/workbench/uploads');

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
