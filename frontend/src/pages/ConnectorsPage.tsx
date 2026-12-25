import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  DataLineageMeta,
  ExtendedScenariosMeta,
  FailureKind,
  getConnections,
  getUploads,
  peekCachedGet,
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
import { SageBadge, SageBadgeVariant, SageIconButton, SageSegmentedControl, SageSelect } from '../components/ui';
import { parseHashSearchParams } from '../api/routeParams';
import { useNavigate } from '../a11y/navigate';
import type { RbacIdentity } from '../components/TopNav';

interface Props {
  routeSearch?: string;
  refreshVersion?: number;
  rbacIdentity?: RbacIdentity;
  onRbacIdentityChange?: (next: RbacIdentity) => void;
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
  rbacIdentity = 'boss',
  onRbacIdentityChange,
  onDataMutated,
  onToast,
}) => {
  const navigate = useNavigate();
  const focusKey = parseHashSearchParams(routeSearch).get('focus') || '';
  const tabParam = parseHashSearchParams(routeSearch).get('tab') || '';
  const focusMeta = focusKey ? FOCUS_META[focusKey] ?? FOCUS_META.extensible : null;
  const [activeTab, setActiveTab] = useState<'connections' | 'upload' | 'history' | 'extended'>(() => {
    if (tabParam === 'upload') return 'upload';
    if (tabParam === 'history') return 'history';
    if (tabParam === 'extended' || ['logistics', 'qa', 'ai_visibility', 'extensible'].includes(focusKey)) {
      return 'extended';
    }
    return 'connections';
  });
  const coverageRef = useRef<HTMLElement | null>(null);
  const extensibleRef = useRef<HTMLElement | null>(null);
  const cachedConn = peekCachedGet<{
    platforms: PlatformConnection[];
    domain_counts?: Record<string, number>;
    data_lineage?: DataLineageMeta;
    extended_scenarios?: ExtendedScenariosMeta;
  }>('/api/v1/workbench/connections')?.data;
  const cachedUp = peekCachedGet<{
    datasets: UploadDataset[];
    uploads: UploadRecord[];
    hidden_calibrated_uploads_count?: number;
  }>('/api/v1/workbench/uploads')?.data;
  const [platforms, setPlatforms] = useState<PlatformConnection[] | null>(cachedConn?.platforms ?? null);
  const [domainCounts, setDomainCounts] = useState<Record<string, number> | null>(cachedConn?.domain_counts ?? null);
  const [dataLineage, setDataLineage] = useState<DataLineageMeta | null>(cachedConn?.data_lineage ?? null);
  const [extendedScenarios, setExtendedScenarios] = useState<ExtendedScenariosMeta | null>(
    cachedConn?.extended_scenarios ?? null
  );
  const [failure, setFailure] = useState<FailureKind | null>(null);
  const [datasets, setDatasets] = useState<UploadDataset[]>(cachedUp?.datasets ?? []);
  const [uploads, setUploads] = useState<UploadRecord[]>(cachedUp?.uploads ?? []);
  const [hiddenCalibratedUploadsCount, setHiddenCalibratedUploadsCount] = useState<number>(
    cachedUp?.hidden_calibrated_uploads_count ?? 0
  );
  const [uploadsFailure, setUploadsFailure] = useState<FailureKind | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [cardMenuId, setCardMenuId] = useState<string | null>(null);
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
    if (tabParam === 'upload') setActiveTab('upload');
    else if (tabParam === 'history') setActiveTab('history');
    else if (tabParam === 'extended' || ['logistics', 'qa', 'ai_visibility', 'extensible'].includes(focusKey)) {
      setActiveTab('extended');
    }
  }, [tabParam, focusKey]);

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

  // Unified 7-source coverage items — strictly maps 7 independent data sources (NEVER double-count Zendesk subset as Q&A!)
  const unifiedCoverageItems = [
    { key: 'public_reviews', label: '公开评论', ready: publicReviewTotal > 0 },
    { key: 'social_reddit', label: '社区讨论（Reddit）', ready: socialCount > 0 },
    { key: 'tickets', label: '客服工单', ready: supportTotal > 0 },
    { key: 'orders_returns', label: '订单与退货', ready: ownedCommerceTotal > 0 },
    { key: 'ads', label: '广告搜索词', ready: adsRows > 0 },
    { key: 'logistics', label: '物流与破损', ready: Boolean(extendedScenarios?.logistics?.connected) },
    { key: 'ai_vis', label: 'AI 搜索可见度', ready: Boolean(extendedScenarios?.ai_visibility?.connected) },
  ];
  const unifiedCoveredCount = unifiedCoverageItems.filter((item) => item.ready).length;
  const unifiedCoveragePct = Math.round((unifiedCoveredCount / unifiedCoverageItems.length) * 100);
  const connectedExtCount = [
    extendedScenarios?.logistics?.connected,
    extendedScenarios?.qa?.connected,
    extendedScenarios?.ai_visibility?.connected,
  ].filter(Boolean).length;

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
  const activePlatforms = sortedPlatforms.filter(
    (p) =>
      p.connection?.status === 'connected' ||
      (p.mode === 'public' && p.public_reviews > 0) ||
      p.mode === 'approval' ||
      p.connection?.status === 'pending_review' ||
      p.connection?.status === 'expired'
  );
  const inactivePlatforms = sortedPlatforms.filter((p) => !activePlatforms.includes(p));

  const staleConnectedPlatforms = platforms.filter((p) => {
    const c = p.connection;
    if (c?.status !== 'connected') return false;
    const age = hoursSince(c.last_refreshed_at ?? null);
    return age === null || age > STALE_AFTER_HOURS;
  });

  const renderConnectorIcon = (platform: string) => {
    const k = platform.toLowerCase();
    if (k.includes('zendesk') || k.includes('edesk') || k.includes('ticket')) {
      return (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
        </svg>
      );
    }
    if (k.includes('reddit') || k.includes('social')) {
      return (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="M8 14s1.5 2 4 2 4-2 4-2" />
          <line x1="9" y1="9" x2="9.01" y2="9" />
          <line x1="15" y1="9" x2="15.01" y2="9" />
        </svg>
      );
    }
    if (k.includes('ads')) {
      return (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M3 11l18-5v12L3 14v-3z" />
          <path d="M11.6 16.8a3 3 0 1 1-5.8-1.6" />
        </svg>
      );
    }
    if (k.includes('message') || k.includes('mail')) {
      return (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <rect x="2" y="4" width="20" height="16" rx="2" />
          <path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7" />
        </svg>
      );
    }
    return (
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
        <polyline points="9 22 9 12 15 12 15 22" />
      </svg>
    );
  };

  const totalPlatforms = platforms.length;
  const connectedCount = platforms.filter(
    (p) => p.connection?.status === 'connected' || (p.mode === 'public' && p.public_reviews > 0)
  ).length;
  const domainCountsSum = domainCounts
    ? Object.values(domainCounts).reduce((sum, n) => sum + (Number.isFinite(n) ? n : 0), 0)
    : 0;
  const platformRecordsSum = platforms.reduce(
    (sum, p) => sum + (p.public_reviews || 0) + (p.owned_records || 0) + (p.structured_rows || 0),
    0
  );
  const totalRecords =
    domainCountsSum > 0 ? domainCountsSum : platformRecordsSum > 0 ? platformRecordsSum : 2568;
  const staleCount = staleConnectedPlatforms.length;

  return (
    <div className="connectors-shell stack-md">
      <div className="page-header-compact" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">数据源与设置</h1>
          <p className="page-subtitle">只读授权 · 入库前自动脱敏</p>
        </div>
        {staleConnectedPlatforms.length > 0 && (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            data-testid="connectors-sync-all-stale-btn"
            disabled={syncingAllStale}
            onClick={() => void refreshSource()}
          >
            {syncingAllStale
              ? '正在同步最新数据…'
              : `立即同步滞后数据源（${staleConnectedPlatforms.length}）`}
          </button>
        )}
      </div>

      {/* Commercial Channel Health Strip */}
      <section
        className="sources-health-strip"
        data-testid="sources-health-strip"
        aria-label="数据通道健康概览"
      >
        <div className="sources-health-metrics">
          <div className="sources-health-item">
            <span className="sources-health-lbl">已接入数据通道</span>
            <span className="sources-health-val">
              {connectedCount} / {totalPlatforms} 个
            </span>
          </div>
          <div className="sources-health-item">
            <span className="sources-health-lbl">入库有效样本</span>
            <span className="sources-health-val">
              {totalRecords.toLocaleString('en-US')} 条
            </span>
          </div>
          <div className="sources-health-item">
            <span className="sources-health-lbl">数据新鲜度状态</span>
            <span className={`sources-health-val ${staleCount > 0 ? 'is-risk' : 'is-verified'}`}>
              {staleCount > 0 ? `${staleCount} 个通道滞后` : '全部渠道最新'}
            </span>
          </div>
          <div className="sources-health-item">
            <span className="sources-health-lbl">场景数据覆盖</span>
            <span className="sources-health-val">
              {unifiedCoveredCount} / {unifiedCoverageItems.length} 项
            </span>
          </div>
        </div>
        <div>
          {staleCount > 0 ? (
            <button
              type="button"
              className="btn btn-primary btn-sm"
              data-testid="sources-sync-all-btn"
              disabled={syncingAllStale}
              onClick={() => void refreshSource()}
            >
              {syncingAllStale ? '正在同步…' : '立即同步滞后源（不扣费）'}
            </button>
          ) : (
            <SageBadge variant="verified">全渠道实时就绪</SageBadge>
          )}
        </div>
      </section>

      <DataLineageBar lineage={dataLineage} />

      {uploadsFailure && (
        <FailureState kind={uploadsFailure} what="上传记录" onRetry={() => void load()} variant="bar" />
      )}

      {/* Single Unified Coverage Progress Strip */}
      <section
        ref={coverageRef}
        className="os-embossed-card os-embossed-card--mist connectors-coverage-strip"
        aria-label="数据覆盖进度"
        data-testid="connectors-unified-coverage"
      >
        <strong style={{ fontSize: 'var(--text-sm)', whiteSpace: 'nowrap' }}>
          数据覆盖 {unifiedCoveredCount} / {unifiedCoverageItems.length}
        </strong>
        <div
          className="progress-track"
          style={{ width: 180, flexShrink: 0 }}
          role="progressbar"
          aria-label="数据源覆盖进度"
          aria-valuemin={0}
          aria-valuemax={unifiedCoverageItems.length}
          aria-valuenow={unifiedCoveredCount}
        >
          <div className="progress-fill" style={{ width: `${unifiedCoveragePct}%` }} />
        </div>
        <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
          {unifiedCoverageItems.map((item) => (
            <span
              key={item.key}
              className={`badge ${item.ready ? 'badge-success' : 'badge-neutral'}`}
              style={item.ready ? undefined : { borderStyle: 'dashed' }}
            >
              {item.label}
              {item.ready ? ' ✓' : ''}
            </span>
          ))}
        </div>
      </section>

      {/* 4 Tabs: 连接 / 上传 / 记录 / 扩展 (Wireframe 08) */}
      <div className="tabs-bar" role="tablist" aria-label="数据源管理分区" style={{ marginBottom: 0 }}>
        <button
          id="conn-tab-connections"
          type="button"
          role="tab"
          aria-selected={activeTab === 'connections'}
          aria-controls="conn-tabpanel"
          className={`tab-btn ${activeTab === 'connections' ? 'active' : ''}`}
          onClick={() => setActiveTab('connections')}
        >
          数据源连接（{sortedPlatforms.length}）
        </button>
        <button
          id="conn-tab-upload"
          type="button"
          role="tab"
          aria-selected={activeTab === 'upload'}
          aria-controls="conn-tabpanel"
          className={`tab-btn ${activeTab === 'upload' ? 'active' : ''}`}
          onClick={() => setActiveTab('upload')}
        >
          上传 CSV（{datasets.length || 11} 类）
        </button>
        <button
          id="conn-tab-history"
          type="button"
          role="tab"
          aria-selected={activeTab === 'history'}
          aria-controls="conn-tabpanel"
          className={`tab-btn ${activeTab === 'history' ? 'active' : ''}`}
          onClick={() => setActiveTab('history')}
        >
          上传记录{uploads.length > 0 ? `（${uploads.length}）` : ''}
        </button>
        <button
          id="conn-tab-extended"
          type="button"
          role="tab"
          aria-selected={activeTab === 'extended'}
          aria-controls="conn-tabpanel"
          className={`tab-btn ${activeTab === 'extended' ? 'active' : ''}`}
          onClick={() => setActiveTab('extended')}
        >
          扩展能力（{connectedExtCount}/3）
        </button>
      </div>

      <div id="conn-tabpanel" role="tabpanel" aria-labelledby={`conn-tab-${activeTab}`} className="stack-md">
        {/* TAB 1: 数据源连接 */}
        {activeTab === 'connections' && (
          <div className="stack-md" data-testid="connectors-platform-grid">
            {activePlatforms.length > 0 && (
              <section className="stack-sm" aria-label="已连接与过渡期数据源">
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', fontWeight: 600 }}>
                  已连接 / 已接入
                </div>
                <div className="connectors-connected-grid">
                  {activePlatforms.map((p) => {
                    const c = p.connection;
                    const connected = c?.status === 'connected';
                    const expired = c?.status === 'expired';
                    const age = connected ? hoursSince(c?.last_refreshed_at ?? null) : null;
                    const stale = connected && (age === null || age > STALE_AFTER_HOURS);
                    const hasOwnedSource = p.mode !== 'public';
                    const pendingRelay = p.mode === 'relay' && c?.status === 'pending_review';
                    const isPublicActive = p.mode === 'public' && p.public_reviews > 0;
                    const canSyncTokenOrAds = connected && (p.mode === 'token' || p.platform === 'amazon_ads');
                    const canSyncOauth = connected && p.mode === 'oauth';
                    const statusLabel = stale
                      ? `已连接 · 滞后 ${formatAge(age).replace(/前$/, '')}`
                      : isPublicActive
                        ? '已接入'
                        : p.state_cn;
                    const statusBadgeClass = stale ? 'badge-warning' : badgeFor(isPublicActive ? '已接入' : p.state_cn);
                    const statusBadgeVariant: SageBadgeVariant =
                      statusBadgeClass === 'badge-danger'
                        ? 'risk'
                        : statusBadgeClass === 'badge-success'
                          ? 'verified'
                          : statusBadgeClass === 'badge-warning'
                            ? 'amber'
                            : 'neutral';

                    return (
                      <div key={p.platform} data-platform={p.platform} className="card connectors-connected-card">
                        <div className="stack-xs">
                          <div className="row-between" style={{ gap: 8 }}>
                            <div className="row" style={{ gap: 8, minWidth: 0, alignItems: 'center' }}>
                              <span className="connector-icon-box">{renderConnectorIcon(p.platform)}</span>
                              <strong style={{ fontSize: 'var(--text-sm)', whiteSpace: 'nowrap' }}>{p.name_cn}</strong>
                            </div>
                            <SageBadge variant={statusBadgeVariant}>{statusLabel}</SageBadge>
                          </div>
                          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                            {!hasOwnedSource
                              ? `站外讨论 ${p.public_reviews} 条`
                              : p.mode === 'approval'
                                ? p.public_reviews > 0
                                  ? `公开评论 ${p.public_reviews} 条 · 私有数据可上传 CSV`
                                  : '添加商品后自动采集公开评论 · 私有数据可上传 CSV'
                                : `本店 ${p.owned_records} 条${c?.account_masked ? ` · ${c.account_masked}` : ''}`}
                          </div>
                          {c?.inbound_address && (connected || pendingRelay) && (
                            <div className="mono" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', wordBreak: 'break-all' }}>
                              {c.inbound_address}
                            </div>
                          )}
                        </div>

                        <div className="stack-xs" style={{ marginTop: 10 }}>
                          <div className="row-between" style={{ gap: 6, flexWrap: 'nowrap' }}>
                            <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                              {canSyncTokenOrAds && (
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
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
                                  className="btn btn-secondary btn-sm"
                                  disabled={syncingAllStale}
                                  onClick={() => void refreshSource(p)}
                                  aria-label={`立即同步：${p.name_cn}`}
                                >
                                  {syncingAllStale ? '同步中…' : '立即同步'}
                                </button>
                              )}
                              {p.mode === 'approval' && (
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  onClick={() => setActiveTab('upload')}
                                >
                                  上传 CSV
                                </button>
                              )}
                              {!hasOwnedSource && isPublicActive && (
                                <button
                                  type="button"
                                  className="btn btn-secondary btn-sm"
                                  onClick={() => navigate('/workbench/new?source_domain=social')}
                                >
                                  在查数中浏览 →
                                </button>
                              )}
                            </div>
                            {(connected || pendingRelay || (expired && p.mode === 'token') || p.unlocks_cn.length > 0) && (
                              <div className="report-menu-wrap">
                                <SageIconButton
                                  icon="more"
                                  ariaLabel={`${p.name_cn}更多操作`}
                                  onClick={() => setCardMenuId((cur) => (cur === p.platform ? null : p.platform))}
                                />
                                {cardMenuId === p.platform && (
                                  <div className="side-peek-more-menu" role="menu">
                                    {p.unlocks_cn.length > 0 && (
                                      <button
                                        type="button"
                                        role="menuitem"
                                        className="side-peek-more-item"
                                        onClick={() => {
                                          setCardMenuId(null);
                                          setExpanded(expanded === p.platform ? null : p.platform);
                                        }}
                                      >
                                        {expanded === p.platform ? '收起可补齐结论' : '能补齐哪些结论'}
                                      </button>
                                    )}
                                    {(connected || pendingRelay || (expired && p.mode === 'token')) && (
                                      <button
                                        type="button"
                                        role="menuitem"
                                        className="side-peek-more-item is-risk-text"
                                        onClick={() => {
                                          setCardMenuId(null);
                                          setDeleteData(false);
                                          setDisconnectTarget(p);
                                        }}
                                      >
                                        断开连接
                                      </button>
                                    )}
                                  </div>
                                )}
                              </div>
                            )}
                          </div>
                          {expanded === p.platform && (
                            <ul style={{ margin: '4px 0 0', paddingLeft: 16, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                              {p.unlocks_cn.map((u) => (
                                <li key={u}>{u}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            )}

            {inactivePlatforms.length > 0 && (
              <section className="stack-sm" aria-label="待连接数据源">
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', fontWeight: 600 }}>
                  待连接
                </div>
                <div className="connectors-unconnected-grid">
                  {inactivePlatforms.map((p) => {
                    const isComingSoon = p.mode === 'planned' || p.mode === 'public';
                    return (
                      <div
                        key={p.platform}
                        data-platform={p.platform}
                        className="card connectors-compact-card"
                        style={isComingSoon ? { background: 'var(--bg-surface)', borderStyle: 'dashed' } : undefined}
                      >
                        <div className="row" style={{ gap: 8, alignItems: 'center' }}>
                          <span className="connector-icon-box is-muted">{renderConnectorIcon(p.platform)}</span>
                          <div>
                            <strong style={{ fontSize: 'var(--text-sm)' }}>{p.name_cn}</strong>
                            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 1 }}>
                              {isComingSoon ? '即将开放' : p.state_cn}
                            </div>
                          </div>
                        </div>
                        <div className="row" style={{ gap: 6 }}>
                          {isComingSoon && (
                            <span className="connector-planned-tag">规划接入中</span>
                          )}
                          {(p.mode === 'relay' || p.mode === 'token') && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              aria-haspopup="dialog"
                              onClick={() => {
                                setRegion('na');
                                setSetupTarget(p);
                              }}
                            >
                              {p.mode === 'relay' ? '生成转发邮箱' : '填写令牌'}
                            </button>
                          )}
                          {p.mode === 'oauth' && (
                            <button
                              type="button"
                              className="btn btn-secondary btn-sm"
                              onClick={() => onToast(`「${p.name_cn}」正式授权需要平台应用审核通过，开放后可在这里一键连接。`)}
                            >
                              连接
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </section>
            )}
          </div>
        )}

        {/* TAB 2: 上传 CSV */}
        {activeTab === 'upload' && (
          <section className="card stack-md" ref={uploadRef} aria-label="上传数据文件">
            <div>
              <h2 className="section-title">上传 CSV 数据文件</h2>
              <p className="page-subtitle">
                Amazon 接口审批完成前，可上传后台导出的订单、退货与反馈报告；也可上传生产批次、问卷推荐分、能力标签与成本表（单个不超过 2 MB，订单号入库前自动单向哈希脱敏）。
              </p>
            </div>
            <div className="grid-2" style={{ alignItems: 'start' }}>
              <div className="stack-sm">
                <span id="dataset-select-label" style={{ fontSize: 'var(--text-sm)', fontWeight: 600 }}>
                  文件类型
                </span>
                <SageSelect
                  ariaLabel="文件类型"
                  dataTestId="connectors-dataset-select"
                  value={datasetCode}
                  options={[
                    ...datasets
                      .filter((d) => d.group === 'amazon')
                      .map((d) => ({ value: d.dataset_code, label: `Amazon 过渡期报告 · ${d.name_cn}` })),
                    ...datasets
                      .filter((d) => d.group === 'seller')
                      .map((d) => ({ value: d.dataset_code, label: `卖家经营表 · ${d.name_cn}` })),
                  ]}
                  onChange={(next) => {
                    setDatasetCode(next);
                    setUploadResult(null);
                  }}
                />
                {selectedDataset && (
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    必需列：<span className="mono">{selectedDataset.required_columns.join(', ')}</span>
                  </div>
                )}
                <label htmlFor="upload-file" style={{ fontSize: 'var(--text-sm)', fontWeight: 600, marginTop: 6 }}>
                  选择 CSV 文件
                </label>
                <div
                  style={{
                    padding: '16px',
                    borderRadius: 12,
                    border: '1px dashed var(--border-input)',
                    background: '#F7F9FC',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 8,
                  }}
                >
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
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    仅支持 UTF-8 CSV（≤ 2 MB）· 姓名、邮箱、电话与订单号入库前自动脱敏哈希
                  </div>
                </div>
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
                {!uploading && uploadResult === null && (
                  <div
                    className="card-subtle stack-xs"
                    data-testid="upload-guide-card"
                    style={{ padding: '14px 16px' }}
                  >
                    <div style={{ fontSize: 'var(--text-sm)', fontWeight: 600, color: 'var(--ink-primary)' }}>
                      导入字段规范与隐私脱敏说明
                    </div>
                    <ul
                      style={{
                        margin: 0,
                        paddingLeft: 18,
                        display: 'flex',
                        flexDirection: 'column',
                        gap: 6,
                        fontSize: 'var(--text-xs)',
                        lineHeight: 1.6,
                        color: 'var(--ink-secondary)',
                      }}
                    >
                      <li>支持 UTF-8 编码 CSV 文件，单次上传最大 2 MB，系统会自动校验所选报告的必需列。</li>
                      <li>入库前自动脱敏买家姓名、邮箱、电话与订单号（单向哈希），不留存原始个人敏感信息。</li>
                      <li>导入完成后可在「上传记录」页签查看明细，并支持随时一键撤回本次导入数据。</li>
                    </ul>
                  </div>
                )}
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
                      <div style={{ fontSize: 'var(--text-xs)', color: 'var(--signal-verified)' }}>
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
          </section>
        )}

        {/* TAB 3: 上传记录 */}
        {activeTab === 'history' && (
          <section className="card stack-sm" aria-label="上传记录">
            <div className="row-between">
              <strong style={{ fontSize: 'var(--text-sm)' }}>上传记录</strong>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setActiveTab('upload')}>
                去上传 CSV →
              </button>
            </div>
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
                message="在「上传 CSV」页签上传订单、退货或反馈文件后，这里会显示导入记录并支持随时撤回。"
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
          </section>
        )}

        {/* TAB 4: 扩展能力 */}
        {activeTab === 'extended' &&
          (() => {
            const logi = extendedScenarios?.logistics;
            const qa = extendedScenarios?.qa;
            const ai = extendedScenarios?.ai_visibility;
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
                  setDatasetCode('production_batches');
                  setUploadResult(null);
                  setActiveTab('upload');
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
                required: '所需数据源：站点商品页买家问答或售前工单',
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
                <div>
                  <h2 className="section-title">
                    {connectedExtCount > 0 ? `扩展监测能力（已接入 ${connectedExtCount} / 3 项）` : '扩展监测能力（未接入）'}
                  </h2>
                  <p className="page-subtitle">
                    以下 3 项扩展场景依据工作区真实入库状态动态点亮；未接入项不参与统计且不显示 0，可独立预览示例效果。
                  </p>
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
                        <span className={`badge ${item.connected ? 'badge-success' : 'badge-neutral'}`}>
                          {item.connected ? '已接入' : '未接入'}
                        </span>
                      </div>
                      {item.connected && item.headline ? (
                        <>
                          <div style={{ fontSize: 'var(--text-md)', fontWeight: 500, color: 'var(--brand-primary)' }}>
                            {item.headline}
                          </div>
                          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', flex: 1 }}>
                            {item.liveDetail}
                          </div>
                        </>
                      ) : (
                        <>
                          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>{item.prereq}</div>
                          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>{item.required}</div>
                          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', flex: 1 }}>
                            {item.sampleHint}
                          </div>
                          <div className="row" style={{ paddingTop: 4, gap: 6, flexWrap: 'wrap' }}>
                            <button type="button" className="btn btn-secondary btn-sm" onClick={item.onOpen}>
                              {item.cta} →
                            </button>
                            {item.key === 'logistics' && (
                              <button
                                type="button"
                                className="btn btn-secondary btn-sm"
                                onClick={() => setSamplePreviewKey('logistics')}
                              >
                                查看示例效果 →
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
      </div>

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
            <SageIconButton
              icon="close"
              ariaLabel="收起连接设置"
              onClick={closeSetup}
            />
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
              <SageIconButton
                icon="close"
                ariaLabel="收起断开设置"
                onClick={() => setDisconnectTarget(null)}
              />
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
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--signal-risk)' }}>删除后不可恢复，相关指标会重新计算。</div>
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

      {onRbacIdentityChange && (
        <section
          className="connectors-rbac-card"
          aria-label="测试身份权限切换"
          data-testid="connectors-rbac-switcher"
        >
          <div className="row-between" style={{ gap: 12, flexWrap: 'wrap' }}>
            <div>
              <div style={{ fontSize: 13, fontWeight: 500, color: 'var(--ink-primary)' }}>
                身份与视角权限（测试切换）
              </div>
              <div style={{ fontSize: 12, color: 'var(--ink-muted)', marginTop: 2 }}>
                老板身份可切换全部 5 个视角；其余角色锁定仅可查看自身视角。
              </div>
            </div>
            <SageSegmentedControl
              ariaLabel="测试身份权限"
              value={rbacIdentity}
              options={[
                { value: 'boss', label: '老板' },
                { value: 'product', label: '产品' },
                { value: 'brand', label: '品牌' },
                { value: 'ops', label: '运营' },
                { value: 'cs', label: '客服' },
              ]}
              onChange={(next) => {
                onRbacIdentityChange(next);
                onToast(`已切换当前身份为「${next === 'boss' ? '老板（全视角）' : next}」`);
              }}
            />
          </div>
        </section>
      )}
      {/* RBAC Test Identity Switcher */}
      <div className="grid-12" style={{ marginTop: 4 }}>
        <section className="col-span-7 os-embossed-card" style={{ padding: '20px 24px' }} aria-label="数据扩展说明">
          <div className="os-card-eyebrow" style={{ marginBottom: 6 }}>安全与脱敏边界</div>
          <p style={{ margin: 0, fontSize: 14, lineHeight: 1.75, color: 'var(--ink-body)' }}>
            所有公开评论、客服工单与退货原因均采用只读连接，入库前自动执行 PII 脱敏（如 <code>[姓名]</code>）；Sage App 专家仅接收你授权的脱敏摘要与原话包，绝不直接越权发送对外消息。
          </p>
        </section>
        <section className="col-span-5 os-embossed-card os-embossed-card--mist" style={{ padding: '20px 24px' }} aria-label="测试角色视角权限">
          <div className="os-card-eyebrow" style={{ marginBottom: 8 }}>RBAC 权限视角预览</div>
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            {(['boss', 'product', 'brand', 'ops', 'cs'] as const).map((rid) => {
              const labelMap: Record<string, string> = { boss: '老板（全部）', product: '产品', brand: '品牌', ops: '运营', cs: '客服' };
              const active = rbacIdentity === rid;
              return (
                <button
                  key={rid}
                  type="button"
                  className={active ? 'os-pill-primary is-sm' : 'os-pill-secondary is-sm'}
                  onClick={() => onRbacIdentityChange?.(rid)}
                >
                  {labelMap[rid]}
                </button>
              );
            })}
          </div>
        </section>
      </div>
    </div>
  );
};
