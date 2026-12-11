'use client';

import React, { useEffect, useRef, useState } from 'react';
import {
  RotateCcw,
  Trash2,
  Search,
  RefreshCw,
  Clock,
  CheckCircle2,
  AlertTriangle,
  Users,
  Calendar,
  BookOpen,
  Building2,
  FileCheck2,
  GraduationCap,
  ShieldAlert,
} from 'lucide-react';
import { API_BASE_URL, authFetchWithRetry } from '@/lib/api';
import { useLiveSyncRefresh } from '@/lib/liveSync';

interface TrashItem {
  id: number;
  trash_id: number;
  entity_type: string;
  entity_id: string | null;
  title: string;
  subtitle: string | null;
  department: string | null;
  deleted_by_name: string | null;
  deleted_at: string;
  expires_at: string;
  days_remaining: number;
}

const ENTITY_META: Record<string, { label: string; badge: string; icon: any }> = {
  student: { label: 'Student', badge: 'bg-blue-50 text-blue-700 border-blue-200', icon: Users },
  teacher: { label: 'Faculty', badge: 'bg-indigo-50 text-indigo-700 border-indigo-200', icon: GraduationCap },
  hod: { label: 'HOD', badge: 'bg-purple-50 text-purple-700 border-purple-200', icon: ShieldAlert },
  timetable_slot: { label: 'Timetable Slot', badge: 'bg-teal-50 text-teal-700 border-teal-200', icon: Clock },
  subject: { label: 'Subject', badge: 'bg-emerald-50 text-emerald-700 border-emerald-200', icon: BookOpen },
  department: { label: 'Department', badge: 'bg-stone-100 text-stone-800 border-stone-300', icon: Building2 },
  holiday: { label: 'Holiday', badge: 'bg-amber-50 text-amber-800 border-amber-200', icon: Calendar },
  grievance_decision: { label: 'Grievance Action', badge: 'bg-rose-50 text-rose-700 border-rose-200', icon: FileCheck2 },
};

const CATEGORIES = [
  { key: 'all', label: 'All Items' },
  { key: 'student', label: 'Students' },
  { key: 'teacher', label: 'Faculty' },
  { key: 'timetable_slot', label: 'Timetable' },
  { key: 'subject', label: 'Subjects' },
  { key: 'holiday', label: 'Holidays' },
  { key: 'grievance_decision', label: 'Grievances' },
];

