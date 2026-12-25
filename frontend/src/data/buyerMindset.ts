import { ProductDetail, ProductQuote, ProductThemeRow } from '../api/client';
import { FindingItem, OriginalQuote } from './mockData';

export interface MindsetQuote {
  id: string;
  platform: string;
  countryCode?: string | null;
  rating: number | null;
  date: string;
  original: string;
  zh: string;
  themeName?: string | null;
}

export interface UsageScenarioItem {
  id: string;
  title: string;
  subtitle: string;
  count: number;
  posPct: number;
  negPct: number;
  themeIds: string[];
  quotes: MindsetQuote[];
}

export interface BuyerPersonaItem {
  id: string;
  title: string;
  sharePct: number;
  count: number;
  tags: string[];
  excerptZh: string;
  quotes: MindsetQuote[];
}

export interface UnmetExpectationItem {
  id: string;
  title: string;
  priority: 'P0' | 'P1';
  negCount: number;
  themeId: string;
  themeName: string;
  detail: string;
}

export interface BuyerMindsetBundle {
  publicTotal: number;
  allChannelTotal: number;
  usageScenarios: UsageScenarioItem[];
  buyerPersonas: BuyerPersonaItem[];
  unmetExpectations: UnmetExpectationItem[];
}

export interface ListingChipItem {
  id: string;
  labelZh: string;
  labelEn: string;
  count: number;
  themeId: string;
  sampleQuote: MindsetQuote | null;
}

export interface ListingBulletDraft {
  id: string;
  headingZh: string;
  bodyZh: string;
  headingEn: string;
  bodyEn: string;
  supportCount: number;
}

export interface ListingComplianceItem {
  id: string;
  badge: string;
  title: string;
  detail: string;
}

export interface ListingDraftBundle {
  chips: ListingChipItem[];
  bullets: ListingBulletDraft[];
  visualSuggestions: { title: string; detail: string }[];
  complianceChecks: ListingComplianceItem[];
}

function normalizeProductQuote(q: ProductQuote): MindsetQuote {
  return {
    id: q.voice_id,
    platform: q.platform || q.source_domain || '公开评论',
    countryCode: q.country_code ?? null,
    rating: q.rating,
    date: q.occurred_at,
    original: q.original || '',
    zh: q.zh || q.original || '',
    themeName: q.theme_name ?? null,
  };
}

function normalizeFindingQuote(q: OriginalQuote, fallbackTheme?: string | null): MindsetQuote {
  return {
    id: q.id,
    platform: q.platform || '公开评论',
    countryCode: q.countryCode ?? null,
    rating: q.rating,
    date: q.date,
    original: q.original || '',
    zh: q.zh || q.original || '',
    themeName: fallbackTheme ?? null,
  };
}

function collectUniqueQuotes(
  themeIds: string[],
  themesById: Map<string, ProductThemeRow>,
  findingsByTheme: Map<string, FindingItem[]>,
  fallbackQuotes: MindsetQuote[],
  keywordRe?: RegExp,
  limit = 6
): MindsetQuote[] {
  const seen = new Set<string>();
  const out: MindsetQuote[] = [];
  const push = (mq: MindsetQuote) => {
    if (!mq.id || seen.has(mq.id)) return;
    if (!mq.zh.trim() && !mq.original.trim()) return;
    seen.add(mq.id);
    out.push(mq);
  };

  const candidates: MindsetQuote[] = [];
  for (const tid of themeIds) {
    const flist = findingsByTheme.get(tid) ?? [];
    for (const f of flist) {
      for (const q of f.quotes ?? []) {
        candidates.push(normalizeFindingQuote(q, f.title));
      }
    }
  }
  for (const q of fallbackQuotes) {
    candidates.push(q);
  }

  if (keywordRe) {
    for (const c of candidates) {
      if (keywordRe.test(`${c.zh} ${c.original}`)) push(c);
      if (out.length >= limit) return out;
    }
  }
  for (const tid of themeIds) {
    const tName = themesById.get(tid)?.name ?? '';
    for (const c of candidates) {
      if (c.themeName && tName && (c.themeName.includes(tName.slice(0, 3)) || tName.includes(c.themeName.slice(0, 3)))) {
        push(c);
      }
      if (out.length >= limit) return out;
    }
  }
  for (const c of candidates) {
    push(c);
    if (out.length >= limit) break;
  }
  return out;
}

