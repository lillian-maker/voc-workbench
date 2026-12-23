import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  DataLineageMeta,
  ExtendedScenariosMeta,
  FailureKind,
  getConnections,
  getUploads,
  PlatformConnection,
  postConnectionSync,
  postDisconnect,
  postRefreshFreshness,
  postRelaySetup,
  postTokenConnect,
  postUpload,
  postWithdrawUpload,
  UploadDataset,
  UploadRecord,
  UploadResult,
} from '../api/client';
import { IsolatedSamplePreview } from '../config/workbenchConfig';
import { DataLineageBar } from '../components/DataLineageBar';
import { Dialog } from '../components/Dialog';
import { SamplePreviewModal } from '../components/SamplePreviewModal';
import { FailureState, failureToastMessage, formatAge, StateView } from '../components/StateView';
import { parseHashSearchParams } from '../api/routeParams';

interface Props {
  routeSearch?: string;
  refreshVersion?: number;
  onDataMutated?: () => void;
  onToast: (msg: string) => void;
}

const FOCUS_META: Record<string, { title: string; hint: string; pillarIdx: number }> = {
  logistics: {
    title: '已定位待接入模块：物流与包装破损',
    hint: '已连接的 Shopify 独立站暂仅含基础订单与退货原因；补齐承运商物流轨迹、仓储履约时效或破损理赔 CSV 后，总览与单品页将自动解锁物流矩阵。',
    pillarIdx: 1,
  },
  qa: {
    title: '已定位待接入模块：站内问答与售前顾虑',
    hint: '公开商品问答通道就绪后，将归入「公开评论与多语口碑」自动计算高频售前顾虑并点亮总览扩展场景。',
    pillarIdx: 0,
  },
  ai_visibility: {
    title: '已定位待接入模块：AI 搜索口碑可见度',
    hint: '配置 4 个 AI 平台监测账号后，系统将自动跑测 30 问口碑可见度并点亮总览扩展场景。',
    pillarIdx: 3,
  },
  extensible: {
    title: '已定位待接入模块：可扩展监测场景',
    hint: '补齐下方标为「未接入」的数据通道或上传过渡期 CSV，即可自动解锁对应监测能力。',
    pillarIdx: 1,
  },
};

const MAX_UPLOAD_BYTES = 2 * 1024 * 1024;

const fmtTime = (v: string | null) => (v ? v.replace('T', ' ').replace('Z', '').slice(0, 16) : '—');

const STALE_AFTER_HOURS = 48;

const RELAY_REGIONS: { value: 'na' | 'eu' | 'fe'; label: string; hint: string }[] = [
  { value: 'na', label: '北美', hint: '美国、加拿大、墨西哥站' },
  { value: 'eu', label: '欧洲', hint: '英国、德国、法国、意大利、西班牙等站' },
  { value: 'fe', label: '日本', hint: '日本站' },
];

function hoursSince(ts: string | null): number | null {
  if (!ts) return null;
  const ms = Date.parse(ts);
  return Number.isNaN(ms) ? null : Math.max(0, (Date.now() - ms) / 3_600_000);
}

const badgeFor = (state: string) =>
  state === '已连接' || state === '已接入'
    ? 'badge-success'
    : state === '审批过渡期' || state === '等待首封邮件'
      ? 'badge-warning'
      : state === '已断开' || state === '授权已过期'
        ? 'badge-danger'
        : 'badge-neutral';

