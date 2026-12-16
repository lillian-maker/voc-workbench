import { RolePerspective } from '../data/mockData';
import { authHeaders, failureKindFromError, failureKindFromStatus, FailureKind, READ_TIMEOUT_MS } from './client';

/** Client-side events accepted by the server; all other names are rejected there. */
export type ClientEventName =
  | 'wb_onboard_submit'
  | 'wb_onboard_first_paint'
  | 'wb_home_view'
  | 'wb_lens_switch'
  | 'wb_evidence_drawer_open'
  | 'wb_label_feedback';

export type EventProps = Record<string, string | number | boolean | undefined>;

export type FeedbackType = 'confirm_cause' | 'wrong_label' | 'wrong_cause';

/** Stable keys so analytics do not depend on display wording. */
export const LENS_KEY: Record<RolePerspective, string> = {
  老板: 'owner',
  产品: 'product',
  品牌: 'brand',
  运营: 'ops',
  客服: 'service',
};

export function pageKey(path: string): string {
  if (path.startsWith('/products')) return 'products';
  if (path === '/actions') return 'actions';
  if (path === '/workbench/new') return 'query';
  if (path === '/reports') return 'reports';
  if (path === '/connectors') return 'connectors';
  if (path === '/onboarding') return 'onboarding';
  return 'overview';
}

export interface EventResult {
  accepted: boolean;
  status?: number;
  kind?: FailureKind;
}

export async function postEvent(name: ClientEventName, props: EventProps = {}): Promise<EventResult> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), READ_TIMEOUT_MS);
  try {
    const res = await fetch('/api/v1/workbench/events', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({ event_name: name, props }),
      signal: controller.signal,
      // Lets the last event before navigating away still reach the server.
      keepalive: true,
    });
    return { accepted: res.status === 202, status: res.status, kind: failureKindFromStatus(res.status) };
  } catch (err) {
    return { accepted: false, kind: failureKindFromError(err) };
  } finally {
    window.clearTimeout(timer);
  }
}

/** Fire-and-forget: tracking must never block or break what the seller is doing. */
export function trackEvent(name: ClientEventName, props: EventProps = {}): void {
  void postEvent(name, props);
}
