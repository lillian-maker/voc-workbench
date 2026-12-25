export type RolePerspective = '老板' | '产品' | '品牌' | '运营' | '客服';

export const ROLES: RolePerspective[] = ['老板', '产品', '品牌', '运营', '客服'];

export interface FiveTupleMetric {
  rateLabel: string;
  rate: string;
  ratePct?: number | null;
  numerator: number;
  denominator: number;
  range95: string;
  delta: string;
  deltaPp?: number | null;
  deltaWindowLabel?: string;
  deltaDetail?: string;
  baseline: string;
}

export interface OriginalQuote {
  id: string;
  lang: string;
  langLabel: string;
  platform: string;
  sourceDomain?: string;
  rating: number | null;
  date: string;
  buyerTag: string;
  original: string;
  zh: string;
  sku: string;
  countryCode?: string | null;
  hasStarSentimentConflict?: boolean;
  relationNote?: string;
}

export interface FindingTrendPoint {
  label: string;
  numerator: number;
  denominator: number;
  ratePct: number;
}

export interface FindingSourceItem {
  domain: string;
  labelCn: string;
  count: number;
}

export interface FindingItem {
  id: string;
  productId: string;
  productTitle?: string;
  themeId?: string;
  layer: 'urgent' | 'opportunity';
  opportunityType?: '主图卖点放大' | '竞品短板反击';
  priority: 'P0' | 'P1' | 'P2';
  priorityReason?: string;
  isSafety?: boolean;
  isBrandCompliance?: boolean;
  shortName?: string;
  counterQuotesExempt?: boolean;
  polarityState?: 'pure_advantage' | 'watch_positive' | 'polarized' | 'weakness' | 'neutral';
  polarityLabelCn?: string;
  isDifferentiatedAdvantage?: boolean;
  sellingPointBadgeCn?: string;
  withinNegRatePct?: number;
  listingCompliant?: boolean;
  opportunityScore?: number;
  ratedCount?: number;
  unratedCount?: number;
  oneStarCount?: number;
  oneStarSharePct?: number | null;
  csStarSummaryCn?: string;
  ownPublicRatePct?: number | null;
  ownPublicNumerator?: number | null;
  ownPublicDenominator?: number | null;
  ownPublicCiPct?: [number, number] | null;
  compBenchmarkCaliberCn?: string;
  insufficientSample?: boolean;
  isSample?: boolean;
  category: string;
  title: string;
  summary: string;
  langsSummary?: string;
  sku: string;
  metric: FiveTupleMetric;
  roleOrder: Record<RolePerspective, number>;
  roleNote: Record<RolePerspective, string>;
  subIssues?: { label: string; count: number }[];
  competitorCount?: number | null;
  competitorMedianRatePct?: number | null;
  deltaVsCompPp?: number | null;
  competitorPainRatePct?: number | null;
  competitorPainQuotes?: OriginalQuote[];
  totalQuotesCount?: number;
  quotes: OriginalQuote[];
  counterQuotes?: OriginalQuote[];
  weeklyTrend?: FindingTrendPoint[];
  sourceBreakdown?: FindingSourceItem[];
  labelMethodNote?: string;
  workflowStep?: number;
  causeConfirmed?: boolean;
  actionStatusLabel?: string | null;
  handoffState?: 'none' | 'in_progress' | 'closed_improved';
  activeAction?: {
    action_id: string;
    status: string;
    status_cn: string;
    created_at: string;
    launched_at?: string | null;
    title: string;
  } | null;
  handoffTarget: string;
}

export interface OtherScenarioTile {
  id: string;
  name: string;
  headline: string;
  metricText: string;
  status: '稳健' | '关注' | '机会' | '未接入' | '读取中' | '读取失败';
  detail: string;
  targetRoute: string;
  /** Illustrative figures until the matching data source runs for real. */
  sample?: boolean;
}

