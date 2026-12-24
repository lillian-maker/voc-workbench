import React from 'react';

export interface SageCheckboxProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: React.ReactNode;
  ariaLabel?: string;
  title?: string;
  highlighted?: boolean;
  disabled?: boolean;
  dataTestId?: string;
  className?: string;
}

export const SageCheckbox: React.FC<SageCheckboxProps> = ({
  checked,
  onChange,
  label,
  ariaLabel,
  title,
  highlighted = false,
  disabled = false,
  dataTestId,
  className = '',
}) => {
  return (
    <label
      className={`sage-checkbox ${highlighted ? 'is-highlighted' : ''} ${disabled ? 'is-disabled' : ''} ${className}`.trim()}
      title={title}
      data-testid={dataTestId}
    >
      <input
        type="checkbox"
        className="sr-only sage-checkbox-input"
        aria-label={ariaLabel}
        checked={checked}
        disabled={disabled}
        onChange={(e) => {
          if (!disabled) onChange(e.target.checked);
        }}
      />
      <span className={`sage-checkbox-box ${checked ? 'is-checked' : ''}`} aria-hidden="true">
        {checked && (
          <svg width="11" height="11" viewBox="0 0 12 12" fill="none" aria-hidden="true">
            <path
              d="M2.5 6.2L5 8.7L9.6 3.6"
              stroke="#FFFFFF"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        )}
      </span>
      <span className="sage-checkbox-label">{label}</span>
    </label>
  );
};
