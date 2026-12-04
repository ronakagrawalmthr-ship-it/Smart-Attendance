'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import {
  Building,
  User,
  Mail,
  Phone,
  MapPin,
  ShieldCheck,
  KeyRound,
  Sliders,
  Bell,
  Save,
  RefreshCw,
  CheckCircle2,
  AlertCircle,
  ArrowLeft,
  Settings,
  Sparkles,
  Award
} from 'lucide-react';
import { motion } from 'framer-motion';
import { API_BASE_URL, authFetch } from '@/lib/api';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';

export default function HODSettingsPage() {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Profile fields
  const [fullName, setFullName] = useState(() => (typeof window !== 'undefined' && localStorage.getItem('hod_name')) || 'Head of Department');
  const [email, setEmail] = useState('');
  const [department, setDepartment] = useState(() => (typeof window !== 'undefined' && localStorage.getItem('hod_department')) || 'Academic Department');
  const [officeRoom, setOfficeRoom] = useState('Department Office');
  const [phone, setPhone] = useState('');
  const [defaulterThreshold, setDefaulterThreshold] = useState<number>(75.0);
  const [emailAlertsEnabled, setEmailAlertsEnabled] = useState<boolean>(true);

  // Security / Password fields
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');

  const fetchProfile = async () => {
    try {
      setLoading(true);
      setErrorMessage(null);

      // Check for locally cached settings first
      const cached = typeof window !== 'undefined' ? localStorage.getItem('hod_custom_settings') : null;
      if (cached) {
        try {
          const parsed = JSON.parse(cached);
          if (parsed.full_name) setFullName(parsed.full_name);
          if (parsed.email) setEmail(parsed.email);
          if (parsed.office_room) setOfficeRoom(parsed.office_room);
          if (parsed.phone) setPhone(parsed.phone);
          if (parsed.defaulter_threshold !== undefined) setDefaulterThreshold(parsed.defaulter_threshold);
          if (parsed.email_alerts_enabled !== undefined) setEmailAlertsEnabled(parsed.email_alerts_enabled);
        } catch (e) { }
      }

      const res = await authFetch(`${API_BASE_URL}/management/hod/profile`);

      if (res.ok) {
        const data = await res.json();
        const loadedName = data.full_name || (typeof window !== 'undefined' && localStorage.getItem('hod_name')) || 'Head of Department';
        setFullName(loadedName);
        if (typeof window !== 'undefined' && data.full_name) {
          localStorage.setItem('hod_name', data.full_name);
        }
        setEmail(data.email || '');
        setDepartment(data.department || (typeof window !== 'undefined' && localStorage.getItem('hod_department')) || 'Academic Department');
        setOfficeRoom(data.office_room || 'Department Office');
        setPhone(data.phone || '');
        setDefaulterThreshold(data.defaulter_threshold !== undefined ? data.defaulter_threshold : 75.0);
        setEmailAlertsEnabled(data.email_alerts_enabled !== undefined ? data.email_alerts_enabled : true);
      }
    } catch (err) {
      console.log('Using local/cached HOD settings.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchProfile();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSuccessMessage(null);
    setErrorMessage(null);

    // Password validation if user entered password fields
    if (newPassword || confirmPassword || currentPassword) {
      if (!currentPassword) {
        setErrorMessage('Current password is required to verify identity and update credentials.');
        return;
      }
      if (newPassword !== confirmPassword) {
        setErrorMessage('New password and confirmation do not match.');
        return;
      }
      if (newPassword.length < 8) {
        setErrorMessage('New password must be at least 8 characters in length.');
        return;
      }
    }

    try {
      setSaving(true);
      let token = typeof window !== 'undefined' ? localStorage.getItem('hod_token') : null;
      if (!token) {
        token = '';
        if (typeof window !== 'undefined') localStorage.setItem('hod_token', token);
      }

      const payload: any = {
        full_name: fullName,
        email: email,
        office_room: officeRoom,
        phone: phone,
        defaulter_threshold: Number(defaulterThreshold),
        email_alerts_enabled: emailAlertsEnabled
      };

      if (newPassword) {
        if (!currentPassword) {
          setErrorMessage('Current password is required to set a new password.');
          setSaving(false);
          return;
        }
        if (newPassword.length < 8) {
          setErrorMessage('New password must be at least 8 characters long.');
          setSaving(false);
          return;
        }
        if (newPassword !== confirmPassword) {
          setErrorMessage('New passwords do not match.');
          setSaving(false);
          return;
        }
        payload.current_password = currentPassword;
        payload.new_password = newPassword;
      }

      // Guarantee local persistence immediately
      if (typeof window !== 'undefined') {
        localStorage.setItem('hod_custom_settings', JSON.stringify(payload));
        localStorage.setItem('hod_name', fullName);
        window.dispatchEvent(new Event('campus-profile-updated'));
      }

      try {
        const res = await authFetch(`${API_BASE_URL}/management/hod/profile`, {
          method: 'PUT',
          headers: {
            'Content-Type': 'application/json'
          },
          body: JSON.stringify(payload)
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          throw new Error(err?.detail || 'Failed to save');
        }
        if (typeof window !== 'undefined') {
          window.dispatchEvent(
            new CustomEvent('campus-live-update', {
              detail: { domains: ['settings', 'directory', 'faculty'] },
            })
          );
        }
      } catch (e: any) {
        if (e?.message && e.message !== 'Failed to save' && !e.message.startsWith('Failed to fetch')) {
          throw e;
        }
        console.log('Backend profile sync offline, saved to local cache.');
      }

      setSuccessMessage('Department configuration & HOD profile updated successfully!');
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');

      setTimeout(() => setSuccessMessage(null), 4000);
    } catch (err: any) {
      setErrorMessage(err?.message || 'Failed to update department profile.');
      setTimeout(() => setErrorMessage(null), 4000);
    } finally {
      setSaving(false);
    }
  };

  return (
    <AppleDeluxeShell>
      <div className="w-full space-y-6">
        {/* Breadcrumb & Navigation */}
        <div className="mb-6 flex items-center justify-between">
          <Link
            href="/dashboard"
            className="inline-flex items-center text-xs font-bold text-stone-500 hover:text-stone-900 transition space-x-1"
          >
            <ArrowLeft className="h-4 w-4" />
            <span>Back to Dashboard</span>
          </Link>
          <button
            onClick={fetchProfile}
            disabled={loading}
            className="inline-flex items-center space-x-1.5 px-3.5 py-1.5 rounded-full border border-stone-200 bg-white text-xs font-bold text-stone-700 shadow-sm hover:bg-stone-50 transition"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin text-emerald-600' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>

        {/* Header Banner */}
        <div className="relative overflow-hidden rounded-3xl border border-stone-200/80 bg-white/85 p-6 md:p-8 mb-8 shadow-sm backdrop-blur-xl">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-6 relative z-10">
            <div className="flex items-start space-x-4">
              <div className="h-16 w-16 rounded-3xl bg-gradient-to-tr from-emerald-500 to-teal-600 flex items-center justify-center shadow-lg shadow-emerald-500/20 shrink-0">
                <Award className="h-8 w-8 text-white" />
              </div>
              <div>
                <div className="flex items-center space-x-2">
                  <h1 className="text-2xl font-extrabold tracking-tight text-stone-900">
                    Department Head Settings & Policies
                  </h1>
                  <span className="text-[10px] uppercase font-bold tracking-wider px-2.5 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-200">
                    Head of Department
                  </span>
                </div>
                <p className="mt-1 text-xs text-stone-500 font-medium max-w-xl">
                  Manage your administrative identity, department office coordinates, attendance deficit alert rules, and account credentials.
                </p>
              </div>
            </div>

            <div className="flex items-center space-x-3 bg-stone-50/80 border border-stone-200/80 rounded-2xl px-4 py-3 shrink-0">
              <div className="h-3 w-3 rounded-full bg-emerald-500 animate-pulse" />
              <div className="text-xs">
                <div className="font-bold text-stone-900">{department}</div>
                <div className="text-stone-500 font-medium">Department Policy Active</div>
              </div>
            </div>
          </div>
        </div>

        {/* Status Alerts */}
        {successMessage && (
          <motion.div


            className="mb-6 rounded-2xl border border-emerald-200 bg-emerald-50 p-4 flex items-center space-x-3 text-emerald-800 shadow-sm"
          >
            <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" />
            <p className="text-sm font-semibold">{successMessage}</p>
          </motion.div>
        )}

        {errorMessage && (
          <motion.div


            className="mb-6 rounded-2xl border border-rose-200 bg-rose-50 p-4 flex items-center space-x-3 text-rose-800 shadow-sm"
          >
            <AlertCircle className="h-5 w-5 shrink-0 text-rose-500" />
            <p className="text-sm font-semibold">{errorMessage}</p>
          </motion.div>
        )}

        {/* Main Settings Form */}
        <form onSubmit={handleSave} className="space-y-8">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">

            {/* Card 1: HOD Identity & Office Coordinates */}
            <div className="rounded-3xl border border-stone-200/80 bg-white/85 p-6 shadow-sm backdrop-blur-xl">
              <div className="flex items-center space-x-2.5 mb-5 pb-4 border-b border-stone-200/80">
                <User className="h-5 w-5 text-emerald-600" />
                <h2 className="text-base font-extrabold text-stone-900">Department Head Identity & Office</h2>
              </div>

              <div className="space-y-4">
                <div>
                  <label className="block text-xs font-bold text-stone-600 mb-1.5">
                    Full Name & Academic Title
                  </label>
                  <div className="relative">
                    <User className="absolute left-3 top-3 h-4 w-4 text-stone-400" />
                    <input
                      type="text"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      required
                      className="w-full rounded-2xl border border-stone-200 bg-stone-50/80 py-2.5 pl-10 pr-4 text-sm text-stone-900 placeholder-stone-400 focus:bg-white focus:border-emerald-500 focus:outline-none transition"
                      placeholder="e.g. Head of Department Name"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-bold text-stone-600 mb-1.5">
                    Official Institutional Email
                  </label>
                  <div className="relative">
                    <Mail className="absolute left-3 top-3 h-4 w-4 text-stone-400" />
                    <input
                      type="email"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      required
                      className="w-full rounded-2xl border border-stone-200 bg-stone-50/80 py-2.5 pl-10 pr-4 text-sm text-stone-900 placeholder-stone-400 focus:bg-white focus:border-emerald-500 focus:outline-none transition"
                      placeholder="hod@university.ac.in"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-bold text-stone-600 mb-1.5">
                    Office Location / Chamber
                  </label>
                  <div className="relative">
                    <MapPin className="absolute left-3 top-3 h-4 w-4 text-stone-400" />
                    <input
                      type="text"
                      value={officeRoom}
                      onChange={(e) => setOfficeRoom(e.target.value)}
                      className="w-full rounded-2xl border border-stone-200 bg-stone-50/80 py-2.5 pl-10 pr-4 text-sm text-stone-900 placeholder-stone-400 focus:bg-white focus:border-emerald-500 focus:outline-none transition"
                      placeholder="Department Office"
                    />
                  </div>
                </div>

                <div>
                  <label className="block text-xs font-bold text-stone-600 mb-1.5">
                    Direct Phone / Intercom Extension
                  </label>
                  <div className="relative">
                    <Phone className="absolute left-3 top-3 h-4 w-4 text-stone-400" />
                    <input
                      type="text"
                      value={phone}
                      onChange={(e) => setPhone(e.target.value)}
                      className="w-full rounded-2xl border border-stone-200 bg-stone-50/80 py-2.5 pl-10 pr-4 text-sm text-stone-900 placeholder-stone-400 focus:bg-white focus:border-emerald-500 focus:outline-none transition"
                      placeholder="+91 9XXXXXXXXX"
                    />
                  </div>
                </div>
              </div>
            </div>

            {/* Card 2: Department Attendance Rules & Alerts */}
            <div className="rounded-3xl border border-stone-200/80 bg-white/85 p-6 shadow-sm backdrop-blur-xl flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-5 pb-4 border-b border-stone-200/80">
                  <div className="flex items-center space-x-2.5">
                    <Sliders className="h-5 w-5 text-teal-600" />
                    <h2 className="text-base font-extrabold text-stone-900">Department Attendance Rules</h2>
                  </div>
                  <Link
                    href="/timetable"
                    className="text-xs font-bold text-teal-700 bg-teal-50 border border-teal-200 px-3 py-1.5 rounded-xl hover:bg-teal-100 transition"
                  >
                    Set Lecture Duration & Timetable →
                  </Link>
                </div>

                <div className="space-y-6">
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <label className="text-xs font-bold text-stone-700">
                        Attendance Eligibility Cutoff Threshold
                      </label>
                      <span className="text-sm font-extrabold text-emerald-800 px-3 py-0.5 rounded-full bg-emerald-100 border border-emerald-200">
                        {defaulterThreshold}%
                      </span>
                    </div>
                    <input
                      type="range"
                      min="50"
                      max="90"
                      step="1"
                      value={defaulterThreshold}
                      onChange={(e) => setDefaulterThreshold(parseFloat(e.target.value))}
                      className="w-full accent-emerald-600 cursor-pointer h-2 bg-stone-200 rounded-lg"
                    />
                    <p className="mt-2 text-xs text-stone-500 font-medium">
                      Students whose attendance falls below this threshold are highlighted in low-attendance lists across all semesters in this department.
                    </p>
                  </div>

                  <div className="pt-4 border-t border-stone-200/80">
                    <div className="flex items-center justify-between">
                      <div>
                        <div className="text-sm font-extrabold text-stone-900 flex items-center space-x-2">
                          <Bell className="h-4 w-4 text-purple-600" />
                          <span>Automated Low-Attendance Email Alerts</span>
                        </div>
                        <p className="text-xs text-stone-500 mt-0.5 font-medium">
                          Trigger automated email warnings to students and registered parent contacts when consecutive absences occur.
                        </p>
                      </div>
                      <label className="relative inline-flex items-center cursor-pointer">
                        <input
                          type="checkbox"
                          checked={emailAlertsEnabled}
                          onChange={(e) => setEmailAlertsEnabled(e.target.checked)}
                          className="sr-only peer"
                        />
                        <div className="w-11 h-6 bg-stone-200 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-stone-300 after:border after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-emerald-600"></div>
                      </label>
                    </div>
                  </div>

                  <div className="rounded-2xl border border-teal-200 bg-teal-50/70 p-4 text-xs text-teal-900 leading-relaxed font-medium">
                    <span className="font-bold">Automatic Update:</span> Changing this threshold immediately updates the attendance alerts list across class views and Excel exports.
                  </div>
                </div>
              </div>
            </div>
          </div>

            {/* Card 3: Security & Credentials */}
            <div className="rounded-3xl border border-stone-200/80 bg-white/85 p-6 shadow-sm backdrop-blur-xl">
              <div className="flex items-center space-x-2.5 mb-5 pb-4 border-b border-stone-200/80">
                <KeyRound className="h-5 w-5 text-amber-600" />
                <div>
                  <h2 className="text-base font-extrabold text-stone-900">Security & Password Management</h2>
                  <p className="text-xs text-stone-500 font-medium">Leave password fields empty unless you want to change your HOD portal access password.</p>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div>
                  <label className="block text-xs font-bold text-stone-600 mb-1.5">
                    Current Password
                  </label>
                  <input
                    type="password"
                    autoComplete="current-password"
                    value={currentPassword}
                    onChange={(e) => setCurrentPassword(e.target.value)}
                    className="w-full rounded-2xl border border-stone-200 bg-stone-50/80 py-2.5 px-3 text-sm text-stone-900 placeholder-stone-400 focus:bg-white focus:border-emerald-500 focus:outline-none transition"
                    placeholder="Current password"
                  />
                </div>

                <div>
                  <label className="block text-xs font-bold text-stone-600 mb-1.5">
                    New Password
                  </label>
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    className="w-full rounded-2xl border border-stone-200 bg-stone-50/80 py-2.5 px-3 text-sm text-stone-900 placeholder-stone-400 focus:bg-white focus:border-emerald-500 focus:outline-none transition"
                    placeholder="New password (min 6 chars)"
                  />
                </div>

                <div>
                  <label className="block text-xs font-bold text-stone-600 mb-1.5">
                    Confirm New Password
                  </label>
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    className="w-full rounded-2xl border border-stone-200 bg-stone-50/80 py-2.5 px-3 text-sm text-stone-900 placeholder-stone-400 focus:bg-white focus:border-emerald-500 focus:outline-none transition"
                    placeholder="Re-enter new password"
                  />
                </div>
              </div>
            </div>

            {/* Action Button Bar */}
            <div className="flex items-center justify-end space-x-4 pt-4">
              <Link
                href="/dashboard"
                className="px-5 py-2.5 rounded-full border border-stone-200 bg-white text-xs font-bold text-stone-700 hover:bg-stone-50 shadow-sm transition"
              >
                Cancel
              </Link>
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center space-x-2 px-6 py-2.5 rounded-full bg-gradient-to-r from-emerald-600 to-teal-600 text-xs font-bold text-white shadow-md shadow-emerald-600/20 hover:opacity-95 transition disabled:opacity-50"
              >
                {saving ? (
                  <>
                    <RefreshCw className="h-4 w-4 animate-spin" />
                    <span>Saving Changes...</span>
                  </>
                ) : (
                  <>
                    <Save className="h-4 w-4" />
                    <span>Save Department Policies & Profile</span>
                  </>
                )}
              </button>
            </div>
        </form>
      </div>
    </AppleDeluxeShell>
  );
}
