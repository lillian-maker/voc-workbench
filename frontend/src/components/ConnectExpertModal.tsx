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
  supportedExperts: string;
  offImpact: string;
}[] = [
  {
    key: 'l1Summary',
    code: 'L1',
    title: '评价原话摘要与风险优先级',
    desc: '允许你点击「打包交给专家」时，发送议题标题、商品标识、优先级标签与原因核实备注。',
    scope: '仅摘要文本与基础指标，不含个人隐私与销量',
    supportedExperts: '支持全部 8 类专家（安全客诉 / 品控改良 / 产品研发 / 卖点内容 / 商品运营 / 物流履约 / 客服减损 / 品牌增长）',
    offImpact: '关闭后无法从总览、商品矩阵、查数或报告发起「打包交给专家」。',
  },
  {
    key: 'l2QuotesMetrics',
    code: 'L2',
    title: '脱敏原话与工单片段指标包',
    desc: '随任务包一并附带你在抽屉中勾选的多语种脱敏评论、退货/工单脱敏片段、分子分母与 95% 置信区间。',
    scope: '匿名化原话与统计口径，入库与出接口双重脱敏',
    supportedExperts: '产品安全与客诉响应专家 · 品控与产品改良专家 · 客服体验与退货减损专家',
    offImpact: '关闭后专家只能看到标题摘要，无法核对原始多语种差评与退货工单片段。',
  },
  {
    key: 'l3ProductMatrix',
    code: 'L3',
    title: '1+10 竞品对比指标与商品健康档案',
    desc: '专家在 Sage App 中优化详情页卖点或制定迭代方案时，可只读调取同口径竞品对比差距与健康分。',
    scope: '只读访问，专家无法修改本工作台数据',
    supportedExperts: '商品卖点与内容策划专家 · 品牌增长与详情页专家 · 商品运营与详情页专家',
    offImpact: '关闭后竞品短板反击任务将缺少 1+10 对照基准，专家需手动补充竞品参考。',
  },
  {
    key: 'l4AutoEffectSync',
    code: 'L4',
    title: '21 天口碑效果回传与周期复检',
    desc: '专家在 Sage App 确认方案并上线后，自动回传执行节点至本工作台并在「效果回看」追踪 +7/+21/+30 天口碑变化。',
    scope: '单向状态回传，本工作台不执行审批或对外发文',
    supportedExperts: '全部已交接专家的闭环效果回看与反弹复检',
    offImpact: '关闭后无法在「效果回看」自动追踪 21 天口碑变化与复发提醒，需手动登记进度。',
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
  const disabledItems = LEVEL_ITEMS.filter((item) => !levels[item.key]);

  return (
    <Dialog onClose={onClose} labelledBy="connect-expert-title">
      <div className="drawer-header">
        <div>
          <div className="row" style={{ gap: 8, marginBottom: 4, flexWrap: 'wrap' }}>
            <h2 id="connect-expert-title" className="section-title" style={{ fontSize: 'var(--text-lg)' }}>
              Sage App 专家数据授权管理（4 项授权）
            </h2>
            <span className={`badge ${enabledCount === 4 ? 'badge-success' : enabledCount > 0 ? 'badge-info' : 'badge-warning'}`}>
              已开启 {enabledCount}/4 项授权
            </span>
          </div>
          <p className="page-subtitle">
            本工作台专注客户声音计算、原话核验与效果回看；方案起草、详情页改写与审批执行均在 Sage App 完成。
          </p>
        </div>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onClose} aria-label="关闭授权设置（Esc）">
          关闭
        </button>
      </div>

      <div className="drawer-body stack-md">
        {disabledItems.length > 0 && (
          <div
            className="card-subtle stack-xs"
            role="status"
            data-testid="expert-auth-impact-summary"
            style={{
              padding: '10px 12px',
              borderLeft: '4px solid var(--status-warning)',
              background: 'var(--status-warning-bg)',
            }}
          >
            <strong style={{ fontSize: 'var(--text-xs)', color: 'var(--status-warning)' }}>
              当前有 {disabledItems.length} 项授权已关闭，将影响以下闭环能力：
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
                borderColor: enabled ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
                background: enabled ? 'var(--bg-subtle-blue)' : 'var(--bg-surface)',
              }}
            >
              <div className="row-between" style={{ alignItems: 'flex-start', gap: 12 }}>
                <div style={{ flex: 1 }}>
                  <div className="row" style={{ gap: 8, marginBottom: 4, flexWrap: 'wrap' }}>
                    <span className={`badge ${enabled ? 'badge-info' : 'badge-neutral'}`}>{item.code}</span>
                    <strong style={{ fontSize: 'var(--text-base)' }}>{item.title}</strong>
                  </div>
                  <p style={{ margin: '0 0 6px', fontSize: 'var(--text-sm)', color: 'var(--ink-secondary)' }}>
                    {item.desc}
                  </p>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', marginBottom: 3 }}>
                    <strong>支持专家：</strong>
                    {item.supportedExperts}
                  </div>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
                    数据边界：{item.scope}
                  </div>
                  {!enabled && (
                    <div
                      style={{
                        marginTop: 6,
                        fontSize: 'var(--text-xs)',
                        color: 'var(--status-warning)',
                        fontWeight: 600,
                      }}
                    >
                      关闭影响：{item.offImpact}
                    </div>
                  )}
                </div>
                <label className="check-label" style={{ fontSize: 'var(--text-xs)', fontWeight: 600, flexShrink: 0 }}>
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
            随时可调整，关闭或开启后立即对闭环生效
          </span>
          <button type="button" className="btn btn-primary" onClick={onClose}>
            完成设置
          </button>
        </div>
      </div>
    </Dialog>
  );
};
