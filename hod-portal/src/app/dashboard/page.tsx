'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import {
  Laptop,
  Users,
  GraduationCap,
  AlertTriangle,
  Clock,
  Search,
  RefreshCw,
  Download,
  ChevronRight,
  ShieldCheck,
  Calendar,
  BookOpen
} from 'lucide-react';
import { API_BASE_URL, authFetch, authFetchWithRetry } from '@/lib/api';
import { useLiveSyncRefresh } from '@/lib/liveSync';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';
import AttendanceTrendsChart from '@/components/AttendanceTrendsChart';

interface StudentFeedItem {
  roll_number: string;
  name: string;
  section: string;
  avatar: string;
  status: 'Present' | 'Late' | 'Excused';
  time: string;
}

const getClientGreeting = () => {
  const istHourStr = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Kolkata',
    hour: 'numeric',
    hour12: false,
  }).format(new Date());
  const hour = Number(istHourStr) % 24;
  if (hour >= 4 && hour < 12) return { greeting: 'Good morning', icon: '🌅' };
  if (hour >= 12 && hour < 17) return { greeting: 'Good afternoon', icon: '☀️' };
  if (hour >= 17 && hour < 22) return { greeting: 'Good evening', icon: '🌆' };
  return { greeting: 'Good night', icon: '🌙' };
};

