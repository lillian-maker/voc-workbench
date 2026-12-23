import React, { useEffect, useId, useRef, useState } from 'react';

interface InfoPopoverProps {
  /** Accessible button label, e.g. "查看总览口径说明" */
  label: string;
  /** Optional heading inside the popover */
  title?: string;
  /** Popover body content */
  children: React.ReactNode;
  align?: 'left' | 'right';
}

/**
 * Compact 24x24 clickable "ⓘ" button that keeps long methodology/caliber notes
 * out of page headers while remaining keyboard & screen-reader accessible.
 */
export const InfoPopover: React.FC<InfoPopoverProps> = ({
  label,
  title,
  children,
  align = 'left',
}) => {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLSpanElement | null>(null);
  const panelId = useId();

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  return (
    <span ref={wrapRef} className="info-popover-wrap">
      <button
        type="button"
        className="info-popover-btn"
        aria-label={label}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={(e) => {
          e.stopPropagation();
          setOpen((v) => !v);
        }}
      >
        <span aria-hidden="true">i</span>
      </button>
      {open && (
        <div
          id={panelId}
          role="region"
          aria-label={title || label}
          className={`info-popover-panel ${align === 'right' ? 'info-popover-panel--right' : ''}`}
          onClick={(e) => e.stopPropagation()}
        >
          {title && <div className="info-popover-title">{title}</div>}
          <div className="info-popover-body">{children}</div>
        </div>
      )}
    </span>
  );
};
