import React, { useState } from 'react';
import { Dialog } from './Dialog';
import { SageBadge, SageButton, SageSwitch } from './ui';

export interface ExpertAuthLevels {
  l1Summary: boolean;
  l2QuotesMetrics: boolean;
  l3ProductMatrix: boolean;
  l4AutoEffectSync: boolean;
}

/** Single unified 8-expert pool shared across the entire workbench (zero overlapping roles). */
export const UNIFIED_EXPERT_OPTIONS = [
  '产品安全与客诉响应专家',
  '品控与产品改良专家',
  '产品研发与体验改良专家',
  '商品卖点与内容策划专家',
  '品牌增长与详情页专家',
  '供应链与物流履约专家',
  '客服体验与退货减损专家',
  '定价与转化优化专家',
] as const;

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
  supportedExperts: string;
  offImpact: string;
}[] = [
  {
    key: 'l1Summary',
    code: 'L1',
    title: '风险议题摘要与交接基础信息',
    desc: '点击「确认交给专家」时发送议题标题、商品标识、优先级与核实备注（不含隐私与销量）。',
    supportedExperts: '全部 8 类专家（安全客诉 / 品控改良 / 产品研发 / 卖点内容 / 品牌详情页 / 物流履约 / 客服减损 / 定价转化）',
    offImpact: '关闭后将禁止从总览、商品矩阵、查数或报告发起新的交接派单。',
  },
  {
    key: 'l2QuotesMetrics',
    code: 'L2',
    title: '脱敏原话与工单片段指标包',
    desc: '随任务包附带勾选的多语种脱敏原话、退货/工单片段、分子分母与 95% 置信区间。',
    supportedExperts: '全部 8 类专家（开启时随交接任务包附带所选脱敏原话与口径指标；关闭后仅发送基础摘要）',
    offImpact: '关闭后派单不附带原始多语种原话与退货工单片段，专家仅可见基础摘要。',
  },
  {
    key: 'l3ProductMatrix',
    code: 'L3',
    title: '1+10 竞品对比指标与商品健康档案',
    desc: '专家在 Sage App 优化卖点或制定迭代方案时，只读调取同口径竞品对比差距与健康分。',
    supportedExperts: '商品卖点与内容策划专家 · 品牌增长与详情页专家 · 定价与转化优化专家 · 供应链与物流履约专家',
    offImpact: '关闭后专家无法只读 1+10 竞品矩阵，需人工补充竞品对照参考。',
  },
  {
    key: 'l4AutoEffectSync',
    code: 'L4',
    title: '21 天口碑效果回传与周期复检',
    desc: '专家在 Sage App 上线方案后自动回传节点，在「效果回看」追踪 +7/+21/+30 天口碑变化。',
    supportedExperts: '全部 8 类已交接专家的闭环效果回看与反弹复检',
    offImpact: '关闭后「效果回看」无法自动接收上线节点与 21 天口碑追踪，需手动登记进度。',
  },
];

