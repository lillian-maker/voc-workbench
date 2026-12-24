import React, { useState } from 'react';
import { getThemes, postCorrectLabel, ThemeCatalogItem } from '../api/client';
import { FeedbackType, postEvent } from '../api/events';
import { failureToastMessage } from './StateView';

let cachedThemes: ThemeCatalogItem[] | null = null;

interface Props {
  claimId: string;
  themeId?: string;
  /** Optional primary voice ID so clicking「纠正标签」can directly reclassify and recompute. */
  voiceId?: string;
  currentSentiment?: 'negative' | 'neutral' | 'positive';
  initialState?: 'none' | FeedbackType;
  /** Only conclusions that state a cause can be confirmed; matrix cells only carry a label. */
  allowConfirm?: boolean;
  onSubmitted?: (type: FeedbackType, note?: string) => void;
  onLabelCorrected?: (themeNameCn: string, sentiment: string) => void;
}

const OPTIONS: { type: FeedbackType; label: string }[] = [
  { type: 'confirm_cause', label: '确认原因' },
  { type: 'wrong_cause', label: '原因不对' },
  { type: 'wrong_label', label: '纠正标签' },
];

const DONE_TEXT: Record<FeedbackType, string> = {
  confirm_cause: '已确认原因：顶部进度已推进至「2. 核验判断 · 已确认」。',
  wrong_cause: '已标记判断有误：已暂停交接，请填写简短说明、纠正标签，或恢复确认后再交接。',
  wrong_label: '已记录标签复核，你可以在下方直接重选正确主题分类并保存。',
};

