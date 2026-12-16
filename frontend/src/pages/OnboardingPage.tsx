import React, { useRef, useState } from 'react';
import { trackEvent } from '../api/events';
import { OVERVIEW_FINDINGS, RolePerspective, ROLES } from '../data/mockData';
import { StateView } from '../components/StateView';

interface Props {
  onNavigate: (path: string) => void;
  onToast: (msg: string) => void;
}

const INITIAL_GOALS = [
  { key: 'safety_rating', label: '优先守住安全底线与星级稳定（P0 风险预警）' },
  { key: 'returns_service', label: '降低无故障退货与客服高频重复咨询' },
  { key: 'competitor_selling_points', label: '放大对比头部竞品的真实续航与夜奶卖点' },
  { key: 'effect_review', label: '跟踪专家动作落地后的 21 天口碑改善效果' },
];

/** First batch: 1 own product + 3 competitors, with the review counts shown on the progress cards. */
const FIRST_BATCH_VOICES = 2840 + 3420 + 1980 + 890;
const FIRST_BATCH_COMPETITORS = 3;

const STORE_CARDS = [
  { id: 's-amz', name: 'Amazon US / DE / JP', desc: '公开评论即时拉取 + 审批过渡期 CSV 支持', connected: true },
  { id: 's-shop', name: 'Shopify 品牌独立站', desc: '同步站内评价与匿名复购标签', connected: true },
  { id: 's-tt', name: 'TikTok Shop', desc: '同步商品评价与短视频评论区口碑', connected: false },
];

