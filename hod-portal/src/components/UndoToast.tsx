'use client';

import React, { useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { RotateCcw, X, CheckCircle2, RefreshCw } from 'lucide-react';
import { API_BASE_URL, authFetch } from '@/lib/api';

export interface UndoToastItem {
  trashId: number;
  label: string;
  sublabel?: string;
}

interface UndoToastProps {
  item: UndoToastItem | null;
  onDismiss: () => void;
  onRestored: (message: string) => void;
  onError?: (message: string) => void;
  recoveryHref?: string;
}

export default function UndoToast({
  item,
  onDismiss,
  onRestored,
  onError,
  recoveryHref = '/recovery',
}: UndoToastProps) {
  const [restoring, setRestoring] = useState(false);
  const [paused, setPaused] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const onDismissRef = useRef(onDismiss);

  useEffect(() => {
    onDismissRef.current = onDismiss;
  }, [onDismiss]);

  const [prevTrashId, setPrevTrashId] = useState<number | null | undefined>(item?.trashId);
  if (item?.trashId !== prevTrashId) {
    setPrevTrashId(item?.trashId);
    setPaused(false);
  }

  useEffect(() => {
    if (!item || paused || restoring) return;
    timerRef.current = setTimeout(() => {
      onDismissRef.current();
    }, 8000);
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, [item?.trashId, paused, restoring]);

  if (!item) return null;

  const handleUndo = async () => {
    if (restoring) return;
    setRestoring(true);
    try {
      const res = await authFetch(`${API_BASE_URL}/management/trash/${item.trashId}/restore`, {
        method: 'POST',
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('campus-live-update', { detail: { domains: ['*'] } }));
        }
        onRestored(data.message || `Restored "${item.label}"!`);
        onDismiss();
      } else {
        onError?.(data.detail || 'Could not restore item.');
      }
    } catch {
      onError?.('Network error while restoring item.');
    } finally {
      setRestoring(false);
    }
  };

  return (
    <div
      role="status"
      aria-live="polite"
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
      className="fixed bottom-[calc(4.75rem+env(safe-area-inset-bottom))] md:bottom-6 left-1/2 -translate-x-1/2 z-[99999] w-[calc(100vw-1.5rem)] max-w-md"
    >
      <div className="bg-stone-900/95 text-white backdrop-blur-xl border border-white/15 rounded-2xl shadow-2xl px-4 py-3 flex items-center justify-between gap-3">
        <div className="flex items-center space-x-2.5 min-w-0">
          <CheckCircle2 className="h-4 w-4 text-amber-400 shrink-0" />
          <div className="min-w-0">
            <p className="text-xs font-bold truncate">{item.label}</p>
            <p className="text-[10px] text-stone-400 truncate">
              {item.sublabel || 'Saved in Recovery Bin for 7 days'}
            </p>
          </div>
        </div>
        <div className="flex items-center space-x-1.5 shrink-0">
          <button
            type="button"
            disabled={restoring}
            onClick={handleUndo}
            className="px-3 py-1.5 rounded-xl bg-amber-400 hover:bg-amber-300 text-stone-950 font-black text-xs transition flex items-center space-x-1 shadow-xs cursor-pointer disabled:opacity-50"
          >
            {restoring ? <RefreshCw className="h-3 w-3 animate-spin" /> : <RotateCcw className="h-3 w-3" />}
            <span>{restoring ? 'Undoing...' : 'Undo'}</span>
          </button>
          <Link
            href={recoveryHref}
            className="hidden sm:inline-flex px-2.5 py-1.5 rounded-xl bg-white/10 hover:bg-white/20 text-[11px] font-semibold text-stone-200 transition"
          >
            Bin
          </Link>
          <button
            type="button"
            onClick={onDismiss}
            aria-label="Dismiss notification"
            className="p-1.5 rounded-xl text-stone-400 hover:text-white hover:bg-white/10 transition cursor-pointer"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