export const LabelFeedback: React.FC<Props> = ({
  claimId,
  themeId,
  voiceId,
  currentSentiment = 'negative',
  initialState = 'none',
  allowConfirm = true,
  onSubmitted,
  onLabelCorrected,
}) => {
  const [sending, setSending] = useState<FeedbackType | null>(null);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(() =>
    initialState !== 'none' ? { text: DONE_TEXT[initialState], ok: true } : null
  );
  const [activeState, setActiveState] = useState<'none' | FeedbackType>(initialState);
  const [wrongReason, setWrongReason] = useState('');
  const [showCorrector, setShowCorrector] = useState(false);
  const [themes, setThemes] = useState<ThemeCatalogItem[]>(cachedThemes ?? []);
  const [loadingThemes, setLoadingThemes] = useState(false);
  const [nextThemeId, setNextThemeId] = useState<string>(themeId || 'THM-PQ-01');
  const [nextSentiment, setNextSentiment] = useState<'negative' | 'neutral' | 'positive'>(currentSentiment);
  const [savingLabel, setSavingLabel] = useState(false);

  const loadThemesIfNeeded = async () => {
    if (themes.length > 0) return;
    setLoadingThemes(true);
    const res = await getThemes();
    setLoadingThemes(false);
    if (res.data?.themes) {
      cachedThemes = res.data.themes;
      setThemes(res.data.themes);
      if (!themeId && res.data.themes.length > 0) {
        setNextThemeId(res.data.themes[0].theme_id);
      }
    }
  };

  const send = async (type: FeedbackType, note?: string) => {
    setSending(type);
    setMessage(null);
    const res = await postEvent('wb_label_feedback', {
      claim_id: claimId,
      theme_id: themeId,
      feedback_type: type,
      ...(note ? { note } : {}),
    });
    setSending(null);
    if (res.accepted) {
      setActiveState(type);
      if (type === 'wrong_label' && voiceId) {
        setShowCorrector(true);
        void loadThemesIfNeeded();
      } else if (type === 'confirm_cause') {
        setShowCorrector(false);
      }
      setMessage({
        text: type === 'wrong_label' && !voiceId ? '已记录：你认为标签不对。我们会复核这些原话的归类。' : DONE_TEXT[type],
        ok: true,
      });
      onSubmitted?.(type, note);
    } else {
      setMessage({ text: failureToastMessage(res.kind, '本次未能记录。'), ok: false });
    }
  };

  const handleSaveLabel = async () => {
    if (!voiceId || !nextThemeId) return;
    setSavingLabel(true);
    setMessage(null);
    const res = await postCorrectLabel({
      voice_id: voiceId,
      previous_theme_id: themeId,
      theme_id: nextThemeId,
      sentiment: nextSentiment,
      claim_id: claimId,
    });
    setSavingLabel(false);
    if (res.status === 200 && res.data) {
      setShowCorrector(false);
      setActiveState('none');
      setMessage({
        text: `已将标签改判为「${res.data.theme_name_cn}」（${nextSentiment === 'negative' ? '负面' : nextSentiment === 'positive' ? '正面' : '中性'}），发现统计已同步更新。`,
        ok: true,
      });
      onLabelCorrected?.(res.data.theme_name_cn, res.data.sentiment);
      return;
    }
    setMessage({ text: failureToastMessage(res.kind, '本次未能保存标签纠正。'), ok: false });
  };

  const options = allowConfirm ? OPTIONS : OPTIONS.filter((o) => o.type === 'wrong_label');

  return (
    <div className="card-subtle stack-sm" style={{ fontSize: 'var(--text-xs)' }} data-testid="label-feedback-card">
      <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
        <strong style={{ fontSize: 'var(--text-sm)' }}>这条判断准吗？告诉我你的判断</strong>
        <div className="row" role="group" aria-label="对这条判断的反馈" style={{ gap: 6 }}>
          {options.map((o) => {
            const isSelected = activeState === o.type;
            const isDisabled =
              sending !== null ||
              (o.type === 'confirm_cause' && (activeState === 'confirm_cause' || activeState === 'wrong_label')) ||
              (o.type === 'wrong_label' && !voiceId && activeState === 'wrong_label');
            return (
              <button
                key={o.type}
                type="button"
                className={`btn btn-sm ${o.type === 'confirm_cause' ? 'btn-secondary' : 'btn-ghost'}`}
                style={
                  o.type === 'confirm_cause'
                    ? undefined
                    : {
                        border: isSelected ? '1px solid var(--brand-primary)' : '1px solid var(--border-hairline)',
                        fontWeight: isSelected ? 600 : undefined,
                      }
                }
                disabled={isDisabled}
                aria-busy={sending === o.type}
                aria-pressed={isSelected}
                onClick={() => void send(o.type)}
              >
                {sending === o.type ? '提交中…' : o.label}
              </button>
            );
          })}
        </div>
      </div>

      <div role="status" aria-live="polite">
        {message && (
          <span
            style={{
              color:
                !message.ok
                  ? 'var(--status-danger)'
                  : activeState === 'wrong_cause'
                    ? 'var(--status-warning)'
                    : 'var(--status-success)',
              fontWeight: 500,
            }}
          >
            {message.text}
          </span>
        )}
      </div>

      {activeState === 'wrong_cause' && (
        <div
          className="card stack-xs"
          style={{ padding: 12, border: '1px solid var(--signal-stale-border)', background: 'var(--signal-stale-bg)' }}
          data-testid="wrong-cause-panel"
        >
          <label htmlFor={`wrong-reason-${claimId}`} style={{ fontWeight: 600, color: 'var(--ink-secondary)' }}>
            简短说明判断偏差（可选，或直接纠正主题标签）
          </label>
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            <input
              id={`wrong-reason-${claimId}`}
              type="text"
              value={wrongReason}
              onChange={(e) => setWrongReason(e.target.value)}
              placeholder="例如：该反馈实为物流运输损坏，非产品电气隐患"
              style={{
                flex: '1 1 220px',
                padding: '6px 10px',
                borderRadius: 'var(--radius-sm)',
                border: '1px solid var(--border-control)',
                fontSize: 'var(--text-xs)',
              }}
            />
            {voiceId && (
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => {
                  setShowCorrector(true);
                  void loadThemesIfNeeded();
                }}
              >
                去纠正标签
              </button>
            )}
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              style={{ border: '1px solid var(--border-hairline)' }}
              disabled={sending !== null}
              onClick={() => void send('confirm_cause', wrongReason.trim() || undefined)}
            >
              恢复确认原因
            </button>
          </div>
        </div>
      )}

      {showCorrector && voiceId && (
        <div
          className="card stack-xs"
          style={{ padding: 12, border: '1px solid var(--border-steel-subtle)', background: 'var(--primary-soft)' }}
          data-testid="label-correction-panel"
        >
          <span style={{ fontWeight: 600, color: 'var(--ink-secondary)' }}>
            重选正确主题分类与情感（保存后同步更新当前发现）
          </span>
          <div className="row" style={{ gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <select
              className="slice-select"
              aria-label="选择正确主题分类"
              value={nextThemeId}
              disabled={loadingThemes}
              onChange={(e) => setNextThemeId(e.target.value)}
              style={{ maxWidth: 240 }}
            >
              {themes.length === 0 ? (
                <option value={nextThemeId}>正在读取主题分类…</option>
              ) : (
                themes.map((t) => (
                  <option key={t.theme_id} value={t.theme_id}>
                    {t.name_cn}
                  </option>
                ))
              )}
            </select>
            <select
              className="slice-select"
              aria-label="选择正确情感极性"
              value={nextSentiment}
              onChange={(e) => setNextSentiment(e.target.value as 'negative' | 'neutral' | 'positive')}
            >
              <option value="negative">负面</option>
              <option value="neutral">中性</option>
              <option value="positive">正面</option>
            </select>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={savingLabel || loadingThemes}
              onClick={() => void handleSaveLabel()}
            >
              {savingLabel ? '保存中…' : '保存并更新发现'}
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => setShowCorrector(false)}
            >
              收起
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
