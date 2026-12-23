export type ReportGroup = '找机会' | '盯竞品与口碑' | '促转化' | '控风险与复盘';

export interface ReportCatalogItem {
  code: number;
  title: string;
  group: ReportGroup;
  scope: string;
}

export const REPORT_GROUPS: ReportGroup[] = ['找机会', '盯竞品与口碑', '促转化', '控风险与复盘'];

export const REPORT_CATALOG: ReportCatalogItem[] = [
  { code: 1, title: '新品机会清单', group: '找机会', scope: '品类或商品 · 至少 5 个机会与评分拆解' },
  { code: 2, title: '站点进入与品类扩张报告', group: '找机会', scope: '目标站点本地声音 · 含季节日历' },
  { code: 3, title: '月度 NPS 与竞品对标报告', group: '盯竞品与口碑', scope: '本品 + 至多 10 个竞品 · 推荐意愿估算' },
  { code: 4, title: '竞品动态与情绪周报', group: '盯竞品与口碑', scope: '1+10 竞品 · 含单商品轻量情绪分析' },
  { code: 5, title: '卖点矩阵与 Listing 优化包', group: '促转化', scope: '分国家卖点 · 组合连带与问答缺口' },
  { code: 6, title: '品牌心智与社媒舆情月报', group: '促转化', scope: '站外声量与高频讨论主题' },
  { code: 7, title: '质量事件与经营月度复盘', group: '控风险与复盘', scope: '质量事件、物流与批次归因' },
  { code: 8, title: 'AI 搜索可见性报告', group: '控风险与复盘', scope: '4 个 AI 助手 · 30 条固定提问' },
];

export function catalogItem(code: number): ReportCatalogItem {
  return REPORT_CATALOG.find((r) => r.code === code) ?? REPORT_CATALOG[0];
}