export default function HODDashboard() {
  const [loading, setLoading] = useState(false);
  const [initialLoading, setInitialLoading] = useState(true);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  const [departmentName, setDepartmentName] = useState<string>(() => (typeof window !== 'undefined' && localStorage.getItem('hod_department')) || "Department Administration");
  const initialGreeting = getClientGreeting();
  const [greeting, setGreeting] = useState<string>(initialGreeting.greeting);
  const [greetingIcon, setGreetingIcon] = useState<string>(initialGreeting.icon);
  const [activeSchedule, setActiveSchedule] = useState<string>('Academic Curriculum');
  const [hodName, setHodName] = useState<string>(() => (typeof window !== 'undefined' && localStorage.getItem('hod_name')) || 'Head of Department');

  const [semesterStats, setSemesterStats] = useState<any[]>([]);

  const [stats, setStats] = useState({
    enrolled: 0,
    faculty: 0,
    defaulters: 0,
    onTime: '0.0%',
    turnout: '0.0%'
  });

  const [studentFeed, setStudentFeed] = useState<StudentFeedItem[]>([]);

  const getDeptBranch = () => {
    if (typeof window !== 'undefined') {
      const stored = localStorage.getItem('hod_department');
      if (stored && stored !== 'undefined' && stored !== 'null') return stored;
    }
    return '';
  };

  const fetchDepartmentData = async (isManualRetry = false) => {
    try {
      if (isManualRetry) setRetrying(true);
      setLoading(true);
      setFetchError(null);

      if (typeof window !== 'undefined') {
        const cached = localStorage.getItem('hod_name');
        if (cached) setHodName(cached);
        const cachedDept = localStorage.getItem('hod_department');
        if (cachedDept) setDepartmentName(cachedDept);
      }

      const activeBranch = getDeptBranch();
      const results = await Promise.allSettled([
        authFetchWithRetry(`${API_BASE_URL}/management/department/overview?branch=${encodeURIComponent(activeBranch)}`, {}, { maxRetries: 2, delayMs: 600 }),
        authFetchWithRetry(`${API_BASE_URL}/management/telemetry/recent-scans?branch=${encodeURIComponent(activeBranch)}&limit=8`, {}, { maxRetries: 2, delayMs: 600 })
      ]);

      const resDept = results[0].status === 'fulfilled' ? results[0].value : null;
      const resTelemetry = results[1].status === 'fulfilled' ? results[1].value : null;

      if (resDept && resDept.ok) {
        const data = await resDept.json();
        if (data.departmentName) setDepartmentName(data.departmentName);
        if (data.hodName) {
          setHodName(data.hodName);
          if (typeof window !== 'undefined') {
            localStorage.setItem('hod_name', data.hodName);
          }
        }
        if (data.greeting) setGreeting(data.greeting);
        if (data.greetingIcon) setGreetingIcon(data.greetingIcon);
        if (data.activeSchedule) setActiveSchedule(data.activeSchedule);

        setStats(prev => ({
          ...prev,
          turnout: data.overallTurnout ? `${data.overallTurnout}` : prev.turnout,
          enrolled: data.totalEnrolled ?? prev.enrolled,
          defaulters: data.defaulterCount ?? prev.defaulters,
        }));
        if (data.semesterStats && data.semesterStats.length > 0) {
          setSemesterStats(data.semesterStats);
        }
      } else if (!resDept || !resDept.ok) {
        setFetchError('Department overview service returned an unexpected response.');
      }

      if (resTelemetry && resTelemetry.ok) {
        const scans = await resTelemetry.json();
        if (Array.isArray(scans) && scans.length > 0) {
          const mapped: StudentFeedItem[] = scans.slice(0, 6).map((sc: any) => ({
            roll_number: sc.roll_number,
            name: sc.student_name,
            section: sc.room || 'Section A',
            avatar: sc.avatar,
            status: 'Present',
            time: sc.timestamp
          }));
          setStudentFeed(mapped);
        }
      }

    } catch (e: any) {
      console.log("Error synchronizing department metrics:", e);
      setFetchError("Unable to connect to departmental attendance service. Please retry.");
    } finally {
      setLoading(false);
      setInitialLoading(false);
      setRetrying(false);
    }
  };

  useLiveSyncRefresh(() => {
    fetchDepartmentData();
  }, ['attendance', 'sessions', 'grievances', 'directory', 'settings', 'calendar', 'operations']);

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const token = localStorage.getItem('hod_token');
      if (!token || token === 'undefined' || token === 'null' || token === 'demo_hod_token') {
        window.location.href = '/';
        return;
      }
    }
    fetchDepartmentData();

    // 📡 Live Telemetry Heartbeat: Auto-polls SQLite DB every 6s for real-time attendance sync
    const liveInterval = setInterval(async () => {
      if (typeof document !== 'undefined' && document.hidden) return;
      try {
        const activeBranch = getDeptBranch();
        const results = await Promise.allSettled([
          authFetch(`${API_BASE_URL}/management/department/overview?branch=${encodeURIComponent(activeBranch)}`),
          authFetch(`${API_BASE_URL}/management/telemetry/recent-scans?branch=${encodeURIComponent(activeBranch)}&limit=8`)
        ]);

        const resDept = results[0].status === 'fulfilled' ? results[0].value : null;
        const resTelemetry = results[1].status === 'fulfilled' ? results[1].value : null;

        if (resDept && resDept.ok) {
          const data = await resDept.json();
          if (data.departmentName) setDepartmentName(data.departmentName);
          setStats(prev => ({
            ...prev,
            turnout: data.overallTurnout ? `${data.overallTurnout}` : prev.turnout,
            enrolled: data.totalEnrolled ?? prev.enrolled,
            defaulters: data.defaulterCount ?? prev.defaulters,
          }));
          if (data.semesterStats && data.semesterStats.length > 0) {
            setSemesterStats(data.semesterStats);
          }
        }

        if (resTelemetry && resTelemetry.ok) {
          const scans = await resTelemetry.json();
          if (Array.isArray(scans) && scans.length > 0) {
            const mapped: StudentFeedItem[] = scans.slice(0, 6).map((sc: any) => ({
              roll_number: sc.roll_number,
              name: sc.student_name,
              section: sc.room || `${departmentName || 'Academic'} Section A`,
              avatar: sc.avatar,
              status: 'Present',
              time: sc.timestamp
            }));
            setStudentFeed(mapped);
          }
        }
      } catch (e) {
        // Silent background heartbeat catch
      }
    }, 6000);

    return () => clearInterval(liveInterval);
  }, [departmentName]);

  const turnoutFloat = parseFloat(stats.turnout.replace('%', '')) || 0.0;

  const exportDepartmentReport = () => {
    const csvContent = "data:text/csv;charset=utf-8,"
      + "Department,Semester,Sections,Enrolled,Present Today,Turnout,Coordinator\n"
      + semesterStats.map(s => `${departmentName},${s.semester},${s.section},${s.enrolled},${s.present},${s.turnout}%,${s.coordinator}`).join("\n");
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement("a");
    link.setAttribute("href", encodedUri);
    const istDate = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date());
    link.setAttribute("download", `${(departmentName || 'Department').replace(/\s+/g, '_')}_Attendance_${istDate}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  return (
    <AppleDeluxeShell userRole={`Head of Department, ${departmentName || 'Academic'}`} userName={hodName}>

      {/* ☀️ Top Contextual Smart Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-1">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-stone-900 flex flex-wrap items-center gap-2.5">
            <span>{greeting}, {hodName}</span>
            <span>{greetingIcon}</span>
            {activeSchedule && (
              <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-stone-100 text-stone-700 border border-stone-200">
                {activeSchedule}
              </span>
            )}
          </h1>
          <p className="text-xs text-stone-500 mt-1 font-medium">
            Department Operations Overview • {new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }).format(new Date())}
          </p>
        </div>

        <div className="flex items-center space-x-2">
          <button
            onClick={() => fetchDepartmentData()}
            className="p-2.5 rounded-2xl bg-stone-100 hover:bg-stone-200 text-stone-600 transition shadow-2xs"
            title="Refresh Matrices"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin text-teal-600' : ''}`} />
          </button>
          <button
            onClick={exportDepartmentReport}
            className="px-3.5 py-2 rounded-2xl bg-white border border-stone-200 hover:bg-stone-50 text-xs font-semibold text-stone-700 shadow-2xs transition flex items-center space-x-1.5"
          >
            <Download className="h-3.5 w-3.5 text-stone-500" />
            <span>Export CSV</span>
          </button>
        </div>
      </div>

      {/* ⚠️ Actionable Connection Recovery Banner */}
      {fetchError && (
        <div className="rounded-2xl bg-rose-50/90 border border-rose-200/90 p-3.5 sm:p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 shadow-xs">
          <div className="flex items-center space-x-3">
            <div className="h-8 w-8 rounded-xl bg-rose-100 text-rose-600 flex items-center justify-center shrink-0">
              <AlertTriangle className="h-4 w-4" />
            </div>
            <div>
              <p className="text-xs font-bold text-rose-900">Department Attendance Connection Error</p>
              <p className="text-[11px] text-rose-700">{fetchError}</p>
            </div>
          </div>
          <button
            onClick={() => fetchDepartmentData(true)}
            disabled={retrying}
            className="px-3.5 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold transition flex items-center space-x-1.5 shadow-xs disabled:opacity-50 shrink-0"
          >
            <RefreshCw className={`h-3 w-3 ${retrying ? 'animate-spin' : ''}`} />
            <span>{retrying ? 'Re-syncing...' : 'Retry Sync'}</span>
          </button>
        </div>
      )}

      {/* 🔍 Inline Spotlight Quick-Search Trigger Pill */}
      <div
        onClick={() => {
          if (typeof window !== 'undefined') {
            window.dispatchEvent(new CustomEvent('open-spotlight-search'));
            window.dispatchEvent(new CustomEvent('open-spotlight'));
          }
        }}
        className="w-full rounded-2xl bg-stone-50/90 hover:bg-white border border-stone-200/80 px-4 py-2.5 flex items-center justify-between cursor-pointer transition shadow-2xs group"
      >
        <div className="flex items-center space-x-2.5 text-xs text-stone-400 group-hover:text-stone-600">
          <Search className="h-4 w-4 text-stone-400 group-hover:text-stone-700 transition" />
          <span className="font-medium">Spotlight quick-search</span>
        </div>
        <kbd className="px-2 py-0.5 rounded-lg bg-stone-200/60 border border-stone-300/60 text-[10px] font-mono font-bold text-stone-600">
          Cmd+K
        </kbd>
      </div>

      {initialLoading ? (
        <div className="space-y-6">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-4.5">
            {[...Array(5)].map((_, i) => (
              <div key={i} className="rounded-3xl bg-white border border-stone-200/70 p-5 shadow-xs h-48 flex flex-col justify-between animate-pulse">
                <div className="h-9 w-9 rounded-2xl bg-stone-100"></div>
                <div className="space-y-2">
                  <div className="h-7 w-24 bg-stone-200/80 rounded-lg"></div>
                  <div className="h-3 w-16 bg-stone-100 rounded-md"></div>
                </div>
              </div>
            ))}
          </div>
          <div className="h-72 rounded-3xl bg-white border border-stone-200/70 p-8 animate-pulse flex flex-col items-center justify-center space-y-3">
            <RefreshCw className="h-6 w-6 animate-spin text-teal-600" />
            <span className="text-xs font-semibold text-stone-500">Synchronizing Department Curriculum & Real-Time Scans...</span>
          </div>
        </div>
      ) : (
        <>
          {/* ⭕ Top Widgets Deck: Overall Attendance + 4 Tinted Pastel Squircle Tiles */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-4.5">

            {/* Widget 1: Overall Attendance Card */}
            <div className="rounded-3xl bg-white border border-stone-200/80 p-5 shadow-xs flex flex-col justify-between items-center text-center relative overflow-hidden group">
              <div className="w-full flex justify-between items-center mb-1">
                <span className="text-xs font-bold text-stone-800">Overall Attendance</span>
                <span className="h-2 w-2 rounded-full bg-teal-500 animate-pulse"></span>
              </div>

              <div className="relative w-36 h-36 flex items-center justify-center my-1">
                {/* SVG Activity Ring with Sunset Coral to Violet gradient */}
                <svg className="w-full h-full transform -rotate-90" viewBox="0 0 100 100">
                  <circle
                    cx="50"
                    cy="50"
                    r="38"
                    className="text-stone-100 stroke-current"
                    strokeWidth="10"
                    fill="transparent"
                  />
                  <circle
                    cx="50"
                    cy="50"
                    r="38"
                    className="stroke-current"
                    strokeWidth="10"
                    strokeDasharray="238.7"
                    strokeDashoffset={238.7 * (1 - Math.min(Math.max(turnoutFloat / 100, 0), 1))}
                    strokeLinecap="round"
                    fill="transparent"
                    stroke="url(#deluxeSunsetGradientHOD)"
                  />
                  <defs>
                    <linearGradient id="deluxeSunsetGradientHOD" x1="0%" y1="0%" x2="100%" y2="100%">
                      <stop offset="0%" stopColor="#f97316" />
                      <stop offset="50%" stopColor="#14b8a6" />
                      <stop offset="100%" stopColor="#8b5cf6" />
                    </linearGradient>
                  </defs>
                </svg>
                <div className="absolute flex flex-col items-center justify-center">
                  <span className="text-2xl font-extrabold text-stone-900 tracking-tight">
                    {stats.turnout}
                  </span>
                  <span className="text-[11px] font-semibold text-teal-700 mt-0.5">
                    On Track
                  </span>
                </div>
              </div>

              <div className="w-full text-center text-[10px] text-stone-400 font-medium">
                {departmentName || 'Academic'} Minimum Required: 75.0%
              </div>
            </div>

            {/* Widget 2: 🪻 Enrolled Students (Pastel Lilac Card) */}
            <div className="rounded-3xl bg-[#F3EFFE] border border-purple-200/60 p-5 shadow-xs flex flex-col justify-between transition-all hover:scale-[1.01]">
              <div className="h-9 w-9 rounded-2xl bg-purple-100/90 text-purple-600 flex items-center justify-center mb-4">
                <GraduationCap className="h-5 w-5" />
              </div>
              <div>
                <div className="text-2xl sm:text-3xl font-extrabold text-stone-900 tracking-tight">
                  {stats.enrolled.toLocaleString()}
                </div>
                <div className="text-xs font-semibold text-stone-600 mt-0.5">
                  {departmentName || 'Dept'} Enrolled
                </div>
              </div>
            </div>

            {/* Widget 3: 🩵 Faculty (Pastel Sky Blue Card) */}
            <div className="rounded-3xl bg-[#EDF6FE] border border-blue-200/60 p-5 shadow-xs flex flex-col justify-between transition-all hover:scale-[1.01]">
              <div className="h-9 w-9 rounded-2xl bg-blue-100/90 text-blue-600 flex items-center justify-center mb-4">
                <Users className="h-5 w-5" />
              </div>
              <div>
                <div className="text-2xl sm:text-3xl font-extrabold text-stone-900 tracking-tight">
                  {stats.faculty}
                </div>
                <div className="text-xs font-semibold text-stone-600 mt-0.5">
                  {departmentName || 'Dept'} Faculty
                </div>
              </div>
            </div>

            {/* Widget 4: 🍑 Defaulters (Pastel Coral Peach Card) */}
            <div className="rounded-3xl bg-[#FEF1F0] border border-rose-200/60 p-5 shadow-xs flex flex-col justify-between transition-all hover:scale-[1.01]">
              <div className="h-9 w-9 rounded-2xl bg-rose-100/90 text-rose-600 flex items-center justify-center mb-4">
                <AlertTriangle className="h-5 w-5" />
              </div>
              <div>
                <div className="text-2xl sm:text-3xl font-extrabold text-stone-900 tracking-tight">
                  {stats.defaulters}
                </div>
                <div className="text-xs font-semibold text-stone-600 mt-0.5">
                  Defaulters (&lt;75%)
                </div>
              </div>
            </div>

            {/* Widget 5: 🍃 On-Time Punctuality (Pastel Mint Green Card) */}
            <div className="rounded-3xl bg-[#EFFBF5] border border-emerald-200/60 p-5 shadow-xs flex flex-col justify-between transition-all hover:scale-[1.01]">
              <div className="h-9 w-9 rounded-2xl bg-emerald-100/90 text-emerald-600 flex items-center justify-center mb-4">
                <Clock className="h-5 w-5" />
              </div>
              <div>
                <div className="text-2xl sm:text-3xl font-extrabold text-stone-900 tracking-tight">
                  {stats.onTime}
                </div>
                <div className="text-xs font-semibold text-stone-600 mt-0.5">
                  Lab Turnout
                </div>
              </div>
            </div>

          </div>

          {/* 📋 Student Live-Feed Table Card (Exact match to Reference Image) */}
          <div className="rounded-3xl bg-white border border-stone-200/80 p-6 shadow-xs space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-sm font-bold text-stone-900">Recent Attendance Activity</h2>
                <p className="text-[11px] text-stone-400">Recent student check-ins and attendance records for {departmentName || 'department'} classes</p>
              </div>
              <span className="text-[11px] font-semibold text-teal-800 bg-teal-50 px-2.5 py-0.5 rounded-full border border-teal-200/60">
                {departmentName || 'Department'} • Active
              </span>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-stone-100 text-stone-400 font-semibold text-[11px]">
                    <th className="pb-3 pl-2">Roll Number</th>
                    <th className="pb-3">Student Name</th>
                    <th className="pb-3 text-right pr-4">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100/70 font-medium">
                  {studentFeed.length === 0 ? (
                    <tr>
                      <td colSpan={3} className="py-8 text-center text-stone-400 text-xs">
                        No active student scans recorded today.
                      </td>
                    </tr>
                  ) : (
                    studentFeed.map((item) => {
                      let badgeClass = 'bg-[#DCFCE7] text-[#166534]';
                      if (item.status === 'Late') badgeClass = 'bg-[#FEE2E2] text-[#991B1B]';
                      if (item.status === 'Excused') badgeClass = 'bg-[#FEF3C7] text-[#92400E]';

                      return (
                        <tr key={item.roll_number} className="hover:bg-stone-50/70 transition-colors">
                          {/* Roll & Avatar */}
                          <td className="py-3 pl-2 flex items-center space-x-3">
                            <img
                              src={item.avatar}
                              alt={item.name}
                              className="h-8 w-8 rounded-full object-cover border border-stone-200 shrink-0"
                            />
                            <span className="font-mono font-bold text-stone-900">{item.roll_number}</span>
                          </td>

                          {/* Name & Section */}
                          <td className="py-3">
                            <div className="text-stone-900 font-semibold">{item.name}</div>
                            <div className="text-[10px] text-stone-400">{item.section}</div>
                          </td>

                          {/* Pill Status */}
                          <td className="py-3 text-right pr-4">
                            <span className={`px-3 py-1 rounded-full text-xs font-bold inline-flex items-center ${badgeClass}`}>
                              {item.status}
                            </span>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>

          {/* 📊 Semester Breakdown & Weekly Trends Chart */}
          <div className="rounded-3xl bg-white border border-stone-200/80 p-6 shadow-xs space-y-5">
            <div className="flex items-center justify-between">
              <div>
                <h2 className="text-sm font-bold text-stone-900">{departmentName || 'Department'} Semester Turnout Breakdown</h2>
                <p className="text-xs text-stone-400 mt-0.5">Classroom & Lab performance by batch coordinator</p>
              </div>
              <div className="flex items-center space-x-3">
                <Link
                  href="/timetable"
                  className="text-xs font-semibold text-teal-700 hover:text-teal-900 bg-teal-50 border border-teal-200/80 px-3 py-1 rounded-full transition"
                >
                  Timetable & Duration
                </Link>
                <Link
                  href="/classes"
                  className="text-xs font-semibold text-teal-700 hover:text-teal-900 flex items-center space-x-1"
                >
                  <span>View All Classes</span>
                  <ChevronRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </div>

            {semesterStats.length === 0 ? (
              <div className="p-8 text-center bg-stone-50 rounded-2xl border border-stone-200/70 text-stone-400 text-xs">
                No semester cohorts currently active. Classes will display here once academic terms commence.
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                {semesterStats.map((sem: any, idx: number) => {
                  const pct = sem.turnout ?? 0.0;
                  return (
                    <div key={idx} className="p-4 rounded-2xl bg-stone-50 border border-stone-200/70 space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold text-stone-800">{sem.semester}</span>
                        <span className={`text-xs font-bold px-2 py-0.5 rounded-full ${pct >= 75 ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-100 text-rose-800'
                          }`}>
                          {pct}%
                        </span>
                      </div>
                      <div className="w-full bg-stone-200 rounded-full h-1.5 overflow-hidden">
                        <div
                          className={`h-full rounded-full ${pct >= 75 ? 'bg-teal-600' : 'bg-rose-500'}`}
                          style={{ width: `${Math.min(pct, 100)}%` }}
                        />
                      </div>
                      <div className="flex justify-between text-[10px] text-stone-400">
                        <span>{sem.section}</span>
                        <span>Coord: {sem.coordinator}</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {/* Trends Chart */}
            <div className="pt-4 border-t border-stone-100">
              <AttendanceTrendsChart />
            </div>
          </div>
        </>
      )}

    </AppleDeluxeShell>
  );
}
