'use client';

import React, { useState, useEffect, useRef } from 'react';
import Link from 'next/link';
import {
  QrCode,
  Camera,
  CheckCircle2,
  AlertCircle,
  ShieldCheck,
  ArrowLeft,
  RefreshCw,
  RotateCcw,
  Image as ImageIcon,
  Sparkles,
  Clock,
  BookOpen,
  UserCheck,
  XCircle,
  HelpCircle,
  ShieldAlert,
  Sun
} from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';
import { API_BASE_URL, authFetch, authFetchWithRetry } from '@/lib/api';

export default function StudentQrScannerPage() {
  const [scannerActive, setScannerActive] = useState(false);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [cameraAttempt, setCameraAttempt] = useState(0);
  const [scanFacing, setScanFacing] = useState<'environment' | 'user'>('environment');
  const [hasTorch, setHasTorch] = useState(false);
  const [torchOn, setTorchOn] = useState(false);
  const [isVerifying, setIsVerifying] = useState(false);
  const [lastSubmittedToken, setLastSubmittedToken] = useState<string>('');

  // Verification Result States
  const [verifyResult, setVerifyResult] = useState<{
    success: boolean;
    already_marked?: boolean;
    subject_name?: string;
    conducted_by?: string;
    marked_at?: string;
    message?: string;
    detail?: string;
  } | null>(null);

  // Fallback Manual Token Input
  const [manualToken, setManualToken] = useState('');
  const [showManualInput, setShowManualInput] = useState(false);

  // Student Profile Context for Header
  const [studentInfo, setStudentInfo] = useState<{
    name: string;
    roll: string;
    branch: string;
    semester: number;
    section: string;
  }>({
    name: 'Student',
    roll: '',
    branch: '',
    semester: 1,
    section: 'A'
  });

  const html5QrCodeRef = useRef<any>(null);
  const isScanningRef = useRef(false);
  const isProcessingRef = useRef(false);

  // Process and Submit Scanned Token to Backend
  const handleProcessToken = async (tokenString: string) => {
    if (!tokenString || tokenString.trim().length === 0) return;
    if (isProcessingRef.current || !tokenString || tokenString.trim().length === 0) return;
    isProcessingRef.current = true;
    let cleanToken = tokenString.trim();

    // If scanned text is a URL, extract token or qr query parameter
    if (cleanToken.includes('token=') || cleanToken.includes('qr=')) {
      try {
        const urlObj = new URL(cleanToken, window.location.href);
        const paramVal = urlObj.searchParams.get('token') || urlObj.searchParams.get('qr');
        if (paramVal) cleanToken = paramVal.trim();
      } catch {
        const match = cleanToken.match(/[?&](?:token|qr)=([^&#]+)/);
        if (match && match[1]) cleanToken = decodeURIComponent(match[1]).trim();
      }
    }

    setLastSubmittedToken(cleanToken);

    // Pause scanning while verifying
    isScanningRef.current = false;
    setIsVerifying(true);
    setVerifyResult(null);

    try {
      let deviceId: string | undefined;
      if (typeof window !== 'undefined') {
        deviceId = localStorage.getItem('student_qr_device_uuid') || undefined;
        if (!deviceId) {
          deviceId = typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
            ? crypto.randomUUID()
            : `dev_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
          localStorage.setItem('student_qr_device_uuid', deviceId);
        }
      }

      let coords: { lat?: number; lng?: number } = {};
      if (typeof navigator !== 'undefined' && navigator.geolocation) {
        coords = await new Promise<{ lat?: number; lng?: number }>((resolve) => {
          const timer = window.setTimeout(() => resolve({}), 1400);
          navigator.geolocation.getCurrentPosition(
            (pos) => {
              window.clearTimeout(timer);
              resolve({ lat: pos.coords.latitude, lng: pos.coords.longitude });
            },
            () => {
              window.clearTimeout(timer);
              resolve({});
            },
            { enableHighAccuracy: false, timeout: 1300, maximumAge: 60000 }
          );
        });
      }

      const res = await authFetchWithRetry(
        `${API_BASE_URL}/attendance/qr/verify-and-mark`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json'
          },
          body: JSON.stringify({
            token: cleanToken,
            student_roll: studentInfo.roll || (typeof window !== 'undefined' ? (localStorage.getItem('student_roll') || undefined) : undefined)
            student_roll: studentInfo.roll || (typeof window !== 'undefined' ? (localStorage.getItem('student_roll') || undefined) : undefined),
            device_id: deviceId,
            ...coords,
          })
        },
        { retries: 2, backoffMs: 350 }
      );

      if (res && res.ok) {
        const data = await res.json();
        setVerifyResult({
          success: true,
          already_marked: data.already_marked,
          subject_name: data.subject_name,
          conducted_by: data.conducted_by,
          marked_at: data.marked_at,
          message: data.message
        });

        // Trigger campus notification event so dynamic island picks it up immediately
        window.dispatchEvent(new CustomEvent('campus-notification', {
          detail: {
            type: 'attendance_submission',
            title: data.already_marked ? 'Attendance Verified' : 'Attendance Marked Present!',
            detail: `${data.subject_name || 'Classroom Session'} • ${data.conducted_by || 'Faculty'}`,
            time: data.marked_at || 'Just now',
            badge: 'QR Verified'
          }
        }));
      } else {
        const err = await res?.json().catch(() => ({}));
        setVerifyResult({
          success: false,
          detail: err?.detail || 'Attendance verification failed. Token may be invalid or expired.'
        });
      }
    } catch {
      setVerifyResult({
        success: false,
        detail: 'Network connection failed. Please ensure you are connected to the campus network.'
      });
    } finally {
      isProcessingRef.current = false;
      setIsVerifying(false);
    }
  };

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const storedName = localStorage.getItem('student_name');
      const storedRoll = localStorage.getItem('student_roll');
      const storedBranch = localStorage.getItem('student_branch');
      const storedSem = Number(localStorage.getItem('student_semester'));
      const storedSec = localStorage.getItem('student_section');
      if (storedName || storedRoll) {
        setStudentInfo(prev => ({
          ...prev,
          name: storedName || prev.name,
          roll: storedRoll || prev.roll,
          branch: storedBranch || prev.branch,
          semester: storedSem || prev.semester,
          section: storedSec || prev.section
        }));
      }
    }
    // 1. Fetch current student profile for verification display
    const fetchStudentMe = async () => {
      try {
        const res = await authFetch(`${API_BASE_URL}/portal/profile`);
        if (res && res.ok) {
          const data = await res.json();
          setStudentInfo({
            name: data.full_name || 'Student',
            roll: data.roll_number || '',
            branch: data.branch || '',
            semester: data.semester || 1,
            section: data.section || 'A'
          });
        }
      } catch (e) {
        console.error('Error fetching student profile:', e);
      }
    };
    fetchStudentMe();

    // Direct scan link detection: if opened from native camera with ?token=...
    if (typeof window !== 'undefined') {
      const urlParams = new URLSearchParams(window.location.search);
      const urlToken = urlParams.get('token') || urlParams.get('qr');
      if (urlToken && urlToken.trim()) {
        handleProcessToken(urlToken.trim());
      }
    }
  }, []);

  // Initialize Camera Scanner
  useEffect(() => {
    let isMounted = true;

    const startScanner = async () => {
      setCameraError(null);
      if (typeof window !== 'undefined' && !window.isSecureContext) {
        setCameraError('Live browser camera requires HTTPS or localhost. On HTTP LAN, tap "Manual QR Token" below to paste/enter the session code.');
        return;
      }
      if (typeof navigator === 'undefined' || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        setCameraError('Camera API is unavailable in this browser context. Use HTTPS/localhost or "Manual QR Token" below.');
        return;
      }
      try {
        if (html5QrCodeRef.current) {
          try {
            await html5QrCodeRef.current.stop();
            html5QrCodeRef.current.clear();
          } catch {
            // ignore cleanup error
          }
          html5QrCodeRef.current = null;
        }

        // Dynamically import Html5Qrcode on client side
        const { Html5Qrcode } = await import('html5-qrcode');
        if (!isMounted) return;

        const scannerId = "student-qr-viewport";
        const container = document.getElementById(scannerId);
        if (!container) return;

        const html5QrCode = new Html5Qrcode(scannerId, {
          experimentalFeatures: { useBarCodeDetectorIfSupported: true },
          verbose: false,
        } as any);
        html5QrCodeRef.current = html5QrCode;

        const boxEdge = Math.max(170, Math.min(250, Math.floor((container.clientWidth || 280) * 0.68)));
        const config = {
          fps: 15,
          qrbox: { width: boxEdge, height: boxEdge },
          aspectRatio: 1.0,
        };

        const applyPostStartCameraEnhancements = () => {
          setTimeout(() => {
            if (!isMounted) return;
            try {
              const videoEl = document.querySelector(`#${scannerId} video`) as HTMLVideoElement | null;
              const stream = videoEl?.srcObject as MediaStream | null;
              const track = stream?.getVideoTracks?.()?.[0];
              const caps = track?.getCapabilities ? (track.getCapabilities() as any) : null;
              if (caps) {
                if (Array.isArray(caps.focusMode) && caps.focusMode.includes('continuous')) {
                  track.applyConstraints({ advanced: [{ focusMode: 'continuous' }] as any }).catch(() => { });
                }
                setHasTorch(Boolean(caps.torch));
              }
            } catch {
              // Hardware capability inspection optional
            }
          }, 900);
        };

        const onScanSuccess = (decodedText: string) => {
          if (!isMounted || !isScanningRef.current) return;
          handleProcessToken(decodedText);
        };

        const onScanFailure = () => {
          // Frame by frame scanning - silent on no code in view
        };

        const secondaryFacing = scanFacing === 'environment' ? 'user' : 'environment';
        try {
          await html5QrCode.start(
            { facingMode: scanFacing },
            config,
            onScanSuccess,
            onScanFailure
          );
          if (isMounted) {
            isScanningRef.current = true;
            setScannerActive(true);
            setCameraError(null);
            applyPostStartCameraEnhancements();
          } else {
            html5QrCode.stop().then(() => html5QrCode.clear()).catch(() => { });
          }
        } catch {
          try {
            await html5QrCode.start(
              { facingMode: secondaryFacing },
              config,
              onScanSuccess,
              onScanFailure
            );
            if (isMounted) {
              isScanningRef.current = true;
              setScannerActive(true);
              setCameraError(null);
              applyPostStartCameraEnhancements();
            } else {
              html5QrCode.stop().then(() => html5QrCode.clear()).catch(() => { });
            }
          } catch (errFront: any) {
            if (isMounted) {
              setCameraError(errFront?.message || 'Camera permission required or no video input device detected.');
            }
          }
        }
      } catch (err: any) {
        if (isMounted) {
          setCameraError('Failed to initialize QR camera engine.');
        }
      }
    };

    startScanner();

    return () => {
      isMounted = false;
      isScanningRef.current = false;
      setHasTorch(false);
      setTorchOn(false);
      if (html5QrCodeRef.current) {
        try {
          html5QrCodeRef.current.stop().then(() => {
            html5QrCodeRef.current?.clear();
          }).catch(() => { });
        } catch {
          // Ignore unmount error
        }
      }
    };
  }, [cameraAttempt, scanFacing]);

  const handleQrImageUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      setCameraError(null);
      const { Html5Qrcode } = await import('html5-qrcode');
      let decoded: string;
      if (html5QrCodeRef.current) {
        try {
          if (scannerActive) {
            await html5QrCodeRef.current.stop();
            setScannerActive(false);
          }
          decoded = await html5QrCodeRef.current.scanFile(file, false);
        } catch {
          const tempScanner = new Html5Qrcode('student-qr-viewport');
          decoded = await tempScanner.scanFile(file, false);
          try { tempScanner.clear(); } catch { }
        }
      } else {
        const tempScanner = new Html5Qrcode('student-qr-viewport');
        decoded = await tempScanner.scanFile(file, false);
        try { tempScanner.clear(); } catch { }
      }
      if (decoded) {
        await handleProcessToken(decoded);
      }
    } catch {
      setCameraError('No readable QR code found in the selected image. Try pointing the live camera clearly at the projector.');
    }
  };

  const handleResetScan = () => {
    setVerifyResult(null);
    setManualToken('');
    isProcessingRef.current = false;
    isScanningRef.current = true;
    setCameraAttempt(c => c + 1);
  };

  return (
    <AppleDeluxeShell
      studentName={studentInfo.name}
      rollNumber={studentInfo.roll}
      semester={studentInfo.branch ? `Sem ${studentInfo.semester} • Sec ${studentInfo.section} • ${studentInfo.branch}` : 'Classroom Attendance Scanner'}
    >
      <div className="w-full max-w-2xl mx-auto space-y-6">

        {/* Top Navigation & Status Bar */}
        <div className="flex items-center justify-between">
          <Link
            href="/dashboard"
            className="inline-flex items-center space-x-2 text-xs font-bold text-stone-500 hover:text-stone-900 transition bg-white px-3.5 py-2 rounded-2xl border border-stone-200/80 shadow-2xs"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>Back to Dashboard</span>
          </Link>

          <div className="flex items-center space-x-2">
            <span className="inline-flex items-center space-x-1.5 px-3 py-1 rounded-full text-[11px] font-bold bg-amber-50 text-amber-800 border border-amber-200/80 shadow-2xs">
              <span className="w-2 h-2 rounded-full bg-amber-500 animate-pulse" />
              <span>QR Attendance Scanner</span>
            </span>
          </div>
        </div>

        {/* Verification Result Card (Success or Error Overlay) */}
        <AnimatePresence mode="wait">
          {verifyResult ? (
            <motion.div
              key="result-card"
              initial={{ opacity: 0, scale: 0.95, y: 10 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.95, y: 10 }}
              className={`rounded-[32px] p-6 sm:p-8 border shadow-xl text-center space-y-5 backdrop-blur-xl ${verifyResult.success
                ? 'bg-gradient-to-b from-emerald-50/90 to-white border-emerald-200 text-stone-900'
                : 'bg-gradient-to-b from-rose-50/90 to-white border-rose-200 text-stone-900'
                }`}
            >
              <div className="mx-auto flex items-center justify-center">
                {verifyResult.success ? (
                  <div className="h-20 w-20 rounded-3xl bg-emerald-500 text-white flex items-center justify-center shadow-lg shadow-emerald-500/30">
                    <CheckCircle2 className="h-10 w-10 animate-bounce" />
                  </div>
                ) : (
                  <div className="h-20 w-20 rounded-3xl bg-rose-500 text-white flex items-center justify-center shadow-lg shadow-rose-500/30">
                    <XCircle className="h-10 w-10" />
                  </div>
                )}
              </div>

              <div>
                <h2 className="text-2xl font-black tracking-tight">
                  {verifyResult.success
                    ? (verifyResult.already_marked ? 'Already Checked In!' : 'Attendance Verified!')
                    : 'Verification Unsuccessful'}
                </h2>
                <p className="text-xs text-stone-600 mt-1.5 font-medium max-w-md mx-auto">
                  {verifyResult.success
                    ? (verifyResult.message || `Presence officially recorded for ${verifyResult.subject_name}`)
                    : (verifyResult.detail || 'The QR token could not be verified.')}
                </p>
              </div>

              {verifyResult.success && (
                <div className="rounded-2xl bg-white p-4 border border-stone-200/80 shadow-2xs text-xs space-y-2.5 max-w-md mx-auto text-left">
                  <div className="flex items-center justify-between pb-2 border-b border-stone-100">
                    <span className="text-stone-400 font-semibold flex items-center space-x-1.5">
                      <BookOpen className="h-3.5 w-3.5 text-stone-500" />
                      <span>Subject / Lecture:</span>
                    </span>
                    <span className="font-extrabold text-stone-900 text-right">{verifyResult.subject_name || 'Core Session'}</span>
                  </div>
                  <div className="flex items-center justify-between pb-2 border-b border-stone-100">
                    <span className="text-stone-400 font-semibold flex items-center space-x-1.5">
                      <UserCheck className="h-3.5 w-3.5 text-stone-500" />
                      <span>Faculty In-Charge:</span>
                    </span>
                    <span className="font-bold text-stone-800">{verifyResult.conducted_by || 'Faculty'}</span>
                  </div>
                  <div className="flex items-center justify-between">
                    <span className="text-stone-400 font-semibold flex items-center space-x-1.5">
                      <Clock className="h-3.5 w-3.5 text-stone-500" />
                      <span>Check-in Timestamp:</span>
                    </span>
                    <span className="font-mono font-bold text-emerald-700">{verifyResult.marked_at || 'Just now'}</span>
                  </div>
                </div>
              )}

              <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-2">
                {!verifyResult.success && lastSubmittedToken && (
                  <button
                    type="button"
                    onClick={() => handleProcessToken(lastSubmittedToken)}
                    disabled={isVerifying}
                    className="w-full sm:w-auto px-6 py-3 rounded-2xl bg-rose-600 hover:bg-rose-700 text-white font-bold text-xs shadow-sm transition flex items-center justify-center space-x-2 cursor-pointer"
                  >
                    <RefreshCw className={`h-4 w-4 ${isVerifying ? 'animate-spin' : ''}`} />
                    <span>{isVerifying ? 'Retrying...' : 'Retry Verification'}</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={handleResetScan}
                  className="w-full sm:w-auto px-6 py-3 rounded-2xl bg-stone-900 hover:bg-stone-800 text-white font-bold text-xs shadow-sm transition flex items-center justify-center space-x-2 cursor-pointer"
                >
                  <RefreshCw className="h-4 w-4" />
                  <span>Scan Another Class</span>
                </button>
                <Link
                  href="/dashboard"
                  className="w-full sm:w-auto px-6 py-3 rounded-2xl bg-stone-100 hover:bg-stone-200 text-stone-800 font-bold text-xs transition flex items-center justify-center space-x-2"
                >
                  <span>Go to Attendance Dashboard</span>
                </Link>
              </div>
            </motion.div>
          ) : (
            /* Active Camera Scanner Card */
            <motion.div
              key="scanner-card"
              initial={{ opacity: 0, scale: 0.98 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.98 }}
              className="rounded-[32px] bg-white border border-stone-200/80 p-6 sm:p-8 shadow-sm space-y-6"
            >
              {/* Header Info */}
              <div className="text-center space-y-1.5">
                <div className="inline-flex items-center space-x-1.5 text-xs font-bold text-amber-700 bg-amber-50 px-3 py-1 rounded-full border border-amber-200/60">
                  <Sparkles className="h-3.5 w-3.5 text-amber-500" />
                  <span>Camera Scanner</span>
                </div>
                <h1 className="text-2xl font-black text-stone-900 tracking-tight">
                  Scan Teacher's Dynamic QR
                </h1>
                <p className="text-xs text-stone-500 max-w-md mx-auto">
                  Point your camera at the rotating QR code displayed on the teacher's podium or screen.
                </p>
              </div>

              {/* Viewport Frame with Targeting Laser Line */}
              <div className="relative mx-auto w-full max-w-[min(23rem,calc(100dvh-13.5rem))] aspect-square rounded-[28px] overflow-hidden bg-stone-950 border-4 border-stone-900 shadow-2xl flex items-center justify-center">

                {/* Html5Qrcode video container mount */}
                <div
                  id="student-qr-viewport"
                  className="w-full h-full object-cover"
                />

                {!cameraError && (
                  <div className="absolute top-3 right-3 z-20 flex items-center space-x-1.5">
                    {hasTorch && (
                      <button
                        type="button"
                        onClick={async () => {
                          try {
                            const videoEl = document.querySelector('#student-qr-viewport video') as HTMLVideoElement | null;
                            const stream = videoEl?.srcObject as MediaStream | null;
                            const track = stream?.getVideoTracks?.()?.[0];
                            if (track) {
                              const nextTorch = !torchOn;
                              await track.applyConstraints({ advanced: [{ torch: nextTorch }] as any });
                              setTorchOn(nextTorch);
                            }
                          } catch {
                            // Ignore unsupported runtime torch toggle
                          }
                        }}
                        title="Toggle Flashlight"
                        className={`px-2.5 py-1.5 rounded-full text-[11px] font-bold border flex items-center space-x-1 backdrop-blur-md transition cursor-pointer ${torchOn
                          ? 'bg-amber-400 text-stone-950 border-amber-300'
                          : 'bg-stone-900/80 hover:bg-stone-900 text-white border-white/20'
                          }`}
                      >
                        <Sun className="h-3.5 w-3.5" />
                        <span>{torchOn ? 'Flash On' : 'Flash'}</span>
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => setScanFacing(prev => prev === 'environment' ? 'user' : 'environment')}
                      title="Switch Back / Front Camera"
                      className="px-2.5 py-1.5 rounded-full bg-stone-900/80 hover:bg-stone-900 text-white text-[11px] font-bold border border-white/20 flex items-center space-x-1 backdrop-blur-md transition cursor-pointer"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      <span>Flip</span>
                    </button>
                  </div>
                )}

                {/* Loading / Verifying Shimmer Overlay */}
                {isVerifying && (
                  <div className="absolute inset-0 bg-stone-950/70 backdrop-blur-md flex flex-col items-center justify-center text-white space-y-3 z-30">
                    <RefreshCw className="h-8 w-8 animate-spin text-amber-400" />
                    <span className="text-xs font-bold tracking-wider uppercase">Verifying Attendance...</span>
                  </div>
                )}

                {/* Laser Scanning Animation Bar */}
                {!isVerifying && scannerActive && (
                  <motion.div
                    className="absolute left-6 right-6 h-0.5 bg-gradient-to-r from-transparent via-emerald-400 to-transparent shadow-[0_0_12px_#34d399] pointer-events-none z-20"
                    animate={{ top: ['15%', '85%', '15%'] }}
                    transition={{ duration: 2.2, repeat: Infinity, ease: 'easeInOut' }}
                  />
                )}

                {/* Viewfinder Target Reticle Corners */}
                <div className="absolute inset-8 pointer-events-none z-10 flex flex-col justify-between">
                  <div className="flex justify-between">
                    <div className="w-6 h-6 border-t-2 border-l-2 border-emerald-400 rounded-tl-lg" />
                    <div className="w-6 h-6 border-t-2 border-r-2 border-emerald-400 rounded-tr-lg" />
                  </div>
                  <div className="flex justify-between">
                    <div className="w-6 h-6 border-b-2 border-l-2 border-emerald-400 rounded-bl-lg" />
                    <div className="w-6 h-6 border-b-2 border-r-2 border-emerald-400 rounded-br-lg" />
                  </div>
                </div>

                {/* Camera Error State */}
                {cameraError && (
                  <div className="absolute inset-0 bg-stone-900 p-6 flex flex-col items-center justify-center text-center space-y-3 z-30">
                    <Camera className="h-10 w-10 text-rose-400" />
                    <div className="absolute inset-0 bg-stone-900 p-5 flex flex-col items-center justify-center text-center space-y-2.5 z-30 overflow-y-auto">
                      <Camera className="h-9 w-9 text-rose-400 shrink-0" />
                      <span className="text-sm font-bold text-white">Camera Access Required</span>
                      <p className="text-xs text-stone-400 leading-relaxed max-w-xs">
                        <p className="text-xs text-stone-300 leading-relaxed max-w-xs">
                          {cameraError}
                        </p>
                        <p className="text-[10px] text-stone-400 leading-snug max-w-xs">
                          Tip: Chrome/Edge me URL bar ke lock/tune icon → Site Settings → Camera &quot;Allow&quot; karein (ya Safari Settings → Camera → Allow), ya neeche &quot;Scan QR Image&quot; use karein.
                        </p>
                        <div className="flex flex-wrap items-center justify-center gap-2 pt-2">
                          <button
                            type="button"
                            onClick={() => {
                              setCameraError(null);
                              setCameraAttempt(c => c + 1);
                            }}
                            className="px-4 py-2 rounded-xl bg-amber-500 hover:bg-amber-400 text-stone-950 font-bold text-xs transition flex items-center space-x-1.5 shadow-sm cursor-pointer"
                          >
                            <RefreshCw className="h-3.5 w-3.5" />
                            <span>Retry Camera Access</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => setShowManualInput(true)}
                            className="px-4 py-2 rounded-xl bg-white/10 hover:bg-white/20 text-white font-bold text-xs transition cursor-pointer"
                          >
                            Use Manual Input
                          </button>
                        </div>
                        <div className="absolute inset-0 bg-stone-900 p-5 flex flex-col items-center justify-center text-center space-y-2.5 z-30 overflow-y-auto">
                          <Camera className="h-9 w-9 text-rose-400 shrink-0" />
                          <span className="text-sm font-bold text-white">Camera Access Required</span>
                          <p className="text-xs text-stone-300 leading-relaxed max-w-xs">
                            {cameraError}
                          </p>
                          <p className="text-[10px] text-stone-400 leading-snug max-w-xs">
                            Tip: In Chrome/Edge, tap the URL bar lock/tune icon → Site Settings → Camera &quot;Allow&quot; (or Safari Settings → Camera → Allow), or use &quot;Scan QR Image&quot; below.
                          </p>
                          <div className="flex flex-wrap items-center justify-center gap-2 pt-2">
                            <button
                              type="button"
                              onClick={() => {
                                setCameraError(null);
                                setCameraAttempt(c => c + 1);
                              }}
                              className="px-4 py-2 rounded-xl bg-amber-500 hover:bg-amber-400 text-stone-950 font-bold text-xs transition flex items-center space-x-1.5 shadow-sm cursor-pointer"
                            >
                              <RefreshCw className="h-3.5 w-3.5" />
                              <span>Retry Camera Access</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => setShowManualInput(true)}
                              className="px-4 py-2 rounded-xl bg-white/10 hover:bg-white/20 text-white font-bold text-xs transition cursor-pointer"
                            >
                              Use Manual Input
                            </button>
                          </div>
                )}
                        </div>

                        {/* Systematic Validation Notice */}
                        <div className="rounded-2xl bg-stone-50 border border-stone-200/80 p-4 space-y-2 text-xs">
                          <div className="flex items-center space-x-2 text-stone-900 font-bold">
                            <ShieldCheck className="h-4 w-4 text-emerald-600" />
                            <span>Classroom Verification:</span>
                          </div>
                          <p className="text-stone-500 leading-relaxed text-[11px]">
                            Attendance is verified against your registered department (<strong className="text-stone-800">{studentInfo.branch || 'Branch'}</strong>), Semester (<strong className="text-stone-800">{studentInfo.semester}</strong>), and Section (<strong className="text-stone-800">{studentInfo.section}</strong>). Scanning lectures outside your section will be rejected.
                          </p>
                        </div>

                        {/* Optional Manual Token & Gallery QR Scan Section */}
                        <div className="pt-2 border-t border-stone-100 flex flex-wrap items-center justify-between gap-2 text-xs">
                          <div className="flex items-center space-x-3">
                            <button
                              type="button"
                              onClick={() => setShowManualInput(!showManualInput)}
                              className="text-stone-500 hover:text-stone-900 font-bold transition flex items-center space-x-1 cursor-pointer"
                            >
                              <QrCode className="h-3.5 w-3.5" />
                              <span>{showManualInput ? 'Hide Manual Input' : 'Enter QR Code Manually'}</span>
                            </button>
                            <label className="text-stone-600 hover:text-stone-900 font-bold transition flex items-center space-x-1 cursor-pointer">
                              <ImageIcon className="h-3.5 w-3.5" />
                              <span>Scan QR Image</span>
                              <input type="file" accept="image/*" onChange={handleQrImageUpload} className="sr-only" />
                            </label>
                          </div>
                          <span className="text-[11px] text-stone-400">Dynamic Security</span>
                        </div>

                        {showManualInput && (
                          <div className="p-4 rounded-2xl bg-stone-50 border border-stone-200 space-y-3">
                            <label className="block text-xs font-bold text-stone-700">
                              Paste Scanned Attendance Code:
                            </label>
                            <div className="flex space-x-2">
                              <input
                                type="text"
                                value={manualToken}
                                onChange={(e) => setManualToken(e.target.value)}
                                placeholder="eyJhbGciOiJIUzI1NiIsInR5cCI6..."
                                className="flex-1 px-3 py-2 rounded-xl bg-white border border-stone-200 text-xs font-mono text-stone-900 focus:outline-none focus:border-stone-900"
                              />
                              <button
                                type="button"
                                onClick={() => handleProcessToken(manualToken)}
                                disabled={!manualToken || isVerifying}
                                className="px-4 py-2 rounded-xl bg-stone-900 text-white font-bold text-xs disabled:opacity-40"
                              >
                                Verify
                              </button>
                            </div>
                          </div>
                        )}
                      </motion.div>
          )}
                    </AnimatePresence>

                    {/* Security Help Footer */}
                    <div className="text-center text-[11px] text-stone-400 space-y-1">
                      <p>🔒 Secure Attendance System • Real-Time Classroom QR Check-in</p>
                      <p>QR codes refresh dynamically. Static screenshots will fail verification.</p>
                    </div>
                  </div>
    </AppleDeluxeShell>
              );
}
