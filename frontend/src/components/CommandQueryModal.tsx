import React, { useState } from 'react';
import { RolePerspective } from '../data/mockData';
import { Dialog } from './Dialog';
import { SageIconButton } from './ui/SageIconButton';

export interface CommandQueryModalProps {
  open: boolean;
  activeRole: RolePerspective;
  onClose: () => void;
  onSubmitQuery: (query: string) => void;
}

const QUICK_PROMPTS: string[] = [
  '本品 1★ 公开差评核验',
  '本品全部安全与高危反馈',
  '对比 10 款竞品核心优劣势',
  '近 30 天新增负面原话',
];

export const CommandQueryModal: React.FC<CommandQueryModalProps> = ({
  open,
  activeRole,
  onClose,
  onSubmitQuery,
}) => {
  const [value, setValue] = useState('');

  if (!open) return null;

  const submit = (raw: string) => {
    const q = raw.trim();
    if (!q) return;
    setValue('');
    onSubmitQuery(q);
  };

  return (
    <Dialog
      onClose={onClose}
      variant="modal"
      label="快速问数"
      panelClassName="modal-panel cmdk-modal-panel"
    >
      <form
        className="cmdk-form"
        data-testid="cmdk-modal"
        onSubmit={(e) => {
          e.preventDefault();
          submit(value);
        }}
      >
        <div className="cmdk-input-row">
          <svg
            width="16"
            height="16"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
            className="cmdk-search-icon"
          >
            <circle cx="11" cy="11" r="7" />
            <path d="M20 20l-3.5-3.5" />
          </svg>
          <input
            type="text"
            className="cmdk-input"
            aria-label="快速问数输入框"
            placeholder={`按${activeRole}视角提问，例如：本品 1★ 公开差评核验`}
            value={value}
            autoFocus
            onChange={(e) => setValue(e.target.value)}
          />
          <SageIconButton
            icon="close"
            ariaLabel="收起问数弹窗"
            dataTestId="cmdk-close-btn"
            onClick={onClose}
          />
        </div>

        <div className="cmdk-quick-section">
          <div className="cmdk-quick-label">快捷查数</div>
          <div className="cmdk-quick-grid">
            {QUICK_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                className="cmdk-quick-pill"
                onClick={() => submit(prompt)}
              >
                {prompt}
              </button>
            ))}
          </div>
        </div>

        <div className="cmdk-footer">
          <span>按 Enter 立即跳转查数</span>
          <button type="submit" className="cmdk-submit-btn" disabled={!value.trim()}>
            立即查数 →
          </button>
        </div>
      </form>
    </Dialog>
  );
};
