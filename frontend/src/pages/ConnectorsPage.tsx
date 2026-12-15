import React, { useState } from 'react';
import { ConnectorItem, CONNECTORS_LIST, SELLER_DATA_TEMPLATES } from '../data/mockData';

interface Props {
  onToast: (msg: string) => void;
}

export const ConnectorsPage: React.FC<Props> = ({ onToast }) => {
  const [connectors, setConnectors] = useState<ConnectorItem[]>(CONNECTORS_LIST);
  const [previewConn, setPreviewConn] = useState<ConnectorItem | null>(CONNECTORS_LIST[0]);
  const [sellerUploads, setSellerUploads] = useState(SELLER_DATA_TEMPLATES);
  const [amazonCsvUploaded, setAmazonCsvUploaded] = useState(false);

  const handleToggleConnect = (id: string) => {
    setConnectors((prev) =>
      prev.map((c) => {
        if (c.id !== id) return c;
        const nextStatus = c.status === '未连接' ? '已连接' : c.status;
        return {
          ...c,
          status: nextStatus,
          lastSync: nextStatus === '已连接' ? '刚刚' : c.lastSync,
        };
      })
    );
    onToast('数据源连接状态已更新。');
  };

  const handleUploadSellerTable = (code: string) => {
    setSellerUploads((prev) =>
      prev.map((t) => (t.code === code ? { ...t, status: '已上传 (刚刚 · 自动脱敏)' } : t))
    );
    onToast(`已完成卖家表 ${code} 脱敏导入，相关报告将在下次刷新自动联动。`);
  };

  return (
    <div className="stack-lg">
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">连接与设置（7 大平台 · 过渡期上传 · 授权升级缺口预览）</h1>
          <p className="page-subtitle">
            支持多平台公开评论与卖家脱敏业务表联动；所有导入文件在本地清洗阶段自动剔除买家姓名、电话与邮箱。
          </p>
        </div>
      </div>

      {/* 7 Platforms Grid */}
      <section className="stack-sm">
        <div className="section-heading">
          <h2 className="section-title">平台数据源连接（7 个渠道）</h2>
          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
            点击「升级权限预览」查看解锁的具体结论缺口
          </span>
        </div>

        <div className="grid-3">
          {connectors.map((c) => (
            <div key={c.id} className="card stack-sm" style={{ padding: 16 }}>
              <div className="row-between">
                <strong style={{ fontSize: 'var(--text-sm)' }}>{c.name}</strong>
                <span
                  className={`badge ${
                    c.status === '已连接'
                      ? 'badge-success'
                      : c.status === '审批过渡期'
                        ? 'badge-warning'
                        : 'badge-neutral'
                  }`}
                >
                  {c.status}
                </span>
              </div>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                {c.category} · {c.region}
              </div>
              <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                当前权限：{c.authLevel}
              </div>
              <div className="row-between" style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                <span>样本：{c.recordCount}</span>
                <span>同步：{c.lastSync}</span>
              </div>
              <div className="row" style={{ marginTop: 4, gap: 6 }}>
                {c.status === '未连接' ? (
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => handleToggleConnect(c.id)}
                  >
                    立即连接
                  </button>
                ) : (
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => onToast(`已触发「${c.name}」增量同步。`)}
                  >
                    立即同步
                  </button>
                )}
                {c.upgradePreview && (
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ color: 'var(--brand-primary)' }}
                    onClick={() => setPreviewConn(c)}
                  >
                    升级权限预览
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Authorization Upgrade Gap Preview */}
      {previewConn && previewConn.upgradePreview && (
        <section
          className="card"
          style={{
            background: 'var(--bg-subtle-blue)',
            borderColor: 'var(--chart-blue-4)',
          }}
        >
          <div className="row-between" style={{ marginBottom: 10 }}>
            <div>
              <span className="badge badge-info" style={{ marginBottom: 6 }}>授权升级结论缺口预览</span>
              <h2 className="section-title">
                {previewConn.name} → {previewConn.upgradePreview.targetLevel}
              </h2>
            </div>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => onToast(`已发起「${previewConn.name}」权限升级引导。`)}
            >
              申请升级此权限
            </button>
          </div>
          <p style={{ margin: '0 0 10px', fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
            当前权限下仍存在以下分析盲区，升级授权后将立即补齐这些结论缺口：
          </p>
          <ul style={{ margin: 0, paddingLeft: 20, fontSize: 'var(--text-sm)', color: 'var(--ink-primary)' }}>
            {previewConn.upgradePreview.unlockedGaps.map((gap) => (
              <li key={gap} style={{ marginBottom: 6 }}>
                {gap}
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Amazon Approval-Period CSV + Seller D27/D14/D23/D24 Uploads */}
      <div className="grid-2">
        <section className="card stack-md">
          <div>
            <span className="badge badge-warning" style={{ marginBottom: 6 }}>Amazon 审批过渡期方案</span>
            <h2 className="section-title">手动 CSV 过渡期上传通道</h2>
            <p className="page-subtitle">
              在 Amazon 官方卖家接口审批完成前，可直接上传后台导出的订单/退货汇总 CSV，保持批次定位与退货交叉分析不中断。
            </p>
          </div>

          <div
            className="card-subtle"
            style={{
              borderStyle: 'dashed',
              borderColor: amazonCsvUploaded ? 'var(--status-success)' : 'var(--border-strong)',
              textAlign: 'center',
              padding: 24,
            }}
          >
            <div style={{ fontWeight: 600, marginBottom: 6 }}>
              {amazonCsvUploaded
                ? '已导入：amazon_returns_2026_04_anonymized.csv（1,218 行 · 隐私字段已剔除）'
                : '拖拽或点击选择 Amazon 过渡期 CSV 文件'}
            </div>
            <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginBottom: 12 }}>
              仅读取 SKU、日期、退货原因代码与站点；自动丢弃买家姓名/地址/邮箱列
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => {
                setAmazonCsvUploaded(true);
                onToast('Amazon 审批过渡期 CSV 已完成脱敏导入！');
              }}
            >
              {amazonCsvUploaded ? '重新上传 CSV' : '模拟上传过渡期 CSV'}
            </button>
          </div>
        </section>

        <section className="card stack-md">
          <div>
            <span className="badge badge-info" style={{ marginBottom: 6 }}>卖家经营表联动</span>
            <h2 className="section-title">D27 / D14 / D23 / D24 脱敏表上传</h2>
            <p className="page-subtitle">
              补充退货、销量批次、物流破损与客服工单表，让客户声音结论与真实经营损益对齐。
            </p>
          </div>

          <div className="stack-sm">
            {sellerUploads.map((item) => (
              <div key={item.code} className="card-subtle row-between" style={{ padding: '10px 12px' }}>
                <div style={{ flex: 1 }}>
                  <div className="row" style={{ gap: 6 }}>
                    <span className="badge badge-neutral mono">{item.code}</span>
                    <strong style={{ fontSize: 'var(--text-sm)' }}>{item.name}</strong>
                  </div>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                    {item.desc}
                  </div>
                </div>
                <div className="row" style={{ gap: 8, flexShrink: 0 }}>
                  <span style={{ fontSize: 11, color: item.status.includes('已上传') ? 'var(--status-success)' : 'var(--status-warning)' }}>
                    {item.status}
                  </span>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => handleUploadSellerTable(item.code)}
                  >
                    上传
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
};
