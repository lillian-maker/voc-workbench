/**
 * Workbench session from Sage sign-on. Sage sends the browser to #/sso?ticket=…; the ticket is
 * exchanged once for a 12-hour session token kept in this tab only.
 */

const STORAGE_KEY = 'cv_session';
export const DEFAULT_LOGIN_URL = '/login?next=customer-voice';
/** Local development only; the production server refuses it and production builds never send it. */
const DEV_TOKEN = import.meta.env.DEV ? 'sage_internal_dev_token' : '';

export interface Session {
  token: string;
  expires_at: string;
  role: string;
}

export function readSession(): Session | null {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const s = JSON.parse(raw) as Session;
    if (!s.token || Date.parse(s.expires_at) <= Date.now()) {
      window.sessionStorage.removeItem(STORAGE_KEY);
      return null;
    }
    return s;
  } catch {
    return null;
  }
}

export function saveSession(s: Session): void {
  window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(s));
}

export function clearSession(): void {
  window.sessionStorage.removeItem(STORAGE_KEY);
}

export function sessionToken(): string {
  return readSession()?.token ?? DEV_TOKEN;
}

let redirecting = false;

export function goToLogin(loginUrl?: string): void {
  if (redirecting) return;
  redirecting = true;
  clearSession();
  window.location.assign(loginUrl || DEFAULT_LOGIN_URL);
}

/**
 * Any 401 under a real (or missing) session goes back to Sage login. With the local dev token
 * the page keeps its in-place 未授权 state so that state stays testable.
 */
export function handleUnauthorized(loginUrl?: string): boolean {
  if (!readSession() && DEV_TOKEN) return false;
  goToLogin(loginUrl);
  return true;
}
