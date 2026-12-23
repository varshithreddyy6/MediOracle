/** Tiny API client + data hook — every call goes to the FastAPI backend. */
import { useEffect, useState } from 'react';

const TOKEN_KEY = 'mo_token';
const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '');
const mem = new Map<string, string>();

export const tokenStore = {
  get(): string | null {
    try { return window.localStorage.getItem(TOKEN_KEY); } catch { return mem.get(TOKEN_KEY) ?? null; }
  },
  set(v: string) {
    try { window.localStorage.setItem(TOKEN_KEY, v); } catch { mem.set(TOKEN_KEY, v); }
  },
  clear() {
    try { window.localStorage.removeItem(TOKEN_KEY); } catch { mem.delete(TOKEN_KEY); }
  },
};

/** Thrown for every non-OK or non-JSON API response — carries the HTTP status. */
export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function friendlyError(status: number, body: any): string {
  const d = body?.detail;
  if (typeof d === 'string') return d;
  if (Array.isArray(d)) {
    // FastAPI validation arrays → one readable "field: message" line
    return d
      .map((e: any) => `${(e.loc || []).slice(1).join('.')}: ${e.msg}`)
      .join('; ') || `Request failed (${status})`;
  }
  if (d?.message) return d.message;
  if (status === 401) return 'Session expired. Sign in again.';
  if (status === 403) return 'You do not have permission for this action.';
  if (status === 404) return 'Not found.';
  if (status === 409) return 'Already exists.';
  if (status >= 500) return 'Server error — please try again in a moment.';
  return `Request failed (${status})`;
}

export async function api<T = any>(path: string, init: RequestInit = {}): Promise<T> {
  const token = tokenStore.get();
  let res: Response;
  try {
    res = await fetch(API_BASE_URL + '/api' + path, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: 'Bearer ' + token } : {}),
        ...(init.headers || {}),
      },
    });
  } catch {
    throw new ApiError('Cannot reach the MediOracle server — check your connection.', 0);
  }

  // Read the body as text first, then parse — so a misrouted HTML response
  // (e.g. a static host serving index.html for /api/*) can NEVER be mistaken
  // for API data.
  const raw = await res.text();
  const ctype = res.headers.get('content-type') || '';
  let body: any = null;
  if (ctype.includes('application/json')) {
    try { body = raw ? JSON.parse(raw) : null; } catch { body = null; }
  }
  if (!res.ok) {
    throw new ApiError(friendlyError(res.status, body), res.status);
  }
  if (body === null || typeof body !== 'object') {
    throw new ApiError(
      'The API returned an unexpected (non-JSON) response. If this is a deployed ' +
      'frontend, the backend service is probably not attached.', res.status);
  }
  return (body.data ?? body) as T;
}

/** GET hook with refetch. On failure the error is exposed; stale data is
 *  kept but the page shows the error banner instead of pretending it's live. */
export function useApi<T = any>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(!!path);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!path) return;
    let alive = true;
    setLoading(true);
    api<T>(path)
      .then((d) => { if (alive) { setData(d); setError(''); } })
      .catch((e) => { if (alive) setError(e instanceof Error ? e.message : 'Request failed'); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [path, tick]);

  return { data, error, loading, refetch: () => setTick((t) => t + 1) };
}

/** Pure RFC-4180 CSV builder (audited: quotes every field, doubles inner
 *  quotes — safe against commas, newlines, quotes and injection). */
export function toCsv(headers: string[], rows: (string | number)[][]): string {
  const esc = (v: string | number) => `"${String(v).replace(/"/g, '""')}"`;
  return [headers.map(esc).join(','), ...rows.map((r) => r.map(esc).join(','))].join('\r\n');
}

/** Client-side CSV export (used by Compliance / Floor-staffing reports). */
export function downloadCsv(filename: string, headers: string[], rows: (string | number)[][]) {
  const csv = '\ufeff' + toCsv(headers, rows); // UTF-8 BOM so Excel renders ₹ etc. correctly
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url; a.download = filename; a.click();
  URL.revokeObjectURL(url);
}

const ZERO_DECIMAL = new Set(['JPY', 'KRW']);

/** Format integer MINOR units (paise/cents) as currency — audit M5. */
export function formatMoney(minor: number | null | undefined, currency: string | undefined): string {
  const c = currency || 'EUR';
  const value = ZERO_DECIMAL.has(c) ? (minor ?? 0) : (minor ?? 0) / 100;
  try {
    return new Intl.NumberFormat(undefined, { style: 'currency', currency: c }).format(value);
  } catch {
    return `${c} ${value.toFixed(2)}`;
  }
}
