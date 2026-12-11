'use client';

import React, { useState, useEffect, useMemo, useRef } from 'react';
import { createPortal } from 'react-dom';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import AppleSelect from '@/components/AppleSelect';
import {
  SlidersHorizontal,
  FileText,
  ScanFace,
  GraduationCap,
  Users,
  CheckCircle2,
  XCircle,
  Sparkles,
  ArrowRight,
  Activity,
  BookOpen,
  UserCheck,
  Clock,
  Layers,
  AlertCircle,
  Building2,
  Calendar,
  Search,
  Filter,
  RefreshCw,
  Send,
  HelpCircle,
  ArrowLeft,
  ChevronRight,
  ShieldCheck,
  Check,
  Lock,
  KeyRound,
  Settings,
  QrCode,
  Edit3,
  Bot,
  LogOut,
  Camera,
  RotateCcw,
  Upload,
  MapPin,
  Maximize2,
  Minimize2,
  Sun
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import { QRCodeSVG } from 'qrcode.react';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';
import MarkdownText from '@/components/MarkdownText';
import { getApiBaseUrl, getHodPortalUrl, getPortalUrl, authFetchWithRetry, authFetch, isNetworkError } from '@/lib/api';
import { useLiveSyncRefresh } from '@/lib/liveSync';

interface Student {
  id: number;
  roll_number: string;
  name: string;
  branch: string;
  semester: number;
  section: string;
  phone?: string;
  has_face?: boolean;
}

interface Subject {
  id: number;
  code: string;
  name: string;
  branch: string;
  semester: number;
}

export default function TeacherAttendancePage() {
  const [branches, setBranches] = useState<string[]>([]);
  const [availableSemesters, setAvailableSemesters] = useState<number[]>([1, 2, 3, 4, 5, 6, 7, 8]);
  const [branchPrograms, setBranchPrograms] = useState<Record<string, any>>({});
  const [availableSections, setAvailableSections] = useState<string[]>(['A', 'B', 'C', 'All']);
  const [availableSubjects, setAvailableSubjects] = useState<any[]>([]);
  const [loadingMeta, setLoadingMeta] = useState(true);
  const [metaError, setMetaError] = useState<string | null>(null);
  const [rosterError, setRosterError] = useState<string | null>(null);

  // Kiosk PIN Security States (Default: null / No PIN)
  const [kioskExitPin, setKioskExitPin] = useState<string | null>(null);
  const [isKioskModalOpen, setIsKioskModalOpen] = useState(false);
  const [isExitChallengeOpen, setIsExitChallengeOpen] = useState(false);
  const [exitTargetAction, setExitTargetAction] = useState<'home' | 'logout'>('home');
  const [currentPinInput, setCurrentPinInput] = useState('');
  const [newPinInput, setNewPinInput] = useState('');
  const [confirmPinInput, setConfirmPinInput] = useState('');
  const [challengePinInput, setChallengePinInput] = useState('');
  const [kioskPinError, setKioskPinError] = useState<string | null>(null);
  const [kioskPinSuccess, setKioskPinSuccess] = useState<string | null>(null);

  const router = useRouter();
  const [isAuthenticated, setIsAuthenticated] = useState<boolean | null>(null);

  const [currentIstDate, setCurrentIstDate] = useState<string>(() => {
    try {
      return new Intl.DateTimeFormat('en-IN', {
        timeZone: 'Asia/Kolkata',
        weekday: 'short',
        day: 'numeric',
        month: 'short',
        year: 'numeric'
      }).format(new Date());
    } catch {
      return '';
    }
  });
  const [currentIstTime, setCurrentIstTime] = useState<string>(() => {
    try {
      return new Intl.DateTimeFormat('en-IN', {
        timeZone: 'Asia/Kolkata',
        hour: 'numeric',
        minute: '2-digit',
        hour12: true
      }).format(new Date());
    } catch {
      return '';
    }
  });

  useEffect(() => {
    const timer = setInterval(() => {
      try {
        const now = new Date();
        setCurrentIstTime(new Intl.DateTimeFormat('en-IN', {
          timeZone: 'Asia/Kolkata',
          hour: 'numeric',
          minute: '2-digit',
          hour12: true
        }).format(now));
      } catch { }
    }, 10000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    const savedPin = localStorage.getItem('teacher_kiosk_exit_pin');
    if (savedPin) {
      setKioskExitPin(savedPin);
    }
  }, []);

  const handleSaveKioskPin = () => {
    setKioskPinError(null);
    setKioskPinSuccess(null);

    if (kioskExitPin) {
      if (!currentPinInput) {
        setKioskPinError("Please enter your current PIN.");
        return;
      }
      if (currentPinInput !== kioskExitPin) {
        setKioskPinError("Incorrect current PIN. Please verify and try again.");
        return;
      }
    }

    if (!newPinInput || newPinInput.trim().length === 0) {
      setKioskPinError("Please enter a new PIN.");
      return;
    }
    if (newPinInput.length < 4) {
      setKioskPinError("New PIN must be at least 4 digits.");
      return;
    }
    if (newPinInput !== confirmPinInput) {
      setKioskPinError("New PIN and Confirm PIN do not match.");
      return;
    }

    localStorage.setItem('teacher_kiosk_exit_pin', newPinInput);
    const wasUpdate = !!kioskExitPin;
    setKioskExitPin(newPinInput);
    setCurrentPinInput('');
    setNewPinInput('');
    setConfirmPinInput('');
    setKioskPinSuccess(wasUpdate ? "✓ Kiosk Exit PIN updated successfully!" : "✓ Kiosk Exit PIN set! Console exit is now protected.");
    setTimeout(() => setKioskPinSuccess(null), 3500);
  };

  const handleRemoveKioskPin = () => {
    setKioskPinError(null);
    if (!currentPinInput) {
      setKioskPinError("Enter your current PIN to remove security lock.");
      return;
    }
    if (currentPinInput !== kioskExitPin) {
      setKioskPinError("Incorrect Current PIN. Cannot remove.");
      return;
    }

    localStorage.removeItem('teacher_kiosk_exit_pin');
    setKioskExitPin(null);
    setCurrentPinInput('');
    setNewPinInput('');
    setConfirmPinInput('');
    setKioskPinSuccess("✓ Kiosk Exit PIN removed. Default (No PIN) restored.");
    setTimeout(() => setKioskPinSuccess(null), 3500);
  };

  const performSignOut = () => {
    localStorage.removeItem('teacher_token');
    localStorage.removeItem('token');
    localStorage.removeItem('teacher_name');
    localStorage.removeItem('teacher_department');
    window.location.href = '/login';
  };

  const handleRequestSignOut = () => {
    if (kioskExitPin) {
      setExitTargetAction('logout');
      setChallengePinInput('');
      setKioskPinError(null);
      setIsExitChallengeOpen(true);
      return;
    }
    performSignOut();
  };

  const handleRequestHomeExit = (e: React.MouseEvent) => {
    if (kioskExitPin) {
      e.preventDefault();
      setExitTargetAction('home');
      setChallengePinInput('');
      setKioskPinError(null);
      setIsExitChallengeOpen(true);
    }
  };

  const handleVerifyExitChallenge = () => {
    if (challengePinInput === kioskExitPin) {
      setIsExitChallengeOpen(false);
      if (exitTargetAction === 'logout') {
        performSignOut();
      } else {
        window.location.href = '/';
      }
    } else {
      setKioskPinError("Incorrect Security PIN. Access Denied.");
      setChallengePinInput('');
    }
  };

  // Form selections
  const [selectedBranch, setSelectedBranch] = useState<string>(() => (typeof window !== 'undefined' && localStorage.getItem('teacher_department')) || '');
  const [selectedSemester, setSelectedSemester] = useState<number>(1);
  const [selectedSection, setSelectedSection] = useState<string>('A');
  type AcademicSessionType = 'regular' | 'practical' | 'test' | 'guest' | 'proxy';
  const [sessionCategory, setSessionCategory] = useState<AcademicSessionType>('regular');
  const [defaultLectureMinutes, setDefaultLectureMinutes] = useState<number>(60);
  const [defaultLabMinutes, setDefaultLabMinutes] = useState<number>(120);
  const [hasCustomDurationOverride, setHasCustomDurationOverride] = useState<boolean>(false);
  const [sessionDurationMinutes, setSessionDurationMinutes] = useState<number>(60);
  const [durationDraft, setDurationDraft] = useState<string>('60');
  const [sessionCreditWeight, setSessionCreditWeight] = useState<number>(1);
  const [selectedSubBatch, setSelectedSubBatch] = useState<string>('All');
  const [selectedSubjectId, setSelectedSubjectId] = useState<number | null>(null);
  const [customSubjectName, setCustomSubjectName] = useState<string>('');
  const [conductedByName, setConductedByName] = useState<string>('');
  const [isSecondLecture, setIsSecondLecture] = useState<boolean>(false);
  const [sessionNotes, setSessionNotes] = useState<string>('');

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const token = localStorage.getItem('teacher_token') || localStorage.getItem('token');
      if (!token) {
        setIsAuthenticated(false);
        router.replace('/login');
        return;
      }
      setIsAuthenticated(true);
      const savedName = localStorage.getItem('teacher_name');
      if (savedName) {
        setConductedByName(savedName);
      }
      const savedDept = localStorage.getItem('teacher_department');
      if (savedDept) {
        setSelectedBranch(savedDept);
      }
    }
  }, [router]);

  const applyDurationMinutes = (mins: number, category: AcademicSessionType = sessionCategory, isManual = true) => {
    const valid = Number.isFinite(mins) ? Math.max(10, Math.min(360, Math.round(mins))) : defaultLectureMinutes;
    if (isManual) setHasCustomDurationOverride(true);
    setSessionDurationMinutes(valid);
    setDurationDraft(String(valid));
    setSessionCreditWeight(
      category === 'practical' ? (valid >= 180 ? 3 : valid >= 100 ? 2 : 1) : 1
    );
  };

  // Student Roster & Attendance States
  const [students, setStudents] = useState<Student[]>([]);
  const [attendanceState, setAttendanceState] = useState<Record<number, boolean>>({});
  const [studentOverrides, setStudentOverrides] = useState<Record<number, { tag: string; remark: string }>>({});
  const [loadingStudents, setLoadingStudents] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [filterTab, setFilterTab] = useState<'all' | 'present' | 'absent'>('all');

  const handleSetOverride = (studentId: number, tag: string) => {
    if (tag === 'REGULAR') {
      setStudentOverrides(prev => {
        const next = { ...prev };
        delete next[studentId];
        return next;
      });
    } else {
      setStudentOverrides(prev => ({
        ...prev,
        [studentId]: { tag, remark: `Faculty verified: ${tag.replace('_', ' ')}` }
      }));
      setAttendanceState(prev => ({
        ...prev,
        [studentId]: true
      }));
    }
  };

  // Submission States
  const [isReviewOpen, setIsReviewOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submissionSuccess, setSubmissionSuccess] = useState<any | null>(null);
  const [offlineQueueCount, setOfflineQueueCount] = useState(0);

  const syncOfflineOutbox = async () => {
    if (typeof window === 'undefined' || !navigator.onLine) return;
    let queue: any[] = [];
    try {
      queue = JSON.parse(localStorage.getItem('teacher_offline_outbox_v1') || '[]');
    } catch { queue = []; }
    if (!Array.isArray(queue) || queue.length === 0) {
      setOfflineQueueCount(0);
      return;
    }
    const token = localStorage.getItem('token') || localStorage.getItem('teacher_token') || localStorage.getItem('admin_token') || localStorage.getItem('hod_token') || '';
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const remaining: any[] = [];
    let synced = 0;
    for (const item of queue) {
      try {
        const res = await authFetchWithRetry(`${getApiBaseUrl()}/attendance/create-and-submit`, {
          method: 'POST',
          headers,
          body: JSON.stringify(item.payload)
        });
        if (res.ok) synced++;
        else remaining.push(item);
      } catch {
        remaining.push(item);
      }
    }
    localStorage.setItem('teacher_offline_outbox_v1', JSON.stringify(remaining));
    setOfflineQueueCount(remaining.length);
    if (synced > 0) {
      showToast(`Synced ${synced} offline attendance session(s) cleanly!`, 'success');
    }
  };

  useEffect(() => {
    if (typeof window === 'undefined') return;
    try {
      const q = JSON.parse(localStorage.getItem('teacher_offline_outbox_v1') || '[]');
      if (Array.isArray(q)) {
        setOfflineQueueCount(q.length);
        if (q.length > 0 && navigator.onLine) {
          syncOfflineOutbox();
        }
      }
    } catch { }
    const onOnline = () => { syncOfflineOutbox(); };
    window.addEventListener('online', onOnline);
    return () => window.removeEventListener('online', onOnline);
  }, []);

  // Today's Sessions & Same-Day Attendance Corrections
  const [isTodaySessionsModalOpen, setIsTodaySessionsModalOpen] = useState(false);
  const [todaySessions, setTodaySessions] = useState<any[]>([]);
  const [loadingTodaySessions, setLoadingTodaySessions] = useState(false);
  const [selectedCorrectionSession, setSelectedCorrectionSession] = useState<any | null>(null);
  const [correctionSearch, setCorrectionSearch] = useState('');
  const [correctionFilter, setCorrectionFilter] = useState<'all' | 'absent' | 'present'>('absent');

  // Single Student Correction Modal
  const [correctionTarget, setCorrectionTarget] = useState<{
    session_id: number;
    student_id: number;
    student_name: string;
    roll_number: string;
    current_status: string;
    current_present: boolean;
  } | null>(null);
  const [correctionReason, setCorrectionReason] = useState('Late entry permitted by subject teacher');
  const [correctionStatusTag, setCorrectionStatusTag] = useState('PRESENT');
  const [correctionSubmitting, setCorrectionSubmitting] = useState(false);
  const [correctionError, setCorrectionError] = useState<string | null>(null);
  const [correctionSuccessMsg, setCorrectionSuccessMsg] = useState<string | null>(null);
  const [toastNotification, setToastNotification] = useState<{ type: 'error' | 'success'; message: string } | null>(null);

  const showToast = (message: string, type: 'error' | 'success' = 'error') => {
    setToastNotification({ type, message });
    setTimeout(() => setToastNotification(null), 4500);
  };

  // Teacher AI Copilot State
  const [isCopilotOpen, setIsCopilotOpen] = useState(false);
  const [copilotMessages, setCopilotMessages] = useState<Array<{ sender: 'user' | 'assistant'; text: string; time: string; source?: string }>>([
    {
      sender: 'assistant',
      text: "Hello Professor! I am **Helpify**, your dual-mode **Universal Chat Assistant & Faculty Database Assistant**. Ask me queries like:\n• 'List all absent students today'\n• 'Show defaulter students below 75%'\n• 'Summary of today's conducted lectures'\n• 'Draft an extra-class notice for students'",
      time: 'Just now',
      source: 'Helpify AI'
    }
  ]);
  const [copilotInput, setCopilotInput] = useState('');
  const [copilotLoading, setCopilotLoading] = useState(false);
  const copilotBottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (isCopilotOpen) {
      copilotBottomRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [copilotMessages, copilotLoading, isCopilotOpen]);

  const [mounted, setMounted] = useState(false);
  useEffect(() => {
    setMounted(true);
  }, []);

  const handleSendCopilotMessage = async (customPrompt?: string) => {
    const query = (customPrompt || copilotInput).trim();
    if (!query || copilotLoading) return;

    const historyPayload = copilotMessages
      .slice(1)
      .slice(-6)
      .map(m => ({ role: m.sender === 'user' ? 'user' : 'model', content: m.text }));

    const userMsg = {
      sender: 'user' as const,
      text: query,
      time: new Date().toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' })
    };
    setCopilotMessages(prev => [...prev, userMsg]);
    if (!customPrompt) setCopilotInput('');
    setCopilotLoading(true);

    try {
      const res = await authFetch(`${getApiBaseUrl()}/timetable/staff-ai-chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: query,
          role: 'teacher',
          department: selectedBranch || 'Computer Science',
          history: historyPayload
        })
      });

        if(res.ok) {
          const data = await res.json();
      setCopilotMessages(prev => [
        ...prev,
        {
          sender: 'assistant',
          text: data.reply || 'No response generated.',
          source: data.source || 'Helpify AI',
          time: new Date().toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' })
        }
      ]);
    } else {
      const err = await res.json().catch(() => ({}));
      setCopilotMessages(prev => [
        ...prev,
        {
          sender: 'assistant',
          text: `⚠️ Query error: ${err.detail || 'Could not process query. Please retry.'}`,
          time: new Date().toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' })
        }
      ]);
    }
  } catch {
    setCopilotMessages(prev => [
      ...prev,
      {
        sender: 'assistant',
        text: '⚠️ Unable to connect to Copilot service. Please verify server connection.',
        time: new Date().toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' })
      }
    ]);
  } finally {
    setCopilotLoading(false);
  }
};

  const fetchTodaySessions = async (autoSelectSessionId?: number) => {
    try {
      setLoadingTodaySessions(true);
      const res = await authFetch(`${getApiBaseUrl()}/management/attendance/today-sessions`);
      if (res.ok) {
        const data = await res.json();
        const list = data.sessions || [];
        setTodaySessions(list);
        if (autoSelectSessionId) {
          const match = list.find((s: any) => s.session_id === autoSelectSessionId);
          if (match) setSelectedCorrectionSession(match);
          else if (list.length > 0) setSelectedCorrectionSession(list[0]);
        } else if (list.length > 0 && !selectedCorrectionSession) {
          setSelectedCorrectionSession(list[0]);
        }
      }
    }
  } catch (err) {
    console.error('Failed to fetch today sessions:', err);
  } finally {
    setLoadingTodaySessions(false);
  }
};

  const handleTeacherCorrectionSubmit = async (statusTag?: string, customReason?: string) => {
    if (!correctionTarget) return;
    const finalTag = statusTag || correctionStatusTag || 'PRESENT';
    const finalReason = customReason || correctionReason.trim();
    if (finalReason.length < 3) {
      setCorrectionError('Please provide a reason of at least 3 characters.');
      return;
    }
    setCorrectionSubmitting(true);
    setCorrectionError(null);
    try {
      const isPresent = finalTag !== 'ABSENT';
      const res = await authFetch(`${getApiBaseUrl()}/management/attendance/override`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: correctionTarget.session_id,
          student_id: correctionTarget.student_id,
          status_tag: finalTag,
          is_present: isPresent,
          reason: finalReason
        })
      });
      const data = await res.json();
      if(!res.ok) {
        throw new Error(data.detail || 'Correction failed.');
  }

      if (selectedCorrectionSession && selectedCorrectionSession.session_id === correctionTarget.session_id) {
    const updatedRoster = selectedCorrectionSession.roster.map((st: any) => {
      if (st.student_id === correctionTarget.student_id) {
        return {
          ...st,
          is_present: isPresent,
          status_tag: finalTag,
          remarks: data.remarks || `[TEACHER OVERRIDE]: ${finalReason}`
        };
      }
      return st;
    });
    const newPres = updatedRoster.filter((r: any) => r.is_present).length;
    const updatedSess = {
      ...selectedCorrectionSession,
      present_count: newPres,
      absent_count: updatedRoster.length - newPres,
      roster: updatedRoster
    };
    setSelectedCorrectionSession(updatedSess);
    setTodaySessions(prev => prev.map(s => s.session_id === updatedSess.session_id ? updatedSess : s));
  }

  setCorrectionSuccessMsg(`Attendance marked as ${finalTag} for ${correctionTarget.student_name}!`);
  setTimeout(() => {
    setCorrectionTarget(null);
    setCorrectionSuccessMsg(null);
    setCorrectionReason('Late entry permitted by subject teacher');
  }, 900);
} catch (err: any) {
  setCorrectionError(err.message || 'Failed to submit correction.');
} finally {
  setCorrectionSubmitting(false);
}
  };

// 1. Fetch Metadata (Branches, Subjects)
const fetchMeta = async () => {
  try {
    setLoadingMeta(true);
    setMetaError(null);
    const res = await authFetchWithRetry(
      `${getApiBaseUrl()}/attendance/departments-meta`,
      {},
      { retries: 2, backoffMs: 300 }
    );
    if (res.ok) {
      const data = await res.json();
      if (data.branches && data.branches.length > 0) {
        setBranches(data.branches);
        setSelectedBranch(prev => {
          if (prev && data.branches.includes(prev)) return prev;
          if (data.branches.includes('Computer Science')) return 'Computer Science';
          if (data.branches.includes('Computer Science & Engineering')) return 'Computer Science & Engineering';
          return data.branches[0];
        });
      }
      if (data.subjects) setAvailableSubjects(data.subjects);
      if (data.branch_programs && typeof data.branch_programs === 'object') {
        setBranchPrograms(data.branch_programs);
      }
      if (data.semesters && data.semesters.length > 0) setAvailableSemesters(data.semesters);
      if (data.sections && data.sections.length > 0) {
        const secs = [...data.sections];
        if (!secs.includes('All')) secs.push('All');
        setAvailableSections(secs);
      }
      if (data.teachers && data.teachers.length > 0) {
        setConductedByName(prev => prev || data.teachers[0].name);
      }
    } else {
      setMetaError('Unable to load department metadata from server.');
    }
  } catch (e: any) {
    console.warn('Error loading metadata:', e);
    setMetaError('Network error while loading academic metadata.');
  } finally {
    setLoadingMeta(false);
  }
};

useEffect(() => {
  if (typeof window !== 'undefined') {
    const stored = localStorage.getItem('teacher_name') || localStorage.getItem('user_name');
    if (stored) setConductedByName(stored);
    const storedDept = localStorage.getItem('teacher_department');
    if (storedDept) setSelectedBranch(storedDept);
    const storedDur = Number(localStorage.getItem('teacher_default_duration'));
    if (Number.isFinite(storedDur) && storedDur >= 10 && storedDur <= 360) {
      setHasCustomDurationOverride(true);
      setSessionDurationMinutes(storedDur);
    }
  }
  fetchMeta();
  fetchTodaySessions();
}, []);

// Load HOD/Admin configured default lecture & lab duration for selected branch
useEffect(() => {
  if (!selectedBranch) return;
  let cancelled = false;
  fetch(`${getApiBaseUrl()}/timetable/config?branch=${encodeURIComponent(selectedBranch)}`)
    .then((res) => (res.ok ? res.json() : null))
    .then((cfg) => {
      if (cancelled || !cfg) return;
      const lecMins = Number(cfg.default_lecture_minutes) || 60;
      const labMins = Number(cfg.default_lab_minutes) || 120;
      setDefaultLectureMinutes(lecMins);
      setDefaultLabMinutes(labMins);
      if (!hasCustomDurationOverride) {
        const nextDur = sessionCategory === 'practical' ? labMins : lecMins;
        setSessionDurationMinutes(nextDur);
        setDurationDraft(String(nextDur));
        setSessionCreditWeight(
          sessionCategory === 'practical' ? (nextDur >= 180 ? 3 : nextDur >= 100 ? 2 : 1) : 1
        );
      }
    })
    .catch(() => { });
  return () => {
    cancelled = true;
  };
}, [selectedBranch]);

// Filter subjects for the selected branch and semester
const filteredSubjects = useMemo(() => {
  return availableSubjects.filter(s =>
    (s.branch.toLowerCase().includes(selectedBranch.toLowerCase()) || selectedBranch.toLowerCase().includes(s.branch.toLowerCase())) &&
    (selectedSemester ? s.semester === selectedSemester : true)
  );
}, [availableSubjects, selectedBranch, selectedSemester]);

// Set default subject if changed
useEffect(() => {
  if (filteredSubjects.length > 0 && (!selectedSubjectId || !filteredSubjects.some(s => s.id === selectedSubjectId))) {
    setSelectedSubjectId(filteredSubjects[0].id);
  }
}, [filteredSubjects, selectedSubjectId]);

// 2. Fetch Roster when Branch, Semester, or Section changes
const fetchStudents = async () => {
  if (typeof window !== 'undefined') {
    const token = localStorage.getItem('teacher_token') || localStorage.getItem('token');
    if (!token) return;
  }
  try {
    setLoadingStudents(true);
    setRosterError(null);
    const params = new URLSearchParams({
      branch: selectedBranch,
      semester: selectedSemester.toString(),
      section: selectedSection
    });
    if (sessionCategory === 'practical' && selectedSubBatch && selectedSubBatch !== 'All') {
      params.append('sub_batch', selectedSubBatch);
    }
    const res = await authFetchWithRetry(
      `${getApiBaseUrl()}/attendance/class-students?${params.toString()}`,
      {},
      { retries: 2, backoffMs: 350 }
    );
    if (res.ok) {
      const data = await res.json();
      const roster: Student[] = (data.students || []).sort((a: Student, b: Student) =>
        (a.roll_number || '').localeCompare(b.roll_number || '', undefined, { numeric: true, sensitivity: 'base' })
      );
      setStudents(roster);

      // Default all students to UNMARKED / ABSENT until scanned or confirmed
      const initialAttendance: Record<number, boolean> = {};
      roster.forEach(s => {
        initialAttendance[s.id] = false;
      });
      setAttendanceState(initialAttendance);
    } else {
      if (res.status === 401) {
        setIsAuthenticated(false);
        router.replace('/login');
        return;
      }
      setRosterError(`Server returned status ${res.status}. Could not fetch student roster.`);
    }
  } catch (e: any) {
    console.warn('Error fetching students roster:', e);
    setRosterError('Failed to synchronize student roster with campus server.');
  } finally {
    setLoadingStudents(false);
  }
};

  useEffect(() => {
    setQrSessionId(null);
    setQrToken('');
    fetchStudents();
  }, [selectedBranch, selectedSemester, selectedSection, sessionCategory, selectedSubBatch]);

useLiveSyncRefresh(() => {
  fetchTodaySessions();
  fetchStudents();
  fetchMeta();
}, ['attendance', 'sessions', 'timetable', 'students', 'directory', 'calendar', 'operations']);

// Attendance Toggles
const toggleAttendance = (studentId: number) => {
  setAttendanceState(prev => ({
    ...prev,
    [studentId]: !prev[studentId]
  }));
};

const markAll = (status: boolean) => {
  const updated: Record<number, boolean> = {};
  students.forEach(s => {
    updated[s.id] = status;
  });
  setAttendanceState(updated);
};

// Metrics
const totalStudentsCount = students.length;
const presentCount = useMemo(() => {
  return Object.values(attendanceState).filter(Boolean).length;
}, [attendanceState]);
const absentCount = totalStudentsCount - presentCount;
const turnoutPct = totalStudentsCount > 0 ? ((presentCount / totalStudentsCount) * 100).toFixed(1) : '0.0';

// Filtered Students in UI - Strictly sorted by roll number
const displayStudents = useMemo(() => {
  return [...students]
    .sort((a, b) => a.roll_number.localeCompare(b.roll_number, undefined, { numeric: true, sensitivity: 'base' }))
    .filter(s => {
      const matchesSearch = s.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
        s.roll_number.toLowerCase().includes(searchQuery.toLowerCase());
      if (!matchesSearch) return false;

      const isPres = !!attendanceState[s.id];
      if (filterTab === 'present') return isPres;
      if (filterTab === 'absent') return !isPres;
      return true;
    });
}, [students, attendanceState, searchQuery, filterTab]);

// Selected Subject Details
const currentSubjectObj = useMemo(() => {
  return availableSubjects.find(s => s.id === selectedSubjectId);
}, [availableSubjects, selectedSubjectId]);

// Dynamic Sub-Batches derived from active class roster + defaults
const availableSubBatches = useMemo(() => {
  const discovered = new Set<string>(['All']);
  students.forEach((s: any) => {
    const sb = (s.sub_batch || '').trim();
    if (sb && sb.toLowerCase() !== 'all') discovered.add(sb);
  });
  if (discovered.size === 1) {
    ['A1', 'A2', 'A3'].forEach(d => discovered.add(d));
  }
  return Array.from(discovered);
}, [students]);

// Dynamic 10-Second Anti-Proxy QR & Classroom Face Scanner States
const [isQrModalOpen, setIsQrModalOpen] = useState(false);
const [isQrFullscreen, setIsQrFullscreen] = useState(false);
const [qrGeoEnabled, setQrGeoEnabled] = useState(false);
const [qrGeoCoords, setQrGeoCoords] = useState<{ lat: number; lng: number } | null>(null);
const [qrGeoRadiusM, setQrGeoRadiusM] = useState<number>(150);
const [qrGeoBusy, setQrGeoBusy] = useState(false);
const [qrSessionId, setQrSessionId] = useState<number | null>(null);
const [qrToken, setQrToken] = useState<string | null>(null);
const [qrTimeLeft, setQrTimeLeft] = useState<number>(10);
const [qrCheckedInCount, setQrCheckedInCount] = useState<number>(0);
const [qrTotalExpected, setQrTotalExpected] = useState<number>(0);
const [qrRecentCheckins, setQrRecentCheckins] = useState<Array<{ id: number; roll_number: string; name: string; time: string }>>([]);
const [isQrStarting, setIsQrStarting] = useState(false);

// Live Classroom Face Scan + Photo Upload Drawer
const [isFaceDrawerOpen, setIsFaceDrawerOpen] = useState(false);
const [faceFacingMode, setFaceFacingMode] = useState<'environment' | 'user'>(() => {
  if (typeof window !== 'undefined') {
    const pref = (localStorage.getItem('teacher_preferred_camera') || '').toLowerCase();
    if (pref === 'front' || pref === 'user') return 'user';
  }
  return 'environment';
});
const [faceCameraActive, setFaceCameraActive] = useState(false);
const [faceCameraError, setFaceCameraError] = useState<string | null>(null);
const [faceScanning, setFaceScanning] = useState(false);
const [faceStatusMsg, setFaceStatusMsg] = useState<{ ok: boolean; text: string } | null>(null);
const [faceLightScore, setFaceLightScore] = useState<{ label: string; ok: boolean } | null>(null);
const faceVideoRef = useRef<HTMLVideoElement | null>(null);
const faceStreamRef = useRef<MediaStream | null>(null);

const stopTeacherFaceCamera = () => {
  if (faceStreamRef.current) {
    faceStreamRef.current.getTracks().forEach(t => t.stop());
    faceStreamRef.current = null;
  }
  if (faceVideoRef.current) {
    faceVideoRef.current.srcObject = null;
  }
  setFaceCameraActive(false);
};

useEffect(() => {
  if (!isFaceDrawerOpen) {
    stopTeacherFaceCamera();
    return;
  }
  let cancelled = false;
  const startCam = async () => {
    setFaceCameraError(null);
    if (typeof window !== 'undefined' && !window.isSecureContext) {
      setFaceCameraError('Live webcam requires HTTPS or localhost. Use "Upload Class / Student Photo" below.');
      return;
    }
    if (!navigator?.mediaDevices?.getUserMedia) {
      setFaceCameraError('Camera API unavailable in this browser. Use "Upload Class / Student Photo" below.');
      return;
    }
    try {
      stopTeacherFaceCamera();
      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: faceFacingMode, width: { ideal: 1280 }, height: { ideal: 720 } },
          audio: false,
        });
      } catch {
        stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      }
      if (cancelled) {
        stream.getTracks().forEach(t => t.stop());
        return;
      }
      faceStreamRef.current = stream;
      if (faceVideoRef.current) {
        faceVideoRef.current.srcObject = stream;
        await faceVideoRef.current.play().catch(() => { });
      }
      setFaceCameraActive(true);
    } catch (err: any) {
      if (!cancelled) {
        setFaceCameraError(err?.message || 'Camera permission denied. Allow Camera access or upload a photo.');
      }
    }
  };
  startCam();
  return () => {
    cancelled = true;
    stopTeacherFaceCamera();
  };
}, [isFaceDrawerOpen, faceFacingMode]);

useEffect(() => {
  if (!isFaceDrawerOpen || !faceCameraActive) {
    setFaceLightScore(null);
    return;
  }
  const meter = setInterval(() => {
    const video = faceVideoRef.current;
    if (!video || video.readyState < 2 || !video.videoWidth) return;
    try {
      const c = document.createElement('canvas');
      c.width = 64;
      c.height = 48;
      const ctx = c.getContext('2d');
      if (!ctx) return;
      ctx.drawImage(video, 0, 0, 64, 48);
      const { data } = ctx.getImageData(0, 0, 64, 48);
      let sum = 0;
      for (let i = 0; i < data.length; i += 4) {
        sum += 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
      }
      const mean = sum / (64 * 48);
      if (mean < 48) setFaceLightScore({ label: 'Low Light — Move to brighter area', ok: false });
      else if (mean > 228) setFaceLightScore({ label: 'Too Bright — Reduce glare', ok: false });
      else setFaceLightScore({ label: 'Lighting Optimal for Recognition', ok: true });
    } catch { }
  }, 1000);
  return () => clearInterval(meter);
}, [isFaceDrawerOpen, faceCameraActive]);

const ensureFaceScanSessionId = async (): Promise<number | null> => {
  if (qrSessionId) return qrSessionId;
  const token = typeof window !== 'undefined' ? (localStorage.getItem('token') || localStorage.getItem('teacher_token') || localStorage.getItem('access_token') || localStorage.getItem('admin_token') || localStorage.getItem('hod_token')) : '';
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const effSubjId = (sessionCategory === 'regular' || sessionCategory === 'proxy') ? (selectedSubjectId || null) : null;
  const res = await authFetchWithRetry(`${getApiBaseUrl()}/attendance/qr/init-session`, {
    method: 'POST',
    headers,
    body: JSON.stringify({
      subject_id: effSubjId,
      branch: selectedBranch,
      semester: selectedSemester,
      section: selectedSection,
      session_type: sessionCategory === 'guest' ? 'guest_lecture' : (sessionCategory === 'practical' ? 'practical' : (sessionCategory === 'test' ? 'test' : 'lecture')),
      duration_minutes: sessionDurationMinutes,
      credit_weight: sessionCreditWeight,
      sub_batch: sessionCategory === 'practical' ? selectedSubBatch : 'All',
      conducted_by_name: conductedByName || 'Faculty Coordinator',
      custom_subject_name: (customSubjectName && customSubjectName.trim())
        ? customSubjectName.trim()
        : (sessionCategory === 'guest' ? 'Special Guest Lecture' : (currentSubjectObj?.name || 'Classroom Lecture')),
      notes: sessionNotes || undefined
    })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'Could not initialize classroom scan session.');
  }
  const data = await res.json();
  setQrSessionId(data.session_id);
  return data.session_id;
};

const normalizeCanvasBlob = async (source: HTMLVideoElement | HTMLImageElement | ImageBitmap, maxEdge = 1280): Promise<Blob> => {
  const w = (source as any).videoWidth || (source as any).naturalWidth || source.width || 1280;
  const h = (source as any).videoHeight || (source as any).naturalHeight || source.height || 720;
  const scale = Math.min(1, maxEdge / Math.max(w, h));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(320, Math.round(w * scale));
  canvas.height = Math.max(240, Math.round(h * scale));
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error('Canvas unavailable');
  ctx.drawImage(source as any, 0, 0, canvas.width, canvas.height);
  return await new Promise<Blob>((resolve, reject) => {
    canvas.toBlob(b => (b ? resolve(b) : reject(new Error('Image encode failed'))), 'image/jpeg', 0.9);
  });
};

const markMatchedRollsInRoster = (rolls: string[], sourceLabel: string) => {
  const normSet = new Set(rolls.map(r => r.trim().toUpperCase()));
  const matchedIds: number[] = [];
  students.forEach(s => {
    if (normSet.has((s.roll_number || '').trim().toUpperCase())) {
      matchedIds.push(s.id);
    }
  });
  if (matchedIds.length > 0) {
    setAttendanceState(prev => {
      const next = { ...prev };
      matchedIds.forEach(id => { next[id] = true; });
      return next;
    });
    setStudentOverrides(prev => {
      const next = { ...prev };
      matchedIds.forEach(id => {
        if (!next[id]) next[id] = { tag: 'FACE_VERIFIED', remark: sourceLabel };
      });
      return next;
    });
  }
  return matchedIds.length;
};

const handleCaptureSingleFaceVerify = async () => {
  if (!faceVideoRef.current || faceScanning) return;
  setFaceScanning(true);
  setFaceStatusMsg(null);
  try {
    const sessionId = await ensureFaceScanSessionId();
    if (!sessionId) throw new Error('Active session missing.');
    const blob = await normalizeCanvasBlob(faceVideoRef.current, 960);
    const fd = new FormData();
    fd.append('image', blob, 'walkup_capture.jpg');
    const token = localStorage.getItem('token') || localStorage.getItem('teacher_token') || '';
    const res = await authFetchWithRetry(`${getApiBaseUrl()}/attendance/verify_single/${sessionId}`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: fd,
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok && data.success && data.student) {
      const roll = data.student.roll_number || data.student.roll || '';
      const name = data.student.full_name || data.student.name || roll;
      markMatchedRollsInRoster([roll], 'Verified via Live Walk-Up Face Scan');
      setFaceStatusMsg({ ok: true, text: `Verified & Marked Present: ${name} (${roll})` });
    } else {
      setFaceStatusMsg({ ok: false, text: data.error || data.detail || 'No matching student face detected. Adjust lighting & angle.' });
    }
  } catch (e: any) {
    setFaceStatusMsg({ ok: false, text: e?.message || 'Face scan failed.' });
  } finally {
    setFaceScanning(false);
  }
};

const handleUploadClassPhotoScan = async (e: React.ChangeEvent<HTMLInputElement>) => {
  const file = e.target.files?.[0];
  e.target.value = '';
  if (!file) return;
  setFaceScanning(true);
  setFaceStatusMsg(null);
  try {
    const sessionId = await ensureFaceScanSessionId();
    if (!sessionId) throw new Error('Active session missing.');
    const img = new Image();
    const objUrl = URL.createObjectURL(file);
    let blob: Blob = file;
    try {
      await new Promise<void>((res, rej) => {
        img.onload = () => res();
        img.onerror = () => rej();
        img.src = objUrl;
      });
      blob = await normalizeCanvasBlob(img, 1280);
    } catch {
      blob = file;
    } finally {
      URL.revokeObjectURL(objUrl);
    }
    const fd = new FormData();
    fd.append('image', blob, file.name || 'classroom_photo.jpg');
    const token = localStorage.getItem('token') || localStorage.getItem('teacher_token') || '';
    const res = await authFetchWithRetry(`${getApiBaseUrl()}/attendance/scan/${sessionId}`, {
      method: 'POST',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: fd,
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      const rolls: string[] = Array.isArray(data.present_roll_numbers) ? data.present_roll_numbers : [];
      const matched = markMatchedRollsInRoster(rolls, 'Matched from Classroom Group Photo');
      setFaceStatusMsg({
        ok: rolls.length > 0,
        text: rolls.length > 0
          ? `${rolls.length} face(s) matched (${matched} updated in active roster): ${rolls.join(', ')}`
          : (data.message || 'No enrolled faces matched in uploaded photo.')
      });
    } else {
      setFaceStatusMsg({ ok: false, text: data.detail || 'Group photo scan failed.' });
    }
  } catch (err: any) {
    setFaceStatusMsg({ ok: false, text: err?.message || 'Error uploading photo for scan.' });
  } finally {
    setFaceScanning(false);
  }
};

useEffect(() => {
  if (isReviewOpen || submissionSuccess || isKioskModalOpen || isExitChallengeOpen || isQrModalOpen || isTodaySessionsModalOpen || correctionTarget || isCopilotOpen) {
    document.body.style.overflow = 'hidden';
  } else {
    document.body.style.overflow = '';
  }
  return () => {
    document.body.style.overflow = '';
  };
}, [isReviewOpen, submissionSuccess, isKioskModalOpen, isExitChallengeOpen, isQrModalOpen, isTodaySessionsModalOpen, correctionTarget, isCopilotOpen]);

// Dynamic QR 10-Second Auto-Rotation Loop
useEffect(() => {
  if (!isQrModalOpen || !qrSessionId) return;

  let tick = 10;
  setQrTimeLeft(10);
  const timer = setInterval(() => {
    tick -= 1;
    if (tick <= 0) {
      tick = 10;
      setQrTimeLeft(10);
      fetchNextQrToken();
    } else {
      setQrTimeLeft(tick);
      if (tick === 8 || tick === 6 || tick === 4 || tick === 2) {
        syncLiveCheckins();
      }
    }
  }, 1000);

  const syncLiveCheckins = async () => {
    try {
      const token = typeof window !== 'undefined' ? (localStorage.getItem('token') || localStorage.getItem('teacher_token') || localStorage.getItem('access_token') || localStorage.getItem('admin_token') || localStorage.getItem('hod_token')) : '';
      const headers: Record<string, string> = {};
      if (token) headers['Authorization'] = `Bearer ${token}`;
      const res = await authFetchWithRetry(`${getApiBaseUrl()}/attendance/qr/token/${qrSessionId}`, { headers });
      if (res.ok) {
        const data = await res.json();
        setQrCheckedInCount(data.checked_in_count || 0);
        setQrRecentCheckins(data.recent_checkins || []);
        if (data.recent_checkins && data.recent_checkins.length > 0) {
          setAttendanceState(prev => {
            const next = { ...prev };
            data.recent_checkins.forEach((item: any) => {
              next[item.id] = true;
            });
            return next;
          });
          setStudentOverrides(prev => {
            const next = { ...prev };
            data.recent_checkins.forEach((item: any) => {
              if (!next[item.id]) {
                next[item.id] = { tag: 'QR_VERIFIED', remark: `Live 10s Dynamic QR Verified at ${item.time}` };
              }
            });
            return next;
          });
        }
      }
    } catch {
      // silent sync error
    }
  };

  const fetchNextQrToken = async () => {
    try {
      const token = typeof window !== 'undefined' ? (localStorage.getItem('token') || localStorage.getItem('teacher_token') || localStorage.getItem('access_token') || localStorage.getItem('admin_token') || localStorage.getItem('hod_token')) : '';
      const headers: Record<string, string> = {};
      if (token) headers['Authorization'] = `Bearer ${token}`;
      const res = await authFetchWithRetry(`${getApiBaseUrl()}/attendance/qr/token/${qrSessionId}`, { headers });
      if (res.ok) {
        const data = await res.json();
        setQrToken(data.token);
        setQrCheckedInCount(data.checked_in_count || 0);
        setQrRecentCheckins(data.recent_checkins || []);
        if (data.recent_checkins && data.recent_checkins.length > 0) {
          setAttendanceState(prev => {
            const next = { ...prev };
            data.recent_checkins.forEach((item: any) => {
              next[item.id] = true;
            });
            return next;
          });
          setStudentOverrides(prev => {
            const next = { ...prev };
            data.recent_checkins.forEach((item: any) => {
              if (!next[item.id]) {
                next[item.id] = { tag: 'QR_VERIFIED', remark: `Live 10s Dynamic QR Verified at ${item.time}` };
              }
            });
            return next;
          });
        }
      }
    } catch (e) {
      console.error('Failed to rotate QR token:', e);
    }
  };

  return () => clearInterval(timer);
}, [isQrModalOpen, qrSessionId]);

const captureTeacherGeofence = async (enable: boolean) => {
  if (!enable) {
    setQrGeoEnabled(false);
    setQrGeoCoords(null);
    return;
  }
  if (typeof navigator === 'undefined' || !navigator.geolocation) {
    showToast('Browser geolocation unavailable on this device.');
    return;
  }
  setQrGeoBusy(true);
  try {
    const pos = await new Promise<GeolocationPosition>((resolve, reject) =>
      navigator.geolocation.getCurrentPosition(resolve, reject, { enableHighAccuracy: true, timeout: 8000 })
    );
    const coords = { lat: pos.coords.latitude, lng: pos.coords.longitude };
    setQrGeoCoords(coords);
    setQrGeoEnabled(true);
    if (isQrModalOpen && qrSessionId) {
      await switchQrClass(selectedBranch, selectedSemester, selectedSection, selectedSubjectId, coords);
    }
  } catch (e: any) {
    showToast(e?.message || 'Location permission denied. Allow Location to lock QR geofence.');
    setQrGeoEnabled(false);
  } finally {
    setQrGeoBusy(false);
  }
};

const handleStartQrBroadcast = async () => {
  setIsQrStarting(true);
  try {
    const token = typeof window !== 'undefined' ? (localStorage.getItem('token') || localStorage.getItem('teacher_token') || localStorage.getItem('access_token') || localStorage.getItem('admin_token') || localStorage.getItem('hod_token')) : '';
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const effectiveSubjectId = (sessionCategory === 'regular' || sessionCategory === 'proxy') ? (selectedSubjectId || null) : null;

    const res = await authFetchWithRetry(`${getApiBaseUrl()}/attendance/qr/init-session`, {
      method: 'POST',
      headers,
      body: JSON.stringify({
        subject_id: effectiveSubjectId,
        session_id: qrSessionId || undefined,
        branch: selectedBranch,
        semester: selectedSemester,
        section: selectedSection,
        session_type: sessionCategory === 'guest' ? 'guest_lecture' : (sessionCategory === 'practical' ? 'practical' : (sessionCategory === 'test' ? 'test' : 'lecture')),
        duration_minutes: sessionDurationMinutes,
        credit_weight: sessionCreditWeight,
        sub_batch: sessionCategory === 'practical' ? selectedSubBatch : 'All',
        conducted_by_name: conductedByName || 'Faculty Coordinator',
        custom_subject_name: (customSubjectName && customSubjectName.trim())
          ? customSubjectName.trim()
          : (sessionCategory === 'guest'
            ? 'Special Guest Lecture'
            : (currentSubjectObj?.name || 'Classroom Lecture')),
        notes: sessionNotes || undefined,
        ...(qrGeoEnabled && qrGeoCoords ? { lat: qrGeoCoords.lat, lng: qrGeoCoords.lng, geofence_radius_m: qrGeoRadiusM } : {}),
      })
    });

    if (res.ok) {
      const data = await res.json();
      setQrSessionId(data.session_id);
      setQrToken(data.token);
      setQrTimeLeft(10);
      setQrCheckedInCount(data.checked_in_count || 0);
      setQrTotalExpected(data.total_expected || (students.length > 0 ? students.length : 1));
      setQrRecentCheckins(data.recent_checkins || []);
      setIsQrModalOpen(true);
    } else {
      const err = await res.json().catch(() => ({}));
      showToast(`Could not initiate Dynamic QR Broadcast: ${err.detail || 'Authorization failed'}`);
    }
  } catch {
    showToast('Network error connecting to Dynamic QR generator.');
  } finally {
    setIsQrStarting(false);
  }
};

// Switch Class & Topic Directly Inside Live QR Modal
const switchQrClass = async (
  branch: string,
  sem: number,
  sec: string,
  subjId: number | null,
  overrideCoords?: { lat: number; lng: number } | null
) => {
  let targetSubjId = subjId;
  const branchSemSubjects = availableSubjects.filter(s =>
    (s.branch.toLowerCase().includes(branch.toLowerCase()) || branch.toLowerCase().includes(s.branch.toLowerCase())) &&
    (sem ? s.semester === sem : true)
  );
  if (branchSemSubjects.length > 0 && (!targetSubjId || !branchSemSubjects.some(s => s.id === targetSubjId))) {
    targetSubjId = branchSemSubjects[0].id;
  }
  setSelectedBranch(branch);
  setSelectedSemester(sem);
  setSelectedSection(sec);
  setSelectedSubjectId(targetSubjId);
  setIsQrStarting(true);
  try {
    const token = typeof window !== 'undefined' ? (localStorage.getItem('token') || localStorage.getItem('teacher_token') || localStorage.getItem('access_token') || localStorage.getItem('admin_token') || localStorage.getItem('hod_token')) : '';
    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (token) headers['Authorization'] = `Bearer ${token}`;

    const matchedSubj = availableSubjects.find(s => s.id === targetSubjId);
    const effectiveSubjectId = (sessionCategory === 'regular' || sessionCategory === 'proxy') ? (targetSubjId || null) : null;
    const geo = overrideCoords || (qrGeoEnabled ? qrGeoCoords : null);

    const res = await authFetchWithRetry(`${getApiBaseUrl()}/attendance/qr/init-session`, {
      method: 'POST',
      headers,
      body: JSON.stringify({
        subject_id: effectiveSubjectId,
        branch: branch,
        semester: sem,
        section: sec,
        session_type: sessionCategory === 'guest' ? 'guest_lecture' : (sessionCategory === 'practical' ? 'practical' : (sessionCategory === 'test' ? 'test' : 'lecture')),
        duration_minutes: sessionDurationMinutes,
        credit_weight: sessionCreditWeight,
        sub_batch: sessionCategory === 'practical' ? selectedSubBatch : 'All',
        conducted_by_name: conductedByName || 'Faculty Coordinator',
        custom_subject_name: (customSubjectName && customSubjectName.trim())
          ? customSubjectName.trim()
          : (sessionCategory === 'guest'
            ? 'Special Guest Lecture'
            : (matchedSubj?.name || currentSubjectObj?.name || 'Classroom Lecture')),
        notes: sessionNotes || undefined,
        ...(geo ? { lat: geo.lat, lng: geo.lng, geofence_radius_m: qrGeoRadiusM } : {}),
      })
    });

    if (res.ok) {
      const data = await res.json();
      setQrSessionId(data.session_id);
      setQrToken(data.token);
      setQrTimeLeft(10);
      setQrCheckedInCount(data.checked_in_count || 0);
      setQrTotalExpected(data.total_expected || 0);
      setQrRecentCheckins(data.recent_checkins || []);
    }
  } catch (e) {
    console.error('Error switching class in QR modal:', e);
  } finally {
    setIsQrStarting(false);
  }
};

// Submit Final Attendance to Backend
const handleFinalSubmit = async () => {
  try {
    setSubmitting(true);
    // Strictly sequential payload by roll number
    const attendanceList = [...students]
      .sort((a, b) => a.roll_number.localeCompare(b.roll_number, undefined, { numeric: true, sensitivity: 'base' }))
      .map(s => {
        const override = studentOverrides[s.id];
        const isPresent = override ? true : !!attendanceState[s.id];
        const statusTag = override ? override.tag : (attendanceState[s.id] ? 'PRESENT' : 'ABSENT');
        const remarks = override ? override.remark : (!attendanceState[s.id] ? 'Marked Absent in classroom session' : null);
        return {
          student_id: s.id,
          roll_number: s.roll_number,
          is_present: isPresent,
          status_tag: statusTag,
          remarks: remarks
        };
      });

      if (res.ok) {
        const result = await res.json();
        setSubmissionSuccess(result);
        setQrSessionId(null);
        setQrToken('');
        setIsReviewOpen(false);
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('campus-notification', {
            detail: {
              type: 'attendance_submission',
              title: 'Attendance Submitted',
              detail: `${conductedByName.trim() || 'Faculty'} submitted attendance for ${currentSubjectObj?.name || 'Lecture'} • ${presentCount} Present`,
              time: 'Just now',
              badge: `${presentCount} Present`
            }
          }));
        }
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(`Error submitting attendance: ${err.detail || 'Server error'}`);
      }
    } catch {
      // Save safely into browser Offline Outbox Queue so no classroom attendance is ever lost
      if (typeof window !== 'undefined') {
        try {
          let queue: any[] = JSON.parse(localStorage.getItem('teacher_offline_outbox_v1') || '[]');
          if (!Array.isArray(queue)) queue = [];
          queue.push({
            id: `off_${Date.now()}`,
            queued_at: new Date().toISOString(),
            payload: {
              session_id: qrSessionId || undefined,
              branch: selectedBranch,
              semester: selectedSemester,
              section: selectedSection,
              session_type: sessionCategory === 'guest' ? 'guest_lecture' : (sessionCategory === 'practical' ? 'practical' : (sessionCategory === 'test' ? 'test' : 'lecture')),
              duration_minutes: sessionDurationMinutes,
              credit_weight: sessionCreditWeight,
              sub_batch: sessionCategory === 'practical' ? selectedSubBatch : 'All',
              subject_id: (sessionCategory === 'regular' || sessionCategory === 'proxy') ? selectedSubjectId : null,
              custom_subject_name: (customSubjectName && customSubjectName.trim()) ? customSubjectName.trim() : (currentSubjectObj?.name || 'Lecture'),
              conducted_by_name: conductedByName.trim() || 'Faculty Coordinator',
              notes: [sessionCategory === 'proxy' ? '[Proxy Lecture]' : '', isSecondLecture ? '[Lecture 2 of the day]' : '', sessionNotes.trim()].filter(Boolean).join(' ') || null,
              attendance: [...students].map(s => ({
                student_id: s.id,
                roll_number: s.roll_number,
                is_present: studentOverrides[s.id] ? true : !!attendanceState[s.id],
                status_tag: studentOverrides[s.id]?.tag || (attendanceState[s.id] ? 'PRESENT' : 'ABSENT'),
                remarks: studentOverrides[s.id]?.remark || null,
              }))
            }
          });
          localStorage.setItem('teacher_offline_outbox_v1', JSON.stringify(queue));
          setOfflineQueueCount(queue.length);
          setIsReviewOpen(false);
          showToast('Offline / network drop detected: Attendance safely queued locally and will auto-sync when online!', 'success');
          return;
        } catch { }
      }
    } else {
      const err = await res.json().catch(() => ({}));
      showToast(`Error submitting attendance: ${err.detail || 'Server error'}`);
    }
  } catch {
    // Save safely into browser Offline Outbox Queue so no classroom attendance is ever lost
    if (typeof window !== 'undefined') {
      try {
        let queue: any[] = JSON.parse(localStorage.getItem('teacher_offline_outbox_v1') || '[]');
        if (!Array.isArray(queue)) queue = [];
        queue.push({
          id: `off_${Date.now()}`,
          queued_at: new Date().toISOString(),
          payload: {
            session_id: qrSessionId || undefined,
            branch: selectedBranch,
            semester: selectedSemester,
            section: selectedSection,
            session_type: sessionCategory === 'guest' ? 'guest_lecture' : (sessionCategory === 'practical' ? 'practical' : (sessionCategory === 'test' ? 'test' : 'lecture')),
            duration_minutes: sessionDurationMinutes,
            credit_weight: sessionCreditWeight,
            sub_batch: sessionCategory === 'practical' ? selectedSubBatch : 'All',
            subject_id: (sessionCategory === 'regular' || sessionCategory === 'proxy') ? selectedSubjectId : null,
            custom_subject_name: (customSubjectName && customSubjectName.trim()) ? customSubjectName.trim() : (currentSubjectObj?.name || 'Lecture'),
            conducted_by_name: conductedByName.trim() || 'Faculty Coordinator',
            notes: notesCombined || null,
            attendance: [...students].map(s => ({
              student_id: s.id,
              roll_number: s.roll_number,
              is_present: studentOverrides[s.id] ? true : !!attendanceState[s.id],
              status_tag: studentOverrides[s.id]?.tag || (attendanceState[s.id] ? 'PRESENT' : 'ABSENT'),
              remarks: studentOverrides[s.id]?.remark || null,
            }))
          }
        });
        localStorage.setItem('teacher_offline_outbox_v1', JSON.stringify(queue));
        setOfflineQueueCount(queue.length);
        setIsReviewOpen(false);
        showToast('Offline / network drop detected: Attendance safely queued locally and will auto-sync when online!', 'success');
        return;
      } catch { }
    }
    showToast('Failed to connect to backend server. Please check your connection.');
  } finally {
    setSubmitting(false);
  }
};

if (isAuthenticated === false || isAuthenticated === null) {
  return (
    <AppleDeluxeShell facultyName={conductedByName || 'Faculty Member'}>
      <div className="min-h-[50vh] flex flex-col items-center justify-center p-8 space-y-3">
        <div className="h-9 w-9 rounded-full border-2 border-stone-300 border-t-stone-800 animate-spin" />
        <p className="text-xs font-semibold text-stone-500">Checking faculty authorization & redirecting...</p>
      </div>
    </AppleDeluxeShell>
  );
}

return (
  <AppleDeluxeShell facultyName={conductedByName || 'Faculty Member'}>
    <div className="w-full space-y-6 pt-4 sm:pt-6">

      {/* Floating Toast Notification */}
      <AnimatePresence>
        {toastNotification && (
          <motion.div
            initial={{ opacity: 0, y: -10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -10 }}
            className={`p-3.5 rounded-2xl text-xs font-bold border shadow-md flex items-center justify-between ${toastNotification.type === 'success'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
              : 'bg-rose-50 border-rose-200 text-rose-800'
              }`}
          >
            <span>{toastNotification.message}</span>
            <button
              type="button"
              onClick={() => setToastNotification(null)}
              className="ml-3 text-stone-400 hover:text-stone-700"
            >
              ✕
            </button>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Top Operational Bar: Faculty Info, Live Date & Time, Today's Sessions, AI Copilot, Sign Out */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-stone-100/70 p-2.5 px-4 rounded-2xl border border-stone-200/70">
        <div className="flex flex-wrap items-center gap-2 text-xs text-stone-600 font-semibold">
          <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse"></span>
          <span>Faculty Attendance Console</span>
          <span className="text-stone-300">•</span>
          <span className="text-stone-800 font-bold">{conductedByName || 'Faculty Member'}</span>
          <span className="text-stone-400 font-normal">({selectedBranch})</span>
          {currentIstDate && (
            <>
              <span className="text-stone-300">•</span>
              <span className="px-2 py-0.5 rounded-full bg-white border border-stone-200/90 text-stone-700 font-mono text-[11px] font-bold shadow-2xs">
                {currentIstDate}{currentIstTime ? ` • ${currentIstTime}` : ''}
              </span>
            </>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {offlineQueueCount > 0 && (
            <button
              type="button"
              onClick={syncOfflineOutbox}
              className="px-3 py-1.5 rounded-xl bg-amber-50 hover:bg-amber-100 border border-amber-200 text-amber-800 text-xs font-bold transition flex items-center space-x-1.5 shadow-xs cursor-pointer"
            >
              <span>Sync Offline ({offlineQueueCount})</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => setIsCopilotOpen(true)}
            className="px-3 py-1.5 rounded-xl bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-700 hover:to-indigo-700 text-white text-xs font-bold transition flex items-center space-x-1.5 shadow-xs cursor-pointer"
          >
            <Bot className="h-3.5 w-3.5" />
            <span>Helpify AI</span>
          </button>
          <button
            type="button"
            onClick={() => {
              fetchTodaySessions();
              setIsTodaySessionsModalOpen(true);
            }}
            className="px-3 py-1.5 rounded-xl bg-white hover:bg-stone-50 border border-stone-200 text-stone-700 text-xs font-bold transition flex items-center space-x-1.5 shadow-xs cursor-pointer"
          >
            <Clock className="h-3.5 w-3.5 text-stone-500" />
            <span>Today&apos;s Sessions ({todaySessions.length})</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setKioskPinError(null);
              setKioskPinSuccess(null);
              setIsKioskModalOpen(true);
            }}
            className="px-3 py-1.5 rounded-xl bg-white hover:bg-stone-50 border border-stone-200 text-stone-700 text-xs font-bold transition flex items-center space-x-1.5 shadow-xs cursor-pointer"
            title="Set or update Kiosk Exit PIN"
          >
            <KeyRound className="h-3.5 w-3.5 text-stone-500" />
            <span>{kioskExitPin ? 'PIN 🔒' : 'Kiosk PIN'}</span>
          </button>
          <button
            type="button"
            onClick={handleRequestSignOut}
            className="px-3 py-1.5 rounded-xl bg-white hover:bg-rose-50 hover:text-rose-700 border border-stone-200 text-stone-700 text-xs font-bold transition flex items-center space-x-1.5 shadow-xs cursor-pointer"
            title={kioskExitPin ? 'Kiosk Locked • Enter PIN to Sign Out' : 'Sign Out of Faculty Console'}
          >
            <LogOut className="h-3.5 w-3.5" />
            <span>Sign Out</span>
          </button>
          <button
            type="button"
            onClick={handleRequestHomeExit}
            className="px-3 py-1.5 rounded-xl bg-stone-900 hover:bg-stone-800 text-white text-xs font-bold transition flex items-center space-x-1.5 shadow-xs"
            title={kioskExitPin ? "Kiosk Locked • Enter PIN to Exit" : "Return to Home"}
          >
            <Lock className={`h-3.5 w-3.5 ${kioskExitPin ? 'text-amber-400' : 'text-stone-300'}`} />
            <span>Exit</span>
          </button>
        </div>
      </div>

      {/* Step 1: Lecture & Class Setup Card */}
      <div className="rounded-3xl bg-white/90 border border-stone-200/80 p-6 sm:p-8 backdrop-blur-xl shadow-sm space-y-6">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3 border-b border-stone-100 pb-4">
          <div>
            <div className="flex items-center space-x-2">
              <Layers className="h-5 w-5 text-stone-700" />
              <h2 className="text-lg font-bold text-stone-900">1. Select Target Class & Lecture Details</h2>
            </div>
            <p className="text-xs text-stone-500 mt-1">
              Configure the department, semester, section, and choose between regular subject or guest lecture.
            </p>
          </div>

          {/* Lecture Mode Tabs with Multi-Hour Lab & Test Support */}
          <div className="flex flex-wrap rounded-2xl bg-stone-100 p-1 border border-stone-200/80 gap-1 self-stretch sm:self-auto">
            <button
              type="button"
              onClick={() => { setSessionCategory('regular'); applyDurationMinutes(defaultLectureMinutes, 'regular', false); }}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold transition flex items-center space-x-1.5 ${sessionCategory === 'regular'
                ? 'bg-white text-stone-900 shadow-sm'
                : 'text-stone-500 hover:text-stone-800'
                }`}
            >
              <BookOpen className="h-3.5 w-3.5" />
              <span>Regular ({defaultLectureMinutes}m)</span>
            </button>
            <button
              type="button"
              onClick={() => { setSessionCategory('practical'); applyDurationMinutes(defaultLabMinutes, 'practical', false); }}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold transition flex items-center space-x-1.5 ${sessionCategory === 'practical'
                ? 'bg-white text-emerald-800 shadow-sm'
                : 'text-stone-500 hover:text-stone-800'
                }`}
            >
              <Sparkles className="h-3.5 w-3.5 text-emerald-600" />
              <span>Practical / Lab ({defaultLabMinutes}m)</span>
            </button>
            <button
              type="button"
              onClick={() => { setSessionCategory('test'); applyDurationMinutes(defaultLectureMinutes, 'test', false); }}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold transition flex items-center space-x-1.5 ${sessionCategory === 'test'
                ? 'bg-white text-blue-800 shadow-sm'
                : 'text-stone-500 hover:text-stone-800'
                }`}
            >
              <Check className="h-3.5 w-3.5 text-blue-600" />
              <span>Class Test / Exam</span>
            </button>
            <button
              type="button"
              onClick={() => { setSessionCategory('guest'); applyDurationMinutes(defaultLectureMinutes, 'guest', false); }}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold transition flex items-center space-x-1.5 ${sessionCategory === 'guest'
                ? 'bg-white text-purple-700 shadow-sm'
                : 'text-stone-500 hover:text-stone-800'
                }`}
            >
              <Sparkles className="h-3.5 w-3.5 text-amber-500" />
              <span>Guest Lecture</span>
            </button>
            <button
              type="button"
              onClick={() => { setSessionCategory('proxy'); applyDurationMinutes(defaultLectureMinutes, 'proxy', false); }}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold transition flex items-center space-x-1.5 ${sessionCategory === 'proxy'
                ? 'bg-white text-amber-700 shadow-sm'
                : 'text-stone-500 hover:text-stone-800'
                }`}
            >
              <Users className="h-3.5 w-3.5" />
              <span>Proxy Class</span>
            </button>
          </div>
        </div>

        {/* Flexible Lecture Duration Selector (30 / 40 / 45 / 50 / 60 / Custom Minutes) */}
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-stone-50/90 border border-stone-200/80 px-4 py-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="inline-flex items-center gap-1.5 font-bold text-stone-700 mr-1">
              <Clock className="h-3.5 w-3.5 text-stone-500" />
              <span>Lecture Duration:</span>
            </span>
            {[30, 40, 45, 50, 60, 90, 120, 180].map((mins) => (
              <button
                key={mins}
                type="button"
                onClick={() => applyDurationMinutes(mins, sessionCategory)}
                className={`px-2.5 py-1 rounded-xl font-bold transition ${sessionDurationMinutes === mins
                  ? 'bg-stone-900 text-white shadow-sm'
                  : 'bg-white text-stone-700 border border-stone-200 hover:bg-stone-100'
                  }`}
              >
                {mins}m
              </button>
            ))}
            <div className="inline-flex items-center gap-1 bg-white border border-stone-200 rounded-xl px-2.5 py-1 ml-1">
              <span className="text-[11px] font-semibold text-stone-500">Custom:</span>
              <input
                type="number"
                min={10}
                max={360}
                value={durationDraft}
                onChange={(e) => {
                  const raw = e.target.value;
                  setDurationDraft(raw);
                  const val = parseInt(raw, 10);
                  if (!Number.isNaN(val) && val >= 10 && val <= 360) {
                    setHasCustomDurationOverride(true);
                    setSessionDurationMinutes(val);
                    setSessionCreditWeight(
                      sessionCategory === 'practical' ? (val >= 180 ? 3 : val >= 100 ? 2 : 1) : 1
                    );
                  }
                }}
                onBlur={() => {
                  const val = parseInt(durationDraft, 10);
                  applyDurationMinutes(Number.isNaN(val) ? sessionDurationMinutes : val, sessionCategory);
                }}
                className="w-12 text-xs font-bold text-stone-900 bg-transparent focus:outline-none text-center"
                aria-label="Custom lecture duration in minutes"
              />
              <span className="text-[11px] font-semibold text-stone-400">min</span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {sessionCategory === 'practical' && (
              <div className="flex items-center space-x-1 border-r border-stone-200 pr-2.5">
                <span className="text-[11px] font-bold text-emerald-900">Batch:</span>
                {availableSubBatches.map((b) => (
                  <button
                    key={b}
                    type="button"
                    onClick={() => setSelectedSubBatch(b)}
                    className={`px-2 py-0.5 rounded-lg text-[11px] font-bold transition ${selectedSubBatch === b ? 'bg-emerald-800 text-white shadow-2xs' : 'bg-white text-emerald-800 border border-emerald-200'
                      }`}
                  >
                    {b}
                  </button>
                ))}
              </div>
            )}
            <span className="px-2.5 py-1 rounded-xl bg-white border border-stone-200 font-bold text-stone-700">
              {sessionDurationMinutes} min • {sessionCreditWeight} Credit {sessionCreditWeight > 1 ? 'Units' : 'Unit'}
            </span>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {/* Department Dropdown (Apple Luxury Style) */}
          <AppleSelect
            label="Department / Branch"
            icon={<Building2 className="h-4 w-4" />}
            value={selectedBranch}
            onChange={(val) => setSelectedBranch(val)}
            options={branches.map(b => ({
              value: b,
              label: b,
              badge: b.split(' ').map(w => w[0]).join('').slice(0, 3).toUpperCase()
            }))}
          />

          {/* Semester Dropdown (Apple Luxury Style) */}
          <AppleSelect
            label="Year / Semester"
            icon={<Calendar className="h-4 w-4" />}
            value={selectedSemester}
            onChange={(val) => setSelectedSemester(Number(val))}
            options={availableSemesters.map(s => ({
              value: s,
              label: `Semester ${s}`,
              sublabel: s <= 2 ? 'Year 1' : (s <= 4 ? 'Year 2' : (s <= 6 ? 'Year 3' : 'Year 4')),
              badge: `Sem ${s}`
            }))}
          />

          {/* Section Selector (Apple Segmented Style) */}
          <div>
            <label className="block text-xs font-bold uppercase tracking-wider text-stone-500 mb-1.5 select-none">
              Class Section
            </label>
            <div className="flex p-1 rounded-2xl bg-stone-100/90 border border-stone-200/90 h-[46px] items-center">
              {availableSections.map(sec => (
                <button
                  key={sec}
                  type="button"
                  onClick={() => setSelectedSection(sec)}
                  className={`flex-1 h-full rounded-xl text-xs font-bold transition-all duration-200 flex items-center justify-center ${selectedSection === sec
                    ? 'bg-stone-900 text-white shadow-xs'
                    : 'text-stone-600 hover:text-stone-900 hover:bg-stone-200/50'
                    }`}
                >
                  Sec {sec}
                </button>
              ))}
            </div>
          </div>

          {/* Conducted By Input (Apple Style with Icon) */}
          <div>
            <label className="block text-xs font-bold uppercase tracking-wider text-stone-500 mb-1.5 select-none">
              Conducted By (Teacher Name)
            </label>
            <div className="relative h-[46px]">
              <UserCheck className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-stone-400" />
              <input
                type="text"
                value={conductedByName}
                onChange={(e) => setConductedByName(e.target.value)}
                placeholder="e.g. Faculty Name / Guest Speaker"
                className="w-full h-full pl-10 pr-4 rounded-2xl bg-stone-50/90 border border-stone-200/90 text-stone-900 text-sm font-semibold placeholder-stone-400 focus:outline-none focus:bg-white focus:border-stone-900 focus:ring-2 focus:ring-stone-900/10 transition-all duration-200"
              />
            </div>
          </div>
        </div>

        {/* Subject or Guest Lecture Topic Specification */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
          {/* Academic Subject (Apple Luxury Dropdown) */}
          {sessionCategory === 'regular' || sessionCategory === 'proxy' ? (
            <AppleSelect
              label="Academic Subject"
              icon={<BookOpen className="h-4 w-4" />}
              value={selectedSubjectId || ''}
              onChange={(val) => setSelectedSubjectId(val ? Number(val) : null)}
              options={
                filteredSubjects.length > 0
                  ? filteredSubjects.map(subj => ({
                    value: subj.id,
                    label: `${subj.code} — ${subj.name}`,
                    badge: `Sem ${subj.semester}`
                  }))
                  : [{ value: '', label: 'Core Departmental Lecture', badge: 'General' }]
              }
              placeholder="Select Academic Subject..."
            />
          ) : (
            <div>
              <label className="block text-xs font-bold uppercase tracking-wider text-purple-700 mb-1.5 flex items-center space-x-1.5 select-none">
                <Sparkles className="h-3.5 w-3.5 text-amber-500" />
                <span>Guest Lecture Title / Topic Covered</span>
              </label>
              <div className="relative h-[46px]">
                <Sparkles className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-purple-500" />
                <input
                  type="text"
                  value={customSubjectName}
                  onChange={(e) => setCustomSubjectName(e.target.value)}
                  placeholder="e.g. Special Guest Lecture / Seminar Topic"
                  className="w-full h-full pl-10 pr-4 rounded-2xl bg-purple-50/40 border border-purple-200 text-stone-900 text-sm font-semibold placeholder-purple-400 focus:outline-none focus:bg-white focus:border-purple-600 focus:ring-2 focus:ring-purple-600/10 transition-all duration-200"
                />
              </div>
            </div>
          )}

          {/* Session Notes & Apple iOS-Style Switch */}
          <div>
            <div className="flex justify-between items-center mb-1.5 select-none">
              <label className="text-xs font-bold uppercase tracking-wider text-stone-500">
                Lecture Remarks / Slot Details
              </label>
              {/* Apple iOS-Style Switch */}
              <div
                onClick={() => setIsSecondLecture(!isSecondLecture)}
                className="flex items-center space-x-2 cursor-pointer group"
              >
                <div
                  className={`w-9 h-5 rounded-full transition-colors duration-200 ease-in-out relative p-0.5 ${isSecondLecture ? 'bg-stone-900' : 'bg-stone-200'
                    }`}
                >
                  <div
                    className={`w-4 h-4 rounded-full bg-white shadow-xs transition-transform duration-200 ease-in-out ${isSecondLecture ? 'translate-x-4' : 'translate-x-0'
                      }`}
                  />
                </div>
                <span className="text-[11px] font-bold text-stone-700 group-hover:text-stone-900">
                  2nd Lecture of the Day
                </span>
              </div>
            </div>
            <div className="relative h-[46px]">
              <FileText className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-stone-400" />
              <input
                type="text"
                value={sessionNotes}
                onChange={(e) => setSessionNotes(e.target.value)}
                placeholder="e.g. Extra afternoon slot, Lab practicals, Seminar session"
                className="w-full h-full pl-10 pr-4 rounded-2xl bg-stone-50/90 border border-stone-200/90 text-stone-900 text-sm font-semibold placeholder-stone-400 focus:outline-none focus:bg-white focus:border-stone-900 focus:ring-2 focus:ring-stone-900/10 transition-all duration-200"
              />
            </div>
          </div>
        </div>
      </div>

      {/* 🏆 Attendance Summary Stats Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">

        {/* 🪻 Lilac Squircle: Scanned Present */}
        <div className="rounded-[26px] bg-[#F3EFFE] border border-[#E5DCFA] p-5 flex flex-col justify-between shadow-2xs hover:shadow-xs transition duration-200">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-[#6D42C7]">Present</span>
            <div className="h-8 w-8 rounded-xl bg-purple-100/90 text-purple-700 flex items-center justify-center shadow-2xs">
              <CheckCircle2 className="h-4 w-4" />
            </div>
          </div>
          <div className="my-2">
            <span className="text-3xl font-extrabold text-stone-900 tracking-tight block">
              {presentCount}
            </span>
            <span className="text-[11px] text-stone-500 font-medium">
              Verified attendees
            </span>
          </div>
          <div className="pt-2 border-t border-purple-200/50 flex items-center justify-between text-[11px]">
            <span className="text-purple-700 font-semibold">Attendance Logged</span>
            <span className="font-mono text-purple-900 font-bold">{turnoutPct}%</span>
          </div>
        </div>

        {/* 🩵 Sky Blue Squircle: Total Class Strength */}
        <div className="rounded-[26px] bg-[#EDF6FE] border border-[#DAECFC] p-5 flex flex-col justify-between shadow-2xs hover:shadow-xs transition duration-200">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-[#1B66B2]">Enrolled</span>
            <div className="h-8 w-8 rounded-xl bg-blue-100/90 text-blue-700 flex items-center justify-center shadow-2xs">
              <Users className="h-4 w-4" />
            </div>
          </div>
          <div className="my-2">
            <span className="text-3xl font-extrabold text-stone-900 tracking-tight block">
              {totalStudentsCount}
            </span>
            <span className="text-[11px] text-stone-500 font-medium">
              Total batch strength
            </span>
          </div>
          <div className="pt-2 border-t border-blue-200/50 flex items-center justify-between text-[11px]">
            <span className="text-blue-700 font-semibold">Section Roster</span>
            <span className="font-mono text-blue-900 font-bold">Sem {selectedSemester} Sec {selectedSection}</span>
          </div>
        </div>

        {/* 🍑 Coral Squircle: Absent Students */}
        <div className="rounded-[26px] bg-[#FEF1F0] border border-[#FCD8D4] p-5 flex flex-col justify-between shadow-2xs hover:shadow-xs transition duration-200">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-[#C93B2B]">Absent</span>
            <div className="h-8 w-8 rounded-xl bg-rose-100/90 text-rose-700 flex items-center justify-center shadow-2xs">
              <XCircle className="h-4 w-4" />
            </div>
          </div>
          <div className="my-2">
            <span className="text-3xl font-extrabold text-stone-900 tracking-tight block">
              {absentCount}
            </span>
            <span className="text-[11px] text-stone-500 font-medium">
              Students missing
            </span>
          </div>
          <div className="pt-2 border-t border-rose-200/50 flex items-center justify-between text-[11px]">
            <span className="text-rose-700 font-semibold">Absent Rate</span>
            <span className="font-mono text-rose-900 font-bold">{(100 - Number(turnoutPct)).toFixed(1)}%</span>
          </div>
        </div>

        {/* 🟢 Emerald Squircle: Attendance Turnout */}
        <div className="rounded-[26px] bg-[#EFFBF5] border border-[#CEF4DE] p-5 flex flex-col justify-between shadow-2xs hover:shadow-xs transition duration-200">
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-[#1F7A4D]">Attendance Rate</span>
            <div className="h-8 w-8 rounded-xl bg-emerald-100/90 text-emerald-700 flex items-center justify-center shadow-2xs">
              <Clock className="h-4 w-4" />
            </div>
          </div>
          <div className="my-2">
            <span className="text-3xl font-extrabold text-stone-900 tracking-tight block">
              {turnoutPct}%
            </span>
            <span className="text-[11px] text-stone-500 font-medium">
              {presentCount} of {totalStudentsCount} Enrolled Present
            </span>
          </div>
          <div className="pt-2 border-t border-emerald-200/50 flex items-center justify-between text-[11px]">
            <span className="text-emerald-700 font-semibold">Session Standing</span>
            <span className="font-mono text-emerald-900 font-bold">{presentCount > 0 ? "Active Roster" : "Pending Records"}</span>
          </div>
        </div>

      </div>

      {/* Step 2: Student Attendance Marking Roster */}
      <div className="rounded-3xl bg-white/90 border border-stone-200/80 p-6 sm:p-8 backdrop-blur-xl shadow-sm space-y-6">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 border-b border-stone-100 pb-4">
          <div>
            <div className="flex items-center space-x-2">
              <Users className="h-5 w-5 text-emerald-600" />
              <h2 className="text-lg font-bold text-stone-900">2. Mark Student Attendance Roster</h2>
            </div>
            <p className="text-xs text-stone-500 mt-1">
              Showing enrolled students for <span className="text-stone-900 font-semibold">{selectedBranch} Sem {selectedSemester} Sec {selectedSection}</span>. Tap to toggle status.
            </p>
          </div>

          {/* Turnout Stats Pill */}
          <div className="flex items-center space-x-4 bg-stone-100/80 px-4 py-2 rounded-2xl border border-stone-200/80 shadow-2xs">
            <div>
              <div className="text-[10px] uppercase font-bold text-stone-500">Present</div>
              <div className="text-base font-extrabold text-emerald-600">{presentCount} <span className="text-xs text-stone-400 font-normal">/ {totalStudentsCount}</span></div>
            </div>
            <div className="h-7 w-[1px] bg-stone-200" />
            <div>
              <div className="text-[10px] uppercase font-bold text-stone-500">Absent</div>
              <div className="text-base font-extrabold text-rose-600">{absentCount}</div>
            </div>
            <div className="h-7 w-[1px] bg-stone-200" />
            <div>
              <div className="text-[10px] uppercase font-bold text-stone-500">Turnout</div>
              <div className="text-base font-extrabold text-stone-900">{turnoutPct}%</div>
            </div>
          </div>
        </div>

        {/* Controls Bar: Search, Filter Tabs, Bulk Buttons */}
        <div className="flex flex-col sm:flex-row justify-between items-stretch sm:items-center gap-3">
          {/* Search Input */}
          <div className="relative flex-1 max-w-md">
            <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 h-4 w-4 text-stone-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter by student name or roll number..."
              className="w-full pl-10 pr-8 py-2.5 rounded-2xl bg-stone-50/90 border border-stone-200/90 text-xs font-semibold text-stone-900 placeholder-stone-400 focus:outline-none focus:border-stone-900 focus:bg-white focus:ring-2 focus:ring-stone-900/10 transition-all duration-200"
            />
            {searchQuery.length > 0 && (
              <button
                type="button"
                onClick={() => setSearchQuery('')}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-stone-400 hover:text-stone-700 h-5 w-5 rounded-full flex items-center justify-center font-bold text-xs"
              >
                ✕
              </button>
            )}
          </div>

          {/* Quick Filter Tabs */}
          <div className="flex rounded-2xl bg-stone-100 p-1 border border-stone-200/80">
            <button
              onClick={() => setFilterTab('all')}
              className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition ${filterTab === 'all' ? 'bg-white text-stone-900 shadow-sm' : 'text-stone-500 hover:text-stone-800'
                }`}
            >
              All ({totalStudentsCount})
            </button>
            <button
              onClick={() => setFilterTab('present')}
              className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition ${filterTab === 'present' ? 'bg-white text-emerald-700 shadow-sm' : 'text-stone-500 hover:text-stone-800'
                }`}
            >
              Present ({presentCount})
            </button>
            <button
              onClick={() => setFilterTab('absent')}
              className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition ${filterTab === 'absent' ? 'bg-white text-rose-700 shadow-sm' : 'text-stone-500 hover:text-stone-800'
                }`}
            >
              Absent ({absentCount})
            </button>
          </div>

          {/* Bulk Action Buttons */}
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setIsFaceDrawerOpen(prev => !prev)}
              className={`px-3.5 py-2 rounded-2xl font-extrabold text-xs transition flex items-center space-x-1.5 shadow-sm active:scale-95 cursor-pointer border ${isFaceDrawerOpen
                ? 'bg-stone-900 text-white border-stone-900'
                : 'bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border-indigo-200'
                }`}
              title="Mark attendance via Live Face Camera or Group Classroom Photo"
            >
              <Camera className="h-4 w-4" />
              <span>{isFaceDrawerOpen ? 'Hide Face Scan' : 'Face Scan / Photo'}</span>
            </button>
            <button
              type="button"
              onClick={handleStartQrBroadcast}
              disabled={isQrStarting}
              className="px-4 py-2 rounded-2xl bg-gradient-to-r from-amber-500 to-amber-600 hover:from-amber-600 hover:to-amber-700 text-stone-950 font-extrabold text-xs transition flex items-center space-x-1.5 shadow-sm active:scale-95"
              title="Broadcast a live 10-second rotating QR code for classroom scanning"
            >
              <QrCode className="h-4 w-4 text-stone-950" />
              <span>{isQrStarting ? 'Initiating...' : '⚡ Dynamic 10s QR Mode'}</span>
            </button>
            <button
              type="button"
              onClick={() => markAll(true)}
              className="px-3.5 py-2 rounded-2xl bg-emerald-50 hover:bg-emerald-100 border border-emerald-200 text-emerald-800 text-xs font-bold transition flex items-center space-x-1 shadow-sm"
            >
              <Check className="h-3.5 w-3.5" />
              <span>Mark All Present</span>
            </button>
            <button
              type="button"
              onClick={() => markAll(false)}
              className="px-3.5 py-2 rounded-2xl bg-rose-50 hover:bg-rose-100 border border-rose-200 text-rose-700 text-xs font-bold transition flex items-center space-x-1 shadow-sm"
            >
              <XCircle className="h-3.5 w-3.5" />
              <span>Mark All Absent</span>
            </button>
          </div>
        </div>

        {/* 📸 Expandable Live Face Camera & Classroom Photo Upload Drawer */}
        <AnimatePresence>
          {isFaceDrawerOpen && (
            <motion.div
              initial={{ opacity: 0, y: -8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              className="rounded-3xl bg-stone-950 text-white border border-stone-800 p-4 sm:p-5 space-y-4 shadow-xl"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-3">
                <div className="flex items-center space-x-2">
                  <ScanFace className="h-5 w-5 text-emerald-400" />
                  <div>
                    <h3 className="text-sm font-extrabold">Classroom Face Recognition &amp; Photo Scanner</h3>
                    <p className="text-[11px] text-stone-400">
                      Verify a single walk-up student via live webcam or upload a full classroom group photo.
                    </p>
                  </div>
                </div>
                <div className="flex items-center space-x-2">
                  <button
                    type="button"
                    onClick={() => setFaceFacingMode(prev => prev === 'environment' ? 'user' : 'environment')}
                    className="px-2.5 py-1.5 rounded-xl bg-white/10 hover:bg-white/20 text-xs font-bold flex items-center space-x-1 transition cursor-pointer"
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    <span>Flip ({faceFacingMode === 'environment' ? 'Back' : 'Front'})</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setIsFaceDrawerOpen(false)}
                    className="px-2.5 py-1.5 rounded-xl bg-white/10 hover:bg-white/20 text-xs font-bold cursor-pointer"
                  >
                    Close
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-center">
                <div className="md:col-span-7 relative aspect-video max-h-[260px] w-full rounded-2xl overflow-hidden bg-black border border-white/15 flex items-center justify-center">
                  <video
                    ref={faceVideoRef}
                    autoPlay
                    playsInline
                    muted
                    className={`w-full h-full object-cover ${faceFacingMode === 'user' ? 'scale-x-[-1]' : ''}`}
                  />
                  {faceLightScore && !faceCameraError && (
                    <div className={`absolute bottom-2.5 left-2.5 px-2.5 py-1 rounded-full text-[10px] font-bold backdrop-blur-md border flex items-center space-x-1.5 ${faceLightScore.ok
                      ? 'bg-emerald-950/75 border-emerald-400/40 text-emerald-200'
                      : 'bg-amber-950/80 border-amber-400/50 text-amber-200'
                      }`}>
                      <Sun className="h-3 w-3" />
                      <span>{faceLightScore.label}</span>
                    </div>
                  )}
                  {faceCameraError && (
                    <div className="absolute inset-0 bg-stone-900/95 p-4 flex flex-col items-center justify-center text-center space-y-2">
                      <Camera className="h-7 w-7 text-rose-400" />
                      <p className="text-xs text-stone-200 max-w-sm">{faceCameraError}</p>
                    </div>
                  )}
                </div>

                <div className="md:col-span-5 space-y-3">
                  <button
                    type="button"
                    disabled={!faceCameraActive || faceScanning}
                    onClick={handleCaptureSingleFaceVerify}
                    className="w-full py-3 px-4 rounded-2xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-45 text-stone-950 font-black text-xs flex items-center justify-center space-x-2 transition cursor-pointer shadow-md"
                  >
                    {faceScanning ? <RefreshCw className="h-4 w-4 animate-spin" /> : <ScanFace className="h-4 w-4" />}
                    <span>{faceScanning ? 'Matching Biometrics...' : 'Scan Live Walk-Up Student'}</span>
                  </button>

                  <label className={`w-full py-3 px-4 rounded-2xl bg-white/10 hover:bg-white/15 border border-white/15 text-white font-bold text-xs flex items-center justify-center space-x-2 transition cursor-pointer ${faceScanning ? 'opacity-50 pointer-events-none' : ''}`}>
                    <Upload className="h-4 w-4 text-amber-300" />
                    <span>Upload Class / Group Photo (Gallery)</span>
                    <input type="file" accept="image/*" onChange={handleUploadClassPhotoScan} className="sr-only" />
                  </label>

                  {faceStatusMsg && (
                    <div className={`p-3 rounded-2xl text-xs font-semibold border ${faceStatusMsg.ok
                      ? 'bg-emerald-500/15 border-emerald-400/40 text-emerald-200'
                      : 'bg-rose-500/15 border-rose-400/40 text-rose-200'
                      }`}>
                      {faceStatusMsg.text}
                    </div>
                  )}
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Student Roster Grid */}
        {loadingStudents ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5 animate-pulse">
            {[1, 2, 3, 4, 5, 6].map(i => (
              <div key={i} className="h-20 bg-stone-100 rounded-2xl border border-stone-200/60 p-4 flex items-center justify-between">
                <div className="space-y-2">
                  <div className="h-3.5 w-28 bg-stone-200 rounded" />
                  <div className="h-2.5 w-20 bg-stone-200/70 rounded" />
                </div>
                <div className="h-7 w-16 bg-stone-200 rounded-xl" />
              </div>
            ))}
          </div>
        ) : rosterError ? (
          <div className="py-10 px-6 text-center rounded-3xl bg-rose-50/80 border border-rose-200/80 space-y-3 max-w-md mx-auto">
            <AlertCircle className="h-8 w-8 text-rose-500 mx-auto" />
            <p className="text-xs font-bold text-rose-900">{rosterError}</p>
            <button
              type="button"
              onClick={fetchStudents}
              disabled={loadingStudents}
              className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-bold text-xs shadow-sm transition flex items-center space-x-1.5 mx-auto cursor-pointer"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loadingStudents ? 'animate-spin' : ''}`} />
              <span>Retry Roster Sync</span>
            </button>
          </div>
        ) : displayStudents.length === 0 ? (
          <div className="py-12 text-center text-stone-500 bg-stone-50 rounded-3xl border border-stone-200">
            <Users className="h-8 w-8 mx-auto text-stone-400 mb-2" />
            <p className="text-sm font-semibold text-stone-700">No students found matching current criteria.</p>
            <p className="text-xs text-stone-400 mt-1">Try switching department, semester, or section parameters above.</p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3.5">
            {displayStudents.map((st) => {
              const isPresent = !!attendanceState[st.id];
              return (
                <motion.div
                  key={st.id}
                  layout
                  onClick={() => toggleAttendance(st.id)}
                  className={`cursor-pointer select-none rounded-2xl p-4 border transition-all flex items-center justify-between ${isPresent
                    ? 'bg-emerald-50/70 border-emerald-200/80 hover:border-emerald-300 shadow-sm'
                    : 'bg-white border-stone-200/80 hover:border-stone-300 shadow-sm opacity-90'
                    }`}
                >
                  <div className="space-y-1">
                    <div className="flex items-center space-x-2">
                      <span className="text-xs font-bold text-stone-900">{st.name}</span>
                      {st.has_face && (
                        <span title="Face Biometrics Enrolled">
                          <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
                        </span>
                      )}
                    </div>
                    <div className="flex items-center space-x-2 text-[11px] text-stone-500">
                      <span className="font-mono text-stone-700 font-semibold">{st.roll_number}</span>
                      <span>• Sec {st.section || selectedSection}</span>
                    </div>
                  </div>

                    <div className="flex items-center space-x-2" onClick={(e) => e.stopPropagation()}>
                      {/* Exception Status Selector */}
                      <select
                        value={studentOverrides[st.id]?.tag || 'REGULAR'}
                        onChange={(e) => handleSetOverride(st.id, e.target.value)}
                        className={`text-[10px] font-bold px-2 py-1.5 rounded-xl border focus:outline-none transition cursor-pointer ${studentOverrides[st.id]?.tag === 'QR_VERIFIED'
                          ? 'bg-emerald-100 text-emerald-900 border-emerald-300'
                          : studentOverrides[st.id]?.tag === 'DUTY_LEAVE'
                            ? 'bg-purple-100 text-purple-900 border-purple-300'
                            : studentOverrides[st.id]?.tag === 'MEDICAL'
                              ? 'bg-blue-100 text-blue-900 border-blue-300'
                              : studentOverrides[st.id]?.tag === 'VERIFIED_MANUAL'
                                ? 'bg-amber-100 text-amber-900 border-amber-300'
                                : 'bg-stone-100/90 text-stone-600 border-stone-200/90 hover:bg-stone-200/60'
                          }`}
                    title="Mark manual attendance exception (Duty Leave / Medical / Manual / QR Verified)"
                      >
                        <option value="REGULAR">Regular</option>
                        <option value="QR_VERIFIED">QR Verified</option>
                        <option value="DUTY_LEAVE">Duty Leave (OD)</option>
                        <option value="MEDICAL">Medical Exemption</option>
                        <option value="VERIFIED_MANUAL">Manual Verified</option>
                      </select>

                  <button
                    type="button"
                    onClick={() => toggleAttendance(st.id)}
                    className={`px-3 py-1.5 rounded-xl text-xs font-bold transition flex items-center space-x-1.5 shadow-sm ${isPresent
                      ? 'bg-emerald-600 text-white'
                      : 'bg-rose-50 border border-rose-200 text-rose-700'
                      }`}
                  >
                    {isPresent ? (
                      <>
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        <span>{studentOverrides[st.id] ? studentOverrides[st.id].tag.replace('_', ' ') : 'Present'}</span>
                      </>
                    ) : (
                      <>
                        <XCircle className="h-3.5 w-3.5" />
                        <span>Absent</span>
                      </>
                    )}
                  </button>
                </div>
                  </motion.div>
        );
              })}
      </div>
          )}

      {/* Submission Action Bar */}
      <div className="border-t border-stone-100 pt-6 flex flex-col sm:flex-row justify-between items-center gap-4">
        <div className="text-xs text-stone-600">
          Ready to transmit: <span className="text-emerald-700 font-bold">{presentCount} Present</span>, <span className="text-rose-700 font-bold">{absentCount} Absent</span> to HOD Records.
        </div>

        <button
          onClick={() => setIsReviewOpen(true)}
          disabled={students.length === 0}
          className="w-full sm:w-auto px-8 py-3.5 rounded-2xl bg-stone-900 hover:bg-stone-800 text-white font-bold text-sm shadow-sm transition flex items-center justify-center space-x-2 disabled:opacity-40 disabled:cursor-not-allowed"
        >
          <Send className="h-4 w-4" />
          <span>Review & Submit to HOD</span>
        </button>
      </div>
    </div>
  </div>

      {/* Modals & Portals (Attached directly to document.body for instant zero-scroll centering) */ }
{
  mounted && typeof document !== 'undefined' && createPortal(
    <>
      {/* Review & Confirmation Modal */}
      <AnimatePresence>
        {isReviewOpen && (
          <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4 bg-stone-900/40 backdrop-blur-md">
            <motion.div


              exit={{ opacity: 0, scale: 0.95 }}
              className="w-full max-w-lg rounded-3xl bg-white border border-stone-200 p-6 sm:p-8 shadow-2xl space-y-6"
            >
              <div className="flex items-center space-x-3 border-b border-stone-100 pb-4">
                <div className="h-10 w-10 rounded-2xl bg-stone-100 border border-stone-200 flex items-center justify-center text-stone-800">
                  <UserCheck className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="text-lg font-bold text-stone-900">Confirm Classroom Attendance Submission</h3>
                  <p className="text-xs text-stone-500">This will commit the attendance log directly to institutional records.</p>
                </div>
              </div>

              <div className="rounded-2xl bg-stone-50 p-4 border border-stone-200 space-y-3 text-xs">
                <div className="flex justify-between py-1 border-b border-stone-200/60">
                  <span className="text-stone-500">Conducted By:</span>
                  <span className="font-bold text-stone-900">{conductedByName || 'Faculty Coordinator'}</span>
                </div>
                <div className="flex justify-between py-1 border-b border-stone-200/60">
                  <span className="text-stone-500">Session Nature:</span>
                  <span className="font-bold uppercase text-purple-700">{sessionCategory.replace('_', ' ')}</span>
                </div>
                <div className="flex justify-between py-1 border-b border-stone-200/60">
                  <span className="text-stone-500">Subject / Topic:</span>
                  <span className="font-bold text-stone-900">
                    {sessionCategory === 'guest'
                      ? (customSubjectName || 'Special Guest Lecture')
                      : (currentSubjectObj?.name || 'Core Lecture')}
                  </span>
                </div>
                <div className="flex justify-between py-1 border-b border-stone-200/60">
                  <span className="text-stone-500">Class & Section:</span>
                  <span className="font-bold text-stone-900">{selectedBranch} • Sem {selectedSemester} • Sec {selectedSection}</span>
                </div>
                {sessionNotes && (
                  <div className="flex justify-between py-1 border-b border-stone-200/60">
                    <span className="text-stone-500">Notes:</span>
                    <span className="text-stone-700 italic">{sessionNotes}</span>
                  </div>
                )}
                <div className="flex justify-between py-1 text-sm pt-2">
                  <span className="font-semibold text-stone-700">Turnout Summary:</span>
                  <span className="font-extrabold text-emerald-700">
                    {presentCount} Present / {absentCount} Absent ({turnoutPct}%)
                  </span>
                </div>
              </div>

              <div className="flex items-center space-x-3 pt-2">
                <button
                  type="button"
                  onClick={() => setIsReviewOpen(false)}
                  className="flex-1 py-3 rounded-2xl bg-stone-100 hover:bg-stone-200 text-stone-700 text-xs font-bold transition"
                >
                  Cancel & Edit
                </button>
                <button
                  type="button"
                  onClick={handleFinalSubmit}
                  disabled={submitting}
                  className="flex-1 py-3 rounded-2xl bg-stone-900 hover:bg-stone-800 text-white text-xs font-bold shadow-sm transition flex items-center justify-center space-x-2"
                >
                  {submitting ? (
                    <>
                      <RefreshCw className="h-4 w-4 animate-spin" />
                      <span>Transmitting...</span>
                    </>
                  ) : (
                    <>
                      <Check className="h-4 w-4" />
                      <span>Confirm & Commit</span>
                    </>
                  )}
                </button>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Submission Success Screen Modal */}
      <AnimatePresence>
        {submissionSuccess && (
          <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4 bg-stone-900/40 backdrop-blur-md">
            <motion.div


              exit={{ opacity: 0, scale: 0.95 }}
              className="w-full max-w-md rounded-3xl bg-white border border-stone-200 p-6 sm:p-8 shadow-2xl text-center space-y-5"
            >
              <div className="h-16 w-16 mx-auto rounded-full bg-emerald-50 border border-emerald-200 flex items-center justify-center text-emerald-600 shadow-sm">
                <CheckCircle2 className="h-9 w-9" />
              </div>

              <div>
                <h3 className="text-xl font-bold text-stone-900">Attendance Successfully Committed!</h3>
                <p className="text-xs text-stone-500 mt-1">
                  Session ID <span className="font-mono text-stone-800 font-bold">#{submissionSuccess.session_id}</span> has been logged to institutional records.
                </p>
              </div>

              <div className="rounded-2xl bg-stone-50 p-4 border border-stone-200 text-xs text-left space-y-2">
                <div className="flex justify-between">
                  <span className="text-stone-500">Conducted By:</span>
                  <span className="font-bold text-stone-900">{submissionSuccess.conducted_by}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-stone-500">Nature:</span>
                  <span className="font-bold text-purple-700 uppercase">{submissionSuccess.session_type}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-stone-500">Turnout:</span>
                  <span className="font-bold text-emerald-700">{submissionSuccess.present_count} Present, {submissionSuccess.absent_count} Absent</span>
                </div>
              </div>

              <div className="flex flex-col sm:flex-row gap-2.5 pt-2">
                <button
                  type="button"
                  onClick={() => setSubmissionSuccess(null)}
                  className="flex-1 py-2.5 rounded-2xl bg-stone-100 hover:bg-stone-200 text-stone-700 text-xs font-bold transition"
                >
                  New Class Session
                </button>
                <Link
                  href={getHodPortalUrl('/classes')}
                  target="_blank"
                  className="flex-1 py-2.5 rounded-2xl bg-stone-900 hover:bg-stone-800 text-white text-xs font-bold transition flex items-center justify-center space-x-1.5 shadow-sm"
                >
                  <span>Inspect in HOD Portal</span>
                  <ChevronRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Kiosk Configuration Modal */}
      <AnimatePresence>
        {isKioskModalOpen && (
          <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4 bg-stone-900/40 backdrop-blur-md">
            <motion.div


              exit={{ opacity: 0, scale: 0.95 }}
              className="w-full max-w-md rounded-3xl bg-white border border-stone-200 p-6 sm:p-7 shadow-2xl space-y-5"
            >
              <div className="flex items-center justify-between border-b border-stone-100 pb-4">
                <div className="flex items-center space-x-3">
                  <div className="h-10 w-10 rounded-2xl bg-stone-100 border border-stone-200 flex items-center justify-center text-stone-700">
                    <Lock className="h-5 w-5" />
                  </div>
                  <div>
                    <h3 className="text-base font-bold text-stone-900">Kiosk Exit Security PIN</h3>
                    <p className="text-xs text-stone-500">Teacher Protection Lock</p>
                  </div>
                </div>
                <button
                  onClick={() => setIsKioskModalOpen(false)}
                  className="p-1.5 rounded-xl bg-stone-100 text-stone-500 hover:text-stone-800"
                >
                  ✕
                </button>
              </div>

              <div className="flex items-center justify-between p-3 rounded-2xl bg-stone-50 border border-stone-200">
                <span className="text-xs font-medium text-stone-500">Current Security Status:</span>
                <span className={`text-xs font-bold px-2.5 py-1 rounded-full ${kioskExitPin
                  ? 'bg-emerald-50 border border-emerald-200 text-emerald-800'
                  : 'bg-amber-50 border border-amber-200 text-amber-800'
                  }`}>
                  {kioskExitPin ? '● PIN Protected' : '○ No PIN (Default Open)'}
                </span>
              </div>

              <p className="text-xs text-stone-500 leading-relaxed">
                {kioskExitPin
                  ? "Kiosk exit is secured with your PIN. To change your PIN, enter your current (purani) PIN first."
                  : "Default is set to No PIN. Set a 4-digit PIN so students cannot exit or leave the attendance kiosk."}
              </p>

              {kioskPinSuccess && (
                <div className="p-3 rounded-2xl bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 font-semibold">
                  {kioskPinSuccess}
                </div>
              )}
              {kioskPinError && (
                <div className="p-3 rounded-2xl bg-rose-50 border border-rose-200 text-xs text-rose-700 font-semibold">
                  ⚠ {kioskPinError}
                </div>
              )}

              <div className="space-y-3">
                {kioskExitPin && (
                  <div>
                    <label className="block text-xs font-semibold text-stone-700 mb-1">
                      Current PIN (Purani PIN)
                    </label>
                    <input
                      type="password"
                      value={currentPinInput}
                      onChange={(e) => setCurrentPinInput(e.target.value)}
                      placeholder="Enter existing PIN"
                      maxLength={8}
                      className="w-full px-3.5 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-sm focus:outline-none focus:border-stone-400 focus:bg-white"
                    />
                  </div>
                )}

                <div>
                  <label className="block text-xs font-semibold text-stone-700 mb-1">
                    {kioskExitPin ? 'New Kiosk PIN (4 digits)' : 'Set New Kiosk PIN (4 digits)'}
                  </label>
                  <input
                    type="password"
                    value={newPinInput}
                    onChange={(e) => setNewPinInput(e.target.value)}
                    placeholder="e.g. 2468"
                    maxLength={8}
                    className="w-full px-3.5 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-sm focus:outline-none focus:border-stone-400 focus:bg-white"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-stone-700 mb-1">
                    Confirm New PIN
                  </label>
                  <input
                    type="password"
                    value={confirmPinInput}
                    onChange={(e) => setConfirmPinInput(e.target.value)}
                    placeholder="Re-enter PIN"
                    maxLength={8}
                    className="w-full px-3.5 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-sm focus:outline-none focus:border-stone-400 focus:bg-white"
                  />
                </div>
              </div>

              <div className="flex items-center space-x-2 pt-2">
                <button
                  type="button"
                  onClick={handleSaveKioskPin}
                  className="flex-1 py-3 rounded-2xl bg-stone-900 hover:bg-stone-800 text-white font-bold text-xs shadow-sm transition"
                >
                  {kioskExitPin ? 'Update Kiosk PIN' : 'Save Kiosk PIN'}
                </button>
                {kioskExitPin && (
                  <button
                    type="button"
                    onClick={handleRemoveKioskPin}
                    className="px-4 py-3 rounded-2xl bg-rose-50 border border-rose-200 text-rose-700 hover:bg-rose-100 font-bold text-xs transition"
                  >
                    Remove PIN
                  </button>
                )}
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Kiosk Exit Challenge Modal */}
      <AnimatePresence>
        {isExitChallengeOpen && (
          <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4 bg-stone-900/40 backdrop-blur-md">
            <motion.div


              exit={{ opacity: 0, scale: 0.95 }}
              className="w-full max-w-sm rounded-3xl bg-white border border-stone-200 p-6 sm:p-7 shadow-2xl space-y-5 text-center"
            >
              <div className="mx-auto h-12 w-12 rounded-2xl bg-amber-50 border border-amber-200 flex items-center justify-center text-amber-700">
                <Lock className="h-6 w-6" />
              </div>

              <div>
                <h3 className="text-base font-bold text-stone-900">Faculty Exit Verification</h3>
                <p className="text-xs text-stone-500 mt-1">
                  This console is locked in Kiosk Mode. Enter your Teacher PIN to exit.
                </p>
              </div>

              {kioskPinError && (
                <div className="p-2.5 rounded-2xl bg-rose-50 border border-rose-200 text-xs text-rose-700 font-semibold">
                  ⚠ {kioskPinError}
                </div>
              )}

              <div>
                <input
                  type="password"
                  autoFocus
                  value={challengePinInput}
                  onChange={(e) => {
                    setChallengePinInput(e.target.value);
                    setKioskPinError(null);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') handleVerifyExitChallenge();
                  }}
                  placeholder="••••"
                  maxLength={8}
                  className="w-full text-center px-4 py-3 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-xl tracking-widest font-bold focus:outline-none focus:border-stone-400 focus:bg-white"
                />
              </div>

              <div className="flex space-x-2 pt-2">
                <button
                  type="button"
                  onClick={handleVerifyExitChallenge}
                  className="flex-1 py-2.5 rounded-2xl bg-stone-900 hover:bg-stone-800 text-white font-bold text-xs shadow-sm transition"
                >
                  Verify & Exit
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setIsExitChallengeOpen(false);
                    setChallengePinInput('');
                    setKioskPinError(null);
                  }}
                  className="px-4 py-2.5 rounded-2xl bg-stone-100 hover:bg-stone-200 text-stone-700 font-semibold text-xs transition"
                >
                  Cancel
                </button>
              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* ⚡ Dynamic 10-Second QR Attendance Broadcast Modal */}
      <AnimatePresence>
        {isQrModalOpen && (
          <div className="fixed inset-0 z-[9999] flex items-center justify-center p-2 sm:p-4 bg-stone-950/85 backdrop-blur-xl overflow-y-auto">
            <motion.div
              initial={{ opacity: 0, scale: 0.95, y: 10 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.95, y: 10 }}
              transition={{ type: "spring", stiffness: 350, damping: 28 }}
              className={`w-full ${isQrFullscreen ? 'max-w-4xl' : 'max-w-xl'} bg-stone-900 text-white rounded-[28px] sm:rounded-[32px] border border-white/10 shadow-[0_25px_70px_rgba(0,0,0,0.6)] overflow-hidden flex flex-col my-auto max-h-[96vh] transition-all`}
            >
              {/* Header Bar: Direct & Compact */}
              <div className="px-4 sm:px-6 py-3 border-b border-white/10 flex items-center justify-between bg-stone-900/80 shrink-0">
                <div className="flex items-center space-x-2.5">
                  <div className="h-8 w-8 rounded-xl bg-gradient-to-tr from-amber-500 to-amber-300 text-stone-950 flex items-center justify-center font-bold shadow-sm">
                    <QrCode className="h-4 w-4" />
                  </div>
                  <div>
                    <div className="flex items-center space-x-2">
                      <span className="text-sm font-extrabold tracking-tight text-white">Live Attendance QR</span>
                      <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-ping mr-1" />
                        Live
                      </span>
                    </div>
                  </div>
                </div>

                <div className="flex items-center space-x-1.5">
                  <button
                    type="button"
                    onClick={() => captureTeacherGeofence(!qrGeoEnabled)}
                    disabled={qrGeoBusy}
                    className={`px-2.5 py-1.5 rounded-xl border text-[11px] font-bold flex items-center space-x-1 transition cursor-pointer ${qrGeoEnabled
                      ? 'bg-emerald-500/20 border-emerald-400/50 text-emerald-200'
                      : 'bg-white/5 hover:bg-white/10 border-white/10 text-stone-300'
                      }`}
                    title="Lock QR attendance to classroom GPS coordinates"
                  >
                    <MapPin className="h-3.5 w-3.5" />
                    <span>{qrGeoBusy ? 'Locating...' : qrGeoEnabled ? `GPS ${qrGeoRadiusM}m` : 'GPS Lock'}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setIsQrFullscreen(prev => !prev)}
                    className="h-8 w-8 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 flex items-center justify-center text-stone-300 hover:text-white transition cursor-pointer"
                    title={isQrFullscreen ? 'Exit Projector Size' : 'Fullscreen Projector QR'}
                  >
                    {isQrFullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
                  </button>
                  <button
                    type="button"
                    onClick={() => { setIsQrFullscreen(false); setIsQrModalOpen(false); }}
                    className="h-8 w-8 rounded-xl bg-white/5 hover:bg-white/10 border border-white/10 flex items-center justify-center text-stone-400 hover:text-white transition cursor-pointer text-xs font-bold"
                    title="Close & Return to Roster"
                  >
                    ✕
                  </button>
                </div>
              </div>

              {/* Modal Body: Adaptive Stack / Landscape 2-Col Split */}
              <div className="p-4 sm:p-5 overflow-y-auto grid grid-cols-1 md:grid-cols-12 gap-3.5 items-start">

                {/* 1. DIRECT QR CODE */}
                <div className={`${isQrFullscreen ? 'md:col-span-7' : 'md:col-span-12'} flex flex-col items-center justify-center bg-stone-950/70 rounded-2xl border border-white/10 p-4 space-y-2.5`}>
                  <div className="p-2.5 bg-white rounded-2xl shadow-xl">
                    {qrToken ? (
                      <QRCodeSVG
                        value={qrToken.startsWith('http') ? qrToken : getPortalUrl(3002, `/scan?token=${encodeURIComponent(qrToken)}`)}
                        size={isQrFullscreen ? 260 : 190}
                        level="M"
                        includeMargin={false}
                      />
                    ) : (
                      <div className="w-[190px] h-[190px] flex items-center justify-center text-stone-400 text-xs">
                        <RefreshCw className="h-5 w-5 animate-spin mr-2" /> Initializing QR...
                      </div>
                    )}
                  </div>

                  {/* 10-Second Auto-Rotation Bar */}
                  <div className="w-full max-w-xs space-y-1 text-center">
                    <div className="flex items-center justify-between text-[11px] font-bold">
                      <span className="text-stone-400 flex items-center space-x-1">
                        <Clock className="h-3 w-3 text-amber-400" />
                        <span>Rotating Code</span>
                      </span>
                      <span className="font-mono text-amber-400 font-extrabold">
                        Rotating in {qrTimeLeft}s
                      </span>
                    </div>
                    <div className="w-full h-1.5 rounded-full bg-stone-800 overflow-hidden">
                      <motion.div
                        className="h-full bg-gradient-to-r from-amber-400 to-emerald-400"
                        initial={false}
                        animate={{ width: `${(qrTimeLeft / 10) * 100}%` }}
                        transition={{ duration: 0.9, ease: 'linear' }}
                      />
                    </div>
                  </div>
                </div>

                {/* 2. CLASS & LECTURE OPTIONS DIRECTLY BELOW / BESIDE QR */}
                <div className={`${isQrFullscreen ? 'md:col-span-5 space-y-3' : 'md:col-span-12 space-y-3'}`}>
                  <div className="bg-stone-950/50 rounded-2xl border border-white/10 p-3.5 space-y-2.5">
                    <div className="flex items-center justify-between text-xs font-bold text-stone-300 border-b border-white/10 pb-1.5">
                      <span className="flex items-center space-x-1.5">
                        <SlidersHorizontal className="h-3.5 w-3.5 text-amber-400" />
                        <span>Class & Lecture Options</span>
                      </span>
                      <span className="text-[10px] text-stone-400 font-normal">
                        Updates instantly
                      </span>
                    </div>

                    {/* Branch & Subject Dropdowns */}
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      <div>
                        <label className="block text-[10px] font-bold uppercase tracking-wider text-stone-400 mb-1">
                          Department / Branch
                        </label>
                        <select
                          value={selectedBranch}
                          onChange={(e) => switchQrClass(e.target.value, selectedSemester, selectedSection, selectedSubjectId)}
                          className="w-full h-8 px-2.5 rounded-xl bg-stone-900 border border-white/15 text-white text-xs font-semibold focus:outline-none focus:border-amber-400"
                        >
                          {branches.map(b => (
                            <option key={b} value={b}>{b}</option>
                          ))}
                        </select>
                      </div>

                      <div>
                        <label className="block text-[10px] font-bold uppercase tracking-wider text-stone-400 mb-1">
                          Subject / Topic
                        </label>
                        <select
                          value={selectedSubjectId || ''}
                          onChange={(e) => switchQrClass(selectedBranch, selectedSemester, selectedSection, e.target.value ? Number(e.target.value) : null)}
                          className="w-full h-8 px-2.5 rounded-xl bg-stone-900 border border-white/15 text-white text-xs font-semibold focus:outline-none focus:border-amber-400"
                        >
                          {filteredSubjects.length > 0 ? (
                            filteredSubjects.map(s => (
                              <option key={s.id} value={s.id}>{s.code} - {s.name}</option>
                            ))
                          ) : (
                            <option value="">Core Department Lecture</option>
                          )}
                        </select>
                      </div>
                    </div>

                    {/* Semester Pills */}
                    <div>
                      <label className="block text-[10px] font-bold uppercase tracking-wider text-stone-400 mb-1">
                        Semester
                      </label>
                      <div className="flex flex-wrap gap-1">
                        {availableSemesters.map(sem => (
                          <button
                            key={sem}
                            type="button"
                            onClick={() => switchQrClass(selectedBranch, sem, selectedSection, selectedSubjectId)}
                            className={`px-2 py-0.5 rounded-lg text-xs font-bold transition cursor-pointer ${selectedSemester === sem
                              ? 'bg-amber-400 text-stone-950 shadow-sm'
                              : 'bg-stone-900 text-stone-300 hover:bg-stone-800 border border-white/10'
                              }`}
                          >
                            Sem {sem}
                          </button>
                        ))}
                      </div>
                    </div>

                    {/* Section Pills */}
                    <div>
                      <label className="block text-[10px] font-bold uppercase tracking-wider text-stone-400 mb-1">
                        Section
                      </label>
                      <div className="flex flex-wrap gap-1">
                        {availableSections.map(sec => (
                          <button
                            key={sec}
                            type="button"
                            onClick={() => switchQrClass(selectedBranch, selectedSemester, sec, selectedSubjectId)}
                            className={`px-2.5 py-0.5 rounded-lg text-xs font-bold transition cursor-pointer ${selectedSection === sec
                              ? 'bg-emerald-400 text-stone-950 shadow-sm'
                              : 'bg-stone-900 text-stone-300 hover:bg-stone-800 border border-white/10'
                              }`}
                          >
                            Sec {sec}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>

                  {/* 3. PRESENT COUNT & LIVE CHECK-INS DIRECTLY BELOW OPTIONS */}
                  <div className="bg-stone-950/70 rounded-2xl border border-white/10 p-3.5 space-y-2.5">
                    <div className="flex items-center justify-between border-b border-white/10 pb-2">
                      <div>
                        <div className="text-[10px] font-bold uppercase tracking-wider text-stone-400">
                          Attendance Present
                        </div>
                        <div className="text-xl sm:text-2xl font-black text-white tracking-tight mt-0.5">
                          {qrCheckedInCount} <span className="text-xs font-semibold text-stone-400">/ {qrTotalExpected} Present</span>
                        </div>
                      </div>
                      <div className="text-right">
                        <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-mono font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                          {qrTotalExpected > 0 ? Math.round((qrCheckedInCount / qrTotalExpected) * 100) : 0}% Turnout
                        </span>
                      </div>
                    </div>

                    {/* Live Student Check-in List */}
                    <div className="max-h-40 overflow-y-auto space-y-1.5 pr-1">
                      {qrRecentCheckins && qrRecentCheckins.length > 0 ? (
                        qrRecentCheckins.map((item, idx) => (
                          <div
                            key={`${item.id}-${idx}`}
                            className="flex items-center justify-between p-2 rounded-xl bg-white/5 border border-white/10 text-xs"
                          >
                            <div className="flex items-center space-x-2">
                              <div className="h-5 w-5 rounded-md bg-emerald-500/20 text-emerald-400 flex items-center justify-center font-bold text-[10px]">
                                ✓
                              </div>
                              <div>
                                <div className="font-bold text-white text-xs">{item.name}</div>
                                <div className="font-mono text-stone-400 text-[10px]">{item.roll_number}</div>
                              </div>
                            </div>
                            <span className="font-mono text-stone-400 text-[10px]">{item.time}</span>
                          </div>
                        ))
                      ) : (
                        <div className="py-4 text-center text-stone-400 text-xs flex flex-col items-center justify-center space-y-1">
                          <Users className="h-5 w-5 text-stone-600 mb-1" />
                          <p className="font-semibold text-stone-300">Waiting for student scans...</p>
                          <p className="text-[10px] text-stone-500">Students scan this QR code on their mobile portal.</p>
                        </div>
                      )}
                    </div>

                    {/* Done / Return Button */}
                    <button
                      type="button"
                      onClick={() => { setIsQrFullscreen(false); setIsQrModalOpen(false); }}
                      className="w-full py-2.5 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-500 hover:from-emerald-600 hover:to-teal-600 text-stone-950 font-black text-xs shadow-md flex items-center justify-center space-x-2 transition cursor-pointer active:scale-95"
                    >
                      <CheckCircle2 className="h-4 w-4" />
                      <span>Done • Return to Full Roster</span>
                    </button>
                  </div>
                </div>

              </div>
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Today's Conducted Sessions (Same-Day Grace Corrections Desk) */}
      <AnimatePresence>
        {isTodaySessionsModalOpen && (
          <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4 bg-stone-900/50 backdrop-blur-md">
            <motion.div
              initial={{ opacity: 0, scale: 0.95 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.95 }}
              className="w-full max-w-4xl max-h-[90vh] rounded-3xl bg-white border border-stone-200 shadow-2xl flex flex-col overflow-hidden backdrop-blur-2xl"
            >
              {/* Modal Header */}
              <div className="p-6 border-b border-stone-100 flex justify-between items-start bg-gradient-to-r from-amber-50/50 via-white to-stone-50/50">
                <div className="space-y-1">
                  <div className="flex items-center space-x-2">
                    <span className="px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-900 text-[10px] font-extrabold uppercase tracking-wider flex items-center space-x-1">
                      <Clock className="h-3 w-3 text-amber-700" />
                      <span>Same-Day Grace Window</span>
                    </span>
                    <span className="px-2.5 py-0.5 rounded-full bg-stone-100 text-stone-600 text-[10px] font-bold">
                      Institutional Audit Trail Enabled
                    </span>
                  </div>
                  <h3 className="text-xl font-extrabold text-stone-900 tracking-tight">
                    Today&apos;s Conducted Sessions &amp; Attendance Corrections
                  </h3>
                  <p className="text-xs text-stone-500">
                    Faculty desk to adjust attendance and mark late arrivals for sessions held today. Past sessions are locked and require HOD condonation.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setIsTodaySessionsModalOpen(false)}
                  className="p-2 rounded-full bg-stone-100 hover:bg-stone-200 text-stone-500 hover:text-stone-900 transition"
                >
                  <XCircle className="h-4 w-4" />
                </button>
              </div>

              {/* Sessions Selector Tabs */}
              <div className="px-6 py-3 bg-stone-50 border-b border-stone-200 flex items-center gap-2 overflow-x-auto">
                {loadingTodaySessions ? (
                  <div className="text-xs text-stone-400 font-medium py-1">Loading today&apos;s classes...</div>
                ) : todaySessions.length === 0 ? (
                  <div className="text-xs text-stone-500 font-medium py-1">
                    No classroom sessions submitted today yet. Sessions submitted today will appear here for grace corrections.
                  </div>
                ) : (
                  todaySessions.map((s: any) => (
                    <button
                      key={s.session_id}
                      type="button"
                      onClick={() => setSelectedCorrectionSession(s)}
                      className={`px-3.5 py-2 rounded-2xl text-xs font-bold shrink-0 transition flex items-center space-x-2 border ${selectedCorrectionSession?.session_id === s.session_id
                        ? 'bg-stone-900 text-white border-stone-900 shadow-sm'
                        : 'bg-white hover:bg-stone-100 text-stone-700 border-stone-200'
                        }`}
                    >
                      <span>{s.time}</span>
                      <span className="opacity-60">•</span>
                      <span>{s.subject_name}</span>
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-mono ${selectedCorrectionSession?.session_id === s.session_id
                        ? 'bg-white/20 text-white'
                        : 'bg-emerald-50 text-emerald-800'
                        }`}>
                        {s.present_count}/{s.total_enrolled}
                      </span>
                    </button>
                  ))
                )}
              </div>

              {/* Session Drilldown / Roster Corrections */}
              {selectedCorrectionSession && (
                <div className="flex-1 flex flex-col min-h-0">
                  {/* Toolbar */}
                  <div className="p-4 border-b border-stone-100 bg-white flex flex-col sm:flex-row justify-between items-center gap-3">
                    <div className="flex items-center space-x-2 w-full sm:w-auto">
                      <div className="relative flex-1 sm:w-64">
                        <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-stone-400" />
                        <input
                          type="text"
                          value={correctionSearch}
                          onChange={(e) => setCorrectionSearch(e.target.value)}
                          placeholder="Search roll no or student..."
                          className="w-full pl-9 pr-3 py-1.5 rounded-xl bg-stone-50 border border-stone-200 text-xs text-stone-900 focus:outline-none focus:border-stone-900"
                        />
                      </div>
                      <div className="flex bg-stone-100 rounded-xl p-1 text-[11px] font-bold">
                        {(['absent', 'all', 'present'] as const).map(tab => (
                          <button
                            key={tab}
                            type="button"
                            onClick={() => setCorrectionFilter(tab)}
                            className={`px-2.5 py-1 rounded-lg capitalize transition ${correctionFilter === tab ? 'bg-white text-stone-900 shadow-xs' : 'text-stone-500 hover:text-stone-800'
                              }`}
                          >
                            {tab === 'absent' ? `Absent (${selectedCorrectionSession.absent_count})` : tab === 'present' ? `Present (${selectedCorrectionSession.present_count})` : `All (${selectedCorrectionSession.total_enrolled})`}
                          </button>
                        ))}
                      </div>
                    </div>

                    <div className="text-xs text-stone-500 font-medium">
                      <span>Conducted by: <strong>{selectedCorrectionSession.conducted_by}</strong></span>
                    </div>
                  </div>

                  {/* Student list */}
                  <div className="p-6 overflow-y-auto space-y-2 flex-1">
                    {selectedCorrectionSession.roster
                      .filter((st: any) => {
                        const matchesSearch = st.student_name.toLowerCase().includes(correctionSearch.toLowerCase()) ||
                          st.roll_number.toLowerCase().includes(correctionSearch.toLowerCase());
                        if (!matchesSearch) return false;
                        if (correctionFilter === 'absent') return !st.is_present;
                        if (correctionFilter === 'present') return st.is_present;
                        return true;
                      })
                      .map((st: any) => (
                        <div
                          key={st.student_id}
                          className="p-3.5 rounded-2xl bg-stone-50/70 border border-stone-200/80 flex items-center justify-between text-xs transition hover:bg-stone-50"
                        >
                          <div>
                            <div className="font-bold text-stone-900">{st.student_name}</div>
                            <div className="font-mono text-stone-500 text-[11px]">{st.roll_number}</div>
                            {st.remarks && (
                              <div className="text-[10px] text-stone-400 italic mt-0.5 max-w-md truncate">{st.remarks}</div>
                            )}
                          </div>

                          <div className="flex items-center space-x-2">
                            <span className={`px-2.5 py-1 rounded-full font-bold text-[11px] border ${st.is_present
                              ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                              : 'bg-rose-50 text-rose-700 border-rose-200'
                              }`}>
                              {st.status_tag || (st.is_present ? 'Present' : 'Absent')}
                            </span>

                            {!st.is_present ? (
                              <button
                                type="button"
                                onClick={() => {
                                  setCorrectionTarget({
                                    session_id: selectedCorrectionSession.session_id,
                                    student_id: st.student_id,
                                    student_name: st.student_name,
                                    roll_number: st.roll_number,
                                    current_status: st.status_tag || 'ABSENT',
                                    current_present: false
                                  });
                                  setCorrectionStatusTag('PRESENT');
                                  setCorrectionReason('Late entry permitted by subject teacher');
                                  setCorrectionError(null);
                                  setCorrectionSuccessMsg(null);
                                }}
                                className="px-3 py-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-[11px] transition inline-flex items-center space-x-1 shadow-2xs"
                              >
                                <CheckCircle2 className="h-3 w-3" />
                                <span>Mark Present (Late)</span>
                              </button>
                            ) : (
                              <button
                                type="button"
                                onClick={() => {
                                  setCorrectionTarget({
                                    session_id: selectedCorrectionSession.session_id,
                                    student_id: st.student_id,
                                    student_name: st.student_name,
                                    roll_number: st.roll_number,
                                    current_status: st.status_tag || 'PRESENT',
                                    current_present: true
                                  });
                                  setCorrectionStatusTag('ABSENT');
                                  setCorrectionReason('Mistakenly marked present - corrected by teacher');
                                  setCorrectionError(null);
                                  setCorrectionSuccessMsg(null);
                                }}
                                className="px-2.5 py-1 rounded-xl bg-stone-100 hover:bg-rose-50 text-stone-600 hover:text-rose-700 border border-stone-200 font-bold text-[10px] transition inline-flex items-center space-x-1"
                              >
                                <Edit3 className="h-3 w-3" />
                                <span>Adjust</span>
                              </button>
                            )}
                          </div>
                        </div>
                      ))}
                  </div>
                </div>
              )}
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Single Student Correction Prompt Modal */}
      <AnimatePresence>
        {correctionTarget && (
          <div className="fixed inset-0 z-[99999] flex items-center justify-center p-4 bg-stone-900/60 backdrop-blur-md">
            <motion.div
              initial={{ opacity: 0, scale: 0.95 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.95 }}
              className="w-full max-w-md max-h-[90vh] overflow-y-auto rounded-3xl bg-white border border-stone-200 shadow-2xl p-6 space-y-4"
            >
              <div className="flex justify-between items-start border-b border-stone-100 pb-3">
                <div>
                  <span className="px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-900 text-[10px] font-extrabold uppercase tracking-wider">
                    Same-Day Faculty Correction
                  </span>
                  <h3 className="text-base font-bold text-stone-900 mt-1">
                    {correctionStatusTag === 'PRESENT' ? 'Confirm Late Arrival Entry' : 'Adjust Attendance Status'}
                  </h3>
                  <p className="text-xs text-stone-500">
                    Student: <strong className="text-stone-800">{correctionTarget.student_name}</strong> ({correctionTarget.roll_number})
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setCorrectionTarget(null)}
                  className="p-1.5 rounded-full bg-stone-100 hover:bg-stone-200 text-stone-500"
                >
                  <XCircle className="h-4 w-4" />
                </button>
              </div>

              {correctionSuccessMsg ? (
                <div className="p-3 rounded-2xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-bold flex items-center space-x-2">
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                  <span>{correctionSuccessMsg}</span>
                </div>
              ) : (
                <div className="space-y-3 text-xs">
                  {correctionError && (
                    <div className="p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 font-medium flex items-center space-x-1.5">
                      <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                      <span>{correctionError}</span>
                    </div>
                  )}

          {/* Single Student Correction Prompt Modal */}
          <AnimatePresence>
            {correctionTarget && (
              <div className="fixed inset-0 z-[99999] flex items-center justify-center p-4 bg-stone-900/60 backdrop-blur-md">
                <motion.div
                  initial={{ opacity: 0, scale: 0.95 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.95 }}
                  className="w-full max-w-md max-h-[90vh] overflow-y-auto rounded-3xl bg-white border border-stone-200 shadow-2xl p-6 space-y-4"
                >
                  <div className="flex justify-between items-start border-b border-stone-100 pb-3">
                    <div>
                      <span className="px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-900 text-[10px] font-extrabold uppercase tracking-wider">
                        Same-Day Faculty Correction
                      </span>
                      <h3 className="text-base font-bold text-stone-900 mt-1">
                        {correctionStatusTag === 'PRESENT' ? 'Confirm Late Arrival Entry' : 'Adjust Attendance Status'}
                      </h3>
                      <p className="text-xs text-stone-500">
                        Student: <strong className="text-stone-800">{correctionTarget.student_name}</strong> ({correctionTarget.roll_number})
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setCorrectionTarget(null)}
                      className="p-1.5 rounded-full bg-stone-100 hover:bg-stone-200 text-stone-500"
                    >
                      <XCircle className="h-4 w-4" />
                    </button>
                  </div>

                  {correctionSuccessMsg ? (
                    <div className="p-3 rounded-2xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-bold flex items-center space-x-2">
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                      <span>{correctionSuccessMsg}</span>
                    </div>
                  ) : (
                    <div className="space-y-3 text-xs">
                      {correctionError && (
                        <div className="p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 font-medium flex items-center space-x-1.5">
                          <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                          <span>{correctionError}</span>
                        </div>
                      )}

                      <div>
                        <label className="block font-bold text-stone-700 mb-1">
                          Attendance Status Tag:
                        </label>
                        <div className="grid grid-cols-2 gap-1.5">
                          {[
                            { val: 'PRESENT', label: 'Present' },
                            { val: 'ABSENT', label: 'Absent' },
                            { val: 'DUTY_LEAVE', label: 'Duty Leave' },
                            { val: 'MEDICAL', label: 'Medical Exemption' }
                          ].map(opt => (
                            <button
                              key={opt.val}
                              type="button"
                              onClick={() => setCorrectionStatusTag(opt.val)}
                              className={`px-2.5 py-1.5 rounded-xl text-[11px] font-bold border transition cursor-pointer ${correctionStatusTag === opt.val
                                ? 'bg-stone-900 text-white border-stone-900'
                                : 'bg-stone-50 text-stone-700 border-stone-200 hover:bg-stone-100'
                                }`}
                            >
                              {opt.label}
                            </button>
                          ))}
                        </div>
                      </div>

                      <div>
                        <label className="block font-bold text-stone-700 mb-1">
                          Quick Reason Preset:
                        </label>
                        <div className="flex flex-wrap gap-1.5">
                          {[
                            'Late entry permitted by subject teacher',
                            'Biometric scanner missed during rush',
                            'Manual roll call verification',
                            'Approved duty leave for college event'
                          ].map(r => (
                            <button
                              key={r}
                              type="button"
                              onClick={() => setCorrectionReason(r)}
                              className={`px-2.5 py-1 rounded-xl text-[10px] font-semibold border transition ${correctionReason === r
                                ? 'bg-amber-100 text-amber-900 border-amber-300'
                                : 'bg-stone-50 text-stone-600 border-stone-200 hover:bg-stone-100'
                                }`}
                            >
                              {r}
                            </button>
                          ))}
                        </div>
                      </div>

                      <div>
                        <label className="block font-bold text-stone-700 mb-1">
                          Official Remarks:
                        </label>
                        <input
                          type="text"
                          value={correctionReason}
                          onChange={(e) => setCorrectionReason(e.target.value)}
                          placeholder="Specify reason for audit..."
                          className="w-full p-2.5 rounded-xl bg-stone-50 border border-stone-200 text-stone-900 text-xs focus:outline-none focus:border-stone-900"
                        />
                      </div>

                      <div className="flex gap-2 pt-2">
                        <button
                          key={opt.val}
                          type="button"
                          onClick={() => setCorrectionStatusTag(opt.val)}
                          className={`px-2.5 py-1.5 rounded-xl text-[11px] font-bold border transition cursor-pointer ${correctionStatusTag === opt.val
                            ? 'bg-stone-900 text-white border-stone-900'
                            : 'bg-stone-50 text-stone-700 border-stone-200 hover:bg-stone-100'
                            }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div>
                    <label className="block font-bold text-stone-700 mb-1">
                      Quick Reason Preset:
                    </label>
                    <div className="flex flex-wrap gap-1.5">
                      {[
                        'Late entry permitted by subject teacher',
                        'Biometric scanner missed during rush',
                        'Manual roll call verification',
                        'Approved duty leave for college event'
                      ].map(r => (
                        <button
                          key={r}
                          type="button"
                          onClick={() => setCorrectionReason(r)}
                          className={`px-2.5 py-1 rounded-xl text-[10px] font-semibold border transition ${correctionReason === r
                            ? 'bg-amber-100 text-amber-900 border-amber-300'
                            : 'bg-stone-50 text-stone-600 border-stone-200 hover:bg-stone-100'
                            }`}
                        >
                          {r}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div>
                    <label className="block font-bold text-stone-700 mb-1">
                      Official Remarks:
                    </label>
                    <input
                      type="text"
                      value={correctionReason}
                      onChange={(e) => setCorrectionReason(e.target.value)}
                      placeholder="Specify reason for audit..."
                      className="w-full p-2.5 rounded-xl bg-stone-50 border border-stone-200 text-stone-900 text-xs focus:outline-none focus:border-stone-900"
                    />
                  </div>

                  <div className="flex gap-2 pt-2">
                    <button
                      type="button"
                      onClick={() => setCorrectionTarget(null)}
                      className="flex-1 py-2 rounded-xl bg-stone-100 hover:bg-stone-200 text-stone-700 font-bold transition"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      disabled={correctionSubmitting}
                      onClick={() => handleTeacherCorrectionSubmit(correctionStatusTag)}
                      className="flex-1 py-2 rounded-xl bg-stone-900 hover:bg-stone-800 text-white font-bold transition flex items-center justify-center space-x-1.5 shadow-sm disabled:opacity-50"
                    >
                      {correctionSubmitting ? (
                        <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Check className="h-3.5 w-3.5" />
                      )}
                      <span>{correctionSubmitting ? 'Saving...' : 'Confirm & Save'}</span>
                    </button>
                  </div>
                </div>
              )}
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Teacher AI Copilot Slide-Over Drawer */}
      <AnimatePresence>
        {isCopilotOpen && (
          <div
            className="fixed inset-0 z-[9999] flex justify-end bg-black/25 backdrop-blur-xs transition-opacity"
            onClick={(e) => {
              if (e.target === e.currentTarget) setIsCopilotOpen(false);
            }}
          >
            <motion.div
              initial={{ x: '100%' }}
              animate={{ x: 0 }}
              exit={{ x: '100%' }}
              transition={{ type: 'spring', damping: 28, stiffness: 280 }}
              className="bg-white w-full max-w-lg h-full border-l border-stone-200 shadow-2xl flex flex-col overflow-hidden"
            >
              {/* Header */}
              <div className="p-4 px-5 border-b border-stone-100 flex items-center justify-between bg-stone-50/70">
                <div className="flex items-center space-x-3">
                  <div className="h-10 w-10 rounded-2xl bg-gradient-to-tr from-purple-600 to-indigo-600 text-white flex items-center justify-center shadow-md">
                    <Bot className="h-5 w-5" />
                  </div>
                  <div>
                    <div className="flex items-center space-x-2">
                      <h3 className="font-extrabold text-stone-900 text-sm">Helpify — Faculty AI</h3>
                    </div>
                    <p className="text-[11px] text-stone-500">
                      Universal Assistant + live absentees, attendance, defaulters &amp; grievance queries
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setIsCopilotOpen(false)}
                  className="h-8 w-8 rounded-full bg-stone-100 hover:bg-stone-200 text-stone-600 flex items-center justify-center transition text-sm font-bold"
                >
                  ✕
                </button>
              </div>

              {/* Quick Presets Bar */}
              <div className="p-2.5 px-4 bg-stone-50 border-b border-stone-100 flex items-center gap-1.5 overflow-x-auto text-[11px] no-scrollbar">
                <span className="text-stone-400 font-bold shrink-0 text-[10px] uppercase">Quick:</span>
                {[
                  "List all absent students in current session",
                  "List students below 75% attendance",
                  "Today's conducted sessions summary",
                  "Draft an extra-class notice for students"
                ].map((preset, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => handleSendCopilotMessage(preset)}
                    disabled={copilotLoading}
                    className="px-2.5 py-1 rounded-xl bg-white hover:bg-purple-50 hover:text-purple-700 hover:border-purple-200 border border-stone-200 text-stone-600 text-[11px] font-semibold transition shrink-0 shadow-2xs disabled:opacity-50"
                  >
                    {preset}
                  </button>
                ))}
              </div>

              {/* Chat Message History */}
              <div className="flex-1 p-4 overflow-y-auto space-y-3 text-xs bg-stone-50/30">
                {copilotMessages.map((msg, idx) => (
                  <div
                    key={idx}
                    className={`flex flex-col ${msg.sender === 'user' ? 'items-end' : 'items-start'}`}
                  >
                    <div
                      className={`max-w-[88%] p-3.5 rounded-2xl leading-relaxed ${msg.sender === 'user'
                        ? 'bg-purple-600 text-white shadow-sm rounded-br-xs whitespace-pre-line'
                        : 'bg-white border border-stone-200 text-stone-800 shadow-2xs rounded-bl-xs'
                        }`}
                    >
                      {msg.sender === 'user' ? msg.text : <MarkdownText content={msg.text} />}
                    </div>
                    <span className="text-[10px] text-stone-400 mt-1 px-1">
                      {msg.source ? `${msg.source} • ` : ''}{msg.time}
                    </span>
                  </div>
                ))}
                {copilotLoading && (
                  <div className="flex items-center space-x-2 p-3 bg-white border border-stone-200 rounded-2xl w-fit shadow-2xs">
                    <RefreshCw className="h-3.5 w-3.5 text-purple-600 animate-spin" />
                    <span className="text-xs text-stone-500 font-medium">Helpify is thinking &amp; querying live data...</span>
                  </div>
                )}
                <div ref={copilotBottomRef} />
              </div>

              {/* Input Form */}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  handleSendCopilotMessage();
                }}
                className="p-3 bg-white border-t border-stone-200 flex items-center space-x-2"
              >
                <input
                  type="text"
                  value={copilotInput}
                  onChange={(e) => setCopilotInput(e.target.value)}
                  placeholder="Ask Helpify anything (absent students, notices, coding, or chat)..."
                  disabled={copilotLoading}
                  className="flex-1 p-2.5 px-3.5 rounded-xl bg-stone-50 border border-stone-200 text-stone-900 text-xs focus:outline-none focus:border-purple-600 focus:bg-white transition"
                />
                <button
                  type="submit"
                  disabled={copilotLoading || !copilotInput.trim()}
                  className="px-4 py-2.5 rounded-xl bg-purple-600 hover:bg-purple-700 disabled:opacity-40 text-white font-bold text-xs transition flex items-center space-x-1.5 shadow-sm cursor-pointer"
                >
                  <Send className="h-3.5 w-3.5" />
                  <span>Send</span>
                </button>
              </form>
            </motion.div>
          </div>
        )}
      </AnimatePresence>
    </>,
    document.body
  )
}
    </AppleDeluxeShell >
  );
}
