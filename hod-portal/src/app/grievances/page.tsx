'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import {
  MessageSquare,
  CheckCircle2,
  XCircle,
  ArrowLeft,
  ShieldCheck,
  Clock,
  User,
  AlertCircle,
  Paperclip,
  ExternalLink,
  FileText,
  RotateCcw
} from 'lucide-react';
import { motion } from 'framer-motion';
import { API_BASE_URL, authFetch } from '@/lib/api';
import { useLiveSyncRefresh } from '@/lib/liveSync';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';
import UndoToast, { UndoToastItem } from '@/components/UndoToast';

export default function HODGrievanceResolution() {
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [grievances, setGrievances] = useState<any[]>([]);
  const [resolvingId, setResolvingId] = useState<string | null>(null);
  const [reopeningId, setReopeningId] = useState<string | null>(null);
  const [undoItem, setUndoItem] = useState<UndoToastItem | null>(null);

  const fetchGrievances = async () => {
    try {
      const res = await authFetch(`${API_BASE_URL}/management/grievances`);
      if (res.ok) {
        const data = await res.json();
        setGrievances(Array.isArray(data) ? data : []);
      }
    } catch {
      console.warn("Using cached grievances.");
    }
  };

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- mount data fetch; state updates after await
    fetchGrievances();
  }, []);

  useLiveSyncRefresh(() => {
    fetchGrievances();
  }, ['grievances', 'attendance']);

  const handleResolve = async (id: string, decision: 'Granted' | 'Rejected', student: string) => {
    if (resolvingId) return;
    setResolvingId(id);
    try {
      const res = await authFetch(`${API_BASE_URL}/management/grievances/resolve?ticket_id=${id}&decision=${decision}`, {
        method: 'POST'
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        setActionNotice(`Error: ${err?.detail || 'Failed to resolve grievance. Please try again.'}`);
        setTimeout(() => setActionNotice(null), 4500);
        return;
      }
      const data = await res.json();
      setActionNotice(data.message || `Grievance ${id} for ${student} marked as ${decision}. Student attendance record updated in database.`);
      if (data.trash_id) {
        setUndoItem({
          trashId: data.trash_id,
          label: `${id}: Marked ${decision}`,
          sublabel: `${student} • Undo restores prior decision & attendance (7d vault)`,
        });
      }
      setGrievances(prev => prev.map(g => {
        if (g.id === id) {
          return { ...g, status: decision === 'Granted' ? 'Granted by HOD' : 'Rejected by HOD' };
        }
        return g;
      }));
      fetchGrievances();
    } catch (e) {
      console.warn("Resolve sync error:", e);
      setActionNotice(`Network error: Unable to resolve grievance. Please check your connection.`);
    } finally {
      setResolvingId(null);
    }

    setTimeout(() => setActionNotice(null), 4500);
  };

  const handleReopen = async (id: string, student: string) => {
    if (reopeningId || resolvingId) return;
    setReopeningId(id);
    try {
      const res = await authFetch(`${API_BASE_URL}/management/grievances/reopen?ticket_id=${id}`, {
        method: 'POST',
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        setActionNotice(`Error: ${data.detail || `Could not reopen grievance ${id}.`}`);
      } else {
        setActionNotice(data.message || `Grievance ${id} for ${student} reopened to Pending Review.`);
        await fetchGrievances();
      }
    } catch {
      setActionNotice(`Network error: Could not reopen grievance ${id}.`);
    } finally {
      setReopeningId(null);
    }
    setTimeout(() => setActionNotice(null), 4500);
  };

  return (
    <AppleDeluxeShell>
      <div className="w-full space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Link
            href="/dashboard"
            className="inline-flex items-center space-x-2 text-xs font-semibold text-stone-500 hover:text-stone-900 transition"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>Back to Department Overview</span>
          </Link>
          <Link
            href="/recovery?category=grievance_decision"
            className="inline-flex items-center space-x-1.5 px-3.5 py-1.5 rounded-full bg-white border border-stone-200 hover:bg-stone-50 text-stone-700 text-xs font-bold shadow-2xs transition"
          >
            <RotateCcw className="h-3.5 w-3.5 text-amber-600" />
            <span>7-Day Recovery Bin</span>
          </Link>
        </div>

        <header className="rounded-3xl bg-white/85 border border-stone-200/80 p-6 sm:p-8 backdrop-blur-xl shadow-sm">
          <div className="flex items-center space-x-2">
            <h1 className="text-2xl font-extrabold text-stone-900 tracking-tight">Attendance Correction Requests</h1>
          </div>
          <p className="text-xs text-stone-500 mt-1 font-medium">
            Review absence requests submitted by students and approve attendance credit for valid reasons.
          </p>
        </header>

        {actionNotice && (
          <motion.div
            className={`p-4 rounded-2xl border text-xs font-semibold flex items-center space-x-3 shadow-sm ${actionNotice.startsWith('Error:') || actionNotice.startsWith('Network error:')
                ? 'bg-rose-50 border-rose-200 text-rose-800'
                : 'bg-emerald-50 border-emerald-200 text-emerald-800'
              }`}
          >
            {actionNotice.startsWith('Error:') || actionNotice.startsWith('Network error:') ? (
              <XCircle className="h-5 w-5 shrink-0 text-rose-600" />
            ) : (
              <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" />
            )}
            <span>{actionNotice}</span>
          </motion.div>
        )}

        <div className="space-y-4">
          {grievances.length === 0 ? (
            <div className="rounded-3xl bg-white/85 border border-stone-200/80 p-8 text-center text-xs text-stone-400 shadow-sm">
              No student attendance grievances or OD requests pending right now.
            </div>
          ) : grievances.map((g) => {
            const isPending = g.status === 'Pending HOD Decision';
            return (
              <div key={g.id} className="rounded-3xl bg-white/85 border border-stone-200/80 p-6 backdrop-blur-xl shadow-sm space-y-4 transition hover:shadow-md">
                <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-2">
                  <div>
                    <div className="flex items-center space-x-2">
                      <span className="font-mono text-xs font-bold text-teal-700 bg-teal-50 px-2 py-0.5 rounded-full border border-teal-200">{g.id}</span>
                      <span className="text-stone-300">•</span>
                      <h3 className="font-extrabold text-base text-stone-900">{g.studentName} ({g.rollNumber})</h3>
                      <span className="text-xs text-stone-500 font-medium">[{g.semester}]</span>
                    </div>
                    <p className="text-xs text-stone-500 mt-1 font-medium">
                      Subject: <span className="text-stone-800 font-bold">{g.subject}</span> • Session Date: <span className="font-mono text-stone-700 font-semibold">{g.date}</span>
                    </p>
                  </div>

                  <span className={`text-[10px] font-bold px-3 py-1 rounded-full border ${isPending
                    ? 'bg-amber-50 text-amber-800 border-amber-200'
                    : g.status.includes('Granted')
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : 'bg-rose-50 text-rose-700 border-rose-200'
                    }`}>
                    {g.status}
                  </span>
                </div>

                <div className="p-4 rounded-2xl bg-stone-50/80 border border-stone-200/80 text-xs text-stone-700 space-y-1">
                  <span className="text-[10px] uppercase font-bold text-stone-400 block">Student Stated Reason:</span>
                  <p className="font-medium leading-relaxed">{g.reason}</p>
                </div>

                {/* Supporting Document Proof */}
                {g.document_url ? (
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3.5 rounded-2xl bg-blue-50/70 border border-blue-200/80 text-xs">
                    <div className="flex items-center space-x-2.5 min-w-0">
                      <div className="h-8 w-8 rounded-xl bg-blue-100 text-blue-700 flex items-center justify-center shrink-0">
                        <Paperclip className="h-4 w-4" />
                      </div>
                      <div className="min-w-0">
                        <span className="text-[10px] font-bold text-blue-600 uppercase block tracking-wider">Attached Verification Proof</span>
                        <span className="font-semibold text-blue-950 truncate block max-w-xs">{g.document_name || 'Medical / On-Duty Verification Certificate'}</span>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={async () => {
                        try {
                          if (g.document_url.startsWith('data:')) {
                            const blob = await (await fetch(g.document_url)).blob();
                            const objUrl = URL.createObjectURL(blob);
                            window.open(objUrl, '_blank', 'noopener,noreferrer');
                            setTimeout(() => URL.revokeObjectURL(objUrl), 60000);
                          } else {
                            window.open(g.document_url, '_blank', 'noopener,noreferrer');
                          }
                        } catch {
                          window.open(g.document_url, '_blank', 'noopener,noreferrer');
                        }
                      }}
                      className="inline-flex items-center space-x-1.5 text-xs font-bold text-blue-700 hover:text-blue-900 bg-white hover:bg-blue-100/80 px-3.5 py-1.5 rounded-xl border border-blue-200 transition shadow-2xs shrink-0 self-start sm:self-auto cursor-pointer"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                      <span>Inspect Document</span>
                    </button>
                  </div>
                ) : (
                  <div className="text-[11px] text-stone-400 font-medium italic px-1">
                    No medical or duty proof attached with this ticket.
                  </div>
                )}

                {isPending ? (
                  <div className="flex justify-end space-x-3 pt-2">
                    <button
                      onClick={() => handleResolve(g.id, 'Rejected', g.studentName)}
                      disabled={resolvingId !== null}
                      className="px-4 py-2 rounded-full bg-rose-50 hover:bg-rose-100 disabled:opacity-50 disabled:cursor-not-allowed text-rose-700 text-xs font-bold border border-rose-200 transition flex items-center space-x-1.5 shadow-sm"
                    >
                      <XCircle className="h-4 w-4" />
                      <span>{resolvingId === g.id ? 'Processing...' : 'Decline Request'}</span>
                    </button>
                    <button
                      onClick={() => handleResolve(g.id, 'Granted', g.studentName)}
                      disabled={resolvingId !== null}
                      className="px-4 py-2 rounded-full bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 disabled:cursor-not-allowed text-white text-xs font-bold shadow-md shadow-emerald-600/20 transition flex items-center space-x-1.5"
                    >
                      <CheckCircle2 className="h-4 w-4" />
                      <span>{resolvingId === g.id ? 'Processing...' : 'Approve & Grant Attendance'}</span>
                    </button>
                  </div>
                ) : (
                  <div className="flex justify-end pt-2">
                    <button
                      type="button"
                      onClick={() => handleReopen(g.id, g.studentName)}
                      disabled={reopeningId !== null || resolvingId !== null}
                      className="px-4 py-2 rounded-full bg-amber-50 hover:bg-amber-100 disabled:opacity-50 text-amber-800 text-xs font-bold border border-amber-200 transition flex items-center space-x-1.5 shadow-2xs"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      <span>{reopeningId === g.id ? 'Reopening...' : 'Reopen / Undo Decision'}</span>
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
      <UndoToast
        item={undoItem}
        onDismiss={() => setUndoItem(null)}
        onRestored={(msg) => {
          setActionNotice(msg);
          fetchGrievances();
        }}
        onError={(msg) => setActionNotice(`Error: ${msg}`)}
        recoveryHref="/recovery?category=grievance_decision"
      />
    </AppleDeluxeShell>
  );
}
