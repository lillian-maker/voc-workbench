import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiResult, FailureKind } from './client';

export type Resource<T> =
  | { state: 'loading' }
  | { state: 'ready'; data: T }
  | { state: 'failed'; kind: FailureKind; status?: number };

export function toResource<T>(res: ApiResult<T>): Resource<T> {
  if (res.data !== undefined && res.kind === undefined) return { state: 'ready', data: res.data };
  return { state: 'failed', kind: res.kind ?? (res.live ? 'server_error' : 'network'), status: res.status };
}

/** Loads one API resource and keeps loading / ready / failed apart so a failed read is never shown as empty data. */
export function useResource<T>(
  fetcher: () => Promise<ApiResult<T>>,
  deps: unknown[] = []
): [Resource<T>, () => void] {
  const [resource, setResource] = useState<Resource<T>>({ state: 'loading' });
  const [nonce, setNonce] = useState(0);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  useEffect(() => {
    let cancelled = false;
    setResource({ state: 'loading' });
    void fetcherRef.current().then((res) => {
      if (!cancelled) setResource(toResource(res));
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nonce, ...deps]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return [resource, reload];
}
