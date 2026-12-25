import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiResult, FailureKind, invalidateApiCache, peekCachedGet } from './client';

export type Resource<T> =
  | { state: 'loading' }
  | { state: 'ready'; data: T }
  | { state: 'failed'; kind: FailureKind; status?: number };

export function toResource<T>(res: ApiResult<T>): Resource<T> {
  if (res.data !== undefined && res.kind === undefined) return { state: 'ready', data: res.data };
  return { state: 'failed', kind: res.kind ?? (res.live ? 'server_error' : 'network'), status: res.status };
}

/** Loads one API resource with synchronous in-memory cache hydration so route switches never flash skeletons. */
export function useResource<T>(
  fetcher: (() => Promise<ApiResult<T>>) & { cacheKey?: string },
  deps: unknown[] = [],
  explicitKey?: string
): [Resource<T>, () => void] {
  const cacheKey = explicitKey ?? fetcher.cacheKey;
  const [resource, setResource] = useState<Resource<T>>(() => {
    if (cacheKey) {
      const cached = peekCachedGet<T>(cacheKey);
      if (cached?.data !== undefined && cached.kind === undefined) {
        return { state: 'ready', data: cached.data };
      }
    }
    return { state: 'loading' };
  });
  const [nonce, setNonce] = useState(0);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const cacheKeyRef = useRef(cacheKey);
  cacheKeyRef.current = cacheKey;
  const resolvedKeyRef = useRef<string | undefined>(
    cacheKey && peekCachedGet<T>(cacheKey)?.data !== undefined && peekCachedGet<T>(cacheKey)?.kind === undefined
      ? cacheKey
      : undefined
  );

  useEffect(() => {
    let cancelled = false;
    const key = cacheKeyRef.current;
    const cached = key ? peekCachedGet<T>(key) : undefined;
    if (nonce > 0 && key) {
      invalidateApiCache(key);
      resolvedKeyRef.current = undefined;
    } else if (cached?.data !== undefined && cached.kind === undefined) {
      resolvedKeyRef.current = key;
      setResource({ state: 'ready', data: cached.data });
    } else if (key !== resolvedKeyRef.current) {
      setResource({ state: 'loading' });
    } else {
      setResource((prev) => (prev.state === 'ready' ? prev : { state: 'loading' }));
    }
    void fetcherRef.current()
      .then((res) => {
        if (cancelled) return;
        const next = toResource(res);
        if (next.state === 'ready') resolvedKeyRef.current = key;
        setResource(next);
      })
      .catch(() => {
        if (!cancelled) setResource({ state: 'failed', kind: 'network' });
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nonce, cacheKey, ...deps]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return [resource, reload];
}
