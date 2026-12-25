import React, { useEffect, useId, useLayoutEffect, useState } from 'react';

export interface OpticalBeamConnectorsProps {
  containerRef: React.RefObject<HTMLDivElement | null>;
  activeSourceSelector?: string;
  scrollContainerSelector?: string;
  targetSelector?: string;
  /** Changes when the user picks a different finding, triggering a 420ms conduction pulse. */
  pulseKey: string;
}

interface BeamGeometry {
  width: number;
  height: number;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  d: string;
}

export const OpticalBeamConnectors: React.FC<OpticalBeamConnectorsProps> = ({
  containerRef,
  activeSourceSelector = '[data-beam-source="active"]',
  scrollContainerSelector = '[data-testid="signal-scroll-container"]',
  targetSelector = '[data-beam-cabin="decision"]',
  pulseKey,
}) => {
  const uid = useId().replace(/:/g, '');
  const [geom, setGeom] = useState<BeamGeometry | null>(null);
  const [bursting, setBursting] = useState(false);

  useEffect(() => {
    setBursting(true);
    const t = window.setTimeout(() => setBursting(false), 430);
    return () => window.clearTimeout(t);
  }, [pulseKey]);

  useLayoutEffect(() => {
    const root = containerRef.current;
    if (!root) return undefined;

    let raf = 0;
    const measure = () => {
      raf = 0;
      if (window.innerWidth < 860) {
        setGeom(null);
        return;
      }
      const rootRect = root.getBoundingClientRect();
      if (rootRect.width < 120 || rootRect.height < 120) {
        setGeom(null);
        return;
      }
      const srcEl = root.querySelector(activeSourceSelector) as HTMLElement | null;
      const targetEl = root.querySelector(targetSelector) as HTMLElement | null;
      if (!srcEl || !targetEl) {
        setGeom(null);
        return;
      }

      const sR = srcEl.getBoundingClientRect();
      const tR = targetEl.getBoundingClientRect();
      const scrollEl = root.querySelector(scrollContainerSelector) as HTMLElement | null;

      let rawY1 = sR.top + sR.height / 2;
      if (scrollEl) {
        const scR = scrollEl.getBoundingClientRect();
        rawY1 = Math.max(scR.top + 16, Math.min(scR.bottom - 16, rawY1));
      }

      const x1 = sR.right - rootRect.left + 5;
      const y1 = rawY1 - rootRect.top;

      const x2 = tR.left - rootRect.left;
      const safeTop = tR.top - rootRect.top + 40;
      const safeBot = tR.bottom - rootRect.top - 40;
      const y2 = Math.max(safeTop, Math.min(safeBot, y1));
      const c1 = Math.max(10, (x2 - x1) * 0.5);
      const d = `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${(x1 + c1).toFixed(1)} ${y1.toFixed(1)}, ${(x2 - c1).toFixed(1)} ${y2.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;

      setGeom({ width: rootRect.width, height: rootRect.height, x1, y1, x2, y2, d });
    };

    const schedule = () => {
      if (raf) cancelAnimationFrame(raf);
      raf = requestAnimationFrame(measure);
    };

    schedule();
    const t1 = window.setTimeout(schedule, 100);
    const t2 = window.setTimeout(schedule, 360);
    const ro = new ResizeObserver(schedule);
    ro.observe(root);
    window.addEventListener('resize', schedule);
    window.addEventListener('scroll', schedule, { passive: true });
    root.addEventListener('scroll', schedule, true);
    return () => {
      if (raf) cancelAnimationFrame(raf);
      window.clearTimeout(t1);
      window.clearTimeout(t2);
      ro.disconnect();
      window.removeEventListener('resize', schedule);
      window.removeEventListener('scroll', schedule);
      root.removeEventListener('scroll', schedule, true);
    };
  }, [containerRef, activeSourceSelector, scrollContainerSelector, targetSelector, pulseKey]);

  if (!geom) return null;

  const gradId = `beam-grad-single-${uid}`;

  return (
    <svg
      className={`optical-beams-svg ${bursting ? 'is-bursting' : ''}`}
      width={geom.width}
      height={geom.height}
      viewBox={`0 0 ${geom.width} ${geom.height}`}
      aria-hidden="true"
      data-testid="optical-beams-layer"
    >
      <defs>
        <linearGradient id={gradId} x1="0%" y1="0%" x2="100%" y2="0%">
          <stop offset="0%" stopColor="#ACC9E2" stopOpacity="0" />
          <stop offset="48%" stopColor="#396397" stopOpacity="0.95" />
          <stop offset="100%" stopColor="#396397" stopOpacity="0.22" />
        </linearGradient>
      </defs>

      {/* Single graceful left -> right optical beam */}
      <g data-optical-beam="1">
        <path
          d={geom.d}
          fill="none"
          stroke="#ACC9E2"
          strokeWidth="1.5"
          strokeLinecap="round"
        />
        <path
          className="optical-beam-comet"
          d={geom.d}
          fill="none"
          stroke={`url(#${gradId})`}
          strokeWidth="2.2"
          strokeLinecap="round"
        />
      </g>

      {/* 2 crisp 6px double-ring anchor nodes with subtle conduction ripple */}
      {[
        { x: geom.x1, y: geom.y1 },
        { x: geom.x2, y: geom.y2 },
      ].map((pt, i) => (
        <g key={i} data-beam-anchor="true">
          {bursting && (
            <circle
              key={`${pulseKey}-${i}`}
              className="optical-anchor-ripple"
              cx={pt.x}
              cy={pt.y}
              r="4.5"
              fill="none"
              stroke="#396397"
              strokeWidth="1.2"
              style={{ transformOrigin: `${pt.x}px ${pt.y}px` }}
            />
          )}
          <circle cx={pt.x} cy={pt.y} r="4.5" fill="#FFFFFF" stroke="#396397" strokeWidth="1.5" />
          <circle cx={pt.x} cy={pt.y} r="1.5" fill="#396397" />
        </g>
      ))}
    </svg>
  );
};
