import React from 'react';

export type SageBadgeVariant = 'risk' | 'verified' | 'neutral' | 'amber';

export interface SageBadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  variant?: SageBadgeVariant;
  dataTestId?: string;
  children: React.ReactNode;
}

export const SageBadge: React.FC<SageBadgeProps> = ({
  variant = 'neutral',
  dataTestId,
  className = '',
  children,
  ...rest
}) => {
  return (
    <span
      data-testid={dataTestId}
      className={`sage-badge sage-badge--${variant} ${className}`.trim()}
      {...rest}
    >
      {children}
    </span>
  );
};
