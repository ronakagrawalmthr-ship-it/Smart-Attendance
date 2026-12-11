'use client';

import { API_BASE_URL, authFetch } from '@/lib/api';

import React, { useState, useEffect, useRef } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import {
  LayoutDashboard,
  ScanFace,
  FileCheck2,
  User,
  Settings,
  ChevronDown,
  Check,
  GraduationCap,
  ShieldCheck,
  Radio,
  Calendar,
  Award,
  Bell,
  AlertTriangle,
  UserCheck,
  ShieldAlert,
  Search,
  QrCode,
  Sparkles,
  BookOpen,
  LogOut
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import SpotlightSearch from './SpotlightSearch';

interface AppleDeluxeShellProps {
  children: React.ReactNode;
  studentName?: string;
  rollNumber?: string;
  studentAvatar?: string;
  semester?: string;
  branch?: string;
  section?: string;
}

interface StudentAlert {
  type?: string;
  title: string;
  detail: string;
  time?: string;
  badge?: string;
}

const getNotificationStyle = (type?: string) => {
  switch (type) {
    case 'holiday_alert':
      return {
        ring: 'bg-teal-500/20 border-teal-400/60 text-teal-400',
        title: 'text-teal-400',
        badge: 'bg-teal-500/20 border-teal-400/40 text-teal-300',
        bar: 'from-teal-400 to-emerald-400',
        icon: Calendar,
      };
    case 'grievance_alert':
      return {
        ring: 'bg-amber-500/20 border-amber-400/60 text-amber-400',
        title: 'text-amber-400',
        badge: 'bg-amber-500/20 border-amber-400/40 text-amber-300',
        bar: 'from-amber-400 to-orange-400',
        icon: FileCheck2,
      };
    case 'parent_alert':
      return {
        ring: 'bg-sky-500/20 border-sky-400/60 text-sky-400',
        title: 'text-sky-400',
        badge: 'bg-sky-500/20 border-sky-400/40 text-sky-300',
        bar: 'from-sky-400 to-cyan-400',
        icon: Bell,
      };
    case 'od_leave_alert':
      return {
        ring: 'bg-indigo-500/20 border-indigo-400/60 text-indigo-400',
        title: 'text-indigo-400',
        badge: 'bg-indigo-500/20 border-indigo-400/40 text-indigo-300',
        bar: 'from-indigo-400 to-purple-400',
        icon: Award,
      };
    case 'proxy_alert':
      return {
        ring: 'bg-violet-500/20 border-violet-400/60 text-violet-400',
        title: 'text-violet-400',
        badge: 'bg-violet-500/20 border-violet-400/40 text-violet-300',
        bar: 'from-violet-400 to-fuchsia-400',
        icon: UserCheck,
      };
    case 'enrollment_alert':
      return {
        ring: 'bg-cyan-500/20 border-cyan-400/60 text-cyan-400',
        title: 'text-cyan-400',
        badge: 'bg-cyan-500/20 border-cyan-400/40 text-cyan-300',
        bar: 'from-cyan-400 to-blue-400',
        icon: ScanFace,
      };
    case 'security_alert':
      return {
        ring: 'bg-rose-500/20 border-rose-400/60 text-rose-400',
        title: 'text-rose-400',
        badge: 'bg-rose-500/20 border-rose-400/40 text-rose-300',
        bar: 'from-rose-500 to-red-500',
        icon: ShieldAlert,
      };
    case 'defaulter_alert':
      return {
        ring: 'bg-red-500/20 border-red-400/60 text-red-400',
        title: 'text-red-400',
        badge: 'bg-red-500/20 border-red-400/40 text-red-300',
        bar: 'from-red-500 to-rose-600',
        icon: AlertTriangle,
      };
    case 'attendance_submission':
    default:
      return {
        ring: 'bg-emerald-500/20 border-emerald-400/60 text-emerald-400',
        title: 'text-emerald-400',
        badge: 'bg-emerald-500/20 border-emerald-400/40 text-emerald-300',
        bar: 'from-emerald-400 to-teal-300',
        icon: Check,
      };
  }
};

export default function AppleDeluxeShell({
  children,
  studentName = '',
  rollNumber = '',
  studentAvatar = '',
  semester = '',
  branch = '',
  section = ''
}: AppleDeluxeShellProps) {
  const pathname = usePathname();
const [displayName, setDisplayName] = useState(() => (typeof window !== 'undefined' && (localStorage.getItem('student_name') || localStorage.getItem('user_name'))) || studentName || '');
const [displayRoll, setDisplayRoll] = useState(() => (typeof window !== 'undefined' && (localStorage.getItem('student_roll') || localStorage.getItem('roll_number'))) || rollNumber || '');
const [displaySemester, setDisplaySemester] = useState(() => (typeof window !== 'undefined' && localStorage.getItem('student_semester_label')) || semester || 'Student Console');
const [displayAvatar, setDisplayAvatar] = useState(() => (typeof window !== 'undefined' && localStorage.getItem('student_avatar')) || studentAvatar);
const [prevStudentName, setPrevStudentName] = useState(studentName);
const [prevRollNumber, setPrevRollNumber] = useState(rollNumber);
const [prevSemesterProp, setPrevSemesterProp] = useState(semester);
const [prevAvatarProp, setPrevAvatarProp] = useState(studentAvatar);
if (studentName !== prevStudentName) {
  setPrevStudentName(studentName);
  if (studentName) setDisplayName(studentName);
}
if (rollNumber !== prevRollNumber) {
  setPrevRollNumber(rollNumber);
  if (rollNumber) setDisplayRoll(rollNumber);
}
if (semester !== prevSemesterProp) {
  setPrevSemesterProp(semester);
  if (semester) setDisplaySemester(semester);
}
if (studentAvatar !== prevAvatarProp) {
  setPrevAvatarProp(studentAvatar);
  if (studentAvatar && studentAvatar.startsWith('data:')) setDisplayAvatar(studentAvatar);
}
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [isCompactMode, setIsCompactMode] = useState(false);
  const [showSignOutConfirm, setShowSignOutConfirm] = useState(false);

  const toggleFullscreen = () => {
    if (typeof document === 'undefined') return;
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen().catch(() => { });
    } else {
      if (document.exitFullscreen) {
        document.exitFullscreen().catch(() => { });
      }
    }
  };

  const handleSignOut = () => {
    if (typeof window !== 'undefined') {
      const tok = localStorage.getItem('student_token') || localStorage.getItem('token');
      const rt = localStorage.getItem('student_refresh_token') || localStorage.getItem('refresh_token');
      fetch(`${API_BASE_URL}/auth/logout`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
          'X-Requested-With': 'XMLHttpRequest',
          ...(tok ? { Authorization: `Bearer ${tok}` } : {}),
        },
        body: JSON.stringify({ refresh_token: rt || undefined }),
        keepalive: true,
      }).catch(() => {});
      localStorage.removeItem('student_token');
      localStorage.removeItem('student_refresh_token');
      localStorage.removeItem('refresh_token');
      localStorage.removeItem('token');
      localStorage.removeItem('student_name');
      localStorage.removeItem('student_roll');
      localStorage.removeItem('student_email');
      localStorage.removeItem('student_branch');
      localStorage.removeItem('student_semester');
      localStorage.removeItem('student_semester_label');
      localStorage.removeItem('student_section');
      localStorage.removeItem('student_avatar');
      window.location.href = '/';
    }
  };

  // Dynamic Island State: 'compact' (resting) vs 'expanded' (5-second notification)
  const [isExpanded, setIsExpanded] = useState(false);
  const [currentAlert, setCurrentAlert] = useState<StudentAlert>({
    type: 'attendance_submission',
    title: 'Smart Attendance',
    detail: 'Loading today’s campus update…',
    time: 'Just now',
    badge: 'Active'
  });

  const timerRef = useRef<NodeJS.Timeout | null>(null);
  const seenAlertIds = useRef<Set<string>>(new Set());
  const isFirstFetch = useRef<boolean>(true);
  const eventIndexRef = useRef<number>(0);
  const [progressKey, setProgressKey] = useState(0);

  // Last-7-days notification history (real data, no mocks)
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyItems, setHistoryItems] = useState<any[]>([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const loadHistory = async () => {
    setHistoryLoading(true);
    try {
      const res = await authFetch(`${API_BASE_URL}/notifications/recent?days=7`);
      setHistoryItems(res.ok ? await res.json() : []);
    } catch (e) {
      setHistoryItems([]);
    }
    setHistoryLoading(false);
  };

  const triggerNotification = (alert: StudentAlert) => {
    setCurrentAlert(alert);
    setIsExpanded(true);
    setProgressKey(prev => prev + 1);

    if (timerRef.current) {
      clearTimeout(timerRef.current);
    }

    timerRef.current = setTimeout(() => {
      setIsExpanded(false);
    }, 5000);
  };

  useEffect(() => {
    const fetchSpecialDay = async () => {
      try {
        const res = await authFetch(`${API_BASE_URL}/calendar/special-day`);
        if (res.ok) {
          const sd = await res.json();
          if (sd && sd.headline) {
            setCurrentAlert({
              type: 'holiday_alert',
              title: sd.tag === 'NATIONAL' ? 'National Day' : 'Campus Calendar',
              detail: sd.headline,
              time: sd.weekday || 'Today',
              badge: sd.tag || 'Today'
            });
          }
        }
      } catch {
        // Keep current alert if calendar feed is unreachable
      }
    };

    fetchSpecialDay();
    const specialDayInterval = setInterval(fetchSpecialDay, 1800000);
    const onLiveCalendar = (e: Event) => {
      const domains: string[] = (e as CustomEvent<{ domains?: string[] }>).detail?.domains || ['*'];
      if (domains.includes('*') || domains.includes('calendar') || domains.includes('settings')) {
        fetchSpecialDay();
      }
    };
    window.addEventListener('campus-live-update', onLiveCalendar);
    return () => {
      clearInterval(specialDayInterval);
      window.removeEventListener('campus-live-update', onLiveCalendar);
    };
  }, []);

  useEffect(() => {
    const token = typeof window !== 'undefined' ? localStorage.getItem('student_token') : null;
      if (token) {
        authFetch(`${API_BASE_URL}/portal/profile`)
          .then(res => res.ok ? res.json() : null)
          .then(data => {
            if (data?.full_name) {
              setDisplayName(data.full_name);
              localStorage.setItem('student_name', data.full_name);
            }
            if (data?.roll_number) {
              setDisplayRoll(data.roll_number);
              localStorage.setItem('student_roll', data.roll_number);
            }
            if (data?.semester) {
              const semLabel = `Sem ${data.semester} • Sec ${data.section || 'A'} • ${data.branch || 'B.Tech'}`;
              setDisplaySemester(semLabel);
              localStorage.setItem('student_semester_label', semLabel);
              localStorage.setItem('student_semester', String(data.semester));
              localStorage.setItem('student_branch', data.branch || '');
              localStorage.setItem('student_section', data.section || 'A');
            }
            if (data?.photo_thumbnail) {
              setDisplayAvatar(data.photo_thumbnail);
              localStorage.setItem('student_avatar', data.photo_thumbnail);
            }
          })
          .catch(() => { });
      }

    // STRICT PRIVACY & ROLE ISOLATION:
    // Poll only genuine notifications belonging to THIS student (Attendance marks, personal grievance decisions, holidays)

    const fetchStudentNotifications = async () => {
      try {
        const res = await authFetch(`${API_BASE_URL}/portal/notifications`);
        if (res.ok) {
          const events: any[] = await res.json();
          if (Array.isArray(events) && events.length > 0) {
            // On first load, record existing IDs so we do not spam old events
            if (isFirstFetch.current) {
              events.forEach((ev: any) => seenAlertIds.current.add(ev.id));
              isFirstFetch.current = false;
            } else {
              // Only trigger if a genuine NEW event has arrived
              const unread = events.filter((ev: any) => !seenAlertIds.current.has(ev.id));
              if (unread.length > 0) {
                const latest = unread[0];
                unread.forEach((ev: any) => seenAlertIds.current.add(ev.id));
                triggerNotification({
                  type: latest.type || 'attendance_submission',
                  title: latest.title || 'Campus Update',
                  detail: latest.detail || '',
                  time: latest.time || 'Just now',
                  badge: latest.badge || 'New'
                });
              }
            }
          }
        }
      } catch {
        // Silent fallback - Dynamic Island remains quietly at rest
      }
    };

    fetchStudentNotifications();
    // Poll every 30s for any real new student updates
    const interval = setInterval(fetchStudentNotifications, 30000);

    const handleCustomNotification = (e: Event) => {
      const customEvent = e as CustomEvent<StudentAlert>;
      if (customEvent.detail) {
        triggerNotification(customEvent.detail);
      }
    };
    window.addEventListener('campus-notification', handleCustomNotification);

    const onLiveStudentUpdate = (e: Event) => {
      const domains: string[] = (e as CustomEvent<{ domains?: string[] }>).detail?.domains || ['*'];
      if (domains.includes('*') || domains.some(d => ['notifications', 'attendance', 'grievances', 'operations', 'calendar'].includes(d))) {
        fetchStudentNotifications();
      }
    };
    window.addEventListener('campus-live-update', onLiveStudentUpdate);

    return () => {
      clearInterval(interval);
      window.removeEventListener('campus-notification', handleCustomNotification);
      window.removeEventListener('campus-live-update', onLiveStudentUpdate);
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, []);

  const navItems = [
    { label: 'Attendance', href: '/dashboard', icon: LayoutDashboard },
    { label: 'Helpify AI', href: '/copilot', icon: Sparkles },
    { label: 'Scan QR', href: '/scan', icon: QrCode },
    { label: 'Face Enrollment', href: '/enroll', icon: ScanFace },
    { label: 'Attendance Help', href: '/grievance', icon: FileCheck2 },
    { label: 'Student Profile', href: '/profile', icon: User },
    { label: 'Settings', href: '/settings', icon: Settings },
  ];

  const currentStyle = getNotificationStyle(currentAlert.type);
  const AlertIcon = currentStyle.icon;

  return (
    <div className="min-h-[100dvh] bg-[#FAF7F2] text-stone-900 flex flex-col items-center p-0 md:py-3 md:px-3 lg:py-6 lg:px-6 relative overflow-x-hidden pl-[env(safe-area-inset-left)] pr-[env(safe-area-inset-right)]">

      {/* 🏝️ System Alert Dynamic Island Top Shield Bar */}
      <div className="landscape-island-bar fixed top-0 left-0 right-0 h-[calc(2.8rem+env(safe-area-inset-top))] pt-[env(safe-area-inset-top)] md:h-14 md:pt-0 bg-[#FAF7F2]/92 backdrop-blur-xl border-b border-stone-200/50 z-50 flex items-center justify-center px-3 sm:px-4 pointer-events-none transition-all">
        <motion.div
          layout
          initial={{ scale: 0.95, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          transition={{ type: 'spring', stiffness: 450, damping: 32 }}
          onClick={() => { setIsExpanded(prev => !prev); setHistoryOpen(prev => !prev); if (!historyOpen) loadHistory(); }}
          className={`pointer-events-auto bg-[#0B0C0E]/95 text-white backdrop-blur-2xl shadow-[0_8px_24px_rgba(0,0,0,0.25)] border border-white/12 flex items-center justify-between cursor-pointer select-none transition-all duration-300 relative overflow-hidden ${isExpanded
            ? 'px-4 py-2.5 rounded-[22px] w-[92vw] sm:w-auto sm:min-w-[440px] max-w-lg'
            : 'px-3.5 py-1.5 rounded-full w-auto hover:scale-105'
            }`}
        >
          <AnimatePresence mode="wait">
            {!isExpanded ? (
              /* Compact Resting Pill State */
              <motion.div
                key="compact-island"
                initial={{ opacity: 0, scale: 0.8 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0, scale: 0.8 }}
                transition={{ duration: 0.2 }}
                className="flex items-center space-x-2.5 py-0.5"
                title="Biometric Status Capsule"
              >
                <div className="relative flex items-center justify-center">
                  <span className="w-2 h-2 rounded-full bg-emerald-400"></span>
                  <span className="w-3.5 h-3.5 rounded-full bg-emerald-400/30 animate-ping absolute"></span>
                </div>
                <span className="text-[11px] font-semibold text-stone-200 tracking-wider uppercase">
                  Biometric Active
                </span>
                <Radio className="h-3 w-3 text-blue-400/80 animate-pulse" />
              </motion.div>
            ) : (
              /* Expanded 5-Second Notification State */
              <motion.div
                key="expanded-island"
                initial={{ opacity: 0, y: -4 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -4 }}
                transition={{ duration: 0.25 }}
                className="flex items-center justify-between w-full space-x-3.5 py-0.5"
              >
                <div className={`h-7 w-7 rounded-full flex items-center justify-center shrink-0 ${currentStyle.ring}`}>
                  <AlertIcon className="h-4 w-4 stroke-[2.5]" />
                </div>

                <div className="text-left flex flex-col flex-1 min-w-0 pr-1">
                  <div className="flex items-center space-x-2">
                    <span className={`text-[10px] font-bold uppercase tracking-wider ${currentStyle.title}`}>
                      {currentAlert.title}
                    </span>
                    <span className="text-[10px] text-stone-400 font-medium">
                      • {currentAlert.time || 'Just now'}
                    </span>
                  </div>
                  <p className="text-xs font-semibold text-white truncate max-w-[240px] sm:max-w-[310px] leading-snug">
                    {currentAlert.detail}
                  </p>
                </div>

                <div className="flex items-center space-x-2 shrink-0">
                  <div className="flex items-center space-x-0.5 px-0.5">
                    <span className="w-0.5 h-3 bg-blue-400 rounded-full animate-pulse"></span>
                    <span className="w-0.5 h-4.5 bg-blue-400 rounded-full animate-pulse delay-75"></span>
                    <span className="w-0.5 h-2 bg-blue-400 rounded-full animate-pulse delay-150"></span>
                    <span className="w-0.5 h-3.5 bg-blue-400 rounded-full animate-pulse delay-100"></span>
                  </div>
                  {currentAlert.badge && (
                    <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${currentStyle.badge}`}>
                      {currentAlert.badge}
                    </span>
                  )}
                </div>
              </motion.div>
            )}
          </AnimatePresence>

          {/* 5-Second Thin Apple Timer Progress Bar */}
          {isExpanded && (
            <motion.div
              key={progressKey}
              initial={{ width: '100%' }}
              animate={{ width: '0%' }}
              transition={{ duration: 5, ease: 'linear' }}
              className={`absolute bottom-0 left-0 h-[2px] bg-gradient-to-r ${currentStyle.bar} opacity-80`}
            />
          )}
        </motion.div>
      </div>

      {historyOpen && (
        <div className="fixed top-[calc(3rem+env(safe-area-inset-top))] md:top-14 left-1/2 -translate-x-1/2 z-50 w-[92vw] max-w-md max-h-[75dvh] overflow-y-auto bg-white/95 backdrop-blur-xl border border-stone-200 rounded-2xl shadow-2xl p-3">
          <div className="flex items-center justify-between px-1 pb-2 sticky top-0 bg-white/95">
            <span className="text-xs font-bold text-stone-700 uppercase tracking-wide">Last 7 days</span>
            <button onClick={() => setHistoryOpen(false)} className="text-xs text-stone-400 hover:text-stone-700 font-semibold">Close</button>
          </div>
          {historyLoading ? (
            <p className="text-xs text-stone-400 px-1 py-3">Loading…</p>
          ) : historyItems.length === 0 ? (
            <p className="text-xs text-stone-400 px-1 py-3">No notifications in the last 7 days.</p>
          ) : (
            <ul className="space-y-2">
              {historyItems.map((n: any) => (
                <li key={n.id} className="rounded-xl bg-stone-50 border border-stone-200/70 px-3 py-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-bold text-stone-800 truncate">{n.title}</span>
                    <span className="text-[10px] text-stone-400 shrink-0">{n.date}</span>
                  </div>
                  <p className="text-[11px] text-stone-500 leading-snug mt-0.5">{n.detail}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* 💻 macOS Floating Deluxe Window Container */}
      <div className={`landscape-shell-frame w-full max-w-7xl ${isCompactMode ? 'mt-[calc(2.6rem+env(safe-area-inset-top))] md:mt-14 mb-0 md:mb-4' : 'mt-[calc(2.8rem+env(safe-area-inset-top))] md:mt-18 mb-0 md:mb-6'} bg-white/95 rounded-none md:rounded-[32px] border-0 md:border md:border-stone-200/80 md:shadow-[0_25px_60px_-15px_rgba(0,0,0,0.08)] overflow-x-clip md:overflow-hidden flex flex-col md:flex-row min-h-[calc(100dvh-2.8rem-env(safe-area-inset-top))] md:min-h-[calc(100dvh-6rem)] backdrop-blur-xl transition-all duration-300 ease-[cubic-bezier(0.16,1,0.3,1)]`}>

        {/* Mobile / Cover Screen Glass Header (< md, plus phone landscape) */}
        <header className="md:hidden student-landscape-show landscape-slim-bar landscape-header-sticky sticky top-[calc(2.8rem+env(safe-area-inset-top))] z-30 w-full flex items-center justify-between px-3.5 sm:px-4 py-1.5 bg-[#FAF7F2]/95 border-b border-stone-200/70 backdrop-blur-md">
          <div className="flex items-center space-x-2 min-w-0">
            <div className="flex items-center space-x-0.5 shrink-0">
              <button
                type="button"
                onClick={() => setShowSignOutConfirm(true)}
                title="Sign Out / Exit"
                aria-label="Sign Out"
                className="h-7 w-7 -ml-1.5 rounded-full inline-flex items-center justify-center hover:bg-stone-200/60 active:scale-90 transition cursor-pointer"
              >
                <span className="h-3 w-3 rounded-full bg-[#FF5F56] border border-[#E0443E] block" />
              </button>
              <button
                type="button"
                onClick={() => setIsCompactMode(prev => !prev)}
                title={isCompactMode ? 'Exit Compact Mode' : 'Compact Focus Mode'}
                aria-label="Toggle Compact Mode"
                className="h-7 w-7 rounded-full inline-flex items-center justify-center hover:bg-stone-200/60 active:scale-90 transition cursor-pointer"
              >
                <span className="h-3 w-3 rounded-full bg-[#FFBD2E] border border-[#DEA123] block" />
              </button>
              <button
                type="button"
                onClick={toggleFullscreen}
                title="Toggle Fullscreen"
                aria-label="Toggle Fullscreen"
                className="h-7 w-7 rounded-full inline-flex items-center justify-center hover:bg-stone-200/60 active:scale-90 transition cursor-pointer"
              >
                <span className="h-3 w-3 rounded-full bg-[#27C93F] border border-[#1AAB29] block" />
              </button>
            </div>
            <span className="text-xs font-extrabold text-stone-800 ml-1 tracking-tight truncate">
              {navItems.find(i => i.href === pathname)?.label || 'Console'}
            </span>
          </div>

          <div className="flex items-center space-x-2 shrink-0">
            <button
              onClick={() => {
                if (typeof window !== 'undefined') {
                  window.dispatchEvent(new CustomEvent('open-spotlight-search'));
                  window.dispatchEvent(new CustomEvent('open-spotlight'));
                }
              }}
              className="p-1.5 rounded-xl bg-stone-200/70 active:bg-stone-300 text-stone-700 transition flex items-center space-x-1 text-xs px-2 cursor-pointer"
              title="Quick Search"
            >
              <Search className="h-3.5 w-3.5" />
              <span className="flip-hide text-[10px] font-semibold text-stone-500">⌘K</span>
            </button>
            <Link
              href="/profile"
              title="Open Student Profile"
              className={`rounded-full focus:outline-none hover:scale-105 active:scale-95 transition shrink-0 ${pathname.startsWith('/profile') || pathname.startsWith('/settings') ? 'ring-2 ring-blue-500/60' : 'focus:ring-2 focus:ring-stone-900/20'}`}
            >
              {displayAvatar && !displayAvatar.includes('unsplash.com') ? (
                <img
                  src={displayAvatar}
                  alt={displayName}
                  className="h-7 w-7 rounded-full object-cover border border-stone-300 shadow-2xs"
                />
              ) : (
                <div className="h-7 w-7 rounded-full bg-stone-800 text-white font-bold text-[10px] flex items-center justify-center shrink-0 border border-stone-300 shadow-2xs">
                  {(displayName || 'S').split(' ').filter(Boolean).map(n => n[0]).slice(0, 2).join('').toUpperCase()}
                </div>
              )}
            </Link>
          </div>
        </header>

        {/* Adaptive macOS Rail Sidebar */}
        <aside className={`hidden md:flex student-landscape-hide ${isSidebarCollapsed ? 'md:w-16 lg:w-16' : 'md:w-20 lg:w-60'} bg-[#FAF7F2]/60 border-b md:border-b-0 md:border-r border-stone-200/70 p-3 lg:p-5 flex-col justify-between shrink-0 transition-all duration-300 ease-[cubic-bezier(0.16,1,0.3,1)]`}>

          <div>
            {/* Functional macOS Window Traffic Light Controls */}
            <div className={`flex items-center ${isSidebarCollapsed ? 'justify-center' : 'justify-center lg:justify-start'} space-x-2 mb-8 pt-1 ${isSidebarCollapsed ? '' : 'lg:pl-1'} group/traffic`}>
              {/* Red: Sign Out */}
              <button
                type="button"
                onClick={() => setShowSignOutConfirm(true)}
                title="Sign Out / Exit"
                className="h-3 w-3 rounded-full bg-[#FF5F56] border border-[#E0443E] shadow-2xs flex items-center justify-center text-[8px] font-bold text-stone-900 opacity-90 hover:opacity-100 transition cursor-pointer"
              >
                <span className="opacity-0 group-hover/traffic:opacity-100 transition-opacity">✕</span>
              </button>
              {/* Yellow: Toggle Sidebar Collapse */}
              <button
                type="button"
                onClick={() => setIsSidebarCollapsed(prev => !prev)}
                title={isSidebarCollapsed ? "Expand Sidebar" : "Collapse Sidebar (Focus Mode)"}
                className="h-3 w-3 rounded-full bg-[#FFBD2E] border border-[#DEA123] shadow-2xs flex items-center justify-center text-[8px] font-bold text-stone-900 opacity-90 hover:opacity-100 transition cursor-pointer"
              >
                <span className="opacity-0 group-hover/traffic:opacity-100 transition-opacity">−</span>
              </button>
              {/* Green: Fullscreen Toggle */}
              <button
                type="button"
                onClick={toggleFullscreen}
                title="Toggle Fullscreen"
                className="h-3 w-3 rounded-full bg-[#27C93F] border border-[#1AAB29] shadow-2xs flex items-center justify-center text-[7px] font-bold text-stone-900 opacity-90 hover:opacity-100 transition cursor-pointer"
              >
                <span className="opacity-0 group-hover/traffic:opacity-100 transition-opacity">⤢</span>
              </button>
            </div>

            {/* Tablet / Foldable & Desktop Spotlight Trigger */}
            <button
              type="button"
              onClick={() => {
                if (typeof window !== 'undefined') {
                  window.dispatchEvent(new CustomEvent('open-spotlight-search'));
                  window.dispatchEvent(new CustomEvent('open-spotlight'));
                }
              }}
              title="Quick Search (Cmd+K)"
              className={`w-full mb-3 flex items-center ${isSidebarCollapsed ? 'justify-center' : 'justify-center lg:justify-between'} px-3 py-2 rounded-2xl bg-white/80 hover:bg-white border border-stone-200/80 text-stone-500 hover:text-stone-900 text-xs font-medium transition shadow-2xs cursor-pointer`}
            >
              <span className="flex items-center space-x-2">
                <Search className="h-3.5 w-3.5 shrink-0" />
                <span className={isSidebarCollapsed ? 'hidden' : 'hidden lg:inline'}>Search</span>
              </span>
              <kbd className={`${isSidebarCollapsed ? 'hidden' : 'hidden lg:inline'} px-1.5 py-0.5 rounded-md bg-stone-100 text-[10px] font-mono font-bold text-stone-500`}>⌘K</kbd>
            </button>

            {/* Sidebar Navigation Items */}
            <nav className="space-y-1.5 text-xs font-medium">
              {navItems.map((item) => {
                const Icon = item.icon;
                const isActive = pathname === item.href;
                return (
                  <Link
                    key={item.label}
                    href={item.href}
                    title={item.label}
                    className={`flex items-center ${isSidebarCollapsed ? 'justify-center space-x-0' : 'justify-center lg:justify-start space-x-0 lg:space-x-3'} px-3 py-2.5 rounded-2xl transition-all duration-200 group ${isActive
                      ? 'bg-[#F0ECE4] text-stone-900 font-bold shadow-2xs'
                      : 'text-stone-500 hover:text-stone-900 hover:bg-stone-100/70'
                      }`}
                  >
                    <Icon className={`h-4 w-4 shrink-0 transition-transform duration-200 group-hover:scale-110 ${isActive ? 'text-teal-600' : 'text-stone-400'}`} />
                    <span className={`${isSidebarCollapsed ? 'hidden' : 'hidden lg:inline'} truncate`}>{item.label}</span>
                  </Link>
                );
              })}
            </nav>
          </div>

          {/* Bottom Student Profile Chip & Sign Out */}
          <div className={`pt-4 lg:pt-6 border-t border-stone-200/60 mt-6 flex ${isSidebarCollapsed ? 'flex-col items-center gap-2' : 'flex-col lg:flex-row items-center lg:justify-between gap-2'} transition-all duration-200`}>
            <Link
              href="/profile"
              title="Open Student Profile"
              className={`flex items-center ${isSidebarCollapsed ? 'space-x-0 justify-center' : 'lg:space-x-3'} min-w-0 flex-1 rounded-2xl p-1 -m-1 hover:bg-stone-100/80 transition group`}
            >
              {displayAvatar && !displayAvatar.includes('unsplash.com') ? (
                <img
                  src={displayAvatar}
                  alt={displayName}
                  className="h-8 w-8 rounded-full object-cover border border-stone-200 shrink-0 shadow-2xs group-hover:scale-105 transition"
                />
              ) : (
                <div className="h-8 w-8 rounded-full bg-stone-800 text-white font-bold text-xs flex items-center justify-center shrink-0 border border-stone-300 shadow-2xs group-hover:scale-105 transition">
                  {(displayName || 'S').slice(0, 2).toUpperCase()}
                </div>
              )}
              <div className={`min-w-0 flex-1 ${isSidebarCollapsed ? 'hidden' : 'hidden lg:block'}`}>
                <p className="text-xs font-bold text-stone-900 truncate group-hover:text-teal-700 transition">{displayName}</p>
                <p className="text-[10px] text-stone-500 font-medium truncate">{displayRoll} • {displaySemester}</p>
              </div>
            </Link>
            <button
              type="button"
              onClick={() => {
                if (typeof window !== 'undefined') {
                  if (!window.confirm('Sign out of your Student Portal session?')) return;
                  localStorage.removeItem('token');
                  localStorage.removeItem('student_token');
                  localStorage.removeItem('student_name');
                  localStorage.removeItem('student_roll');
                  localStorage.removeItem('student_email');
                  localStorage.removeItem('student_branch');
                  localStorage.removeItem('student_semester');
                  localStorage.removeItem('student_semester_label');
                  localStorage.removeItem('student_section');
                  localStorage.removeItem('student_avatar');
                  window.location.href = '/';
                }
              }}
              className="p-1.5 rounded-xl hover:bg-rose-50 text-stone-400 hover:text-rose-600 transition shrink-0"
              title="Sign Out of Student Account"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>

        </aside>

        {/* Right Main Content Area */}
        <main className={`landscape-main-pad flex-1 min-w-0 ${isCompactMode ? 'p-2.5 sm:p-5 pb-[calc(4.5rem+env(safe-area-inset-bottom))] md:pb-6' : 'p-3.5 sm:p-6 lg:p-8 pb-[calc(5.25rem+env(safe-area-inset-bottom))] md:pb-8'} space-y-4 sm:space-y-6 overflow-x-hidden overflow-y-auto bg-gradient-to-b from-white to-[#FAF7F2]/30 transition-all duration-300 ease-[cubic-bezier(0.16,1,0.3,1)]`}>
          {children}
        </main>

      </div>

      {/* 🍎 Floating Apple Mobile Bottom Dock (< md, plus phone landscape) with Spring Animation */}
      <nav
        className="landscape-slim-bar fixed bottom-[max(0.5rem,env(safe-area-inset-bottom))] left-1/2 -translate-x-1/2 z-40 bg-[#0B0C0E]/95 backdrop-blur-2xl px-1.5 sm:px-2 py-1.5 rounded-full border border-white/15 shadow-[0_16px_36px_rgba(0,0,0,0.35)] flex items-center justify-between gap-0.5 md:hidden student-landscape-show transition-all duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] w-[calc(100vw-1rem)] max-w-md overflow-x-auto scrollbar-none"
      >
        {[
          { label: 'Home', href: '/dashboard', icon: LayoutDashboard },
          { label: 'Scan QR', href: '/scan', icon: QrCode },
          { label: 'Subjects', href: '/dashboard#subjects-section', icon: BookOpen },
          { label: 'Helpify', href: '/copilot', icon: Sparkles },
          { label: 'Help/OD', href: '/grievance', icon: FileCheck2 },
          { label: 'Face ID', href: '/enroll', icon: ScanFace },
        ].map((item) => {
          const Icon = item.icon;
          const basePath = item.href.split('#')[0];
          const isActive = item.href.includes('#')
            ? false
            : (pathname === basePath || (basePath !== '/dashboard' && pathname.startsWith(basePath)));
          return (
            <Link
              key={item.label}
              href={item.href}
              className={`relative flex-1 min-w-0 px-1 sm:px-2 py-1 sm:py-1.5 rounded-full flex flex-col items-center justify-center transition-all duration-200 ${isActive ? 'text-white font-bold' : 'text-stone-400 hover:text-stone-200'
                }`}
            >
              {isActive && (
                <motion.div
                  layoutId="student-mobile-active-pill"
                  className="absolute inset-0 bg-white/15 rounded-full border border-white/20 shadow-xs"
                  transition={{ type: 'spring', stiffness: 500, damping: 35 }}
                />
              )}
              <Icon className={`h-4 w-4 relative z-10 ${isActive ? 'text-teal-400' : 'text-stone-400'}`} />
              <span className="text-[9px] relative z-10 mt-0.5 tracking-tight truncate max-w-full">{item.label}</span>
            </Link>
          );
        })}
      </nav>

      {/* Global Spotlight Search Modal */}
      <SpotlightSearch />

      {/* Sign Out Confirmation Modal */}
      {showSignOutConfirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-xs p-4">
          <div className="bg-white rounded-2xl p-6 max-w-sm w-full shadow-2xl border border-stone-200 space-y-4 animate-in fade-in zoom-in-95 duration-150">
            <div className="flex items-center space-x-3 text-rose-600">
              <div className="h-10 w-10 rounded-full bg-rose-50 flex items-center justify-center font-bold text-lg">
                ✕
              </div>
              <div>
                <h3 className="font-bold text-stone-900 text-sm">Sign Out Confirmation</h3>
                <p className="text-xs text-stone-500">Are you sure you want to end your student session?</p>
              </div>
            </div>
            <div className="flex items-center justify-end space-x-2 pt-2 border-t border-stone-100">
              <button
                type="button"
                onClick={() => setShowSignOutConfirm(false)}
                className="px-4 py-2 rounded-xl border border-stone-200 text-xs font-semibold text-stone-700 hover:bg-stone-50 transition cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleSignOut}
                className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold transition shadow-xs cursor-pointer"
              >
                Sign Out Now
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Footer Info */}
      {!isCompactMode && (
        <footer className="landscape-footer-hide mt-4 md:mt-8 pb-16 md:pb-0 text-center text-xs text-stone-400 font-medium transition-all">
          Student Academic Portal • Smart Attendance Platform
        </footer>
      )}

    </div>
  );
}