export const ConnectExpertModal: React.FC<Props> = ({
  open,
  levels,
  onChange,
  onRevokeAll,
  onClose,
}) => {
  const [confirmingRevoke, setConfirmingRevoke] = useState(false);

  if (!open) return null;

  const toggle = (key: keyof ExpertAuthLevels) => {
    setConfirmingRevoke(false);
    onChange({ ...levels, [key]: !levels[key] });
  };

  const enabledCount = Object.values(levels).filter(Boolean).length;
  const disabledItems = LEVEL_ITEMS.filter((item) => !levels[item.key]);

  return (
    <Dialog onClose={onClose} labelledBy="connect-expert-title">
      <div className="drawer-header" style={{ padding: '14px 20px' }}>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div className="row" style={{ gap: 8, marginBottom: 2, flexWrap: 'wrap' }}>
            <h2 id="connect-expert-title" className="section-title" style={{ fontSize: 'var(--text-lg)' }}>
              Sage App 专家数据授权管理（4 项授权）
            </h2>
            <SageBadge variant={enabledCount === 4 ? 'verified' : enabledCount > 0 ? 'neutral' : 'amber'}>
              已开启 {enabledCount}/4 项授权
            </SageBadge>
          </div>
          <p className="page-subtitle" style={{ marginTop: 2 }}>
            开关调整实时同步至服务端生效；方案起草与对外执行均在 Sage App 完成，本工作台仅负责计算、核验与回看。
          </p>
        </div>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          style={{ flexShrink: 0, width: 32, height: 32, padding: 0, borderRadius: 'var(--radius-sm)' }}
          onClick={onClose}
          aria-label="关闭专家授权管理（Esc）"
        >
          ×
        </button>
      </div>

      <div className="drawer-body stack-sm" style={{ padding: '12px 20px' }}>
        {disabledItems.length > 0 && (
          <div
            className="card-subtle stack-xs"
            role="status"
            data-testid="expert-auth-impact-summary"
            style={{
              padding: '10px 14px',
              border: '1px solid var(--signal-stale-border)',
              background: 'var(--signal-stale-bg)',
            }}
          >
            <strong style={{ fontSize: 'var(--text-xs)', color: 'var(--status-warning)' }}>
              当前已关闭 {disabledItems.length} 项授权，对应闭环影响：
            </strong>
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
              {disabledItems.map((it) => (
                <li key={it.key}>
                  <strong>{it.code}（{it.title}）</strong>：{it.offImpact}
                </li>
              ))}
            </ul>
          </div>
        )}

        {LEVEL_ITEMS.map((item) => {
          const enabled = levels[item.key];
          return (
            <div
              key={item.key}
              className="card-subtle"
              style={{
                padding: '10px 12px',
                borderColor: enabled ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                background: enabled ? 'var(--bg-subtle-blue)' : 'var(--bg-surface)',
              }}
            >
              <div className="row-between" style={{ alignItems: 'flex-start', gap: 10 }}>
                <div style={{ flex: 1 }}>
                  <div className="row" style={{ gap: 6, marginBottom: 3, flexWrap: 'wrap' }}>
                    <SageBadge variant={enabled ? 'verified' : 'neutral'}>{item.code}</SageBadge>
                    <strong style={{ fontSize: 'var(--text-sm)' }}>{item.title}</strong>
                  </div>
                  <p style={{ margin: '0 0 3px', fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>
                    {item.desc}
                  </p>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    <strong>覆盖专家：</strong>
                    {item.supportedExperts}
                  </div>
                  <div
                    style={{
                      marginTop: 3,
                      fontSize: 'var(--text-xs)',
                      color: enabled ? 'var(--ink-muted)' : 'var(--status-warning)',
                      fontWeight: enabled ? 400 : 600,
                    }}
                  >
                    关闭影响：{item.offImpact}
                  </div>
                </div>
                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8, flexShrink: 0 }}>
                  <SageSwitch
                    checked={enabled}
                    onChange={() => toggle(item.key)}
                    ariaLabel={`${item.code} ${item.title}`}
                  />
                  <span style={{ fontSize: 'var(--text-xs)', fontWeight: 600, color: enabled ? 'var(--brand-primary)' : 'var(--ink-muted)' }}>
                    {enabled ? '已开启' : '未开启'}
                  </span>
                </div>
              </div>
            </div>
          );
        })}

        {confirmingRevoke && (
          <div
            className="card-subtle row-between"
            role="alert"
            data-testid="revoke-all-confirm-bar"
            style={{
              padding: '10px 14px',
              gap: 8,
              flexWrap: 'wrap',
              border: '1px solid var(--signal-risk-border)',
              background: 'var(--signal-risk-bg)',
            }}
          >
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--status-danger)', fontWeight: 600 }}>
              确认撤销全部 4 项授权？撤销后将暂停新派单与自动回传，但不会删除任何历史交接与回看记录。
            </span>
            <div className="row" style={{ gap: 6 }}>
              <button
                type="button"
                className="btn btn-danger-outline btn-sm"
                onClick={() => {
                  setConfirmingRevoke(false);
                  onRevokeAll();
                }}
              >
                确认撤销全部授权
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setConfirmingRevoke(false)}
              >
                取消
              </button>
            </div>
          </div>
        )}
      </div>

      <div
        data-testid="expert-physical-forbidden-bar"
        style={{
          padding: '8px 20px',
          background: 'var(--bg-surface)',
          borderTop: '1px solid var(--border-hairline)',
          fontSize: 'var(--text-xs)',
          color: 'var(--ink-secondary)',
        }}
      >
        <strong>物理禁区（永久不可授权）：</strong>
        含买家个人信息的未脱敏原文、跨工作区数据、批量原文导出
      </div>

      <div className="drawer-footer" style={{ padding: '12px 20px' }}>
        <button
          type="button"
          className="btn btn-danger-outline btn-sm"
          disabled={enabledCount === 0}
          onClick={() => setConfirmingRevoke(true)}
        >
          一键撤销全部授权
        </button>
        <div className="row" style={{ gap: 10 }}>
          <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
            所有开关实时生效，无需额外保存
          </span>
          <SageButton variant="primary" size="sm" onClick={onClose}>
            完成设置
          </SageButton>
        </div>
      </div>
    </Dialog>
  );
};
