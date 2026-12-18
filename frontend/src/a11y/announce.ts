type Politeness = 'polite' | 'assertive';

const listeners = new Set<(msg: string, politeness: Politeness) => void>();
const clearListeners = new Set<() => void>();

/** Sends a message to the app-wide aria-live regions rendered by <LiveAnnouncer />. */
export function announce(message: string, politeness: Politeness = 'polite'): void {
  listeners.forEach((fn) => fn(message, politeness));
}

/** Clears stale live-region announcements (e.g., on route transition or successful recovery). */
export function clearAnnouncements(): void {
  clearListeners.forEach((fn) => fn());
}

export function subscribeAnnouncer(
  fn: (msg: string, politeness: Politeness) => void,
  onClear?: () => void
): () => void {
  listeners.add(fn);
  if (onClear) clearListeners.add(onClear);
  return () => {
    listeners.delete(fn);
    if (onClear) clearListeners.delete(onClear);
  };
}