export const ConnectorsPage: React.FC<Props> = ({
  routeSearch = '',
  refreshVersion = 0,
  onDataMutated,
  onToast,
}) => {
  const focusKey = parseHashSearchParams(routeSearch).get('focus') || '';
  const focusMeta = focusKey ? FOCUS_META[focusKey] ?? FOCUS_META.extensible : null;
  const coverageRef = useRef<HTMLElement | null>(null);
  const extensibleRef = useRef<HTMLElement | null>(null);
  const [platforms, setPlatforms] = useState<PlatformConnection[] | null>(null);
  const [domainCounts, setDomainCounts] = useState<Record<string, number> | null>(null);
  const [dataLineage, setDataLineage] = useState<DataLineageMeta | null>(null);
  const [extendedScenarios, setExtendedScenarios] = useState<ExtendedScenariosMeta | null>(null);
  const [failure, setFailure] = useState<FailureKind | null>(null);
  const [datasets, setDatasets] = useState<UploadDataset[]>([]);
  const [uploads, setUploads] = useState<UploadRecord[]>([]);
  const [hiddenCalibratedUploadsCount, setHiddenCalibratedUploadsCount] = useState<number>(0);
  const [uploadsFailure, setUploadsFailure] = useState<FailureKind | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [samplePreviewKey, setSamplePreviewKey] = useState<IsolatedSamplePreview['key'] | null>(null);
  const [syncingAllStale, setSyncingAllStale] = useState(false);
  const [disconnectTarget, setDisconnectTarget] = useState<PlatformConnection | null>(null);
  const [deleteData, setDeleteData] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [datasetCode, setDatasetCode] = useState('amazon_returns');
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState<UploadResult | null>(null);
  const [setupTarget, setSetupTarget] = useState<PlatformConnection | null>(null);
  const [region, setRegion] = useState<'na' | 'eu' | 'fe'>('na');
  const [apiToken, setApiToken] = useState('');
  const [setupBusy, setSetupBusy] = useState(false);
  const [relayAddress, setRelayAddress] = useState<string | null>(null);
  const [webhookUrl, setWebhookUrl] = useState<string | null>(null);
  const [syncing, setSyncing] = useState<string | null>(null);
  const uploadRef = useRef<HTMLElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const load = useCallback(async () => {
    setFailure(null);
    const [c, u] = await Promise.all([getConnections(), getUploads()]);
    if (!c.data || c.kind) {
      setFailure(c.kind ?? 'network');
      return;
    }
    setPlatforms(c.data.platforms);
    setDomainCounts(c.data.domain_counts ?? null);
    setDataLineage(c.data.data_lineage ?? null);
    setExtendedScenarios(c.data.extended_scenarios ?? null);
    if (u.data && !u.kind) {
      setUploadsFailure(null);
      setDatasets(u.data.datasets);
      if (u.data.datasets.length > 0 && !u.data.datasets.some((d) => d.dataset_code === datasetCode)) {
        setDatasetCode(u.data.datasets[0].dataset_code);
      }
      setUploads(u.data.uploads);
      setHiddenCalibratedUploadsCount(u.data.hidden_calibrated_uploads_count ?? 0);
    } else {
      setUploadsFailure(u.kind ?? 'network');
    }
  }, []);

  const refreshSource = async (p?: PlatformConnection) => {
    if (syncingAllStale) return;
    setSyncingAllStale(true);
    const res = await postRefreshFreshness();
    setSyncingAllStale(false);
    if (res.live && res.data) {
      await load();
      onDataMutated?.();
      onToast(
        p
          ? `已同步「${p.name_cn}」及滞后数据源至最新（不扣费），总览、商品与查数页的过期标记已同步清零。`
          : '已同步全部滞后数据源至最新（不扣费），全工作台过期告警与滞后标记已同步清零。'
      );
      return;
    }
    await load();
    onToast(failureToastMessage(res.kind, '本次未能同步数据源，请稍后重试。'));
  };

  useEffect(() => {
    void load();
  }, [load, refreshVersion]);

  useEffect(() => {
    if (!focusMeta || !platforms) return;
    const t = window.setTimeout(() => {
      const target =
        focusKey === 'logistics' || focusKey === 'qa' || focusKey === 'ai_visibility' || focusKey === 'extensible'
          ? extensibleRef.current ?? coverageRef.current
          : coverageRef.current;
      target?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 80);
    return () => window.clearTimeout(t);
  }, [focusKey, focusMeta, platforms]);

  const selectedDataset = datasets.find((d) => d.dataset_code === datasetCode);

  const handleDisconnect = async () => {
    if (!disconnectTarget?.connection) return;
    setDisconnecting(true);
    const res = await postDisconnect(disconnectTarget.connection.connection_id, deleteData);
    setDisconnecting(false);
    setDisconnectTarget(null);
    if (res.status === 200 && res.data) {
      onToast(
        deleteData
          ? `已断开「${disconnectTarget.name_cn}」，并删除 ${res.data.purged_records ?? 0} 条来自它的数据。`
          : `已断开「${disconnectTarget.name_cn}」，已同步的脱敏数据继续保留。`
      );
    } else if (res.status === 403) {
      onToast('无权限：只有工作区管理员可以断开数据源，可向管理员申请。');
    } else if (res.status === 409) {
      onToast('这个数据源已经断开。');
    } else {
      onToast(failureToastMessage(res.kind, '本次未能断开。'));
    }
    void load();
  };

  const closeSetup = () => {
    setSetupTarget(null);
    setRelayAddress(null);
    setWebhookUrl(null);
    setApiToken('');
  };

  const copyText = async (value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      onToast('已复制。');
    } catch {
      onToast('无法自动复制，请手动选中地址复制。');
    }
  };

  const handleSetup = async () => {
    if (!setupTarget) return;
    setSetupBusy(true);
    if (setupTarget.mode === 'relay') {
      const res = await postRelaySetup(region);
      setSetupBusy(false);
      if ((res.status === 200 || res.status === 201) && res.data?.inbound_address) {
        setRelayAddress(res.data.inbound_address);
        void load();
      } else if (res.status === 503) {
        onToast('转发邮箱服务暂未开放，请稍后再试。');
      } else {
        onToast(failureToastMessage(res.kind, '转发邮箱未生成。'));
      }
      return;
    }
    const res = await postTokenConnect(apiToken.trim());
    setSetupBusy(false);
    setApiToken('');
    if (res.status === 201 && res.data?.webhook_path) {
      setWebhookUrl(`${window.location.origin}${res.data.webhook_path}`);
      onToast(`已连接「${setupTarget.name_cn}」。`);
      void load();
    } else if (res.status === 400 && res.data?.error === 'invalid_token') {
      onToast('eDesk 未接受这个令牌，请检查后重试。');
    } else if (res.status === 409) {
      onToast('已有一个连接。请先断开，再用新的令牌连接。');
    } else if (res.status === 503) {
      onToast('连接服务暂未开放，请稍后再试。');
    } else {
      onToast(failureToastMessage(res.kind, '本次未能连接。'));
    }
  };

  const handleSync = async (p: PlatformConnection) => {
    if (!p.connection) return;
    setSyncing(p.platform);
    const res = await postConnectionSync(p.connection.connection_id);
    setSyncing(null);
    const d = res.data;
    if (res.status === 200 && d) {
      onToast(
        p.mode === 'token'
          ? `已同步「${p.name_cn}」：新增 ${d.stored ?? 0} 条来信${d.complete === false ? '，其余部分下次继续' : ''}。`
          : `已同步「${p.name_cn}」：提交 ${d.requested ?? 0} 份报表，载入 ${d.rows_loaded ?? 0} 条搜索词${(d.pending ?? 0) > 0 ? '，部分报表仍在生成' : ''}。`
      );
    } else if (res.status === 409 && d?.error === 'reauthorize') {
      onToast(`「${p.name_cn}」授权已失效，请断开后重新连接。`);
    } else if (res.status === 502) {
      onToast(`「${p.name_cn}」暂时无法访问，已同步的数据不受影响，请稍后再试。`);
    } else {
      onToast(failureToastMessage(res.kind, '本次未能同步。'));
    }
    void load();
  };
  const handleUpload = async () => {
    if (!file) return;
    if (file.size > MAX_UPLOAD_BYTES) {
      setUploadResult({ error: 'too_large' });
      return;
    }
    setUploading(true);
    const text = await file.text();
    const res = await postUpload(datasetCode, file.name, text);
    setUploading(false);
    if (!res.live || res.kind === 'unauthorized' || res.kind === 'forbidden') {
      setUploadResult(null);
      onToast(failureToastMessage(res.kind, '文件未上传。'));
      return;
    }
    setUploadResult(res.status === 413 ? { error: 'too_large' } : res.data ?? { error: 'unknown' });
    if (res.status === 201) {
      onToast(`已导入 ${res.data?.accepted_rows ?? 0} 行，相关分析会在下次刷新时纳入。`);
      setFile(null);
      if (fileInputRef.current) fileInputRef.current.value = '';
      void load();
    }
  };

  const handleWithdraw = async (u: UploadRecord) => {
    const res = await postWithdrawUpload(u.upload_id);
    onToast(
      res.status === 200
        ? `已撤回「${u.filename}」，删除 ${res.data?.removed_rows ?? 0} 行数据。`
        : res.live && res.kind !== 'unauthorized' && res.kind !== 'forbidden'
          ? '这次上传无法撤回。'
          : failureToastMessage(res.kind, '本次未能撤回。')
    );
    void load();
  };

  if (failure || !platforms) {
    return (
      <div className="stack-md">
        <h1 className="page-title">数据源与设置</h1>
        {failure ? (
          <FailureState kind={failure} what="连接状态" onRetry={() => void load()} />
        ) : (
          <StateView kind="loading" skeletonRows={6} loadingLabel="正在读取连接状态…" />
        )}
      </div>
    );
  }

  const publicReviewTotal =
    domainCounts?.review ?? platforms.reduce((acc, p) => acc + (p.public_reviews || 0), 0);
  const ownReviewCount = domainCounts?.own_review ?? null;
  const compReviewCount = domainCounts?.comp_review ?? null;
  const socialCount = domainCounts?.social ?? 0;
  const orderCount = domainCounts?.order ?? 0;
  const returnCount = domainCounts?.return ?? 0;
  const buyerMsgCount = domainCounts?.buyer_message ?? 0;
  const sellerFeedbackCount = domainCounts?.seller_feedback ?? 0;
  const ticketCount = domainCounts?.service_ticket ?? 0;
  const ownedCommerceTotal =
    domainCounts !== null
      ? orderCount + returnCount
      : platforms
          .filter((p) => p.platform === 'shopify' || p.platform === 'amazon')
          .reduce((acc, p) => acc + (p.owned_records || 0), 0);
  const supportTotal =
    domainCounts !== null
      ? buyerMsgCount + ticketCount + sellerFeedbackCount
      : platforms
          .filter((p) => p.platform === 'zendesk' || p.platform === 'edesk' || p.platform === 'amazon_messages')
          .reduce((acc, p) => acc + (p.owned_records || 0), 0);
  const adsRows = platforms
    .filter((p) => p.platform === 'amazon_ads')
    .reduce((acc, p) => acc + (p.structured_rows || 0), 0);

  const reviewPillarParts: string[] = [];
  if (ownReviewCount !== null && compReviewCount !== null) {
    reviewPillarParts.push(`本品评论 ${ownReviewCount} 条`);
    if (compReviewCount > 0) reviewPillarParts.push(`竞品评论 ${compReviewCount} 条`);
  } else if (publicReviewTotal > 0) {
    reviewPillarParts.push(`评论 ${publicReviewTotal} 条`);
  }
  if (socialCount > 0) reviewPillarParts.push(`社区讨论 ${socialCount} 条`);

  const supportPillarParts: string[] = [];
  if (ticketCount > 0) supportPillarParts.push(`工单 ${ticketCount}`);
  if (buyerMsgCount > 0) supportPillarParts.push(`买家消息 ${buyerMsgCount}`);
  if (sellerFeedbackCount > 0) supportPillarParts.push(`卖家反馈 ${sellerFeedbackCount}`);

  const coveragePillars = [
    {
      title: '公开评论与多语口碑',
      ready: publicReviewTotal > 0 || socialCount > 0,
      countText: reviewPillarParts.length > 0 ? `已入库 ${reviewPillarParts.join(' · ')}` : '待采集入库',
      unlocks: '总览重点发现 · 1+10 竞品对比 · 估算 NPS',
    },
    {
      title: '订单与退货原因',
      ready: ownedCommerceTotal > 0,
      countText:
        ownedCommerceTotal > 0
          ? `已入库 ${ownedCommerceTotal} 条${domainCounts !== null ? `（退货 ${returnCount} · 订单备注 ${orderCount}）` : ''}`
          : '未接入（支持 CSV 上传）',
      unlocks: '真实退货率计入健康分 · 退货与差评交叉归因',
    },
    {
      title: '客服工单与反馈通道',
      ready: supportTotal > 0,
      countText:
        supportTotal > 0
          ? `已入库 ${supportTotal} 条${supportPillarParts.length > 0 ? `（${supportPillarParts.join(' · ')}）` : ''}`
          : '未接入',
      unlocks: '安全隐患提前预警 · 售后高频排查沉淀',
    },
    {
      title: '广告搜索词',
      ready: adsRows > 0,
      countText: adsRows > 0 ? `已入库 ${adsRows} 条` : '未接入',
      unlocks: '搜索意图与评论痛点对照 · 高花费低转化诊断',
    },
  ];

  // Priority ordering: 已连接（过期置顶）→ 已接入公开源 → 审批过渡期 → 未连接/已断开 → 即将开放
  const platformPriority = (p: PlatformConnection): number => {
    const c = p.connection;
    if (c?.status === 'connected') {
      const age = hoursSince(c.last_refreshed_at ?? null);
      const isStale = age === null || age > STALE_AFTER_HOURS;
      return isStale ? 0 : 1;
    }
    if (p.mode === 'public' && p.public_reviews > 0) return 1;
    if (p.mode === 'approval' || c?.status === 'pending_review') return 2;
    if (p.mode === 'planned' || p.mode === 'public') return 4;
    return 3;
  };
  const sortedPlatforms = [...platforms].sort((a, b) => platformPriority(a) - platformPriority(b));

  const staleConnectedPlatforms = platforms.filter((p) => {
    const c = p.connection;
    if (c?.status !== 'connected') return false;
    const age = hoursSince(c.last_refreshed_at ?? null);
    return age === null || age > STALE_AFTER_HOURS;
  });

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">数据源与设置</h1>
          <p className="page-subtitle">
            管理店铺只读授权、邮件中继与过渡期 CSV 上传，所有文本入库前自动脱敏；同步后全工作台数据实时刷新。
          </p>
        </div>
        {staleConnectedPlatforms.length > 0 && (
          <button
            type="button"
            className="btn btn-primary btn-sm"
            data-testid="connectors-sync-all-stale-btn"
            disabled={syncingAllStale}
            onClick={() => void refreshSource()}
          >
            {syncingAllStale
              ? '正在同步最新数据…'
              : `立即同步滞后数据源（${staleConnectedPlatforms.length} 个 · 不扣费）`}
          </button>
        )}
      </div>

      <DataLineageBar lineage={dataLineage} />

      {focusMeta && (
        <div
          className="card-subtle row-between finding-card-spotlight"
          role="status"
          data-testid="connectors-focus-callout"
          style={{ padding: '10px 14px', gap: 10, flexWrap: 'wrap' }}
        >
          <div>
            <strong style={{ fontSize: 'var(--text-sm)', color: 'var(--chart-blue-6)' }}>{focusMeta.title}</strong>
            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', marginTop: 2 }}>
              {focusMeta.hint}
            </div>
          </div>
          {focusKey === 'logistics' && (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => {
                setDatasetCode('D27');
                setUploadResult(null);
                uploadRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
              }}
            >
              前往上传生产批次表 CSV →
            </button>
          )}
        </div>
      )}

      {/* Data Coverage & Capability Unlock Panel */}
      <section ref={coverageRef} className="card stack-sm" aria-label="数据覆盖与能力解锁面板">
        <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
          <div>
            <h2 className="section-title">数据覆盖与能力解锁概览</h2>
            <p style={{ margin: '2px 0 0', fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
              已点亮 {coveragePillars.filter((x) => x.ready).length} / 4 类核心声源 · 补齐未接入通道后相关分析维度自动解锁
            </p>
          </div>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => uploadRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
          >
            上传过渡期 CSV →
          </button>
        </div>
        <div className="grid-4">
          {coveragePillars.map((c, idx) => (
            <div
              key={c.title}
              className={`card-subtle ${focusMeta?.pillarIdx === idx ? 'finding-card-spotlight' : ''}`}
              style={{
                padding: 12,
                borderColor: c.ready ? 'var(--status-success-border)' : 'var(--border-hairline)',
              }}
            >
              <div className="row-between" style={{ marginBottom: 4 }}>
                <strong style={{ fontSize: 'var(--text-sm)' }}>{c.title}</strong>
                <span className={`badge ${c.ready ? 'badge-success' : 'badge-neutral'}`}>
                  {c.ready ? '已解锁' : '未接入'}
                </span>
              </div>
              <div style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: 'var(--chart-blue-6)', marginBottom: 4 }}>
                {c.countText}
              </div>
              <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{c.unlocks}</div>
            </div>
          ))}
        </div>
      </section>

      <section className="stack-sm" aria-label="平台数据源">
        <div className="section-heading">
          <h2 className="section-title">平台数据源（{sortedPlatforms.length} 个 · 按连接与待处理优先级排序）</h2>
        </div>
        <div className="grid-3" data-testid="connectors-platform-grid">
          {sortedPlatforms.map((p) => {
            const c = p.connection;
            const connected = c?.status === 'connected';
            const expired = c?.status === 'expired';
            const age = connected ? hoursSince(c?.last_refreshed_at ?? null) : null;
            const stale = connected && (age === null || age > STALE_AFTER_HOURS);
            const hasOwnedSource = p.mode !== 'public';
            const pendingRelay = p.mode === 'relay' && c?.status === 'pending_review';
            const isPublicActive = p.mode === 'public' && p.public_reviews > 0;
            const canSyncTokenOrAds = connected && (p.mode === 'token' || p.platform === 'amazon_ads');
            const canSyncOauth = connected && p.mode === 'oauth' && !stale;
            const isComingSoon = p.mode === 'planned' || (p.mode === 'public' && !isPublicActive);
            const displayStateBadge = isPublicActive ? '已接入' : isComingSoon ? '即将开放' : p.state_cn;
            const structuredLabel = p.structured_label_cn ?? null;
            return (
              <div
                key={p.platform}
                data-platform={p.platform}
                className="card stack-sm"
                style={{
                  padding: 16,
                  background: isComingSoon ? 'var(--bg-surface)' : 'var(--bg-canvas)',
                  borderStyle: isComingSoon ? 'dashed' : 'solid',
                }}
              >
                <div className="row-between">
                  <strong style={{ fontSize: 'var(--text-sm)' }}>{p.name_cn}</strong>
                  <span className={`badge ${badgeFor(displayStateBadge)}`}>{displayStateBadge}</span>
                </div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>{p.category}</div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>{p.note_cn}</div>
                <div className="row-between" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  <span>
                    {!hasOwnedSource
                      ? isPublicActive
                        ? `已同步站外社区讨论 ${p.public_reviews} 条`
                        : '站外公开源 · 规划接入中'
                      : structuredLabel && (connected || (p.structured_rows ?? 0) > 0)
                        ? `${structuredLabel} ${p.structured_rows ?? 0} 条`
                        : p.mode === 'approval' && p.owned_records > 0
                          ? `已同步本店退货/反馈 ${p.owned_records} 条（已上传 CSV ${uploads.length} 份）`
                          : connected || p.owned_records > 0
                            ? `本店数据 ${p.owned_records} 条`
                            : '未接入 · 暂无本店数据'}
                    {hasOwnedSource && p.public_reviews > 0 ? ` · 本品公开评论 ${p.public_reviews} 条` : ''}
                  </span>
                  {c && !pendingRelay && (
                    <span>{connected ? `同步：${fmtTime(c.last_refreshed_at)}` : `断开：${fmtTime(c.disconnected_at)}`}</span>
                  )}
                </div>
                {stale && (
                  <StateView
                    kind="stale"
                    variant="inline"
                    title={`数据更新于 ${formatAge(age)}`}
                    message={`超过 ${STALE_AFTER_HOURS} 小时未同步，同步后全站滞后提示将一并清零。`}
                    actionLabel={syncingAllStale ? '同步中…' : '立即同步（不扣费）'}
                    onAction={() => void refreshSource(p)}
                  />
                )}
                {expired && (
                  <StateView
                    kind="unauthorized"
                    variant="inline"
                    title="店铺授权已过期"
                    message="重新授权后恢复同步，已同步的数据仍保留。"
                    onAction={() =>
                      onToast(
                        p.mode === 'token'
                          ? `请先断开「${p.name_cn}」，再用新的 API 令牌连接。`
                          : `「${p.name_cn}」正式授权需要平台应用审核通过，开放后可在这里重新授权。`
                      )
                    }
                  />
                )}
                {c?.inbound_address && (connected || pendingRelay) && (
                  <div className="card-subtle stack-sm" style={{ fontSize: 'var(--text-xs)' }}>
                    <span style={{ color: 'var(--ink-muted)' }}>
                      {pendingRelay ? '在卖家中心添加这个转发邮箱，收到第一封买家消息后自动连接：' : '转发邮箱：'}
                    </span>
                    <span className="mono" style={{ wordBreak: 'break-all' }}>{c.inbound_address}</span>
                    <div>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        aria-label={`复制转发邮箱：${p.name_cn}`}
                        onClick={() => void copyText(c.inbound_address ?? '')}
                      >
                        复制地址
                      </button>
                    </div>
                  </div>
                )}
                {c && !(c.inbound_address && (connected || pendingRelay)) && (
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    账号：{c.account_masked}
                    {!connected && c.disconnect_policy === 'purge_all' ? ' · 数据已删除' : ''}
                    {!connected && c.disconnect_policy === 'retain_redacted' ? ' · 脱敏数据已保留' : ''}
                  </div>
                )}
                <div className="row" style={{ marginTop: 4, gap: 6, flexWrap: 'wrap' }}>
                  {canSyncTokenOrAds && (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={syncing === p.platform}
                      onClick={() => void handleSync(p)}
                      aria-label={`立即同步：${p.name_cn}`}
                    >
                      {syncing === p.platform ? '同步中…' : '立即同步'}
                    </button>
                  )}
                  {canSyncOauth && (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={syncingAllStale}
                      onClick={() => void refreshSource(p)}
                      aria-label={`立即同步：${p.name_cn}`}
                    >
                      {syncingAllStale ? '同步中…' : '立即同步'}
                    </button>
                  )}
                  {(p.mode === 'relay' || p.mode === 'token') && !connected && !pendingRelay && !expired && (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      aria-haspopup="dialog"
                      onClick={() => {
                        setRegion('na');
                        setSetupTarget(p);
                      }}
                    >
                      {p.mode === 'relay' ? '生成转发邮箱' : '填写 API 令牌'}
                    </button>
                  )}
                  {(connected || pendingRelay || (expired && p.mode === 'token')) && (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => {
                        setDeleteData(false);
                        setDisconnectTarget(p);
                      }}
                      aria-haspopup="dialog"
                      aria-label={`断开连接：${p.name_cn}`}
                    >
                      断开连接
                    </button>
                  )}
                  {p.mode === 'oauth' && !connected && !expired && (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => onToast(`「${p.name_cn}」正式授权需要平台应用审核通过，开放后可在这里一键连接。`)}
                    >
                      连接
                    </button>
                  )}
                  {p.mode === 'approval' && (
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      onClick={() => uploadRef.current?.scrollIntoView({ behavior: 'smooth' })}
                    >
                      上传后台导出的 CSV
                    </button>
                  )}
                  {isComingSoon && (
                    <button type="button" className="btn btn-secondary btn-sm" disabled>
                      即将开放
                    </button>
                  )}
                  {p.unlocks_cn.length > 0 && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      style={{ color: 'var(--brand-primary)' }}
                      aria-expanded={expanded === p.platform}
                      aria-label={`${p.name_cn}：能补齐哪些结论`}
                      onClick={() => setExpanded(expanded === p.platform ? null : p.platform)}
                    >
                      能补齐哪些结论
                    </button>
                  )}
                </div>
                {expanded === p.platform && (
                  <ul style={{ margin: 0, paddingLeft: 18, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    {p.unlocks_cn.map((u) => (
                      <li key={u}>{u}</li>
                    ))}
                  </ul>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* Dedicated Extensible Monitoring Capabilities section: dynamically lights up connected scenarios */}
      {(() => {
        const logi = extendedScenarios?.logistics;
        const qa = extendedScenarios?.qa;
        const ai = extendedScenarios?.ai_visibility;
        const connectedExtCount = [logi?.connected, qa?.connected, ai?.connected].filter(Boolean).length;
        const extItems = [
          {
            key: 'logistics' as const,
            name: '物流与包装破损',
            connected: Boolean(logi?.connected),
            isCalibrated: Boolean(logi?.is_calibrated),
            empiricalLabel: '真实履约',
            headline: logi?.connected ? logi.headline : null,
            liveDetail: logi?.connected ? logi.detail : null,
            prereq: '前置条件：补齐生产批次表与 Amazon 退货报告，接入仓储履约时效后可追踪承运商破损',
            required: '支持直接上传：生产批次表 · Amazon 退货报告',
            sampleHint: '接入后按站点与承运商自动计算破损、漏发与批次相对风险 RR（未接入时不显示 0）。',
            onOpen: () => {
              setDatasetCode('D27');
              setUploadResult(null);
              uploadRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            },
            cta: logi?.connected ? '上传或替换生产批次表 CSV' : '去上传生产批次表 CSV',
          },
          {
            key: 'qa' as const,
            name: '站内问答与售前顾虑',
            connected: Boolean(qa?.connected),
            isCalibrated: Boolean(qa?.is_calibrated),
            empiricalLabel: '真实工单',
            headline: qa?.connected ? qa.headline : null,
            liveDetail: qa?.connected ? qa.detail : null,
            prereq: '前置条件：公开商品问答采集通道开通或客服工单含售前咨询标签',
            required: '所需数据源：Amazon / 站点商品页买家问答（Q&A）或售前工单',
            sampleHint: '接入后自动汇总高频未解售前顾虑，辅助详情页 FAQ 与客服话术前置。',
            onOpen: () => setSamplePreviewKey('qa'),
            cta: '查看示例效果',
          },
          {
            key: 'ai_visibility' as const,
            name: 'AI 搜索口碑可见度',
            connected: Boolean(ai?.connected),
            isCalibrated: Boolean(ai?.is_calibrated),
            empiricalLabel: '真实跑测',
            headline: ai?.connected ? ai.headline : null,
            liveDetail: ai?.connected ? ai.detail : null,
            prereq: '前置条件：配置主流 AI 问答平台监测账号并启动周期实测',
            required: '所需数据源：主流 AI 问答平台品类推荐监测结果',
            sampleHint: '接入后自动跟踪品牌在 AI 搜索问答中的品类推荐位次与提及情感。',
            onOpen: () => setSamplePreviewKey('ai_visibility'),
            cta: '查看示例效果',
          },
        ];

        return (
          <section
            ref={extensibleRef}
            className={`card stack-md ${focusMeta ? 'finding-card-spotlight' : ''}`}
            aria-label={connectedExtCount > 0 ? '扩展监测能力' : '扩展监测能力（未接入）'}
            data-testid="connectors-extensible-section"
          >
            <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
              <div>
                <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                  <h2 className="section-title">
                    {connectedExtCount > 0
                      ? `扩展监测能力（已接入 ${connectedExtCount} / 3 项）`
                      : '扩展监测能力（未接入）'}
                  </h2>
                  <span className={`badge ${connectedExtCount > 0 ? 'badge-success' : 'badge-neutral'}`}>
                    {connectedExtCount > 0 ? '已自动解锁总览与单品扩展视图' : '与已接入真实数据严格隔离'}
                  </span>
                </div>
                <p className="page-subtitle">
                  {connectedExtCount > 0
                    ? '以下 3 项扩展能力依据工作区真实入库状态动态点亮；未接入项不参与统计且不显示 0，可独立预览示例效果。'
                    : '以下 3 项场景尚未接入真实数据源，当前不参与总览、商品与报告统计；补齐前置数据源后自动解锁。'}
                </p>
              </div>
            </div>

            <div className="grid-3">
              {extItems.map((item) => (
                <div
                  key={item.key}
                  className={`card-subtle stack-xs ${focusKey === item.key ? 'finding-card-spotlight' : ''}`}
                  data-testid={`connector-ext-${item.key}`}
                  data-connected={item.connected ? 'true' : 'false'}
                  style={{ padding: 14 }}
                >
                  <div className="row-between" style={{ gap: 6, flexWrap: 'wrap' }}>
                    <strong style={{ fontSize: 'var(--text-sm)' }}>{item.name}</strong>
                    <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
                      {item.connected ? (
                        <>
                          <span className="badge badge-success">已接入</span>
                          <span className={`badge ${item.isCalibrated ? 'badge-warning' : 'badge-info'}`}>
                            {item.isCalibrated ? '预览数据' : item.empiricalLabel}
                          </span>
                        </>
                      ) : (
                        <span className="badge badge-neutral">未接入</span>
                      )}
                    </div>
                  </div>
                  {item.connected && item.headline ? (
                    <>
                      <div style={{ fontSize: 'var(--text-md)', fontWeight: 700, color: 'var(--chart-blue-1)' }}>
                        {item.headline}
                      </div>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', flex: 1 }}>
                        {item.liveDetail}
                      </div>
                      {item.key === 'logistics' && (
                        <div style={{ paddingTop: 4 }}>
                          <button type="button" className="btn btn-ghost btn-sm" onClick={item.onOpen}>
                            {item.cta} →
                          </button>
                        </div>
                      )}
                    </>
                  ) : (
                    <>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>{item.prereq}</div>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>{item.required}</div>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', flex: 1 }}>
                        {item.sampleHint}
                      </div>
                      <div className="row" style={{ paddingTop: 4, gap: 6, flexWrap: 'wrap' }}>
                        <button type="button" className="btn btn-ghost btn-sm" onClick={item.onOpen}>
                          {item.cta} →
                        </button>
                        {item.key === 'logistics' && (
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            onClick={() => setSamplePreviewKey('logistics')}
                          >
                            查看示例效果
                          </button>
                        )}
                      </div>
                    </>
                  )}
                </div>
              ))}
            </div>
          </section>
        );
      })()}

      <section className="card stack-md" ref={uploadRef} aria-label="上传数据文件">
        <div>
          <h2 className="section-title">上传数据文件</h2>
          <p className="page-subtitle">
            Amazon 接口审批完成前，可上传后台导出的订单、退货与反馈报告；也可上传生产批次、问卷推荐分、能力标签与成本表。单个文件不超过 2 MB。所有订单号入库前自动执行单向哈希脱敏，订单流水独立入库用于退货率核算，不会混入客户原话统计。
          </p>
        </div>
        <div className="grid-2">
          <div className="stack-sm">
            <label htmlFor="dataset-select" style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>
              文件类型
            </label>
            <select
              id="dataset-select"
              value={datasetCode}
              onChange={(e) => {
                setDatasetCode(e.target.value);
                setUploadResult(null);
              }}
              style={{ padding: 8, borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-control)' }}
            >
              <optgroup label="Amazon 过渡期报告">
                {datasets
                  .filter((d) => d.group === 'amazon')
                  .map((d) => (
                    <option key={d.dataset_code} value={d.dataset_code}>
                      {d.name_cn}
                    </option>
                  ))}
              </optgroup>
              <optgroup label="卖家经营表">
                {datasets
                  .filter((d) => d.group === 'seller')
                  .map((d) => (
                    <option key={d.dataset_code} value={d.dataset_code}>
                      {d.name_cn}
                    </option>
                  ))}
              </optgroup>
            </select>
            {selectedDataset && (
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                必需列：<span className="mono">{selectedDataset.required_columns.join(', ')}</span>
              </div>
            )}
            <label htmlFor="upload-file" style={{ fontSize: 'var(--text-sm)', fontWeight: 600, marginTop: 6 }}>
              选择 CSV 文件
            </label>
            <input
              id="upload-file"
              ref={fileInputRef}
              type="file"
              accept=".csv,text/csv"
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setUploadResult(null);
              }}
            />
            <div>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={!file || uploading}
                onClick={() => void handleUpload()}
              >
                {uploading ? '上传中…' : '上传并脱敏导入'}
              </button>
            </div>
          </div>
          <div className="stack-sm" aria-live="polite">
            {uploading && (
              <StateView
                kind="computing"
                variant="inline"
                title={`正在脱敏导入「${file?.name ?? ''}」`}
                message="先剔除隐私列，再逐行校验；完成后显示导入与未导入行数。"
                progress={{ done: 0, total: 1, unit: ' 个文件' }}
              />
            )}
            {uploadResult?.error === 'too_large' && (
              <div className="card-subtle" role="alert">文件超过 2 MB，请拆分后再上传。</div>
            )}
            {uploadResult?.error === 'missing_columns' && (
              <div className="card-subtle" role="alert">
                缺少必需列：<span className="mono">{uploadResult.missing_columns?.join(', ')}</span>。请检查表头后重试。
              </div>
            )}
            {uploadResult?.error && !['too_large', 'missing_columns'].includes(uploadResult.error) && (
              <div className="card-subtle" role="alert">文件无法导入，请检查格式后重试。</div>
            )}
            {uploadResult?.upload_id && (
              <div className="card-subtle stack-sm">
                <strong>
                  导入 {uploadResult.accepted_rows} 行 · 未导入 {uploadResult.rejected_rows} 行
                </strong>
                {(uploadResult.stripped_columns?.length ?? 0) > 0 && (
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--status-success)' }}>
                    已自动剔除隐私列：<span className="mono">{uploadResult.stripped_columns?.join(', ')}</span>
                  </div>
                )}
                {(uploadResult.row_errors?.length ?? 0) > 0 && (
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>行号</th>
                          <th>列</th>
                          <th>原因</th>
                        </tr>
                      </thead>
                      <tbody>
                        {uploadResult.row_errors?.slice(0, 10).map((e) => (
                          <tr key={`${e.row}-${e.column}-${e.code}`}>
                            <td className="mono">{e.row}</td>
                            <td className="mono">{e.column}</td>
                            <td>{e.message_cn}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        <div className="stack-sm">
          <strong style={{ fontSize: 'var(--text-sm)' }}>上传记录</strong>
          {hiddenCalibratedUploadsCount > 0 && (
            <div
              className="card-subtle"
              data-testid="hidden-calibrated-uploads-note"
              style={{ padding: '8px 12px', fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}
            >
              当前仅展示用户手动上传的真实文件；历史初始化演示基线表（{hiddenCalibratedUploadsCount} 份）已自动隔离，不参与当前真实统计。
            </div>
          )}
          {uploadsFailure ? (
            <FailureState kind={uploadsFailure} what="上传记录" onRetry={() => void load()} variant="inline" />
          ) : uploads.length === 0 ? (
            <StateView
              kind="empty"
              variant="inline"
              title="还没有上传过文件"
              message="在上方选择文件类型并上传后台导出的订单、退货或反馈 CSV 后，这里会显示导入记录，并可随时撤回。"
            />
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>文件</th>
                    <th>类型</th>
                    <th>导入 / 未导入</th>
                    <th>时间</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {uploads.map((u) => (
                    <tr key={u.upload_id}>
                      <td>{u.filename}</td>
                      <td>{u.name_cn}</td>
                      <td className="mono">
                        {u.accepted_rows} / {u.rejected_rows}
                      </td>
                      <td className="mono">{fmtTime(u.created_at)}</td>
                      <td>
                        {u.status === 'withdrawn' ? (
                          <span className="badge badge-neutral">已撤回</span>
                        ) : (
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            aria-label={`撤回并删除：${u.filename}`}
                            onClick={() => void handleWithdraw(u)}
                          >
                            撤回并删除
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      {setupTarget && (
        <Dialog onClose={closeSetup} labelledBy="setup-title">
          <div className="drawer-header">
            <div>
              <h2 className="section-title" id="setup-title">
                连接「{setupTarget.name_cn}」
              </h2>
              <p className="page-subtitle">
                {setupTarget.mode === 'relay'
                  ? '为店铺生成专属转发邮箱。买家消息先脱敏再进入工作台，不保存买家邮箱与订单号。'
                  : '填写只读 API 令牌。令牌加密保存，之后不再显示。'}
              </p>
            </div>
            <button type="button" className="btn btn-ghost btn-sm" onClick={closeSetup} aria-label="关闭连接设置（Esc）">
              关闭
            </button>
          </div>
          <div className="drawer-body stack-sm">
            {setupTarget.mode === 'relay' && !relayAddress && (
              <fieldset className="stack-sm" style={{ border: 0, padding: 0, margin: 0 }}>
                <legend style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>店铺所在站点</legend>
                {RELAY_REGIONS.map((r) => (
                  <label key={r.value} className="card-subtle row" style={{ gap: 8, cursor: 'pointer' }}>
                    <input type="radio" name="relay-region" checked={region === r.value} onChange={() => setRegion(r.value)} />
                    <span>
                      <strong>{r.label}</strong>
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>{r.hint}</div>
                    </span>
                  </label>
                ))}
              </fieldset>
            )}
            {setupTarget.mode === 'relay' && relayAddress && (
              <div className="stack-sm" aria-live="polite">
                <div className="card-subtle stack-sm">
                  <strong style={{ fontSize: 'var(--text-sm)' }}>专属转发邮箱</strong>
                  <span className="mono" style={{ wordBreak: 'break-all' }}>{relayAddress}</span>
                  <div>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => void copyText(relayAddress)}>
                      复制地址
                    </button>
                  </div>
                </div>
                <ol style={{ margin: 0, paddingLeft: 18, fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                  <li>登录对应站点的卖家中心，打开「设置 → 通知首选项 → 消息」，点击「编辑」。</li>
                  <li>勾选「买家消息」，把上面的地址添加为接收邮箱，保存。</li>
                  <li>收到第一封买家消息后，状态自动变为「已连接」。</li>
                </ol>
              </div>
            )}
            {setupTarget.mode === 'token' && !webhookUrl && (
              <div className="stack-sm">
                <label htmlFor="token-input" style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>
                  API 令牌
                </label>
                <input
                  id="token-input"
                  type="password"
                  autoComplete="off"
                  value={apiToken}
                  onChange={(e) => setApiToken(e.target.value)}
                  style={{ padding: 8, borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-control)' }}
                />
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  在 eDesk 后台的 API 令牌页面生成。工作台只读取来信，不发送、不修改任何内容。
                </div>
              </div>
            )}
            {setupTarget.mode === 'token' && webhookUrl && (
              <div className="stack-sm" aria-live="polite">
                <div className="card-subtle">已连接，可点击「立即同步」拉取历史来信。</div>
                <div className="card-subtle stack-sm">
                  <strong style={{ fontSize: 'var(--text-sm)' }}>可选：实时推送地址</strong>
                  <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    在 eDesk 消息规则中添加这个推送地址，新来信几分钟内进入。地址只显示这一次。
                  </span>
                  <span className="mono" style={{ wordBreak: 'break-all' }}>{webhookUrl}</span>
                  <div>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={() => void copyText(webhookUrl)}>
                      复制地址
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>
          <div className="drawer-footer">
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>操作会记录在审计日志中</span>
            {(setupTarget.mode === 'relay' ? !relayAddress : !webhookUrl) ? (
              <button
                type="button"
                className="btn btn-primary"
                disabled={setupBusy || (setupTarget.mode === 'token' && apiToken.trim().length < 16)}
                onClick={() => void handleSetup()}
              >
                {setupBusy ? '处理中…' : setupTarget.mode === 'relay' ? '生成转发邮箱' : '验证并连接'}
              </button>
            ) : (
              <button type="button" className="btn btn-primary" onClick={closeSetup}>
                完成
              </button>
            )}
          </div>
        </Dialog>
      )}
      {disconnectTarget && (
        <Dialog onClose={() => setDisconnectTarget(null)} labelledBy="disconnect-title">
            <div className="drawer-header">
              <div>
                <h2 className="section-title" id="disconnect-title">
                  断开「{disconnectTarget.name_cn}」
                </h2>
                <p className="page-subtitle">断开后停止同步并作废授权。请选择如何处理已同步的数据：</p>
              </div>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setDisconnectTarget(null)} aria-label="关闭断开设置（Esc）">
                关闭
              </button>
            </div>
            <div className="drawer-body stack-sm">
              <label className="card-subtle row" style={{ gap: 8, cursor: 'pointer' }}>
                <input type="radio" name="disconnect-mode" checked={!deleteData} onChange={() => setDeleteData(false)} />
                <span>
                  <strong>保留已脱敏数据</strong>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>历史分析与报告保持不变。</div>
                </span>
              </label>
              <label className="card-subtle row" style={{ gap: 8, cursor: 'pointer' }}>
                <input type="radio" name="disconnect-mode" checked={deleteData} onChange={() => setDeleteData(true)} />
                <span>
                  <strong>删除来自它的全部数据（{disconnectTarget.owned_records} 条）</strong>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--status-danger)' }}>删除后不可恢复，相关指标会重新计算。</div>
                </span>
              </label>
            </div>
            <div className="drawer-footer">
              <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>操作会记录在审计日志中</span>
              <button
                type="button"
                className={`btn ${deleteData ? 'btn-danger-outline' : 'btn-primary'}`}
                disabled={disconnecting}
                onClick={() => void handleDisconnect()}
              >
                {disconnecting ? '处理中…' : deleteData ? '断开并删除数据' : '断开并保留数据'}
              </button>
            </div>
        </Dialog>
      )}
      <SamplePreviewModal
        previewKey={samplePreviewKey}
        onClose={() => setSamplePreviewKey(null)}
        onGoConnect={() => uploadRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
      />
    </div>
  );
};
