import React, { useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';

let openDialogCount = 0;

function setAppRootInert(inert: boolean): void {
  const root = document.getElementById('root');
  if (!root) return;
  if (inert) {
    root.setAttribute('aria-hidden', 'true');
    root.setAttribute('inert', '');
  } else {
    root.removeAttribute('aria-hidden');
    root.removeAttribute('inert');
  }
}

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

function focusableIn(root: HTMLElement): HTMLElement[] {
  return Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
    (el) => el.offsetParent !== null || el === document.activeElement
  );
}

interface DialogProps {
  onClose: () => void;
  labelledBy?: string;
  label?: string;
  variant?: 'drawer' | 'modal';
  panelClassName?: string;
  /** Element that should receive focus first; defaults to the first focusable control in the panel. */
  initialFocusRef?: React.RefObject<HTMLElement>;
  children: React.ReactNode;
}

/**
 * Modal drawer / dialog: moves focus inside on open, keeps Tab and Shift+Tab inside,
 * closes on Esc, and hands focus back to the element that opened it.
 */
export const Dialog: React.FC<DialogProps> = ({
  onClose,
  labelledBy,
  label,
  variant = 'modal',
  panelClassName,
  initialFocusRef,
  children,
}) => {
  const panelRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    openDialogCount += 1;
    if (openDialogCount === 1) setAppRootInert(true);
    const panel = panelRef.current;
    if (panel) {
      const target = initialFocusRef?.current ?? focusableIn(panel)[0] ?? panel;
      target.focus();
    }

    const onKeyDown = (e: KeyboardEvent) => {
      if (!panelRef.current) return;
      if (e.key === 'Escape') {
        e.stopPropagation();
        onCloseRef.current();
        return;
      }
      if (e.key !== 'Tab') return;
      const items = focusableIn(panelRef.current);
      if (items.length === 0) {
        e.preventDefault();
        panelRef.current.focus();
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      const active = document.activeElement;
      const inside = active instanceof Node && panelRef.current.contains(active);
      if (e.shiftKey && (active === first || !inside)) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (active === last || !inside)) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', onKeyDown, true);

    return () => {
      document.removeEventListener('keydown', onKeyDown, true);
      openDialogCount = Math.max(0, openDialogCount - 1);
      if (openDialogCount === 0) setAppRootInert(false);
      if (opener && opener.isConnected) {
        opener.focus();
      } else {
        document.getElementById('main-content')?.focus();
      }
    };
    // Focus handling runs once per open; children re-rendering must not steal focus back.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const overlay = (
    <div className={variant === 'drawer' ? 'overlay' : 'modal-overlay'} onClick={() => onCloseRef.current()}>
      <div
        ref={panelRef}
        className={panelClassName ?? (variant === 'drawer' ? 'drawer-panel' : 'modal-panel')}
        role="dialog"
        aria-modal="true"
        aria-labelledby={labelledBy}
        aria-label={labelledBy ? undefined : label}
        tabIndex={-1}
        onClick={(e) => e.stopPropagation()}
      >
        {children}
      </div>
    </div>
  );

  return typeof document !== 'undefined' ? createPortal(overlay, document.body) : overlay;
};
