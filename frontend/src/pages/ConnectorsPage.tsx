import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  getConnections,
  getUploads,
  PlatformConnection,
  postDisconnect,
  postUpload,
  postWithdrawUpload,
  UploadDataset,
  UploadRecord,
  UploadResult,
} from '../api/client';

interface Props {
  onToast: (msg: string) => void;
}

const MAX_UPLOAD_BYTES = 2 * 1024 * 1024;

const fmtTime = (v: string | null) => (v ? v.replace('T', ' ').replace('Z', '').slice(0, 16) : '—');

const badgeFor = (state: string) =>
  state === '已连接'
    ? 'badge-success'
    : state === '审批过渡期'
      ? 'badge-warning'
      : state === '已断开' || state === '授权已过期'
        ? 'badge-danger'
        : 'badge-neutral';

export const ConnectorsPage: React.FC<Props> = ({ onToast }) => {
  const [platforms, setPlatforms] = useState<PlatformConnection[] | null>(null);
  const [offline, setOffline] = useState(false);
  const [datasets, setDatasets] = useState<UploadDataset[]>([]);
  const [uploads, setUploads] = useState<UploadRecord[]>([]);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [disconnectTarget, setDisconnectTarget] = useState<PlatformConnection | null>(null);
  const [deleteData, setDeleteData] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [datasetCode, setDatasetCode] = useState('D10');
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState<UploadResult | null>(null);
  const uploadRef = useRef<HTMLElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const load = useCallback(async () => {
    setOffline(false);
    const [c, u] = await Promise.all([getConnections(), getUploads()]);
    if (!c.live || !c.data) {
      setOffline(true);
      return;
    }
    setPlatforms(c.data.platforms);
    if (u.live && u.data) {
      setDatasets(u.data.datasets);
      setUploads(u.data.uploads);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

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
      onToast('只有工作区管理员可以断开数据源。');
    } else if (res.status === 409) {
      onToast('这个数据源已经断开。');
    } else {
      onToast('服务暂不可用，本次未能断开，请稍后重试。');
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
    if (!res.live) {
      setUploadResult(null);
      onToast('服务暂不可用，文件未上传，请稍后重试。');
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
        : res.live
          ? '这次上传无法撤回。'
          : '服务暂不可用，请稍后重试。'
    );
    void load();
  };

  if (offline) {
    return (
      <div className="card stack-sm" role="status">
        <div style={{ fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>服务暂不可用，连接状态稍后再试。</div>
        <div>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => void load()}>
            重新加载
          </button>
        </div>
      </div>
    );
  }
  if (!platforms) {
    return (
      <div className="card" role="status">
        正在读取连接状态…
      </div>
    );
  }

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">连接与设置</h1>
          <p className="page-subtitle">
            查看每个数据源的真实连接状态与数据量。断开时可选择保留已脱敏数据，或删除来自该数据源的全部数据。上传文件会先剔除买家姓名、电话、邮箱与地址列。
          </p>
        </div>
      </div>

      <section className="stack-sm" aria-label="平台数据源">
        <div className="section-heading">
          <h2 className="section-title">平台数据源（{platforms.length} 个）</h2>
        </div>
        <div className="grid-3">
          {platforms.map((p) => {
            const c = p.connection;
            const connected = c?.status === 'connected';
            return (
              <div key={p.platform} className="card stack-sm" style={{ padding: 16 }}>
                <div className="row-between">
                  <strong style={{ fontSize: 'var(--text-sm)' }}>{p.name_cn}</strong>
                  <span className={`badge ${badgeFor(p.state_cn)}`}>{p.state_cn}</span>
                </div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>{p.category}</div>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>{p.note_cn}</div>
                <div className="row-between" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                  <span>
                    本店数据 {p.owned_records} 条{p.public_reviews > 0 ? ` · 公开评论 ${p.public_reviews} 条` : ''}
                  </span>
                  {c && <span>{connected ? `同步：${fmtTime(c.last_refreshed_at)}` : `断开：${fmtTime(c.disconnected_at)}`}</span>}
                </div>
                {c && (
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    账号：{c.account_masked}
                    {!connected && c.disconnect_policy === 'purge_all' ? ' · 数据已删除' : ''}
                    {!connected && c.disconnect_policy === 'retain_redacted' ? ' · 脱敏数据已保留' : ''}
                  </div>
                )}
                <div className="row" style={{ marginTop: 4, gap: 6, flexWrap: 'wrap' }}>
                  {connected && (
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => {
                        setDeleteData(false);
                        setDisconnectTarget(p);
                      }}
                    >
                      断开连接
                    </button>
                  )}
                  {p.mode === 'oauth' && !connected && (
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
                  {(p.mode === 'planned' || p.mode === 'public') && (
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

      <section className="card stack-md" ref={uploadRef} aria-label="上传数据文件">
        <div>
          <h2 className="section-title">上传数据文件</h2>
          <p className="page-subtitle">
            Amazon 接口审批完成前，可上传后台导出的订单、退货与反馈报告；也可上传生产批次、问卷推荐分、能力标签与成本表。单个文件不超过 2 MB。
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
              style={{ padding: 8, borderRadius: 'var(--radius-sm)', border: '1px solid var(--border-strong)' }}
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
          {uploads.length === 0 ? (
            <div className="sample-note">还没有上传过文件。</div>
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
                          <button type="button" className="btn btn-ghost btn-sm" onClick={() => void handleWithdraw(u)}>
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

      {disconnectTarget && (
        <div
          className="modal-overlay"
          onClick={() => setDisconnectTarget(null)}
          role="dialog"
          aria-modal="true"
          aria-labelledby="disconnect-title"
        >
          <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-header">
              <div>
                <h3 className="section-title" id="disconnect-title">
                  断开「{disconnectTarget.name_cn}」
                </h3>
                <p className="page-subtitle">断开后停止同步并作废授权。请选择如何处理已同步的数据：</p>
              </div>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setDisconnectTarget(null)}>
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
          </div>
        </div>
      )}
    </div>
  );
};
