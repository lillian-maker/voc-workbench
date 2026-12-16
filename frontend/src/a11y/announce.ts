type Politeness = 'polite' | 'assertive';

const listeners = new Set<(msg: string, politeness: Politeness) => void>();

/** Sends a message to the app-wide aria-live regions rendered by <LiveAnnouncer />. */
export function announce(message: string, politeness: Politeness = 'polite'): void {
  listeners.forEach((fn) => fn(message, politeness));
}

export function subscribeAnnouncer(fn: (msg: string, politeness: Politeness) => void): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}
