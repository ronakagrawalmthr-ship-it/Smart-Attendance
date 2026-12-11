// API Client for Student Portal
export const VERCEL_PORTAL_URLS: Record<number, string> = {
  3000: 'https://web-frontend-five-gray.vercel.app',
  3001: 'https://admin-portal-eta-lilac.vercel.app',
  3002: 'https://student-portal-one-ruby.vercel.app',
  3003: 'https://hod-portal.vercel.app',
};

export const CLOUD_BACKEND_URL = 'https://smart-attendance-api-o49f.onrender.com';

function isStaleOrLocalUrl(url?: string | null): boolean {
  if (!url) return true;
  const u = url.toLowerCase();
  return u.includes('localhost') || u.includes('127.0.0.1') || u.includes('ngrok');
}

function isPrivateOrLocalHost(host: string): boolean {
  if (!host) return false;
  const h = host.toLowerCase();
  if (h === 'localhost' || h === '127.0.0.1' || h === '::1' || h.endsWith('.local')) return true;
  if (h.startsWith('192.168.') || h.startsWith('10.') || h.startsWith('100.')) return true;
  const m172 = /^172\.(\d+)\./.exec(h);
  if (m172) {
    const oct = Number(m172[1]);
    if (oct >= 16 && oct <= 31) return true;
  }
  return false;
}

let _warmedUp = false;
export function warmUpCloudBackend(): void {
  if (_warmedUp || typeof window === 'undefined') return;
  const base = getApiBaseUrl();
  if (!base.includes('onrender.com')) return;
  _warmedUp = true;
  fetch(`${base}/health`, { method: 'GET', mode: 'cors' }).catch(() => { });
}

export function getApiBaseUrl(): string {
  const envUrl = process.env.NEXT_PUBLIC_API_URL?.trim().replace(/\/+$/, '');

  if (typeof window !== 'undefined') {
    const host = window.location.hostname || '';
    const protocol = window.location.protocol || 'http:';
    const isLocalOrigin = isPrivateOrLocalHost(host);
    const isCloudOrigin = host.includes('vercel.app') || !isLocalOrigin;

    if (isCloudOrigin) {
      const customHost =
        localStorage.getItem('api_base_url') ||
        localStorage.getItem('custom_backend_url') ||
        localStorage.getItem('api_host');
      if (customHost && !isStaleOrLocalUrl(customHost)) {
        return customHost.trim().replace(/\/+$/, '');
      }
      if (envUrl && !isStaleOrLocalUrl(envUrl)) {
        return envUrl;
      }
      return CLOUD_BACKEND_URL;
    }

    const customHost =
      localStorage.getItem('api_base_url') ||
      localStorage.getItem('custom_backend_url') ||
      localStorage.getItem('api_host');
    if (customHost && customHost.trim()) {
      const cleaned = customHost.trim().replace(/\/+$/, '');
      if (!(host !== 'localhost' && host !== '127.0.0.1' && isStaleOrLocalUrl(cleaned))) {
        return cleaned;
      }
    }
    const settingsStr = localStorage.getItem('global_system_settings');
    if (settingsStr) {
      try {
        const parsed = JSON.parse(settingsStr);
        if (parsed.api_host && parsed.api_host.trim()) {
          const cleaned = parsed.api_host.trim().replace(/\/+$/, '');
          if (!(host !== 'localhost' && host !== '127.0.0.1' && isStaleOrLocalUrl(cleaned))) {
            return cleaned;
          }
        }
      } catch { }
    }

    if (host && host !== 'localhost' && host !== '127.0.0.1') {
      if (envUrl && !isStaleOrLocalUrl(envUrl)) return envUrl;
      return `${protocol}//${host}:8000`;
    }
    if (envUrl) return envUrl;
    return 'http://localhost:8000';
  }

  if (envUrl && !isStaleOrLocalUrl(envUrl)) return envUrl;
  if (process.env.VERCEL === '1' || process.env.NEXT_PUBLIC_VERCEL_ENV) {
    return CLOUD_BACKEND_URL;
  }
  return envUrl || CLOUD_BACKEND_URL;
}

