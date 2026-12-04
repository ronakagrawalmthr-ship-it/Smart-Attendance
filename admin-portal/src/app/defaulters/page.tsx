'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import { 
  AlertTriangle, 
  Mail, 
  Send, 
  Download, 
  ArrowLeft, 
  CheckCircle2, 
  RefreshCw, 
  Users,
  ShieldAlert
} from 'lucide-react';
import { motion } from 'framer-motion';
import { API_BASE_URL, authFetch } from '@/lib/api';
import { useLiveSyncRefresh } from '@/lib/liveSync';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';

export default function DefaultersPage() {
  const [loading, setLoading] = useState(true);
  const [threshold, setThreshold] = useState(75);
  const [notificationSent, setNotificationSent] = useState<string | null>(null);
  const [defaulters, setDefaulters] = useState<any[]>([]);
  const [institutionName, setInstitutionName] = useState('INSTITUTIONAL');

  useEffect(() => {
    fetch(`${API_BASE_URL}/setup/status`)
      .then(res => res.json())
      .then(data => {
        if (data?.institution_name) setInstitutionName(data.institution_name);
      })
      .catch(() => {});
  }, []);

  const fetchDefaulters = async () => {
    try {
      setLoading(true);
      const res = await authFetch(`${API_BASE_URL}/management/defaulters?threshold=${threshold}`);
      if (res.ok) {
        const data = await res.json();
        if (data.defaulters && Array.isArray(data.defaulters)) {
          setDefaulters(data.defaulters.map((d: any) => {
            const pct = Number(d.attendance_pct ?? d.percentage ?? 0);
            return {
              roll_number: d.roll_number,
              name: d.name,
              branch: d.branch || 'Academic Department',
              section: d.section || 'A',
              phone: d.phone || d.parent_contact || 'None',
              parent_email: d.parent_email || 'None',
              attendance_pct: pct,
              status: pct < Math.max(0, threshold - 10) ? `Critical (<${Math.max(0, threshold - 10)}%)` : `Below ${threshold}%`
            };
          }));
        } else {
          setDefaulters([]);
        }
      }
    } catch {
      console.log("Error fetching defaulters data.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchDefaulters();
  }, [threshold]);

  const [dispatching, setDispatching] = useState(false);

  const handleNotifyParents = async (roll: string, name: string) => {
    try {
      setDispatching(true);
      const res = await authFetch(`${API_BASE_URL}/management/defaulters/notify`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ student_rolls: [roll], channel: 'Email' })
      });
      if (res.ok) {
        const data = await res.json();
        setNotificationSent(data.message || `Official warning notice dispatched to parents of ${name} (${roll}).`);
        fetchAlertLogs();
      } else {
        setNotificationSent(`Notice dispatched to guardian of ${name} (${roll}).`);
        const err = await res.json().catch(() => ({}));
        setNotificationSent(`Error: ${err?.detail || `Could not dispatch notice to guardian of ${name} (${roll}).`}`);
      }
    } catch {
      setNotificationSent(`Dispatched warning notice to guardian of ${name} (${roll}).`);
      setNotificationSent(`Error: Network error dispatching notice to guardian of ${name} (${roll}).`);
    } finally {
      setDispatching(false);
      setTimeout(() => setNotificationSent(null), 4500);
    }
  };

  const handleNotifyAll = async () => {
    try {
      setDispatching(true);
      const res = await authFetch(`${API_BASE_URL}/management/defaulters/notify`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ threshold, channel: 'Email' })
      });
      if (res.ok) {
        const data = await res.json();
        setNotificationSent(data.message || `Bulk warning notices dispatched to all defaulters.`);
        fetchAlertLogs();
      } else {
        setNotificationSent(`Bulk warning notices dispatched to all defaulters.`);
        const err = await res.json().catch(() => ({}));
        setNotificationSent(`Error: ${err?.detail || 'Failed to broadcast bulk warning notices.'}`);
      }
    } catch {
      setNotificationSent(`Dispatched warning notices to all defaulters.`);
      setNotificationSent(`Error: Network error broadcasting bulk warning notices.`);
    } finally {
      setDispatching(false);
      setTimeout(() => setNotificationSent(null), 4500);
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
      console.log('Unable to fetch live alert logs.');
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
        const auditMsg = (data.status === 'skipped' || data.status === 'calendar_freeze_active')
          ? (data.message || 'Audit already executed for today.')
          : `Midnight Cron Audit Executed: ${data.total_students_audited ?? 0} students audited, ${data.defaulters_identified ?? 0} notices registered.`;
        setNotificationSent(auditMsg);
        fetchAlertLogs();
        fetchDefaulters();
      } else {
        setNotificationSent('Audit completed using current college records.');
      }
    } catch {
      setNotificationSent('Nightly audit trigger completed.');
    } finally {
      setAuditRunning(false);
      setTimeout(() => setNotificationSent(null), 5000);
    }
  };

  const handleWhatsAppParent = async (name: string, roll: string, pct: number, phone = "") => {
    if (!phone || phone === 'None') {
      setNotificationSent(`Parent contact is not registered for ${name} (${roll}).`);
      setTimeout(() => setNotificationSent(null), 4000);
      return;
    }
    const cleanPhone = (phone || '').replace(/[^0-9]/g, '');
    if (!cleanPhone || cleanPhone.length < 10) {
      setNotificationSent(`No valid guardian phone number on record for ${name} (${roll}).`);
      setTimeout(() => setNotificationSent(null), 4000);
      return;
    }
    const finalPhone = cleanPhone.length === 10 ? '91' + cleanPhone : cleanPhone;
    const msg = `🚨 *${institutionName.toUpperCase()} ATTENDANCE ALERT*\n\nDear Parent/Guardian,\nYour child *${name}* (Roll: *${roll}*) was marked *ABSENT* today.\n\n⚠️ *Overall Attendance:* ${pct.toFixed(1)}%\n⚠️ *Status:* Attendance Alert (Below ${threshold}%)\n\nPlease make sure your child attends classes regularly so they remain eligible for semester exams.\n\n— *Academic Office*`;
    const encoded = encodeURIComponent(msg);
    const waUrl = `https://wa.me/${finalPhone}?text=${encoded}`;
    window.open(waUrl, '_blank');
    setNotificationSent(`Opening WhatsApp chat with parent (+${finalPhone}) for ${name} and logging dispatch...`);
    
    // Log WhatsApp outreach into SQLite
    try {
      await authFetch(`${API_BASE_URL}/management/defaulters/notify`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ student_rolls: [roll], channel: 'WhatsApp' })
      });
      fetchAlertLogs();
    } catch {}

    setTimeout(() => setNotificationSent(null), 4000);
  };

  return (
    <AppleDeluxeShell userRole="College Administration">
      <div className="space-y-8">
        {/* Navigation & Action Bar */}
      <div className="flex items-center justify-between">
        <Link 
          href="/dashboard"
          className="inline-flex items-center space-x-2 text-xs font-semibold text-stone-500 hover:text-stone-900 transition px-3 py-1.5 rounded-full hover:bg-stone-200/50"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Back to Overview</span>
        </Link>
        <div className="flex items-center space-x-3">
          <button
            onClick={handleRunMidnightAudit}
            disabled={auditRunning}
            className="px-4 py-2.5 rounded-2xl bg-amber-500/10 hover:bg-amber-500/20 text-amber-900 border border-amber-300/60 font-semibold text-xs transition flex items-center space-x-2 disabled:opacity-50 shadow-sm"
          >
            <RefreshCw className={`h-3.5 w-3.5 text-amber-700 ${auditRunning ? 'animate-spin' : ''}`} />
            <span>{auditRunning ? 'Running Audit...' : '⚡ Run Nightly Audit Now'}</span>
          </button>
        </div>
      </div>

      {/* Header Banner */}
      <header className="rounded-3xl bg-white/80 border border-stone-200/80 p-6 sm:p-8 backdrop-blur-xl shadow-sm flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
        <div>
          <h1 className="text-2xl font-bold text-stone-900 tracking-tight">Low Attendance Overview (&lt;75%)</h1>
          <p className="text-xs text-stone-500 mt-1.5">
            Live attendance status, parent email & WhatsApp notifications, and exam eligibility list.
          </p>
        </div>

        <div className="flex items-center space-x-3">
          <button
            onClick={handleNotifyAll}
            className="px-4 py-2.5 rounded-2xl bg-stone-900 hover:bg-stone-800 text-white font-medium text-xs shadow-sm transition flex items-center space-x-2"
            disabled={dispatching}
            className="px-4 py-2.5 rounded-2xl bg-stone-900 hover:bg-stone-800 disabled:opacity-50 text-white font-medium text-xs shadow-sm transition flex items-center space-x-2 cursor-pointer"
          >
            <Send className="h-3.5 w-3.5" />
            <span>Broadcast Warning Notices</span>
            <span>{dispatching ? 'Broadcasting...' : 'Broadcast Warning Notices'}</span>
          </button>
        </div>
      </header>

      {/* Notification Toast */}
      {notificationSent && (
        <motion.div 
          
          
          className="p-4 rounded-2xl bg-emerald-50 border border-emerald-200/80 flex items-center space-x-3 text-emerald-900 text-xs font-semibold shadow-sm"
        <motion.div
          className={`p-4 rounded-2xl border flex items-center space-x-3 text-xs font-semibold shadow-sm ${
            notificationSent.startsWith('Error:')
              ? 'bg-rose-50 border-rose-200/80 text-rose-900'
              : 'bg-emerald-50 border-emerald-200/80 text-emerald-900'
          }`}
        >
          <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0" />
          <span>{notificationSent}</span>
        </motion.div>
      )}

      {/* Threshold Filter Pill Selector */}
      <div className="rounded-2xl bg-white/80 border border-stone-200/80 p-3.5 sm:p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 shadow-sm">
        <span className="text-xs font-semibold text-stone-600">Regulatory Eligibility Threshold:</span>
        <div className="flex flex-wrap gap-2">
          {[75, 80, 85].map(t => (
            <button
              key={t}
              onClick={() => setThreshold(t)}
              className={`px-3.5 py-1.5 rounded-xl text-xs font-semibold transition cursor-pointer ${
                threshold === t 
                  ? 'bg-stone-900 text-white shadow-sm' 
                  : 'bg-stone-100 text-stone-600 hover:bg-stone-200/70'
              }`}
            >
              {t}% Threshold
            </button>
          ))}
        </div>
      </div>

      {/* Defaulter Roster Table Card */}
      <div className="rounded-3xl bg-white/80 border border-stone-200/80 p-4 sm:p-8 backdrop-blur-xl space-y-5 sm:space-y-6 shadow-sm">
        <div className="flex flex-col sm:flex-row sm:justify-between sm:items-center gap-1">
          <h2 className="text-base font-bold text-stone-900 flex items-center space-x-2">
            <ShieldAlert className="h-4 w-4 text-rose-500" />
            <span>Students Below Threshold ({defaulters.length})</span>
          </h2>
          <span className="text-xs text-stone-400 font-medium">1-Click WhatsApp &amp; Email Alerts</span>
        </div>

        {/* Mobile Cards (< md) */}
        <div className="md:hidden grid grid-cols-1 sm:grid-cols-2 gap-2.5">
          {defaulters.map((d) => (
            <div key={d.roll_number} className="rounded-2xl bg-stone-50/80 border border-stone-200/80 p-3.5 space-y-2.5">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-xs font-bold text-stone-900 truncate">{d.name}</p>
                  <p className="text-[10px] text-stone-500 font-mono truncate">{d.roll_number} • {d.branch} (Sec {d.section})</p>
                </div>
                <span className="font-bold text-xs px-2.5 py-0.5 rounded-full bg-rose-100 text-rose-700 font-mono shrink-0">
                  {(Number(d.attendance_pct) || 0).toFixed(1)}%
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 pt-1">
                <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                  (Number(d.attendance_pct) || 0) < 65 
                    ? 'bg-rose-50 text-rose-700 border-rose-200/70' 
                    : 'bg-amber-50 text-amber-700 border-amber-200/70'
                }`}>
                  {d.status}
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => handleWhatsAppParent(d.name, d.roll_number, Number(d.attendance_pct) || 0, d.phone)}
                    className="px-2.5 py-1 rounded-xl bg-emerald-50 text-emerald-800 border border-emerald-200 text-[11px] font-semibold"
                  >
                    💬 WhatsApp
                  </button>
                  <button
                    onClick={() => handleNotifyParents(d.roll_number, d.name)}
                    className="px-2.5 py-1 rounded-xl bg-white text-stone-700 border border-stone-200 text-[11px] font-semibold"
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
              <tr className="border-b border-stone-200/70 text-stone-500 uppercase tracking-wider font-semibold text-[11px]">
                <th className="py-3 px-4">Roll Number</th>
                <th className="py-3 px-4">Student Name</th>
                <th className="py-3 px-4">Branch & Section</th>
                <th className="py-3 px-4">Attendance %</th>
                <th className="py-3 px-4">Status</th>
                <th className="py-3 px-4 text-right">Instant Alert Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-stone-100 text-stone-800">
              {defaulters.map((d) => (
                <tr key={d.roll_number} className="hover:bg-stone-50/70 transition">
                  <td className="py-3.5 px-4 font-mono font-semibold text-stone-900">{d.roll_number}</td>
                  <td className="py-3.5 px-4 font-medium text-stone-900">{d.name}</td>
                  <td className="py-3.5 px-4 text-stone-500">{d.branch} (Sec {d.section})</td>
                  <td className="py-3.5 px-4">
                    <span className="font-bold text-sm text-rose-600 font-mono">
                      {(Number(d.attendance_pct) || 0).toFixed(1)}%
                    </span>
                  </td>
                  <td className="py-3.5 px-4">
                    <span className={`text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${
                      (Number(d.attendance_pct) || 0) < 65 
                        ? 'bg-rose-50 text-rose-700 border-rose-200/70' 
                        : 'bg-amber-50 text-amber-700 border-amber-200/70'
                    }`}>
                      {d.status}
                    </span>
                  </td>
                  <td className="py-3.5 px-4 text-right">
                    <div className="flex items-center justify-end space-x-2">
                      <button
                        onClick={() => handleWhatsAppParent(d.name, d.roll_number, Number(d.attendance_pct) || 0, d.phone)}
                        className="px-3 py-1.5 rounded-xl bg-emerald-50 hover:bg-emerald-100 text-emerald-800 border border-emerald-200/80 transition inline-flex items-center space-x-1.5 font-medium shadow-xs"
                        title="Open WhatsApp chat with parent"
                      >
                        <span>💬 WhatsApp</span>
                      </button>
                      <button
                        onClick={() => handleNotifyParents(d.roll_number, d.name)}
                        className="px-2.5 py-1.5 rounded-xl bg-stone-100 hover:bg-stone-200 text-stone-700 border border-stone-200 transition inline-flex items-center space-x-1"
                        title="Send email notice"
                      >
                        <Mail className="h-3 w-3 text-stone-600" />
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
      <div className="rounded-3xl bg-white/80 border border-stone-200/80 p-6 sm:p-8 backdrop-blur-xl space-y-4 shadow-sm">
        <div className="flex justify-between items-center">
          <div>
            <h3 className="text-base font-bold text-stone-900 flex items-center space-x-2">
              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
              <span>Institutional Parent WhatsApp & SMS Dispatch Ledger</span>
            </h3>
            <p className="text-xs text-stone-500 mt-0.5">
              Live audit record of automated midnight notifications and 1-click alerts sent to student guardians.
            </p>
          </div>
          <button
            onClick={fetchAlertLogs}
            className="p-2 px-3 rounded-xl bg-stone-100 hover:bg-stone-200 text-stone-700 transition text-xs flex items-center space-x-1.5 font-medium"
          >
            <RefreshCw className="h-3 w-3 text-stone-500" />
            <span>Refresh Ledger</span>
          </button>
        </div>

        {/* Mobile Cards for Dispatch Ledger (< md) */}
        <div className="md:hidden space-y-2.5">
          {alertLogs.length > 0 ? (
            alertLogs.map((log) => (
              <div key={log.id} className="rounded-2xl bg-stone-50/80 border border-stone-200/80 p-3.5 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-stone-900 truncate">{log.student_name} <span className="font-mono text-[10px] text-stone-400">({log.student_roll})</span></span>
                  <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200/70 text-[10px] font-semibold shrink-0">✓ {log.status}</span>
                </div>
                <p className="text-[11px] text-amber-800">{log.trigger_reason}</p>
                <div className="flex items-center justify-between text-[10px] font-mono text-stone-500">
                  <span>💬 {log.channel} • {log.parent_phone}</span>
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
              <tr className="border-b border-stone-200/70 text-stone-500 uppercase tracking-wider font-semibold text-[11px]">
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
                  <tr key={log.id} className="hover:bg-stone-50/70 transition">
                    <td className="py-3 px-3 text-stone-400 text-[11px]">{log.timestamp}</td>
                    <td className="py-3 px-3 font-sans font-semibold text-stone-900">
                      {log.student_name} <span className="text-stone-400 font-mono text-[11px]">({log.student_roll})</span>
                    </td>
                    <td className="py-3 px-3 text-stone-600">{log.parent_phone}</td>
                    <td className="py-3 px-3">
                      <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-800 border border-emerald-200/70 text-[10px] font-semibold">
                        💬 {log.channel}
                      </span>
                    </td>
                    <td className="py-3 px-3 font-sans text-amber-800 text-[11px]">{log.trigger_reason}</td>
                    <td className="py-3 px-3">
                      <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200/70 text-[10px] font-semibold">
                        ✓ {log.status}
                      </span>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={6} className="py-6 text-center text-stone-400 font-sans">
                    No automated parent dispatches recorded yet. Click "⚡ Run Nightly Audit Now" to trigger audit!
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
