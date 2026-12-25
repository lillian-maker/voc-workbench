import React, { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';

export interface InfoPopoverProps {
  /** Accessible button label, e.g. "查看总览口径说明" */
  label: string;
  /** Heading inside the popover */
  title?: string;
  /** Optional concise calculation formula line */
  formula?: string;
  /** Optional concise denominator / sample caliber line */
  caliber?: string;
  /** Optional custom popover body content */
  children?: React.ReactNode;
  align?: 'left' | 'right';
  /** Compact 16×16 inline circle "!" button (default true) */
  compact?: boolean;
  dataTestId?: string;
}

/**
 * Unified "!" metric & methodology hint button.
 * - Hover (80ms guard) opens instantly and stays open while hovering the popover;
 * - Focus / click also toggles for keyboard & touch accessibility;
 * - Rendered in a viewport-clamped body portal so overflow containers never clip it.
 */
export const InfoPopover: React.FC<InfoPopoverProps> = ({
  label,
  title,
  formula,
  caliber,
  children,
  align = 'left',
  compact = true,
  dataTestId,
}) => {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number; ready: boolean }>({
    top: 0,
    left: 0,
    ready: false,
  });
  const btnRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const openTimerRef = useRef<number | null>(null);
  const closeTimerRef = useRef<number | null>(null);
  const panelId = useId();

  const clearTimers = () => {
    if (openTimerRef.current !== null) {
      window.clearTimeout(openTimerRef.current);
      openTimerRef.current = null;
    }
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
  };

  useEffect(() => () => clearTimers(), []);

  const scheduleOpen = () => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
    if (open) return;
    openTimerRef.current = window.setTimeout(() => setOpen(true), 80);
  };

  const scheduleClose = () => {
    if (pinned) return;
    if (openTimerRef.current !== null) {
      window.clearTimeout(openTimerRef.current);
      openTimerRef.current = null;
    }
    closeTimerRef.current = window.setTimeout(() => setOpen(false), 140);
  };

  const updatePosition = useCallback(() => {
    const btn = btnRef.current;
    const panel = panelRef.current;
    if (!btn) return;
    const br = btn.getBoundingClientRect();
    const pw = panel ? panel.offsetWidth : 300;
    const ph = panel ? panel.offsetHeight : 112;
    const gap = 8;
    const vw = window.innerWidth;
    const vh = window.innerHeight;

    let left = align === 'right' ? br.right - pw : br.left - 8;
    if (left + pw > vw - 12) left = vw - pw - 12;
    if (left < 12) left = 12;

    let top = br.bottom + gap;
    if (top + ph > vh - 12 && br.top - gap - ph >= 12) {
      top = br.top - gap - ph;
    } else if (top + ph > vh - 12) {
      top = Math.max(12, vh - ph - 12);
    }
    setPos({ top, left, ready: true });
  }, [align]);

  useLayoutEffect(() => {
    if (!open) {
      setPos((prev) => (prev.ready ? { ...prev, ready: false } : prev));
      return undefined;
    }
    updatePosition();
    const onScrollOrResize = () => updatePosition();
    window.addEventListener('scroll', onScrollOrResize, true);
    window.addEventListener('resize', onScrollOrResize);
    return () => {
      window.removeEventListener('scroll', onScrollOrResize, true);
      window.removeEventListener('resize', onScrollOrResize);
    };
  }, [open, updatePosition]);

  useEffect(() => {
    if (!open) return undefined;
    const onPointerDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (btnRef.current?.contains(target) || panelRef.current?.contains(target)) return;
      setPinned(false);
      setOpen(false);
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setPinned(false);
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
    <span className="info-popover-wrap">
      <button
        ref={btnRef}
        type="button"
        className={`info-popover-btn ${compact ? 'is-compact' : ''} ${open ? 'is-open' : ''}`.trim()}
        aria-label={label}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        data-testid={dataTestId}
        onMouseEnter={scheduleOpen}
        onMouseLeave={scheduleClose}
        onFocus={() => setOpen(true)}
        onBlur={() => {
          if (!pinned) scheduleClose();
        }}
        onClick={(e) => {
          e.stopPropagation();
          clearTimers();
          setPinned((prev) => {
            const next = !prev;
            setOpen(next);
            return next;
          });
        }}
      >
        <svg
          width="14"
          height="14"
          viewBox="0 0 16 16"
          fill="none"
          aria-hidden="true"
        >
          <circle cx="8" cy="8" r="6.4" stroke="currentColor" strokeWidth="1.35" />
          <line x1="8" y1="4.4" x2="8" y2="8.8" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
          <circle cx="8" cy="11.35" r="0.9" fill="currentColor" />
        </svg>
      </button>
      {open &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            ref={panelRef}
            id={panelId}
            role="tooltip"
            aria-label={title || label}
            className="info-popover-portal"
            data-testid="metric-hint-popover"
            style={{
              top: `${pos.top}px`,
              left: `${pos.left}px`,
              opacity: pos.ready ? 1 : 0,
            }}
            onMouseEnter={scheduleOpen}
            onMouseLeave={scheduleClose}
            onClick={(e) => e.stopPropagation()}
          >
            {title && <div className="info-popover-title">{title}</div>}
            <div className="info-popover-body">
              {formula && (
                <div className="info-popover-row">
                  <span className="info-popover-k">计算方式</span>
                  <span>{formula}</span>
                </div>
              )}
              {caliber && (
                <div className="info-popover-row">
                  <span className="info-popover-k">统计口径</span>
                  <span>{caliber}</span>
                </div>
              )}
              {children}
            </div>
          </div>,
          document.body
        )}
    </span>
  );
};