if (typeof window !== 'undefined') {
  setTimeout(() => warmUpCloudBackend(), 50);
}

export const API_BASE_URL = getApiBaseUrl();

export function getPortalUrl(port: number, path: string = ''): string {
  // If explicitly configured in environment
  if (port === 3000 && process.env.NEXT_PUBLIC_WEB_URL) return `${process.env.NEXT_PUBLIC_WEB_URL}${path}`;
  if (port === 3001 && process.env.NEXT_PUBLIC_ADMIN_URL) return `${process.env.NEXT_PUBLIC_ADMIN_URL}${path}`;
  if (port === 3002 && process.env.NEXT_PUBLIC_STUDENT_URL) return `${process.env.NEXT_PUBLIC_STUDENT_URL}${path}`;
  if (port === 3003 && process.env.NEXT_PUBLIC_HOD_URL) return `${process.env.NEXT_PUBLIC_HOD_URL}${path}`;

  if (typeof window !== 'undefined' && window.location?.hostname) {
    const host = window.location.hostname;
    const protocol = window.location.protocol || 'http:';
    const isLocalOrigin = isPrivateOrLocalHost(host);

    if (port === 8000) {
      return `${getApiBaseUrl()}${path}`;
    }

    if (process.env.NEXT_PUBLIC_USE_LOCAL_PORTALS === 'false' || host.includes('vercel.app') || !isLocalOrigin) {
      if (VERCEL_PORTAL_URLS[port]) {
        return `${VERCEL_PORTAL_URLS[port]}${path}`;
      }
    }

    return `${protocol}//${host}:${port}${path}`;
  }

  if (process.env.VERCEL === '1' || process.env.NEXT_PUBLIC_VERCEL_ENV) {
    if (VERCEL_PORTAL_URLS[port]) {
      return `${VERCEL_PORTAL_URLS[port]}${path}`;
    }
  }
  return `http://localhost:${port}${path}`;
}

export const getAdminPortalUrl = (path: string = '') => getPortalUrl(3001, path);
export const getStudentPortalUrl = (path: string = '') => getPortalUrl(3002, path);
export const getHodPortalUrl = (path: string = '') => getPortalUrl(3003, path);
export const getWebMasterUrl = (path: string = '') => getPortalUrl(3000, path);

export class ApiError extends Error {
  status: number;
  data: unknown;
  constructor(status: number, message: string, data?: unknown) {
    super(message);
    this.status = status;
    this.data = data;
  }
}

export function getValidStudentToken(): string {
  if (typeof window === 'undefined') return '';
  const token = localStorage.getItem('student_token') || localStorage.getItem('token') || localStorage.getItem('access_token');
  if (token && token !== 'undefined' && token !== 'null') {
    return token;
  }
  return '';
}

let _studentRefreshPromise: Promise<string | null> | null = null;

