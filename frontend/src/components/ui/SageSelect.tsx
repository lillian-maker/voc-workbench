import React, { useEffect, useId, useRef, useState } from 'react';

export interface SageSelectOption {
  value: string;
  label: string;
  subtitle?: string;
  disabled?: boolean;
}

export interface SageSelectProps {
  value: string;
  options: readonly SageSelectOption[];
  onChange: (nextValue: string) => void;
  ariaLabel: string;
  placeholder?: string;
  prefix?: string;
  displayPrefix?: string;
  variant?: 'tonal' | 'ghost';
  disabled?: boolean;
  dataTestId?: string;
  className?: string;
}

export const SageSelect: React.FC<SageSelectProps> = ({
  value,
  options,
  onChange,
  ariaLabel,
  placeholder,
  prefix,
  displayPrefix,
  variant = 'tonal',
  disabled = false,
  dataTestId,
  className = '',
}) => {
  const [open, setOpen] = useState(false);
  const selectedIndex = Math.max(
    0,
    options.findIndex((o) => o.value === value)
  );
  const [activeIdx, setActiveIdx] = useState<number>(selectedIndex);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const listboxId = useId();

  const selectedOption = options.find((o) => o.value === value) ?? options[0];

  useEffect(() => {
    setActiveIdx(selectedIndex);
  }, [selectedIndex, open]);

  useEffect(() => {
    if (!open) return undefined;
    const handlePointerDown = (ev: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(ev.target as Node)) {
        setOpen(false);
      }
    };
    const handleEscape = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') {
        ev.stopPropagation();
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener('mousedown', handlePointerDown);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handlePointerDown);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [open]);

  const commit = (nextVal: string) => {
    onChange(nextVal);
    setOpen(false);
    triggerRef.current?.focus();
  };

  const stepActive = (delta: number) => {
    if (options.length === 0) return;
    let idx = activeIdx;
    for (let step = 0; step < options.length; step += 1) {
      idx = (idx + delta + options.length) % options.length;
      if (!options[idx]?.disabled) {
        setActiveIdx(idx);
        return;
      }
    }
  };

  const handleKeyDown = (ev: React.KeyboardEvent) => {
    if (ev.key === 'ArrowDown') {
      ev.preventDefault();
      if (!open) {
        setOpen(true);
      } else {
        stepActive(1);
      }
      return;
    }
    if (ev.key === 'ArrowUp') {
      ev.preventDefault();
      if (!open) {
        setOpen(true);
      } else {
        stepActive(-1);
      }
      return;
    }
    if (ev.key === 'Home' && open) {
      ev.preventDefault();
      setActiveIdx(0);
      return;
    }
    if (ev.key === 'End' && open) {
      ev.preventDefault();
      setActiveIdx(Math.max(0, options.length - 1));
      return;
    }
    if ((ev.key === 'Enter' || ev.key === ' ') && open) {
      ev.preventDefault();
      const target = options[activeIdx];
      if (target && !target.disabled) {
        commit(target.value);
      }
      return;
    }
    if (ev.key === 'Tab' && open) {
      setOpen(false);
    }
  };

  const visibleLabel = selectedOption?.label ?? placeholder ?? '';
  const triggerAccessibleLabel =
    visibleLabel && !ariaLabel.includes(visibleLabel)
      ? `${visibleLabel} · ${ariaLabel}`
      : ariaLabel;

  return (
    <div
      className={`sage-select ${variant === 'ghost' ? 'sage-select--ghost' : ''} ${
        disabled ? 'is-disabled' : ''
      } ${className}`.trim()}
      ref={rootRef}
    >
      <button
        ref={triggerRef}
        type="button"
        disabled={disabled}
        className={`sage-select-trigger ${open ? 'is-open' : ''}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listboxId : undefined}
        aria-label={triggerAccessibleLabel}
        data-testid={dataTestId}
        data-value={value}
        onClick={() => {
          if (!disabled) setOpen((prev) => !prev);
        }}
        onKeyDown={handleKeyDown}
      >
        <span className="sage-select-text">
          {prefix && <span className="sage-select-prefix">{prefix}</span>}
          <span className="sage-select-value">
            {displayPrefix ? `${displayPrefix}${visibleLabel}` : visibleLabel}
          </span>
        </span>
        <svg
          className="sage-select-chevron"
          width="14"
          height="14"
          viewBox="0 0 16 16"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M4 6L8 10L12 6"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>

      {open && (
        <div
          id={listboxId}
          role="listbox"
          aria-label={ariaLabel}
          className="sage-select-menu"
        >
          {options.map((opt, idx) => {
            const isSelected = opt.value === value;
            const isActive = idx === activeIdx;
            return (
              <div
                key={opt.value || '__all__'}
                role="option"
                data-value={opt.value}
                aria-selected={isSelected}
                aria-disabled={opt.disabled || undefined}
                className={`sage-select-option ${opt.subtitle ? 'has-subtitle' : ''} ${isSelected ? 'is-selected' : ''} ${
                  isActive ? 'is-active' : ''
                } ${opt.disabled ? 'is-disabled' : ''}`}
                onMouseEnter={() => setActiveIdx(idx)}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => {
                  if (!opt.disabled) commit(opt.value);
                }}
              >
                <span className="sage-select-option-content">
                  <span className="sage-select-option-label">{opt.label}</span>
                  {opt.subtitle && (
                    <span className="sage-select-option-sub">{opt.subtitle}</span>
                  )}
                </span>
                {isSelected && (
                  <svg
                    className="sage-select-check"
                    width="14"
                    height="14"
                    viewBox="0 0 16 16"
                    fill="none"
                    aria-hidden="true"
                  >
                    <path
                      d="M3.5 8.3L6.6 11.4L12.6 4.8"
                      stroke="currentColor"
                      strokeWidth="1.75"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  </svg>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
