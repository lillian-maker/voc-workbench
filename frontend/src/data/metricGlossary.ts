import React from 'react';
import { InfoPopover } from '../components/InfoPopover';

export interface MetricGlossaryEntry {
  title: string;
  formula: string;
  caliber: string;
}

export const METRIC_GLOSSARY = {
  avg_rating: {
    title: '平均星级',
    formula: '全部带星公开评论星级之和 ÷ 含星评论总数。',
    caliber: '仅计公开评论渠道（默认排除 Vine 评论，与竞品同口径对标）。',
  },
  health_score: {
    title: '综合健康分（满分 100）',
    formula: '未接退货时：基础口碑 49.5% + 情感净值 38.5% + 安全保障 12%；存在 P0 安全预警时封顶 ≤ 69 分。',
    caliber: '基于公开评论去重已打标样本计算；接入退货后按 45% / 35% / 12% / 8% 加权。',
  },
  nps_estimate: {
    title: '估算 NPS（净推荐值）',
    formula: '5★ 推荐者占比 − (1★–3★) 贬损者占比（4★ 计入中立者）。',
    caliber: '由含星级公开评论折算，用于趋势追踪与 10 款竞品中位对标，不替代正式满意度问卷。',
  },
  public_vs_all: {
    title: '公开同口径 vs 全渠道样本',
    formula: '公开 = 公开评论去重已打标数；全渠道 = 公开评论 + 站外社媒 + 客服工单 + 退货反馈。',
    caliber: '跨商品排行与竞品对比统一使用公开同口径，私有渠道仅用于本品风险预警与排查。',
  },
  private_negative: {
    title: '私有负面工单',
    formula: '客服工单与退货反馈中被标注为负面的去重条数 ÷ 私有渠道总条数。',
    caliber: '全周期口径，不受顶部时间与站点筛选影响，用于防漏看高危售后信号。',
  },
  public_issue_rate: {
    title: '公开同口径占比',
    formula: '该议题下本品公开负面（或正面）去重条数 ÷ 本品公开已打标总条数。',
    caliber: '仅计公开评论渠道，确保与 10 款竞品分母一致、可直接计算差值（pp）。',
  },
  comp_median: {
    title: '10 竞品中位',
    formula: '10 款对标竞品在该维度的同口径提及率排序后取中位数。',
    caliber: '相比均值更能抵抗个别异常竞品极值干扰，代表类目常规基线水平。',
  },
  pulse_12w: {
    title: '12 周提及脉冲',
    formula: '每周该议题公开提及条数 ÷ 当周本品公开已打标评论总数。',
    caliber: '按评论发生日期归周，标注最近 12 周最高峰值与对应条数。',
  },
  root_cause_split: {
    title: '根因拆解占比',
    formula: '某细分根因提及条数 ÷ 当前议题全部归类条数。',
    caliber: '汇总本品公开与关联工单原话标签，仅展示占比最高的 Top 3 归因。',
  },
  scatter_positioning: {
    title: '1+10 竞品定位坐标系',
    formula: 'X 轴 = 估算 NPS，Y 轴 = 平均星级，气泡面积 ∝ 公开已打标样本量。',
    caliber: '虚线十字为 10 款竞品中位基线；防重叠微调偏移竞品附细虚线指向真实坐标。',
  },
  public_labeled_samples: {
    title: '公开已打标样本',
    formula: '公开评论去重且已完成主题与情感标注的总条数。',
    caliber: '全列统一与竞品同口径；悬停本品数值可查看含私有工单的全渠道样本数。',
  },
  matrix_caliber: {
    title: '1+10 对比矩阵口径',
    formula: '差值（pp）= 本品同口径提及率 − 10 款竞品中位提及率。',
    caliber: '短板模式越低越好（负数代表优于竞品），卖点模式越高越好（正数代表领先竞品）。',
  },
  polarized_rule: {
    title: '两极分化判定规则',
    formula: '同维度内同时满足「正面占比 ≥ 30% 且 负面占比 ≥ 30%」。',
    caliber: '该规则全站唯一统一，避免不同批次或预期差议题被误判为纯卖点或纯短板。',
  },
  star_lift_estimate: {
    title: '1★ 提星测算',
    formula: '假设当前 1★ 差评被改善消除（或压降至 0）后，其余星级加权重新计算的预期星级。',
    caliber: '用于衡量优先解决头部差评的星级弹性，属于静态测算参考。',
  },
  wilson_interval: {
    title: '95% 统计区间',
    formula: '基于 Wilson 区间公式计算二项比例波动上下限（小样本区间自然更宽）。',
    caliber: '样本不足 10 条时不展示区间，避免小样本偶然波动误导决策。',
  },
  eval_did: {
    title: '扣除竞品波动（双重差分）',
    formula: '净改善幅度 = (本品上线后 − 本品上线前) − (竞品同期后 − 竞品同期前)。',
    caliber: '剔除旺季大促、节假日等大盘共同波动，更客观判断自身改良真实效果。',
  },
  eval_self_trend: {
    title: '自身趋势',
    formula: '仅统计本品对应主题周度负面率随时间的变化曲线。',
    caliber: '适合观察问题是否持续升温或回落，不包含外部竞品基线对照。',
  },
  eval_prepost: {
    title: '简单前后对比',
    formula: '上线后观测窗口负面率 − 上线前基线窗口负面率。',
    caliber: '直观快速，但可能受大盘季节性流量波动影响，建议结合双重差分核对。',
  },
  tracking_21d: {
    title: '21 天改良追踪窗口',
    formula: '改良动作标记上线后，连续追踪 21 天的新增评论与工单占比变化。',
    caliber: '用于留出足够物流签收与买家追评周期，避免上线数日过早下结论。',
  },
  query_slice_caliber: {
    title: '当前查数切片口径',
    formula: '对当前筛选命中的全部脱敏原话实时统计正/中/负面占比与渠道构成；样本不足 10 条时仅展示条数不计算比率。',
    caliber: '默认排除 Vine 赠品评价；勾选切换或按主题下钻后立即重算，支持导出 CSV 或保存为报告素材。',
  },
  theme_volume_dist: {
    title: '主题声量分布',
    formula: '统计各业务主题下命中的去重已打标原话总条数，条形色段分别映射该主题负面与正面占比。',
    caliber: '默认覆盖全库本品与 10 款竞品已打标样本，点击任意主题行即可直接下钻查看对应双语原话。',
  },
  star_threshold: {
    title: '星级流量门槛测算',
    formula: '展示当前公开星级距下一关键转化门槛（4.3★ / 4.5★）的差值，并按当前含星样本量保守推算需化解的 1★ 差评参考条数。',
    caliber: '跨境平台类目搜索与点击转化通常在 4.3★ 与 4.5★ 存在明显分水岭，用于把口碑指标翻译为清晰的经营目标。',
  },
  star_lift_simulator: {
    title: '提星与类目反超测算口径',
    formula: '按勾选短板的真实公开负面条数与本品含星样本量，静态推演压降 60% 对应差评后的预期星级与健康分，并与 10 款竞品实际健康分实时重排。',
    caliber: '勾选清零 P0 安全红线后将同步解除 ≤ 69 分健康分封顶；本工具为静态敏感度测算，不代表上线后确定承诺。',
  },
} as const satisfies Record<string, MetricGlossaryEntry>;

export type MetricHintId = keyof typeof METRIC_GLOSSARY;

export interface MetricHintProps {
  id: MetricHintId;
  align?: 'left' | 'right';
  dataTestId?: string;
}

export const MetricHint: React.FC<MetricHintProps> = ({ id, align = 'left', dataTestId }) => {
  const entry = METRIC_GLOSSARY[id];
  return React.createElement(InfoPopover, {
    label: `查看「${entry.title}」计算方式与口径`,
    title: entry.title,
    formula: entry.formula,
    caliber: entry.caliber,
    align,
    compact: true,
    dataTestId: dataTestId ?? `metric-hint-${id}`,
  });
};
