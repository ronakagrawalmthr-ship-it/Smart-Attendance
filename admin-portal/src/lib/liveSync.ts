'use client';

import { useEffect, useRef } from 'react';

export type LiveDomain =
  | 'attendance'
  | 'sessions'
  | 'timetable'
  | 'grievances'
  | 'calendar'
  | 'operations'
  | 'directory'
  | 'departments'
  | 'students'
  | 'faculty'
  | 'settings'
  | 'notifications'
  | '*';

export interface LiveUpdateDetail {
  domains: string[];
  version?: number;
  ts?: number;
}

/**
 * Automatically invokes refreshFn whenever the backend broadcasts a live DB commit
 * affecting any of the subscribed domains (with a 250ms debounce).
 */
export function useLiveSyncRefresh(refreshFn: () => void, domains?: LiveDomain[]) {
  const fnRef = useRef(refreshFn);
  useEffect(() => {
    fnRef.current = refreshFn;
  });

  const domainsKey = domains && domains.length > 0 ? domains.join(',') : '*';

  useEffect(() => {
    if (typeof window === 'undefined') return;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const allowed = domainsKey === '*' ? null : new Set(domainsKey.split(','));

    const scheduleRefresh = () => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => {
        fnRef.current();
      }, 250);
    };

    const onLiveUpdate = (event: Event) => {
      const detail = (event as CustomEvent<LiveUpdateDetail>).detail;
      const incoming = detail?.domains || ['*'];
      if (!allowed || incoming.includes('*') || incoming.some((d) => allowed.has(d))) {
        scheduleRefresh();
      }
    };

    let lastVisibleRefresh = Date.now();
    const onVisibility = () => {
      if (document.visibilityState === 'visible' && Date.now() - lastVisibleRefresh > 8000) {
        lastVisibleRefresh = Date.now();
        scheduleRefresh();
      }
    };

    window.addEventListener('campus-live-update', onLiveUpdate);
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      if (timer) clearTimeout(timer);
      window.removeEventListener('campus-live-update', onLiveUpdate);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [domainsKey]);
}
