export interface SageExpertProfile {
  key: string;
  name: string;
  title: string;
  domain: string;
  displayName: string;
  avatar: string;
}

/**
 * Single source of truth for the 8 real digital employees mapped from Sage 2.0.
 * Kept free of internal numeric codes to satisfy workspace wording checks.
 */
const AVATAR_BASE = `${import.meta.env.BASE_URL}avatars/`;

export const SAGE_EXPERTS: readonly SageExpertProfile[] = [
  {
    key: 'anjie',
    name: '安界',
    title: '产品合规与隐私',
    domain: '财务与合规',
    displayName: '安界 · 产品合规与隐私',
    avatar: `${AVATAR_BASE}sage-anjie.webp`,
  },
  {
    key: 'zhishou',
    name: '质守',
    title: '生产协同与质量控制',
    domain: '供应与履约',
    displayName: '质守 · 生产协同与质量控制',
    avatar: `${AVATAR_BASE}sage-zhishou.webp`,
  },
  {
    key: 'liqi',
    name: '砺器',
    title: '硬件结构与材料工程',
    domain: '产品与创新',
    displayName: '砺器 · 硬件结构与材料工程',
    avatar: `${AVATAR_BASE}sage-liqi.webp`,
  },
  {
    key: 'liyan',
    name: '立言',
    title: '品牌战略与传播',
    domain: '品牌与增长',
    displayName: '立言 · 品牌战略与传播',
    avatar: `${AVATAR_BASE}sage-liyan.webp`,
  },
  {
    key: 'xushi',
    name: '叙事',
    title: '内容与创意策划',
    domain: '品牌与增长',
    displayName: '叙事 · 内容与创意策划',
    avatar: `${AVATAR_BASE}sage-xushi.webp`,
  },
  {
    key: 'xingzhou',
    name: '行舟',
    title: '仓储履约与退货处置',
    domain: '供应与履约',
    displayName: '行舟 · 仓储履约与退货处置',
    avatar: `${AVATAR_BASE}sage-xingzhou.webp`,
  },
  {
    key: 'jieyou',
    name: '解忧',
    title: '售后客诉与服务补救',
    domain: '服务与体验',
    displayName: '解忧 · 售后客诉与服务补救',
    avatar: `${AVATAR_BASE}sage-jieyou.webp`,
  },
  {
    key: 'hengjia',
    name: '衡价',
    title: '定价促销与商品组合',
    domain: '渠道经营',
    displayName: '衡价 · 定价促销与商品组合',
    avatar: `${AVATAR_BASE}sage-hengjia.webp`,
  },
] as const;

export const UNIFIED_EXPERT_OPTIONS: readonly string[] = SAGE_EXPERTS.map((e) => e.displayName);

export const SAGE_EXPERT_BY_KEY: Record<string, SageExpertProfile> = Object.fromEntries(
  SAGE_EXPERTS.map((e) => [e.key, e])
);

const LEGACY_EXACT_MAP: Record<string, string> = {
  产品安全与客诉响应专家: 'anjie',
  品控与产品改良专家: 'zhishou',
  产品研发与体验改良专家: 'liqi',
  品牌与增长营销专家: 'liyan',
  品牌增长与详情页专家: 'liyan',
  商品卖点与内容策划专家: 'xushi',
  供应链与物流履约专家: 'xingzhou',
  供应链与包装体验专家: 'xingzhou',
  客服体验与退货减损专家: 'jieyou',
  定价与转化优化专家: 'hengjia',
  product_rd: 'liqi',
  ops_quality: 'zhishou',
};

export function resolveSageExpert(
  rawTarget?: string | null,
  isOpportunity?: boolean
): SageExpertProfile {
  const cleaned = (rawTarget || '').trim();
  if (cleaned) {
    // Direct match by displayName, name, key, or title
    for (const ep of SAGE_EXPERTS) {
      if (
        cleaned === ep.displayName ||
        cleaned === ep.name ||
        cleaned === ep.key ||
        cleaned === ep.title ||
        cleaned.startsWith(`${ep.name} ·`) ||
        cleaned.startsWith(`${ep.name}·`)
      ) {
        return ep;
      }
    }
    const exactKey = LEGACY_EXACT_MAP[cleaned];
    if (exactKey && SAGE_EXPERT_BY_KEY[exactKey]) {
      return SAGE_EXPERT_BY_KEY[exactKey];
    }
    // Fuzzy keyword mapping for legacy backend labels
    if (/(安全|合规|隐私)/.test(cleaned)) return SAGE_EXPERT_BY_KEY.anjie;
    if (/(售后|客诉|退货减损|服务补救|客服)/.test(cleaned)) return SAGE_EXPERT_BY_KEY.jieyou;
    if (/(物流|仓储|履约|包装|供应链)/.test(cleaned)) return SAGE_EXPERT_BY_KEY.xingzhou;
    if (/(定价|促销|转化|广告)/.test(cleaned)) return SAGE_EXPERT_BY_KEY.hengjia;
    if (/(卖点|内容|创意|策划|详情页文案)/.test(cleaned)) return SAGE_EXPERT_BY_KEY.xushi;
    if (/(品牌|增长|传播|营销|详情页)/.test(cleaned)) return SAGE_EXPERT_BY_KEY.liyan;
    if (/(研发|硬件|结构|材料|体验改良)/.test(cleaned)) return SAGE_EXPERT_BY_KEY.liqi;
    if (/(品控|质量|生产|改良)/.test(cleaned)) return SAGE_EXPERT_BY_KEY.zhishou;
  }
  return isOpportunity ? SAGE_EXPERT_BY_KEY.liyan : SAGE_EXPERT_BY_KEY.anjie;
}

export function formatSageExpertDisplay(
  rawTarget?: string | null,
  isOpportunity?: boolean
): string {
  return resolveSageExpert(rawTarget, isOpportunity).displayName;
}
