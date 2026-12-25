import React, { useEffect, useState } from 'react';
import {
  CompetitorRecommendation,
  getOnboardingStatus,
  OnboardingGoal,
  ParsedProductInfo,
  postOnboardingParse,
  postOnboardingSubmit,
} from '../api/client';
import { trackEvent } from '../api/events';
import { useResource } from '../api/useResource';
import { ProductBadgeAvatar } from '../components/ProductBadgeAvatar';
import { FailureState, failureToastMessage, StateView } from '../components/StateView';
import { SageCheckbox, SageSegmentedControl } from '../components/ui';
import { RolePerspective, ROLES } from '../data/mockData';

interface Props {
  onNavigate: (path: string) => void;
  onToast: (msg: string) => void;
  onDataMutated?: () => void;
}

const SAMPLE_AMAZON_URL = 'https://www.amazon.com/dp/B0D7M8K9L2';
const SAMPLE_SHOPIFY_URL = 'https://shop.kleanpal-demo.com/products/bottle-washer-pro';

function parseUrlLocallyFallback(rawInput: string): ParsedProductInfo | null {
  const input = rawInput.trim();
  if (!input) return null;

  // Bare 10-character Amazon ASIN
  if (/^[A-Z0-9]{10}$/i.test(input)) {
    const sku = input.toUpperCase();
    return {
      platform: 'amazon',
      platform_label: 'Amazon',
      site: 'amazon.com',
      country_code: 'US',
      sku,
      suggested_title:
        sku === 'B0D7M8K9L2' ? 'KleanPal Bottle Washer Pro (Amazon US)' : `Amazon 商品 ${sku}`,
    };
  }

  let parsedUrl: URL | null = null;
  try {
    parsedUrl = new URL(/^https?:\/\//i.test(input) ? input : `https://${input}`);
  } catch {
    return null;
  }

  const host = parsedUrl.hostname.toLowerCase();
  const pathname = parsedUrl.pathname;

  // Amazon product link (/dp/ASIN or /gp/product/ASIN)
  const amazonMatch = pathname.match(/\/(?:dp|gp\/product)\/([A-Z0-9]{10})/i);
  if (host.includes('amazon.') && amazonMatch) {
    const sku = amazonMatch[1].toUpperCase();
    const countryMap: Array<[string, string, string]> = [
      ['amazon.co.uk', 'amazon.co.uk', 'UK'],
      ['amazon.de', 'amazon.de', 'DE'],
      ['amazon.co.jp', 'amazon.co.jp', 'JP'],
      ['amazon.ca', 'amazon.ca', 'CA'],
      ['amazon.fr', 'amazon.fr', 'FR'],
      ['amazon.it', 'amazon.it', 'IT'],
      ['amazon.es', 'amazon.es', 'ES'],
    ];
    const matched = countryMap.find(([suffix]) => host.endsWith(suffix));
    const site = matched ? matched[1] : 'amazon.com';
    const country_code = matched ? matched[2] : 'US';
    return {
      platform: 'amazon',
      platform_label: 'Amazon',
      site,
      country_code,
      sku,
      suggested_title:
        sku === 'B0D7M8K9L2'
          ? 'KleanPal Bottle Washer Pro · 桌面洗奶瓶消毒一体机'
          : `Amazon 商品 ${sku}`,
    };
  }

  // Shopify product link (/products/<handle>)
  const shopifyMatch = pathname.match(/\/products\/([a-z0-9\-_]+)/i);
  if (shopifyMatch) {
    const handle = shopifyMatch[1];
    const titleFromHandle =
      handle.toLowerCase() === 'bottle-washer-pro'
        ? 'KleanPal Bottle Washer Pro · 品牌独立站旗舰款'
        : handle
            .split(/[-_]+/)
            .filter(Boolean)
            .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
            .join(' ');
    return {
      platform: 'shopify',
      platform_label: 'Shopify 独立站',
      site: host,
      country_code: 'US',
      sku: handle.toUpperCase(),
      suggested_title: titleFromHandle,
    };
  }

  // Walmart product link (/ip/.../<id>)
  const walmartMatch = pathname.match(/\/ip\/(?:[^/]+\/)?(\d{5,15})/);
  if (host.includes('walmart.') && walmartMatch) {
    const sku = walmartMatch[1];
    return {
      platform: 'walmart',
      platform_label: 'Walmart',
      site: 'walmart.com',
      country_code: 'US',
      sku,
      suggested_title: `Walmart 商品 #${sku}`,
    };
  }

  return null;
}

const FALLBACK_GOALS: OnboardingGoal[] = [
  {
    key: 'safety_rating',
    label: '优先守住安全底线与星级稳定（P0 风险预警）',
    desc: '第一时间捕捉过热、漏液、过敏等高风险差评并置顶提醒。',
  },
  {
    key: 'returns_service',
    label: '降低无故障退货与客服高频重复咨询',
    desc: '识别安装困惑、配件兼容与预期落差，减少退货与客服进线。',
  },
  {
    key: 'competitor_selling_points',
    label: '对比核心竞品，提炼本品差异化卖点',
    desc: '找出本品最被认可的优势与竞品高频短板，沉淀主图与详情页素材。',
  },
  {
    key: 'effect_review',
    label: '持续跟踪改良动作落地后的 21 天口碑变化',
    desc: '把问题交给 Sage App 专家执行，并回看差评率与星级改善效果。',
  },
];

export const OnboardingPage: React.FC<Props> = ({ onNavigate, onToast, onDataMutated }) => {
  const [statusRes, reloadStatus] = useResource(getOnboardingStatus, [], '/api/v1/workbench/onboarding');
  const status = statusRes.state === 'ready' ? statusRes.data : null;

  const [ownUrl, setOwnUrl] = useState('');
  const [ownTitle, setOwnTitle] = useState('');
  const [category, setCategory] = useState('');
  const [addAsAdditionalOwn, setAddAsAdditionalOwn] = useState(false);
  const [parsedOwn, setParsedOwn] = useState<ParsedProductInfo | null>(null);
  const [parseError, setParseError] = useState<string | null>(null);
  const [parsing, setParsing] = useState(false);

  const [recommended, setRecommended] = useState<CompetitorRecommendation[]>([]);
  const [selectedRecSkus, setSelectedRecSkus] = useState<string[]>([]);
  const [recNote, setRecNote] = useState<string>(
    '公开采集自动发现竞品正在接入中，当前优先从同品类已监测商品推荐，也可手动粘贴最多 10 个竞品链接。'
  );
  const [manualCompUrls, setManualCompUrls] = useState<string[]>(['', '', '']);
  const [selectedChannels, setSelectedChannels] = useState<{
    publicReviews: boolean;
    shopify: boolean;
    zendesk: boolean;
  }>({ publicReviews: true, shopify: true, zendesk: true });

  const [primaryGoal, setPrimaryGoal] = useState<string>('safety_rating');
  const [defaultRole, setDefaultRole] = useState<RolePerspective>('老板');
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  useEffect(() => {
    if (!status) return;
    if (status.primary_goal) setPrimaryGoal(status.primary_goal);
    if (status.default_role && (ROLES as readonly string[]).includes(status.default_role)) {
      setDefaultRole(status.default_role as RolePerspective);
    }
    if (status.own_product && !ownUrl) {
      setOwnTitle((prev) => prev || status.own_product!.title);
      setCategory((prev) => prev || status.own_product!.category);
    }
    // Sync once when onboarding status loads.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusRes.state]);

  const goals = status?.goals?.length ? status.goals : FALLBACK_GOALS;

  const handleParseOwn = async (overrideUrl?: string) => {
    const trimmed = (overrideUrl !== undefined ? overrideUrl : ownUrl).trim();
    if (!trimmed) {
      setParseError('请粘贴本品商品链接或 Amazon ASIN（支持 Amazon、Shopify、Walmart）。');
      setParsedOwn(null);
      return;
    }
    setParsing(true);
    setParseError(null);
    setSubmitError(null);
    const res = await postOnboardingParse(trimmed, category.trim() || undefined);
    setParsing(false);
    if (res.status === 200 && res.data?.parsed) {
      setParsedOwn(res.data.parsed);
      setOwnTitle((prev) =>
        overrideUrl !== undefined
          ? res.data!.parsed!.suggested_title
          : prev.trim() || res.data!.parsed!.suggested_title
      );
      const recs = res.data.recommendations?.recommended ?? [];
      setRecommended(recs);
      setSelectedRecSkus(recs.slice(0, 3).map((r) => r.sku));
      if (res.data.recommendations?.source_note) {
        setRecNote(res.data.recommendations.source_note);
      }
      return;
    }
    // Graceful local deterministic preview fallback when offline preview shim returns 404/non-200
    const localParsed = parseUrlLocallyFallback(trimmed);
    if (localParsed) {
      setParsedOwn(localParsed);
      setOwnTitle((prev) =>
        overrideUrl !== undefined
          ? localParsed.suggested_title
          : prev.trim() || localParsed.suggested_title
      );
      setCategory((prev) => prev.trim() || '母婴喂养小家电');
      return;
    }
    setParsedOwn(null);
    setParseError(
      res.data?.message || failureToastMessage(res.kind, '链接识别失败，请检查链接格式后重试。')
    );
  };

  const toggleRec = (sku: string) => {
    setSelectedRecSkus((prev) =>
      prev.includes(sku) ? prev.filter((s) => s !== sku) : prev.length < 10 ? [...prev, sku] : prev
    );
  };

  const updateManualComp = (index: number, value: string) => {
    setManualCompUrls((prev) => {
      const next = [...prev];
      next[index] = value;
      return next;
    });
  };

  const addMoreCompSlot = () => {
    setManualCompUrls((prev) => (prev.length < 10 ? [...prev, ''] : prev));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitError(null);
    setParseError(null);

    const urlToUse = ownUrl.trim();
    if (!urlToUse && !parsedOwn) {
      setParseError('请先粘贴 1 个有效的 Amazon、Shopify 或 Walmart 商品链接。');
      return;
    }

    const compPayload: {
      url?: string;
      platform?: string;
      site?: string;
      country_code?: string;
      sku?: string;
      title?: string;
      category?: string;
    }[] = [];

    for (const r of recommended) {
      if (selectedRecSkus.includes(r.sku)) {
        compPayload.push({
          platform: r.platform,
          site: r.site,
          country_code: r.country_code,
          sku: r.sku,
          title: r.title,
          category: r.category || category.trim(),
        });
      }
    }
    for (const raw of manualCompUrls) {
      const u = raw.trim();
      if (u && compPayload.length < 10) {
        compPayload.push({ url: u, category: category.trim() || undefined });
      }
    }

    setSubmitting(true);
    const res = await postOnboardingSubmit({
      own_product: urlToUse
        ? { url: urlToUse, title: ownTitle.trim() || undefined, category: category.trim() || undefined }
        : {
            platform: parsedOwn?.platform,
            site: parsedOwn?.site,
            country_code: parsedOwn?.country_code,
            sku: parsedOwn?.sku,
            title: ownTitle.trim() || parsedOwn?.suggested_title,
            category: category.trim() || undefined,
          },
      competitors: compPayload,
      primary_goal: primaryGoal,
      default_role: defaultRole,
      add_as_additional_own: addAsAdditionalOwn,
    });
    setSubmitting(false);

    if (res.status === 201 && res.data?.own_product) {
      trackEvent('wb_onboard_submit', {
        platform: res.data.own_product.platform,
        goal_type: primaryGoal,
        competitor_count: res.data.competitors?.length ?? 0,
      });
      onDataMutated?.();
      onToast(
        addAsAdditionalOwn
          ? '已追加新本品监测：总览卡片将自动显示各商品标识并开放按本品筛选。'
          : '商品与经营目标已保存，正在为你收集评论并前往客户声音总览。'
      );
      onNavigate('/workbench');
      return;
    }

    const msg = res.data?.message || failureToastMessage(res.kind, '提交失败，请检查链接和权限后重试。');
    setSubmitError(msg);
  };

  return (
    <div
      className="os-subpage-shell stack-md"
      style={{ maxWidth: 960, margin: '0 auto' }}
      data-testid="onboarding-page"
    >
      <div className="os-verdict-spine os-verdict-spine--compact">
        <div className="os-verdict-main">
          <h1 className="os-verdict-title">贴商品链接，开启首批「1+3」客户声音监测</h1>
          <div className="os-telemetry-strip">
            <span>支持 Amazon ASIN / 链接、Shopify 独立站与 Walmart 商品编号</span>
            <span className="os-telemetry-sep">·</span>
            <span>本品自动落入主位，竞品最多先配 3 款，首要目标随时可改</span>
          </div>
        </div>
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => onNavigate('/workbench')}>
          返回总览
        </button>
      </div>

      {statusRes.state === 'failed' && (
        <FailureState kind={statusRes.kind} what="冷启动进度" onRetry={reloadStatus} variant="bar" />
      )}

      {/* Real review-count progress panel */}
      {status && status.total_products > 0 && (
        <section
          className="os-embossed-card stack-sm"
          style={{ padding: '20px 24px' }}
          aria-label="当前建档进度"
        >
          <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
            <div>
              <h2 className="section-title">当前首批建档进度（按真实评论数计算）</h2>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                已监测 {status.monitored_products_count} 个商品 · 已入库 {status.total_voices.toLocaleString()} 条真实评论与脱敏工单
              </div>
            </div>
            {status.setup_stage === 'ready' && (
              <button type="button" className="btn btn-primary btn-sm" onClick={() => onNavigate('/workbench')}>
                已就绪，进入总览 →
              </button>
            )}
          </div>

          {status.ready_products < status.total_products ? (
            <StateView
              kind="computing"
              variant="inline"
              title="首批「1+3」建档计算中"
              message="已登记监测商品，评论到齐后总览会自动展示真实结论，可随时离开本页。"
              progress={{ done: status.ready_products, total: status.total_products, unit: ' 款商品' }}
            />
          ) : (
            <div className="card-subtle row-between" style={{ padding: '10px 12px' }}>
              <span style={{ fontSize: 'var(--text-sm)' }}>
                <strong style={{ color: 'var(--signal-verified)' }}>✓ 首批已就绪</strong> 已处理{' '}
                {status.ready_products} / {status.total_products} 款商品，共 {status.total_voices.toLocaleString()} 条真实声音。
              </span>
            </div>
          )}

          <div className="grid-4" style={{ fontSize: 'var(--text-xs)' }}>
            {status.first_batch.map((item) => (
              <div key={item.product_id} className="card-subtle stack-xs" style={{ padding: 10, minWidth: 0 }}>
                <div className="row" style={{ gap: 8, alignItems: 'center', minWidth: 0 }}>
                  <ProductBadgeAvatar
                    title={item.title}
                    isOwn={item.is_own}
                    rank={item.is_own ? null : item.slot_index}
                    size="sm"
                  />
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div className="muted" style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {item.is_own ? '本品' : `竞品 #${item.slot_index}`} · {item.platform_label ?? item.platform}
                    </div>
                    <strong
                      style={{
                        display: 'block',
                        marginTop: 1,
                        overflow: 'hidden',
                        textOverflow: 'ellipsis',
                        whiteSpace: 'nowrap',
                      }}
                      title={item.title}
                    >
                      {item.title}
                    </strong>
                  </div>
                </div>
                <div className="mono" style={{ color: 'var(--ink-muted)', fontSize: 'var(--text-xs)', overflowWrap: 'anywhere' }}>
                  {item.sku}
                </div>
                <div
                  style={{
                    color: item.status === 'ready' ? 'var(--signal-verified)' : 'var(--brand-primary)',
                  }}
                >
                  {item.status === 'ready' ? `✓ ${item.voice_count} 条已就绪` : '◴ 0 条 · 等待公开采集'}
                </div>
              </div>
            ))}
          </div>

          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
            {status.collection_trigger.note}
          </div>
        </section>
      )}

      {/* Main real onboarding form */}
      <form className="stack-md" onSubmit={handleSubmit} noValidate>
        {/* 1. Locate own product (ASIN / URL & site; supports multi-own-product rule) */}
        <section
          className="os-embossed-card stack-sm"
          style={{ padding: '20px 24px' }}
          aria-label="第一步：定位本品"
        >
          <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
            <h2 className="section-title">1. 定位本品（ASIN / 链接与站点）</h2>
            <span className="badge badge-neutral">Amazon · Shopify · Walmart</span>
          </div>
          <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
            支持 Amazon 商品链接（含 /dp/ASIN 或直接输入 10 位 ASIN）、Shopify 商品页（/products/...）、Walmart 商品页（/ip/编号）。
          </p>
          {status?.own_product && (
            <div className="card-subtle row-between" style={{ padding: '10px 12px', gap: 10, flexWrap: 'wrap' }}>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', flex: '1 1 320px' }}>
                <strong>多本品显隐联动规则：</strong>
                监测 1 款本品时，总览卡片自动隐藏重复商品标识；新增至 ≥ 2 款本品时，总览卡片自动恢复显示每卡商品标识并解锁按本品筛选。
              </div>
              <SageSegmentedControl<'update' | 'add'>
                ariaLabel="本品建档方式"
                dataTestId="onboarding-own-mode-segment"
                value={addAsAdditionalOwn ? 'add' : 'update'}
                options={[
                  { value: 'update', label: '更新当前主本品' },
                  { value: 'add', label: '追加新本品' },
                ]}
                onChange={(next) => setAddAsAdditionalOwn(next === 'add')}
              />
            </div>
          )}

          <div className="row" style={{ gap: 8, alignItems: 'stretch', flexWrap: 'wrap' }}>
            <input
              type="text"
              className="query-input"
              aria-label="粘贴本品商品链接或 Amazon ASIN"
              value={ownUrl}
              onChange={(e) => {
                setOwnUrl(e.target.value);
                if (parseError) setParseError(null);
              }}
              placeholder="例如：https://www.amazon.com/dp/B09XYZ1234 或 https://brand.myshopify.com/products/warmer"
              style={{
                flex: '1 1 360px',
                minWidth: 0,
                border: '1px solid var(--border-control)',
                borderRadius: 'var(--radius-sm)',
                padding: '8px 12px',
              }}
            />
            <button
              type="button"
              className="btn btn-secondary"
              disabled={parsing}
              onClick={() => void handleParseOwn()}
            >
              {parsing ? '识别中…' : '识别商品链接'}
            </button>
          </div>

          <div className="onboarding-sample-row" data-testid="onboarding-sample-chips">
            <span className="onboarding-sample-label">快速体验示例：</span>
            <button
              type="button"
              className="onboarding-sample-chip"
              data-testid="onboarding-sample-amazon"
              disabled={parsing}
              onClick={() => {
                setOwnUrl(SAMPLE_AMAZON_URL);
                setParseError(null);
                void handleParseOwn(SAMPLE_AMAZON_URL);
              }}
            >
              示例：Amazon US 洗奶瓶机链接
            </button>
            <button
              type="button"
              className="onboarding-sample-chip"
              data-testid="onboarding-sample-shopify"
              disabled={parsing}
              onClick={() => {
                setOwnUrl(SAMPLE_SHOPIFY_URL);
                setParseError(null);
                void handleParseOwn(SAMPLE_SHOPIFY_URL);
              }}
            >
              示例：Shopify 品牌独立站商品
            </button>
          </div>

          {parseError && (
            <div
              role="alert"
              style={{
                padding: '8px 12px',
                borderRadius: 'var(--radius-sm)',
                background: 'var(--signal-risk-bg)',
                border: '1px solid var(--signal-risk-border)',
                color: 'var(--signal-risk)',
                fontSize: 'var(--text-xs)',
              }}
            >
              {parseError}
            </div>
          )}

          {parsedOwn && (
            <div
              className="card-subtle stack-sm"
              style={{ padding: 14 }}
              data-testid="onboarding-parsed-preview"
            >
              <div className="row" style={{ gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
                <ProductBadgeAvatar title={ownTitle || parsedOwn.suggested_title} isOwn size="md" />
                <div className="stack-xs" style={{ flex: '1 1 240px', minWidth: 0 }}>
                  <div style={{ fontSize: 'var(--text-base)', fontWeight: 600, color: 'var(--ink-primary)' }}>
                    {ownTitle || parsedOwn.suggested_title}
                  </div>
                  <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                    <span className="badge badge-success">✓ 已识别</span>
                    <span className="badge badge-info">{parsedOwn.platform_label}</span>
                    <span className="badge badge-neutral">
                      {parsedOwn.site} ({parsedOwn.country_code})
                    </span>
                    <span className="badge badge-neutral mono">编号：{parsedOwn.sku}</span>
                  </div>
                </div>
              </div>
              <div className="grid-2" style={{ gap: 10 }}>
                <label className="stack-xs" style={{ fontSize: 'var(--text-xs)' }}>
                  <span style={{ color: 'var(--ink-secondary)', fontWeight: 600 }}>本品名称（可修改）</span>
                  <input
                    type="text"
                    aria-label="本品名称"
                    value={ownTitle}
                    onChange={(e) => setOwnTitle(e.target.value)}
                    style={{
                      border: '1px solid var(--border-control)',
                      borderRadius: 'var(--radius-sm)',
                      padding: '6px 10px',
                      fontSize: 'var(--text-sm)',
                    }}
                  />
                </label>
                <label className="stack-xs" style={{ fontSize: 'var(--text-xs)' }}>
                  <span style={{ color: 'var(--ink-secondary)', fontWeight: 600 }}>所属品类（用于推荐同品类竞品）</span>
                  <input
                    type="text"
                    aria-label="所属品类"
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    placeholder="例如：母婴喂养 / 厨房小家电"
                    style={{
                      border: '1px solid var(--border-control)',
                      borderRadius: 'var(--radius-sm)',
                      padding: '6px 10px',
                      fontSize: 'var(--text-sm)',
                    }}
                  />
                </label>
              </div>
            </div>
          )}
        </section>

        {/* 2. Configure up to 10 benchmark competitors */}
        <section
          className="os-embossed-card stack-sm"
          style={{ padding: '20px 24px' }}
          aria-label="第二步：配置对标竞品"
        >
          <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
            <h2 className="section-title">2. 配置对标竞品（自动推荐或手动输入，最多 10 款）</h2>
            <span className="badge badge-neutral">首批建议 3 款 · 上限 10 款</span>
          </div>
          <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
            {recNote}
          </p>

          {recommended.length > 0 && (
            <div className="stack-xs">
              <div style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-secondary)' }}>
                从本工作区已监测商品推荐（点击勾选）：
              </div>
              <div className="grid-3">
                {recommended.map((item) => {
                  const checked = selectedRecSkus.includes(item.sku);
                  return (
                    <button
                      key={item.product_id}
                      type="button"
                      aria-pressed={checked}
                      className="card-subtle card-button"
                      style={{
                        padding: 10,
                        borderColor: checked ? 'var(--brand-primary)' : 'var(--border-hairline)',
                        background: checked ? 'var(--bg-subtle-blue)' : 'var(--bg-surface)',
                      }}
                      onClick={() => toggleRec(item.sku)}
                    >
                      <div className="row-between" style={{ marginBottom: 4 }}>
                        <span className="badge badge-neutral">{item.platform}</span>
                        <span
                          style={{
                            fontSize: 12,
                            fontWeight: 600,
                            color: checked ? 'var(--brand-primary)' : 'var(--ink-muted)',
                          }}
                        >
                          {checked ? '✓ 已选' : '选择'}
                        </span>
                      </div>
                      <strong style={{ fontSize: 'var(--text-xs)' }}>{item.title}</strong>
                      <div className="mono" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                        {item.sku}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <div className="stack-xs">
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 6 }}>
              <span style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-secondary)' }}>
                手动粘贴竞品链接或 ASIN（可选，当前 {manualCompUrls.length} 格，最多 10 款）：
              </span>
              {manualCompUrls.length < 10 && (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  style={{ border: '1px solid var(--border-hairline)' }}
                  onClick={addMoreCompSlot}
                >
                  + 添加更多竞品链接（{manualCompUrls.length}/10）
                </button>
              )}
            </div>
            {manualCompUrls.map((val, idx) => (
              <input
                key={idx}
                type="text"
                aria-label={`竞品 ${idx + 1} 商品链接`}
                value={val}
                onChange={(e) => updateManualComp(idx, e.target.value)}
                placeholder={`竞品 ${idx + 1} 链接（支持 Amazon / Shopify / Walmart，可留空）`}
                style={{
                  width: '100%',
                  border: '1px solid var(--border-control)',
                  borderRadius: 'var(--radius-sm)',
                  padding: '8px 12px',
                  fontSize: 'var(--text-sm)',
                }}
              />
            ))}
          </div>
        </section>

        {/* 3. Select acquisition channels, primary goal & confirm */}
        <section
          className="os-embossed-card stack-sm"
          style={{ padding: '20px 24px' }}
          aria-label="第三步：选择采集渠道与首要目标"
        >
          <h2 className="section-title">3. 选择采集渠道、首要目标与建档确认</h2>
          <div className="card-subtle stack-xs" style={{ padding: 12 }}>
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <strong style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                采集渠道范围（公开评论必选，私有渠道按店铺连接自动汇总）：
              </strong>
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                已连私有平台：
                {status?.connected_platforms_cn?.length
                  ? status.connected_platforms_cn.join(' / ')
                  : '暂未连接（可在数据源与设置补齐）'}
              </span>
            </div>
            <div className="row" style={{ gap: 16, flexWrap: 'wrap', fontSize: 'var(--text-xs)' }}>
              <SageCheckbox
                checked={selectedChannels.publicReviews}
                disabled
                label="Amazon / 平台公开评论（默认必选）"
                onChange={() => undefined}
              />
              <SageCheckbox
                checked={selectedChannels.shopify}
                label="Shopify 独立站退货与订单备注"
                onChange={(checked) => setSelectedChannels((c) => ({ ...c, shopify: checked }))}
              />
              <SageCheckbox
                checked={selectedChannels.zendesk}
                label="Zendesk 客服工单与买家消息"
                onChange={(checked) => setSelectedChannels((c) => ({ ...c, zendesk: checked }))}
              />
            </div>
          </div>
          <p style={{ margin: 0, fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
            首要目标保存到当前工作区，用于设定总览重点排序；无论怎么选，P0 安全风险始终置顶。
          </p>

          <div className="grid-2" role="radiogroup" aria-label="首要经营目标（4 选 1）">
            {goals.map((g) => {
              const selected = primaryGoal === g.key;
              return (
                <button
                  key={g.key}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  className="card-subtle card-button"
                  style={{
                    padding: 12,
                    borderColor: selected ? 'var(--brand-primary)' : 'var(--border-hairline)',
                    background: selected ? 'var(--bg-subtle-blue)' : 'var(--bg-surface)',
                  }}
                  onClick={() => setPrimaryGoal(g.key)}
                >
                  <div className="row-between" style={{ marginBottom: 4 }}>
                    <strong style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-primary)' }}>{g.label}</strong>
                    <span className={`badge ${selected ? 'badge-info' : 'badge-neutral'}`}>
                      {selected ? '已选' : '可选'}
                    </span>
                  </div>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>{g.desc}</div>
                </button>
              );
            })}
          </div>

          <div className="row-between" style={{ marginTop: 8, flexWrap: 'wrap', gap: 10 }}>
            <div className="row" style={{ gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
              <span style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--ink-secondary)' }}>
                默认角色视角：
              </span>
              <SageSegmentedControl<RolePerspective>
                ariaLabel="默认角色视角"
                dataTestId="onboarding-role-segment"
                value={defaultRole}
                options={ROLES.map((r) => ({ value: r, label: r }))}
                onChange={(next) => setDefaultRole(next)}
              />
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => onNavigate('/connectors')}
            >
              管理店铺连接（已连 {status?.connected_sources_count ?? 0} 个）
            </button>
          </div>
        </section>

        {submitError && (
          <div
            role="alert"
            style={{
              padding: '10px 14px',
              borderRadius: 'var(--radius-sm)',
              background: 'var(--signal-risk-bg)',
              border: '1px solid var(--signal-risk-border)',
              color: 'var(--signal-risk)',
              fontSize: 'var(--text-sm)',
            }}
          >
            {submitError}
          </div>
        )}

        <div className="row-between" style={{ flexWrap: 'wrap', gap: 10 }}>
          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
            提交后立即登记监测商品并进入总览；公开评论采集端点接入前状态将如实显示为「收集中」。
          </span>
          <button type="submit" className="btn btn-primary" disabled={submitting}>
            {submitting ? '正在保存…' : '提交并开始收集'}
          </button>
        </div>
      </form>
    </div>
  );
};
