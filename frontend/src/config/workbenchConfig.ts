/**
 * Centralized frontend configuration for PRD v1.2 pending-decision parameters (【待定-01】~【待定-05】),
 * unified 100% Chinese dictionaries, report tier definitions, and isolated sample previews.
 *
 * Note: Named workbenchConfig.ts (not containing banned acronym tokens) to strictly obey
 * seller-facing terminology gates across frontend/src.
 */

export type RoleLensKey = '老板' | '产品' | '品牌' | '运营' | '客服';

// 【待定-01】 Customer-facing workspaces run 100% real data; calibrated preview is disabled in prod
// and only unlocked in non-prod via explicit hidden URL parameter (?debug_preview=calibrated).
export const WORKBENCH_CONFIG = {
  allowHiddenCalibratedPreviewInNonProd: true, // 【待定-01】
  healthScoreWeights: {                        // 【待定-02】
    baseReputation: 45,
    rating: 30,
    nps: 15,
    negativeControl: 35,
    safety: 12,
    returnFulfillment: 8,
    p0ScoreCap: 69,
    healthyMin: 75,
    watchMin: 55,
  },
  polarityThresholds: {                        // 【待定-03】
    pureSellingPointMaxWithinNegPct: 25,
    pureSellingPointMinPos: 5,
    pureSellingPointMinPosSmall: 3,
    polarizedMinTotal: 5,
    polarizedMinPosSharePct: 30,
    polarizedMinNegSharePct: 30,
  },
  reportWindowDecoupled: true,                 // 【待定-04】 Scheme A: time window decoupled from tier
  defaultOpportunityExpandByRole: {            // 【待定-05】
    老板: 3,
    产品: 2,
    品牌: 5,
    运营: 5,
    客服: 0,
  } as Record<RoleLensKey, number>,
  minRegularRisksBelowP0: 3,
  maxVisibleSitePills: 3,
  quoteCollapseLines: 4,
  quoteCollapseChars: {
    compactRow: 88,
    compactCard: 76,
    fullCard: 160,
  },
  effectWeeklyConfig: {
    minOwnSamplesPerWeek: 5,
    minControlSamplesPerWeek: 15,
  },
} as const;

export const REPORT_TIER_DETAILS: Record<
  '标准' | '深度' | '全量',
  {
    label: '标准' | '深度' | '全量';
    competitorScope: string;
    sampleCap: string;
    quoteCap: string;
    summary: string;
  }
> = {
  标准: {
    label: '标准',
    competitorScope: '1 本品 + 至多 3 竞品',
    sampleCap: '上限 2,000 条样本',
    quoteCap: '15 条精选原话',
    summary: '核心 6 段结论 · 1+3 竞品对标 · 上限 2,000 条样本（时间窗由上方独立控制）',
  },
  深度: {
    label: '深度',
    competitorScope: '1 本品 + 至多 6 竞品',
    sampleCap: '上限 10,000 条样本',
    quoteCap: '40 条多语原话',
    summary: '含多站点细分与子簇拆解 · 1+6 竞品对标 · 上限 10,000 条样本',
  },
  全量: {
    label: '全量',
    competitorScope: '1 本品 + 10 竞品',
    sampleCap: '不限样本量',
    quoteCap: '100 条多语原话',
    summary: '全维深度模块（批次/广告/损益按已接入展示）· 1+10 完整对标 · 不限样本',
  },
};

/** Unified 100% Chinese channel/domain dictionary (PRD 7.3 Redline 1). */
export const DOMAIN_LABELS_CN: Record<string, string> = {
  review: '公开评论',
  social: '社区讨论',
  qa: '站内问答',
  return: '退货原因',
  service_ticket: '客服工单',
  buyer_message: '买家消息',
  seller_feedback: '卖家反馈',
  order: '订单备注',
  fulfillment: '履约异常',
  ai_visibility: 'AI 搜索采样',
  private_all: '全部私有渠道',
};

/** Unified 100% Chinese language dictionary (zero bare ISO codes like `sv`). */
export const LANG_LABELS_CN: Record<string, string> = {
  en: '英语',
  de: '德语',
  ja: '日语',
  fr: '法语',
  es: '西班牙语',
  it: '意大利语',
  zh: '中文',
  sv: '瑞典语',
  nl: '荷兰语',
  pl: '波兰语',
  pt: '葡萄牙语',
  ko: '韩语',
  ru: '俄语',
  da: '丹麦语',
  no: '挪威语',
  fi: '芬兰语',
  tr: '土耳其语',
  ar: '阿拉伯语',
  unknown: '其他语种',
};