async function refreshStudentSession(): Promise<string | null> {
  if (typeof window === 'undefined') return null;
  if (_studentRefreshPromise) return _studentRefreshPromise;

  _studentRefreshPromise = (async () => {
    const exchange = async (body: Record<string, string>): Promise<string | null> => {
      const res = await fetch(`${getApiBaseUrl()}/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'XMLHttpRequest', 'ngrok-skip-browser-warning': 'true' },
        body: JSON.stringify(body),
      });
      if (!res.ok) return null;
      const data = await res.json();
      return data?.access_token || null;
    };
    try {
      // Preferred: httpOnly refresh cookie set by the backend at login/rotation.
      let accessToken = await exchange({});
      if (!accessToken) {
        // Legacy migration: exchange a stored refresh token once, then drop it.
        const rt = localStorage.getItem('student_refresh_token') || localStorage.getItem('refresh_token');
        if (rt) accessToken = await exchange({ refresh_token: rt });
      }
      localStorage.removeItem('student_refresh_token');
      localStorage.removeItem('refresh_token');
      if (accessToken) {
        localStorage.setItem('student_token', accessToken);
        return accessToken;
      }
      return null;
    } catch {
      return null;
    } finally {
      _studentRefreshPromise = null;
    }
  })();
  return _studentRefreshPromise;
}

export async function authFetch(url: string, options: RequestInit = {}): Promise<Response> {
  const token = getValidStudentToken();
  const headers = new Headers(options.headers || {});
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (!headers.has('ngrok-skip-browser-warning')) {
    headers.set('ngrok-skip-browser-warning', 'true');
  }

  let finalUrl = url.startsWith('http') ? url : `${getApiBaseUrl()}${url}`;
  if (typeof window !== 'undefined' && window.location?.hostname) {
    const h = window.location.hostname;
    if (h.includes('vercel.app')) {
      finalUrl = finalUrl.replace(/^https?:\/\/(localhost|127\.0\.0\.1):8000/i, getApiBaseUrl()).replace(/^https?:\/\/[a-z0-9.-]+\.ngrok-free\.(dev|app)/i, getApiBaseUrl());
    } else if (h !== 'localhost' && h !== '127.0.0.1') {
      finalUrl = finalUrl.replace(/https?:\/\/(localhost|127\.0\.0\.1):8000/g, getApiBaseUrl());
    }
  }

  let response = await fetch(finalUrl, { ...options, headers });
  let response = await fetch(finalUrl, { ...options, credentials: options.credentials ?? 'include', headers });

  if (response.status === 401 && typeof window !== 'undefined' && !finalUrl.includes('/auth/')) {
    const refreshed = await refreshStudentSession();
    if (refreshed) {
      headers.set('Authorization', `Bearer ${refreshed}`);
      response = await fetch(finalUrl, { ...options, headers });
      response = await fetch(finalUrl, { ...options, credentials: options.credentials ?? 'include', headers });
    }
  }

  if (response.status === 401 && typeof window !== 'undefined' && !finalUrl.includes('/auth/')) {
    localStorage.removeItem('student_token');
    localStorage.removeItem('token');
    localStorage.removeItem('access_token');
    localStorage.removeItem('student_refresh_token');
    localStorage.removeItem('refresh_token');
    localStorage.removeItem('student_name');
    localStorage.removeItem('student_roll');
    localStorage.removeItem('student_email');
    localStorage.removeItem('student_branch');
    if (window.location.pathname !== '/' && window.location.pathname !== '/enroll' && window.location.pathname !== '/forgot-password') {
      window.location.href = '/';
    }
  }

  return response;
}

export async function apiClient<T>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const url = endpoint.startsWith('http') ? endpoint : `${getApiBaseUrl()}${endpoint}`;
  const response = await authFetch(url, {
    ...options,
    headers: {
      ...(!(options.body instanceof FormData) ? { 'Content-Type': 'application/json' } : {}),
      ...(options.headers as Record<string, string>),
    }
  });

  if (!response.ok) {
    let errorDetail = `Request failed with status ${response.status}`;
    try {
      const errorJson = await response.json();
      errorDetail = errorJson.detail || errorJson.error || errorDetail;
    } catch {
      // Ignore JSON parse error
    }
    throw new ApiError(response.status, errorDetail);
  }

  return response.json();
}

export interface RetryOptions {
  retries?: number;
  maxRetries?: number;
  backoffMs?: number;
  delayMs?: number;
  retryOnStatus?: number[];
  onRetry?: (attempt: number, error: unknown) => void;
}

export async function authFetchWithRetry(
  url: string,
  options: RequestInit = {},
  retryOptions: RetryOptions = {}
): Promise<Response> {
  const isCloud = getApiBaseUrl().includes('onrender.com');
  const retries = retryOptions.maxRetries ?? retryOptions.retries ?? (isCloud ? 4 : 3);
  const backoffMs = retryOptions.delayMs ?? retryOptions.backoffMs ?? (isCloud ? 1500 : 400);
  const retryOnStatus = retryOptions.retryOnStatus ?? [502, 503, 504];
  const onRetry = retryOptions.onRetry;

  let lastError: unknown = null;
  for (let attempt = 0; attempt <= retries; attempt++) {
    try {
      const timeoutFn = (AbortSignal as unknown as { timeout?: (ms: number) => AbortSignal }).timeout;
      const reqOptions = !options.signal && typeof AbortSignal !== 'undefined' && typeof timeoutFn === 'function'
        ? { ...options, signal: timeoutFn(isCloud ? 25000 : 12000) }
        : options;
      const res = await authFetch(url, reqOptions);
      if (retryOnStatus.includes(res.status) && attempt < retries) {
        const delay = Math.min(8000, backoffMs * Math.pow(1.6, attempt));
        if (onRetry) onRetry(attempt + 1, new Error(`Server returned HTTP ${res.status}`));
        await new Promise(r => setTimeout(r, delay));
        continue;
      }
      return res;
    } catch (err) {
      lastError = err;
      if (attempt < retries) {
        const delay = Math.min(8000, backoffMs * Math.pow(1.6, attempt));
        if (onRetry) onRetry(attempt + 1, err);
        await new Promise(r => setTimeout(r, delay));
      }
    }
  }
  throw lastError || new Error(`Network request failed after ${retries} retries`);
}

export function isNetworkError(error: unknown): boolean {
  if (!error) return false;
  const msg = String((error as { message?: unknown }).message || error).toLowerCase();
  return msg.includes('fetch') || msg.includes('network') || msg.includes('failed') || msg.includes('connection');
}

export function formatApiError(err: unknown): string {
  if (!err) return 'An unexpected error occurred. Please try again.';
  const msg = String((err as { message?: unknown }).message || (err as { detail?: unknown }).detail || err);
  if (isNetworkError(err) || msg.includes('Failed to fetch') || msg.includes('Network request failed') || msg.includes('Load failed')) {
    return 'Campus Server Unreachable: Please ensure the attendance backend service is running or check network connection.';
  }
  return msg;
}


// Indian Standard Time (IST / Asia/Kolkata) Date & Time Utilities
export function getTodayISTString(): string {
  try {
    return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date());
  } catch {
    const d = new Date();
    d.setMinutes(d.getMinutes() + 330);
    return d.toISOString().slice(0, 10);
  }
}

export function formatISTDate(dateInput?: string | Date | null): string {
  if (!dateInput) return '';
  const d = typeof dateInput === 'string' ? new Date(dateInput) : dateInput;
  if (isNaN(d.getTime())) return String(dateInput);
  try {
    return new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      day: '2-digit',
      month: 'short',
      year: 'numeric'
    }).format(d);
  } catch {
    return d.toLocaleDateString();
  }
}

export function formatISTTime(dateInput?: string | Date | null): string {
  if (!dateInput) return '';
  const d = typeof dateInput === 'string' ? new Date(dateInput) : dateInput;
  if (isNaN(d.getTime())) return String(dateInput);
  try {
    return new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      hour: '2-digit',
      minute: '2-digit',
      hour12: true
    }).format(d);
  } catch {
    return d.toLocaleTimeString();
  }
}

export function formatISTDateTime(dateInput?: string | Date | null): string {
  if (!dateInput) return '';
  const d = typeof dateInput === 'string' ? new Date(dateInput) : dateInput;
  if (isNaN(d.getTime())) return String(dateInput);
  try {
    return new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hour12: true
    }).format(d);
  } catch {
    return `${d.toLocaleDateString()} ${d.toLocaleTimeString()}`;
  }
}
