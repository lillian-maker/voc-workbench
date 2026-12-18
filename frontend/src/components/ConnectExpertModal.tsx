import React from 'react';
import { Dialog } from './Dialog';

export interface ExpertAuthLevels {
  l1Summary: boolean;
  l2QuotesMetrics: boolean;
  l3ProductMatrix: boolean;
  l4AutoEffectSync: boolean;
}

interface Props {
  open: boolean;
  levels: ExpertAuthLevels;
  onChange: (next: ExpertAuthLevels) => void;
  onRevokeAll: () => void;
  onClose: () => void;
}

const LEVEL_ITEMS: {
  key: keyof ExpertAuthLevels;
  code: string;
  title: string;
  desc: string;
  scope: string;
}[] = [
  {
    key: 'l1Summary',
    code: 'L1',
    title: '同步发现摘要与风险优先级',
    desc: '允许你点击“打包交给 Sage App 的专家”时，发送问题标题、商品名称与优先级标签。',
    scope: '仅摘要文本，不含原始评论与销量',
  },
  {
    key: 'l2QuotesMetrics',
    code: 'L2',
    title: '同步脱敏原话与五元组指标包',
    desc: '随行动包一并附带多语种脱敏原话、分子/分母及 95% 置信区间，便于专家直接核验。',
    scope: '匿名化原话与统计比率，零个人隐私',
  },
  {
    key: 'l3ProductMatrix',
    code: 'L3',
    title: '允许专家按需读取 1+10 竞品对比与商品健康档案',
    desc: '专家在 Sage App 中制定详情页或产品改良方案时，可只读调取同品类对比结果。',
    scope: '只读访问，专家无法修改工作台数据',
  },
  {
    key: 'l4AutoEffectSync',
    code: 'L4',
    title: '自动接收专家执行回执并开启 21 天口碑效果回看',
    desc: '专家在 Sage App 完成上线或回应后，自动回传状态至本工作台右侧栏与效果回看页。',
    scope: '单向状态回传，工作台不执行审批或发文',
  },
];

export const ConnectExpertModal: React.FC<Props> = ({
  open,
  levels,
  onChange,
  onRevokeAll,
  onClose,
}) => {
  if (!open) return null;

  const toggle = (key: keyof ExpertAuthLevels) => {
    onChange({ ...levels, [key]: !levels[key] });
  };

  const enabledCount = Object.values(levels).filter(Boolean).length;

  return (
    <Dialog onClose={onClose} labelledBy="connect-expert-title">
        <div className="drawer-header">
          <div>
            <div className="row" style={{ gap: 8, marginBottom: 4, flexWrap: 'wrap' }}>
              <h2 id="connect-expert-title" className="section-title" style={{ fontSize: 'var(--text-lg)' }}>
                连接 Sage App 专家（4 级授权管理）
              </h2>
              <span className={`badge ${enabledCount > 0 ? 'badge-info' : 'badge-neutral'}`}>
                已开启 {enabledCount}/4 项授权
              </span>
            </div>
            <p className="page-subtitle">
              本工作台专注客户声音洞察与效果回看；所有文案起草、详情页修改与对外执行均在 Sage App 完成。
            </p>
          </div>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onClose} aria-label="关闭授权设置（Esc）">
            关闭
          </button>
        </div>

        <div className="drawer-body stack-md">
          {LEVEL_ITEMS.map((item) => {
            const enabled = levels[item.key];
            return (
              <div
                key={item.key}
                className="card-subtle"
                style={{
                  borderColor: enabled ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                  background: enabled ? 'var(--bg-subtle-blue)' : 'var(--bg-surface)',
                }}
              >
                <div className="row-between" style={{ alignItems: 'flex-start' }}>
                  <div style={{ flex: 1 }}>
                    <div className="row" style={{ gap: 8, marginBottom: 4 }}>
                      <span className={`badge ${enabled ? 'badge-info' : 'badge-neutral'}`}>{item.code}</span>
                      <strong style={{ fontSize: 'var(--text-base)' }}>{item.title}</strong>
                    </div>
                    <p style={{ margin: '0 0 6px', fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                      {item.desc}
                    </p>
                    <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                      数据边界：{item.scope}
                    </div>
                  </div>
                  <label className="check-label" style={{ fontSize: 'var(--text-xs)', fontWeight: 600 }}>
                    <input
                      type="checkbox"
                      checked={enabled}
                      onChange={() => toggle(item.key)}
                      aria-label={`${item.code} ${item.title}`}
                      style={{ accentColor: 'var(--chart-blue-1)' }}
                    />
                    <span aria-hidden="true">{enabled ? '已开启' : '未开启'}</span>
                  </label>
                </div>
              </div>
            );
          })}
        </div>

        <div className="drawer-footer">
          <button type="button" className="btn btn-danger-outline" onClick={onRevokeAll}>
            一键撤销全部授权
          </button>
          <div className="row">
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
              随时可调整，撤销后立即生效
            </span>
            <button type="button" className="btn btn-primary" onClick={onClose}>
              完成设置
            </button>
          </div>
        </div>
    </Dialog>
  );
};