export interface EffectReviewItem {
  id: string;
  findingId: string;
  title: string;
  sku: string;
  expertName: string;
  appStatus: '专家已接收' | '方案已落地' | '21天口碑回看中' | '已达标待复检' | '反弹重开';
  syncedAt: string;
  sentimentDelta21d: string;
  ratingBefore: number;
  ratingAfter: number;
  method: 'DiD 双重差分' | 'ITS 中断时间序列' | '前后对比';
  retestSchedule: string;
  isP0: boolean;
  isRelapsed?: boolean;
  relapseNote?: string;
  series: {
    label: string;
    treatment: number;
    control: number;
    isIntervention?: boolean;
  }[];
  metric: FiveTupleMetric;
}

export interface MatrixCellData {
  value?: string;
  tone?: 'good' | 'warn' | 'bad' | 'neutral';
  emptyReason?: string;
  sampleCount?: number;
  quotes?: OriginalQuote[];
}

export const EXECUTION_COMMAND_PATTERNS = [
  '帮我写',
  '写一份',
  '写邮件',
  '发邮件',
  '改文案',
  '写文案',
  '生成文案',
  '写回复',
  '发公告',
  '起草',
  '改详情页',
  '帮我发',
  '直接执行',
];

export function isExecutionCommand(query: string): boolean {
  const q = query.trim();
  if (!q) return false;
  return EXECUTION_COMMAND_PATTERNS.some((kw) => q.includes(kw));
}

