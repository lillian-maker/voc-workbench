/**
 * Category-agnostic frontend defense-in-depth filter for concrete sub-issues (risk cards)
 * and selling-point breakdowns (opportunity cards).
 *
 * Enforces PRD v1.2 rules:
 *   1. Strict sentiment polarity isolation (risk cards never show positive tags;
 *      opportunity cards never show negative fault tags).
 *   2. Zero hardcoded single-category (bottle-warmer) allow-lists.
 *   3. Suppresses vague catch-all labels ("其他...") when they exceed 50% of cluster counts.
 */

export interface SubIssueTag {
  label: string;
  count: number;
}

const POSITIVE_STEMS = [
  '好评',
  '满意',
  '推荐',
  '值得买',
  '物超所值',
  '省心',
  '好用',
  '安心',
  '正向卖点',
  '超预期',
  '性价比高',
];

const NEGATIVE_STEMS = [
  '故障',
  '失灵',
  '损坏',
  '破损',
  '失效',
  '隐患',
  '异常',
  '差评',
  '漏水',
  '渗漏',
  '过热',
  '发烫',
  '冒烟',
  '异味',
  '开裂',
  '变形',
  '异响',
  '生锈',
  '水垢',
  '残留',
  '污渍',
  '漏发',
  '错发',
  '具体问题',
  '不适配',
  '偏慢',
  '不足',
];

const NON_SAFETY_CROSS_THEME_STEMS = [
  '电池续航',
  '续航衰减',
  '包装破损',
  '外观审美',
  '价格偏高',
  '客服态度',
];

export function filterSubIssuesForFinding(
  items: readonly SubIssueTag[] | undefined,
  opts: {
    layer: 'urgent' | 'opportunity';
    themeId?: string | null;
    isSafety?: boolean;
  }
): SubIssueTag[] {
  if (!items || items.length === 0) return [];
  const isOpportunity = opts.layer === 'opportunity' && !opts.isSafety;
  const blockedStems = isOpportunity ? NEGATIVE_STEMS : POSITIVE_STEMS;

  const polaritySafe = items.filter((item) => {
    const label = (item?.label || '').trim();
    if (!label || item.count <= 0) return false;
    if (blockedStems.some((stem) => label.includes(stem))) return false;
    if (opts.isSafety && NON_SAFETY_CROSS_THEME_STEMS.some((stem) => label.includes(stem))) return false;
    return true;
  });

  const totalCount = polaritySafe.reduce((sum, item) => sum + item.count, 0);
  if (totalCount <= 0) return [];

  const nonCatchAll = polaritySafe.filter((item) => !item.label.startsWith('其他'));
  const catchAllCount = polaritySafe
    .filter((item) => item.label.startsWith('其他'))
    .reduce((sum, item) => sum + item.count, 0);

  if (catchAllCount > 0 && catchAllCount / totalCount > 0.5) {
    return nonCatchAll;
  }
  return polaritySafe;
}
