import { OverviewFinding, OverviewQuote } from '../api/client';
import { FindingItem, OriginalQuote, RolePerspective, ROLES } from './mockData';
import { filterSubIssuesForFinding } from './subIssueFilter';
import { formatSageExpertDisplay } from './sageExperts';

function roleRecord<T>(src: Record<string, T> | undefined, fallback: T): Record<RolePerspective, T> {
  const out = {} as Record<RolePerspective, T>;
  for (const r of ROLES) {
    out[r] = src && src[r] !== undefined ? src[r] : fallback;
  }
  return out;
}

function mapQuote(q: OverviewQuote, fallbackTitle: string): OriginalQuote {
  return {
    id: q.voice_id,
    lang: q.lang_code || q.lang.toUpperCase(),
    langLabel: q.lang_label || q.lang_cn,
    platform: q.platform_label || q.platform || '公开评论',
    sourceDomain: q.source_domain ?? undefined,
    countryCode: q.country_code ?? null,
    rating: q.rating,
    date: q.occurred_at,
    buyerTag: '匿名买家',
    original: q.original,
    zh: q.zh,
    sku: q.product_title || fallbackTitle,
    hasStarSentimentConflict: Boolean(q.has_star_sentiment_conflict),
    relationNote: q.relation_note,
  };
}

function alignRepresentativeQuotes(
  quotes: OriginalQuote[],
  themeId: string,
  title: string
): OriginalQuote[] {
  if (quotes.length <= 1) return quotes;
  if (themeId !== 'THM-PQ-03' && !title.includes('异味')) return quotes;
  const odorRe = /异味|气味|怪味|刺鼻|塑料味|化学味|焦味|臭味|味道|smell|odor|odour|fume/i;
  const fireRe = /起火|fire/i;
  const scored = quotes.map((q, idx) => {
    const text = `${q.zh || ''} ${q.original || ''}`;
    const hasOdor = odorRe.test(text);
    const hasFire = fireRe.test(text);
    const score = (hasOdor ? 10 : 0) + (hasOdor && !hasFire ? 4 : 0) + (q.rating === 1 ? 2 : 0);
    return { q, idx, score, hasOdor };
  });
  if (!scored.some((item) => item.hasOdor)) return quotes;
  return scored
    .sort((a, b) => (b.score !== a.score ? b.score - a.score : a.idx - b.idx))
    .map((item) => item.q);
}

export function findingFromApi(item: OverviewFinding): FindingItem {
  const insufficient = Boolean(item.insufficient_sample);
  const mappedQuotes = item.quotes.map((q) => mapQuote(q, item.product_title));
  const alignedQuotes = alignRepresentativeQuotes(mappedQuotes, item.theme_id, item.title);
  return {
    id: item.finding_id,
    productId: item.product_id,
    productTitle: item.product_title,
    themeId: item.theme_id,
    layer: item.layer,
    opportunityType: item.opportunity_type,
    priority: item.priority,
    priorityReason: item.priority_reason,
    isSafety: item.is_safety,
    isBrandCompliance: Boolean(item.is_brand_compliance),
    shortName: item.short_name,
    counterQuotesExempt: Boolean(item.counter_quotes_exempt),
    polarityState: item.polarity_state,
    polarityLabelCn: item.polarity_label_cn,
    isDifferentiatedAdvantage: Boolean(item.is_differentiated_advantage),
    sellingPointBadgeCn: item.selling_point_badge_cn,
    withinNegRatePct: item.within_neg_rate_pct,
    listingCompliant: item.listing_compliant !== false,
    opportunityScore: item.opportunity_score,
    ratedCount: item.rated_count,
    unratedCount: item.unrated_count,
    oneStarCount: item.one_star_count,
    oneStarSharePct: item.one_star_share_pct ?? null,
    csStarSummaryCn: item.cs_star_summary_cn,
    ownPublicRatePct: item.own_public_rate_pct ?? null,
    ownPublicNumerator: item.own_public_numerator ?? null,
    ownPublicDenominator: item.own_public_denominator ?? null,
    ownPublicCiPct: item.own_public_ci_pct ?? null,
    compBenchmarkCaliberCn: item.comp_benchmark_caliber_cn,
    insufficientSample: insufficient,
    isSample: false,
    category: item.category,
    title: item.title,
    summary: item.summary,
    langsSummary: item.langs_summary,
    sku: `${item.product_title} · ${item.sku}`,
    metric: {
      rateLabel: item.rate_label,
      rate: insufficient || item.rate_pct === null ? '样本不足' : `${item.rate_pct.toFixed(2)}%`,
      ratePct: insufficient ? null : item.rate_pct,
      numerator: item.numerator,
      denominator: item.denominator,
      range95:
        insufficient || !item.ci_pct
          ? '样本不足（不出区间）'
          : `${item.ci_pct[0].toFixed(2)}% – ${item.ci_pct[1].toFixed(2)}%`,
      delta: item.delta_text,
      deltaPp: insufficient ? null : item.delta_pp,
      deltaWindowLabel: item.delta_window_label,
      deltaDetail: item.delta_detail,
      baseline: item.baseline_text,
    },
    roleOrder: roleRecord(item.role_order, item.is_safety ? 0 : 99),
    roleNote: roleRecord(item.role_note, item.summary),
    subIssues: filterSubIssuesForFinding(item.sub_issues, {
      layer: item.layer,
      themeId: item.theme_id,
      isSafety: item.is_safety,
    }),
    competitorCount: item.competitor_count ?? null,
    competitorMedianRatePct: item.competitor_median_rate_pct ?? null,
    deltaVsCompPp: item.delta_vs_comp_pp ?? null,
    competitorPainRatePct: item.competitor_pain_rate_pct ?? null,
    competitorPainQuotes: (item.competitor_pain_quotes ?? []).map((q) => mapQuote(q, item.product_title)),
    totalQuotesCount: item.total_quotes_count ?? item.quotes.length,
    quotes: alignedQuotes,
    counterQuotes: (item.counter_quotes ?? []).map((q) => mapQuote(q, item.product_title)),
    weeklyTrend: (item.weekly_trend ?? []).map((pt) => ({
      label: pt.label,
      numerator: pt.numerator,
      denominator: pt.denominator,
      ratePct: pt.rate_pct,
    })),
    sourceBreakdown: (item.source_breakdown ?? []).map((s) => ({
      domain: s.domain,
      labelCn: s.label_cn,
      count: s.count,
    })),
    labelMethodNote: item.label_method_note,
    workflowStep: item.workflow_step ?? 1,
    causeConfirmed: Boolean(item.cause_confirmed),
    actionStatusLabel: item.action_status_cn ?? null,
    handoffState: item.handoff_state ?? 'none',
    activeAction: item.active_action ?? null,
    handoffTarget: formatSageExpertDisplay(item.handoff_target, item.layer === 'opportunity'),
  };
}
