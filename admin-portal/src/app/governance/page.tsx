'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import {
  Calendar,
  Mail,
  Archive,
  ShieldCheck,
  Send,
  AlertCircle,
  CheckCircle2,
  ArrowLeft,
  Lock,
  FileSpreadsheet,
  Trash2,
  RefreshCw,
  RotateCcw
} from 'lucide-react';
import { motion } from 'framer-motion';
import { API_BASE_URL, authFetch, getTodayISTString } from '@/lib/api';
import { useLiveSyncRefresh } from '@/lib/liveSync';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';
import UndoToast, { UndoToastItem } from '@/components/UndoToast';

export default function GovernancePage() {
  const [holidayTitle, setHolidayTitle] = useState('');
  const [holidayDate, setHolidayDate] = useState(() => getTodayISTString());
  const [holidayEndDate, setHolidayEndDate] = useState('');
  const [holidayEventType, setHolidayEventType] = useState<'HOLIDAY' | 'PREPARATION_LEAVE' | 'EXAM_PERIOD' | 'SEMESTER_BREAK'>('HOLIDAY');
  const [holidayReason, setHolidayReason] = useState('');
  const [isSubmittingHoliday, setIsSubmittingHoliday] = useState(false);
  const [holidayNotice, setHolidayNotice] = useState<string | null>(null);
  const [holidaysList, setHolidaysList] = useState<any[]>([]);
  const [loadingHolidays, setLoadingHolidays] = useState(false);
  const [undoItem, setUndoItem] = useState<UndoToastItem | null>(null);

  const [isArchiving, setIsArchiving] = useState(false);
  const [archiveNotice, setArchiveNotice] = useState<string | null>(null);

  const fetchHolidays = async () => {
    try {
      setLoadingHolidays(true);
      const res = await authFetch(`${API_BASE_URL}/management/holidays`);
      if (res.ok) {
        const data = await res.json();
        setHolidaysList(Array.isArray(data) ? data : (data.holidays || []));
      }
    } catch { } finally {
      setLoadingHolidays(false);
    }
  };

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- mount data fetch; state updates after await
    fetchHolidays();
  }, []);

  useLiveSyncRefresh(() => {
    fetchHolidays();
  }, ['calendar', 'operations']);

  const handleDeclareHoliday = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!holidayDate || !holidayReason.trim()) return;
    setIsSubmittingHoliday(true);
    setHolidayNotice(null);

    try {
      const res = await authFetch(`${API_BASE_URL}/management/holidays`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: holidayTitle.trim() || holidayReason.trim().slice(0, 60),
          date: holidayDate,
          end_date: holidayEndDate.trim() ? holidayEndDate : null,
          event_type: holidayEventType,
          department: 'ALL',
          description: holidayReason.trim()
        })
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Could not declare holiday.');
      }
      const data = await res.json();
      setHolidayNotice(data.message || `Holiday recorded and broadcasted.`);
      setHolidayTitle('');
      setHolidayReason('');
      setHolidayEndDate('');
      fetchHolidays();
    } catch (err) {
      setHolidayNotice(`Error: ${(err as Error)?.message || 'Failed to declare holiday. Please check connection.'}`);
    } finally {
      setIsSubmittingHoliday(false);
    }
  };

  const handleDeleteHoliday = async (id: number) => {
    try {
      const res = await authFetch(`${API_BASE_URL}/management/holidays/${id}`, {
        method: 'DELETE'
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        setHolidayNotice('Holiday moved to 7-day Recovery Bin.');
        if (data.trash_id) {
          setUndoItem({
            trashId: data.trash_id,
            label: 'Holiday removed',
            sublabel: 'Undo within 7 days to restore calendar entry',
          });
        }
        fetchHolidays();
      } else {
        setHolidayNotice(`Error: ${data?.detail || 'Failed to remove holiday.'}`);
      }
    } catch {
      setHolidayNotice('Error: Network error removing holiday.');
    }
  };

  const handleArchiveSemester = async () => {
    if (!confirm("Are you sure you want to lock and archive the current academic semester? All attendance logs will be permanently frozen.")) {
      return;
    }

    setIsArchiving(true);
    setArchiveNotice(null);

    try {
      const res = await authFetch(`${API_BASE_URL}/management/archive`, {
        method: 'POST'
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Could not archive semester.');
      }
      const data = await res.json();
      setArchiveNotice(data.message || 'Semester lifecycle archived. Records locked in institutional database.');
    } catch (err) {
      setArchiveNotice(`Error: ${(err as Error)?.message || 'Failed to archive semester.'}`);
    } finally {
      setIsArchiving(false);
    }
  };

  return (
    <AppleDeluxeShell userRole="College Administration">
      <div className="space-y-6">
        {/* Back Link */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Link
            href="/dashboard"
            className="inline-flex items-center space-x-2 text-xs font-semibold text-stone-600 hover:text-stone-900 bg-white border border-stone-200 px-3.5 py-2 rounded-2xl shadow-sm transition"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>Back to Dashboard</span>
          </Link>
          <Link
            href="/recovery?category=holiday"
            className="inline-flex items-center space-x-1.5 text-xs font-bold text-stone-700 hover:text-stone-900 bg-white border border-stone-200 px-3.5 py-2 rounded-2xl shadow-sm transition"
          >
            <RotateCcw className="h-3.5 w-3.5 text-amber-600" />
            <span>7-Day Recovery Bin</span>
          </Link>
        </div>

        <header className="rounded-3xl bg-white/90 border border-stone-200/80 p-5 sm:p-8 backdrop-blur-xl shadow-sm">
          <div className="flex items-center space-x-2">
            <h1 className="text-xl sm:text-2xl font-extrabold text-stone-900 tracking-tight">Holidays, Notices & Term Control</h1>
          </div>
          <p className="text-xs text-stone-500 mt-1 leading-relaxed">
            Announce college holidays to all student and parent inboxes, or lock semester attendance records when a term finishes.
          </p>
        </header>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6 items-start">
          {/* Emergency Holiday Declaration Card */}
          <div className="rounded-3xl bg-white/90 border border-stone-200/80 p-8 backdrop-blur-xl shadow-sm space-y-6">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-stone-900 flex items-center space-x-2">
                <Calendar className="h-5 w-5 text-rose-500" />
                <span>Declare Emergency Holiday</span>
              </h2>
            </div>

            <p className="text-xs text-stone-500 leading-relaxed">
              Declaring a holiday marks all scheduled sessions as excused and automatically triggers live email broadcasts to students & parents.
            </p>

            {holidayNotice && (
              <div className={`p-4 rounded-2xl border text-xs flex items-center space-x-3 shadow-sm font-semibold ${holidayNotice.startsWith('Error:')
                  ? 'bg-rose-50 border-rose-200 text-rose-800'
                  : 'bg-emerald-50 border-emerald-200 text-emerald-800'
                }`}>
                {holidayNotice.startsWith('Error:') ? (
                  <AlertCircle className="h-5 w-5 shrink-0 text-rose-600" />
                ) : (
                  <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" />
                )}
                <span>{holidayNotice}</span>
              </div>
            )}

            <form onSubmit={handleDeclareHoliday} className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-stone-500 uppercase tracking-wider mb-1.5">
                    Start Date
                  </label>
                  <input
                    type="date"
                    required
                    value={holidayDate}
                    onChange={(e) => setHolidayDate(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white transition"
                  />
                </div>
                <div>
                  <label className="block text-xs font-bold text-stone-500 uppercase tracking-wider mb-1.5">
                    End Date (Optional)
                  </label>
                  <input
                    type="date"
                    min={holidayDate}
                    value={holidayEndDate}
                    onChange={(e) => setHolidayEndDate(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white transition"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-stone-500 uppercase tracking-wider mb-1.5">
                    Calendar Category
                  </label>
                  <select
                    value={holidayEventType}
                    onChange={(e) => setHolidayEventType(e.target.value as any)}
                    className="w-full px-3.5 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-xs font-semibold focus:outline-none focus:border-stone-400 focus:bg-white transition"
                  >
                    <option value="HOLIDAY">Official Holiday</option>
                    <option value="PREPARATION_LEAVE">Preparation Leave</option>
                    <option value="EXAM_PERIOD">University Exam Period</option>
                    <option value="SEMESTER_BREAK">Semester Break</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-bold text-stone-500 uppercase tracking-wider mb-1.5">
                    Title
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. Diwali Break / Convocation"
                    value={holidayTitle}
                    onChange={(e) => setHolidayTitle(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white transition"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-bold text-stone-500 uppercase tracking-wider mb-1.5">
                  Official Reason / Notice
                </label>
                <textarea
                  rows={2}
                  required
                  placeholder="Reason (e.g. Inclement Weather, State Holiday, University Convocation)..."
                  value={holidayReason}
                  onChange={(e) => setHolidayReason(e.target.value)}
                  className="w-full px-4 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white transition"
                />
              </div>

              <button
                type="submit"
                disabled={isSubmittingHoliday}
                className="w-full py-3 px-4 rounded-2xl font-bold text-xs bg-stone-900 hover:bg-stone-800 text-white shadow-sm transition flex items-center justify-center space-x-2 disabled:opacity-50"
              >
                <Send className="h-4 w-4 text-stone-300" />
                <span>{isSubmittingHoliday ? 'Broadcasting Announcement Emails...' : 'Declare Holiday & Send Emails'}</span>
              </button>
            </form>

            {/* Active Institutional Holidays List */}
            <div className="pt-4 border-t border-stone-100 space-y-2.5">
              <div className="flex items-center justify-between text-xs font-bold text-stone-700">
                <span>Scheduled Holidays &amp; Suspensions ({holidaysList.length})</span>
                <button
                  type="button"
                  onClick={fetchHolidays}
                  className="text-[11px] text-stone-500 hover:text-stone-900 flex items-center space-x-1 cursor-pointer"
                >
                  <RefreshCw className={`h-3 w-3 ${loadingHolidays ? 'animate-spin' : ''}`} />
                  <span>Refresh</span>
                </button>
              </div>
              {holidaysList.length === 0 ? (
                <p className="text-[11px] text-stone-400 py-2">No active campus holidays recorded.</p>
              ) : (
                <div className="max-h-48 overflow-y-auto space-y-1.5 pr-1">
                  {holidaysList.map((h: any) => (
                    <div key={h.id} className="p-2.5 rounded-2xl bg-stone-50 border border-stone-200/80 flex items-center justify-between gap-2 text-xs">
                      <div className="min-w-0">
                        <p className="font-bold text-stone-900 truncate">{h.title || h.reason || 'Holiday'}</p>
                        <p className="text-[10px] text-stone-500 font-mono">
                          {h.date}{h.end_date ? ` → ${h.end_date}` : ''} • {h.event_type || 'HOLIDAY'}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleDeleteHoliday(h.id)}
                        className="p-1.5 rounded-xl bg-white hover:bg-rose-50 text-stone-400 hover:text-rose-600 border border-stone-200 transition shrink-0 cursor-pointer"
                        title="Remove holiday"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Semester Lifecycle Archiving Card */}
          <div className="rounded-3xl bg-white/90 border border-stone-200/80 p-8 backdrop-blur-xl shadow-sm space-y-6">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-stone-900 flex items-center space-x-2">
                <Archive className="h-5 w-5 text-purple-600" />
                <span>Semester Lifecycle Freeze</span>
              </h2>
              <span className="text-[10px] font-bold px-2.5 py-0.5 rounded-full bg-stone-100 text-stone-600 border border-stone-200">
                End-of-Term
              </span>
            </div>

            <p className="text-xs text-stone-500 leading-relaxed">
              Freeze attendance records, compile final eligibility percentage sheets, and lock historical data for NAAC / NBA university accreditation reviews.
            </p>

            {archiveNotice && (
              <div className={`p-4 rounded-2xl border text-xs flex items-center space-x-3 shadow-sm font-semibold ${archiveNotice.startsWith('Error:')
                  ? 'bg-rose-50 border-rose-200 text-rose-800'
                  : 'bg-emerald-50 border-emerald-200 text-emerald-800'
                }`}>
                {archiveNotice.startsWith('Error:') ? (
                  <AlertCircle className="h-5 w-5 shrink-0 text-rose-600" />
                ) : (
                  <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" />
                )}
                <span>{archiveNotice}</span>
              </div>
            )}

            <div className="p-4 rounded-2xl bg-stone-50 border border-stone-200 space-y-2 text-xs text-stone-600">
              <div className="flex items-center space-x-2 text-stone-800 font-semibold">
                <ShieldCheck className="h-4 w-4 text-emerald-600" />
                <span>What Locking Does:</span>
              </div>
              <ul className="list-disc list-inside space-y-1 text-[11px] text-stone-500">
                <li>Locks past attendance logs from further changes</li>
                <li>Saves a permanent semester summary report</li>
                <li>Records date, time, and admin action in security logs</li>
              </ul>
            </div>

            <button
              type="button"
              onClick={handleArchiveSemester}
              disabled={isArchiving}
              className="w-full py-3 px-4 rounded-2xl font-bold text-xs bg-rose-50 hover:bg-rose-100 border border-rose-200 text-rose-700 shadow-sm transition flex items-center justify-center space-x-2 disabled:opacity-50"
            >
              <Lock className="h-4 w-4" />
              <span>{isArchiving ? 'Freezing Semester Records...' : 'Lock & Archive Semester'}</span>
            </button>
          </div>
        </div>
      </div>
      <UndoToast
        item={undoItem}
        onDismiss={() => setUndoItem(null)}
        onRestored={(msg) => {
          setHolidayNotice(msg);
          fetchHolidays();
        }}
        onError={(msg) => setHolidayNotice(`Error: ${msg}`)}
        recoveryHref="/recovery?category=holiday"
      />
    </AppleDeluxeShell>
  );
}
