'use client';

import { useEffect } from 'react';
import { getApiBaseUrl } from '@/lib/api';

function getAnyAuthToken(): string | null {
  if (typeof window === 'undefined') return null;
  return (
    localStorage.getItem('token') ||
    localStorage.getItem('teacher_token') ||
    localStorage.getItem('hod_token') ||
    localStorage.getItem('admin_token') ||
    localStorage.getItem('student_token') ||
    localStorage.getItem('access_token')
  );
}

export default function LiveSyncBootstrap() {
  useEffect(() => {
    if (typeof window === 'undefined') return;

    // 1. Register Network-First PWA Service Worker with instant code update activation
    let swReg: ServiceWorkerRegistration | null = null;
    let reloaded = false;
    const hadController = Boolean(navigator.serviceWorker?.controller);

    const onControllerChange = () => {
      if (hadController && !reloaded) {
        reloaded = true;
        window.location.reload();
      }
    };

    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.addEventListener('controllerchange', onControllerChange);
      navigator.serviceWorker
        .register('/sw.js', { updateViaCache: 'none' })
        .then((reg) => {
          swReg = reg;
          reg.update().catch(() => {});
        })
        .catch(() => {});
    }

    // 2. Global WebSocket Live-Sync + HTTP version reconciliation fallback
    let ws: WebSocket | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let versionPollTimer: ReturnType<typeof setInterval> | null = null;
    let stopped = false;
    let backoffMs = 1500;
    let lastKnownVersion = 0;

    const dispatchLiveDomains = (domains: string[], version?: number) => {
      if (typeof version === 'number') {
        if (version <= lastKnownVersion) return;
        lastKnownVersion = version;
      }
      window.dispatchEvent(
        new CustomEvent('campus-live-update', {
          detail: { domains: domains.length ? domains : ['*'], version, ts: Date.now() },
        })
      );
    };

    const pollLiveVersion = async () => {
      if (stopped || document.visibilityState === 'hidden') return;
      try {
        const res = await fetch(`${getApiBaseUrl()}/live/version`, {
          cache: 'no-store',
          headers: { 'ngrok-skip-browser-warning': 'true' },
        });
        if (!res.ok) return;
        const data = await res.json();
        if (typeof data.version === 'number') {
          if (lastKnownVersion === 0) {
            lastKnownVersion = data.version;
          } else if (data.version > lastKnownVersion) {
            dispatchLiveDomains(Array.isArray(data.domains) ? data.domains : ['*'], data.version);
          }
        }
      } catch {
        // Ignore transient offline polls
      }
    };

    const connectWs = () => {
      if (stopped) return;
      const token = getAnyAuthToken();
      if (!token) return;

      const httpBase = getApiBaseUrl().replace(/\/+$/, '');
      const wsBase = httpBase.replace(/^https:\/\//i, 'wss://').replace(/^http:\/\//i, 'ws://');

      try {
        ws = new WebSocket(`${wsBase}/ws/live?token=${encodeURIComponent(token)}`);
      } catch {
        return;
      }

      ws.onopen = () => {
        backoffMs = 1500;
        if (pingTimer) clearInterval(pingTimer);
        pingTimer = setInterval(() => {
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: 'PING' }));
          }
        }, 25000);
      };

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.type === 'LIVE_CONNECTED') {
            if (typeof msg.version === 'number') {
              if (lastKnownVersion > 0 && msg.version > lastKnownVersion) {
                dispatchLiveDomains(msg.data?.domains || ['*'], msg.version);
              } else {
                lastKnownVersion = msg.version;
              }
            }
          } else if (msg.type === 'DATA_CHANGED') {
            dispatchLiveDomains(msg.data?.domains || ['*'], msg.version);
          }
        } catch {
          // Ignore malformed frame
        }
      };

      ws.onclose = () => {
        if (pingTimer) {
          clearInterval(pingTimer);
          pingTimer = null;
        }
        ws = null;
        if (!stopped && getAnyAuthToken()) {
          const delay = backoffMs;
          backoffMs = Math.min(backoffMs * 2, 15000);
          reconnectTimer = setTimeout(connectWs, delay);
        }
      };

      ws.onerror = () => {
        try {
          ws?.close();
        } catch {}
      };
    };

    connectWs();
    versionPollTimer = setInterval(() => {
      if (!ws || ws.readyState !== WebSocket.OPEN) {
        pollLiveVersion();
        if (getAnyAuthToken() && !reconnectTimer) {
          connectWs();
        }
      }
    }, 10000);

    const onFocusOrVisible = () => {
      if (document.visibilityState === 'visible') {
        swReg?.update().catch(() => {});
        pollLiveVersion();
        if (!ws || ws.readyState !== WebSocket.OPEN) {
          connectWs();
        }
      }
    };

    const onStorage = () => {
      if (!ws && getAnyAuthToken()) connectWs();
    };

    window.addEventListener('focus', onFocusOrVisible);
    document.addEventListener('visibilitychange', onFocusOrVisible);
    window.addEventListener('storage', onStorage);

    return () => {
      stopped = true;
      if (pingTimer) clearInterval(pingTimer);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (versionPollTimer) clearInterval(versionPollTimer);
      if ('serviceWorker' in navigator) {
        navigator.serviceWorker.removeEventListener('controllerchange', onControllerChange);
      }
      window.removeEventListener('focus', onFocusOrVisible);
      document.removeEventListener('visibilitychange', onFocusOrVisible);
      window.removeEventListener('storage', onStorage);
      try {
        ws?.close();
      } catch {}
    };
  }, []);

  return null;
}
