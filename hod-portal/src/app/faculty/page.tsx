'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import { 
  Users, 
  BookOpen, 
  ArrowLeft, 
  Clock, 
  CheckCircle2, 
  Laptop, 
  RefreshCw,
  Eye
} from 'lucide-react';
import { API_BASE_URL, authFetch } from '@/lib/api';
import { useLiveSyncRefresh } from '@/lib/liveSync';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';

export default function FacultyLecturesPage() {
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [sessions, setSessions] = useState<any[]>([]);

  const fetchLectures = async () => {
    try {
      setLoading(true);
      setFetchError(null);
      const branch = (typeof window !== 'undefined' && localStorage.getItem('hod_department')) || '';
      const url = branch 
        ? `${API_BASE_URL}/management/department/faculty-lectures?branch=${encodeURIComponent(branch)}`
        : `${API_BASE_URL}/management/department/faculty-lectures`;
      const res = await authFetch(url);
      if (res.ok) {
        const data = await res.json();
        if (data.sessions && Array.isArray(data.sessions)) {
          setSessions(data.sessions);
        }
      } else {
        const err = await res.json().catch(() => ({}));
        setFetchError(err?.detail || `Failed to load faculty sessions (HTTP ${res.status}).`);
      }
    } catch {
      setFetchError('Network error while fetching faculty lecture feed.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- mount data fetch; state updates after await
    fetchLectures();
  }, []);

  useLiveSyncRefresh(() => {
    fetchLectures();
  }, ['timetable', 'sessions', 'faculty', 'operations']);

  const liveCount = sessions.filter(s => s.status && s.status.includes('In Progress')).length;

  return (
    <AppleDeluxeShell>
      <div className="w-full space-y-6">
      <div className="flex items-center justify-between">
        <Link 
          href="/dashboard"
          className="inline-flex items-center space-x-2 text-xs font-semibold text-stone-500 hover:text-stone-900 transition"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Back to Department Overview</span>
        </Link>
        <button 
          onClick={fetchLectures}
          className="inline-flex items-center space-x-1.5 text-xs text-stone-600 hover:text-stone-900 px-3.5 py-1.5 rounded-full bg-white border border-stone-200 shadow-sm transition"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin text-cyan-600' : ''}`} />
          <span>Refresh Sessions</span>
        </button>
      </div>

      <header className="rounded-3xl bg-white/85 border border-stone-200/80 p-6 sm:p-8 backdrop-blur-xl shadow-sm flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
        <div>
          <div className="flex items-center space-x-2">
            <h1 className="text-2xl font-extrabold text-stone-900 tracking-tight">Faculty & Lecture Tracker</h1>
          </div>
          <p className="text-xs text-stone-500 mt-1 font-medium">
            Real-time status of ongoing lectures, classroom tablet scanners, and faculty submission checkpoints.
          </p>
        </div>

        <div className="flex items-center space-x-2">
          <span className="inline-flex items-center space-x-1.5 text-xs text-emerald-800 font-bold px-3.5 py-1.5 rounded-full bg-emerald-100 border border-emerald-200 shadow-sm">
            <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
            <span>{liveCount > 0 ? `${liveCount} Sessions Live Now` : 'No Active Sessions'}</span>
          </span>
        </div>
      </header>

      {/* Classroom Session Cards */}
      {fetchError && (
        <div className="p-4 rounded-2xl bg-rose-50 border border-rose-200 text-rose-800 text-xs font-semibold flex items-center justify-between gap-3">
          <span>{fetchError}</span>
          <button
            type="button"
            onClick={fetchLectures}
            className="px-3 py-1 rounded-xl bg-rose-600 text-white font-bold hover:bg-rose-700 transition cursor-pointer shrink-0"
          >
            Retry
          </button>
        </div>
      )}
      {sessions.length === 0 ? (
        <div className="rounded-3xl bg-white/85 border border-stone-200/80 p-12 text-center backdrop-blur-xl shadow-sm text-stone-400 text-sm">
          No faculty lectures are currently active or logged for this department.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          {sessions.map((s) => {
            const totalVal = s.total || 1;
            const scannedVal = s.scanned ?? 0;
            const progressPct = Math.min(100, Math.round((scannedVal / totalVal) * 100));

            return (
              <div key={s.id} className="rounded-3xl bg-white/85 border border-stone-200/80 p-6 backdrop-blur-xl shadow-sm space-y-4 transition hover:shadow-md">
                <div className="flex justify-between items-start">
                  <div>
                    <span className="text-[10px] font-mono font-bold text-sky-800 px-2.5 py-1 rounded-full bg-sky-100 border border-sky-200">
                      {s.semester || 'Semester'}
                    </span>
                    <h3 className="text-base font-extrabold text-stone-900 mt-2">{s.subject || 'Subject'}</h3>
                    <p className="text-xs text-stone-500 font-medium">{s.faculty || 'Faculty Member'} • {s.room || 'Room'}</p>
                  </div>

                  <span className={`text-[10px] font-bold px-2.5 py-0.5 rounded-full border ${
                    s.status && s.status.includes('In Progress')
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : s.status && s.status.includes('Committed')
                      ? 'bg-sky-50 text-sky-800 border-sky-200'
                      : 'bg-stone-100 text-stone-600 border-stone-200'
                  }`}>
                    {s.status || 'Scheduled'}
                  </span>
                </div>

                <div className="p-4 rounded-2xl bg-stone-50/80 border border-stone-200/80 flex items-center justify-between">
                  <div>
                    <span className="text-[11px] text-stone-500 block font-medium">Class Attendance Progress</span>
                    <span className="text-lg font-extrabold text-stone-900">
                      {s.scanned ?? 0}{' '}
                      <span className="text-xs text-stone-400 font-normal">/ {s.total ?? 0} Verified</span>
                    </span>
                  </div>
                  <div className="text-right">
                    <span className="text-[11px] text-stone-500 block font-medium">Scheduled Time</span>
                    <span className="text-xs font-mono text-stone-700 font-semibold">{s.startTime || '--:--'}</span>
                  </div>
                </div>

                <div className="w-full bg-stone-100 h-2 rounded-full overflow-hidden">
                  <div 
                    className="h-full rounded-full bg-sky-500 transition-all duration-500"
                    style={{ width: `${progressPct}%` }}
                  />
                </div>

                <div className="pt-1 flex justify-end">
                  <Link
                    href="/classes"
                    className="inline-flex items-center space-x-1.5 px-3.5 py-1.5 rounded-full bg-stone-100 hover:bg-stone-200 text-stone-700 hover:text-stone-900 text-xs font-bold border border-stone-200 transition"
                  >
                    <Eye className="h-3.5 w-3.5 text-sky-600" />
                    <span>Inspect Class Ledger</span>
                  </Link>
                </div>
              </div>
            );
          })}
        </div>
      )}
      </div>
    </AppleDeluxeShell>
  );
}
