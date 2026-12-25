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

export interface UseResourceOptions {
  /** Keep last ready payload visible while re-fetching a different cache key (SWR). */
  keepPreviousData?: boolean;
}

/** Loads one API resource with synchronous in-memory cache hydration so route switches never flash skeletons. */
export function useResource<T>(
  fetcher: (() => Promise<ApiResult<T>>) & { cacheKey?: string },
  deps: unknown[] = [],
  explicitKey?: string,
  options?: UseResourceOptions
): [Resource<T>, () => void, boolean] {
  const cacheKey = explicitKey ?? fetcher.cacheKey;
  const keepPrevious = Boolean(options?.keepPreviousData);
  const [resource, setResource] = useState<Resource<T>>(() => {
    if (cacheKey) {
      const cached = peekCachedGet<T>(cacheKey);
      if (cached?.data !== undefined && cached.kind === undefined) {
        return { state: 'ready', data: cached.data };
      }
    }
    return { state: 'loading' };
  });
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [nonce, setNonce] = useState(0);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;
  const cacheKeyRef = useRef(cacheKey);
  cacheKeyRef.current = cacheKey;
  const hasReadyDataRef = useRef<boolean>(resource.state === 'ready');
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
      if (keepPrevious && hasReadyDataRef.current) setIsRefreshing(true);
    } else if (cached?.data !== undefined && cached.kind === undefined) {
      resolvedKeyRef.current = key;
      hasReadyDataRef.current = true;
      setIsRefreshing(false);
      setResource({ state: 'ready', data: cached.data });
    } else if (key !== resolvedKeyRef.current) {
      if (keepPrevious && hasReadyDataRef.current) {
        setIsRefreshing(true);
      } else {
        setIsRefreshing(false);
        setResource({ state: 'loading' });
      }
    } else {
      setResource((prev) => (prev.state === 'ready' ? prev : { state: 'loading' }));
    }
    void fetcherRef.current()
      .then((res) => {
        if (cancelled) return;
        const next = toResource(res);
        setIsRefreshing(false);
        if (next.state === 'ready') {
          resolvedKeyRef.current = key;
          hasReadyDataRef.current = true;
        }
        setResource(next);
      })
      .catch(() => {
        if (!cancelled) {
          setIsRefreshing(false);
          if (!(keepPrevious && hasReadyDataRef.current)) {
            setResource({ state: 'failed', kind: 'network' });
          }
        }
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nonce, cacheKey, keepPrevious, ...deps]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return [resource, reload, isRefreshing];
}
