import React, { useLayoutEffect, useRef, useState } from 'react';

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
  const trackRef = useRef<HTMLDivElement | null>(null);
  const itemRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [slider, setSlider] = useState<{ x: number; w: number; ready: boolean }>({
    x: 0,
    w: 0,
    ready: false,
  });

  useLayoutEffect(() => {
    const track = trackRef.current;
    if (!track) return undefined;
    const measure = () => {
      const btn = itemRefs.current[value];
      if (!btn) {
        setSlider((prev) => (prev.ready ? { ...prev, ready: false } : prev));
        return;
      }
      setSlider({ x: btn.offsetLeft, w: btn.offsetWidth, ready: true });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(track);
    window.addEventListener('resize', measure);
    return () => {
      ro.disconnect();
      window.removeEventListener('resize', measure);
    };
  }, [value, options.length]);

  return (
    <div
      ref={trackRef}
      className={`sage-segmented ${slider.ready ? 'has-slider' : ''} ${className}`.trim()}
      role="group"
      aria-label={ariaLabel}
      data-testid={dataTestId}
    >
      <span
        className="sage-segmented-slider"
        data-testid="segmented-slider"
        aria-hidden="true"
        style={{
          width: `${slider.w}px`,
          transform: `translate3d(${slider.x}px, 0, 0)`,
          opacity: slider.ready ? 1 : 0,
        }}
      />
      {options.map((opt) => {
        const selected = opt.value === value;
        return (
          <button
            key={opt.value}
            ref={(el) => {
              itemRefs.current[opt.value] = el;
            }}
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
