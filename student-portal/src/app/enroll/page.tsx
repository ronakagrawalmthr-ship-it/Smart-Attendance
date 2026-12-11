'use client';

import AppleSelect from '@/components/AppleSelect';
import React, { useState, useRef } from 'react';
import Link from 'next/link';
import { Camera, Upload, Image as ImageIcon, RotateCcw, User, CheckCircle2, AlertCircle, RefreshCw, ScanFace, ArrowRight, ShieldCheck, Building2, BookOpen, LogIn } from 'lucide-react';
import { motion } from 'framer-motion';
import { API_BASE_URL } from '@/lib/api';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';

export default function StudentEnrollment() {
  const [formData, setFormData] = useState(() => ({
    fullName: (typeof window !== 'undefined' && localStorage.getItem('student_name')) || '',
    rollNumber: (typeof window !== 'undefined' && localStorage.getItem('student_roll')) || '',
    email: '',
    password: '',
    confirmPassword: '',
    branch: '',
    semester: '1',
    section: 'A',
  }));

  const [capturedImage, setCapturedImage] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [status, setStatus] = useState<'idle' | 'success' | 'error'>('idle');
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isDuplicate, setIsDuplicate] = useState(false);
  const [otp, setOtp] = useState('');
  const [isSendingOtp, setIsSendingOtp] = useState(false);
  const [otpSent, setOtpSent] = useState(false);
  const [otpMessage, setOtpMessage] = useState<string | null>(null);
  const [generatedPassword, setGeneratedPassword] = useState<string | null>(null);

  const [availableBranches, setAvailableBranches] = useState<string[]>([]);
  const [availableSemesters, setAvailableSemesters] = useState<number[]>([1, 2, 3, 4, 5, 6, 7, 8]);
  const [branchPrograms, setBranchPrograms] = useState<Record<string, any>>({});
  const [availableSections, setAvailableSections] = useState<string[]>(['A', 'B', 'C', 'D']);
  const [isCustomSection, setIsCustomSection] = useState(false);

  React.useEffect(() => {
    fetch(`${API_BASE_URL}/attendance/departments-meta`)
      .then(res => res.ok ? res.json() : null)
      .then(data => {
        if (data) {
          if (Array.isArray(data.branches) && data.branches.length > 0) {
            setAvailableBranches(data.branches);
            setFormData(prev => ({
              ...prev,
              branch: prev.branch || data.branches[0]
            }));
          }
          if (Array.isArray(data.semesters) && data.semesters.length > 0) {
            setAvailableSemesters(data.semesters);
          }
          if (Array.isArray(data.sections) && data.sections.length > 0) {
            setAvailableSections(data.sections);
          }
          if (data.branch_programs && typeof data.branch_programs === 'object') {
            setBranchPrograms(data.branch_programs);
          }
        }
      })
      .catch(() => { });
  }, []);

  // Dynamically adapt valid semesters and sections to the student's chosen department (adjust during render)
  const [prevEnrollVars, setPrevEnrollVars] = useState({ branch: formData.branch, programs: branchPrograms, custom: isCustomSection });
  if (formData.branch !== prevEnrollVars.branch || branchPrograms !== prevEnrollVars.programs || isCustomSection !== prevEnrollVars.custom) {
    setPrevEnrollVars({ branch: formData.branch, programs: branchPrograms, custom: isCustomSection });
    if (formData.branch) {
      const branchKey = formData.branch.trim().toLowerCase();
      const bp =
        branchPrograms[formData.branch] ||
        Object.entries(branchPrograms).find(([k]) => k.trim().toLowerCase() === branchKey)?.[1];
      let sems: number[] = [];
      if (bp && Array.isArray(bp.semesters) && bp.semesters.length > 0) {
        sems = bp.semesters;
      } else {
        const lower = formData.branch.toLowerCase();
        if (lower.includes('mbbs') || lower.includes('b.arch') || lower.includes('ballb') || lower.includes('5 year')) {
          sems = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
        } else if (lower.includes('bba') || lower.includes('bca') || lower.includes('b.sc') || lower.includes('b.com') || lower.includes('diploma')) {
          sems = [1, 2, 3, 4, 5, 6];
        } else if (lower.includes('mba') || lower.includes('m.tech') || lower.includes('mca') || lower.includes('m.sc') || lower.includes('m.com')) {
          sems = [1, 2, 3, 4];
        } else {
          sems = [1, 2, 3, 4, 5, 6, 7, 8];
        }
      }
      setAvailableSemesters(sems);
      if (!sems.includes(Number(formData.semester))) {
        setFormData(prev => ({ ...prev, semester: String(sems[0] || 1) }));
      }

      // Dynamically adapt sections from Admin department config first (fallback only if unconfigured)
      let secs: string[] = [];
      if (bp && Array.isArray(bp.sections) && bp.sections.length > 0) {
        secs = bp.sections;
      } else if (availableSections.length > 0) {
        secs = availableSections;
      } else {
        secs = ['A', 'B', 'C'];
      }
      setAvailableSections(secs);
      if (!isCustomSection && !secs.includes(formData.section)) {
        setFormData(prev => ({ ...prev, section: secs[0] || 'A' }));
      }
    }
  }

  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [streamActive, setStreamActive] = useState(false);
  const [cameraFacing, setCameraFacing] = useState<'user' | 'environment'>('user');
  const [liveQuality, setLiveQuality] = useState<{ label: string; tone: 'emerald' | 'amber' | 'rose' } | null>(null);

  React.useEffect(() => {
    if (!streamActive || capturedImage) {
      return;
    }
    const probeCanvas = document.createElement('canvas');
    probeCanvas.width = 64;
    probeCanvas.height = 48;
    const probeCtx = probeCanvas.getContext('2d', { willReadFrequently: true });
    const id = window.setInterval(() => {
      const vid = videoRef.current;
      if (!vid || !probeCtx || vid.videoWidth < 60 || vid.videoHeight < 60) return;
      try {
        probeCtx.drawImage(vid, 0, 0, 64, 48);
        const { data } = probeCtx.getImageData(12, 8, 40, 32);
        let sum = 0;
        let brightPx = 0;
        const n = data.length / 4;
        for (let i = 0; i < data.length; i += 4) {
          const luma = 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
          sum += luma;
          if (luma >= 245) brightPx++;
        }
        const meanLuma = sum / n;
        if (meanLuma < 45) {
          setLiveQuality({ label: 'Low Light — Move to Brighter Area', tone: 'amber' });
        } else if (meanLuma > 230 || brightPx / n > 0.35) {
          setLiveQuality({ label: 'Direct Glare — Soften Backlight', tone: 'rose' });
        } else {
          setLiveQuality({ label: 'Lighting Optimal • Align Face', tone: 'emerald' });
        }
      } catch { }
    }, 650);
    return () => window.clearInterval(id);
  }, [streamActive, capturedImage]);

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    setFormData({ ...formData, [e.target.name]: e.target.value });
  };

  const showEnrollError = (msg: string) => {
    setStatus('error');
    setErrorMessage(msg);
  };

  React.useEffect(() => {
    return () => {
      if (videoRef.current && videoRef.current.srcObject) {
        const s = videoRef.current.srcObject as MediaStream;
        s.getTracks().forEach(track => track.stop());
      }
    };
  }, []);

  const stopCamera = () => {
    if (videoRef.current && videoRef.current.srcObject) {
      const stream = videoRef.current.srcObject as MediaStream;
      stream.getTracks().forEach(track => track.stop());
      videoRef.current.srcObject = null;
    }
    setStreamActive(false);
  };

  const startCamera = async (facingOverride?: 'user' | 'environment') => {
    const targetFacing = facingOverride || cameraFacing;
    stopCamera();
    if (typeof window !== 'undefined' && !window.isSecureContext) {
      showEnrollError("Browser webcam requires HTTPS or localhost. On HTTP LAN, tap 'Upload from Gallery' or 'Phone Camera' below.");
      return;
    }
    if (typeof navigator === 'undefined' || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showEnrollError("Live camera API unavailable in this browser. Use 'Upload from Gallery' below.");
      return;
    }
    try {
      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          video: {
            facingMode: { ideal: targetFacing },
            width: { ideal: 1280, min: 640 },
            height: { ideal: 720, min: 480 },
          },
          audio: false,
        });
      } catch {
        stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
      }
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play().catch(() => { });
        setStatus('idle');
        setErrorMessage(null);
        setStreamActive(true);
      }
    } catch (err) {
      console.error("Camera access error:", err);
      showEnrollError("Could not access live camera. Grant permission or use 'Upload from Gallery' / 'Phone Camera' below.");
    }
  };

  const toggleCameraFacing = () => {
    const nextFacing = cameraFacing === 'user' ? 'environment' : 'user';
    setCameraFacing(nextFacing);
    if (streamActive) {
      startCamera(nextFacing);
    }
  };

  const normalizePhotoFile = (file: File): Promise<string> => {
    return new Promise((resolve, reject) => {
      const objUrl = URL.createObjectURL(file);
      const img = new window.Image();
      img.onload = () => {
        try {
          const maxEdge = 1280;
          const natW = img.naturalWidth || img.width || 640;
          const natH = img.naturalHeight || img.height || 480;
          const scale = Math.min(1, maxEdge / Math.max(natW, natH));
          const targetW = Math.max(120, Math.round(natW * scale));
          const targetH = Math.max(120, Math.round(natH * scale));
          const cvs = document.createElement('canvas');
          cvs.width = targetW;
          cvs.height = targetH;
          const ctx = cvs.getContext('2d');
          if (!ctx) throw new Error('Canvas unavailable');
          ctx.fillStyle = '#ffffff';
          ctx.fillRect(0, 0, targetW, targetH);
          ctx.drawImage(img, 0, 0, targetW, targetH);
          URL.revokeObjectURL(objUrl);
          resolve(cvs.toDataURL('image/jpeg', 0.92));
        } catch (err) {
          URL.revokeObjectURL(objUrl);
          reject(err);
        }
      };
      img.onerror = () => {
        URL.revokeObjectURL(objUrl);
        const reader = new FileReader();
        reader.onload = () => {
          if (typeof reader.result === 'string') resolve(reader.result);
          else reject(new Error('Could not read image file'));
        };
        reader.onerror = () => reject(new Error('Failed to read selected photo'));
        reader.readAsDataURL(file);
      };
      img.src = objUrl;
    });
  };

  const handleSelfieUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try {
      const normalizedDataUrl = await normalizePhotoFile(file);
      setCapturedImage(normalizedDataUrl);
      stopCamera();
      setStatus('idle');
      setErrorMessage(null);
    } catch {
      showEnrollError("Could not decode selected photo. Please choose a clear JPG or PNG image.");
    }
  };

  const capturePhoto = () => {
    if (videoRef.current && canvasRef.current) {
      if (!videoRef.current.videoWidth || !videoRef.current.videoHeight) {
        showEnrollError("Camera frame is still initializing. Wait a moment and try again.");
        return;
      }
      const context = canvasRef.current.getContext('2d');
      if (context) {
        canvasRef.current.width = videoRef.current.videoWidth;
        canvasRef.current.height = videoRef.current.videoHeight;
        context.drawImage(videoRef.current, 0, 0);
        const imageData = canvasRef.current.toDataURL('image/jpeg', 0.92);
        setCapturedImage(imageData);
        stopCamera();
      }
    }
  };

  const resetCapture = () => {
    setCapturedImage(null);
    setStatus('idle');
    setErrorMessage(null);
    if (typeof window !== 'undefined' && window.isSecureContext && typeof navigator !== 'undefined' && typeof navigator.mediaDevices?.getUserMedia === 'function') {
      startCamera();
    }
  };

  const handleSendOtp = async () => {
    if (!formData.email || !formData.email.includes('@')) {
      showEnrollError("Please enter a valid official email address first.");
      return;
    }
    try {
      setIsSendingOtp(true);
      setOtpMessage(null);
      setStatus('idle');
      setErrorMessage(null);
      const res = await fetch(`${API_BASE_URL}/auth/send-otp`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'ngrok-skip-browser-warning': 'true' },
        body: JSON.stringify({ email: formData.email.trim(), purpose: 'registration' })
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || (data.delivery_status && data.delivery_status !== 'sent' && !data.otp)) {
        setOtpSent(false);
        setOtpMessage(null);
        throw new Error(data.detail || data.error || data.message || "Email OTP could not be delivered. Please contact admin to verify SMTP/email configuration.");
      }
      setOtpSent(true);
      if (data.otp) setOtp(data.otp);
      setOtpMessage(`${data.message || `Verification code sent to ${formData.email}.`} Check your Inbox or Spam/Promotions folder.`);
    } catch (err) {
      showEnrollError((err as Error).message || "Failed to send OTP.");
    } finally {
      setIsSendingOtp(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!capturedImage) {
      showEnrollError("Please capture or upload your face photo before submitting.");
      return;
    }

    setIsSubmitting(true);
    setStatus('idle');
    setErrorMessage(null);
    setIsDuplicate(false);

    if (!formData.email?.trim() || !otp.trim()) {
      showEnrollError("A valid email address and its 6-digit verification code (OTP) are required to complete enrollment.");
      setIsSubmitting(false);
      return;
    }

    if (formData.password && formData.password.length < 8) {
      showEnrollError("Password must be at least 8 characters long.");
      setIsSubmitting(false);
      return;
    }

    if (formData.password && formData.password !== formData.confirmPassword) {
      showEnrollError("Passwords do not match. Please verify.");
      setIsSubmitting(false);
      return;
    }

    try {
      const res = await fetch(capturedImage);
      const blob = await res.blob();

      const form = new FormData();
      form.append('full_name', formData.fullName.trim());
      form.append('roll_number', formData.rollNumber.trim().toUpperCase());
      form.append('branch', formData.branch);
      form.append('semester', formData.semester);
      form.append('section', formData.section);
      if (formData.email?.trim()) form.append('email', formData.email.trim().toLowerCase());
      if (otp.trim()) form.append('otp', otp.trim());
      if (formData.password?.trim()) form.append('password', formData.password.trim());
      form.append('biometric_consent', 'true');
      form.append('selfie', blob, 'selfie.jpg');

      const response = await fetch(`${API_BASE_URL}/students/register`, {
        method: 'POST',
        headers: { 'ngrok-skip-browser-warning': 'true' },
        body: form,
      });

      if (!response.ok) {
        const errData = await response.json().catch(() => ({ detail: "Registration failed." }));
        const detailMsg = errData.detail || "Registration failed. Ensure face is clearly visible.";
        if (detailMsg.toLowerCase().includes('already registered')) {
          setIsDuplicate(true);
        }
        throw new Error(detailMsg);
      }

      const genPassword = response.headers.get('X-Generated-Password') || response.headers.get('x-generated-password');
      if (genPassword) {
        setGeneratedPassword(genPassword);
      }

      const createdStudent = await response.json();

      // Store student details locally for instant seamless experience
      if (typeof window !== 'undefined') {
        localStorage.setItem('student_name', createdStudent.full_name || formData.fullName);
        localStorage.setItem('student_roll', createdStudent.roll_number || formData.rollNumber);
        localStorage.setItem('student_branch', createdStudent.branch || formData.branch);
        if (formData.email?.trim()) localStorage.setItem('student_email', formData.email.trim().toLowerCase());
      }

      // Auto-authenticate student so they can navigate directly to the dashboard
      try {
        const loginIdentifier = formData.email?.trim().toLowerCase() || formData.rollNumber.trim().toUpperCase();
        const loginPwd = formData.password?.trim() || genPassword || '';
        if (loginPwd) {
          const loginRes = await fetch(`${API_BASE_URL}/api/auth/login`, {
            method: 'POST',
            credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: loginIdentifier, password: loginPwd })
          });
          if (loginRes.ok) {
            const loginData = await loginRes.json();
            if (typeof window !== 'undefined') {
              localStorage.setItem('student_token', loginData.access_token);
            }
          }
        }
      } catch {
        // Graceful fallback
      }

      setStatus('success');
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent('campus-notification', {
          detail: {
            type: 'enrollment_alert',
            title: 'Face Recognition Active',
            detail: `Face recognition registered for ${formData.fullName || 'Student'} (${formData.rollNumber.toUpperCase()}) in ${formData.branch} (Sem ${formData.semester})`,
            time: 'Just now',
            badge: 'Active'
          }
        }));
      }
    } catch (err) {
      setStatus('error');
      setErrorMessage((err as Error).message || 'Could not process your face photo. Please try again in good light.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <AppleDeluxeShell studentName={formData.fullName || 'Student'} rollNumber={formData.rollNumber || ''}>
      <div className="w-full space-y-6">
        <div className="text-center space-y-2">
          <div className="inline-flex items-center space-x-2 px-3 py-1 rounded-full bg-stone-200/70 border border-stone-300/60 text-stone-800 text-xs font-semibold">
            <ScanFace className="h-3.5 w-3.5 text-stone-700" />
            <span>Face Registration</span>
          </div>
          <h1 className="text-3xl font-bold text-stone-900 tracking-tight">Student Face Enrollment</h1>
          <p className="text-xs text-stone-500 max-w-xl mx-auto">
            Self-register directly into the college database. Categorized automatically by department, semester, and section.
          </p>
        </div>

        {status === 'success' ? (
          <motion.div
            className="rounded-[2.5rem] bg-white/80 border border-stone-200/80 p-10 text-center space-y-6 backdrop-blur-xl shadow-sm"
          >
            <div className="h-16 w-16 rounded-full bg-emerald-50 border border-emerald-200 flex items-center justify-center mx-auto text-emerald-600">
              <CheckCircle2 className="h-8 w-8" />
            </div>
            <div className="space-y-1.5">
              <h2 className="text-xl font-bold text-stone-900">Enrollment Successfully Completed!</h2>
              <p className="text-stone-500 text-xs max-w-md mx-auto">
                Your biometric face profile for <strong>{formData.rollNumber.toUpperCase()}</strong> is directly registered in the database under <strong>{formData.branch} (Semester {formData.semester} - Section {formData.section})</strong>.
              </p>
            </div>

            {/* Credentials Card */}
            <div className="max-w-md mx-auto p-4 rounded-2xl bg-stone-50 border border-stone-200/80 text-left space-y-2.5">
              <div className="text-[11px] font-bold text-stone-600 uppercase tracking-wider">Your Official Login Credentials</div>
              <div className="flex justify-between text-xs text-stone-600">
                <span>Full Name:</span>
                <span className="font-semibold text-stone-900">{formData.fullName}</span>
              </div>
              <div className="flex justify-between text-xs text-stone-600">
                <span>Roll Number / ID:</span>
                <span className="font-mono font-bold text-stone-900">{formData.rollNumber.toUpperCase()}</span>
              </div>
              <div className="flex justify-between text-xs text-stone-600">
                <span>Department & Class:</span>
                <span className="font-semibold text-stone-800">{formData.branch} (Sem {formData.semester}, Sec {formData.section})</span>
              </div>
              <div className="flex justify-between items-center text-xs text-stone-600">
                <span>Account Login Password:</span>
                <span className="font-mono font-bold text-amber-900 bg-amber-50 px-2.5 py-0.5 rounded-lg border border-amber-200">
                  {generatedPassword || formData.password || 'Set on login'}
                </span>
              </div>
              {generatedPassword && (
                <p className="text-[11px] text-amber-800 bg-amber-50/60 p-2 rounded-xl border border-amber-200/60">
                  Please save this password securely. You can use it with your roll number (<strong>{formData.rollNumber.toUpperCase()}</strong>) to log in.
                </p>
              )}
            </div>

            <div className="pt-2 flex justify-center gap-4">
              <Link
                href="/dashboard"
                className="px-6 py-3 rounded-2xl bg-stone-900 hover:bg-stone-800 text-white font-medium text-xs shadow-sm transition flex items-center space-x-2"
              >
                <span>Go to Attendance Dashboard</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </motion.div>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 items-start">
            {/* Form Column */}
            <div className="rounded-3xl bg-white/80 border border-stone-200/80 p-8 backdrop-blur-xl space-y-6 shadow-sm">
              <h2 className="text-base font-bold text-stone-900 flex items-center space-x-2">
                <User className="h-4 w-4 text-stone-700" />
                <span>Academic Details</span>
              </h2>

              {status === 'error' && (
                <div className="p-4 rounded-2xl bg-rose-50 border border-rose-200 text-rose-900 text-xs space-y-2">
                  <div className="flex items-start space-x-3">
                    <AlertCircle className="h-5 w-5 text-rose-600 shrink-0 mt-0.5" />
                    <div className="space-y-1">
                      <p className="font-semibold text-rose-950">Registration Notice</p>
                      <p className="text-rose-800 leading-relaxed">{errorMessage}</p>
                    </div>
                  </div>
                  {isDuplicate && (
                    <div className="pt-2 border-t border-rose-200/60 flex items-center justify-between">
                      <span className="text-[11px] text-rose-700">Already have an institutional account?</span>
                      <Link
                        href="/login"
                        className="px-3 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-semibold text-[11px] transition inline-flex items-center space-x-1.5 shadow-xs"
                      >
                        <LogIn className="h-3 w-3" />
                        <span>Sign In Now</span>
                      </Link>
                    </div>
                  )}
                </div>
              )}

              <form onSubmit={handleSubmit} id="enroll-form" className="space-y-4">
                <div>
                  <label className="block text-xs font-semibold text-stone-600 mb-2">
                    Full Name
                  </label>
                  <input
                    type="text"
                    name="fullName"
                    id="fullName"
                    autoComplete="name"
                    required
                    placeholder="e.g. Student Full Name"
                    value={formData.fullName}
                    onChange={handleInputChange}
                    className="w-full px-4 py-2.5 rounded-2xl bg-stone-50/80 border border-stone-200/80 text-stone-900 text-xs font-medium placeholder-stone-400 focus:outline-none focus:bg-white focus:border-stone-400 transition"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-stone-600 mb-2">
                    University Roll Number
                  </label>
                  <input
                    type="text"
                    name="rollNumber"
                    id="rollNumber"
                    autoComplete="username"
                    required
                    placeholder="e.g. University Roll Number"
                    value={formData.rollNumber}
                    onChange={handleInputChange}
                    className="w-full px-4 py-2.5 rounded-2xl bg-stone-50/80 border border-stone-200/80 text-stone-900 text-xs font-medium placeholder-stone-400 focus:outline-none focus:bg-white focus:border-stone-400 transition font-mono uppercase"
                  />
                </div>

                {/* Department / Branch */}
                <div>
                  <label className="block text-xs font-semibold text-stone-600 mb-2">
                    Department / Branch
                  </label>
                  <AppleSelect
                    value={formData.branch}
                    onChange={(val) => setFormData(prev => ({ ...prev, branch: val }))}
                    options={availableBranches.map((b) => ({
                      value: b,
                      label: b,
                      badge: b.split(' ').map((w) => w[0]).join('').slice(0, 3).toUpperCase()
                    }))}
                  />
                </div>

                {/* Semester & Section */}
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-stone-600 mb-2">
                      Class / Semester
                    </label>
                    <AppleSelect
                      value={formData.semester}
                      onChange={(val) => setFormData(prev => ({ ...prev, semester: val }))}
                      options={availableSemesters.map((s) => ({
                        value: String(s),
                        label: `Semester ${s}`,
                        badge: `Sem ${s}`
                      }))}
                    />
                  </div>
                  <div>
                    <div className="flex justify-between items-center mb-2">
                      <label className="block text-xs font-semibold text-stone-600">
                        Section
                      </label>
                      <button
                        type="button"
                        onClick={() => {
                          const next = !isCustomSection;
                          setIsCustomSection(next);
                          if (next) setFormData(prev => ({ ...prev, section: '' }));
                          else setFormData(prev => ({ ...prev, section: availableSections[0] || 'A' }));
                        }}
                        className="text-[11px] font-semibold text-stone-500 hover:text-stone-900 transition"
                      >
                        {isCustomSection ? '← Choose from List' : '+ Custom Section'}
                      </button>
                    </div>
                    {isCustomSection ? (
                      <input
                        type="text"
                        placeholder="e.g. D, E, F or Batch 1"
                        value={formData.section}
                        onChange={(e) => setFormData(prev => ({ ...prev, section: e.target.value.toUpperCase() }))}
                        className="w-full px-4 py-2.5 rounded-2xl bg-stone-50/80 border border-stone-200/80 text-stone-900 text-xs font-semibold focus:outline-none focus:bg-white focus:border-stone-400 transition"
                      />
                    ) : (
                      <AppleSelect
                        value={formData.section}
                        onChange={(val) => setFormData(prev => ({ ...prev, section: val }))}
                        options={availableSections.map((sec) => ({
                          value: sec,
                          label: `Section ${sec}`,
                          badge: `Sec ${sec}`
                        }))}
                      />
                    )}
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-stone-600 mb-2">
                    Student Email (Optional — Verify via OTP if provided)
                  </label>
                  <input
                    type="email"
                    name="email"
                    id="email"
                    autoComplete="email"
                    placeholder="e.g. student@university.edu (or leave blank)"
                    value={formData.email}
                    onChange={handleInputChange}
                    className="w-full px-4 py-2.5 rounded-2xl bg-stone-50/80 border border-stone-200/80 text-stone-900 text-xs font-medium placeholder-stone-400 focus:outline-none focus:bg-white focus:border-stone-400 transition mb-2"
                  />
                  {formData.email.trim().includes('@') && (
                    <>
                      <div className="flex items-center gap-2 mb-3">
                        <button
                          type="button"
                          onClick={handleSendOtp}
                          disabled={isSendingOtp || !formData.email}
                          className="px-3.5 py-1.5 rounded-xl bg-stone-900 hover:bg-stone-800 disabled:opacity-50 text-white text-xs font-semibold transition"
                        >
                          {isSendingOtp ? 'Sending OTP...' : otpSent ? 'Resend OTP' : 'Send Verification OTP'}
                        </button>
                        {otpSent && <span className="text-[11px] text-emerald-600 font-medium">OTP Sent to inbox!</span>}
                      </div>
                      {otpMessage && (
                        <p className="text-[11px] text-emerald-700 bg-emerald-50 p-2 rounded-xl border border-emerald-200 mb-2">
                          {otpMessage}
                        </p>
                      )}
                      <div className="p-3 rounded-2xl bg-stone-100/70 border border-stone-200/70">
                        <label className="block text-[11px] font-semibold text-stone-700 mb-1">
                          Enter 6-Digit Email OTP Code <span className="text-emerald-600">*</span>
                        </label>
                        <input
                          type="text"
                          maxLength={6}
                          placeholder="e.g. 123456"
                          value={otp}
                          onChange={(e) => setOtp(e.target.value.trim())}
                          className="w-full px-4 py-2 rounded-xl bg-white border border-stone-200 text-stone-900 text-xs font-mono tracking-widest text-center font-bold placeholder-stone-300 focus:outline-none focus:border-emerald-500 transition"
                        />
                      </div>
                    </>
                  )}
                </div>

                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-semibold text-stone-600 mb-2">
                      Create Password
                    </label>
                    <input
                      type="password"
                      name="password"
                      id="password"
                      autoComplete="new-password"
                      placeholder="Custom login password"
                      value={formData.password}
                      onChange={handleInputChange}
                      className="w-full px-4 py-2.5 rounded-2xl bg-stone-50/80 border border-stone-200/80 text-stone-900 text-xs font-medium placeholder-stone-400 focus:outline-none focus:bg-white focus:border-stone-400 transition"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-stone-600 mb-2">
                      Confirm Password
                    </label>
                    <input
                      type="password"
                      name="confirmPassword"
                      id="confirmPassword"
                      autoComplete="new-password"
                      placeholder="Re-enter password"
                      value={formData.confirmPassword}
                      onChange={handleInputChange}
                      className="w-full px-4 py-2.5 rounded-2xl bg-stone-50/80 border border-stone-200/80 text-stone-900 text-xs font-medium placeholder-stone-400 focus:outline-none focus:bg-white focus:border-stone-400 transition"
                    />
                  </div>
                </div>
              </form>
            </div>

            {/* Camera Viewfinder Column */}
            <div className="rounded-3xl bg-white/80 border border-stone-200/80 p-5 sm:p-8 backdrop-blur-xl space-y-5 shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-base font-bold text-stone-900 flex items-center space-x-2">
                  <Camera className="h-4 w-4 text-stone-700" />
                  <span>Facial Biometric Viewport</span>
                </h2>
                {streamActive && (
                  <button
                    type="button"
                    onClick={toggleCameraFacing}
                    className="inline-flex items-center space-x-1.5 px-3 py-1.5 rounded-full bg-stone-100 hover:bg-stone-200 text-stone-800 text-[11px] font-bold border border-stone-200 transition cursor-pointer"
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    <span>Flip Cam</span>
                  </button>
                )}
              </div>

              <div className="landscape-cam-split">
                <div className="landscape-cam-box relative aspect-[4/3] sm:aspect-video rounded-3xl bg-stone-900 overflow-hidden border border-stone-800 flex items-center justify-center">
                  {capturedImage ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={capturedImage} alt="Captured" className="w-full h-full object-cover" />
                  ) : (
                    <>
                      <video
                        ref={videoRef}
                        autoPlay
                        playsInline
                        muted
                        className={`w-full h-full object-cover ${cameraFacing === 'user' ? 'scale-x-[-1]' : ''} ${streamActive ? 'block' : 'hidden'}`}
                      />
                      {!streamActive && (
                        <div className="text-center p-6 space-y-2.5">
                          <ScanFace className="h-10 w-10 text-stone-500 mx-auto" />
                          <p className="text-xs text-stone-400">Start live HD camera, or upload a clear well-lit photo from your gallery.</p>
                        </div>
                      )}
                      {streamActive && (
                        <>
                          {liveQuality && (
                            <div className={`absolute top-3 left-3 z-20 px-2.5 py-1 rounded-full text-[10px] font-bold backdrop-blur-md border ${liveQuality.tone === 'emerald'
                              ? 'bg-emerald-950/75 text-emerald-300 border-emerald-400/40'
                              : liveQuality.tone === 'amber'
                                ? 'bg-amber-950/80 text-amber-300 border-amber-400/40'
                                : 'bg-rose-950/80 text-rose-300 border-rose-400/40'
                              }`}>
                              {liveQuality.label}
                            </div>
                          )}
                          <div className="absolute inset-0 pointer-events-none flex items-center justify-center">
                            <div className="w-40 h-52 border-2 border-dashed border-emerald-400/90 rounded-[45px] animate-pulse" />
                          </div>
                        </>
                      )}
                    </>
                  )}
                </div>

                <div className="space-y-2.5">
                  <canvas ref={canvasRef} className="hidden" />

                  <div className="flex flex-wrap gap-2">
                    {!streamActive && !capturedImage && (
                      <>
                        <button
                          type="button"
                          onClick={() => startCamera()}
                          className="flex-1 min-w-[125px] py-2.5 px-3.5 rounded-2xl font-bold text-xs bg-stone-900 hover:bg-stone-800 text-white transition flex items-center justify-center space-x-1.5 shadow-xs cursor-pointer"
                        >
                          <Camera className="h-4 w-4" />
                          <span>Live Camera</span>
                        </button>
                        <label className="flex-1 min-w-[125px] py-2.5 px-3.5 rounded-2xl font-bold text-xs bg-stone-100 hover:bg-stone-200 text-stone-800 transition flex items-center justify-center space-x-1.5 border border-stone-200/80 shadow-xs cursor-pointer">
                          <ImageIcon className="h-4 w-4" />
                          <span>From Gallery</span>
                          <input type="file" accept="image/*" onChange={handleSelfieUpload} className="sr-only" />
                        </label>
                        <label className="flex-1 min-w-[125px] py-2.5 px-3.5 rounded-2xl font-bold text-xs bg-stone-100 hover:bg-stone-200 text-stone-800 transition flex items-center justify-center space-x-1.5 border border-stone-200/80 shadow-xs cursor-pointer">
                          <Upload className="h-4 w-4" />
                          <span>Phone Camera</span>
                          <input type="file" accept="image/*" capture="user" onChange={handleSelfieUpload} className="sr-only" />
                        </label>
                      </>
                    )}

                    {streamActive && (
                      <>
                        <button
                          type="button"
                          onClick={capturePhoto}
                          className="flex-1 py-2.5 px-4 rounded-2xl font-bold text-xs bg-stone-900 hover:bg-stone-800 text-white shadow-sm transition flex items-center justify-center space-x-2 cursor-pointer"
                        >
                          <ScanFace className="h-4 w-4" />
                          <span>Capture Photo</span>
                        </button>
                        <label className="py-2.5 px-3.5 rounded-2xl font-bold text-xs bg-stone-100 hover:bg-stone-200 text-stone-800 border border-stone-200 transition flex items-center justify-center space-x-1.5 cursor-pointer">
                          <ImageIcon className="h-4 w-4" />
                          <span>Gallery</span>
                          <input type="file" accept="image/*" onChange={handleSelfieUpload} className="sr-only" />
                        </label>
                      </>
                    )}

                    {capturedImage && (
                      <button
                        type="button"
                        onClick={resetCapture}
                        className="w-full py-2.5 px-4 rounded-2xl font-bold text-xs bg-stone-100 hover:bg-stone-200 text-stone-800 transition flex items-center justify-center space-x-2 border border-stone-200/80 shadow-xs cursor-pointer"
                      >
                        <RefreshCw className="h-4 w-4" />
                        <span>Retake / Pick Another Photo</span>
                      </button>
                    )}
                  </div>

                  <button
                    type="submit"
                    form="enroll-form"
                    disabled={isSubmitting || !capturedImage}
                    className="w-full py-3 px-4 rounded-2xl font-semibold text-xs bg-stone-900 hover:bg-stone-800 text-white shadow-sm transition duration-200 flex items-center justify-center space-x-2 disabled:opacity-50 cursor-pointer"
                  >
                    <ShieldCheck className="h-4 w-4" />
                    <span>{isSubmitting ? 'Verifying Liveness & Saving to Database...' : 'Register Directly into College Database'}</span>
                  </button>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </AppleDeluxeShell >
  );
}
