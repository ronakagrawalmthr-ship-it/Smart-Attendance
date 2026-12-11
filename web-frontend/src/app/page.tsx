'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import {
  ScanFace,
  ShieldCheck,
  GraduationCap,
  Building2,
  Smartphone,
  CheckCircle2,
  Sparkles,
  ArrowRight,
  Activity,
  Mail,
  Database,
  Fingerprint,
  ExternalLink,
  ChevronRight,
  Zap,
  Lock,
  Settings,
  Search,
  Users
} from 'lucide-react';
import { motion } from 'framer-motion';
import SpotlightSearch from '@/components/SpotlightSearch';
import { API_BASE_URL, authFetch, getAdminPortalUrl, getStudentPortalUrl, getHodPortalUrl } from '@/lib/api';

export default function Home() {
  const [backendStatus, setBackendStatus] = useState<'checking' | 'online' | 'offline'>('checking');
  const [spotlightOpen, setSpotlightOpen] = useState(false);
  const [institutionName, setInstitutionName] = useState<string>('');
  const [adminUrl, setAdminUrl] = useState(getAdminPortalUrl());
  const [studentUrl, setStudentUrl] = useState(getStudentPortalUrl());
  const [hodUrl, setHodUrl] = useState(getHodPortalUrl());
  const [liveKpi, setLiveKpi] = useState<{
    students: number;
    faculty: number;
    departments: number;
    turnout: string;
  }>({
    students: 0,
    faculty: 0,
    departments: 0,
    turnout: '0.0%'
  });
  const [specialDayHeadline, setSpecialDayHeadline] = useState<string>('');
  const [ssoTokens, setSsoTokens] = useState<{ admin_token?: string; hod_token?: string; student_token?: string }>(() =>
    typeof window !== 'undefined'
      ? {
          admin_token: localStorage.getItem('admin_token') || undefined,
          hod_token: localStorage.getItem('hod_token') || undefined,
          student_token: localStorage.getItem('student_token') || undefined,
        }
      : {}
  );

  const getSsoUrl = (baseUrl: string, tokenKey?: 'admin_token' | 'hod_token' | 'student_token') => {
    if (!tokenKey) return baseUrl;
    const token = ssoTokens[tokenKey];
    if (!token) return baseUrl;
    const separator = baseUrl.includes('?') ? '&' : '?';
    return `${baseUrl}${separator}token=${encodeURIComponent(token)}`;
  };

  useEffect(() => {
    authFetch(`${API_BASE_URL}/`)
      .then(res => res.ok ? setBackendStatus('online') : setBackendStatus('offline'))
      .catch(() => setBackendStatus('offline'));

    authFetch(`${API_BASE_URL}/setup/status`)
      .then(res => res.json())
      .then(data => {
        if (data?.institution_name) {
          setInstitutionName(data.institution_name);
        }
      })
      .catch(() => { });

    const staffToken = typeof window !== 'undefined' ? (localStorage.getItem('admin_token') || localStorage.getItem('hod_token')) : null;
    if (staffToken) {
      authFetch(`${API_BASE_URL}/management/college/kpi-stats`, {
        headers: { Authorization: `Bearer ${staffToken}` },
      })
        .then(res => (res.ok ? res.json() : null))
        .then(data => {
          if (data) {
            setLiveKpi({
              students: data.totalStudents ?? 0,
              faculty: data.totalFaculty ?? 0,
              departments: data.totalDepartments ?? 0,
              turnout: data.overallTurnout ?? '0.0%'
            });
          }
        })
        .catch(() => { });
    }

    authFetch(`${API_BASE_URL}/calendar/special-day`)
      .then(res => res.json())
      .then(data => {
        if (data?.headline) setSpecialDayHeadline(data.headline);
      })
      .catch(() => { });
  }, []);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setSpotlightOpen(prev => !prev);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  const portals = [
    {
      id: 'student-register',
      title: 'Student Face Registration',
      category: 'New Student Setup',
      desc: 'Quick webcam face setup with live liveness check so classroom attendance works securely without storing raw photos.',
      href: '/register',
      icon: ScanFace,
      iconBg: 'bg-blue-50 text-blue-600 border border-blue-200/60',
      tag: 'Webcam Ready',
      buttonText: 'Open Face Registration',
      features: ['Real-time face detection', 'Liveness detection', 'Creates the student account automatically']
    },
    {
      id: 'student-portal',
      title: 'Student Academic Portal',
      category: 'Self-Service & Transparency',
      desc: 'Individual attendance percentage gauge, subject-by-subject threshold monitoring (<75%), and transparent absence dispute / grievance filing.',
      href: '/student',
      externalPortUrl: getSsoUrl(studentUrl, 'student_token'),
      icon: GraduationCap,
      iconBg: 'bg-emerald-50 text-emerald-600 border border-emerald-200/60',
      tag: 'Active',
      buttonText: 'Access Student Portal',
      features: ['Live % breakdown against 75% cutoff', 'File an attendance grievance', 'Always up to date']
    },
    {
      id: 'hod-portal',
      title: 'Department HOD Portal',
      category: 'Administration & Governance',
      desc: 'Live department matrices, automated defaulter list (<75%), holiday announcements with email notifications, and semester archiving.',
      href: '/hod',
      externalPortUrl: getSsoUrl(hodUrl, 'hod_token'),
      icon: Building2,
      iconBg: 'bg-purple-50 text-purple-600 border border-purple-200/60',
      tag: 'Active',
      buttonText: 'Open Department HOD Portal',
      features: ['Automated parent email notifications', 'Audited semester lifecycle archiving', 'Defaulter list exports']
    },
    {
      id: 'admin-portal',
      title: 'College Administrator Portal',
      category: 'College Administration',
      desc: 'Manage all academic departments, student and faculty records, attendance alerts, and campus announcements.',
      href: getSsoUrl(adminUrl, 'admin_token'),
      isExternal: true,
      icon: Building2,
      iconBg: 'bg-rose-50 text-rose-600 border border-rose-200/60',
      tag: 'Active',
      buttonText: 'Open Administrator Portal',
      features: ['All Academic Departments', 'Faculty & Student Directory', 'Accreditation & Compliance Snapshots']
    },
    {
      id: 'teacher-kiosk',
      title: 'Teacher Attendance Portal',
      category: 'Attendance Entry',
      desc: 'Select any class, semester, and section, then choose a regular subject or a guest lecture with a custom teacher. Attendance is sent to the HOD instantly.',
      href: '/teacher',
      isExternal: false,
      icon: Smartphone,
      iconBg: 'bg-amber-50 text-amber-600 border border-amber-200/60',
      tag: 'Live',
      buttonText: 'Open Teacher Attendance Portal',
      features: ['Dynamic Branch/Sem/Sec Selection', 'Regular vs Guest Lecture Modes', 'Shows who took each class']
    }
  ];

  return (
    <div className="min-h-[100dvh] bg-[#FAF7F2] text-stone-900 font-sans selection:bg-stone-200 selection:text-stone-900 antialiased pl-[env(safe-area-inset-left)] pr-[env(safe-area-inset-right)]">
      {/* Sticky Unified Top Wrapper (Dynamic Island + Navigation Bar never overlap on narrow screens) */}
      <div className="sticky top-0 z-50">
        {/* Dynamic Island Banner */}
        <div className="bg-[#FAF7F2]/90 backdrop-blur-xl py-1.5 sm:py-2 px-3 sm:px-4 flex justify-center border-b border-stone-200/40 pointer-events-none">
          <div className="pointer-events-auto bg-stone-900/95 hover:bg-stone-900 text-white px-4 sm:px-5 py-1.5 sm:py-2 rounded-full text-[11px] sm:text-xs font-semibold shadow-lg backdrop-blur-xl border border-stone-800 flex items-center space-x-2.5 sm:space-x-3 transition-all max-w-full">
            <span className="relative flex h-2 w-2 shrink-0">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
              <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
            </span>
            <span className="tracking-wide truncate">
              {institutionName || 'Campus'}: {specialDayHeadline || 'All portals online'}
            </span>
            <span className="text-[10px] bg-stone-800 px-2 py-0.5 rounded-full text-stone-300 font-mono shrink-0">
              {backendStatus === 'online' ? 'ONLINE' : backendStatus === 'checking' ? 'SYNCING' : 'OFFLINE'}
            </span>
          </div>
        </div>

        {/* Top Navigation Bar */}
        <header className="backdrop-blur-xl bg-white/80 border-b border-stone-200/70 px-4 sm:px-6 py-3 sm:py-3.5 transition-all">
          <div className="max-w-7xl mx-auto flex items-center justify-between">
            <div className="flex items-center space-x-3">
              <div className="h-10 w-10 rounded-2xl bg-stone-900 text-white flex items-center justify-center shadow-md shadow-stone-900/10">
                <ScanFace className="h-5 w-5" />
              </div>
              <div>
                <div className="flex items-center space-x-2">
                  <span className="font-extrabold text-base tracking-tight text-stone-900">Smart Attendance</span>
                  <span className="hidden sm:inline-block text-[10px] uppercase font-bold tracking-widest px-2 py-0.5 rounded-full bg-stone-100 text-stone-600 border border-stone-200">
                    College Edition
                  </span>
                </div>
                <p className="text-[11px] text-stone-500 font-medium">Face-based attendance</p>
              </div>
            </div>

            {/* Interactive Spotlight Universal Search Trigger */}
            <button
              onClick={() => setSpotlightOpen(true)}
              className="hidden lg:flex items-center space-x-2 bg-stone-100/90 hover:bg-stone-200/80 text-stone-500 hover:text-stone-800 px-3.5 py-1.5 rounded-full text-xs border border-stone-200/80 shadow-inner w-64 transition text-left cursor-pointer group"
              title="Press Cmd+K or Ctrl+K to open Universal Database Search"
            >
              <Search className="h-3.5 w-3.5 text-stone-400 group-hover:text-stone-700 shrink-0 transition" />
              <span className="text-stone-400 group-hover:text-stone-700 transition">Search campus database...</span>
              <kbd className="ml-auto font-mono text-[10px] bg-white px-1.5 py-0.5 rounded border border-stone-200 text-stone-500 shadow-2xs">⌘K</kbd>
            </button>

            <div className="flex items-center space-x-2">
              <button
                onClick={() => setSpotlightOpen(true)}
                className="lg:hidden p-2 rounded-2xl bg-stone-100 hover:bg-stone-200 text-stone-600 border border-stone-200/60 transition"
                title="Search database (Cmd+K)"
              >
                <Search className="h-4 w-4" />
              </button>
              <Link
                href="/login"
                className="flex items-center space-x-1.5 text-xs font-semibold px-3.5 py-2 rounded-2xl bg-stone-900 hover:bg-stone-800 text-white transition shadow-sm"
                title="Sign In with Faculty Email and Password"
              >
                <Lock className="h-3.5 w-3.5 text-stone-300" />
                <span>Faculty Login</span>
              </Link>
              <Link
                href="/teacher"
                className="flex items-center space-x-1.5 text-xs font-semibold px-3 py-2 rounded-2xl bg-white hover:bg-stone-50 text-stone-800 border border-stone-200 transition shadow-sm"
              >
                <ScanFace className="h-4 w-4 text-stone-600" />
                <span className="hidden sm:inline">Teacher Terminal</span>
              </Link>
              <a
                href={getSsoUrl(adminUrl, 'admin_token')}
                target="_blank"
                rel="noopener noreferrer"
                className="hidden md:flex items-center space-x-1.5 text-xs font-semibold px-3 py-2 rounded-2xl bg-white hover:bg-stone-50 text-stone-700 border border-stone-200 transition shadow-sm"
                title="Open Administrator Portal"
              >
                <Building2 className="h-3.5 w-3.5 text-rose-500" />
                <span>Admin</span>
              </a>
              <a
                href={getSsoUrl(hodUrl, 'hod_token')}
                target="_blank"
                rel="noopener noreferrer"
                className="hidden md:flex items-center space-x-1.5 text-xs font-semibold px-3 py-2 rounded-2xl bg-white hover:bg-stone-50 text-stone-700 border border-stone-200 transition shadow-sm"
                title="Open Department HOD Portal"
              >
                <Building2 className="h-3.5 w-3.5 text-purple-600" />
                <span>HOD</span>
              </a>
              <a
                href={getSsoUrl(studentUrl, 'student_token')}
                target="_blank"
                rel="noopener noreferrer"
                className="hidden md:flex items-center space-x-1.5 text-xs font-semibold px-3 py-2 rounded-2xl bg-white hover:bg-stone-50 text-stone-700 border border-stone-200 transition shadow-sm"
                title="Open Student Academic Portal"
              >
                <GraduationCap className="h-3.5 w-3.5 text-emerald-600" />
                <span>Student</span>
              </a>
              <Link
                href="/settings"
                className="flex items-center space-x-1.5 text-xs font-semibold px-3.5 py-2 rounded-2xl bg-stone-100 hover:bg-stone-200 text-stone-700 border border-stone-200/80 transition shadow-sm"
                title="System Settings & Services"
              >
                <Settings className="h-4 w-4 text-stone-500" />
                <span>Settings</span>
              </Link>
            </div>
          </div>
        </header>
      </div>

        {/* Main Hero Section */}
        <main className="relative max-w-7xl mx-auto px-6 pt-10 pb-20">
          <motion.div


            transition={{ duration: 0.5 }}
            className="text-center max-w-3xl mx-auto mb-16"
          >
            <div className="inline-flex items-center space-x-2 px-4 py-1.5 rounded-full bg-white border border-stone-200 text-stone-700 text-xs font-medium mb-6 shadow-sm">
              <Sparkles className="h-3.5 w-3.5 text-amber-500" />
              <span>Attendance that can&apos;t be faked, even offline</span>
            </div>

            <h1 className="text-4xl sm:text-6xl font-extrabold tracking-tight text-stone-900 mb-6 leading-[1.1]">
              Institutional Attendance <br />
              <span className="text-stone-500 font-semibold">
                Built for Universities
              </span>
            </h1>

            <p className="text-stone-600 text-base sm:text-lg leading-relaxed mb-8">
              No more manual roll calls or proxy attendance. Uses face recognition, rotating QR codes, and live class dashboards.
            </p>

            {/* System Spec Badges */}
            <div className="flex flex-wrap justify-center gap-3 text-xs text-stone-700 font-medium">
              <div className="flex items-center space-x-1.5 px-4 py-2 rounded-2xl bg-white border border-stone-200/80 shadow-sm">
                <Fingerprint className="h-4 w-4 text-blue-600" />
                <span>Secure Face Recognition</span>
              </div>
              <div className="flex items-center space-x-1.5 px-4 py-2 rounded-2xl bg-white border border-stone-200/80 shadow-sm">
                <ShieldCheck className="h-4 w-4 text-indigo-600" />
                <span>Live Liveness Check</span>
              </div>
              <div className="flex items-center space-x-1.5 px-4 py-2 rounded-2xl bg-white border border-stone-200/80 shadow-sm">
                <Mail className="h-4 w-4 text-purple-600" />
                <span>Automated Email Dispatch</span>
              </div>
              <div className="flex items-center space-x-1.5 px-4 py-2 rounded-2xl bg-white border border-stone-200/80 shadow-sm">
                <Database className="h-4 w-4 text-emerald-600" />
                <span>PostgreSQL / Docker Ready</span>
              </div>
            </div>

            {/* Live Real-Time Database Metrics Strip */}
            <div className="flex flex-wrap items-center justify-center gap-2 sm:gap-3 mt-6">
              <div className="flex items-center space-x-2 px-3.5 py-1.5 rounded-full bg-white border border-stone-200/80 shadow-xs text-xs font-semibold text-stone-800">
                <GraduationCap className="h-4 w-4 text-emerald-600" />
                <span>{liveKpi.students} Students Enrolled</span>
              </div>
              <div className="flex items-center space-x-2 px-3.5 py-1.5 rounded-full bg-white border border-stone-200/80 shadow-xs text-xs font-semibold text-stone-800">
                <Users className="h-4 w-4 text-purple-600" />
                <span>{liveKpi.faculty} Appointed Faculty</span>
              </div>
              <div className="flex items-center space-x-2 px-3.5 py-1.5 rounded-full bg-white border border-stone-200/80 shadow-xs text-xs font-semibold text-stone-800">
                <Building2 className="h-4 w-4 text-blue-600" />
                <span>{liveKpi.departments} Engineering Branches</span>
              </div>
              <div className="flex items-center space-x-2 px-3.5 py-1.5 rounded-full bg-emerald-50 border border-emerald-200/80 shadow-xs text-xs font-semibold text-emerald-800">
                <Activity className="h-4 w-4 text-emerald-600 animate-pulse" />
                <span>{liveKpi.turnout} Live Turnout</span>
              </div>
            </div>
          </motion.div>

          {/* Portal Grid */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-8 mb-16">
            {portals.map((portal, index) => {
              const IconComponent = portal.icon;
              return (
                <motion.div
                  key={portal.id}


                  transition={{ duration: 0.4, delay: index * 0.08 }}
                  className="group relative rounded-3xl bg-white/85 border border-stone-200/80 hover:border-stone-300 p-8 flex flex-col justify-between transition-all duration-300 hover:shadow-xl shadow-sm backdrop-blur-xl overflow-hidden"
                >
                  <div>
                    <div className="flex items-center justify-between mb-6">
                      <div className={`h-14 w-14 rounded-2xl ${portal.iconBg} flex items-center justify-center shadow-sm`}>
                        <IconComponent className="h-7 w-7" />
                      </div>
                      <span className="text-xs font-semibold px-3 py-1 rounded-full bg-stone-100 text-stone-600 border border-stone-200">
                        {portal.tag}
                      </span>
                    </div>

                    <span className="text-[11px] uppercase font-bold tracking-wider text-stone-400 mb-1 block">
                      {portal.category}
                    </span>
                    <h2 className="text-2xl font-bold text-stone-900 mb-3 group-hover:text-stone-700 transition">
                      {portal.title}
                    </h2>
                    <p className="text-stone-600 text-sm leading-relaxed mb-6">
                      {portal.desc}
                    </p>

                    <div className="space-y-2.5 mb-8">
                      {portal.features.map((feat, fIndex) => (
                        <div key={fIndex} className="flex items-center space-x-2 text-xs text-stone-700">
                          <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0" />
                          <span>{feat}</span>
                        </div>
                      ))}
                    </div>
                  </div>

                  <div className="flex flex-col sm:flex-row items-center gap-2.5 pt-4 border-t border-stone-100">
                    {portal.isExternal ? (
                      <a
                        href={portal.href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="w-full py-3 px-5 rounded-2xl font-semibold text-sm flex items-center justify-center space-x-2 bg-stone-900 hover:bg-stone-800 text-white transition duration-200 shadow-sm"
                      >
                        <span>{portal.buttonText}</span>
                        <ExternalLink className="h-4 w-4 text-stone-300 group-hover:text-white transition" />
                      </a>
                    ) : (
                      <div className="flex-1 flex flex-col sm:flex-row gap-2 w-full">
                        <Link
                          href={portal.href}
                          className="flex-1 w-full py-3 px-5 rounded-2xl font-semibold text-sm flex items-center justify-center space-x-2 bg-stone-900 hover:bg-stone-800 text-white shadow-sm transition duration-200 hover:scale-[1.01]"
                        >
                          <span>{portal.buttonText}</span>
                          <ArrowRight className="h-4 w-4 transform group-hover:translate-x-1 transition text-stone-300" />
                        </Link>
                        {portal.id === 'teacher-kiosk' && (
                          <Link
                            href="/login"
                            className="py-3 px-4 rounded-2xl font-semibold text-xs flex items-center justify-center space-x-1.5 bg-stone-100 hover:bg-stone-200 text-stone-700 border border-stone-200/80 transition shadow-sm whitespace-nowrap"
                            title="Sign in with teacher ID & password"
                          >
                            <Lock className="h-3.5 w-3.5 text-stone-500" />
                            <span>Faculty Sign In</span>
                          </Link>
                        )}
                      </div>
                    )}

                    {portal.externalPortUrl && (
                      <a
                        href={portal.externalPortUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="w-full sm:w-auto py-3 px-4 rounded-2xl font-semibold text-xs flex items-center justify-center space-x-1.5 bg-stone-100 hover:bg-stone-200 text-stone-700 border border-stone-200/80 transition shadow-sm whitespace-nowrap"
                        title="Launch standalone portal in new window"
                      >
                        <span>Open Portal</span>
                        <ExternalLink className="h-3.5 w-3.5 text-stone-500" />
                      </a>
                    )}
                  </div>
                </motion.div>
              );
            })}
          </div>

          {/* Real-World Operational Architecture Banner */}
          <div className="rounded-3xl bg-gradient-to-r from-stone-100 via-white to-stone-100 border border-stone-200/80 p-8 shadow-sm backdrop-blur-xl">
            <div className="flex flex-col lg:flex-row items-center justify-between gap-6">
              <div className="space-y-2 text-center lg:text-left">
                <div className="flex items-center justify-center lg:justify-start space-x-2">
                  <Zap className="h-5 w-5 text-amber-500" />
                  <h3 className="text-lg font-bold text-stone-900">All Systems Connected</h3>
                </div>
                <p className="text-stone-600 text-xs sm:text-sm max-w-2xl leading-relaxed">
                  Every feature is live: secure sign-in, face verification, automatic student account creation, <span className="font-semibold text-stone-800">email notifications</span>, and PostgreSQL support.
                </p>
              </div>

              <div className="flex flex-wrap items-center justify-center gap-3">
                <Link
                  href="/register"
                  className="px-5 py-2.5 rounded-2xl bg-stone-900 hover:bg-stone-800 text-white text-xs font-semibold shadow-sm transition flex items-center space-x-2"
                >
                  <span>Open Face Registration</span>
                  <ChevronRight className="h-4 w-4" />
                </Link>
                <Link
                  href="/hod"
                  className="px-5 py-2.5 rounded-2xl bg-white hover:bg-stone-50 text-stone-700 text-xs font-semibold border border-stone-200 transition flex items-center space-x-2 shadow-sm"
                >
                  <span>Open HOD Desk</span>
                  <ChevronRight className="h-4 w-4 text-stone-400" />
                </Link>
              </div>
            </div>
          </div>
        </main>

        {/* Footer */}
        <footer className="border-t border-stone-200/80 bg-white/60 py-8 px-6 text-xs text-stone-500">
          <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-4">
            <div className="flex items-center space-x-3">
              <p>© 2026 Antigravity Smart Attendance Suite. Privacy-first. Works offline.</p>
              <span>•</span>
              <Link href="/settings" className="text-stone-700 hover:text-stone-900 font-semibold transition">
                System Settings
              </Link>
            </div>
          </div>
        </footer>

        {/* Spotlight Universal Search Modal */}
        <SpotlightSearch isOpen={spotlightOpen} onClose={() => setSpotlightOpen(false)} />
      </div>
      );
}
