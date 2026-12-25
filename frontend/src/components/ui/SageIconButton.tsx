import React from 'react';

export type SageIconButtonKind = 'expand' | 'more' | 'close';

export interface SageIconButtonProps {
  icon: SageIconButtonKind;
  ariaLabel: string;
  title?: string;
  onClick?: (e: React.MouseEvent<HTMLButtonElement>) => void;
  dataTestId?: string;
  className?: string;
}

/**
 * Pure 28×28px borderless icon-only Ghost button (6px radius, 15px stroke icon).
 * Zero visible or hidden text nodes inside the button.
 */
export const SageIconButton: React.FC<SageIconButtonProps> = ({
  icon,
  ariaLabel,
  title,
  onClick,
  dataTestId,
  className = '',
}) => {
  return (
    <button
      type="button"
      className={`sage-icon-btn ${className}`.trim()}
      aria-label={ariaLabel}
      title={title ?? ariaLabel}
      data-testid={dataTestId}
      onClick={onClick}
    >
      {icon === 'expand' && (
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M7 17L17 7" />
          <path d="M9 7h8v8" />
        </svg>
      )}
      {icon === 'more' && (
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <circle cx="5" cy="12" r="1.2" fill="currentColor" />
          <circle cx="12" cy="12" r="1.2" fill="currentColor" />
          <circle cx="19" cy="12" r="1.2" fill="currentColor" />
        </svg>
      )}
      {icon === 'close' && (
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M6 6l12 12" />
          <path d="M18 6L6 18" />
        </svg>
      )}
    </button>
  );
};
