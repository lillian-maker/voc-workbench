import React from 'react';

export type SageButtonVariant = 'primary' | 'secondary' | 'ghost' | 'inline-link';
export type SageButtonSize = 'md' | 'sm';
export type SageInlineLinkTone = 'steel' | 'amber';

export interface SageButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: SageButtonVariant;
  size?: SageButtonSize;
  tone?: SageInlineLinkTone;
  children: React.ReactNode;
}

export const SageButton: React.FC<SageButtonProps> = ({
  variant = 'secondary',
  size = 'md',
  tone = 'steel',
  type = 'button',
  className = '',
  children,
  ...rest
}) => {
  const toneClass = variant === 'inline-link' && tone === 'amber' ? 'sage-btn--inline-amber' : '';
  const sizeClass = size === 'sm' ? 'sage-btn--sm' : '';
  return (
    <button
      type={type}
      className={`sage-btn sage-btn--${variant} ${sizeClass} ${toneClass} ${className}`.trim()}
      {...rest}
    >
      {children}
    </button>
  );
};
