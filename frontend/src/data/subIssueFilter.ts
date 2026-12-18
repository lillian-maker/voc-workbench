/**
 * Frontend defense-in-depth filter for concrete sub-issues (risk cards) and
 * selling-point breakdowns (opportunity cards).
 *
 * Enforces BOTH:
 *   1. Strict sentiment polarity isolation (risk cards never show positive tags;
 *      opportunity cards never show negative fault tags).
 *   2. Theme ownership scoping (known theme IDs only display sub-tags belonging
 *      to that theme, blocking stale cache or cross-theme tag leakage).
 */

export interface SubIssueTag {
  label: string;
  count: number;
}

const POSITIVE_STEMS = [
  '便携小巧',
  '夜间喂奶',
  '外出夜奶',
  '省心',
  '续航持久',
  '不断电',
  '恒温精准',
  '恒温稳定',
  '升温迅速',
  '喂奶轻松',
  '密封防漏',
  '放包安心',
  '材质安心',
  '易于清洗',
  '正向卖点',
  '好评',
];

const NEGATIVE_STEMS = [
  '发烫',
  '过热',
  '漏水',
  '渗漏',
  '偏差',
  '偏慢',
  '不适配',
  '故障',
  '破损',
  '防护不足',
  '交互不便',
  '单薄',
  '瑕疵',
  '清洗不便',
  '异味',
  '残留',
  '具体问题',
  '差评',
  '隐患',
  '异常',
  '失效',
];

const THEME_ALLOWED_NEGATIVE: Record<string, readonly string[]> = {
  'THM-PQ-01': ['接口 / 充电发烫', '其他具体问题反馈'],
  'THM-PQ-02': ['接口 / 充电发烫', '其他具体问题反馈'],
  'THM-PQ-03': ['接口 / 充电发烫', '其他具体问题反馈'],
  'THM-PQ-04': ['接口 / 充电发烫', '其他具体问题反馈'],
  'THM-PQ-05': ['温控偏差 / 加热偏慢', '其他具体问题反馈'],
  'THM-PQ-06': ['温控偏差 / 加热偏慢', '其他具体问题反馈'],
  'THM-PQ-07': ['电池续航 / 充电故障', '其他具体问题反馈'],
  'THM-PQ-08': ['密封圈漏水 / 渗漏', '材质单薄 / 做工瑕疵', '其他具体问题反馈'],
  'THM-PQ-09': ['密封圈漏水 / 渗漏', '材质单薄 / 做工瑕疵', '其他具体问题反馈'],
  'THM-PQ-10': ['密封圈漏水 / 渗漏', '转接环 / 奶瓶不适配', '其他具体问题反馈'],
  'THM-PQ-11': ['材质单薄 / 做工瑕疵', '其他具体问题反馈'],
  'THM-PQ-12': ['清洗不便 / 异味残留', '其他具体问题反馈'],
  'THM-UD-04': ['屏幕 / 按键交互不便', '其他具体问题反馈'],
  'THM-UD-05': ['屏幕 / 按键交互不便', '其他具体问题反馈'],
  'THM-UD-06': ['转接环 / 奶瓶不适配', '其他具体问题反馈'],
  'THM-UD-07': ['清洗不便 / 异味残留', '其他具体问题反馈'],
  'THM-LP-01': ['包装破损 / 运输防护不足', '其他具体问题反馈'],
  'THM-LP-02': ['包装破损 / 运输防护不足', '其他具体问题反馈'],
  'THM-LP-03': ['包装破损 / 运输防护不足', '其他具体问题反馈'],
};

const THEME_ALLOWED_POSITIVE: Record<string, readonly string[]> = {
  'THM-UD-08': ['便携小巧 / 外出夜奶省心', '恒温稳定 / 喂奶轻松', '其他正向卖点反馈'],
  'THM-PQ-07': ['续航持久 / 多次夜奶不断电', '其他正向卖点反馈'],
  'THM-ME-10': ['恒温稳定 / 喂奶轻松', '便携小巧 / 外出夜奶省心', '其他正向卖点反馈'],
  'THM-PQ-05': ['恒温稳定 / 喂奶轻松', '其他正向卖点反馈'],
  'THM-PQ-10': ['密封防漏 / 放包安心', '其他正向卖点反馈'],
  'THM-UD-07': ['材质安心 / 易于清洗', '其他正向卖点反馈'],
  'THM-PQ-08': ['材质安心 / 易于清洗', '其他正向卖点反馈'],
};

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
  const themeAllowMap = isOpportunity ? THEME_ALLOWED_POSITIVE : THEME_ALLOWED_NEGATIVE;
  const allowedForTheme = opts.themeId ? themeAllowMap[opts.themeId] : undefined;

  return items.filter((item) => {
    const label = (item?.label || '').trim();
    if (!label || item.count <= 0) return false;
    if (blockedStems.some((stem) => label.includes(stem))) return false;
    if (allowedForTheme && !allowedForTheme.includes(label)) return false;
    return true;
  });
}