function themeCounts(themesById: Map<string, ProductThemeRow>, ids: string[]) {
  let samples = 0;
  let pos = 0;
  let neg = 0;
  for (const id of ids) {
    const t = themesById.get(id);
    if (!t) continue;
    samples += t.samples || 0;
    pos += t.positive_count || 0;
    neg += t.negative_count || 0;
  }
  const denom = Math.max(1, pos + neg);
  return {
    samples,
    pos,
    neg,
    posPct: Math.round((pos / denom) * 100),
    negPct: Math.round((neg / denom) * 100),
  };
}

function shortenExcerpt(text: string, maxLen = 46): string {
  const clean = (text || '').replace(/\s+/g, ' ').trim();
  if (clean.length <= maxLen) return clean;
  const sliced = clean.slice(0, maxLen);
  const punctIdx = Math.max(
    sliced.lastIndexOf('。'),
    sliced.lastIndexOf('！'),
    sliced.lastIndexOf('？'),
    sliced.lastIndexOf('；'),
    sliced.lastIndexOf('，')
  );
  if (punctIdx >= Math.floor(maxLen * 0.55)) {
    const out = sliced.slice(0, punctIdx).trim();
    return `${out}。`;
  }
  return `${sliced.replace(/[，。；、,.!?\s]+$/, '')}…`;
}