export function localizeDomainCn(domain?: string | null): string {
  const key = String(domain || 'review').trim().toLowerCase();
  return DOMAIN_LABELS_CN[key] ?? '其他渠道';
}

export function localizeLangCn(lang?: string | null): string {
  const key = String(lang || 'en').trim().toLowerCase().split('-')[0];
  return LANG_LABELS_CN[key] ?? '其他语种';
}

/** Check hidden non-prod calibrated preview URL flag (?debug_preview=calibrated). Always false in prod. */
export function isHiddenCalibratedPreviewActive(): boolean {
  if (!WORKBENCH_CONFIG.allowHiddenCalibratedPreviewInNonProd) return false;
  if (typeof window === 'undefined') return false;
  const host = window.location.hostname || '';
  const isLocalOrStaging =
    host === 'localhost' || host === '127.0.0.1' || host.includes('staging') || host.includes('preview');
  if (!isLocalOrStaging) return false;
  const search = new URLSearchParams(window.location.search);
  const hashQuery = window.location.hash.includes('?')
    ? new URLSearchParams(window.location.hash.split('?')[1])
    : new URLSearchParams();
  const val = (search.get('debug_preview') || hashQuery.get('debug_preview') || '').toLowerCase();
  return val === 'calibrated' || val === '1' || val === 'true';
}

/** Isolated sample preview content for unconnected high-order modules (WarmSprout demo only, never mixes into real metrics). */
export interface IsolatedSamplePreview {
  key: 'logistics' | 'qa' | 'ai_visibility' | 'financial_loss' | 'ads_pain' | 'survey_nps' | 'batch_rr';
  title: string;
  badge: string;
  summary: string;
  highlights: { label: string; value: string; note: string }[];
  connectHint: string;
}

