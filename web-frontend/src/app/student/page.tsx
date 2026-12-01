'use client';

import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { BookOpen, Clock, AlertCircle, ShieldCheck, MessageSquare, ChevronRight, RefreshCw, Settings, ArrowLeft, CheckCircle2 } from 'lucide-react';
import Link from 'next/link';
import { API_BASE_URL, getStudentPortalUrl } from '@/lib/api';
import { useLiveSyncRefresh } from '@/lib/liveSync';

export default function StudentPortal() {
  const [showGrievanceForm, setShowGrievanceForm] = useState(false);
  const [loading, setLoading] = useState(true);
  const [grievanceReason, setGrievanceReason] = useState('');
  const [selectedSessionId, setSelectedSessionId] = useState<string>('');
  const [isSubmittingGrievance, setIsSubmittingGrievance] = useState(false);
  const [grievanceFeedback, setGrievanceFeedback] = useState<string | null>(null);
  const [standaloneUrl, setStandaloneUrl] = useState(getStudentPortalUrl());

  const [showAllLogs, setShowAllLogs] = useState(false);

  const [mounted, setMounted] = useState(false);
  useEffect(() => {
    setMounted(true);
  }, []);

  useEffect(() => {
    if (showGrievanceForm) {
      document.body.style.overflow = 'hidden';
    } else {
      document.body.style.overflow = '';
    }
    return () => {
      document.body.style.overflow = '';
    };
  }, [showGrievanceForm]);

  const [studentData, setStudentData] = useState<{
    name: string;
    roll: string;
    semester: number;
    overallAttendance: string | null;
    eligibility: string | null;
    totalClasses: number | null;
    attendedClasses: number | null;
    recentLogs: any[];
  }>({
    name: '',
    roll: '',
    semester: 1,
    overallAttendance: null,
    eligibility: null,
    totalClasses: null,
    attendedClasses: null,
    recentLogs: []
  });

  const fetchLiveMetrics = async () => {
    try {
      setLoading(true);
      const token = typeof window !== 'undefined' ? (localStorage.getItem('student_token') || localStorage.getItem('token')) : null;
      const res = await fetch(`${API_BASE_URL}/portal/metrics`, {
        headers: token ? { 'Authorization': `Bearer ${token}` } : {}
      });
      if (res.ok) {
        const data = await res.json();
        const overall = data.metrics?.overall_percentage != null ? `${data.metrics.overall_percentage}%` : null;
        const sName = data.profile?.name || (typeof window !== 'undefined' ? localStorage.getItem('student_name') || '' : '');
        const sRoll = data.profile?.roll_number || (typeof window !== 'undefined' ? localStorage.getItem('student_roll') || '' : '');

        if (typeof window !== 'undefined' && data.profile) {
          if (data.profile.name) localStorage.setItem('student_name', data.profile.name);
          if (data.profile.roll_number) localStorage.setItem('student_roll', data.profile.roll_number);
          if (data.profile.semester) localStorage.setItem('student_semester', String(data.profile.semester));
        }

        setStudentData({
          name: sName,
          roll: sRoll,
          semester: data.profile?.semester ?? 1,
          overallAttendance: overall,
          eligibility: data.metrics?.eligibility_status || (overall ? 'Eligible' : null),
          totalClasses: data.metrics?.total_classes ?? null,
          attendedClasses: data.metrics?.attended_classes ?? null,
          recentLogs: data.recent_logs?.length ? data.recent_logs.map((l: any, idx: number) => ({
            id: l.session_id || l.id || (idx + 1),
            session_id: l.session_id || l.id || (idx + 1),
            date: l.date,
            subject: l.subject_name || l.subject || `Session #${l.session_id || (idx + 1)}`,
            status: l.is_present ? 'Present' : 'Absent'
          })) : []
        });
      }
    } catch {
      console.log("Using cached student profile metrics.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setStandaloneUrl(getStudentPortalUrl());
    fetchLiveMetrics();
  }, []);

  useLiveSyncRefresh(() => {
    fetchLiveMetrics();
  }, ['attendance', 'sessions', 'grievances', 'timetable']);

  const handleGrievanceSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSubmittingGrievance(true);
    setGrievanceFeedback(null);
    try {
      const token = typeof window !== 'undefined' ? (localStorage.getItem('student_token') || localStorage.getItem('token')) : null;
      const sessId = selectedSessionId || (studentData.recentLogs[0]?.session_id || studentData.recentLogs[0]?.id || 1);
      const res = await fetch(`${API_BASE_URL}/portal/grievance?session_id=${sessId}&reason=${encodeURIComponent(grievanceReason)}`, {
        method: 'POST',
        headers: token ? { 'Authorization': `Bearer ${token}` } : {}
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Could not submit grievance');
      }
      const data = await res.json();
      setGrievanceFeedback(data.message || 'Grievance submitted successfully.');
      setTimeout(() => {
        setShowGrievanceForm(false);
        setGrievanceFeedback(null);
        setGrievanceReason('');
      }, 2000);
    } catch {
      setGrievanceFeedback('Failed to submit grievance. Please verify your connection.');
      setTimeout(() => {
        setShowGrievanceForm(false);
        setGrievanceFeedback(null);
      }, 2000);
    } finally {
      setIsSubmittingGrievance(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#FAF7F2] text-stone-900 font-sans p-4 sm:p-8 selection:bg-stone-200 selection:text-stone-900 antialiased">
      {/* Top Dynamic Island Pill */}
      <div className="flex justify-center mb-6">
        <div className="bg-stone-900/90 text-white px-5 py-2 rounded-full text-xs font-semibold shadow-md flex items-center space-x-2.5 backdrop-blur-md border border-stone-800">
          <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse"></span>
          <span>Student Academic Deck • Real-Time Attendance Gauge</span>
        </div>
      </div>

      <div className="max-w-5xl mx-auto space-y-6">

        {/* Navigation Breadcrumb */}
        <div className="flex items-center justify-between">
          <Link
            href="/"
            className="inline-flex items-center space-x-1.5 text-xs font-semibold text-stone-600 hover:text-stone-900 bg-white border border-stone-200 px-3.5 py-2 rounded-2xl shadow-sm transition"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>Back to Launchpad</span>
          </Link>
          <a
            href={standaloneUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="text-xs font-bold text-stone-900 bg-white border border-stone-200 px-3.5 py-2 rounded-2xl shadow-sm hover:bg-stone-50 transition"
          >
            Launch Standalone Student Portal  ↗
          </a>
        </div>

        {/* Header Section */}
        <header className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 bg-white/90 border border-stone-200/80 p-6 rounded-3xl shadow-sm backdrop-blur-xl">
          <div className="flex items-center space-x-4">
            <div className="h-16 w-16 bg-stone-900 text-white rounded-2xl flex items-center justify-center text-xl font-extrabold shadow-sm">
              {studentData.name ? studentData.name.split(' ').map((n: string) => n[0]).join('').slice(0, 2) : 'ST'}
            </div>
            <div>
              <h1 className="text-2xl font-extrabold text-stone-900">{studentData.name || 'Student Portal Preview'}</h1>
              <p className="text-xs text-stone-500 mt-0.5">
                {studentData.roll ? (
                  <>Roll: <span className="font-mono font-bold text-stone-800">{studentData.roll}</span> • Semester {studentData.semester}</>
                ) : (
                  <>Sign in via the Student Portal to load your personal attendance record.</>
                )}
              </p>
            </div>
          </div>
          <div className="flex items-center space-x-2.5 self-end sm:self-auto">
            <button
              onClick={fetchLiveMetrics}
              title="Refresh Attendance Stats"
              className="p-2.5 rounded-2xl border border-stone-200 bg-stone-50 text-stone-700 hover:text-stone-900 hover:bg-white transition shadow-sm"
            >
              <RefreshCw size={16} className={loading ? 'animate-spin text-stone-600' : ''} />
            </button>
            {studentData.roll ? (
              <div className="inline-flex items-center px-3.5 py-1.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200 shadow-sm">
                <ShieldCheck size={14} className="mr-1 text-emerald-600" /> Face Registered
              </div>
            ) : (
              <a
                href={standaloneUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center px-3.5 py-1.5 rounded-full text-xs font-semibold bg-stone-900 text-white hover:bg-stone-800 transition shadow-sm"
              >
                Sign In to View Records &rarr;
              </a>
            )}
          </div>
        </header>

        {/* Quick Stats Grid */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
          <motion.div whileHover={{ y: -3 }} className="bg-white/90 border border-stone-200/80 p-6 rounded-3xl shadow-sm relative overflow-hidden">
            <h3 className="text-xs font-bold uppercase tracking-wider text-stone-500 mb-2">Overall Attendance</h3>
            <p className="text-4xl font-black text-stone-900">{studentData.overallAttendance ?? '0.0%'}</p>
            <div className="mt-4 w-full bg-stone-100 rounded-full h-2">
              <div
                className="bg-emerald-500 h-2 rounded-full"
                style={{ width: studentData.overallAttendance || '0%' }}
              />
            </div>
          </motion.div>

          <motion.div whileHover={{ y: -3 }} className="bg-white/90 border border-stone-200/80 p-6 rounded-3xl shadow-sm relative overflow-hidden">
            <h3 className="text-xs font-bold uppercase tracking-wider text-stone-500 mb-2">Exam Eligibility</h3>
            <p className="text-3xl font-extrabold text-emerald-700">{studentData.eligibility ?? 'Pending Data'}</p>
            <p className="text-xs text-stone-500 mt-2">Above 75% threshold requirement</p>
          </motion.div>

          <motion.div
            whileHover={{ y: -3 }}
            onClick={() => setShowGrievanceForm(true)}
            className="bg-white/90 border border-stone-200/80 p-6 rounded-3xl shadow-sm relative overflow-hidden cursor-pointer hover:border-stone-300 transition-all"
          >
            <h3 className="text-xs font-bold uppercase tracking-wider text-stone-500 mb-2 flex items-center">
              <MessageSquare size={15} className="mr-1.5 text-stone-700" /> Dispute an Absence
            </h3>
            <p className="text-base font-bold text-stone-900 mb-1">Marked absent by mistake?</p>
            <p className="text-xs text-stone-500 flex items-center mt-3 font-semibold">
              Submit correction request <ChevronRight size={14} className="ml-1" />
            </p>
          </motion.div>
        </div>

        {/* Recent Attendance Logs */}
        <div className="bg-white/90 border border-stone-200/80 rounded-3xl overflow-hidden shadow-sm">
          <div className="p-6 border-b border-stone-100 flex items-center justify-between">
            <div>
              <h2 className="text-base font-bold flex items-center text-stone-900">
                <Clock className="mr-2 text-stone-600 h-4 w-4" /> Attendance History
              </h2>
              <p className="text-xs text-stone-500 mt-0.5">Showing {showAllLogs ? studentData.recentLogs.length : Math.min(3, studentData.recentLogs.length)} of {studentData.recentLogs.length} verified sessions</p>
            </div>
            <button
              onClick={() => setShowAllLogs(!showAllLogs)}
              className="px-3 py-1.5 rounded-2xl border border-stone-200 bg-stone-50 text-xs text-stone-700 hover:text-stone-900 hover:bg-stone-100 transition font-bold shadow-sm"
            >
              {showAllLogs ? 'Show Recent Only' : `View All (${studentData.recentLogs.length})`}
            </button>
          </div>
          <div className="divide-y divide-stone-100">
            {studentData.recentLogs.length === 0 ? (
              <div className="p-8 text-center text-xs font-semibold text-stone-400">
                No attendance sessions recorded yet for this semester.
              </div>
            ) : (
              (showAllLogs ? studentData.recentLogs : studentData.recentLogs.slice(0, 3)).map((log) => (
                <div key={log.id} className="p-4 sm:px-6 flex items-center justify-between hover:bg-stone-50/50 transition-colors">
                  <div className="flex items-center space-x-3">
                    <div className={`h-2.5 w-2.5 rounded-full ${log.status === 'Present' ? 'bg-emerald-500' : 'bg-rose-500'}`} />
                    <div>
                      <p className="font-semibold text-xs text-stone-900">{log.subject}</p>
                      <p className="text-[11px] text-stone-500">{log.date}</p>
                    </div>
                  </div>
                  <div className={`px-3 py-1 rounded-full text-xs font-bold ${log.status === 'Present'
                    ? 'bg-emerald-50 text-emerald-800 border border-emerald-200'
                    : 'bg-rose-50 text-rose-800 border border-rose-200'
                    }`}>
                    {log.status}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Grievance Modal Overlay (Portalled to document.body) */}
        {mounted && typeof document !== 'undefined' && createPortal(
          <AnimatePresence>
            {showGrievanceForm && (
              <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4 bg-stone-900/40 backdrop-blur-md">
                <div className="fixed inset-0" onClick={() => setShowGrievanceForm(false)} />
                <motion.div
                  initial={{ scale: 0.95, opacity: 0 }}
                  animate={{ scale: 1, opacity: 1 }}
                  exit={{ scale: 0.95, opacity: 0 }}
                  className="bg-white border border-stone-200 rounded-3xl p-6 sm:p-8 w-full max-w-md shadow-2xl relative z-10 space-y-4"
                >
                  <h2 className="text-lg font-bold flex items-center text-stone-900">
                    <AlertCircle className="mr-2 text-stone-700 h-5 w-5" /> Submit Grievance
                  </h2>
                  <p className="text-xs text-stone-500 leading-relaxed">If you believe you were falsely marked absent, please state your reason. It will be sent to the department faculty.</p>

                  <form className="space-y-4" onSubmit={handleGrievanceSubmit}>
                    {grievanceFeedback && (
                      <div className="p-3 bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-semibold rounded-2xl">
                        {grievanceFeedback}
                      </div>
                    )}
                    <div>
                      <label className="block text-xs font-bold uppercase tracking-wider text-stone-500 mb-1">Session Date & Subject</label>
                      <select
                        required
                        value={selectedSessionId}
                        onChange={(e) => setSelectedSessionId(e.target.value)}
                        className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-4 py-2.5 text-xs text-stone-900 focus:outline-none focus:border-stone-400 focus:bg-white"
                      >
                        {studentData.recentLogs.length === 0 ? (
                          <option value="">No past sessions available to review</option>
                        ) : (
                          studentData.recentLogs.map((l: any) => (
                            <option key={l.session_id || l.id} value={l.session_id || l.id}>
                              {l.date} - {l.subject} ({l.status})
                            </option>
                          ))
                        )}
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-bold uppercase tracking-wider text-stone-500 mb-1">Reason / Explanation</label>
                      <textarea
                        required
                        rows={3}
                        value={grievanceReason}
                        onChange={(e) => setGrievanceReason(e.target.value)}
                        className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-4 py-2.5 text-xs text-stone-900 focus:outline-none focus:border-stone-400 focus:bg-white"
                        placeholder="State your reason (e.g. Present in class, device/network sync issue, duty leave)..."
                      />
                    </div>
                    <div className="flex justify-end space-x-2.5 pt-2">
                      <button type="button" onClick={() => setShowGrievanceForm(false)} className="px-4 py-2.5 text-xs font-bold text-stone-600 hover:text-stone-900 bg-stone-100 hover:bg-stone-200 rounded-2xl transition">
                        Cancel
                      </button>
                      <button type="submit" disabled={isSubmittingGrievance} className="px-5 py-2.5 text-xs font-bold bg-stone-900 hover:bg-stone-800 text-white rounded-2xl transition shadow-sm">
                        {isSubmittingGrievance ? 'Submitting...' : 'Submit Request'}
                      </button>
                    </div>
                  </form>
                </motion.div>
              </div>
            )}
          </AnimatePresence>,
          document.body
        )}

      </div>
    </div>
  );
}