export const SAMPLE_QUOTES: Record<string, OriginalQuote[]> = {
  sealLeak: [
    {
      id: 'q-101',
      lang: 'EN',
      langLabel: '英语 (US)',
      platform: 'Amazon US',
      rating: 1,
      date: '2026-04-06',
      buyerTag: '美国站买家 #4821',
      sku: '暖芽 Pro 便携恒温调奶器',
      original:
        'After 3 weeks of daily travel use, the silicone sealing ring loosened and warm water leaked onto the charging port while warming milk in the car.',
      zh: '日常外出使用三周后，硅胶密封圈松动，在车内温奶时热水渗漏到充电口附近。',
    },
    {
      id: 'q-102',
      lang: 'DE',
      langLabel: '德语 (DE)',
      platform: 'Amazon DE',
      rating: 2,
      date: '2026-04-04',
      buyerTag: '德国站买家 #1193',
      sku: '暖芽 Pro 便携恒温调奶器',
      original:
        'Beim Aufwärmen auf 45 Grad tropft es leicht am Gewinde, wenn man den Deckel nicht extrem fest zudreht. Für unterwegs etwas riskant.',
      zh: '加热到 45 度时，如果盖子没有拧得非常紧，螺纹处会轻微滴水，外出携带存在安全隐患。',
    },
    {
      id: 'q-103',
      lang: 'JA',
      langLabel: '日语 (JP)',
      platform: 'Amazon JP',
      rating: 2,
      date: '2026-04-02',
      buyerTag: '日本站买家 #7740',
      sku: '暖芽 Pro 便携恒温调奶器',
      original:
        '外出先でバッグに入れた際、パッキンのズレでお湯が少し漏れてしまいました。温度精度は良いのに惜しいです。',
      zh: '外出放进妈咪包时，因为密封圈偏移导致热水轻微漏出。控温精度其实很好，挺可惜的。',
    },
  ],
  batteryTravel: [
    {
      id: 'q-201',
      lang: 'EN',
      langLabel: '英语 (US)',
      platform: 'Amazon US',
      rating: 5,
      date: '2026-04-07',
      buyerTag: '美国站买家 #6392',
      sku: '暖芽 Pro 便携恒温调奶器',
      original:
        'Lasts a full 6-hour flight with 5 bottle warmings on a single charge. Way faster than StarCare and actually fits our stroller cup holder.',
      zh: '单次充满电撑完 6 小时航班并温奶 5 次，比星护宝快得多，而且能稳稳放进婴儿车杯架。',
    },
    {
      id: 'q-202',
      lang: 'DE',
      langLabel: '德语 (DE)',
      platform: 'Shopify EU',
      rating: 5,
      date: '2026-04-05',
      buyerTag: '德国站买家 #2084',
      sku: '暖芽 Pro 便携恒温调奶器',
      original:
        'Akku hält den ganzen Tagesausflug durch und die 37°C-Einstellung stimmt exakt. Perfekt für Nachtfütterungen im Hotel.',
      zh: '电池能撑满一整天出游，37°C 档位非常精准，住酒店夜奶特别省心。',
    },
    {
      id: 'q-203',
      lang: 'JA',
      langLabel: '日语 (JP)',
      platform: 'Amazon JP',
      rating: 5,
      date: '2026-04-01',
      buyerTag: '日本站买家 #5518',
      sku: '暖芽 Pro 便携恒温调奶器',
      original:
        '新幹線での帰省中に大活躍。USB-Cでモバイルバッテリーからも充電できて本当に助かりました。',
      zh: '坐新干线回老家途中大显身手，支持 USB-C 接充电宝补电，真的帮了大忙。',
    },
  ],
  adapterGuide: [
    {
      id: 'q-301',
      lang: 'EN',
      langLabel: '英语 (US)',
      platform: 'Walmart US',
      rating: 3,
      date: '2026-04-06',
      buyerTag: '美国站买家 #3109',
      sku: '暖芽 Mini 轻享温奶杯',
      original:
        'Works great once set up, but the wide-neck adapter ring diagram in the manual was confusing and I almost returned it.',
      zh: '装好后很好用，但说明书里的宽口径转接环图示不够清晰，我差点直接退货了。',
    },
    {
      id: 'q-302',
      lang: 'DE',
      langLabel: '德语 (DE)',
      platform: 'Amazon DE',
      rating: 3,
      date: '2026-04-03',
      buyerTag: '德国站买家 #8841',
      sku: '暖芽 Mini 轻享温奶杯',
      original:
        'Welcher Adapter passt zu welcher Flasche? Eine kurze Tabelle direkt auf der Verpackung wäre extrem hilfreich.',
      zh: '哪个转接环对应哪款奶瓶？如果包装盒上直接印一张简明对照表会非常有帮助。',
    },
    {
      id: 'q-303',
      lang: 'JA',
      langLabel: '日语 (JP)',
      platform: 'Amazon JP',
      rating: 3,
      date: '2026-03-30',
      buyerTag: '日本站买家 #9012',
      sku: '暖芽 Mini 轻享温奶杯',
      original:
        '国内定番の広口哺乳瓶に合うリングの選び方が少し分かりにくかったです。',
      zh: '不太容易一眼看出常见宽口奶瓶该选哪一个转接环。',
    },
  ],
  nightFeedOpp: [
    {
      id: 'q-401',
      lang: 'EN',
      langLabel: '英语 (US)',
      platform: 'TikTok Shop US',
      rating: 5,
      date: '2026-04-07',
      buyerTag: '美国站买家 #7420',
      sku: '暖芽 Air 车载双模式暖奶器',
      original:
        'The soft amber night-light and silent beep-off mode saved our 2 AM feeds without waking the baby.',
      zh: '柔和琥珀小夜灯加上静音免提示音模式，凌晨两点喂奶完全不会吵醒宝宝。',
    },
    {
      id: 'q-402',
      lang: 'DE',
      langLabel: '德语 (DE)',
      platform: 'Amazon DE',
      rating: 5,
      date: '2026-04-02',
      buyerTag: '德国站买家 #4419',
      sku: '暖芽 Air 车载双模式暖奶器',
      original:
        'Endlich kein grelles blaues Display mehr im dunklen Schlafzimmer. Das sollte viel prominenter beworben werden.',
      zh: '黑暗卧室里终于没有刺眼的蓝光屏幕了，这个亮点应该更突出地展示出来。',
    },
    {
      id: 'q-403',
      lang: 'JA',
      langLabel: '日语 (JP)',
      platform: 'Amazon JP',
      rating: 5,
      date: '2026-03-29',
      buyerTag: '日本站买家 #2307',
      sku: '暖芽 Air 车载双模式暖奶器',
      original:
        '夜間モードの静音性が最高。寝室に置いても気になりません。',
      zh: '夜间模式的静音表现非常棒，放在卧室里完全不打扰。',
    },
  ],
};

/**
 * Illustrative-only preview cards shown strictly when a not-yet-connected seller
 * explicitly clicks "先看示例总览". Never rendered for connected workspaces and never handed off.
 */