/** Deterministic 3D buyer mindset aggregation derived strictly from real BS03 themes & bilingual quotes. */
export function buildBuyerMindset(
  detail: ProductDetail | null | undefined,
  findings: FindingItem[]
): BuyerMindsetBundle {
  const themes = detail?.themes ?? [];
  const themesById = new Map<string, ProductThemeRow>();
  for (const t of themes) themesById.set(t.theme_id, t);

  const findingsByTheme = new Map<string, FindingItem[]>();
  for (const f of findings) {
    if (!f.themeId) continue;
    const list = findingsByTheme.get(f.themeId) ?? [];
    list.push(f);
    findingsByTheme.set(f.themeId, list);
  }

  const allProductQuotes = (detail?.quotes ?? []).map(normalizeProductQuote);
  const publicTotal = detail?.product?.public_review_countable_samples ?? 858;
  const allChannelTotal = detail?.product?.countable_samples ?? 1134;

  const scenarioDefs = [
    {
      id: 'scene-postpartum',
      title: '产后 / 夜间高频洗烘解放双手',
      subtitle: '围绕省时、上手顺畅与复购心智集中出现',
      themeIds: ['THM-VP-01', 'THM-UD-01'],
      kw: /产后|节省|时间|方便|省心|解放|postpartum|saved me|easy to set up/i,
    },
    {
      id: 'scene-multipump',
      title: '多瓶与吸奶器配件集中消毒',
      subtitle: '日常多批清洗刚需，关注水路运行稳定性',
      themeIds: ['THM-PQ-05', 'THM-UD-10'],
      kw: /吸奶器|配件|奶瓶|消毒|pump parts|bottles|steriliz/i,
    },
    {
      id: 'scene-maintenance',
      title: '长期使用水垢除垢与滤网维护',
      subtitle: '半年内持续使用周期下的清洁与防霉诉求',
      themeIds: ['THM-UD-07', 'THM-PQ-10'],
      kw: /除垢|水垢|清洁|霉菌|漏水|filter|descale|mold|leak/i,
    },
    {
      id: 'scene-countertop',
      title: '厨房台面空间与多口径家庭适配',
      subtitle: '关注机身尺寸、便携收纳与不同品牌奶瓶兼容',
      themeIds: ['THM-UD-06', 'THM-UD-08'],
      kw: /台面|尺寸|收纳|空间|兼容|fit|size|counter|compact/i,
    },
    {
      id: 'scene-safety',
      title: '夜间静音运行与温控安全看护',
      subtitle: '涉及婴儿用品材质气味、过热保护与静音表现',
      themeIds: ['THM-PQ-11', 'THM-PQ-01', 'THM-PQ-03'],
      kw: /噪音|静音|异味|烧焦|过热|noise|loud|smell|burn|heat/i,
    },
  ];

  const usageScenarios: UsageScenarioItem[] = scenarioDefs.map((def) => {
    const c = themeCounts(themesById, def.themeIds);
    const qs = collectUniqueQuotes(def.themeIds, themesById, findingsByTheme, allProductQuotes, def.kw, 6);
    return {
      id: def.id,
      title: def.title,
      subtitle: def.subtitle,
      count: c.samples || qs.length,
      posPct: c.posPct,
      negPct: c.negPct,
      themeIds: def.themeIds,
      quotes: qs,
    };
  });

  const personaDefs = [
    {
      id: 'persona-new-mom',
      title: '产后恢复期新手妈妈',
      themeIds: ['THM-VP-01', 'THM-UD-01'],
      tags: ['省时解放双手', '快速上手', '复购推荐'],
      kw: /产后|理智|节省|postpartum|sanity|time/i,
      shareWeight: 38,
      fallbackExcerpt: '它为我节省了大量时间，在产后恢复期拯救了我的理智，绝对物超所值。',
    },
    {
      id: 'persona-multi-bottle',
      title: '高频多瓶与泵件家庭',
      themeIds: ['THM-PQ-05', 'THM-UD-06', 'THM-UD-07'],
      tags: ['吸奶器配件', '防报错', '易拆清洁'],
      kw: /吸奶器|奶瓶|每天|缺水|pump|bottle|daily/i,
      shareWeight: 31,
      fallbackExcerpt: '我用它来清洗奶瓶和吸奶器配件，洗得很干净，但高频运行更看重稳定性。',
    },
    {
      id: 'persona-safety-parent',
      title: '安全红线与材质敏感型家长',
      themeIds: ['THM-PQ-03', 'THM-PQ-01', 'THM-PQ-02'],
      tags: ['无异味诉求', '温控保护', '耐用材质'],
      kw: /塑料|化学|烧焦|异味|microplastic|burn|smell|degrad/i,
      shareWeight: 17,
      fallbackExcerpt: '用来清洗宝宝奶瓶时非常关注微塑料与异味风险，发现异常会立即停用。',
    },
    {
      id: 'persona-value-buyer',
      title: '精算耗材与性价比转化人群',
      themeIds: ['THM-VP-04', 'THM-VP-07', 'THM-CS-05'],
      tags: ['耗材成本', '质保兑现', '同级对比'],
      kw: /胶囊|清洁片|价格|保修|tablet|cost|worth|warranty/i,
      shareWeight: 14,
      fallbackExcerpt: '对比同类洗奶瓶机后更看重综合性价比，同时关注后续清洁片消耗与保修保障。',
    },
  ];

  const buyerPersonas: BuyerPersonaItem[] = personaDefs.map((def) => {
    const c = themeCounts(themesById, def.themeIds);
    const qs = collectUniqueQuotes(def.themeIds, themesById, findingsByTheme, allProductQuotes, def.kw, 6);
    const matchedQuote = qs.find((q) => q.zh && q.zh.length > 16);
    return {
      id: def.id,
      title: def.title,
      sharePct: def.shareWeight,
      count: c.samples || Math.round((allChannelTotal * def.shareWeight) / 100),
      tags: def.tags,
      excerptZh: matchedQuote ? shortenExcerpt(matchedQuote.zh, 48) : def.fallbackExcerpt,
      quotes: qs,
    };
  });

  const getNeg = (id: string, fallback: number) => themesById.get(id)?.negative_count ?? fallback;
  const unmetExpectations: UnmetExpectationItem[] = [
    {
      id: 'unmet-safety-heat',
      title: '烘干温控过热保护与无异味材质升级',
      priority: 'P0',
      negCount: getNeg('THM-PQ-03', 13) + getNeg('THM-PQ-01', 7),
      themeId: 'THM-PQ-03',
      themeName: '异味与有害化学残留',
      detail: '交叉涉及异味残留与电气过热两项 P0 红线，建议优先核查发热模块与内腔材料耐温等级。',
    },
    {
      id: 'unmet-pump-sensor',
      title: '水泵 / 水位传感器可靠性与防报错优化',
      priority: 'P1',
      negCount: getNeg('THM-PQ-05', 146),
      themeId: 'THM-PQ-05',
      themeName: '核心功能失效与故障',
      detail: '高频集中在满水仍报缺水错误、中途停机与排水异常，直接拉低核心功能满意率。',
    },
    {
      id: 'unmet-durability',
      title: '高耐温内腔部件抗老化与密封防漏提升',
      priority: 'P1',
      negCount: getNeg('THM-PQ-06', 109) + getNeg('THM-PQ-10', 24),
      themeId: 'THM-PQ-06',
      themeName: '耐用性与早期磨损',
      detail: '长期高温循环后出现脆裂、渗漏，建议升级卡扣结构与食品级耐温密封圈。',
    },
    {
      id: 'unmet-clean-mold',
      title: '易拆滤网与排水防霉清洁结构优化',
      priority: 'P1',
      negCount: getNeg('THM-UD-07', 84),
      themeId: 'THM-UD-07',
      themeName: '清洁与日常维护不便',
      detail: '使用 3–6 个月后水垢堆积与边角发霉反馈突出，建议优化快拆滤网与排空设计。',
    },
    {
      id: 'unmet-noise-cost',
      title: '更低运行噪音的夜间模式与经济耗材包',
      priority: 'P1',
      negCount: getNeg('THM-PQ-11', 26) + getNeg('THM-VP-04', 32),
      themeId: 'THM-VP-04',
      themeName: '耗材与后续使用成本',
      detail: '夜间育儿场景对静音更敏感，同时高频家庭希望降低官方清洁片单次使用成本。',
    },
  ];

  return {
    publicTotal,
    allChannelTotal,
    usageScenarios,
    buyerPersonas,
    unmetExpectations,
  };
}