export default function RecoveryBinView() {
  const [items, setItems] = useState<TrashItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [filterType, setFilterType] = useState(() => {
    if (typeof window !== 'undefined') {
      const cat = new URLSearchParams(window.location.search).get('category');
      if (cat && CATEGORIES.some(c => c.key === cat)) return cat;
    }
    return 'all';
  });
  const [search, setSearch] = useState('');
  const [busyId, setBusyId] = useState<number | null>(null);
  const [confirmPurgeId, setConfirmPurgeId] = useState<number | null>(null);
  const [notice, setNotice] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const noticeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const showNotice = (type: 'success' | 'error', text: string) => {
    setNotice({ type, text });
    if (noticeTimerRef.current) clearTimeout(noticeTimerRef.current);
    noticeTimerRef.current = setTimeout(() => setNotice(null), 4500);
  };

  useEffect(() => {
    return () => {
      if (noticeTimerRef.current) clearTimeout(noticeTimerRef.current);
    };
  }, []);

  const fetchVault = async (signal?: AbortSignal) => {
    try {
      setLoading(true);
      const params = new URLSearchParams();
      if (filterType !== 'all') params.set('entity_type', filterType);
      if (search.trim()) params.set('search', search.trim());
      const res = await authFetchWithRetry(`${API_BASE_URL}/management/trash?${params.toString()}`, { signal });
      if (signal?.aborted) return;
      if (res.ok) {
        const data = await res.json();
        setItems(Array.isArray(data.items) ? data.items : []);
      } else {
        const err = await res.json().catch(() => ({}));
        showNotice('error', err.detail || 'Could not load 7-day Recovery Bin.');
      }
    } catch (e) {
      if ((e as Error)?.name !== 'AbortError') {
        showNotice('error', 'Network error loading Recovery Bin.');
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  };

  useEffect(() => {
    const controller = new AbortController();
    const t = setTimeout(() => fetchVault(controller.signal), 180);
    return () => {
      clearTimeout(t);
      controller.abort();
    };
  }, [filterType, search]);

  useLiveSyncRefresh(() => {
    fetchVault();
  }, ['*']);

  const handleRestore = async (item: TrashItem) => {
    if (busyId !== null) return;
    setBusyId(item.trash_id);
    try {
      const res = await authFetchWithRetry(`${API_BASE_URL}/management/trash/${item.trash_id}/restore`, {
        method: 'POST',
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        showNotice('success', data.message || `Restored "${item.title}" cleanly.`);
        setItems(prev => prev.filter(x => x.trash_id !== item.trash_id));
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('campus-live-update', { detail: { domains: ['*'] } }));
        }
      } else {
        showNotice('error', data.detail || 'Failed to restore item.');
      }
    } catch {
      showNotice('error', 'Network error during restore.');
    } finally {
      setBusyId(null);
    }
  };

  const handlePurge = async (item: TrashItem) => {
    if (busyId !== null) return;
    setBusyId(item.trash_id);
    try {
      const res = await authFetchWithRetry(`${API_BASE_URL}/management/trash/${item.trash_id}`, {
        method: 'DELETE',
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        showNotice('success', data.message || `Permanently removed "${item.title}".`);
        setConfirmPurgeId(null);
        setItems(prev => prev.filter(x => x.trash_id !== item.trash_id));
      } else {
        showNotice('error', data.detail || 'Failed to delete permanently.');
      }
    } catch {
      showNotice('error', 'Network error removing item.');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <header className="rounded-3xl bg-white/90 border border-stone-200/80 p-6 sm:p-7 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="p-2 rounded-xl bg-amber-50 border border-amber-200 text-amber-700">
              <RotateCcw className="h-5 w-5" />
            </span>
            <h1 className="text-xl sm:text-2xl font-extrabold text-stone-900 tracking-tight">
              7-Day Recovery Bin
            </h1>
            <span className="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200">
              Auto-Purged After 7 Days
            </span>
          </div>
          <p className="text-xs text-stone-500 max-w-2xl">
            Deleted students, faculty, timetable slots, holidays, subjects, departments, and rejected/resolved grievance decisions stay recoverable here for 7 days. Click <strong>Restore</strong> once to return an item to its exact original place.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void fetchVault()}
          disabled={loading}
          className="px-4 py-2.5 rounded-2xl bg-stone-900 hover:bg-stone-800 text-white text-xs font-bold flex items-center space-x-2 shadow-xs transition shrink-0 cursor-pointer self-start sm:self-auto"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span>Refresh Vault ({items.length})</span>
        </button>
      </header>

      {notice && (
        <div
          className={`p-4 rounded-2xl border text-xs font-semibold flex items-center space-x-2.5 shadow-sm ${
            notice.type === 'error'
              ? 'bg-rose-50 border-rose-200 text-rose-800'
              : 'bg-emerald-50 border-emerald-200 text-emerald-800'
          }`}
        >
          {notice.type === 'error' ? (
            <AlertTriangle className="h-4 w-4 text-rose-600 shrink-0" />
          ) : (
            <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0" />
          )}
          <span>{notice.text}</span>
        </div>
      )}

      {/* Search + Category Pills */}
      <div className="rounded-3xl bg-white/90 border border-stone-200/80 p-4 sm:p-5 shadow-xs space-y-4">
        <div className="flex flex-col md:flex-row gap-3 items-stretch md:items-center justify-between">
          <div className="relative flex-1 max-w-md">
            <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-stone-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search deleted student, subject, slot, ticket..."
              className="w-full pl-10 pr-4 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-xs font-medium text-stone-900 placeholder-stone-400 focus:outline-none focus:bg-white focus:border-stone-400"
            />
          </div>

          <div className="flex flex-wrap gap-1.5">
            {CATEGORIES.map((c) => (
              <button
                key={c.key}
                type="button"
                onClick={() => setFilterType(c.key)}
                className={`px-3 py-1.5 rounded-xl text-xs font-bold transition cursor-pointer ${
                  filterType === c.key
                    ? 'bg-stone-900 text-white shadow-2xs'
                    : 'bg-stone-100 text-stone-600 hover:bg-stone-200 hover:text-stone-900'
                }`}
              >
                {c.label}
              </button>
            ))}
          </div>
        </div>

        {/* Vault Items */}
        {loading && items.length === 0 ? (
          <div className="py-12 text-center text-xs text-stone-400 flex flex-col items-center space-y-2">
            <RefreshCw className="h-6 w-6 animate-spin text-stone-400" />
            <span>Loading 7-day Recovery Bin...</span>
          </div>
        ) : items.length === 0 ? (
          <div className="py-12 text-center rounded-2xl bg-stone-50/70 border border-dashed border-stone-200 space-y-2">
            <RotateCcw className="h-8 w-8 text-stone-300 mx-auto" />
            <h3 className="text-sm font-bold text-stone-700">Recovery Bin is Empty</h3>
            <p className="text-xs text-stone-500 max-w-md mx-auto">
              Nothing deleted or rejected in the past 7 days matches this filter. Whenever an item is deleted or a grievance decision is recorded, a 7-day restore snapshot appears here automatically.
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {items.map((item) => {
              const meta = ENTITY_META[item.entity_type] || {
                label: item.entity_type,
                badge: 'bg-stone-100 text-stone-700 border-stone-200',
                icon: Clock,
              };
              const Icon = meta.icon;
              const isBusy = busyId === item.trash_id;
              const isUrgent = item.days_remaining <= 2;

              return (
                <div
                  key={item.trash_id}
                  className="rounded-2xl bg-stone-50/70 hover:bg-white border border-stone-200/80 p-4 flex flex-col lg:flex-row lg:items-center justify-between gap-4 transition shadow-2xs"
                >
                  <div className="flex items-start space-x-3.5 min-w-0">
                    <div className="h-10 w-10 rounded-2xl bg-white border border-stone-200 flex items-center justify-center shrink-0 text-stone-700 shadow-2xs">
                      <Icon className="h-4 w-4" />
                    </div>
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className={`text-[10px] font-bold uppercase px-2 py-0.5 rounded-full border ${meta.badge}`}>
                          {meta.label}
                        </span>
                        <span
                          className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${
                            isUrgent
                              ? 'bg-rose-50 text-rose-700 border-rose-200'
                              : 'bg-amber-50 text-amber-800 border-amber-200'
                          }`}
                        >
                          {item.days_remaining} {item.days_remaining === 1 ? 'day' : 'days'} left
                        </span>
                        {item.department && (
                          <span className="text-[10px] font-semibold text-stone-500 bg-stone-100 px-2 py-0.5 rounded-full">
                            {item.department}
                          </span>
                        )}
                      </div>
                      <h3 className="text-sm font-extrabold text-stone-900 truncate">{item.title}</h3>
                      {item.subtitle && (
                        <p className="text-xs text-stone-600 truncate">{item.subtitle}</p>
                      )}
                      <p className="text-[11px] text-stone-400">
                        Removed by <strong className="text-stone-600">{item.deleted_by_name || 'Staff'}</strong> • {item.deleted_at}
                      </p>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0 self-end lg:self-center">
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleRestore(item)}
                      className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-bold flex items-center space-x-1.5 shadow-xs transition cursor-pointer"
                    >
                      {isBusy ? <RefreshCw className="h-3.5 w-3.5 animate-spin" /> : <RotateCcw className="h-3.5 w-3.5" />}
                      <span>One-Click Restore</span>
                    </button>

                    {confirmPurgeId === item.trash_id ? (
                      <div className="flex items-center space-x-1.5">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handlePurge(item)}
                          className="px-3 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold cursor-pointer"
                        >
                          Confirm Purge
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmPurgeId(null)}
                          className="px-2.5 py-2 rounded-xl bg-stone-200 text-stone-700 text-xs font-bold cursor-pointer"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => setConfirmPurgeId(item.trash_id)}
                        className="px-3 py-2 rounded-xl bg-white hover:bg-rose-50 border border-stone-200 hover:border-rose-200 text-stone-500 hover:text-rose-700 text-xs font-bold flex items-center space-x-1 transition cursor-pointer"
                        title="Delete permanently right now"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        <span>Purge</span>
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
