'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import {
  AlertTriangle,
  Mail,
  Send,
  ArrowLeft,
  CheckCircle2,
  RefreshCw,
  ShieldAlert
} from 'lucide-react';
import { motion } from 'framer-motion';
import { API_BASE_URL, authFetch } from '@/lib/api';
import { useLiveSyncRefresh } from '@/lib/liveSync';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';

export default function HODDefaultersPage() {
  const [loading, setLoading] = useState(true);
  const [threshold, setThreshold] = useState(75);
  const [notificationToast, setNotificationToast] = useState<{ type: 'success' | 'error'; message: string } | null>(null);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [institutionName, setInstitutionName] = useState('');

  const showToast = (message: string, type: 'success' | 'error' = 'success', ms = 4500) => {
    setNotificationToast({ type, message });
    setTimeout(() => setNotificationToast(null), ms);
  };

  // Department-specific defaulters
  const [defaulters, setDefaulters] = useState<any[]>([]);

  useEffect(() => {
    fetch(`${API_BASE_URL}/setup/status`)
      .then(res => res.json())
      .then(data => {
        if (data?.institution_name) setInstitutionName(data.institution_name);
      })
      .catch(() => { });
  }, []);

  const fetchDefaulters = async () => {
    try {
      setLoading(true);
      setFetchError(null);
      const res = await authFetch(`${API_BASE_URL}/management/defaulters?threshold=${threshold}`);
      if (res.ok) {
        const data = await res.json();
        if (data.defaulters && data.defaulters.length > 0) {
          const list = data.defaulters.map((d: any) => {
            const pct = Number(d.attendance_pct ?? d.percentage ?? 0);
            return {
              roll_number: d.roll_number,
              name: d.name,
              semester: d.semester || 1,
              section: d.section || 'A',
              attendance_pct: pct,
              phone: d.phone || '',
              parent_email: d.parent_email || d.email || '',
              status: pct < Math.max(0, threshold - 10) ? `Critical (<${Math.max(0, threshold - 10)}%)` : `Below ${threshold}%`
            };
          });
          // Sort strictly by roll number in ascending order
          list.sort((a: any, b: any) => a.roll_number.localeCompare(b.roll_number, undefined, { numeric: true, sensitivity: 'base' }));
          setDefaulters(list);
        } else {
          setDefaulters([]);
        }
      } else {
        const err = await res.json().catch(() => ({}));
        setFetchError(err?.detail || `Failed to load defaulters (HTTP ${res.status}).`);
      }
    } catch {
      setFetchError('Network error while loading defaulter analytics.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const t = setTimeout(() => {
      fetchDefaulters();
    }, 250);
    return () => clearTimeout(t);
  }, [threshold]);

  const [dispatching, setDispatching] = useState(false);

  const handleNotifyParent = async (name: string, roll: string, email: string) => {
    try {
      setDispatching(true);
      const branch = (typeof window !== 'undefined' && localStorage.getItem('hod_department')) || '';
      const payload: any = { student_rolls: [roll], channel: 'Email' };
      if (branch) payload.branch = branch;
      const res = await authFetch(`${API_BASE_URL}/management/defaulters/notify`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (res.ok) {
        const data = await res.json();
        showToast(data.message || `Official HOD Warning notice dispatched to guardian of ${name} (${roll}).`, 'success');
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('campus-notification', {
            detail: {
              type: 'parent_alert',
              title: 'Guardian Alert Dispatched',
              detail: `Official Defaulter Alert dispatched to guardian of ${name} (${roll})`,
              time: 'Just now',
              badge: 'Delivered'
            }
          }));
        }
        fetchAlertLogs();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.detail || `Could not dispatch notice to guardian of ${name} (${roll}).`, 'error');
      }
    } catch {
      showToast(`Network error while dispatching notice to guardian of ${name} (${roll}).`, 'error');
    } finally {
      setDispatching(false);
    }
  };

  const handleNotifyAllDepartment = async () => {
    try {
      setDispatching(true);
      const branch = (typeof window !== 'undefined' && localStorage.getItem('hod_department')) || '';
      const payload: any = { threshold, channel: 'Email' };
      if (branch) payload.branch = branch;
      const res = await authFetch(`${API_BASE_URL}/management/defaulters/notify`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (res.ok) {
        const data = await res.json();
        showToast(data.message || `Department-wide attendance warning emails broadcasted to all defaulter student guardians.`, 'success');
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('campus-notification', {
            detail: {
              type: 'defaulter_alert',
              title: 'Department Defaulters Warned',
              detail: `Official warning notices broadcasted to all students below ${threshold}% cutoff`,
              time: 'Just now',
              badge: 'Broadcasted'
            }
          }));
        }
        fetchAlertLogs();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.detail || 'Failed to broadcast department warning notices.', 'error');
      }
    } catch {
      showToast('Network error while broadcasting department warning emails.', 'error');
    } finally {
      setDispatching(false);
    }
  };

  const [auditRunning, setAuditRunning] = useState(false);
  const [alertLogs, setAlertLogs] = useState<any[]>([]);

  const fetchAlertLogs = async () => {
    try {
      const res = await authFetch(`${API_BASE_URL}/management/alerts/logs`);
      if (res.ok) {
        const data = await res.json();
        setAlertLogs(data.logs || []);
      }
    } catch {
      console.warn('Unable to fetch live alert logs.');
    }
  };

  useEffect(() => {
    fetchAlertLogs();
  }, []);

  useLiveSyncRefresh(() => {
    fetchDefaulters();
    fetchAlertLogs();
  }, ['attendance', 'sessions', 'notifications', 'directory', 'settings']);

  const handleRunMidnightAudit = async () => {
    try {
      setAuditRunning(true);
      const res = await authFetch(`${API_BASE_URL}/management/cron/run-audit`, {
        method: 'POST'
      });
      if (res.ok) {
        const data = await res.json();
        showToast(
          `Midnight Cron Audit Executed: ${data.status === 'skipped' || data.status === 'calendar_freeze_active'
            ? (data.message || 'Audit already run today')
            : `Audit complete: ${data.total_students_audited ?? 0} students checked, ${data.defaulters_identified ?? 0} defaulters found`
          }`,
          'success',
          5000
        );
        fetchAlertLogs();
        fetchDefaulters();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.detail || `Audit request failed (HTTP ${res.status}).`, 'error', 5000);
      }
    } catch {
      showToast('Network error: Could not trigger midnight audit.', 'error', 5000);
    } finally {
      setAuditRunning(false);
    }
  };

  const handleWhatsAppParent = async (name: string, roll: string, pct: number, phone = "") => {
    const cleanPhone = (phone || '').replace(/[^0-9]/g, '');
    if (!cleanPhone || cleanPhone.length < 10) {
      showToast(`No valid guardian phone number on record for ${name} (${roll}). Please update profile.`, 'error', 4000);
      return;
    }
    const finalPhone = cleanPhone.length === 10 ? '91' + cleanPhone : cleanPhone;
    const currentDept = typeof window !== 'undefined' ? localStorage.getItem('hod_department') || 'Department' : 'Department';
    const msg = `🚨 *${(institutionName || 'UNIVERSITY').toUpperCase()} ATTENDANCE ALERT*\n\nDear Parent/Guardian,\nYour child *${name}* (Roll: *${roll}*) was marked *ABSENT* for classes today.\n\n⚠️ *Overall Attendance:* ${pct.toFixed(1)}%\n⚠️ *Status:* Attendance Alert (Below ${threshold}%)\n\nPlease make sure your child attends upcoming classes so they stay eligible for semester exams.\n\n— *${currentDept} Office*`;
    const encoded = encodeURIComponent(msg);
    const waUrl = `https://wa.me/${finalPhone}?text=${encoded}`;
    window.open(waUrl, '_blank');
    showToast(`Opening WhatsApp chat with parent (+${finalPhone}) for ${name} and logging dispatch...`, 'success', 4000);

    // Log WhatsApp outreach into SQLite
    try {
      const branch = (typeof window !== 'undefined' && localStorage.getItem('hod_department')) || '';
      const payload: any = { student_rolls: [roll], channel: 'WhatsApp' };
      if (branch) payload.branch = branch;
      await authFetch(`${API_BASE_URL}/management/defaulters/notify`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      fetchAlertLogs();
    } catch { }
  };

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
          <div className="flex items-center space-x-3">
            <button
              onClick={handleRunMidnightAudit}
              disabled={auditRunning}
              className="px-4 py-2 rounded-2xl bg-amber-500 hover:bg-amber-600 text-stone-950 font-bold text-xs shadow-md shadow-amber-500/20 transition flex items-center space-x-2 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${auditRunning ? 'animate-spin' : ''}`} />
              <span>{auditRunning ? 'Running Audit...' : '⚡ Run Nightly Audit Now'}</span>
            </button>
          </div>
        </div>

        <header className="rounded-3xl bg-white/85 border border-stone-200/80 p-6 sm:p-8 backdrop-blur-xl shadow-sm flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
          <div>
            <div className="flex items-center space-x-2">
              <span className="text-[11px] px-3 py-1 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-200 font-bold uppercase tracking-wider">
                Department Scoped
              </span>
              <h1 className="text-2xl font-extrabold text-stone-900 tracking-tight">Low Attendance Follow-Up</h1>
            </div>
            <p className="text-xs text-stone-500 mt-1 font-medium">
              Track students below the minimum attendance requirement and send timely parent reminders.
            </p>
          </div>

          <div className="flex items-center space-x-3">
            <button
              onClick={handleNotifyAllDepartment}
              className="px-4 py-2.5 rounded-2xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs shadow-md shadow-emerald-600/20 transition flex items-center space-x-2"
            >
              <Send className="h-4 w-4" />
              <span>Broadcast Email Notices</span>
            </button>
          </div>
        </header>

        {/* Notification / Error Toast */}
        {notificationToast && (
          <motion.div
            className={`p-4 rounded-2xl border flex items-center space-x-3 text-xs font-semibold shadow-sm ${
              notificationToast.type === 'error'
                ? 'bg-rose-50 border-rose-200 text-rose-800'
                : 'bg-emerald-50 border-emerald-200 text-emerald-800'
            }`}
          >
            {notificationToast.type === 'error' ? (
              <AlertTriangle className="h-5 w-5 text-rose-600 shrink-0" />
            ) : (
              <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0" />
            )}
            <span>{notificationToast.message}</span>
          </motion.div>
        )}

        {fetchError && (
          <div className="p-4 rounded-2xl bg-rose-50 border border-rose-200 text-rose-800 text-xs font-semibold flex items-center justify-between gap-3">
            <span>{fetchError}</span>
            <button
              type="button"
              onClick={fetchDefaulters}
              className="px-3 py-1 rounded-xl bg-rose-600 text-white font-bold hover:bg-rose-700 transition cursor-pointer shrink-0"
            >
              Retry
            </button>
          </div>
        )}

        {/* Threshold Slider Card */}
        <div className="rounded-3xl bg-white/85 border border-stone-200/80 p-6 backdrop-blur-xl shadow-sm flex flex-col sm:flex-row items-center justify-between gap-6">
          <div className="space-y-1 w-full sm:w-auto">
            <div className="flex items-center space-x-2">
              <AlertTriangle className="h-4 w-4 text-amber-600" />
              <h3 className="text-sm font-extrabold text-stone-900">Minimum Attendance Requirement</h3>
            </div>
            <p className="text-xs text-stone-500 font-medium">
              Current cutoff: <span className="font-extrabold text-amber-700">{threshold}%</span>. Students below this line will be flagged for hall-ticket withholding.
            </p>
          </div>

          <div className="flex items-center space-x-4 w-full sm:w-80">
            <input
              type="range"
              min="60"
              max="85"
              value={threshold}
              onChange={(e) => setThreshold(Number(e.target.value))}
              className="w-full h-2 bg-stone-200 rounded-lg appearance-none cursor-pointer accent-emerald-600"
            />
            <span className="text-xs font-mono font-bold text-stone-800 bg-stone-100 px-3 py-1 rounded-full border border-stone-200 shrink-0">
              {threshold}%
            </span>
          </div>
        </div>

        {/* Defaulter Table */}
        <div className="rounded-3xl bg-white/85 border border-stone-200/80 p-6 sm:p-8 backdrop-blur-xl shadow-sm space-y-6">
          <div className="flex justify-between items-center">
            <h2 className="text-lg font-extrabold text-stone-900 flex items-center space-x-2">
              <ShieldAlert className="h-5 w-5 text-rose-500" />
              <span>Students Below Minimum Requirement ({defaulters.length})</span>
            </h2>
            <span className="text-xs text-stone-400 font-mono">1-Click WhatsApp & Email Alerts</span>
          </div>

          {/* Mobile Cards (< md) */}
          <div className="md:hidden grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            {defaulters.map((d) => (
              <div key={d.roll_number} className="rounded-2xl bg-stone-50/80 border border-stone-200/80 p-3.5 space-y-2.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-bold text-stone-900 truncate">{d.name}</p>
                    <p className="text-[10px] text-stone-500 font-mono truncate">{d.roll_number} • Sem {d.semester} (Sec {d.section})</p>
                  </div>
                  <span className="font-extrabold text-xs px-2.5 py-0.5 rounded-full bg-rose-100 text-rose-700 font-mono shrink-0">
                    {(Number(d.attendance_pct) || 0).toFixed(1)}%
                  </span>
                </div>
                <div className="flex items-center justify-between gap-2 pt-1">
                  <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${(Number(d.attendance_pct) || 0) < 65
                    ? 'bg-rose-50 text-rose-700 border-rose-200'
                    : 'bg-amber-50 text-amber-800 border-amber-200'
                    }`}>
                    {d.status}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={() => handleWhatsAppParent(d.name, d.roll_number, Number(d.attendance_pct) || 0, d.phone)}
                      className="px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 text-[11px] font-bold"
                    >
                      💬 WhatsApp
                    </button>
                    <button
                      onClick={() => handleNotifyParent(d.name, d.roll_number, d.parent_email)}
                      className="px-2.5 py-1 rounded-full bg-white text-stone-700 border border-stone-200 text-[11px] font-semibold"
                    >
                      Email
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>

          <div className="hidden md:block overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-stone-200 text-stone-500 uppercase tracking-wider font-bold">
                  <th className="py-3 px-4">Roll Number</th>
                  <th className="py-3 px-4">Student Name</th>
                  <th className="py-3 px-4">Semester & Section</th>
                  <th className="py-3 px-4">Attendance %</th>
                  <th className="py-3 px-4">Guardian Contact</th>
                  <th className="py-3 px-4">Severity Status</th>
                  <th className="py-3 px-4 text-right">Instant Alert Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100 text-stone-700">
                {defaulters.map((d) => (
                  <tr key={d.roll_number} className="hover:bg-stone-50/80 transition">
                    <td className="py-4 px-4 font-mono font-bold text-stone-900">{d.roll_number}</td>
                    <td className="py-4 px-4 font-semibold text-stone-900">{d.name}</td>
                    <td className="py-4 px-4 text-stone-600">Sem {d.semester} (Sec {d.section})</td>
                    <td className="py-4 px-4">
                      <span className="font-extrabold text-sm text-rose-600 font-mono">
                        {(Number(d.attendance_pct) || 0).toFixed(1)}%
                      </span>
                    </td>
                    <td className="py-4 px-4 text-stone-500 font-mono text-[11px]">
                      {d.phone && d.phone !== 'None' ? `+91 ${d.phone.replace(/[^0-9]/g, '').slice(-10)}` : 'Unlisted'}
                    </td>
                    <td className="py-4 px-4">
                      <span className={`text-[10px] font-bold px-2.5 py-0.5 rounded-full border ${(Number(d.attendance_pct) || 0) < 65
                        ? 'bg-rose-50 text-rose-700 border-rose-200'
                        : 'bg-amber-50 text-amber-800 border-amber-200'
                        }`}>
                        {d.status}
                      </span>
                    </td>
                    <td className="py-4 px-4 text-right">
                      <div className="flex items-center justify-end space-x-2">
                        <button
                          onClick={() => handleWhatsAppParent(d.name, d.roll_number, Number(d.attendance_pct) || 0, d.phone)}
                          className="px-3 py-1.5 rounded-full bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border border-emerald-200 transition inline-flex items-center space-x-1.5 font-bold shadow-sm"
                          title="Open real WhatsApp chat with pre-filled attendance notice"
                        >
                          <span>💬 WhatsApp</span>
                        </button>
                        <button
                          onClick={() => handleNotifyParent(d.name, d.roll_number, d.parent_email)}
                          className="px-3 py-1.5 rounded-full bg-stone-100 hover:bg-stone-200 text-stone-700 border border-stone-200 transition inline-flex items-center space-x-1 font-semibold"
                          title="Send Notification Email"
                        >
                          <Mail className="h-3 w-3 text-stone-500" />
                          <span>Email</span>
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Parent WhatsApp & SMS Dispatch Ledger */}
        <div className="rounded-3xl bg-white/85 border border-stone-200/80 p-6 sm:p-8 backdrop-blur-xl shadow-sm space-y-4">
          <div className="flex justify-between items-center">
            <div>
              <h3 className="text-base font-extrabold text-stone-900 flex items-center space-x-2">
                <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                <span>Parent WhatsApp & SMS Dispatch Ledger</span>
              </h3>
              <p className="text-xs text-stone-500 mt-0.5">
                Live audit record of automated midnight notifications and 1-click alerts sent to student guardians.
              </p>
            </div>
            <button
              onClick={fetchAlertLogs}
              className="p-2.5 rounded-2xl bg-white hover:bg-stone-100 text-stone-700 border border-stone-200 shadow-sm transition text-xs flex items-center space-x-1.5 font-bold"
            >
              <RefreshCw className="h-3.5 w-3.5 text-emerald-600" />
              <span>Refresh Logs</span>
            </button>
          </div>

          {/* Mobile Cards for Alert Logs (< md) */}
          <div className="md:hidden space-y-2.5">
            {alertLogs.length > 0 ? (
              alertLogs.map((log) => (
                <div key={log.id} className="rounded-2xl bg-stone-50/80 border border-stone-200/80 p-3.5 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-bold text-stone-900 truncate">{log.student_name} <span className="font-mono text-[10px] text-stone-400">({log.student_roll})</span></span>
                    <span className="px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-900 border border-emerald-300 text-[10px] font-bold shrink-0">✓ {log.status}</span>
                  </div>
                  <p className="text-[11px] text-amber-800 font-medium">{log.trigger_reason}</p>
                  <div className="flex items-center justify-between text-[10px] font-mono text-stone-500">
                    <span>{log.channel} • {log.parent_phone && log.parent_phone !== 'None' ? log.parent_phone : 'Unlisted'}</span>
                    <span>{log.timestamp}</span>
                  </div>
                </div>
              ))
            ) : (
              <div className="py-6 text-center text-xs text-stone-400">
                No automated parent dispatches recorded yet.
              </div>
            )}
          </div>

          <div className="hidden md:block overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-stone-200 text-stone-500 uppercase tracking-wider font-bold">
                  <th className="py-2.5 px-3">Timestamp</th>
                  <th className="py-2.5 px-3">Student</th>
                  <th className="py-2.5 px-3">Parent Contact</th>
                  <th className="py-2.5 px-3">Channel</th>
                  <th className="py-2.5 px-3">Trigger Reason</th>
                  <th className="py-2.5 px-3">Delivery Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100 text-stone-700 font-mono">
                {alertLogs.length > 0 ? (
                  alertLogs.map((log) => (
                    <tr key={log.id} className="hover:bg-stone-50/80 transition">
                      <td className="py-3 px-3 text-stone-500 text-[11px]">{log.timestamp}</td>
                      <td className="py-3 px-3 font-sans font-bold text-stone-900">
                        {log.student_name} <span className="text-stone-400 font-mono text-[11px]">({log.student_roll})</span>
                      </td>
                      <td className="py-3 px-3 text-sky-700 font-semibold">{log.parent_phone && log.parent_phone !== 'None' ? log.parent_phone : 'Unlisted'}</td>
                      <td className="py-3 px-3">
                        <span className="px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200 text-[10px] font-bold">
                          💬 {log.channel}
                        </span>
                      </td>
                      <td className="py-3 px-3 font-sans text-amber-800 font-medium text-[11px]">{log.trigger_reason}</td>
                      <td className="py-3 px-3">
                        <span className="px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-900 border border-emerald-300 text-[10px] font-bold">
                          ✓ {log.status}
                        </span>
                      </td>
                    </tr>
                  ))
                ) : (
                  <tr>
                    <td colSpan={6} className="py-6 text-center text-stone-400 font-sans">
                      No automated parent dispatches recorded yet. Click &quot;⚡ Run Nightly Audit Now&quot; to trigger audit!
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </AppleDeluxeShell>
  );
}
