'use client';

import AppleSelect from '@/components/AppleSelect';
import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import { MessageSquare, CheckCircle2, AlertCircle, ArrowLeft, Send, Clock, ShieldCheck, Paperclip, Upload, FileText, X } from 'lucide-react';
import { motion } from 'framer-motion';
import { API_BASE_URL, authFetch, getTodayISTString } from '@/lib/api';
import { useLiveSyncRefresh } from '@/lib/liveSync';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';

export default function GrievanceDesk() {
  const [sessionId, setSessionId] = useState('');
  const [subjectName, setSubjectName] = useState('');
  const [date, setDate] = useState('');
  const [reason, setReason] = useState('');
  const [documentUrl, setDocumentUrl] = useState<string | null>(null);
  const [documentName, setDocumentName] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [status, setStatus] = useState<'idle' | 'success' | 'error'>('idle');
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const [availableSubjects, setAvailableSubjects] = useState<string[]>([]);
  const [studentName, setStudentName] = useState('');
  const [rollNumber, setRollNumber] = useState('');
  const [recentSessions, setRecentSessions] = useState<any[]>([]);

  const [pastGrievances, setPastGrievances] = useState<any[]>([]);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      setStatus('error');
      setStatusMessage("File size exceeds 5MB limit. Please upload a smaller image or document.");
      return;
    }
    setDocumentName(file.name);
    const reader = new FileReader();
    reader.onload = () => {
      setDocumentUrl(reader.result as string);
    };
    reader.readAsDataURL(file);
  };

  const fetchStudentContext = async () => {
    if (typeof window !== 'undefined') {
      const sName = localStorage.getItem('student_name');
      const sRoll = localStorage.getItem('student_roll');
      if (sName) setStudentName(sName);
      if (sRoll) setRollNumber(sRoll);
    }
    try {
      const res = await authFetch(`${API_BASE_URL}/portal/metrics`);
      if (res.ok) {
        const data = await res.json();
        let subNames: string[] = [];
        if (data.subjects && data.subjects.length > 0) {
          subNames = data.subjects.map((s: any) => s.name);
          setAvailableSubjects(subNames);
          setSubjectName(subNames[0]);
        }
        if (data.recent_logs && data.recent_logs.length > 0) {
          setRecentSessions(data.recent_logs);
          const firstMissed = data.recent_logs.find((l: any) => !l.is_present);
          if (firstMissed) {
            setSessionId(firstMissed.session_id ? String(firstMissed.session_id) : '');
            setSubjectName(firstMissed.subject_name || firstMissed.subject || subNames[0] || 'Core Subject');
            setDate(firstMissed.date || getTodayISTString());
          }
        }
      }
    } catch {
      console.log("Using cached subjects list.");
    }
  };

  const fetchPastGrievances = async () => {
    try {
      const res = await authFetch(`${API_BASE_URL}/portal/grievances`);
      if (res.ok) {
        const data = await res.json();
        if (data && Array.isArray(data)) {
          setPastGrievances(data.map((g: any) => ({
            id: g.id || g.ticket_id,
            ticket_id: g.ticket_id,
            date: g.date || (g.created_at ? new Date(g.created_at).toLocaleDateString('en-IN', { timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', year: 'numeric' }) : 'Recent'),
            subject: g.subject || g.subject_name,
            reason: g.reason,
            status: g.status,
            document_url: g.document_url,
            document_name: g.document_name,
            color: g.status?.includes('Granted') || g.status?.includes('Approved')
              ? 'text-emerald-400 border-emerald-400/30 bg-emerald-400/10'
              : g.status?.includes('Rejected')
                ? 'text-rose-400 border-rose-400/30 bg-rose-400/10'
                : 'text-amber-400 border-amber-400/30 bg-amber-400/10'
          })));
        }
      }
    } catch {
      console.log("Using cached past grievances.");
    }
  };

  useEffect(() => {
    setDate(prev => prev || getTodayISTString());
    fetchStudentContext();
    fetchPastGrievances();
  }, []);

  useLiveSyncRefresh(() => {
    fetchStudentContext();
    fetchPastGrievances();
  }, ['grievances', 'attendance']);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reason.trim()) {
      setStatus('error');
      setStatusMessage("Please provide a valid justification for disputing the absence.");
      return;
    }

    setIsSubmitting(true);
    setStatus('idle');
    setStatusMessage(null);

    try {
      const res = await authFetch(`${API_BASE_URL}/portal/grievance`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: Number(sessionId) > 0 ? Number(sessionId) : null,
          reason: reason.trim(),
          subject_name: subjectName,
          document_url: documentUrl || null,
          document_name: documentName || null
        })
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({ detail: "Could not record grievance." }));
        throw new Error(errData.detail || "Could not record grievance. Please verify session details.");
      }

      const data = await res.json();
      setStatus('success');
      setStatusMessage(data.message || "Grievance lodged successfully. It has been routed to your HOD for formal verification.");
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent('campus-notification', {
          detail: {
            type: 'grievance_alert',
            title: 'Dispute Lodged with HOD',
            detail: `${data.ticket_id || 'Dispute'}: Attendance dispute lodged for ${subjectName}`,
            time: 'Just now',
            badge: 'Under Review'
          }
        }));
      }

      setReason('');
      setDocumentUrl(null);
      setDocumentName(null);
      fetchPastGrievances();
    } catch (err: any) {
      setStatus('error');
      setStatusMessage(err.message || 'Failed to submit grievance.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <AppleDeluxeShell studentName={studentName} rollNumber={rollNumber}>
      <div className="w-full space-y-6">
        {/* Header Navigation */}
        <div className="flex items-center justify-between">
          <Link
            href="/dashboard"
            className="inline-flex items-center space-x-2 text-xs font-semibold text-stone-500 hover:text-stone-900 transition px-3 py-1.5 rounded-full hover:bg-stone-200/50"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>Back to Attendance</span>
          </Link>
        </div>

        <div className="text-center space-y-2">
          <div className="inline-flex items-center space-x-2 px-3.5 py-1 rounded-full bg-stone-200/70 border border-stone-300/60 text-stone-800 text-xs font-semibold">
            <MessageSquare className="h-3.5 w-3.5 text-stone-700" />
            <span>Attendance Help Desk</span>
          </div>
          <h1 className="text-3xl font-bold text-stone-900 tracking-tight">
            Attendance Correction Request
          </h1>
          <p className="text-xs text-stone-500 max-w-lg mx-auto">
            Report a marked absence caused by official duty, scanner glitches, or medical reasons and track review status clearly.
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 items-start">
          {/* Form Card */}
          <div className="rounded-3xl bg-white/80 border border-stone-200/80 p-8 backdrop-blur-xl shadow-sm space-y-6">
            <h2 className="text-base font-bold text-stone-900 flex items-center space-x-2">
              <Send className="h-4 w-4 text-stone-700" />
              <span>Submit Attendance Request</span>
            </h2>

            {status === 'success' && (
              <div className="p-4 rounded-2xl bg-emerald-50 border border-emerald-200/80 text-emerald-900 text-xs flex items-center space-x-3">
                <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0" />
                <span>{statusMessage}</span>
              </div>
            )}

            {status === 'error' && (
              <div className="p-4 rounded-2xl bg-rose-50 border border-rose-200/80 text-rose-900 text-xs flex items-center space-x-3">
                <AlertCircle className="h-5 w-5 text-rose-600 shrink-0" />
                <span>{statusMessage}</span>
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-2">
                  Subject
                </label>
                <AppleSelect
                  value={subjectName}
                  onChange={(val) => setSubjectName(val)}
                  options={
                    availableSubjects.length > 0
                      ? availableSubjects.map((sub) => ({
                        value: sub,
                        label: sub,
                        badge: 'Subject'
                      }))
                      : [{ value: subjectName || 'General Academic Lecture', label: subjectName || 'General Academic Lecture', badge: 'Subject' }]
                  }
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-stone-600 mb-2">
                    Session Date
                  </label>
                  <input
                    type="date"
                    value={date}
                    onChange={(e) => setDate(e.target.value)}
                    className="w-full px-4 py-2.5 rounded-2xl bg-stone-50/80 border border-stone-200/80 text-stone-900 text-xs font-medium focus:outline-none focus:bg-white focus:border-stone-400 transition"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-stone-600 mb-2">
                    Session ID
                  </label>
                  <input
                    type="text"
                    value={sessionId}
                    onChange={(e) => setSessionId(e.target.value)}
                    className="w-full px-4 py-2.5 rounded-2xl bg-stone-50/80 border border-stone-200/80 text-stone-900 text-xs font-medium focus:outline-none focus:bg-white focus:border-stone-400 transition"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-2">
                  Reason & Justification
                </label>
                <textarea
                  rows={4}
                  required
                  placeholder="Explain why the absence is disputed (e.g. scanner misaligned, medical leave approved, hackathon on-duty)..."
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  className="w-full px-4 py-3 rounded-2xl bg-stone-50/80 border border-stone-200/80 text-stone-900 text-xs font-medium placeholder-stone-400 focus:outline-none focus:bg-white focus:border-stone-400 transition"
                />
              </div>

              {/* Document Proof Attachment */}
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-2">
                  Supporting Document Proof (Optional — PDF, PNG, JPG, max 5MB)
                </label>
                {!documentName ? (
                  <label className="flex items-center justify-center gap-2 w-full px-4 py-3 rounded-2xl border border-dashed border-stone-300 bg-stone-50/70 hover:bg-stone-100/80 text-stone-600 text-xs font-semibold cursor-pointer transition">
                    <Upload className="h-4 w-4 text-stone-500" />
                    <span>Attach Medical / On-Duty Proof</span>
                    <input
                      type="file"
                      accept="image/*,.pdf"
                      onChange={handleFileChange}
                      className="sr-only"
                    />
                  </label>
                ) : (
                  <div className="flex items-center justify-between px-4 py-2.5 rounded-2xl bg-blue-50 border border-blue-200/80 text-xs">
                    <span className="flex items-center gap-2 text-blue-900 font-semibold truncate">
                      <Paperclip className="h-3.5 w-3.5 text-blue-600 shrink-0" />
                      <span className="truncate">{documentName}</span>
                    </span>
                    <button
                      type="button"
                      onClick={() => { setDocumentName(null); setDocumentUrl(null); }}
                      className="text-blue-600 hover:text-blue-900 p-1 rounded-lg"
                      title="Remove attachment"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </div>
                )}
              </div>

              {/* Session Reference */}
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-2">
                  Session to Dispute
                </label>
                {recentSessions.length > 0 ? (
                  <AppleSelect
                    value={sessionId}
                    onChange={(val) => {
                      setSessionId(val);
                      const matched = recentSessions.find(s => String(s.session_id || s.id) === val);
                      if (matched && matched.date) setDate(matched.date);
                      if (matched && (matched.subject || matched.subject_name)) setSubjectName(matched.subject || matched.subject_name);
                    }}
                    placeholder="Select past session..."
                    options={[
                      { value: '', label: 'Select past session...', badge: 'Optional' },
                      ...recentSessions.map((s: any) => ({
                        value: String(s.session_id || s.id),
                        label: `${s.date} - ${s.subject_name || s.subject || `Session #${s.session_id || s.id}`}`,
                        badge: s.is_present ? 'Present' : 'Absent'
                      }))
                    ]}
                  />
                ) : (
                  <input
                    type="text"
                    value={sessionId}
                    onChange={(e) => setSessionId(e.target.value)}
                    placeholder="Enter session ID e.g. 1"
                    className="w-full px-4 py-2.5 rounded-2xl bg-stone-50/80 border border-stone-200/80 text-stone-900 text-xs font-medium focus:outline-none focus:bg-white focus:border-stone-400 transition"
                  />
                )}
              </div>

              <button
                type="submit"
                disabled={isSubmitting}
                className="w-full py-3 px-4 rounded-2xl font-semibold text-xs bg-stone-900 hover:bg-stone-800 text-white shadow-sm transition duration-200 flex items-center justify-center space-x-2 disabled:opacity-50"
              >
                <Send className="h-3.5 w-3.5" />
                <span>{isSubmitting ? 'Submitting Request...' : 'Send Request to Faculty'}</span>
              </button>
            </form>
          </div>

          {/* History Card */}
          <div className="rounded-3xl bg-white/80 border border-stone-200/80 p-8 backdrop-blur-xl space-y-6 shadow-sm">
            <h2 className="text-base font-bold text-stone-900 flex items-center space-x-2">
              <Clock className="h-4 w-4 text-stone-700" />
              <span>Request History & Status</span>
            </h2>

            <div className="space-y-4">
              {pastGrievances.length === 0 ? (
                <p className="text-xs text-stone-400 text-center py-6">No previous requests submitted yet.</p>
              ) : (
                pastGrievances.map((item) => (
                  <div key={item.id} className="p-4 rounded-2xl bg-stone-50/80 border border-stone-200/70 space-y-2">
                    <div className="flex justify-between items-start">
                      <div>
                        <span className="font-mono text-[10px] text-stone-400 font-semibold">{item.ticket_id || item.id}</span>
                        <h3 className="font-bold text-xs text-stone-900">{item.subject}</h3>
                      </div>
                      <span className="text-[10px] font-semibold px-2.5 py-0.5 rounded-full bg-amber-50 text-amber-800 border border-amber-200/70">
                        {item.status}
                      </span>
                    </div>
                    <p className="text-xs text-stone-600">{item.reason}</p>

                    {/* Attached Proof link */}
                    {item.document_url && (
                      <div className="pt-1">
                        <button
                          type="button"
                          onClick={async () => {
                            try {
                              if (item.document_url.startsWith('data:')) {
                                const blob = await (await fetch(item.document_url)).blob();
                                const objUrl = URL.createObjectURL(blob);
                                window.open(objUrl, '_blank', 'noopener,noreferrer');
                                setTimeout(() => URL.revokeObjectURL(objUrl), 60000);
                              } else {
                                window.open(item.document_url, '_blank', 'noopener,noreferrer');
                              }
                            } catch {
                              window.open(item.document_url, '_blank', 'noopener,noreferrer');
                            }
                          }}
                          className="inline-flex items-center space-x-1.5 text-[11px] font-semibold text-blue-700 hover:text-blue-900 bg-blue-50/80 hover:bg-blue-100 border border-blue-200/80 px-2.5 py-1 rounded-lg transition cursor-pointer"
                        >
                          <Paperclip className="h-3 w-3" />
                          <span className="truncate max-w-[180px]">{item.document_name || 'View Attached Proof'}</span>
                        </button>
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      </div>
    </AppleDeluxeShell>
  );
}