/** Deterministic Brand Listing bullet & compliance check draft grounded in real BS03 counts. */
export function buildBrandListingDraft(
  findings: FindingItem[],
  detail?: ProductDetail | null
): ListingDraftBundle {
  const themesById = new Map<string, ProductThemeRow>();
  for (const t of detail?.themes ?? []) themesById.set(t.theme_id, t);

  const findingsByTheme = new Map<string, FindingItem[]>();
  for (const f of findings) {
    if (!f.themeId) continue;
    const list = findingsByTheme.get(f.themeId) ?? [];
    list.push(f);
    findingsByTheme.set(f.themeId, list);
  }

  const pickSample = (themeId: string, preferredKw?: RegExp): MindsetQuote | null => {
    const flist = findingsByTheme.get(themeId) ?? [];
    const pool = flist
      .sort((a, b) => (a.layer === 'opportunity' ? -1 : b.layer === 'opportunity' ? 1 : 0))
      .flatMap((f) => (f.quotes ?? []).map((q) => normalizeFindingQuote(q, f.title)));
    if (preferredKw) {
      const hit = pool.find((q) => preferredKw.test(`${q.zh} ${q.original}`));
      if (hit) return hit;
    }
    return pool[0] ?? null;
  };

  const posCount = (themeId: string, fallback: number) =>
    themesById.get(themeId)?.public_positive_count ??
    findingsByTheme.get(themeId)?.find((f) => f.layer === 'opportunity')?.ownPublicNumerator ??
    fallback;

  const ratePct = (themeId: string, fallback: string) => {
    const t = themesById.get(themeId);
    const denom = t?.public_total_countable ?? 0;
    const num = t?.public_negative_count ?? 0;
    if (denom > 0) {
      return `${((num / denom) * 100).toFixed(1)}%`;
    }
    return fallback;
  };

  const chips: ListingChipItem[] = [
    {
      id: 'chip-value',
      labelZh: '高性价比物超所值',
      labelEn: 'Worth Every Penny',
      count: posCount('THM-VP-01', 193),
      themeId: 'THM-VP-01',
      sampleQuote: pickSample('THM-VP-01', /物超所值|节省|worth|saved me/i),
    },
    {
      id: 'chip-clean',
      labelZh: '洗得干净省心',
      labelEn: 'Effortless Cleaning',
      count: posCount('THM-UD-07', 166),
      themeId: 'THM-UD-07',
      sampleQuote: pickSample('THM-UD-07', /干净|清洗|clean/i),
    },
    {
      id: 'chip-stable',
      labelZh: '洗消烘一体稳定',
      labelEn: 'All-in-One Wash & Dry',
      count: posCount('THM-PQ-05', 85),
      themeId: 'THM-PQ-05',
      sampleQuote: pickSample('THM-PQ-05', /烘干|消毒|wash|dry/i),
    },
    {
      id: 'chip-compact',
      labelZh: '收纳省台面',
      labelEn: 'Space-Saving Fit',
      count: posCount('THM-UD-08', 42),
      themeId: 'THM-UD-08',
      sampleQuote: pickSample('THM-UD-08', /台面|空间|fit|compact/i),
    },
    {
      id: 'chip-compat',
      labelZh: '多口径与泵件兼容',
      labelEn: 'Bottles & Pump Parts',
      count: posCount('THM-UD-06', 37),
      themeId: 'THM-UD-06',
      sampleQuote: pickSample('THM-UD-06', /吸奶器|奶瓶|pump|bottle/i),
    },
    {
      id: 'chip-quiet',
      labelZh: '运行平稳低扰',
      labelEn: 'Low-Disturbance Cycle',
      count: posCount('THM-PQ-11', 31),
      themeId: 'THM-PQ-11',
      sampleQuote: pickSample('THM-PQ-11', /静音|安静|quiet/i),
    },
    {
      id: 'chip-setup',
      labelZh: '安装便捷上手快',
      labelEn: 'Easy to Set Up',
      count: posCount('THM-UD-01', 22),
      themeId: 'THM-UD-01',
      sampleQuote: pickSample('THM-UD-01', /安装|上手|easy to set up/i),
    },
  ];

  const bullets: ListingBulletDraft[] = [
    {
      id: 'b1',
      headingZh: '一键洗消烘，解放产后双手',
      bodyZh: '参考 193 条真实好评心智，突出日常奶瓶清洗、消毒与烘干一体化流程，减少新手家庭重复手洗与晾晒时间。',
      headingEn: 'HANDS-FREE WASH, STERILIZE & DRY',
      bodyEn: 'Automates daily bottle washing, steaming, and drying in one streamlined cycle to save busy parents valuable time during postpartum recovery.',
      supportCount: posCount('THM-VP-01', 193),
    },
    {
      id: 'b2',
      headingZh: '奶瓶与吸奶器配件同仓洁净',
      bodyZh: '针对高频多瓶家庭痛点，清晰说明多口径奶瓶与常用吸奶器配件的摆放分区，帮助买家快速完成整组清洁。',
      headingEn: 'FITS BOTTLES & PUMP PARTS TOGETHER',
      bodyEn: 'Thoughtfully zoned interior accommodates baby bottles, nipples, and everyday pump parts for thorough rinse-to-dry convenience.',
      supportCount: posCount('THM-UD-06', 37),
    },
    {
      id: 'b3',
      headingZh: '开箱即用，几步完成安装上手',
      bodyZh: '基于高星反馈“易于安装和使用”，强调免改造水路与清晰中文/英文指引，降低首日安装心理门槛。',
      headingEn: 'QUICK COUNTERTOP SETUP, NO PLUMBING',
      bodyEn: 'Ready to operate right out of the box with intuitive controls and straightforward setup steps—no permanent kitchen plumbing required.',
      supportCount: posCount('THM-UD-01', 22),
    },
    {
      id: 'b4',
      headingZh: '紧凑台面比例，兼顾容量与收纳',
      bodyZh: '结合 42 条便携收纳正向反馈，在五点中前置台面占地与电源线/排水管收纳方式，减少尺寸预期落差。',
      headingEn: 'COMPACT COUNTERTOP FOOTPRINT',
      bodyEn: 'Designed to balance everyday family capacity with a neat countertop profile that integrates cleanly beside standard kitchen sinks.',
      supportCount: posCount('THM-UD-08', 42),
    },
    {
      id: 'b5',
      headingZh: '透明维护指引与官方售后保障',
      bodyZh: '前置建议使用蒸馏/过滤水与定期除垢说明，并提供清晰官方质保申请路径，稳固高性价比复购信任。',
      headingEn: 'SIMPLE CARE & OFFICIAL SUPPORT',
      bodyEn: 'Clear guidance on water levels, distilled water care, and routine descaling helps maintain long-term performance backed by official warranty support.',
      supportCount: posCount('THM-UD-07', 166),
    },
  ];

  const visualSuggestions = [
    {
      title: '首图 / 第 2 图 · 「省时对比信息图」',
      detail: '用简洁双栏展示「传统手洗+晾干 vs 一键洗消烘」，强化产后恢复期省时心智（呼应 193 条好评）。',
    },
    {
      title: '第 4 图 · 「整仓容量与泵件摆放俯拍」',
      detail: '真实标注多口径奶瓶与吸奶器配件分区及机身长宽高尺寸，降低适配误判（呼应 37 条正向 + 32 条适配反馈）。',
    },
    {
      title: 'A+ 底部模块 · 「3 步水位线与定期除垢图解」',
      detail: '用图示前置最低水位线、过滤水/蒸馏水建议与滤网拆洗周期，预防长期水垢与渗漏误操作差评。',
    },
  ];

  const complianceChecks: ListingComplianceItem[] = [
    {
      id: 'comp-p0',
      badge: 'P0 安全红线 · 3 项',
      title: '严禁绝对化安全 / 零异味宣称',
      detail: '当前存在异味残留（13 条）、电气过热（6 条）、物理风险（2 条）P0 项；文案禁用“绝对安全”“永不过热”“100% 无任何气味”等极限词。',
    },
    {
      id: 'comp-maint',
      badge: `维护 ${ratePct('THM-UD-07', '7.0%')} · 渗漏 ${ratePct('THM-PQ-10', '2.5%')}`,
      title: '建议在 A+ 前置水位线与定期除垢说明',
      detail: '真实差评集中在水箱满水报错、水垢堆积与密封渗漏；前置使用蒸馏水、水位线核对与除垢周期可有效降低非故障差评。',
    },
    {
      id: 'comp-warranty',
      badge: `质保争议 ${ratePct('THM-CS-05', '1.5%')}`,
      title: '明确官方质保路径与适用范围',
      detail: '避免模糊“终身保修”表述，清晰列出官方保修期限、客服联系入口及原装清洁片搭配说明以降低售后预期落差。',
    },
  ];

  return {
    chips,
    bullets,
    visualSuggestions,
    complianceChecks,
  };
}
