'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import {
  ShieldCheck,
  Calendar,
  Award,
  FileCheck2,
  Plus,
  Trash2,
  RefreshCw,
  Send,
  CheckCircle2,
  ArrowRightLeft,
  RotateCcw
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import { API_BASE_URL, authFetch, getTodayISTString } from '@/lib/api';
import { useLiveSyncRefresh } from '@/lib/liveSync';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';
import UndoToast, { UndoToastItem } from '@/components/UndoToast';

type TabType = 'dutyleave' | 'holidays' | 'proxy' | 'classtests';

export default function AcademicOperationsPage() {
  const [activeTab, setActiveTab] = useState<TabType>('dutyleave');
  const [loading, setLoading] = useState(false);
  const [submittingOd, setSubmittingOd] = useState(false);
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [undoItem, setUndoItem] = useState<UndoToastItem | null>(null);

  const [students, setStudents] = useState<any[]>([]);
  const [teachers, setTeachers] = useState<any[]>([]);
  const [subjects, setSubjects] = useState<any[]>([]);
  const [dutyLeaveRecords, setDutyLeaveRecords] = useState<any[]>([]);
  const [holidays, setHolidays] = useState<any[]>([]);
  const [proxyList, setProxyList] = useState<any[]>([]);
  const [testRecords, setTestRecords] = useState<any[]>([]);

  const [odStudentRoll, setOdStudentRoll] = useState('');
  const [odDate, setOdDate] = useState(() => getTodayISTString());
  const [odEvent, setOdEvent] = useState('');
  const [odRemarks, setOdRemarks] = useState('');
  const [showEmergencyBox, setShowEmergencyBox] = useState(false);
  const [emergencyReason, setEmergencyReason] = useState('Emergency Weather Closure');

  const [holidayTitle, setHolidayTitle] = useState('');
  const [holidayDate, setHolidayDate] = useState(() => getTodayISTString());
  const [holidayEndDate, setHolidayEndDate] = useState('');
  const [holidayEventType, setHolidayEventType] = useState<'HOLIDAY' | 'PREPARATION_LEAVE' | 'EXAM_PERIOD' | 'SEMESTER_BREAK'>('HOLIDAY');
  const [holidayDesc, setHolidayDesc] = useState('');

  const [proxyOrigTeacher, setProxyOrigTeacher] = useState<number | null>(null);
  const [proxySubTeacher, setProxySubTeacher] = useState<number | null>(null);
  const [proxySubject, setProxySubject] = useState<number | null>(null);
  const [proxyDate, setProxyDate] = useState(() => getTodayISTString());
  const [proxyReason, setProxyReason] = useState('');

  const showToast = (msg: string) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(null), 4000);
  };

  const fetchAllData = async () => {
    try {
      setLoading(true);
      const [stRes, tRes, sRes, odRes, hRes, pRes, testRes] = await Promise.all([
        authFetch(`${API_BASE_URL}/management/crud/students`),
        authFetch(`${API_BASE_URL}/management/crud/teachers`),
        authFetch(`${API_BASE_URL}/management/crud/subjects`),
        authFetch(`${API_BASE_URL}/management/hod/duty-leave/records`),
        authFetch(`${API_BASE_URL}/management/holidays`),
        authFetch(`${API_BASE_URL}/management/hod/proxy/list`),
        authFetch(`${API_BASE_URL}/management/attendance/test-records`)
      ]);

      if (stRes.ok) setStudents((await stRes.json()).students || []);
      if (tRes.ok) setTeachers((await tRes.json()).teachers || []);
      if (sRes.ok) setSubjects((await sRes.json()).subjects || []);
      if (odRes.ok) setDutyLeaveRecords((await odRes.json()).records || []);
      if (hRes.ok) {
        const hJson = await hRes.json();
        setHolidays(Array.isArray(hJson) ? hJson : (hJson.holidays || []));
      }
      if (pRes.ok) setProxyList((await pRes.json()).proxy_assignments || []);
      if (testRes.ok) setTestRecords((await testRes.json()).test_records || []);
    } catch (e) {
      console.error(e);
      showToast('Error loading operational records.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- mount data fetch; state updates after await
    fetchAllData();
  }, []);

  useLiveSyncRefresh(() => {
    fetchAllData();
  }, ['operations', 'calendar', 'timetable', 'attendance']);

  const handleGrantDutyLeave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingOd) return;
    const matched = students.find(s => s.roll_number.toLowerCase() === odStudentRoll.trim().toLowerCase());
    if (!matched) {
      showToast(`Student with roll number ${odStudentRoll} not found.`);
      return;
    }

    setSubmittingOd(true);
    try {
      const res = await authFetch(`${API_BASE_URL}/management/hod/duty-leave/grant`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          student_ids: [matched.id],
          date: odDate,
          event_name: odEvent,
          remarks: odRemarks
        })
      });
      if (res.ok) {
        const data = await res.json();
        showToast(data.message);
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('campus-notification', {
            detail: {
              type: 'od_leave_alert',
              title: 'Duty Leave (OD) Credited',
              detail: `OD approved for ${matched.full_name} (${matched.roll_number}) • ${odEvent}`,
              time: 'Just now',
              badge: 'OD Approved'
            }
          }));
        }
        setOdStudentRoll('');
        setOdEvent('');
        setOdRemarks('');
        fetchAllData();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.detail || 'Failed to grant duty leave.');
      }
    } catch {
      showToast('Network error.');
    } finally {
      setSubmittingOd(false);
    }
  };

  const handleInstantEmergencyOff = async () => {
    const cleanReason = emergencyReason.trim();
    if (!cleanReason) {
      showToast('Please enter an emergency closure reason.');
      return;
    }
    try {
      const hodDept = (typeof window !== 'undefined' && localStorage.getItem('hod_department')) || 'all';
      const res = await authFetch(`${API_BASE_URL}/management/emergency-closure?reason=${encodeURIComponent(cleanReason)}&department=${encodeURIComponent(hodDept)}`, {
        method: 'POST'
      });
      if (res.ok) {
        const data = await res.json();
        showToast(data.message || "Emergency closure activated. Today's classes suspended.");
        setShowEmergencyBox(false);
        fetchAllData();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.detail || 'Could not activate emergency closure.');
      }
    } catch {
      showToast('Network error.');
    }
  };

  const handleCreateHoliday = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!holidayTitle.trim()) {
      showToast('Please provide a holiday title.');
      return;
    }
    try {
      const hodDept = (typeof window !== 'undefined' && localStorage.getItem('hod_department')) || 'Academic Department';
      const res = await authFetch(`${API_BASE_URL}/management/holidays`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          title: holidayTitle,
          date: holidayDate,
          end_date: holidayEndDate.trim() ? holidayEndDate : null,
          event_type: holidayEventType,
          department: hodDept,
          description: holidayDesc
        })
      });
      if (res.ok) {
        const data = await res.json();
        showToast(data.message);
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('campus-notification', {
            detail: {
              type: 'holiday_alert',
              title: 'Holiday Declared',
              detail: `${holidayTitle} scheduled on ${holidayDate} for ${hodDept} department`,
              time: holidayDate,
              badge: 'Class Suspended'
            }
          }));
        }
        setHolidayTitle('');
        setHolidayEndDate('');
        setHolidayDesc('');
        fetchAllData();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.detail || 'Failed to declare holiday.');
      }
    } catch {
      showToast('Network error.');
    }
  };

  const handleDeleteHoliday = async (id: number) => {
    try {
      const res = await authFetch(`${API_BASE_URL}/management/holidays/${id}`, {
        method: 'DELETE'
      });
      const data = await res.json().catch(() => ({}));
      if (res.ok) {
        showToast('Holiday moved to 7-day Recovery Bin.');
        if (data.trash_id) {
          setUndoItem({
            trashId: data.trash_id,
            label: 'Holiday removed',
            sublabel: 'Undo within 7 days to restore calendar entry',
          });
        }
        fetchAllData();
      } else {
        showToast(data?.detail || 'Failed to remove holiday.');
      }
    } catch {
      showToast('Network error.');
    }
  };

  const handleAssignProxy = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!proxyOrigTeacher || !proxySubTeacher || !proxySubject) {
      showToast('Please select original faculty, substitute faculty, and subject.');
      return;
    }
    try {
      const res = await authFetch(`${API_BASE_URL}/management/hod/proxy/assign`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          original_teacher_id: proxyOrigTeacher,
          proxy_teacher_id: proxySubTeacher,
          subject_id: proxySubject,
          date: proxyDate,
          reason: proxyReason
        })
      });
      if (res.ok) {
        const data = await res.json();
        showToast(data.message);
        const subTeacherObj = teachers.find(t => t.id === proxySubTeacher);
        const origTeacherObj = teachers.find(t => t.id === proxyOrigTeacher);
        const subjObj = subjects.find(s => s.id === proxySubject);
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('campus-notification', {
            detail: {
              type: 'proxy_alert',
              title: 'Proxy Faculty Assigned',
              detail: `${subTeacherObj?.full_name || 'Proxy Faculty'} taking ${subjObj?.name || 'Lecture'} for ${origTeacherObj?.full_name || 'Faculty'} on ${proxyDate}`,
              time: proxyDate,
              badge: 'Proxy Active'
            }
          }));
        }
        fetchAllData();
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(err?.detail || 'Failed to allocate proxy teacher.');
      }
    } catch {
      showToast('Network error.');
    }
  };

  const handleNotifyTestParents = async (session_id: number, subject_name: string, absentees: any[]) => {
    if (!absentees.length) {
      showToast('No absentees in this test session.');
      return;
    }
    try {
      const res = await authFetch(`${API_BASE_URL}/management/attendance/test-absentees/notify-parents`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id,
          subject_name,
          absent_student_ids: absentees.map(a => a.id)
        })
      });
      if (res.ok) {
        const data = await res.json();
        showToast(data.message);
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('campus-notification', {
            detail: {
              type: 'parent_alert',
              title: 'Guardian Alert Dispatched',
              detail: `Official Class Test Absentee notice sent to parents of ${absentees.length} students (${subject_name})`,
              time: 'Just now',
              badge: 'Parents Notified'
            }
          }));
        }
      } else {
        showToast('Failed to dispatch parent alerts.');
      }
    } catch {
      showToast('Network error.');
    }
  };

  return (
    <AppleDeluxeShell>
      <div className="w-full space-y-6">
        <AnimatePresence>
          {toastMessage && (
            <motion.div
              initial={{ opacity: 0, y: -12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -20 }}
              className={`fixed top-16 right-4 sm:right-6 z-50 px-5 py-3 rounded-2xl ${
                /error|failed|unable|invalid|please|required/i.test(toastMessage)
                  ? 'bg-rose-600'
                  : 'bg-emerald-600'
              } text-white font-semibold text-xs shadow-2xl flex items-center space-x-2 max-w-[calc(100vw-2rem)]`}
            >
              <CheckCircle2 className="h-4 w-4 shrink-0" />
              <span>{toastMessage}</span>
            </motion.div>
          )}
        </AnimatePresence>

        <header className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 border-b border-stone-200/80 pb-6">
          <div>
            <div className="flex items-center space-x-3">
              <span className="p-2 rounded-xl bg-indigo-100 text-indigo-700 border border-indigo-200">
                <ShieldCheck className="h-6 w-6" />
              </span>
              <h1 className="text-2xl font-extrabold text-stone-900 tracking-tight">Departmental Academic Operations</h1>
            </div>
            <p className="text-xs text-stone-500 mt-1 font-medium">
              Manage Duty Leave (OD) exemptions, holiday calendar, proxy teaching handovers, and Class Test attendance proof.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <Link
              href="/recovery?category=holiday"
              className="inline-flex items-center space-x-1.5 px-3.5 py-2 rounded-2xl bg-white hover:bg-stone-50 text-stone-700 border border-stone-200 text-xs font-bold shadow-sm transition"
            >
              <RotateCcw className="h-3.5 w-3.5 text-amber-600" />
              <span>7-Day Recovery Bin</span>
            </Link>
            <button
              type="button"
              onClick={fetchAllData}
              className="p-2.5 rounded-2xl bg-white hover:bg-stone-100 text-stone-700 border border-stone-200 shadow-sm transition"
              title="Refresh All Records"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin text-indigo-600' : ''}`} />
            </button>
          </div>
        </header>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setActiveTab('dutyleave')}
            className={`px-4 py-2.5 rounded-full text-xs font-bold transition flex items-center space-x-2 ${
              activeTab === 'dutyleave'
                ? 'bg-indigo-600 text-white shadow-md shadow-indigo-600/20'
                : 'bg-white border border-stone-200 text-stone-600 hover:text-stone-900 shadow-sm'
            }`}
          >
            <Award className={`h-4 w-4 ${activeTab === 'dutyleave' ? 'text-white' : 'text-indigo-600'}`} />
            <span>Duty Leave (OD) Exemption</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab('holidays')}
            className={`px-4 py-2.5 rounded-full text-xs font-bold transition flex items-center space-x-2 ${
              activeTab === 'holidays'
                ? 'bg-indigo-600 text-white shadow-md shadow-indigo-600/20'
                : 'bg-white border border-stone-200 text-stone-600 hover:text-stone-900 shadow-sm'
            }`}
          >
            <Calendar className={`h-4 w-4 ${activeTab === 'holidays' ? 'text-white' : 'text-amber-600'}`} />
            <span>Holidays &amp; Class Suspension</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab('proxy')}
            className={`px-4 py-2.5 rounded-full text-xs font-bold transition flex items-center space-x-2 ${
              activeTab === 'proxy'
                ? 'bg-indigo-600 text-white shadow-md shadow-indigo-600/20'
                : 'bg-white border border-stone-200 text-stone-600 hover:text-stone-900 shadow-sm'
            }`}
          >
            <ArrowRightLeft className={`h-4 w-4 ${activeTab === 'proxy' ? 'text-white' : 'text-cyan-600'}`} />
            <span>Substitute / Proxy Teachers</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab('classtests')}
            className={`px-4 py-2.5 rounded-full text-xs font-bold transition flex items-center space-x-2 ${
              activeTab === 'classtests'
                ? 'bg-indigo-600 text-white shadow-md shadow-indigo-600/20'
                : 'bg-white border border-stone-200 text-stone-600 hover:text-stone-900 shadow-sm'
            }`}
          >
            <FileCheck2 className={`h-4 w-4 ${activeTab === 'classtests' ? 'text-white' : 'text-emerald-600'}`} />
            <span>Class Tests &amp; Exams</span>
          </button>
        </div>

        {activeTab === 'dutyleave' && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="bg-white/85 border border-stone-200/80 rounded-3xl p-6 space-y-4 shadow-sm backdrop-blur-xl">
              <div className="flex items-center space-x-2 text-indigo-600">
                <Award className="h-5 w-5" />
                <h3 className="font-extrabold text-stone-900 text-sm">Grant Official Duty Leave</h3>
              </div>
              <p className="text-xs text-stone-500 font-medium">
                For students representing the institution at hackathons, sports tournaments, and conferences.
              </p>

              <form onSubmit={handleGrantDutyLeave} className="space-y-4 text-xs">
                <div className="space-y-1.5">
                  <label className="text-stone-700 font-semibold">Student Roll Number</label>
                  <input
                    type="text"
                    required
                    value={odStudentRoll}
                    onChange={(e) => setOdStudentRoll(e.target.value)}
                    placeholder="e.g. CS2024001"
                    className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 uppercase font-mono text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="text-stone-700 font-semibold">Event Date</label>
                  <input
                    type="date"
                    required
                    value={odDate}
                    onChange={(e) => setOdDate(e.target.value)}
                    className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="text-stone-700 font-semibold">Event / Competition Name</label>
                  <input
                    type="text"
                    required
                    value={odEvent}
                    onChange={(e) => setOdEvent(e.target.value)}
                    placeholder="e.g. Smart India Hackathon Finals"
                    className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="text-stone-700 font-semibold">Official Remarks / Approval Note</label>
                  <input
                    type="text"
                    value={odRemarks}
                    onChange={(e) => setOdRemarks(e.target.value)}
                    placeholder="Optional reference / sanction number"
                    className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                  />
                </div>

                <button
                  type="submit"
                  disabled={submittingOd}
                  className="w-full py-3 rounded-2xl bg-stone-900 hover:bg-stone-800 disabled:opacity-50 disabled:cursor-not-allowed text-white font-bold transition flex items-center justify-center space-x-2 shadow-sm"
                >
                  <CheckCircle2 className="h-4 w-4 text-stone-300" />
                  <span>{submittingOd ? 'Granting Duty Leave...' : 'Grant Verified OD Attendance'}</span>
                </button>
              </form>
            </div>

            <div className="lg:col-span-2 bg-white/90 border border-stone-200/80 rounded-3xl p-6 space-y-4 shadow-sm backdrop-blur-xl">
              <h3 className="font-bold text-stone-900 text-sm flex items-center space-x-2">
                <FileCheck2 className="h-4 w-4 text-emerald-600" />
                <span>Official Duty Leave (OD) Audit Trail</span>
              </h3>

              <div className="md:hidden space-y-2.5">
                {dutyLeaveRecords.map((r) => (
                  <div key={r.id} className="rounded-2xl bg-stone-50/80 border border-stone-200/80 p-3.5 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-stone-900 truncate">
                        {r.student_name} <span className="font-mono text-[10px] text-stone-500">({r.roll_number})</span>
                      </span>
                      <span className="px-2 py-0.5 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800 font-bold text-[10px] shrink-0">
                        DUTY LEAVE (100%)
                      </span>
                    </div>
                    <p className="text-[11px] font-semibold text-stone-800">{r.subject}</p>
                    <p className="text-[11px] text-stone-500">{r.remarks}</p>
                  </div>
                ))}
                {dutyLeaveRecords.length === 0 && (
                  <div className="py-6 text-center text-xs text-stone-400">
                    No Duty Leave records granted yet for this academic term.
                  </div>
                )}
              </div>

              <div className="hidden md:block overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-stone-100 text-stone-500 font-semibold">
                      <th className="py-2.5 px-3">Student</th>
                      <th className="py-2.5 px-3">Roll No</th>
                      <th className="py-2.5 px-3">Subject Session</th>
                      <th className="py-2.5 px-3">Event / Reason</th>
                      <th className="py-2.5 px-3 text-right">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stone-100 text-stone-700">
                    {dutyLeaveRecords.map((r) => (
                      <tr key={r.id} className="hover:bg-stone-50/50 transition">
                        <td className="py-3 px-3 font-semibold text-stone-900">{r.student_name}</td>
                        <td className="py-3 px-3 font-mono text-stone-700">{r.roll_number}</td>
                        <td className="py-3 px-3">{r.subject}</td>
                        <td className="py-3 px-3 text-stone-500">{r.remarks}</td>
                        <td className="py-3 px-3 text-right">
                          <span className="px-2.5 py-1 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800 font-bold text-[10px]">
                            DUTY LEAVE (100%)
                          </span>
                        </td>
                      </tr>
                    ))}
                    {dutyLeaveRecords.length === 0 && (
                      <tr>
                        <td colSpan={5} className="py-8 text-center text-stone-400">
                          No Duty Leave records granted yet for this academic term.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {activeTab === 'holidays' && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="bg-white/90 border border-stone-200/80 rounded-3xl p-6 space-y-4 shadow-sm backdrop-blur-xl">
              <div className="flex items-center space-x-2 text-amber-600">
                <Calendar className="h-5 w-5" />
                <h3 className="font-bold text-stone-900 text-sm">Declare Department Holiday</h3>
              </div>
              <p className="text-xs text-stone-500">
                Suspends classroom sessions on fest, workshop, or holiday dates with zero attendance penalty.
              </p>

              <div className="p-3.5 rounded-2xl bg-rose-50 border border-rose-200 flex items-center justify-between gap-2">
                <div>
                  <span className="font-bold text-rose-900 text-xs block">Emergency Closure</span>
                  <span className="text-[11px] text-rose-600">Immediate single-click suspension of today&apos;s classes</span>
                </div>
                <button
                  type="button"
                  onClick={() => setShowEmergencyBox(prev => !prev)}
                  className="px-3 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-bold text-xs transition shadow-sm shrink-0"
                >
                  Instant Off Today
                </button>
              </div>

              {showEmergencyBox && (
                <div className="p-3.5 rounded-2xl bg-rose-50 border border-rose-200 space-y-2.5 shadow-sm">
                  <input
                    type="text"
                    value={emergencyReason}
                    onChange={(e) => setEmergencyReason(e.target.value)}
                    placeholder="Emergency closure reason (e.g. Severe Weather)"
                    className="w-full bg-white border border-rose-200 rounded-xl px-3 py-2 text-xs text-stone-900 focus:outline-none focus:border-rose-500"
                  />
                  <div className="flex items-center gap-2 justify-end">
                    <button
                      type="button"
                      onClick={() => setShowEmergencyBox(false)}
                      className="px-3 py-1.5 rounded-xl bg-white border border-stone-200 text-stone-600 font-bold text-xs cursor-pointer"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      onClick={handleInstantEmergencyOff}
                      className="px-3.5 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-bold text-xs cursor-pointer"
                    >
                      Confirm Suspension
                    </button>
                  </div>
                </div>
              )}

              <form onSubmit={handleCreateHoliday} className="space-y-4 text-xs">
                <div className="space-y-1.5">
                  <label className="text-stone-700 font-semibold">Academic Event Type</label>
                  <select
                    value={holidayEventType}
                    onChange={(e: any) => setHolidayEventType(e.target.value)}
                    className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                  >
                    <option value="HOLIDAY">General / Festival Holiday</option>
                    <option value="PREPARATION_LEAVE">Preparation Leave (PL) — Freeze Attendance</option>
                    <option value="EXAM_PERIOD">University / Semester Exam Period</option>
                    <option value="SEMESTER_BREAK">Semester Break / Vacations</option>
                  </select>
                </div>

                <div className="space-y-1.5">
                  <label className="text-stone-700 font-semibold">Event / Holiday Title</label>
                  <input
                    type="text"
                    required
                    value={holidayTitle}
                    onChange={(e) => setHolidayTitle(e.target.value)}
                    placeholder="e.g. End-Sem Preparation Leave / Diwali / Hackathon"
                    className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                  />
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <div className="space-y-1.5">
                    <label className="text-stone-700 font-semibold">Start Date</label>
                    <input
                      type="date"
                      required
                      value={holidayDate}
                      onChange={(e) => setHolidayDate(e.target.value)}
                      className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <label className="text-stone-700 font-semibold">End Date (Optional)</label>
                    <input
                      type="date"
                      value={holidayEndDate}
                      onChange={(e) => setHolidayEndDate(e.target.value)}
                      placeholder="Optional End Date"
                      className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                    />
                  </div>
                </div>

                <div className="space-y-1.5">
                  <label className="text-stone-700 font-semibold">Description / Notes</label>
                  <textarea
                    rows={3}
                    value={holidayDesc}
                    onChange={(e) => setHolidayDesc(e.target.value)}
                    placeholder="Regular classes suspended for national seminar..."
                    className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                  />
                </div>

                <button
                  type="submit"
                  className="w-full py-3 rounded-2xl bg-stone-900 hover:bg-stone-800 text-white font-bold transition flex items-center justify-center space-x-2 shadow-sm"
                >
                  <Plus className="h-4 w-4 text-stone-300" />
                  <span>Declare Non-Instructional Day</span>
                </button>
              </form>
            </div>

            <div className="lg:col-span-2 bg-white/90 border border-stone-200/80 rounded-3xl p-6 space-y-4 shadow-sm backdrop-blur-xl">
              <h3 className="font-bold text-stone-900 text-sm flex items-center space-x-2">
                <Calendar className="h-4 w-4 text-amber-600" />
                <span>Official Departmental Holidays &amp; Suspensions</span>
              </h3>

              <div className="space-y-3">
                {holidays.map((h) => (
                  <div key={h.id} className="p-4 rounded-2xl bg-stone-50 border border-stone-200 flex items-center justify-between gap-3 shadow-sm">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-bold text-stone-900 text-xs">{h.title}</span>
                        <span className="px-2 py-0.5 rounded-full bg-amber-50 border border-amber-200 text-amber-800 text-[10px] font-bold">
                          {h.end_date ? `${h.date} → ${h.end_date}` : h.date}
                        </span>
                        {h.event_type && h.event_type !== 'HOLIDAY' && (
                          <span className="px-2 py-0.5 rounded-full bg-purple-50 border border-purple-200 text-purple-700 text-[10px] font-bold">
                            {String(h.event_type).replace(/_/g, ' ')}
                          </span>
                        )}
                      </div>
                      <p className="text-xs text-stone-600">{h.description || 'Classes suspended for department.'}</p>
                      <span className="text-[10px] text-stone-400">Declared by: {h.created_by}</span>
                    </div>

                    <button
                      type="button"
                      onClick={() => handleDeleteHoliday(h.id)}
                      className="p-2 rounded-xl bg-rose-50 hover:bg-rose-100 text-rose-700 transition border border-rose-200 shrink-0"
                      title="Remove Holiday"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                ))}
                {holidays.length === 0 && (
                  <div className="py-8 text-center text-stone-400 text-xs">
                    No upcoming holidays scheduled for this department.
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {activeTab === 'proxy' && (
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div className="bg-white/90 border border-stone-200/80 rounded-3xl p-6 space-y-4 shadow-sm backdrop-blur-xl">
              <div className="flex items-center space-x-2 text-blue-600">
                <ArrowRightLeft className="h-5 w-5" />
                <h3 className="font-bold text-stone-900 text-sm">Assign Proxy Faculty</h3>
              </div>
              <p className="text-xs text-stone-500">
                Authorizes a substitute teacher to conduct sessions &amp; take attendance when regular faculty is absent.
              </p>

              <form onSubmit={handleAssignProxy} className="space-y-4 text-xs">
                <div className="space-y-1.5">
                  <label className="text-stone-700 font-semibold">Regular / Absent Faculty</label>
                  <select
                    required
                    value={proxyOrigTeacher || ''}
                    onChange={(e) => setProxyOrigTeacher(e.target.value ? parseInt(e.target.value, 10) : null)}
                    className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                  >
                    <option value="">-- Select Regular Faculty --</option>
                    {teachers.map(t => (
                      <option key={t.id} value={t.id}>{t.full_name} ({t.department})</option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1.5">
                  <label className="text-stone-700 font-semibold">Substitute / Proxy Faculty</label>
                  <select
                    required
                    value={proxySubTeacher || ''}
                    onChange={(e) => setProxySubTeacher(e.target.value ? parseInt(e.target.value, 10) : null)}
                    className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                  >
                    <option value="">-- Select Substitute Faculty --</option>
                    {teachers.filter(t => t.id !== proxyOrigTeacher).map(t => (
                      <option key={t.id} value={t.id}>{t.full_name} ({t.department})</option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1.5">
                  <label className="text-stone-700 font-semibold">Subject / Lecture</label>
                  <select
                    required
                    value={proxySubject || ''}
                    onChange={(e) => setProxySubject(e.target.value ? parseInt(e.target.value, 10) : null)}
                    className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                  >
                    <option value="">-- Select Subject --</option>
                    {subjects.map(s => (
                      <option key={s.id} value={s.id}>{s.code} - {s.name}</option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1.5">
                  <label className="text-stone-700 font-semibold">Date of Proxy</label>
                  <input
                    type="date"
                    required
                    value={proxyDate}
                    onChange={(e) => setProxyDate(e.target.value)}
                    className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="text-stone-700 font-semibold">Reason for Absence</label>
                  <input
                    type="text"
                    value={proxyReason}
                    onChange={(e) => setProxyReason(e.target.value)}
                    placeholder="Optional leave / conference note"
                    className="w-full bg-stone-50 border border-stone-200 rounded-2xl px-3.5 py-2.5 text-stone-900 text-xs focus:outline-none focus:border-stone-400 focus:bg-white"
                  />
                </div>

                <button
                  type="submit"
                  className="w-full py-3 rounded-2xl bg-stone-900 hover:bg-stone-800 text-white font-bold transition flex items-center justify-center space-x-2 shadow-sm"
                >
                  <CheckCircle2 className="h-4 w-4 text-stone-300" />
                  <span>Authorize Proxy Allocation</span>
                </button>
              </form>
            </div>

            <div className="lg:col-span-2 bg-white/90 border border-stone-200/80 rounded-3xl p-6 space-y-4 shadow-sm backdrop-blur-xl">
              <h3 className="font-bold text-stone-900 text-sm flex items-center space-x-2">
                <ArrowRightLeft className="h-4 w-4 text-blue-600" />
                <span>Active Department Proxy Allocations</span>
              </h3>

              <div className="md:hidden space-y-2.5">
                {proxyList.map((p) => (
                  <div key={p.id} className="rounded-2xl bg-stone-50/80 border border-stone-200/80 p-3.5 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-stone-900 truncate">
                        {p.original_teacher} → <span className="text-blue-700">{p.proxy_teacher}</span>
                      </span>
                      <span className="px-2 py-0.5 rounded-full bg-blue-50 border border-blue-200 text-blue-800 font-bold text-[10px] shrink-0">
                        ACTIVE
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-stone-600">
                      <span>{p.subject_name}</span>
                      <span className="font-mono text-stone-400">{p.date}</span>
                    </div>
                  </div>
                ))}
                {proxyList.length === 0 && (
                  <div className="py-6 text-center text-xs text-stone-400">
                    No proxy teaching allocations registered.
                  </div>
                )}
              </div>

              <div className="hidden md:block overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-stone-100 text-stone-500 font-semibold">
                      <th className="py-2.5 px-3">Regular Faculty</th>
                      <th className="py-2.5 px-3">Proxy Faculty</th>
                      <th className="py-2.5 px-3">Subject</th>
                      <th className="py-2.5 px-3">Date</th>
                      <th className="py-2.5 px-3 text-right">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stone-100 text-stone-700">
                    {proxyList.map((p) => (
                      <tr key={p.id} className="hover:bg-stone-50/50 transition">
                        <td className="py-3 px-3 font-semibold text-stone-900">{p.original_teacher}</td>
                        <td className="py-3 px-3 font-bold text-blue-700">{p.proxy_teacher}</td>
                        <td className="py-3 px-3">{p.subject_name}</td>
                        <td className="py-3 px-3 font-mono text-stone-500">{p.date}</td>
                        <td className="py-3 px-3 text-right">
                          <span className="px-2.5 py-1 rounded-full bg-blue-50 border border-blue-200 text-blue-800 font-bold text-[10px]">
                            ACTIVE
                          </span>
                        </td>
                      </tr>
                    ))}
                    {proxyList.length === 0 && (
                      <tr>
                        <td colSpan={5} className="py-8 text-center text-stone-400">
                          No proxy teaching allocations registered.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {activeTab === 'classtests' && (
          <div className="bg-white/90 border border-stone-200/80 rounded-3xl p-6 space-y-6 shadow-sm backdrop-blur-xl">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <h3 className="font-bold text-stone-900 text-sm flex items-center space-x-2">
                  <FileCheck2 className="h-4 w-4 text-emerald-600" />
                  <span>Class Tests &amp; Internal Exam Attendance Tracker</span>
                </h3>
                <p className="text-xs text-stone-500 mt-0.5">
                  Biometric proof of exam appearance and instant absentee alert dispatch for internal assessment compliance.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {testRecords.map((t) => (
                <div key={t.session_id} className="p-5 rounded-2xl bg-stone-50 border border-stone-200 space-y-4 shadow-sm">
                  <div className="flex items-start justify-between">
                    <div>
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 font-bold">
                        {t.subject_code}
                      </span>
                      <h4 className="font-bold text-stone-900 text-sm mt-1">{t.subject_name}</h4>
                      <p className="text-xs text-stone-500">{t.branch} • {t.date}</p>
                    </div>
                    <div className="text-right">
                      <span className="text-xs font-bold text-emerald-700">{t.appeared_count} / {t.total_enrolled} Appeared</span>
                      {t.absent_count > 0 && (
                        <span className="block text-[10px] font-bold text-rose-600 mt-0.5">
                          {t.absent_count} Absent in Exam
                        </span>
                      )}
                    </div>
                  </div>

                  {t.absent_count > 0 && (
                    <div className="space-y-2 pt-2 border-t border-stone-200">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-semibold text-rose-700">Exam Absentees List:</span>
                        <button
                          type="button"
                          onClick={() => handleNotifyTestParents(t.session_id, t.subject_name, t.absentees)}
                          className="px-3 py-1.5 rounded-xl bg-rose-50 hover:bg-rose-100 border border-rose-200 text-rose-700 text-[10px] font-bold transition flex items-center space-x-1 shadow-sm"
                        >
                          <Send className="h-3 w-3" />
                          <span>Send Absentee Alerts to Parents</span>
                        </button>
                      </div>
                      <div className="space-y-1">
                        {(t.absentees || []).map((a: any) => (
                          <div key={a.id} className="text-[11px] text-stone-700 flex items-center justify-between py-1 px-2.5 rounded-xl bg-white border border-stone-200 shadow-sm">
                            <span>{a.name} ({a.roll_number})</span>
                            <span className="text-stone-400 font-mono text-[10px]">{a.phone || 'No phone'}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))}

              {testRecords.length === 0 && (
                <div className="col-span-2 py-12 text-center text-stone-400 text-xs">
                  No class test or exam sessions recorded yet. Faculty can select &quot;Class Test / Exam&quot; in the Faculty Console or mobile app when conducting assessments.
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      <UndoToast
        item={undoItem}
        onDismiss={() => setUndoItem(null)}
        onRestored={(msg) => {
          showToast(msg);
          fetchAllData();
        }}
        onError={(msg) => showToast(`Error: ${msg}`)}
        recoveryHref="/recovery?category=holiday"
      />
    </AppleDeluxeShell>
  );
}
