export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

// Access token lives in memory only. The refresh token is kept in localStorage so a reload keeps you signed in
// (trade-off: readable by injected scripts; the production hardening is an httpOnly cookie set by the API).
let accessToken: string | null = null;
let refreshPromise: Promise<string | null> | null = null;
const RT = "vedic_rt";
const listeners = new Set<() => void>();

export const tokenStore = {
  get access() { return accessToken; },
  set(access: string, refresh: string) {
    accessToken = access;
    if (typeof window !== "undefined") localStorage.setItem(RT, refresh);
  },
  clear() {
    accessToken = null;
    if (typeof window !== "undefined") localStorage.removeItem(RT);
    listeners.forEach((l) => l());
  },
  get refresh(): string | null {
    return typeof window === "undefined" ? null : localStorage.getItem(RT);
  },
  onSignedOut(fn: () => void) { listeners.add(fn); return () => { listeners.delete(fn); }; },
};

async function parse(res: Response) {
  const text = await res.text();
  try { return text ? JSON.parse(text) : null; } catch { return text; }
}

function messageFrom(body: unknown, status: number): string {
  const d = (body as { detail?: unknown } | null)?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d[0]?.msg) return String(d[0].msg).replace(/^Value error, /, "");
  return `Request failed (${status})`;
}

/** Exchange the refresh token for new tokens. Concurrent callers share one request. */
export function refreshAccessToken(): Promise<string | null> {
  if (refreshPromise) return refreshPromise;
  const rt = tokenStore.refresh;
  if (!rt) return Promise.resolve(null);
  refreshPromise = (async () => {
    try {
      const res = await fetch(`${API_URL}/auth/refresh`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token: rt }),
      });
      if (!res.ok) { tokenStore.clear(); return null; }
      const t = await res.json();
      tokenStore.set(t.access_token, t.refresh_token);
      return t.access_token as string;
    } catch {
      return null; // network problem: keep the session, try again later
    } finally {
      refreshPromise = null;
    }
  })();
  return refreshPromise;
}

export async function getAccessToken(): Promise<string | null> {
  return accessToken ?? refreshAccessToken();
}

export async function api<T>(path: string, opts: { method?: string; body?: unknown; auth?: boolean } = {}): Promise<T> {
  const { method = "GET", body, auth = true } = opts;
  const run = async (token: string | null) => fetch(`${API_URL}${path}`, {
    method, cache: "no-store",
    headers: { ...(body !== undefined ? { "Content-Type": "application/json" } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  let res = await run(auth ? await getAccessToken() : null);
  if (res.status === 401 && auth) {
    const fresh = await refreshAccessToken();
    if (fresh) res = await run(fresh);
  }
  const data = await parse(res);
  if (!res.ok) throw new ApiError(res.status, messageFrom(data, res.status));
  return data as T;
}

export const apiGet = <T,>(path: string, auth = false) => api<T>(path, { auth });

export function wsUrl(path: string): string {
  return API_URL.replace(/^http/, "ws") + path;
}
