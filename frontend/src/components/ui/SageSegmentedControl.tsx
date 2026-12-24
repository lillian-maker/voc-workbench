import React from 'react';

export interface SageSegmentItem<T extends string> {
  value: T;
  label: string;
}

export interface SageSegmentedControlProps<T extends string> {
  options: readonly SageSegmentItem<T>[];
  value: T;
  onChange: (next: T) => void;
  ariaLabel: string;
  dataTestId?: string;
  className?: string;
}

export function SageSegmentedControl<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
  dataTestId,
  className = '',
}: SageSegmentedControlProps<T>): React.ReactElement {
  return (
    <div
      className={`sage-segmented ${className}`.trim()}
      role="group"
      aria-label={ariaLabel}
      data-testid={dataTestId}
    >
      {options.map((opt) => {
        const selected = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            aria-pressed={selected}
            className={`sage-segmented-item ${selected ? 'is-selected' : ''}`}
            onClick={() => onChange(opt.value)}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}
