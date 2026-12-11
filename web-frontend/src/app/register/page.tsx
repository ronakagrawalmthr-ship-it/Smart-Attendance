'use client';

import AppleSelect from '@/components/AppleSelect';
import React, { useState, useRef } from 'react';
import Link from 'next/link';
import { Camera, Upload, Image as ImageIcon, RotateCcw, User, CheckCircle, AlertCircle, ArrowLeft, ScanFace, Sparkles, ShieldCheck } from 'lucide-react';
import { motion } from 'framer-motion';
import { API_BASE_URL } from '@/lib/api';

export default function RegisterStudent() {
  const [formData, setFormData] = useState({
    fullName: '',
    rollNumber: '',
    email: '',
    password: '',
    confirmPassword: '',
    branch: '',
    semester: '',
    section: '',
  });

  const [capturedImage, setCapturedImage] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [status, setStatus] = useState<'idle' | 'success' | 'error'>('idle');
  const [otp, setOtp] = useState('');
  const [otpSent, setOtpSent] = useState(false);
  const [isSendingOtp, setIsSendingOtp] = useState(false);
  const [otpMessage, setOtpMessage] = useState<string | null>(null);

  const [availableBranches, setAvailableBranches] = useState<string[]>([]);
  const [availableSemesters, setAvailableSemesters] = useState<number[]>([1, 2, 3, 4, 5, 6, 7, 8]);
  const [branchPrograms, setBranchPrograms] = useState<Record<string, any>>({});

  React.useEffect(() => {
    fetch(`${API_BASE_URL}/attendance/departments-meta`)
      .then(res => res.ok ? res.json() : null)
      .then(data => {
        if (data) {
          if (Array.isArray(data.branches) && data.branches.length > 0) {
            setAvailableBranches(data.branches);
          }
          if (Array.isArray(data.semesters) && data.semesters.length > 0) {
            setAvailableSemesters(data.semesters);
          }
          if (data.branch_programs && typeof data.branch_programs === 'object') {
            setBranchPrograms(data.branch_programs);
          }
        }
      })
      .catch(() => { });
  }, []);

  // Dynamic semester adaptation based on degree course
  React.useEffect(() => {
    if (!formData.branch) return;
    const bp = branchPrograms[formData.branch];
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
  }, [formData.branch, branchPrograms]);

  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [streamActive, setStreamActive] = useState(false);
  const [cameraFacing, setCameraFacing] = useState<'user' | 'environment'>('user');
  const [liveQuality, setLiveQuality] = useState<{ label: string; tone: 'emerald' | 'amber' | 'rose' } | null>(null);

  React.useEffect(() => {
    if (!streamActive || capturedImage) {
      setLiveQuality(null);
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

  React.useEffect(() => {
    return () => {
      if (videoRef.current && videoRef.current.srcObject) {
        const s = videoRef.current.srcObject as MediaStream;
        s.getTracks().forEach(track => track.stop());
      }
    };
  }, []);

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    setFormData({ ...formData, [e.target.name]: e.target.value });
  };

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
      setStatus('error');
      setErrorMessage("Live webcam requires HTTPS or localhost. On HTTP LAN, tap 'Upload from Gallery' or 'Phone Camera' below.");
      return;
    }
    if (typeof navigator === 'undefined' || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setStatus('error');
      setErrorMessage("Live camera API unavailable in this browser. Use 'Upload from Gallery' below.");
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
      console.error("Error accessing camera:", err);
      setStatus('error');
      setErrorMessage("Could not access live camera. Grant permission or use 'Upload from Gallery' / 'Phone Camera' below.");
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

  const handlePhotoUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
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
      setStatus('error');
      setErrorMessage("Could not process selected photo. Please try a clear JPG or PNG image.");
    }
  };

  const capturePhoto = () => {
    if (videoRef.current && canvasRef.current) {
      if (!videoRef.current.videoWidth || !videoRef.current.videoHeight) {
        setStatus('error');
        setErrorMessage("Camera frame is still loading. Please wait a second and tap capture again.");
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

  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleSendOtp = async () => {
    if (!formData.email || !formData.email.includes('@')) {
      setStatus('error');
      setErrorMessage('Please enter a valid email address first.');
      return;
    }
    try {
      setIsSendingOtp(true);
      setOtpMessage(null);
      setErrorMessage(null);
      const res = await fetch(`${API_BASE_URL}/auth/send-otp`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: formData.email.trim(), purpose: 'registration' })
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || (data.delivery_status && data.delivery_status !== 'sent' && !data.otp)) {
        setOtpSent(false);
        setOtpMessage(null);
        throw new Error(data.detail || data.error || data.message || 'Could not send verification code. Please check email configuration.');
        throw new Error(data.detail || data.error || data.message || 'Could not send verification code. Please check email configuration.');
      }
      setOtpSent(true);
      if (data.otp) setOtp(data.otp);
      setOtpMessage(`${data.message || `Verification code sent to ${formData.email}.`} Check your Inbox or Spam/Promotions folder.`);
    } catch (err: any) {
      setStatus('error');
      setErrorMessage(err.message || 'Could not send verification code.');
    } finally {
      setIsSendingOtp(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!formData.branch || !formData.semester) {
      setStatus('error');
      setErrorMessage("Please select your branch and semester before submitting.");
      return;
    }
    if (!capturedImage) {
      setStatus('error');
      setErrorMessage("Please take a live selfie or upload a clear photo from your gallery before submitting.");
      return;
    }

    setIsSubmitting(true);
    setStatus('idle');
    setErrorMessage(null);

    if (!formData.email?.trim() || !otp.trim()) {
      setStatus('error');
      setErrorMessage("A valid email address and its 6-digit verification code (OTP) are required to register.");
      setIsSubmitting(false);
      return;
    }

      if (formData.password && formData.password.length < 8) {
        setStatus('error');
        setErrorMessage("Password must be at least 8 characters long.");
        setIsSubmitting(false);
        return;
      }

      if (formData.password && formData.password !== formData.confirmPassword) {
        setStatus('error');
        setErrorMessage("Passwords do not match. Please check.");
        setIsSubmitting(false);
        return;
      }

      try {
        // Convert captured or normalized gallery image DataURL directly to JPEG Blob
        const imgRes = await fetch(capturedImage);
        const blob = await imgRes.blob();

        if (!blob || blob.size === 0) throw new Error("Could not process image payload.");

        const formDataPayload = new FormData();
        formDataPayload.append('full_name', formData.fullName.trim());
        formDataPayload.append('roll_number', formData.rollNumber.trim().toUpperCase());
        formDataPayload.append('branch', formData.branch);
        formDataPayload.append('semester', formData.semester);
        formDataPayload.append('section', formData.section);
        if (formData.email?.trim()) {
          formDataPayload.append('email', formData.email.trim().toLowerCase());
          formDataPayload.append('otp', otp.trim());
        }
        if (formData.password?.trim()) formDataPayload.append('password', formData.password.trim());
        formDataPayload.append('biometric_consent', 'true');
        formDataPayload.append('selfie', blob, 'selfie.jpg');

        const response = await fetch(`${API_BASE_URL}/students/register`, {
          method: 'POST',
          body: formDataPayload,
        });

        const resData = await response.json();

        if (!response.ok) {
          throw new Error(resData.detail || resData.error || 'Registration failed');
        }

        setStatus('success');
      } catch (err: any) {
        console.error("Registration error:", err);
        setStatus('error');
        setErrorMessage(err.message || 'Failed to complete registration.');
      } finally {
        setIsSubmitting(false);
      }
    };

    return (
      <div className="min-h-[100dvh] bg-[#FAF7F2] text-stone-900 py-6 sm:py-10 px-4 sm:px-6 lg:px-8 font-sans selection:bg-stone-200 selection:text-stone-900 antialiased pl-[env(safe-area-inset-left)] pr-[env(safe-area-inset-right)]">
        {/* Top Dynamic Island Pill */}
        <div className="flex justify-center mb-6">
          <div className="bg-stone-900/90 text-white px-5 py-2 rounded-full text-xs font-semibold shadow-md flex items-center space-x-2.5 backdrop-blur-md border border-stone-800">
            <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse"></span>
            <span>Biometric Enrollment • Secure Face Recognition</span>
          </div>
        </div>

        <div className="max-w-4xl mx-auto">
          <div className="mb-6 flex items-center justify-between">
            <Link
              href="/"
              className="inline-flex items-center space-x-1.5 text-xs font-semibold text-stone-600 hover:text-stone-900 bg-white border border-stone-200 px-3.5 py-2 rounded-2xl shadow-sm transition"
            >
              <ArrowLeft className="h-4 w-4" />
              <span>Back to Portal Launchpad</span>
            </Link>
            <div className="flex items-center space-x-2 text-xs text-stone-500 font-medium">
              <ShieldCheck className="h-4 w-4 text-emerald-600" />
              <span>Zero Raw Image Storage Policy</span>
            </div>
          </div>

          <motion.div


            className="text-center mb-10"
          >
            <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight text-stone-900">
              Student Face Registration
            </h1>
            <p className="mt-2 text-sm text-stone-600 max-w-lg mx-auto leading-relaxed">
              Register once with your webcam so classroom attendance takes just seconds.
            </p>
          </motion.div>

          <div className="bg-white/90 border border-stone-200/80 rounded-3xl shadow-sm overflow-x-clip flex flex-col md:flex-row backdrop-blur-xl">

            {/* Form Section */}
            <div className="flex-1 p-5 sm:p-8 lg:p-10">
              <h2 className="text-xl font-bold mb-6 flex items-center text-stone-900">
                <User className="mr-3 text-stone-700 h-5 w-5" /> Academic Identity Details
              </h2>
              <form onSubmit={handleSubmit} className="space-y-4">
                <div>
                  <label className="block text-xs font-bold uppercase tracking-wider text-stone-500 mb-1">Full Legal Name</label>
                  <input required type="text" name="fullName" value={formData.fullName} onChange={handleInputChange} className="w-full px-4 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-sm focus:outline-none focus:border-stone-400 focus:bg-white transition" placeholder="e.g. Student Full Name" />
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-bold uppercase tracking-wider text-stone-500 mb-1">Roll Number</label>
                    <input required type="text" name="rollNumber" value={formData.rollNumber} onChange={handleInputChange} className="w-full px-4 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-sm focus:outline-none focus:border-stone-400 focus:bg-white transition" placeholder="e.g. University Roll Number" />
                  </div>
                  <div>
                    <label className="block text-xs font-bold uppercase tracking-wider text-stone-500 mb-1">Semester</label>
                    <AppleSelect
                      value={formData.semester}
                      onChange={(val) => setFormData(prev => ({ ...prev, semester: val }))}
                      placeholder="Select Semester"
                      options={availableSemesters.map(s => ({
                        value: String(s),
                        label: `Semester ${s}`,
                        badge: `Sem ${s}`
                      }))}
                    />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-bold uppercase tracking-wider text-stone-500 mb-1">Branch</label>
                    <AppleSelect
                      value={formData.branch}
                      onChange={(val) => setFormData(prev => ({ ...prev, branch: val }))}
                      placeholder="Select Branch"
                      options={availableBranches.map(b => ({
                        value: b,
                        label: b,
                        badge: b.split(' ').map(w => w[0]).join('').slice(0, 3).toUpperCase()
                      }))}
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-bold uppercase tracking-wider text-stone-500 mb-1">Section</label>
                    <input required type="text" name="section" value={formData.section} onChange={handleInputChange} className="w-full px-4 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-sm focus:outline-none focus:border-stone-400 focus:bg-white transition" placeholder="A" />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-bold uppercase tracking-wider text-stone-500 mb-1">Student Email (Optional)</label>
                  <div className="flex gap-2">
                    <input type="email" name="email" value={formData.email} onChange={handleInputChange} className="flex-1 px-4 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-sm focus:outline-none focus:border-stone-400 focus:bg-white transition" placeholder="student@university.edu" />
                    {formData.email.trim().includes('@') && (
                      <button
                        type="button"
                        onClick={handleSendOtp}
                        disabled={isSendingOtp}
                        className="px-3.5 py-2 rounded-2xl bg-stone-900 hover:bg-stone-800 disabled:opacity-50 text-white text-xs font-semibold transition whitespace-nowrap"
                      >
                        {isSendingOtp ? 'Sending...' : otpSent ? 'Resend Code' : 'Send Code'}
                      </button>
                    )}
                  </div>
                  {otpMessage && (
                    <p className="mt-1.5 text-[11px] text-emerald-700 bg-emerald-50 px-3 py-1.5 rounded-xl border border-emerald-200">{otpMessage}</p>
                  )}
                  {formData.email.trim().includes('@') && (
                    <input
                      type="text"
                      maxLength={6}
                      value={otp}
                      onChange={(e) => setOtp(e.target.value.trim())}
                      placeholder="Enter 6-digit email verification code"
                      className="mt-2 w-full px-4 py-2 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-xs font-mono tracking-widest focus:outline-none focus:border-stone-400 focus:bg-white transition"
                    />
                  )}
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-xs font-bold uppercase tracking-wider text-stone-500 mb-1">Create Password</label>
                    <input type="password" name="password" value={formData.password} onChange={handleInputChange} className="w-full px-4 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-sm focus:outline-none focus:border-stone-400 focus:bg-white transition" placeholder="Min 8 characters" />
                  </div>
                  <div>
                    <label className="block text-xs font-bold uppercase tracking-wider text-stone-500 mb-1">Confirm Password</label>
                    <input type="password" name="confirmPassword" value={formData.confirmPassword} onChange={handleInputChange} className="w-full px-4 py-2.5 rounded-2xl bg-stone-50 border border-stone-200 text-stone-900 text-sm focus:outline-none focus:border-stone-400 focus:bg-white transition" placeholder="Confirm password" />
                  </div>
                </div>

                <div className="pt-4">
                  <button
                    type="submit"
                    disabled={isSubmitting || !capturedImage}
                    className={`w-full flex justify-center py-3.5 px-4 rounded-2xl shadow-sm text-sm font-bold transition-all ${!capturedImage ? 'bg-stone-200 text-stone-400 cursor-not-allowed' : 'bg-stone-900 hover:bg-stone-800 text-white'}`}
                  >
                    {isSubmitting ? 'Saving Your Profile...' : 'Complete Registration'}
                  </button>
                </div>

                {status === 'success' && (
                  <motion.div className="mt-4 p-4 bg-emerald-50 border border-emerald-200 rounded-2xl flex items-center text-emerald-800 text-xs font-semibold">
                    <CheckCircle className="mr-2.5 h-5 w-5 text-emerald-600 flex-shrink-0" />
                    Registration complete! Your profile and face recognition are saved.
                  </motion.div>
                )}

                {status === 'error' && (
                  <motion.div className="mt-4 p-4 bg-rose-50 border border-rose-200 rounded-2xl flex items-center text-rose-800 text-xs font-semibold">
                    <AlertCircle className="mr-2.5 h-5 w-5 text-rose-600 flex-shrink-0" />
                    {errorMessage || 'Registration failed. Please check inputs and retry.'}
                  </motion.div>
                )}
              </form>
            </div>

            {/* Biometric Section */}
            <div className="flex-1 bg-stone-50/70 p-5 sm:p-8 lg:p-10 border-t md:border-t-0 md:border-l border-stone-200 flex flex-col justify-between">
              <div>
                <h2 className="text-xl font-bold mb-4 sm:mb-6 flex items-center text-stone-900">
                  <Camera className="mr-3 text-stone-700 h-5 w-5" /> Camera &amp; Photo Upload
                </h2>

                <div className="landscape-cam-split">
                  <div className="landscape-cam-box bg-stone-900 rounded-3xl overflow-hidden aspect-[4/3] flex items-center justify-center relative border border-stone-300 shadow-inner">

                    {!streamActive && !capturedImage && (
                      <div className="text-center p-5 bg-stone-100 w-full h-full flex flex-col items-center justify-center">
                        <div className="h-14 w-14 bg-white border border-stone-200 rounded-2xl flex items-center justify-center mb-3 text-stone-500 shadow-sm">
                          <User size={28} />
                        </div>
                        <p className="text-xs text-stone-500 mb-3 max-w-xs">Take a live HD selfie or pick a clear well-lit photo from your gallery.</p>
                      </div>
                    )}

                    <video
                      ref={videoRef}
                      autoPlay
                      playsInline
                      muted
                      className={`w-full h-full object-cover ${cameraFacing === 'user' ? 'scale-x-[-1]' : ''} ${!streamActive ? 'hidden' : 'block'}`}
                    />
                    <canvas ref={canvasRef} className="hidden" />

                    {capturedImage && (
                      <div className="absolute inset-0 z-10">
                        <img src={capturedImage} alt="Captured face" className="w-full h-full object-cover" />
                        <div className="absolute inset-0 bg-gradient-to-t from-black/70 via-transparent to-transparent flex items-end p-4">
                          <div className="w-full flex justify-between items-center">
                            <span className="text-emerald-400 font-bold flex items-center text-xs bg-stone-900/80 px-2.5 py-1 rounded-full border border-emerald-500/30">
                              <CheckCircle size={14} className="mr-1.5 text-emerald-400" /> Photo Ready
                            </span>
                            <button type="button" onClick={resetCapture} className="text-xs text-stone-900 bg-white hover:bg-stone-100 font-bold px-3 py-1.5 rounded-xl shadow-md transition cursor-pointer">
                              Retake
                            </button>
                          </div>
                        </div>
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
                        <button
                          type="button"
                          onClick={toggleCameraFacing}
                          title="Switch Front / Back Camera"
                          className="absolute top-3 right-3 z-20 px-2.5 py-1.5 rounded-full bg-stone-900/75 hover:bg-stone-900 text-white text-[11px] font-bold backdrop-blur-md border border-white/20 flex items-center space-x-1 transition cursor-pointer"
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          <span>Flip</span>
                        </button>
                        <div className="absolute bottom-4 left-0 right-0 flex justify-center z-10">
                          <button type="button" onClick={capturePhoto} title="Capture Photo" className="h-14 w-14 rounded-full bg-white border-4 border-stone-300 hover:scale-105 transition-transform shadow-lg shadow-black/50 cursor-pointer"></button>
                        </div>
                        <div className="absolute inset-0 pointer-events-none opacity-40 flex items-center justify-center">
                          <div className="w-44 h-56 border-2 border-dashed border-white/80 rounded-[45%]" />
                        </div>
                      </>
                    )}
                  </div>

                  {/* Action buttons work identically in Portrait & Landscape */}
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button
                      onClick={() => startCamera()}
                      type="button"
                      className="flex-1 min-w-[130px] inline-flex items-center justify-center px-3.5 py-2.5 bg-stone-900 hover:bg-stone-800 text-white rounded-2xl text-xs font-bold transition-all shadow-sm cursor-pointer"
                    >
                      <Camera size={15} className="mr-1.5" /> {streamActive ? 'Restart Cam' : 'Live Camera'}
                    </button>
                    <label className="flex-1 min-w-[130px] inline-flex items-center justify-center px-3.5 py-2.5 bg-white hover:bg-stone-100 text-stone-800 border border-stone-200 rounded-2xl text-xs font-bold transition-all shadow-sm cursor-pointer">
                      <ImageIcon size={15} className="mr-1.5" /> From Gallery
                      <input type="file" accept="image/*" onChange={handlePhotoUpload} className="sr-only" />
                    </label>
                    <label className="flex-1 min-w-[130px] inline-flex items-center justify-center px-3.5 py-2.5 bg-white hover:bg-stone-100 text-stone-800 border border-stone-200 rounded-2xl text-xs font-bold transition-all shadow-sm cursor-pointer">
                      <Upload size={15} className="mr-1.5" /> Phone Camera
                      <input type="file" accept="image/*" capture="user" onChange={handlePhotoUpload} className="sr-only" />
                    </label>
                  </div>
                </div>
              </div>

              <div className="mt-6 p-4 rounded-2xl bg-white border border-stone-200/80 shadow-sm">
                <div className="flex items-start">
                  <ShieldCheck className="text-emerald-600 mt-0.5 mr-2.5 flex-shrink-0" size={18} />
                  <p className="text-xs text-stone-600 leading-relaxed">
                    <strong className="text-stone-900">Your Privacy:</strong> Your selfie is converted into an encrypted face match pattern and the raw image is deleted right away.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }
