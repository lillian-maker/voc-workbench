import type { FindingItem } from './mockData';

export interface StarThresholdResult {
  target: number;
  gap: number;
  estFixes: number;
  label: string;
}

export function computeStarThreshold(
  rating: number | null,
  ratedSamples: number
): StarThresholdResult | null {
  if (rating === null || !Number.isFinite(rating)) return null;
  const target = rating < 4.3 ? 4.3 : rating < 4.5 ? 4.5 : 4.8;
  const gap = Math.max(0.01, Number((target - rating).toFixed(2)));
  const estFixes = Math.max(1, Math.ceil((gap * Math.max(50, ratedSamples)) / 3.5));
  return {
    target,
    gap,
    estFixes,
    label: `距 ${target.toFixed(1)}★ 门槛 +${gap.toFixed(2)}★`,
  };
}

export interface DeliverablePreviewCard {
  tag: string;
  title: string;
  detail: string;
  kind: 'risk' | 'improve' | 'opp';
}

export function buildCommercialDeliverables(
  item: FindingItem,
  isOpportunity: boolean,
  count: number
): DeliverablePreviewCard[] {
  if (isOpportunity) {
    return [
      {
        tag: '卖点草案',
        title: '详情页五点卖点预览',
        detail: `提炼 ${count} 条高星原话：「洗消烘一体省心解放双手，高性价比一步到位」`,
        kind: 'opp',
      },
      {
        tag: '主图心智',
        title: '转化标签与对比卡',
        detail: '主图前置领先竞品 +8.2pp 的性价比心智，强化新手家庭首购转化',
        kind: 'opp',
      },
    ];
  }

  if (item.title.includes('异味')) {
    return [
      {
        tag: '质检清单',
        title: '批次材质与烘干排查',
        detail: '锁定烘干腔体 PP 件耐温测试与首批异味反馈批次溯源',
        kind: 'risk',
      },
      {
        tag: '止损话术',
        title: '客服防差评安抚要点',
        detail: '主动致歉 + 极速换新 + 收集机身批次码，阻断 1★ 公开差评外溢',
        kind: 'risk',
      },
    ];
  }

  if (item.title.includes('电气') || item.title.includes('过热')) {
    return [
      {
        tag: '安全核查',
        title: '温控保护与电源排查',
        detail: `优先复核 ${count} 条原话对应温控过热与自动断电触发阈值`,
        kind: 'risk',
      },
      {
        tag: '风险隔离',
        title: '高危客诉 24h 响应包',
        detail: '一键派发安界输出批次排查单与停用换新指引，守住下架红线',
        kind: 'risk',
      },
    ];
  }

  if (item.isSafety) {
    return [
      {
        tag: '安全核查',
        title: '结构边角与质检核验',
        detail: `基于 ${count} 条原话定位毛刺/脆裂部件，输出工厂加急检验单`,
        kind: 'risk',
      },
      {
        tag: '防溢预案',
        title: '售后优先拦截方案',
        detail: '对同类工单开通优先换新通道，防止演变为公开安全差评',
        kind: 'risk',
      },
    ];
  }

  return [
    {
      tag: '研发聚焦',
      title: '头号短板改善清单',
      detail: `围绕 ${count} 条负面反馈锁定高频故障节点，优先压降 1★ 占比`,
      kind: 'improve',
    },
    {
      tag: '详情避坑',
      title: '使用指引与包装提示',
      detail: '在详情页与说明书前置易错操作提示，减少误判故障导致的退货',
      kind: 'improve',
    },
  ];
}
