import React, { useState } from 'react';
import { FeedbackType, postEvent } from '../api/events';
import { failureToastMessage } from './StateView';

interface Props {
  claimId: string;
  themeId?: string;
  /** Only conclusions that state a cause can be confirmed; matrix cells only carry a label. */
  allowConfirm?: boolean;
  onSubmitted?: (type: FeedbackType) => void;
}

const OPTIONS: { type: FeedbackType; label: string }[] = [
  { type: 'confirm_cause', label: '确认原因' },
  { type: 'wrong_cause', label: '原因不对' },
  { type: 'wrong_label', label: '纠正标签' },
];

const DONE_TEXT: Record<FeedbackType, string> = {
  confirm_cause: '已记录：你确认了这个原因。',
  wrong_cause: '已记录：你认为原因不对。我们会复核这条结论。',
  wrong_label: '已记录：你认为标签不对。我们会复核这些原话的归类。',
};

export const LabelFeedback: React.FC<Props> = ({ claimId, themeId, allowConfirm = true, onSubmitted }) => {
  const [sending, setSending] = useState<FeedbackType | null>(null);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [done, setDone] = useState(false);

  const send = async (type: FeedbackType) => {
    setSending(type);
    setMessage(null);
    const res = await postEvent('wb_label_feedback', { claim_id: claimId, theme_id: themeId, feedback_type: type });
    setSending(null);
    if (res.accepted) {
      setDone(true);
      setMessage({ text: DONE_TEXT[type], ok: true });
      onSubmitted?.(type);
    } else {
      setMessage({ text: failureToastMessage(res.kind, '本次未能记录。'), ok: false });
    }
  };

  const options = allowConfirm ? OPTIONS : OPTIONS.filter((o) => o.type === 'wrong_label');

  return (
    <div className="card-subtle stack-sm" style={{ fontSize: 'var(--text-xs)' }}>
      <div className="row-between" style={{ flexWrap: 'wrap', gap: 8 }}>
        <strong style={{ fontSize: 'var(--text-sm)' }}>这条判断准吗？告诉我你的判断</strong>
        <div className="row" role="group" aria-label="对这条判断的反馈" style={{ gap: 6 }}>
          {options.map((o) => (
            <button
              key={o.type}
              type="button"
              className={`btn btn-sm ${o.type === 'confirm_cause' ? 'btn-secondary' : 'btn-ghost'}`}
              style={o.type === 'confirm_cause' ? undefined : { border: '1px solid var(--border-hairline)' }}
              disabled={done || sending !== null}
              aria-busy={sending === o.type}
              onClick={() => void send(o.type)}
            >
              {sending === o.type ? '提交中…' : o.label}
            </button>
          ))}
        </div>
      </div>
      <div role="status" aria-live="polite">
        {message && (
          <span style={{ color: message.ok ? 'var(--status-success)' : 'var(--status-danger)' }}>{message.text}</span>
        )}
      </div>
    </div>
  );
};