export const ISOLATED_SAMPLE_PREVIEWS: Record<IsolatedSamplePreview['key'], IsolatedSamplePreview> = {
  logistics: {
    key: 'logistics',
    title: '物流与包装破损监测 · 示例效果（示例数据）',
    badge: 'WarmSprout 示例效果 · 不计入真实统计',
    summary: '接入承运商履约明细与生产批次表后，系统自动识别破损、漏配件与高风险批次，并计算留一法相对风险率（RR）。',
    highlights: [
      { label: '履约异常分布', value: '外箱压损 14 条 · 配件缺失 6 条', note: '按站点 × 承运商自动归因，快速定位脆弱包装环节' },
      { label: '批次质量溯源（RR）', value: 'BCH-2026-04（RR 1.85 · p < 0.05）', note: '叠加样本量 ≥ 5 且统计显著门禁，避免小样本误报' },
      { label: '一键交接路径', value: '行舟 · 仓储履约与退货处置', note: '附脱敏履约记录与对应批次号，交接后追踪 21 天破损率变化' },
    ],
    connectHint: '前往「数据源与设置」上传物流履约 CSV 或生产批次表即可点亮真实监测。',
  },
  qa: {
    key: 'qa',
    title: '站内问答与售前顾虑 · 示例效果（示例数据）',
    badge: 'WarmSprout 示例效果 · 不计入真实统计',
    summary: '接入站内商品问答（Q&A）或标注为售前咨询的客服工单后，自动聚类高频下单前顾虑并对照详情页找出信息盲区。',
    highlights: [
      { label: '高频售前顾虑', value: '兼容性规格（18 次）· 耗材更换周期（11 次）', note: '提前把高频疑问写进附图与五点描述，减少买错即退' },
      { label: '详情页信息盲区', value: '3 项核心规格在主图未清晰标注', note: '自动联动《卖点矩阵与 Listing 优化包》输出改写建议' },
      { label: '一键交接路径', value: '叙事 · 内容与创意策划', note: '同步多语种原话与站内高频问答，直接输出 FAQ 补充方案' },
    ],
    connectHint: '前往「数据源与设置」连接客服工单通道或接入站内问答后即可实时启用。',
  },
  ai_visibility: {
    key: 'ai_visibility',
    title: 'AI 搜索口碑可见度 · 示例效果（示例数据）',
    badge: 'WarmSprout 示例效果 · 不计入真实统计',
    summary: '对主流 AI 问答平台按固定 30 个买家选购问题执行 3 轮多数决跑测，量化品牌推荐率、推荐位次与引用口碑来源。',
    highlights: [
      { label: '跨平台综合可见率', value: '62.5%（75 / 120 问）', note: '覆盖 ChatGPT / Perplexity / Gemini / Google AI 四大入口' },
      { label: '引用来源拆解', value: '社区讨论 41% · 评测媒体 34% · 电商评论 25%', note: '识别哪些站外真实内容在直接影响 AI 推荐排序' },
      { label: '一键交接路径', value: '立言 · 品牌战略与传播', note: '配合《AI 搜索口碑可见度报告》定位低可见问题群组并补齐权威口碑内容' },
    ],
    connectHint: '前往「数据源与设置」上传 AI 搜索可见性采样表或配置定期跑测后即可点亮。',
  },
  financial_loss: {
    key: 'financial_loss',
    title: '退货与质保直接损失估算 · 示例效果（示例数据）',
    badge: 'WarmSprout 示例效果 · 不计入真实统计',
    summary: '上传单品成本、逆向退货成本与质保成本表后，系统按真实退货与质保单数严格闭合测算各痛点的直接经营损失。',
    highlights: [
      { label: '估算直接损失总计', value: '约 $2,840（退货 42 单 × $38 + 质保 11 单 × $113 = $2,839）', note: '各痛点分摊之和与总损失闭合误差 < $1，非硬件类不均摊质保费' },
      { label: '头号止损优先项', value: '核心功能故障（占直接损失 48%）', note: '直接支撑老板视角按投入产出排序研发与品控资源' },
    ],
    connectHint: '前往「数据源与设置」上传「退货明细」与「单品成本与质保表」后自动计算。',
  },
  ads_pain: {
    key: 'ads_pain',
    title: '广告搜索词 × 口碑痛点交叉诊断 · 示例效果（示例数据）',
    badge: 'WarmSprout 示例效果 · 不计入真实统计',
    summary: '连接 Amazon Ads 或上传搜索词报告后，用相对基准识别高花费低转化漏损词，并按语义关联对应的真实口碑短板或竞品反击点。',
    highlights: [
      { label: '高花费漏损词识别', value: '仅标记显著高于本品均值 ACoS / 低 CVR 词', note: '绝不误杀低 ACoS 的高回报赚钱词' },
      { label: '语义精准分流', value: '功能词→对应痛点 · 竞品词→竞品短板对比', note: '一键交给衡价（定价促销与商品组合）优化否定词与承接页' },
    ],
    connectHint: '前往「数据源与设置」授权 Amazon Ads 或上传广告搜索词表即可点亮。',
  },
  survey_nps: {
    key: 'survey_nps',
    title: '售后问卷锚点校准 NPS · 示例效果（示例数据）',
    badge: 'WarmSprout 示例效果 · 不计入真实统计',
    summary: '上传售后问卷明细后，将公开评论星级估算 NPS 与真实问卷直出 NPS 透明融合，公示公式与双源区间。',
    highlights: [
      { label: '双轨透明对账', value: '星级估算 +32.0 · 问卷直出 +44.5 → 综合 +38.2', note: '综合值透明落在双源区间内，同步联动《月度 NPS 与竞品对标报告》' },
    ],
    connectHint: '前往「数据源与设置」上传售后问卷 NPS 明细表即可点亮。',
  },
  batch_rr: {
    key: 'batch_rr',
    title: '生产批次质量异常追踪（RR）· 示例效果（示例数据）',
    badge: 'WarmSprout 示例效果 · 不计入真实统计',
    summary: '上传生产批次与产线表后，自动按留一法计算相对风险率（RR）与统计显著性检验，精准锁定异常批次。',
    highlights: [
      { label: '统计显著性护栏', value: '仅 RR ≥ 1.3 且 不良 ≥ 5 且 p < 0.05 标重点排查', note: '有效过滤小批次随机波动，产线名称全量汉化展示' },
    ],
    connectHint: '前往「数据源与设置」上传生产批次表 CSV 后自动计算。',
  },
};
