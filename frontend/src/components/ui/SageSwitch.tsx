import React from 'react';

export interface SageSwitchProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  ariaLabel: string;
  label?: React.ReactNode;
  disabled?: boolean;
  dataTestId?: string;
  className?: string;
}

export const SageSwitch: React.FC<SageSwitchProps> = ({
  checked,
  onChange,
  ariaLabel,
  label,
  disabled = false,
  dataTestId,
  className = '',
}) => {
  return (
    <div className={`sage-switch-wrap ${className}`.trim()}>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={ariaLabel}
        disabled={disabled}
        data-testid={dataTestId}
        className={`sage-switch-btn ${checked ? 'is-checked' : ''}`}
        onClick={() => onChange(!checked)}
      >
        <span className="sage-switch-track" aria-hidden="true">
          <span className="sage-switch-thumb" />
        </span>
      </button>
      {label !== undefined && (
        <span
          className="sage-switch-text"
          aria-hidden="true"
          onClick={() => {
            if (!disabled) onChange(!checked);
          }}
        >
          {label}
        </span>
      )}
    </div>
  );
};