export const OnboardingPage: React.FC<Props> = ({ onNavigate, onToast }) => {
  const [stage, setStage] = useState<1 | 2>(1);
  const [stores, setStores] = useState(STORE_CARDS);
  const [lastReady, setLastReady] = useState(false);
  const readyCount = lastReady ? 4 : 3;
  const [goals, setGoals] = useState(INITIAL_GOALS);
  const [defaultRole, setDefaultRole] = useState<RolePerspective>('老板');
  const startedAt = useRef(performance.now());
  const firstPaintSent = useRef(false);

  const toggleStore = (id: string) => {
    setStores((prev) => prev.map((s) => (s.id === id ? { ...s, connected: !s.connected } : s)));
  };

  const moveGoal = (idx: number, dir: -1 | 1) => {
    const nextIdx = idx + dir;
    if (nextIdx < 0 || nextIdx >= goals.length) return;
    const copy = [...goals];
    [copy[idx], copy[nextIdx]] = [copy[nextIdx], copy[idx]];
    setGoals(copy);
  };

  return (
    <div className="stack-lg" style={{ maxWidth: 920, margin: '0 auto' }}>
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <span className="badge badge-info" style={{ marginBottom: 8 }}>两阶段冷启动向导</span>
          <h1 className="page-title">5–8 分钟完成首批「1+3」客户声音建档</h1>
          <p className="page-subtitle">
            先拉取 1 款主力本品 + 3 款头部竞品，快速出首批可读结论，其余商品与 10 款竞品在后台持续补齐。
          </p>
        </div>
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => onNavigate('/workbench')}>
          返回总览
        </button>
      </div>

      {/* Stage Switcher */}
      <div className="grid-2">
        <button
          type="button"
          className="card"
          aria-pressed={stage === 1}
          style={{
            textAlign: 'left',
            cursor: 'pointer',
            borderColor: stage === 1 ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
            background: stage === 1 ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
          }}
          onClick={() => setStage(1)}
        >
          <div className="row-between" style={{ marginBottom: 4 }}>
            <span className="badge badge-info">阶段 1</span>
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>约 5–8 分钟</span>
          </div>
          <strong style={{ fontSize: 'var(--text-md)' }}>连接店铺与「1+3」优先拉取</strong>
          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', marginTop: 4 }}>
            主力款暖芽 Pro + 星护宝 / 贝暖家 / 诺贝安 3 款竞品优先出数
          </div>
        </button>

        <button
          type="button"
          className="card"
          aria-pressed={stage === 2}
          style={{
            textAlign: 'left',
            cursor: 'pointer',
            borderColor: stage === 2 ? 'var(--chart-blue-1)' : 'var(--border-hairline)',
            background: stage === 2 ? 'var(--bg-subtle-blue)' : 'var(--bg-canvas)',
          }}
          onClick={() => setStage(2)}
        >
          <div className="row-between" style={{ marginBottom: 4 }}>
            <span className="badge badge-neutral">阶段 2</span>
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>约 1 分钟</span>
          </div>
          <strong style={{ fontSize: 'var(--text-md)' }}>经营目标排序与视角设定</strong>
          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)', marginTop: 4 }}>
            决定总览卡片默认排序（安全项永远置顶）
          </div>
        </button>
      </div>

      {stage === 1 ? (
        <div className="stack-md">
          <div className="card">
            <div className="row-between" style={{ marginBottom: 10 }}>
              <div>
                <h2 className="section-title">首批「1+3」优先建档进度</h2>
                <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)', marginTop: 2 }}>
                  预计总耗时 5–8 分钟 · 已完成脱敏评论清洗与三语主题归类
                </div>
              </div>
              <div className="row">
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => {
                    setLastReady(!lastReady);
                    if (!lastReady) {
                      onToast('首批 1+3 商品与竞品已就绪，可进入阶段 2！');
                      if (!firstPaintSent.current) {
                        firstPaintSent.current = true;
                        trackEvent('wb_onboard_first_paint', {
                          elapsed_sec: Math.round((performance.now() - startedAt.current) / 100) / 10,
                          voice_count: FIRST_BATCH_VOICES,
                          has_p0_safety: OVERVIEW_FINDINGS.some((f) => f.isSafety),
                        });
                      }
                    }
                  }}
                >
                  {lastReady ? '重置演示进度' : '模拟完成拉取'}
                </button>
              </div>
            </div>
            <div style={{ marginBottom: 12 }}>
              {lastReady ? (
                <div className="card-subtle row-between" style={{ padding: '10px 12px' }}>
                  <span style={{ fontSize: 'var(--text-sm)' }}>
                    <strong style={{ color: 'var(--status-success)' }}>✓ 已完成</strong> 已处理 4 / 4 款商品，首批全部就绪。
                  </span>
                </div>
              ) : (
                <StateView
                  kind="computing"
                  variant="inline"
                  title="首批「1+3」建档计算中"
                  message="诺贝安 NorCare 德国站语料归类中，其余 3 款已可查看。"
                  progress={{ done: readyCount, total: 4, unit: ' 款商品' }}
                />
              )}
            </div>
            <div className="grid-4" style={{ fontSize: 'var(--text-xs)' }}>
              <div className="card-subtle" style={{ padding: 10 }}>
                <div className="muted">本品 (1)</div>
                <strong>暖芽 Pro</strong>
                <div style={{ color: 'var(--status-success)', marginTop: 4 }}>✓ 2,840 条已就绪</div>
              </div>
              <div className="card-subtle" style={{ padding: 10 }}>
                <div className="muted">核心竞品 1</div>
                <strong>星护宝 StarCare</strong>
                <div style={{ color: 'var(--status-success)', marginTop: 4 }}>✓ 3,420 条已就绪</div>
              </div>
              <div className="card-subtle" style={{ padding: 10 }}>
                <div className="muted">核心竞品 2</div>
                <strong>贝暖家 BabyNest</strong>
                <div style={{ color: 'var(--status-success)', marginTop: 4 }}>✓ 1,980 条已就绪</div>
              </div>
              <div className="card-subtle" style={{ padding: 10 }}>
                <div className="muted">核心竞品 3</div>
                <strong>诺贝安 NorCare</strong>
                <div style={{ color: lastReady ? 'var(--status-success)' : 'var(--chart-blue-2)', marginTop: 4 }}>
                  {lastReady ? '✓ 890 条已就绪' : '◴ 德国站语料归类中…'}
                </div>
              </div>
            </div>
          </div>

          <div className="card">
            <h2 className="section-title" style={{ marginBottom: 12 }}>店铺与数据源连接卡片</h2>
            <div className="grid-3">
              {stores.map((s) => (
                <div key={s.id} className="card-subtle stack-sm">
                  <div className="row-between">
                    <strong style={{ fontSize: 'var(--text-sm)' }}>{s.name}</strong>
                    <span className={`badge ${s.connected ? 'badge-success' : 'badge-neutral'}`}>
                      {s.connected ? '✓ 已连接' : '⊘ 未接入'}
                    </span>
                  </div>
                  <div style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-secondary)' }}>{s.desc}</div>
                  <button
                    type="button"
                    className={`btn btn-sm ${s.connected ? 'btn-secondary' : 'btn-primary'}`}
                    onClick={() => toggleStore(s.id)}
                    aria-label={`${s.connected ? '管理授权' : '一键连接'}：${s.name}`}
                  >
                    {s.connected ? '管理授权' : '一键连接'}
                  </button>
                </div>
              ))}
            </div>
          </div>

          <div className="row-between">
            <span style={{ fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
              剩余 7 款竞品与 2 款本品将在后台静默完成建档，不影响立即使用工作台。
            </span>
            <button type="button" className="btn btn-primary" onClick={() => setStage(2)}>
              下一步：设定经营目标 →
            </button>
          </div>
        </div>
      ) : (
        <div className="stack-md">
          <div className="card">
            <h2 className="section-title" style={{ marginBottom: 10 }}>经营目标优先级排序</h2>
            <p style={{ margin: '0 0 14px', fontSize: 'var(--text-xs)', color: 'var(--ink-muted)' }}>
              点击上移 / 下移调整团队当前最关注的业务目标；无论排序如何，P0 安全风险始终保持置顶。
            </p>
            <div className="stack-sm">
              {goals.map(({ key, label: g }, idx) => (
                <div key={key} className="card-subtle row-between" style={{ padding: '10px 14px' }}>
                  <div className="row" style={{ gap: 10 }}>
                    <span className="badge badge-info">#{idx + 1}</span>
                    <span style={{ fontSize: 'var(--text-sm)', fontWeight: 500 }}>{g}</span>
                  </div>
                  <div className="row" style={{ gap: 6 }}>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={idx === 0}
                      aria-label={`上移：${g}`}
                      onClick={() => moveGoal(idx, -1)}
                    >
                      上移
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      disabled={idx === goals.length - 1}
                      aria-label={`下移：${g}`}
                      onClick={() => moveGoal(idx, 1)}
                    >
                      下移
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="card">
            <h2 className="section-title" style={{ marginBottom: 10 }}>默认角色视角</h2>
            <div className="segmented" role="group" aria-label="默认角色视角">
              {ROLES.map((r) => (
                <button
                  key={r}
                  type="button"
                  aria-pressed={defaultRole === r}
                  className={`segmented-btn ${defaultRole === r ? 'active' : ''}`}
                  onClick={() => setDefaultRole(r)}
                >
                  {r}
                </button>
              ))}
            </div>
          </div>

          <div className="row-between">
            <button type="button" className="btn btn-secondary" onClick={() => setStage(1)}>
              ← 返回阶段 1
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                trackEvent('wb_onboard_submit', {
                  platform: 'amazon',
                  goal_type: goals[0].key,
                  competitor_count: FIRST_BATCH_COMPETITORS,
                });
                onToast(`冷启动设置已保存（默认视角：${defaultRole}），欢迎进入客户声音总览。`);
                onNavigate('/workbench');
              }}
            >
              进入客户声音总览
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
