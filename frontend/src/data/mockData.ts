export type RolePerspective = '老板' | '产品' | '品牌' | '运营' | '客服';

export const ROLES: RolePerspective[] = ['老板', '产品', '品牌', '运营', '客服'];

export interface FiveTupleMetric {
  rateLabel: string;
  rate: string;
  numerator: number;
  denominator: number;
  range95: string;
  delta: string;
  baseline: string;
}

export interface OriginalQuote {
  id: string;
  lang: 'EN' | 'DE' | 'JA';
  langLabel: string;
  platform: string;
  rating: number;
  date: string;
  buyerTag: string;
  original: string;
  zh: string;
  sku: string;
}

export interface FindingItem {
  id: string;
  layer: 'urgent' | 'opportunity';
  priority: 'P0' | 'P1' | 'P2';
  isSafety?: boolean;
  category: string;
  title: string;
  summary: string;
  sku: string;
  metric: FiveTupleMetric;
  roleOrder: Record<RolePerspective, number>;
  roleNote: Record<RolePerspective, string>;
  quotes: OriginalQuote[];
  handoffTarget: string;
}

export interface OtherScenarioTile {
  id: string;
  name: string;
  headline: string;
  metricText: string;
  status: '稳健' | '关注' | '机会';
  detail: string;
  targetRoute: string;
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

export interface ProductHealthItem {
  id: string;
  name: string;
  skuCode: string;
  brand: string;
  isSelf: boolean;
  healthScore: number;
  rating: number;
  reviewCount: number;
  safetyAlerts: number;
  npsEstimate: number;
  positiveRate: string;
  topIssue: string;
  topStrength: string;
  trend: number[];
}

export interface MatrixCellData {
  value?: string;
  tone?: 'good' | 'warn' | 'bad' | 'neutral';
  emptyReason?: string;
  sampleCount?: number;
  quotes?: OriginalQuote[];
}

export interface MatrixDimension {
  key: string;
  label: string;
}

export interface ReportTemplate {
  id: string;
  title: string;
  category: string;
  updatedAt: string;
  scope: string;
  sampleSize: number;
  status: '已生成' | '周期更新';
  sections: {
    heading: string;
    body: string;
    bullets: string[];
  }[];
}

export interface ConnectorItem {
  id: string;
  name: string;
  region: string;
  category: string;
  status: '已连接' | '审批过渡期' | '未连接';
  authLevel: string;
  lastSync: string;
  recordCount: string;
  upgradePreview?: {
    targetLevel: string;
    unlockedGaps: string[];
  };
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

export const OVERVIEW_FINDINGS: FindingItem[] = [
  {
    id: 'f-safety-01',
    layer: 'urgent',
    priority: 'P0',
    isSafety: true,
    category: '安全与渗漏',
    title: '便携温奶器硅胶密封圈在 45°C 频繁拧合后出现轻微渗漏并波及充电口',
    summary:
      '近 14 天在美/德/日三站集中出现 38 条相关差评，集中在第 3 周之后的硅胶圈位移，触发热液接触充电接口的高风险安全提醒。',
    sku: '暖芽 Pro 便携恒温调奶器',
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
    handoffTarget: '产品安全与客诉响应专家',
  },
  {
    id: 'f-urgent-02',
    layer: 'urgent',
    priority: 'P1',
    category: '安装指引与退货',
    title: '宽口径奶瓶转接环适配说明不清，导致 14 天内无故障退货上升',
    summary:
      '购买暖芽 Mini 的新客中，因无法快速匹配转接环而误判“不兼容”的评价占比达 6.8%，在北美与德国站尤为明显。',
    sku: '暖芽 Mini 轻享温奶杯',
    metric: {
      rateLabel: '适配困惑提及率',
      rate: '6.82%',
      numerator: 52,
      denominator: 762,
      range95: '5.14% – 8.85%',
      delta: '+2.10pp',
      baseline: '对比上月均值 (4.72%)',
    },
    roleOrder: { 老板: 3, 产品: 2, 品牌: 3, 运营: 2, 客服: 2 },
    roleNote: {
      老板: '无故障退货拉低毛利约 1.8%，投入产出比极高。',
      产品: '建议外盒与瓶身增加二维码图示对照表。',
      品牌: '开箱第一印象受损，影响口碑推荐意愿。',
      运营: 'Listing 附图第 3 张补充常见奶瓶口径适配图可快速止损。',
      客服: '高频重复咨询项，建议在自动回复置顶适配对照卡片。',
    },
    quotes: SAMPLE_QUOTES.adapterGuide,
    handoffTarget: '商品运营与详情页专家',
  },
  {
    id: 'f-opp-01',
    layer: 'opportunity',
    priority: 'P1',
    category: '核心卖点放大',
    title: '“单次充电 6 小时航班温奶 5 次”成为压倒头部竞品星护宝的第一好评点',
    summary:
      '相比主要竞品星护宝（平均 2.8 次续航），暖芽 Pro 的长续航与婴儿车杯架适配在 5 星评价中被主动对比提及 164 次，但当前主图尚未突出。',
    sku: '暖芽 Pro 便携恒温调奶器',
    metric: {
      rateLabel: '长续航好评占比',
      rate: '18.45%',
      numerator: 164,
      denominator: 889,
      range95: '15.95% – 21.16%',
      delta: '+4.30pp',
      baseline: '领先星护宝 +9.7pp',
    },
    roleOrder: { 老板: 2, 产品: 4, 品牌: 2, 运营: 2, 客服: 4 },
    roleNote: {
      老板: '高溢价差异化抓手，适合暑期出行季重点放大。',
      产品: '下一代可保持电芯规格，继续强化杯架直径兼容。',
      品牌: '极具传播力的“一次充电飞完全程”真实用户场景。',
      运营: '建议移至详情页首屏对比图与广告核心标题。',
      客服: '售前咨询续航时可直接引用真实多站买家口碑。',
    },
    quotes: SAMPLE_QUOTES.batteryTravel,
    handoffTarget: '品牌增长与投放专家',
  },
  {
    id: 'f-opp-02',
    layer: 'opportunity',
    priority: 'P2',
    category: '细分人群破圈',
    title: '“琥珀柔光 + 静音夜奶模式”在卧室场景口碑极佳，竞品普遍存在蓝光刺眼痛点',
    summary:
      '暖芽 Air 的夜间静音与柔光体验收获 94.2% 正向反馈，而 3 个头部竞品的夜间屏幕刺眼差评合计超过 210 条，具备明显切入窗口。',
    sku: '暖芽 Air 车载双模式暖奶器',
    metric: {
      rateLabel: '夜奶静音正向率',
      rate: '13.90%',
      numerator: 91,
      denominator: 655,
      range95: '11.34% – 16.79%',
      delta: '+3.15pp',
      baseline: '对比上月 (10.75%)',
    },
    roleOrder: { 老板: 4, 产品: 3, 品牌: 2, 运营: 3, 客服: 3 },
    roleNote: {
      老板: '可拓宽“车载+卧室夜奶”双场景客单覆盖。',
      产品: '柔光档位记忆功能呼声较高，可纳入迭代清单。',
      品牌: '适合达人实测“凌晨两点不吵醒宝宝”短视频素材。',
      运营: '建议新增“卧室夜奶静音”关键词投放组。',
      客服: '针对夜间使用顾虑的买家，重点强调无提示音模式。',
    },
    quotes: SAMPLE_QUOTES.nightFeedOpp,
    handoffTarget: '内容种草与社媒专家',
  },
];

export const OTHER_SCENARIO_TILES: OtherScenarioTile[] = [
  {
    id: 'os-nps',
    name: '推荐意愿 (NPS 估算)',
    headline: '估算净推荐值 +46',
    metricText: '近 30 天 +3.2 · 基于公开评论估算',
    status: '稳健',
    detail: '北美与日本站推荐意愿稳定上升，德国站受密封圈反馈影响回落 4 分。',
    targetRoute: '/products/ws-pro',
  },
  {
    id: 'os-logistics',
    name: '物流与包装破损',
    headline: '包装压损率 1.9%',
    metricText: '19 / 1,004 · 较上月 -0.6pp',
    status: '稳健',
    detail: '美东 FBA 仓外盒边角压痕已明显下降，德国 DHL 末端缓冲仍需关注。',
    targetRoute: '/products/ws-pro',
  },
  {
    id: 'os-qa',
    name: '站内问答与售前顾虑',
    headline: '高频未解问题 4 项',
    metricText: '转接环兼容 / 航空随身携带占比 62%',
    status: '关注',
    detail: '新增 27 条“能否过安检随身登机”提问，建议补齐 FAQ 说明。',
    targetRoute: '/workbench/new',
  },
  {
    id: 'os-ai',
    name: 'AI 搜索口碑可见度',
    headline: '品类推荐位列第 2',
    metricText: '被提及率 34.5% (+5.1pp)',
    status: '机会',
    detail: '在“便携恒温调奶器续航对比”问答中引用率提升，夜奶场景仍有上升空间。',
    targetRoute: '/reports',
  },
];

export const EFFECT_REVIEW_ITEMS: EffectReviewItem[] = [
  {
    id: 'er-01',
    findingId: 'f-safety-01',
    title: '暖芽 Pro 硅胶密封圈加厚改良与替换装关怀包',
    sku: '暖芽 Pro 便携恒温调奶器',
    expertName: '产品安全与客诉响应专家',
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
    expertName: '商品运营与详情页专家',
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
    expertName: '供应链与包装体验专家',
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

export const PRODUCTS_HEALTH: ProductHealthItem[] = [
  {
    id: 'ws-pro',
    name: '暖芽 Pro 便携恒温调奶器',
    skuCode: 'WS-PRO-01',
    brand: '暖芽母婴 WarmSprout',
    isSelf: true,
    healthScore: 84,
    rating: 4.52,
    reviewCount: 2840,
    safetyAlerts: 1,
    npsEstimate: 48,
    positiveRate: '86.4%',
    topIssue: '硅胶密封圈高频使用后轻微渗漏',
    topStrength: '单次充电续航 5 次温奶 + 控温精准',
    trend: [79, 80, 78, 81, 83, 84],
  },
  {
    id: 'ws-mini',
    name: '暖芽 Mini 轻享温奶杯',
    skuCode: 'WS-MINI-02',
    brand: '暖芽母婴 WarmSprout',
    isSelf: true,
    healthScore: 79,
    rating: 4.41,
    reviewCount: 1520,
    safetyAlerts: 0,
    npsEstimate: 41,
    positiveRate: '82.1%',
    topIssue: '宽口径奶瓶转接环适配说明不够直观',
    topStrength: '机身轻巧仅 310g，单手可操作',
    trend: [74, 75, 76, 77, 78, 79],
  },
  {
    id: 'ws-air',
    name: '暖芽 Air 车载双模式暖奶器',
    skuCode: 'WS-AIR-03',
    brand: '暖芽母婴 WarmSprout',
    isSelf: true,
    healthScore: 87,
    rating: 4.61,
    reviewCount: 1180,
    safetyAlerts: 0,
    npsEstimate: 54,
    positiveRate: '89.2%',
    topIssue: '德国站末端物流外盒轻微压痕',
    topStrength: '琥珀柔光小夜灯 + 静音夜奶模式',
    trend: [83, 84, 85, 86, 87, 87],
  },
];

export const MATRIX_DIMENSIONS: MatrixDimension[] = [
  { key: 'heatingSpeed', label: '加热速度' },
  { key: 'battery', label: '电池续航' },
  { key: 'sealSafety', label: '密封与安全' },
  { key: 'cleaning', label: '清洗便利性' },
  { key: 'nightMode', label: '夜奶静音柔光' },
  { key: 'deMarket', label: '德国站表现' },
];

export interface CompetitorMatrixRow {
  id: string;
  brand: string;
  product: string;
  isSelf?: boolean;
  rating: number;
  samples: number;
  cells: Record<string, MatrixCellData>;
}

export const COMPARISON_MATRIX_1_PLUS_10: CompetitorMatrixRow[] = [
  {
    id: 'ws-pro',
    brand: '暖芽母婴 (本品)',
    product: '暖芽 Pro 便携恒温调奶器',
    isSelf: true,
    rating: 4.52,
    samples: 2840,
    cells: {
      heatingSpeed: { value: '88% 正向 (3.2分)', tone: 'good', sampleCount: 412, quotes: SAMPLE_QUOTES.batteryTravel },
      battery: { value: '91% 正向 (5次/充)', tone: 'good', sampleCount: 389, quotes: SAMPLE_QUOTES.batteryTravel },
      sealSafety: { value: '3.1% 渗漏提醒', tone: 'bad', sampleCount: 1218, quotes: SAMPLE_QUOTES.sealLeak },
      cleaning: { value: '84% 正向', tone: 'good', sampleCount: 274, quotes: SAMPLE_QUOTES.adapterGuide },
      nightMode: { value: '86% 正向', tone: 'good', sampleCount: 196, quotes: SAMPLE_QUOTES.nightFeedOpp },
      deMarket: { value: '4.38 星 (612条)', tone: 'warn', sampleCount: 612, quotes: SAMPLE_QUOTES.sealLeak },
    },
  },
  {
    id: 'c-01',
    brand: '星护宝 StarCare',
    product: 'TravelWarm X2',
    rating: 4.35,
    samples: 3420,
    cells: {
      heatingSpeed: { value: '82% 正向', tone: 'good', sampleCount: 510, quotes: SAMPLE_QUOTES.batteryTravel },
      battery: { value: '64% 正向 (2.8次)', tone: 'warn', sampleCount: 468, quotes: SAMPLE_QUOTES.batteryTravel },
      sealSafety: { value: '1.8% 渗漏提及', tone: 'neutral', sampleCount: 920, quotes: SAMPLE_QUOTES.sealLeak },
      cleaning: { value: '71% 正向', tone: 'warn', sampleCount: 318, quotes: SAMPLE_QUOTES.adapterGuide },
      nightMode: { value: '58% 正向 (蓝光刺眼)', tone: 'bad', sampleCount: 215, quotes: SAMPLE_QUOTES.nightFeedOpp },
      deMarket: { value: '4.29 星 (840条)', tone: 'neutral', sampleCount: 840, quotes: SAMPLE_QUOTES.sealLeak },
    },
  },
  {
    id: 'c-02',
    brand: '贝暖家 BabyNest',
    product: 'GoWarm Pro',
    rating: 4.42,
    samples: 1980,
    cells: {
      heatingSpeed: { value: '85% 正向', tone: 'good', sampleCount: 284, quotes: SAMPLE_QUOTES.batteryTravel },
      battery: { value: '77% 正向', tone: 'neutral', sampleCount: 261, quotes: SAMPLE_QUOTES.batteryTravel },
      sealSafety: { value: '1.5% 渗漏提及', tone: 'good', sampleCount: 440, quotes: SAMPLE_QUOTES.sealLeak },
      cleaning: { value: '79% 正向', tone: 'neutral', sampleCount: 192, quotes: SAMPLE_QUOTES.adapterGuide },
      nightMode: { emptyReason: '近 90 天样本不足 30 条，暂不展示' },
      deMarket: { value: '4.40 星 (320条)', tone: 'good', sampleCount: 320, quotes: SAMPLE_QUOTES.adapterGuide },
    },
  },
  {
    id: 'c-03',
    brand: '轻哺 LiteFeed',
    product: 'PocketMilk S1',
    rating: 4.19,
    samples: 1410,
    cells: {
      heatingSpeed: { value: '73% 正向', tone: 'warn', sampleCount: 205, quotes: SAMPLE_QUOTES.batteryTravel },
      battery: { value: '69% 正向', tone: 'warn', sampleCount: 188, quotes: SAMPLE_QUOTES.batteryTravel },
      sealSafety: { value: '4.2% 渗漏提及', tone: 'bad', sampleCount: 312, quotes: SAMPLE_QUOTES.sealLeak },
      cleaning: { value: '86% 正向', tone: 'good', sampleCount: 164, quotes: SAMPLE_QUOTES.adapterGuide },
      nightMode: { value: '62% 正向', tone: 'warn', sampleCount: 94, quotes: SAMPLE_QUOTES.nightFeedOpp },
      deMarket: { emptyReason: '该竞品未上架德国站' },
    },
  },
  {
    id: 'c-04',
    brand: '云朵育儿 CloudTot',
    product: 'AeroWarm 360',
    rating: 4.46,
    samples: 1650,
    cells: {
      heatingSpeed: { value: '86% 正向', tone: 'good', sampleCount: 240, quotes: SAMPLE_QUOTES.batteryTravel },
      battery: { value: '81% 正向', tone: 'good', sampleCount: 210, quotes: SAMPLE_QUOTES.batteryTravel },
      sealSafety: { value: '2.1% 渗漏提及', tone: 'neutral', sampleCount: 380, quotes: SAMPLE_QUOTES.sealLeak },
      cleaning: { value: '74% 正向', tone: 'warn', sampleCount: 155, quotes: SAMPLE_QUOTES.adapterGuide },
      nightMode: { value: '78% 正向', tone: 'neutral', sampleCount: 112, quotes: SAMPLE_QUOTES.nightFeedOpp },
      deMarket: { value: '4.44 星 (290条)', tone: 'good', sampleCount: 290, quotes: SAMPLE_QUOTES.nightFeedOpp },
    },
  },
  {
    id: 'c-05',
    brand: '舒眠宝 SoftGlow',
    product: 'NightSip Warm',
    rating: 4.38,
    samples: 1120,
    cells: {
      heatingSpeed: { value: '79% 正向', tone: 'neutral', sampleCount: 148, quotes: SAMPLE_QUOTES.batteryTravel },
      battery: { value: '75% 正向', tone: 'neutral', sampleCount: 132, quotes: SAMPLE_QUOTES.batteryTravel },
      sealSafety: { value: '1.9% 渗漏提及', tone: 'neutral', sampleCount: 210, quotes: SAMPLE_QUOTES.sealLeak },
      cleaning: { value: '82% 正向', tone: 'good', sampleCount: 119, quotes: SAMPLE_QUOTES.adapterGuide },
      nightMode: { value: '89% 正向', tone: 'good', sampleCount: 174, quotes: SAMPLE_QUOTES.nightFeedOpp },
      deMarket: { emptyReason: '该竞品未上架德国站' },
    },
  },
  {
    id: 'c-06',
    brand: '米乐哺 MiloFeed',
    product: 'QuickCup M4',
    rating: 4.28,
    samples: 980,
    cells: {
      heatingSpeed: { value: '84% 正向', tone: 'good', sampleCount: 136, quotes: SAMPLE_QUOTES.batteryTravel },
      battery: { value: '61% 正向', tone: 'bad', sampleCount: 129, quotes: SAMPLE_QUOTES.batteryTravel },
      sealSafety: { value: '2.4% 渗漏提及', tone: 'warn', sampleCount: 194, quotes: SAMPLE_QUOTES.sealLeak },
      cleaning: { value: '77% 正向', tone: 'neutral', sampleCount: 102, quotes: SAMPLE_QUOTES.adapterGuide },
      nightMode: { emptyReason: '产品无夜灯功能，无对应讨论' },
      deMarket: { value: '4.21 星 (185条)', tone: 'warn', sampleCount: 185, quotes: SAMPLE_QUOTES.adapterGuide },
    },
  },
  {
    id: 'c-07',
    brand: '诺贝安 NorCare',
    product: 'NordicWarm Lite',
    rating: 4.49,
    samples: 890,
    cells: {
      heatingSpeed: { value: '80% 正向', tone: 'neutral', sampleCount: 118, quotes: SAMPLE_QUOTES.batteryTravel },
      battery: { value: '83% 正向', tone: 'good', sampleCount: 112, quotes: SAMPLE_QUOTES.batteryTravel },
      sealSafety: { value: '1.1% 渗漏提及', tone: 'good', sampleCount: 224, quotes: SAMPLE_QUOTES.sealLeak },
      cleaning: { value: '88% 正向', tone: 'good', sampleCount: 130, quotes: SAMPLE_QUOTES.adapterGuide },
      nightMode: { emptyReason: '近 90 天样本不足 30 条，暂不展示' },
      deMarket: { value: '4.53 星 (410条)', tone: 'good', sampleCount: 410, quotes: SAMPLE_QUOTES.batteryTravel },
    },
  },
  {
    id: 'c-08',
    brand: '晴空育儿 SkySprout',
    product: 'TripWarm Air',
    rating: 4.14,
    samples: 760,
    cells: {
      heatingSpeed: { value: '71% 正向', tone: 'warn', sampleCount: 98, quotes: SAMPLE_QUOTES.batteryTravel },
      battery: { value: '66% 正向', tone: 'warn', sampleCount: 91, quotes: SAMPLE_QUOTES.batteryTravel },
      sealSafety: { value: '3.8% 渗漏提及', tone: 'bad', sampleCount: 162, quotes: SAMPLE_QUOTES.sealLeak },
      cleaning: { value: '73% 正向', tone: 'warn', sampleCount: 84, quotes: SAMPLE_QUOTES.adapterGuide },
      nightMode: { emptyReason: '产品无夜灯功能，无对应讨论' },
      deMarket: { emptyReason: '该竞品未上架德国站' },
    },
  },
  {
    id: 'c-09',
    brand: '悦哺 JoyWarm',
    product: 'MiniHeat J2',
    rating: 4.31,
    samples: 840,
    cells: {
      heatingSpeed: { value: '81% 正向', tone: 'neutral', sampleCount: 115, quotes: SAMPLE_QUOTES.batteryTravel },
      battery: { value: '74% 正向', tone: 'neutral', sampleCount: 109, quotes: SAMPLE_QUOTES.batteryTravel },
      sealSafety: { value: '2.0% 渗漏提及', tone: 'neutral', sampleCount: 178, quotes: SAMPLE_QUOTES.sealLeak },
      cleaning: { value: '80% 正向', tone: 'neutral', sampleCount: 96, quotes: SAMPLE_QUOTES.adapterGuide },
      nightMode: { value: '71% 正向', tone: 'neutral', sampleCount: 68, quotes: SAMPLE_QUOTES.nightFeedOpp },
      deMarket: { value: '4.28 星 (142条)', tone: 'neutral', sampleCount: 142, quotes: SAMPLE_QUOTES.adapterGuide },
    },
  },
  {
    id: 'c-10',
    brand: '安润母婴 PureDrop',
    product: 'ThermoGo P1',
    rating: 4.36,
    samples: 710,
    cells: {
      heatingSpeed: { value: '78% 正向', tone: 'neutral', sampleCount: 94, quotes: SAMPLE_QUOTES.batteryTravel },
      battery: { value: '79% 正向', tone: 'neutral', sampleCount: 89, quotes: SAMPLE_QUOTES.batteryTravel },
      sealSafety: { value: '1.6% 渗漏提及', tone: 'good', sampleCount: 151, quotes: SAMPLE_QUOTES.sealLeak },
      cleaning: { value: '85% 正向', tone: 'good', sampleCount: 88, quotes: SAMPLE_QUOTES.adapterGuide },
      nightMode: { emptyReason: '近 90 天样本不足 30 条，暂不展示' },
      deMarket: { value: '4.35 星 (168条)', tone: 'neutral', sampleCount: 168, quotes: SAMPLE_QUOTES.batteryTravel },
    },
  },
];

export const EIGHT_REPORTS: ReportTemplate[] = [
  {
    id: 'rep-01',
    title: '月度商品健康与缺陷改良深挖报告',
    category: '商品健康',
    updatedAt: '2026-04-08',
    scope: '暖芽母婴 3 款在售商品 · 美/德/日三站',
    sampleSize: 5540,
    status: '已生成',
    sections: [
      {
        heading: '1. 执行摘要',
        body: '本月暖芽母婴全线综合健康分 83.3 分（环比 +1.8），核心风险集中在暖芽 Pro 硅胶密封圈高频使用后的渗漏问题，需优先完成密封槽公差复核与用户替换包推送。',
        bullets: [
          'P0 安全提醒：暖芽 Pro 45°C 渗漏提及率 3.12%（38 / 1,218，95% 区间 2.21%–4.26%）。',
          'P1 退货止损：暖芽 Mini 转接环适配困惑占退货前评论 6.82%，补图后预计可降低 40%+ 无故障退货。',
        ],
      },
      {
        heading: '2. 核心发现与分层',
        body: '按严重度与影响规模划分，安全项始终置顶；续航与夜奶静音构成两大正向护城河。',
        bullets: [
          '现在要处理：硅胶圈渗漏（P0）、转接环说明不清（P1）。',
          '值得抓住的机会：6 小时航班续航对比星护宝领先 9.7pp；琥珀柔光夜奶模式正向率 94.2%。',
        ],
      },
      {
        heading: '3. 指标五元组拆解',
        body: '所有核心比例均附带分子、分母、95% 稳定区间及环比基线，避免小样本误判。',
        bullets: [
          '安全渗漏：38 / 1,218 = 3.12%（95% 区间 2.21%–4.26%，对比前 14 天 +1.64pp）。',
          '长续航好评：164 / 889 = 18.45%（95% 区间 15.95%–21.16%，领先头部竞品 +9.7pp）。',
        ],
      },
      {
        heading: '4. 多语种典型原话',
        body: '抽样覆盖英语、德语、日语三站真实买家原话并附中文对照，均已做匿名化处理。',
        bullets: [
          'EN (美国站买家 #4821): 连续外出三周后密封圈松动，车内温奶时热水渗漏到充电口。',
          'DE (德国站买家 #1193): 45°C 加热时盖子若未极力拧紧会有轻微滴水。',
          'JA (日本站买家 #7740): 放进妈咪包时密封圈偏移导致轻微漏水，控温精度本身很好。',
        ],
      },
      {
        heading: '5. 1+10 竞品参照',
        body: '横向对比 10 个便携调奶器竞品，诺贝安 (NorCare) 在德国站密封口碑最佳（1.1% 渗漏），可作为结构对标对象。',
        bullets: [
          '暖芽 Pro 电池续航全品类第 1（91% 正向），远超星护宝（64% 正向）。',
          '暖芽 Air 夜奶静音体验仅次于舒眠宝，且兼具车载双模式优势。',
        ],
      },
      {
        heading: '6. 建议交接给 Sage App 专家的行动包',
        body: '本工作台不直接撰写对外文案或修改详情页，请一键打包给对应专家推进落地并回看 21 天口碑变化。',
        bullets: [
          '交接给「产品安全与客诉响应专家」：硅胶圈批次排查 + 老客替换装关怀方案。',
          '交接给「商品运营与详情页专家」：暖芽 Mini 宽口径奶瓶适配对照图更新。',
        ],
      },
    ],
  },
  {
    id: 'rep-02',
    title: '1+10 竞品口碑格局与差异化定位报告',
    category: '竞品对比',
    updatedAt: '2026-04-07',
    scope: '暖芽 Pro vs 10 大竞品 · 6 维体验矩阵',
    sampleSize: 16600,
    status: '已生成',
    sections: [
      {
        heading: '1. 执行摘要',
        body: '暖芽 Pro 在续航与控温精度上稳居第一梯队，但德国站密封口碑落后于诺贝安，建议形成“长续航+高安全”双护城河。',
        bullets: ['续航好评率领先星护宝 +27pp。', '3 个竞品存在严重夜间蓝光刺眼差评，形成明确切入点。'],
      },
      {
        heading: '2. 核心发现与分层',
        body: '竞品矩阵中对未覆盖站点与低样本单元均明确标明原因，杜绝主观补齐。',
        bullets: ['轻哺与晴空育儿未布局德国站。', '星护宝在北美体量最大，但电池衰减差评集中。'],
      },
      {
        heading: '3. 指标五元组拆解',
        body: '全量 16,600 条公开评论按统一主题口径切分。',
        bullets: ['星护宝续航正向：300 / 468 = 64.1%（95% 区间 59.6%–68.4%）。', '暖芽 Pro 续航正向：354 / 389 = 91.0%（95% 区间 87.7%–93.6%）。'],
      },
      {
        heading: '4. 多语种典型原话',
        body: '精选跨站对比提及原话，便于品牌与产品团队直接复核语境。',
        bullets: ['美国站买家 #6392：单次充满电撑完 6 小时航班并温奶 5 次，比星护宝快得多。'],
      },
      {
        heading: '5. 1+10 竞品参照',
        body: '诺贝安在清洗便利与密封安全两项均领先，结构设计值得拆解参考。',
        bullets: ['诺贝安德国站评分 4.53 星（410 条样本）。'],
      },
      {
        heading: '6. 建议交接给 Sage App 专家的行动包',
        body: '打包续航对比数据与原话交接给「品牌增长与投放专家」用于主图与投放策略升级。',
        bullets: ['重点围绕“6 小时航班 5 次温奶”真实场景展开。'],
      },
    ],
  },
  {
    id: 'rep-03',
    title: '安全与合规风险专项排查报告',
    category: '安全专项',
    updatedAt: '2026-04-08',
    scope: '全线 SKU · 烫伤/渗漏/电池过热主题',
    sampleSize: 3120,
    status: '已生成',
    sections: [
      {
        heading: '1. 执行摘要',
        body: '当前无电池起火或严重烫伤反馈，但暖芽 Pro 密封圈渗漏波及充电口属于 P0 级前置隐患，需在 +7/+30 天窗口重点复检。',
        bullets: ['P0 项：暖芽 Pro 硅胶圈渗漏（38 条）。', '其余安全维度（过热、异味）均低于 0.3% 基线。'],
      },
      {
        heading: '2. 核心发现与分层',
        body: '问题主要发生在第 3 周以上的高频拧合场景，而非开箱即损。',
        bullets: ['集中于 2026 年 2 月美德两站入仓批次。'],
      },
      {
        heading: '3. 指标五元组拆解',
        body: '渗漏提及率 3.12%（38 / 1,218，95% 区间 2.21%–4.26%）。',
        bullets: ['较前 14 天基线 1.48% 上升 1.64pp，触发红色预警。'],
      },
      {
        heading: '4. 多语种典型原话',
        body: '美、德、日三站均出现相似描述，排除单语种误判。',
        bullets: ['德国站买家 #1193：螺纹处轻微滴水，外出携带存在隐患。'],
      },
      {
        heading: '5. 1+10 竞品参照',
        body: '品类安全渗漏中位数为 2.0%，诺贝安为 1.1%。',
        bullets: ['改良后目标是将渗漏率压降至 1.2% 以下。'],
      },
      {
        heading: '6. 建议交接给 Sage App 专家的行动包',
        body: '已同步打包至「产品安全与客诉响应专家」，工作台将持续追踪 +7/+30 天复检曲线。',
        bullets: ['关注老客关怀替换装发出后的差评回落速度。'],
      },
    ],
  },
  {
    id: 'rep-04',
    title: '营销卖点提炼与转化阻碍分析报告',
    category: '营销增长',
    updatedAt: '2026-04-06',
    scope: '高星好评 + 站内问答 · 北美/欧洲',
    sampleSize: 4210,
    status: '周期更新',
    sections: [
      {
        heading: '1. 执行摘要',
        body: '“一次充电飞完全程”和“凌晨两点柔光静音喂奶”是最具转化力的两大真实买点。',
        bullets: ['当前详情页首屏对续航次数的量化表达不足。'],
      },
      {
        heading: '2. 核心发现与分层',
        body: '售前最大顾虑集中在“是否适配我家奶瓶”与“能否随身带上飞机”。',
        bullets: ['转接环与航空携带两类提问占站内 Q&A 的 62%。'],
      },
      {
        heading: '3. 指标五元组拆解',
        body: '长续航好评占比 18.45%（164 / 889）；夜奶静音正向率 13.90%（91 / 655）。',
        bullets: ['两项指标均处于连续 3 个月上升通道。'],
      },
      {
        heading: '4. 多语种典型原话',
        body: '收录 18 条高赞买家原话供投放团队提炼真实表达。',
        bullets: ['美国站买家 #7420：柔和琥珀小夜灯和静音模式拯救了凌晨两点喂奶。'],
      },
      {
        heading: '5. 1+10 竞品参照',
        body: '头部竞品详情页普遍强调功率参数，缺少真实出行与卧室场景共鸣。',
        bullets: ['场景化表达存在明显差异化红利。'],
      },
      {
        heading: '6. 建议交接给 Sage App 专家的行动包',
        body: '打包交接给「品牌增长与投放专家」及「内容种草与社媒专家」。',
        bullets: ['建议在暑期出行节点前完成主图与短视频脚本更新。'],
      },
    ],
  },
  {
    id: 'rep-05',
    title: '跨境物流履约与包装体验诊断报告',
    category: '物流履约',
    updatedAt: '2026-04-05',
    scope: 'FBA / DHL / 日本黑猫 · 近 60 天',
    sampleSize: 2340,
    status: '周期更新',
    sections: [
      {
        heading: '1. 执行摘要',
        body: '整体包装压损率已降至 1.9%，但德国站 DHL 末端派送近期出现反弹至 3.4%。',
        bullets: ['美东 FBA 缓冲改进达标，德国仓外箱抗压需二次加固。'],
      },
      {
        heading: '2. 核心发现与分层',
        body: '礼盒送礼人群对盒角压痕敏感度显著高于自用人群。',
        bullets: ['送礼场景差评中 41% 与外盒外观有关。'],
      },
      {
        heading: '3. 指标五元组拆解',
        body: '德国站破损率 3.40%（18 / 529，95% 区间 2.02%–5.32%）。',
        bullets: ['较前 30 天低点回升 1.50pp，触发反弹重开。'],
      },
      {
        heading: '4. 多语种典型原话',
        body: '汇总德语与英语包装物流相关原话。',
        bullets: ['礼盒作为新生儿礼物购买时，外箱压皱直接导致 3 星评价。'],
      },
      {
        heading: '5. 1+10 竞品参照',
        body: '诺贝安采用双层瓦楞+气泡袋组合，德国站包装破损率仅 0.9%。',
        bullets: ['单件包材成本增加约 €0.35，可显著降低退换货。'],
      },
      {
        heading: '6. 建议交接给 Sage App 专家的行动包',
        body: '已自动反弹重开并推送至「供应链与包装体验专家」。',
        bullets: ['重点核查德国仓最新批次外箱克重。'],
      },
    ],
  },
  {
    id: 'rep-06',
    title: '推荐意愿 (NPS 估算) 与复购口碑月报',
    category: '品牌口碑',
    updatedAt: '2026-04-04',
    scope: '全渠道公开评论与工单估算',
    sampleSize: 5540,
    status: '周期更新',
    sections: [
      {
        heading: '1. 执行摘要',
        body: '品牌整体估算 NPS 为 +46（基于公开评论模型估算，非直接问卷抽样），较上月提升 3.2 分。',
        bullets: ['暖芽 Air 推荐意愿最高（+54），暖芽 Mini 受适配困惑拖累（+41）。'],
      },
      {
        heading: '2. 核心发现与分层',
        body: '主动提及“推荐给宝妈朋友/作为满月礼”的评论占比提升至 11.2%。',
        bullets: ['高星推荐核心驱动因素：续航、控温准、夜奶静音。'],
      },
      {
        heading: '3. 指标五元组拆解',
        body: '估算推荐者占比 61.4%（3,402 / 5,540），贬损者 15.4%（853 / 5,540）。',
        bullets: ['注：本数值为公开评论估算值，如需精确调研请配合站内问卷。'],
      },
      {
        heading: '4. 多语种典型原话',
        body: '收录高频推荐语境原话。',
        bullets: ['日本站买家 #5518：回老家途中非常实用，已经推荐给产院同期妈妈。'],
      },
      {
        heading: '5. 1+10 竞品参照',
        body: '行业平均估算 NPS 为 +34，暖芽母婴领先 12 分。',
        bullets: ['需防范德国站密封圈反馈对品牌推荐度的拖累。'],
      },
      {
        heading: '6. 建议交接给 Sage App 专家的行动包',
        body: '交接给「品牌增长与投放专家」规划老客口碑裂变素材。',
        bullets: ['优先在北美与日本站放大满月礼盒定位。'],
      },
    ],
  },
  {
    id: 'rep-07',
    title: '退货原因与客服工单根因联动分析报告',
    category: '客服退货',
    updatedAt: '2026-04-03',
    scope: '卖家退货表 (D27) + 客服工单 (D24)',
    sampleSize: 1890,
    status: '已生成',
    sections: [
      {
        heading: '1. 执行摘要',
        body: '联动卖家退货原因表与公开评论后发现，34% 的退货属于“可预防的使用与适配误解”，而非硬件损坏。',
        bullets: ['宽口径转接环安装指引不清为第一大非质量退货根因。'],
      },
      {
        heading: '2. 核心发现与分层',
        body: '客服工单在下单后 3–5 天达到咨询峰值。',
        bullets: ['前置发送 30 秒安装图示可有效拦截退货申请。'],
      },
      {
        heading: '3. 指标五元组拆解',
        body: '可预防退货占比 34.1%（218 / 639，95% 区间 30.4%–37.9%）。',
        bullets: ['若压降一半，月度直接节省逆向物流与损耗成本约 $14,200。'],
      },
      {
        heading: '4. 多语种典型原话',
        body: '结合匿名工单摘要与评论原话还原真实卡点。',
        bullets: ['美国站买家 #3109：说明书转接环图示太绕，差点直接退货。'],
      },
      {
        heading: '5. 1+10 竞品参照',
        body: '云朵育儿在盒盖内侧直接印刷 1:1 口径比对尺，适配差评低于 1.5%。',
        bullets: ['低成本结构微调即可复制该体验。'],
      },
      {
        heading: '6. 建议交接给 Sage App 专家的行动包',
        body: '交接给「商品运营与详情页专家」与「客服体验专家」。',
        bullets: ['同步更新开箱卡片与售后自动引导卡。'],
      },
    ],
  },
  {
    id: 'rep-08',
    title: 'AI 搜索与社媒口碑可见度季度报告',
    category: 'AI 可见度',
    updatedAt: '2026-04-01',
    scope: '主流 AI 问答引擎 + Reddit/社媒公开讨论',
    sampleSize: 1460,
    status: '已生成',
    sections: [
      {
        heading: '1. 执行摘要',
        body: '在“最佳便携恒温调奶器”类 AI 问答中，暖芽母婴综合推荐位列第 2（被提及率 34.5%，环比 +5.1pp）。',
        bullets: ['续航与旅行场景引用最多，夜奶静音场景尚待补齐外部测评内容。'],
      },
      {
        heading: '2. 核心发现与分层',
        body: 'Reddit 育儿板块真实讨论对 AI 回答的权重贡献最高。',
        bullets: ['近 30 天新增 14 篇高互动长续航实测帖。'],
      },
      {
        heading: '3. 指标五元组拆解',
        body: 'AI 回答推荐提及率 34.5%（138 / 400 次标准场景抽测，95% 区间 29.8%–39.4%）。',
        bullets: ['较上季度 29.4% 显著提升。'],
      },
      {
        heading: '4. 多语种典型原话',
        body: '汇总社媒公开讨论中的高频推荐语。',
        bullets: ['多位北美新手父母在长途飞行帖中主动推荐暖芽 Pro。'],
      },
      {
        heading: '5. 1+10 竞品参照',
        body: '星护宝仍以 41.2% 提及率居首，但负面引用占比高于暖芽母婴。',
        bullets: ['暖芽母婴正向引用净值已反超星护宝。'],
      },
      {
        heading: '6. 建议交接给 Sage App 专家的行动包',
        body: '交接给「内容种草与社媒专家」补齐夜奶静音与航空便携评测内容。',
        bullets: ['聚焦真实育儿社区评测而非硬广。'],
      },
    ],
  },
];

export const CONNECTORS_LIST: ConnectorItem[] = [
  {
    id: 'conn-amz',
    name: 'Amazon 卖家中心 (美/德/日)',
    region: 'US / DE / JP',
    category: '核心电商平台',
    status: '审批过渡期',
    authLevel: '公开评论已同步 · 卖家订单接口审批中',
    lastSync: '15 分钟前',
    recordCount: '5,540 条评论 + 过渡期 CSV',
    upgradePreview: {
      targetLevel: '正式开启 SP-API 订单与退货只读权限',
      unlockedGaps: [
        '解锁“按入仓批次定位渗漏问题”，精准锁定受影响仓库而非全线排查',
        '解锁“评论与实际退货率交叉验证”，区分高声量吐槽与真实退货损益',
        '解锁“自动每日同步退货原因表”，替代手动上传过渡期 CSV',
      ],
    },
  },
  {
    id: 'conn-shopify',
    name: 'Shopify 品牌独立站',
    region: 'US / EU',
    category: '品牌独立站',
    status: '已连接',
    authLevel: 'L2 评论 + 订单标签只读',
    lastSync: '8 分钟前',
    recordCount: '1,240 条评价',
    upgradePreview: {
      targetLevel: '开启复购周期匿名标签同步',
      unlockedGaps: [
        '解锁“首购 vs 复购人群口碑差异”，识别老客真实推荐驱动因素',
        '解锁“满月礼盒送礼场景”独立满意度切片',
      ],
    },
  },
  {
    id: 'conn-tiktok',
    name: 'TikTok Shop',
    region: 'US / UK',
    category: '内容电商',
    status: '已连接',
    authLevel: 'L1 商品评价与短视频评论只读',
    lastSync: '22 分钟前',
    recordCount: '980 条评论',
    upgradePreview: {
      targetLevel: '开启达人带货场次口碑归因',
      unlockedGaps: [
        '解锁“不同卖点脚本带来的退货预期差”，避免过度承诺引发差评',
      ],
    },
  },
  {
    id: 'conn-walmart',
    name: 'Walmart Marketplace',
    region: 'US',
    category: '核心电商平台',
    status: '已连接',
    authLevel: 'L1 公开评论同步',
    lastSync: '1 小时前',
    recordCount: '412 条评价',
  },
  {
    id: 'conn-target',
    name: 'Target Plus',
    region: 'US',
    category: '商超渠道',
    status: '未连接',
    authLevel: '未授权',
    lastSync: '—',
    recordCount: '0',
    upgradePreview: {
      targetLevel: '连接 Target 公开评论监测',
      unlockedGaps: [
        '补齐北美线下商超人群对礼盒包装与价格带的口碑参照',
      ],
    },
  },
  {
    id: 'conn-reddit',
    name: 'Reddit / 社媒公开讨论',
    region: 'Global',
    category: '社区与 AI 口碑',
    status: '已连接',
    authLevel: '公开育儿板块关键词监测',
    lastSync: '30 分钟前',
    recordCount: '1,460 条公开讨论',
  },
  {
    id: 'conn-zendesk',
    name: '独立站客服工单 (Zendesk)',
    region: 'Global',
    category: '客服与售后',
    status: '未连接',
    authLevel: '仅支持手动上传 D24 脱敏工单表',
    lastSync: '2 天前 (手动上传)',
    recordCount: '639 条脱敏工单',
    upgradePreview: {
      targetLevel: '开启工单主题自动脱敏同步',
      unlockedGaps: [
        '将 P0 安全渗漏预警提前 5–7 天（工单进线早于公开差评爆发）',
        '自动计算客服“适配指引”拦截退货的实际节省金额',
      ],
    },
  },
];

export const SELLER_DATA_TEMPLATES = [
  { code: 'D27', name: '退货原因明细表', desc: '按 SKU 与退货理由汇总，自动剔除买家个人隐私字段。', status: '已上传 (2026-04-06)' },
  { code: 'D14', name: '商品销量与入仓批次表', desc: '用于计算渗漏/故障占实际销量的真实比例及批次定位。', status: '已上传 (2026-04-05)' },
  { code: 'D23', name: '物流履约与仓库破损表', desc: '用于交叉验证 FBA / DHL 末端包装破损归因。', status: '待上传' },
  { code: 'D24', name: '客服售后工单主题表', desc: '用于提前捕捉尚未发酵到评论区的安装与安全顾虑。', status: '已上传 (2026-04-06)' },
];
