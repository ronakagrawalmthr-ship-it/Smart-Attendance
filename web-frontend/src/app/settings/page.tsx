'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  User,
  Lock,
  Camera,
  CheckCircle2,
  AlertCircle,
  ArrowLeft,
  RefreshCw,
  Save,
  BookOpen,
  KeyRound
} from 'lucide-react';
import { motion } from 'framer-motion';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';
import { getApiBaseUrl, authFetch, authFetchWithRetry, formatApiError } from '@/lib/api';

export default function TeacherSettingsPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Profile fields
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [department, setDepartment] = useState('');
  const [employeeId, setEmployeeId] = useState('');
  const [phone, setPhone] = useState('');

  // Password fields
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPasswords, setShowPasswords] = useState(false);

  // Preferences
  const [preferredCamera, setPreferredCamera] = useState('user');
  const [defaultDuration, setDefaultDuration] = useState('60');

  useEffect(() => {
    const token = typeof window !== 'undefined' ? (localStorage.getItem('teacher_token') || localStorage.getItem('token')) : null;
    if (!token) {
      router.replace('/login');
      return;
    }

    const loadProfile = async () => {
      try {
        setLoading(true);
        const savedCam = localStorage.getItem('teacher_preferred_camera');
        const savedDur = localStorage.getItem('teacher_default_duration');
        if (savedCam) setPreferredCamera(savedCam === 'front' ? 'user' : savedCam);
        if (savedDur) setDefaultDuration(savedDur);

        const res = await authFetchWithRetry(`${getApiBaseUrl()}/management/teacher/profile`, {}, { retries: 2, backoffMs: 350 });
        if (res.ok) {
          const data = await res.json();
          setFullName(data.full_name || localStorage.getItem('teacher_name') || '');
          setEmail(data.email || localStorage.getItem('teacher_email') || '');
          setDepartment(data.department || localStorage.getItem('teacher_department') || '');
          setEmployeeId(data.employee_id || '');
          setPhone(data.phone || '');
          if (data.preferred_camera) setPreferredCamera(data.preferred_camera === 'front' ? 'user' : data.preferred_camera);
          if (data.default_duration) setDefaultDuration(String(data.default_duration));
        } else {
          // Fallback to localStorage
          setFullName(localStorage.getItem('teacher_name') || 'Faculty Member');
          setEmail(localStorage.getItem('teacher_email') || '');
          setDepartment(localStorage.getItem('teacher_department') || 'Academic Faculty');
        }
      } catch {
        setFullName(localStorage.getItem('teacher_name') || 'Faculty Member');
        setEmail(localStorage.getItem('teacher_email') || '');
        setDepartment(localStorage.getItem('teacher_department') || 'Academic Faculty');
      } finally {
        setLoading(false);
      }
    };

    loadProfile();
  }, [router]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);

    // Validate password if changing
    if (newPassword || confirmPassword || currentPassword) {
      if (!currentPassword) {
        setErrorMessage('Current password is required to set a new password.');
        return;
      }
      if (newPassword !== confirmPassword) {
        setErrorMessage('New password and confirm password do not match.');
        return;
      }
      if (newPassword.length < 8) {
        setErrorMessage('New password must be at least 8 characters long.');
        return;
      }
    }

    try {
      setSaving(true);
      const payload: any = {
        phone: phone.trim(),
        preferred_camera: preferredCamera,
        default_duration: Number(defaultDuration) || 60
      };

      if (newPassword) {
        payload.current_password = currentPassword;
        payload.new_password = newPassword;
      }

      const res = await authFetch(`${getApiBaseUrl()}/management/teacher/profile`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Failed to update teacher settings.');
      }

      if (typeof window !== 'undefined') {
        localStorage.setItem('teacher_preferred_camera', preferredCamera);
        localStorage.setItem('teacher_default_duration', defaultDuration);
      }

      setSuccessMessage('Faculty profile and settings updated successfully!');
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setTimeout(() => setSuccessMessage(null), 4000);
    } catch (err) {
      setErrorMessage(formatApiError(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <AppleDeluxeShell facultyName={fullName || 'Faculty Member'}>
      <div className="w-full space-y-6 pt-4">

        {/* Navigation Breadcrumb */}
        <div className="flex items-center justify-between">
          <Link
            href="/teacher"
            className="inline-flex items-center space-x-2 text-xs font-semibold text-stone-600 hover:text-stone-900 bg-white border border-stone-200 px-3.5 py-2 rounded-2xl shadow-xs transition"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>Back to Attendance Console</span>
          </Link>
          <span className="text-xs font-semibold text-stone-500 bg-stone-100 border border-stone-200/80 px-3 py-1 rounded-full">
            Faculty Account Settings
          </span>
        </div>

        {/* Hero Header with proper clearance for notch */}
        <div className="rounded-[28px] border border-stone-200/80 bg-white p-6 sm:p-7 shadow-xs">
          <div className="flex items-start space-x-4">
            <div className="h-14 w-14 rounded-2xl bg-stone-900 flex items-center justify-center shadow-md text-white shrink-0">
              <User className="h-7 w-7" />
            </div>
            <div>
              <h1 className="text-xl sm:text-2xl font-extrabold tracking-tight text-stone-900">
                Faculty Profile & Security
              </h1>
              <p className="text-xs sm:text-sm text-stone-500 mt-1">
                Manage your faculty account details, update your password, and set default attendance preferences.
              </p>
            </div>
          </div>
        </div>

        {/* Feedback Alerts */}
        {successMessage && (
          <motion.div
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4 flex items-center space-x-3 text-emerald-800 shadow-xs"
          >
            <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0" />
            <p className="text-xs sm:text-sm font-semibold">{successMessage}</p>
          </motion.div>
        )}

        {errorMessage && (
          <motion.div
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            className="rounded-2xl border border-rose-200 bg-rose-50 p-4 flex items-center space-x-3 text-rose-800 shadow-xs"
          >
            <AlertCircle className="h-5 w-5 text-rose-600 shrink-0" />
            <p className="text-xs sm:text-sm font-semibold">{errorMessage}</p>
          </motion.div>
        )}

        {/* Main Settings Form */}
        <form onSubmit={handleSave} className="space-y-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">

            {/* Card 1: Faculty Profile */}
            <div className="rounded-[28px] border border-stone-200/80 bg-white p-6 sm:p-7 shadow-xs space-y-4">
              <div className="flex items-center space-x-2.5 pb-3 border-b border-stone-100">
                <BookOpen className="h-5 w-5 text-stone-700" />
                <h2 className="text-sm font-bold text-stone-900">Teacher Profile Information</h2>
              </div>

              <div className="space-y-3.5 text-xs">
                <div>
                  <label className="block font-semibold text-stone-600 mb-1">Full Name</label>
                  <input
                    type="text"
                    readOnly
                    value={fullName}
                    className="w-full px-3.5 py-2.5 rounded-xl bg-stone-50 border border-stone-200 text-stone-700 text-xs font-semibold focus:outline-none cursor-not-allowed"
                  />
                  <p className="text-[11px] text-stone-400 mt-0.5">Assigned by institutional administration.</p>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block font-semibold text-stone-600 mb-1">Employee / Faculty ID</label>
                    <input
                      type="text"
                      readOnly
                      value={employeeId || '—'}
                      className="w-full px-3.5 py-2.5 rounded-xl bg-stone-50 border border-stone-200 text-stone-700 text-xs font-semibold focus:outline-none cursor-not-allowed"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-stone-600 mb-1">Department</label>
                    <input
                      type="text"
                      readOnly
                      value={department || 'Academic Faculty'}
                      className="w-full px-3.5 py-2.5 rounded-xl bg-stone-50 border border-stone-200 text-stone-700 text-xs font-semibold focus:outline-none cursor-not-allowed"
                    />
                  </div>
                </div>

                <div>
                  <label className="block font-semibold text-stone-600 mb-1">Faculty Email</label>
                  <input
                    type="email"
                    readOnly
                    value={email}
                    className="w-full px-3.5 py-2.5 rounded-xl bg-stone-50 border border-stone-200 text-stone-700 text-xs font-semibold focus:outline-none cursor-not-allowed"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-stone-600 mb-1">Contact Phone</label>
                  <input
                    type="text"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    placeholder="+91 98000 00000"
                    className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-stone-200 text-stone-900 text-xs font-medium focus:outline-none focus:border-stone-400 focus:ring-1 focus:ring-stone-400 transition"
                  />
                </div>
              </div>
            </div>

            {/* Card 2: Security & Password Update */}
            <div className="rounded-[28px] border border-stone-200/80 bg-white p-6 sm:p-7 shadow-xs space-y-4">
              <div className="flex items-center space-x-2.5 pb-3 border-b border-stone-100">
                <Lock className="h-5 w-5 text-stone-700" />
                <div>
                  <h2 className="text-sm font-bold text-stone-900">Account Password & Security</h2>
                  <p className="text-[11px] text-stone-400">Leave blank if you do not wish to change your password.</p>
                </div>
              </div>

              <div className="space-y-3.5 text-xs">
                <div>
                  <label className="block font-semibold text-stone-600 mb-1">Current Password</label>
                  <input
                    type={showPasswords ? 'text' : 'password'}
                    value={currentPassword}
                    onChange={(e) => setCurrentPassword(e.target.value)}
                    placeholder="Enter current password"
                    className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-stone-200 text-stone-900 text-xs font-medium placeholder-stone-400 focus:outline-none focus:border-stone-400 focus:ring-1 focus:ring-stone-400 transition"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-stone-600 mb-1">New Password</label>
                  <input
                    type={showPasswords ? 'text' : 'password'}
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Minimum 8 characters"
                    className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-stone-200 text-stone-900 text-xs font-medium placeholder-stone-400 focus:outline-none focus:border-stone-400 focus:ring-1 focus:ring-stone-400 transition"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-stone-600 mb-1">Confirm New Password</label>
                  <input
                    type={showPasswords ? 'text' : 'password'}
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Re-type new password"
                    className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-stone-200 text-stone-900 text-xs font-medium placeholder-stone-400 focus:outline-none focus:border-stone-400 focus:ring-1 focus:ring-stone-400 transition"
                  />
                </div>

                <div className="flex items-center space-x-2 pt-1">
                  <input
                    type="checkbox"
                    id="showPass"
                    checked={showPasswords}
                    onChange={(e) => setShowPasswords(e.target.checked)}
                    className="rounded border-stone-300 text-stone-900 focus:ring-stone-400"
                  />
                  <label htmlFor="showPass" className="text-[11px] text-stone-500 cursor-pointer">
                    Show password characters
                  </label>
                </div>
              </div>
            </div>

            {/* Card 3: Attendance & Camera Preferences */}
            <div className="rounded-[28px] border border-stone-200/80 bg-white p-6 sm:p-7 shadow-xs space-y-4 lg:col-span-2">
              <div className="flex items-center space-x-2.5 pb-3 border-b border-stone-100">
                <Camera className="h-5 w-5 text-stone-700" />
                <h2 className="text-sm font-bold text-stone-900">Attendance Taking Preferences</h2>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
                <div>
                  <label className="block font-semibold text-stone-600 mb-1">Preferred Camera Device</label>
                  <select
                    value={preferredCamera}
                    onChange={(e) => setPreferredCamera(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-stone-200 text-stone-900 text-xs font-medium focus:outline-none focus:border-stone-400 transition"
                  >
                    <option value="user">Front Facing / Webcam</option>
                    <option value="environment">Back / External USB Camera</option>
                  </select>
                  <p className="text-[11px] text-stone-400 mt-1">Default camera used during classroom live face-scan mode.</p>
                </div>

                <div>
                  <label className="block font-semibold text-stone-600 mb-1">Standard Lecture Period Duration</label>
                  <select
                    value={defaultDuration}
                    onChange={(e) => setDefaultDuration(e.target.value)}
                    className="w-full px-3.5 py-2.5 rounded-xl bg-white border border-stone-200 text-stone-900 text-xs font-medium focus:outline-none focus:border-stone-400 transition"
                  >
                    <option value="40">40 Minutes (Short Period)</option>
                    <option value="45">45 Minutes (Period)</option>
                    <option value="50">50 Minutes (Standard Period)</option>
                    <option value="60">60 Minutes (1 Hour Class)</option>
                    <option value="90">90 Minutes (Extended Tutorial)</option>
                    <option value="120">120 Minutes (2 Hour Practical / Workshop)</option>
                  </select>
                  <p className="text-[11px] text-stone-400 mt-1">Pre-fills the duration when starting a new class session.</p>
                </div>
              </div>
            </div>

          </div>

          {/* Action Bar */}
          <div className="flex items-center justify-end space-x-3 pt-3 border-t border-stone-200/80">
            <Link
              href="/teacher"
              className="px-5 py-2.5 rounded-xl border border-stone-200 bg-white text-xs font-bold text-stone-700 hover:bg-stone-50 transition shadow-xs"
            >
              Cancel
            </Link>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center space-x-2 px-6 py-2.5 rounded-xl bg-stone-900 hover:bg-stone-800 text-xs font-bold text-white shadow-xs transition disabled:opacity-50 cursor-pointer"
            >
              {saving ? (
                <>
                  <RefreshCw className="h-4 w-4 animate-spin" />
                  <span>Saving Changes...</span>
                </>
              ) : (
                <>
                  <Save className="h-4 w-4" />
                  <span>Save Faculty Settings</span>
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </AppleDeluxeShell>
  );
}