export const DEMO_PREVIEW_FINDINGS: FindingItem[] = [
  {
    id: 'demo-safety-01',
    productId: '',
    layer: 'urgent',
    priority: 'P0',
    isSafety: true,
    isSample: true,
    category: '安全与渗漏',
    title: '便携温奶器硅胶密封圈在 45°C 频繁拧合后出现轻微渗漏并波及充电口',
    summary:
      '示例商家 WarmSprout 近 14 天在美/德/日三站集中出现 38 条相关差评，触发热液接触充电口的安全置顶提醒。',
    sku: '示例商品 · WarmSprout Pro',
    metric: {
      rateLabel: '安全渗漏提及率',
      rate: '3.12%',
      numerator: 38,
      denominator: 1218,
      range95: '2.21% – 4.26%',
      delta: '+1.64pp',
      baseline: '对比前 14 天 (1.48%)',
    },
    roleOrder: { 老板: 1, 产品: 1, 品牌: 1, 运营: 1, 客服: 1 },
    roleNote: {
      老板: '安全置顶项：建议立即启动批次排查与 Sage App 危机响应包。',
      产品: '安全置顶项：硅胶圈槽深公差与螺纹止口需优先复核。',
      品牌: '安全置顶项：防止社媒扩散，建议同步准备透明关怀说明。',
      运营: '安全置顶项：影响主推款星级，需监控退货率波动。',
      客服: '安全置顶项：近 7 天进线咨询上升，建议统一替换密封圈话术。',
    },
    quotes: SAMPLE_QUOTES.sealLeak,
    handoffTarget: '安界 · 产品合规与隐私',
  },
  {
    id: 'demo-opp-01',
    productId: '',
    layer: 'opportunity',
    priority: 'P2',
    isSample: true,
    category: '核心卖点放大',
    title: '单次充电续航与便携收纳成为买家主动提及的高频好评点',
    summary:
      '示例商家 WarmSprout 在 5 星评价中被高频称赞续航与便携，可提炼为主图与详情页首屏卖点。',
    sku: '示例商品 · WarmSprout Pro',
    metric: {
      rateLabel: '长续航好评占比',
      rate: '18.45%',
      numerator: 164,
      denominator: 889,
      range95: '15.95% – 21.16%',
      delta: '+4.30pp',
      baseline: '对比上周期 (14.15%)',
    },
    roleOrder: { 老板: 2, 产品: 2, 品牌: 2, 运营: 2, 客服: 2 },
    roleNote: {
      老板: '差异化抓手，适合出行季重点放大。',
      产品: '下一代可保持电芯规格并延续杯架兼容设计。',
      品牌: '极具传播力的真实用户外出场景。',
      运营: '建议移至详情页首屏对比图与广告核心标题。',
      客服: '售前咨询续航时可直接引用真实买家口碑。',
    },
    quotes: SAMPLE_QUOTES.batteryTravel,
    handoffTarget: '立言 · 品牌战略与传播',
  },
];

/** NPS and logistics tiles are built from live data on the overview; these two stay illustrative. */
export const SAMPLE_SCENARIO_TILES: OtherScenarioTile[] = [
  {
    id: 'os-qa',
    name: '站内问答与售前顾虑',
    headline: '高频未解问题 4 项',
    metricText: '转接环兼容 / 航空随身携带占比 62%',
    status: '关注',
    detail: '新增 27 条“能否过安检随身登机”提问，建议补齐 FAQ 说明。',
    targetRoute: '/workbench/new',
    sample: true,
  },
  {
    id: 'os-ai',
    name: 'AI 搜索口碑可见度',
    headline: '品类推荐位列第 2',
    metricText: '被提及率 34.5% (+5.1pp)',
    status: '机会',
    detail: '在“便携恒温调奶器续航对比”问答中引用率提升，夜奶场景仍有上升空间。',
    targetRoute: '/reports',
    sample: true,
  },
];

export const EFFECT_REVIEW_ITEMS: EffectReviewItem[] = [
  {
    id: 'er-01',
    findingId: 'f-safety-01',
    title: '暖芽 Pro 硅胶密封圈加厚改良与替换装关怀包',
    sku: '暖芽 Pro 便携恒温调奶器',
    expertName: '安界 · 产品合规与隐私',
    appStatus: '21天口碑回看中',
    syncedAt: '12 分钟前同步自 Sage App',
    sentimentDelta21d: '+11.4% 情绪回升',
    ratingBefore: 4.18,
    ratingAfter: 4.52,
    method: 'DiD 双重差分',
    retestSchedule: 'P0 安全复检：+7 天（已通过） / +30 天（倒计时 9 天）',
    isP0: true,
    metric: {
      rateLabel: '渗漏差评降幅',
      rate: '-62.5%',
      numerator: 14,
      denominator: 1180,
      range95: '0.68% – 1.98%',
      delta: '-1.94pp',
      baseline: '干预前 3.12% → 干预后 1.18%',
    },
    series: [
      { label: 'W-4', treatment: 74, control: 76 },
      { label: 'W-3', treatment: 71, control: 75 },
      { label: 'W-2', treatment: 66, control: 75 },
      { label: 'W-1', treatment: 64, control: 74, isIntervention: true },
      { label: 'W+1', treatment: 72, control: 74 },
      { label: 'W+2', treatment: 77, control: 75 },
      { label: 'W+3', treatment: 81, control: 75 },
    ],
  },
  {
    id: 'er-02',
    findingId: 'f-urgent-02',
    title: '暖芽 Mini 转接环对照图上线详情页与随箱卡片',
    sku: '暖芽 Mini 轻享温奶杯',
    expertName: '立言 · 品牌战略与传播',
    appStatus: '已达标待复检',
    syncedAt: '38 分钟前同步自 Sage App',
    sentimentDelta21d: '+8.9% 情绪回升',
    ratingBefore: 4.25,
    ratingAfter: 4.49,
    method: 'ITS 中断时间序列',
    retestSchedule: '常规复检：+30 天（已达标） / +90 天（2026-06-15）',
    isP0: false,
    metric: {
      rateLabel: '适配困惑降幅',
      rate: '-54.1%',
      numerator: 24,
      denominator: 768,
      range95: '2.01% – 4.62%',
      delta: '-3.69pp',
      baseline: '干预前 6.82% → 干预后 3.13%',
    },
    series: [
      { label: 'W-4', treatment: 72, control: 71 },
      { label: 'W-3', treatment: 70, control: 71 },
      { label: 'W-2', treatment: 69, control: 70 },
      { label: 'W-1', treatment: 68, control: 70, isIntervention: true },
      { label: 'W+1', treatment: 75, control: 71 },
      { label: 'W+2', treatment: 79, control: 71 },
      { label: 'W+3', treatment: 82, control: 72 },
    ],
  },
  {
    id: 'er-03',
    findingId: 'f-opp-01',
    title: '美东 FBA 礼盒缓冲内衬升级（防压损）',
    sku: '暖芽 Air 车载双模式暖奶器',
    expertName: '行舟 · 仓储履约与退货处置',
    appStatus: '反弹重开',
    syncedAt: '1 小时前同步自 Sage App',
    sentimentDelta21d: '-2.3% 出现反弹',
    ratingBefore: 4.41,
    ratingAfter: 4.34,
    method: '前后对比',
    retestSchedule: '+30 天复检未达标 → 已自动反弹重开，待专家二次排查',
    isP0: false,
    isRelapsed: true,
    relapseNote: '德国站新一批 DHL 末端派送破损提及回升至 3.4%，超过 2.0% 预警线。',
    metric: {
      rateLabel: '包装破损率',
      rate: '3.40%',
      numerator: 18,
      denominator: 529,
      range95: '2.02% – 5.32%',
      delta: '+1.50pp',
      baseline: '前 30 天低点 1.90% 回升',
    },
    series: [
      { label: 'W-4', treatment: 76, control: 77 },
      { label: 'W-3', treatment: 75, control: 77 },
      { label: 'W-2', treatment: 81, control: 76, isIntervention: true },
      { label: 'W-1', treatment: 83, control: 76 },
      { label: 'W+1', treatment: 80, control: 77 },
      { label: 'W+2', treatment: 75, control: 77 },
      { label: 'W+3', treatment: 72, control: 76 },
    ],
  },
];
