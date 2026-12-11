'use client';

import React, { useState, useEffect, useSyncExternalStore } from 'react';
import { createPortal } from 'react-dom';
import Link from 'next/link';
import { 
  Building2, 
  ShieldCheck, 
  Mail, 
  KeyRound, 
  Sliders, 
  Database, 
  Save, 
  RefreshCw, 
  CheckCircle2, 
  AlertCircle, 
  ArrowLeft,
  Calendar,
  Lock,
  Bot
} from 'lucide-react';
import { motion } from 'framer-motion';
import { API_BASE_URL, authFetch } from '@/lib/api';
import AppleDeluxeShell from '@/components/AppleDeluxeShell';

export default function AdminSettingsPage() {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Institution fields
  const [institutionName, setInstitutionName] = useState('Institutional Administration');
  const [currentTerm, setCurrentTerm] = useState('Spring 2026 Academic Term');
  const [globalThreshold, setGlobalThreshold] = useState<number>(75.0);
  const [consecutiveAbsentAlert, setConsecutiveAbsentAlert] = useState<number>(3);

  // Master Admin profile fields
  const [adminName, setAdminName] = useState('');
  const [adminEmail, setAdminEmail] = useState('');
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');

  // Helpify AI Provider Configuration
  const [helpifyStatus, setHelpifyStatus] = useState<Record<string, any>>({});
  const [geminiApiKey, setGeminiApiKey] = useState('');
  const [groqApiKey, setGroqApiKey] = useState('');
  const [openrouterApiKey, setOpenrouterApiKey] = useState('');
  const [openaiApiKey, setOpenaiApiKey] = useState('');
  const [omnirouteUrl, setOmnirouteUrl] = useState('');
  const [omnirouteApiKey, setOmnirouteApiKey] = useState('');
  const [omnirouteModel, setOmnirouteModel] = useState('');
  const [freellmUrl, setFreellmUrl] = useState('');
  const [freellmApiKey, setFreellmApiKey] = useState('');
  const [freellmModel, setFreellmModel] = useState('');

  // Email & OTP Delivery Configuration
  const [emailStatus, setEmailStatus] = useState<Record<string, any>>({});
  const [smtpUser, setSmtpUser] = useState('');
  const [smtpPassword, setSmtpPassword] = useState('');
  const [smtpHost, setSmtpHost] = useState('smtp.gmail.com');
  const [smtpPort, setSmtpPort] = useState('465');
  const [resendApiKey, setResendApiKey] = useState('');
  const [resendFromEmail, setResendFromEmail] = useState('');

  // Danger Zone States
  const [showWipeModal, setShowWipeModal] = useState(false);
  const [wipeConfirmText, setWipeConfirmText] = useState('');
  const [isWiping, setIsWiping] = useState(false);

  const [showResetModal, setShowResetModal] = useState(false);
  const [resetConfirmText, setResetConfirmText] = useState('');
  const [resetAdminPassword, setResetAdminPassword] = useState('');
  const [isResetting, setIsResetting] = useState(false);

  const mounted = useSyncExternalStore(() => () => {}, () => true, () => false);

  useEffect(() => {
    if (showWipeModal || showResetModal) {
      document.body.style.overflow = 'hidden';
    } else {
      document.body.style.overflow = '';
    }
    return () => {
      document.body.style.overflow = '';
    };
  }, [showWipeModal, showResetModal]);

  const fetchSettings = async () => {
    try {
      setLoading(true);
      setErrorMessage(null);

      // Check cached local settings first
      const cached = typeof window !== 'undefined' ? localStorage.getItem('admin_custom_settings') : null;
      if (cached) {
        try {
          const parsed = JSON.parse(cached);
          if (parsed.admin_name) setAdminName(parsed.admin_name);
          if (parsed.admin_email) setAdminEmail(parsed.admin_email);
          if (parsed.institution_name) setInstitutionName(parsed.institution_name);
          if (parsed.current_term) setCurrentTerm(parsed.current_term);
          if (parsed.global_attendance_threshold !== undefined) setGlobalThreshold(parsed.global_attendance_threshold);
          if (parsed.consecutive_absent_alert !== undefined) setConsecutiveAbsentAlert(parsed.consecutive_absent_alert);
        } catch (e) {}
      }

      const cachedName = typeof window !== 'undefined' ? localStorage.getItem('admin_name') : null;
      if (cachedName) setAdminName(cachedName);

      try {
        const meRes = await authFetch(`${API_BASE_URL}/api/auth/me`);
        if (meRes.ok) {
          const meData = await meRes.json();
          if (meData.full_name) {
            setAdminName(meData.full_name);
            if (typeof window !== 'undefined') localStorage.setItem('admin_name', meData.full_name);
          }
        }
      } catch (e) {}

      const res = await authFetch(`${API_BASE_URL}/management/admin/settings`);

      if (res.ok) {
        const data = await res.json();
        if (data.admin_name) {
          setAdminName(data.admin_name);
          if (typeof window !== 'undefined') localStorage.setItem('admin_name', data.admin_name);
        }
        setAdminEmail(data.admin_email || '');
        setInstitutionName(data.institution_name || 'Institutional Administration');
        setCurrentTerm(data.current_term || 'Spring 2026 Academic Term');
        setGlobalThreshold(data.global_attendance_threshold !== undefined ? data.global_attendance_threshold : 75.0);
        setConsecutiveAbsentAlert(data.consecutive_absent_alert !== undefined ? data.consecutive_absent_alert : 3);
        if (data.helpify_ai && typeof data.helpify_ai === 'object') {
          setHelpifyStatus(data.helpify_ai);
          setOmnirouteUrl(data.helpify_ai.omniroute_url || '');
          setOmnirouteModel(data.helpify_ai.omniroute_model || '');
          setFreellmUrl(data.helpify_ai.freellm_url || '');
          setFreellmModel(data.helpify_ai.freellm_model || '');
        }
        if (data.email_delivery && typeof data.email_delivery === 'object') {
          setEmailStatus(data.email_delivery);
          if (data.email_delivery.smtp_user) setSmtpUser(data.email_delivery.smtp_user);
          if (data.email_delivery.smtp_host) setSmtpHost(data.email_delivery.smtp_host);
          if (data.email_delivery.smtp_port) setSmtpPort(data.email_delivery.smtp_port);
          if (data.email_delivery.resend_from_email) setResendFromEmail(data.email_delivery.resend_from_email);
        }
      }
    } catch (err) {
      console.warn('Using local/cached admin settings.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- mount data fetch; state updates after await
    fetchSettings();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSuccessMessage(null);
    setErrorMessage(null);

    // Password validation if attempting to change master password
    if (newPassword || confirmPassword || currentPassword) {
      if (!currentPassword) {
        setErrorMessage('Current master password is required to authorize configuration changes.');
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
      const token = typeof window !== 'undefined' ? localStorage.getItem('admin_token') : null;
      if (!token) {
        setErrorMessage('Administrator session expired. Please sign in again.');
        setSaving(false);
        return;
      }

      const payload: any = {
        admin_name: adminName,
        admin_email: adminEmail,
        institution_name: institutionName,
        current_term: currentTerm,
        global_attendance_threshold: Number(globalThreshold),
        consecutive_absent_alert: Number(consecutiveAbsentAlert)
      };

      if (newPassword) {
        payload.current_password = currentPassword;
        payload.new_password = newPassword;
      }

      // Guarantee non-secret institutional fields in local cache immediately (never persist passwords)
      if (typeof window !== 'undefined') {
        const { current_password: _cp, new_password: _np, ...safeLocalSettings } = payload;
        localStorage.setItem('admin_custom_settings', JSON.stringify(safeLocalSettings));
        localStorage.setItem('admin_name', adminName);
      }

      const aiPayload: Record<string, string> = {};
      if (geminiApiKey.trim()) aiPayload.gemini_api_key = geminiApiKey.trim();
      if (groqApiKey.trim()) aiPayload.groq_api_key = groqApiKey.trim();
      if (openrouterApiKey.trim()) aiPayload.openrouter_api_key = openrouterApiKey.trim();
      if (openaiApiKey.trim()) aiPayload.openai_api_key = openaiApiKey.trim();
      if (omnirouteUrl.trim()) aiPayload.omniroute_url = omnirouteUrl.trim();
      if (omnirouteApiKey.trim()) aiPayload.omniroute_api_key = omnirouteApiKey.trim();
      if (omnirouteModel.trim()) aiPayload.omniroute_model = omnirouteModel.trim();
      if (freellmUrl.trim()) aiPayload.freellm_url = freellmUrl.trim();
      if (freellmApiKey.trim()) aiPayload.freellm_api_key = freellmApiKey.trim();
      if (freellmModel.trim()) aiPayload.freellm_model = freellmModel.trim();
      if (Object.keys(aiPayload).length > 0) {
        payload.helpify_ai = aiPayload;
      }

      const emailPayload: Record<string, string> = {};
      if (smtpUser.trim()) emailPayload.smtp_user = smtpUser.trim();
      if (smtpPassword.trim()) emailPayload.smtp_password = smtpPassword.trim();
      if (smtpHost.trim()) emailPayload.smtp_host = smtpHost.trim();
      if (smtpPort.trim()) emailPayload.smtp_port = smtpPort.trim();
      if (resendApiKey.trim()) emailPayload.resend_api_key = resendApiKey.trim();
      if (resendFromEmail.trim()) emailPayload.resend_from_email = resendFromEmail.trim();
      if (Object.keys(emailPayload).length > 0) {
        payload.email_delivery = emailPayload;
      }

      try {
        const resSettings = await authFetch(`${API_BASE_URL}/management/admin/settings`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });
        if (!resSettings.ok) {
          const err = await resSettings.json().catch(() => ({}));
          throw new Error(err.detail || 'Could not update administrative settings.');
        }
        setGeminiApiKey('');
        setGroqApiKey('');
        setOpenrouterApiKey('');
        setOpenaiApiKey('');
        setOmnirouteApiKey('');
        setFreellmApiKey('');
        fetchSettings();
        if (typeof window !== 'undefined') {
          window.dispatchEvent(new CustomEvent('campus-profile-updated', { detail: { name: adminName } }));
          window.dispatchEvent(new CustomEvent('campus-live-update', { detail: { domains: ['settings', 'attendance'] } }));
        }
      } catch (e) {
        setErrorMessage((e as Error)?.message || 'Failed to sync settings with backend.');
        setTimeout(() => setErrorMessage(null), 4000);
        return;
      }

      setSuccessMessage('Institutional configurations & Master Admin security saved successfully!');
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      
      setTimeout(() => setSuccessMessage(null), 4000);
    } catch (err) {
      setErrorMessage((err as Error)?.message || 'Failed to update administrative settings.');
      setTimeout(() => setErrorMessage(null), 4000);
    } finally {
      setSaving(false);
    }
  };

  const handleWipeDemoData = async (e: React.FormEvent) => {
    e.preventDefault();
    if (wipeConfirmText.trim() !== 'CLEAN-DEMO-DATA') {
      setErrorMessage("Please type 'CLEAN-DEMO-DATA' exactly to confirm.");
      return;
    }
    try {
      setIsWiping(true);
      setErrorMessage(null);
      const res = await authFetch(`${API_BASE_URL}/management/system/wipe-demo-data`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm_text: 'CLEAN-DEMO-DATA' })
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || 'Failed to wipe demo data.');
      }
      const data = await res.json();
      setShowWipeModal(false);
      setWipeConfirmText('');
      setSuccessMessage(data.message || 'Demo data successfully purged. Database is clean!');
      setTimeout(() => setSuccessMessage(null), 5000);
    } catch (err) {
      setErrorMessage((err as Error).message || 'Error executing demo data purge.');
    } finally {
      setIsWiping(false);
    }
  };

  const handleFactoryReset = async (e: React.FormEvent) => {
    e.preventDefault();
    if (resetConfirmText.trim() !== 'RESET-ENTIRE-DATABASE') {
      setErrorMessage("Please type 'RESET-ENTIRE-DATABASE' exactly to confirm.");
      return;
    }
    if (!resetAdminPassword) {
      setErrorMessage('Master administrator password is required.');
      return;
    }
    try {
      setIsResetting(true);
      setErrorMessage(null);
      const res = await authFetch(`${API_BASE_URL}/management/system/factory-reset`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          admin_password: resetAdminPassword,
          confirm_text: 'RESET-ENTIRE-DATABASE'
        })
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || 'Factory reset aborted.');
      }
      setShowResetModal(false);
      if (typeof window !== 'undefined') {
        localStorage.clear();
        window.location.href = '/setup';
      }
    } catch (err) {
      setErrorMessage((err as Error).message || 'Factory reset failed.');
    } finally {
      setIsResetting(false);
    }
  };

  return (
    <AppleDeluxeShell userRole="College Administration">
      <div className="space-y-6">
      {/* Breadcrumb & Navigation */}
      <div className="mb-6 flex items-center justify-between">
        <Link 
          href="/dashboard" 
          className="inline-flex items-center text-xs font-semibold text-stone-500 hover:text-stone-900 transition px-3 py-1.5 rounded-full hover:bg-stone-200/50 space-x-1"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Back to College Overview</span>
        </Link>
        <button 
          onClick={fetchSettings} 
          disabled={loading}
          className="inline-flex items-center space-x-1.5 px-3.5 py-2 rounded-2xl border border-stone-200/80 bg-white/80 text-xs font-semibold text-stone-700 hover:bg-stone-100 shadow-xs transition"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin text-stone-900' : 'text-stone-500'}`} />
          <span>Refresh</span>
        </button>
      </div>

      {/* Header Banner */}
      <div className="relative overflow-hidden rounded-3xl border border-stone-200/80 bg-white/80 p-6 md:p-8 mb-8 shadow-sm backdrop-blur-xl">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-6 relative z-10">
          <div className="flex items-start space-x-4">
            <div className="h-14 w-14 rounded-2xl bg-stone-900 flex items-center justify-center shadow-sm shrink-0">
              <Building2 className="h-7 w-7 text-white" />
            </div>
            <div>
              <h1 className="text-2xl font-bold tracking-tight text-stone-900">
                Institutional System Configuration
              </h1>
              <p className="mt-1 text-xs text-stone-500 max-w-xl">
                Control college-wide academic branding, attendance eligibility baselines, alert thresholds, and master administrator credentials.
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* Alerts */}
      {successMessage && (
        <motion.div 
          
          
          className="mb-6 rounded-2xl border border-emerald-200/80 bg-emerald-50 p-4 flex items-center space-x-3 text-emerald-900 shadow-sm"
        >
          <CheckCircle2 className="h-5 w-5 text-emerald-600 shrink-0" />
          <p className="text-xs font-semibold">{successMessage}</p>
        </motion.div>
      )}

      {errorMessage && (
        <motion.div 
          
          
          className="mb-6 rounded-2xl border border-rose-200/80 bg-rose-50 p-4 flex items-center space-x-3 text-rose-900 shadow-sm"
        >
          <AlertCircle className="h-5 w-5 text-rose-600 shrink-0" />
          <p className="text-xs font-semibold">{errorMessage}</p>
        </motion.div>
      )}

      {/* Main Settings Form */}
      <form onSubmit={handleSave} className="space-y-8">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
          
          {/* Card 1: Institution Branding & Term */}
          <div className="rounded-3xl border border-stone-200/80 bg-white/80 p-6 shadow-sm backdrop-blur-xl">
            <div className="flex items-center space-x-2.5 mb-5 pb-4 border-b border-stone-100">
              <Building2 className="h-5 w-5 text-purple-600" />
              <h2 className="text-sm font-bold text-stone-900">University & Academic Term</h2>
            </div>

            <div className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                  Institution / University Official Name
                </label>
                <div className="relative">
                  <Building2 className="absolute left-3.5 top-3 h-4 w-4 text-stone-400" />
                  <input
                    type="text"
                    value={institutionName}
                    onChange={(e) => setInstitutionName(e.target.value)}
                    required
                    className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 pl-10 pr-4 text-xs font-medium text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                    placeholder="University Name"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                  Current Active Academic Session / Term
                </label>
                <div className="relative">
                  <Calendar className="absolute left-3.5 top-3 h-4 w-4 text-stone-400" />
                  <input
                    type="text"
                    value={currentTerm}
                    onChange={(e) => setCurrentTerm(e.target.value)}
                    required
                    className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 pl-10 pr-4 text-xs font-medium text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                    placeholder="e.g. Spring 2026 Academic Term"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                  Administrator / Director Full Name
                </label>
                <div className="relative">
                  <ShieldCheck className="absolute left-3.5 top-3 h-4 w-4 text-stone-400" />
                  <input
                    type="text"
                    value={adminName}
                    onChange={(e) => setAdminName(e.target.value)}
                    required
                    className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 pl-10 pr-4 text-xs font-medium text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                    placeholder="e.g. Dean Academic Affairs / Administrator"
                  />
                </div>
              </div>

              <div className="pt-1">
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                  Master Administrator Email
                </label>
                <div className="relative">
                  <Mail className="absolute left-3.5 top-3 h-4 w-4 text-stone-400" />
                  <input
                    type="email"
                    value={adminEmail}
                    onChange={(e) => setAdminEmail(e.target.value)}
                    required
                    className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 pl-10 pr-4 text-xs font-medium text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                    placeholder="admin@university.ac.in"
                  />
                </div>
                <p className="mt-1.5 text-[11px] text-stone-400">
                  Primary contact for system-wide governance alerts and automated delivery bounce notifications.
                </p>
              </div>
            </div>
          </div>

          {/* Card 2: Global Institutional Policy */}
          <div className="rounded-3xl border border-stone-200/80 bg-white/80 p-6 shadow-sm backdrop-blur-xl flex flex-col justify-between">
            <div>
              <div className="flex items-center space-x-2.5 mb-5 pb-4 border-b border-stone-100">
                <Sliders className="h-5 w-5 text-blue-600" />
                <h2 className="text-sm font-bold text-stone-900">Global Attendance Governance</h2>
              </div>

              <div className="space-y-6">
                <div>
                  <div className="flex items-center justify-between mb-2">
                    <label className="text-xs font-semibold text-stone-600">
                      College-Wide Eligibility Minimum Cutoff
                    </label>
                    <span className="text-xs font-bold text-stone-900 px-2.5 py-0.5 rounded-full bg-stone-100 border border-stone-200">
                      {globalThreshold}%
                    </span>
                  </div>
                  <input
                    type="range"
                    min="50"
                    max="90"
                    step="1"
                    value={globalThreshold}
                    onChange={(e) => setGlobalThreshold(parseFloat(e.target.value))}
                    className="w-full accent-stone-900 cursor-pointer h-2 bg-stone-200 rounded-lg"
                  />
                  <p className="mt-2 text-[11px] text-stone-400">
                    Governs institutional exam eligibility. Students below this mark across all departments will be highlighted.
                  </p>
                </div>

                <div className="pt-4 border-t border-stone-100">
                  <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                    Consecutive Absences Trigger (Lectures)
                  </label>
                  <div className="flex items-center space-x-3">
                    <input
                      type="number"
                      min="1"
                      max="10"
                      value={consecutiveAbsentAlert}
                      onChange={(e) => setConsecutiveAbsentAlert(parseInt(e.target.value) || 3)}
                      className="w-24 rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2 px-3 text-xs text-center font-bold text-stone-900 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                    />
                    <span className="text-xs text-stone-500">
                      Missed classes before automated disciplinary notice is queued.
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Card 3: Master Admin Security & Credentials */}
        <div className="rounded-3xl border border-stone-200/80 bg-white/80 p-6 shadow-sm backdrop-blur-xl">
          <div className="flex items-center space-x-2.5 mb-5 pb-4 border-b border-stone-100">
            <Lock className="h-5 w-5 text-stone-700" />
            <div>
              <h2 className="text-sm font-bold text-stone-900">Master Administrator Security & Password</h2>
              <p className="text-xs text-stone-400">Provide current master credentials only if updating administrative security keys.</p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                Current Master Password
              </label>
              <input
                type="password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                placeholder="Current master password"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                New Master Password
              </label>
              <input
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                placeholder="New password (min 8 chars)"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                Confirm New Master Password
              </label>
              <input
                type="password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                placeholder="Re-enter new password"
              />
            </div>
          </div>
        </div>

        {/* Helpify Multi-Provider AI Engine Configuration */}
        <div id="helpify-ai" className="rounded-3xl border border-stone-200/80 bg-white/80 p-6 shadow-sm backdrop-blur-xl space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-stone-100">
            <div className="flex items-center space-x-2.5">
              <Bot className="h-5 w-5 text-teal-600" />
              <div>
                <h2 className="text-sm font-bold text-stone-900">Helpify AI Providers (Universal + Campus Chat)</h2>
                <p className="text-xs text-stone-500">
                  Configure Google Gemini, Groq, OmniRoute, or FreeLLMAPI for automatic failover across all portals.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-bold">
              {[
                { label: 'Gemini', active: helpifyStatus.gemini_configured },
                { label: 'Groq', active: helpifyStatus.groq_configured },
                { label: 'OpenRouter', active: helpifyStatus.openrouter_configured },
                { label: 'OpenAI', active: helpifyStatus.openai_configured },
                { label: 'OmniRoute', active: helpifyStatus.omniroute_configured },
                { label: 'FreeLLMAPI', active: helpifyStatus.freellm_configured },
              ].map((p) => (
                <span
                  key={p.label}
                  className={`px-2.5 py-0.5 rounded-full border ${
                    p.active
                      ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                      : 'bg-stone-100 text-stone-500 border-stone-200'
                  }`}
                >
                  {p.label}: {p.active ? 'Active' : 'Not Set'}
                </span>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                Google Gemini API Key
              </label>
              <input
                type="password"
                value={geminiApiKey}
                onChange={(e) => setGeminiApiKey(e.target.value)}
                className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                placeholder={helpifyStatus.gemini_preview ? `Saved: ${helpifyStatus.gemini_preview}` : 'AIza...'}
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                Groq API Key
              </label>
              <input
                type="password"
                value={groqApiKey}
                onChange={(e) => setGroqApiKey(e.target.value)}
                className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                placeholder={helpifyStatus.groq_preview ? `Saved: ${helpifyStatus.groq_preview}` : 'gsk_...'}
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                OpenRouter API Key
              </label>
              <input
                type="password"
                value={openrouterApiKey}
                onChange={(e) => setOpenrouterApiKey(e.target.value)}
                className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                placeholder={helpifyStatus.openrouter_preview ? `Saved: ${helpifyStatus.openrouter_preview}` : 'sk-or-v1-...'}
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                OpenAI API Key
              </label>
              <input
                type="password"
                value={openaiApiKey}
                onChange={(e) => setOpenaiApiKey(e.target.value)}
                className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                placeholder={helpifyStatus.openai_preview ? `Saved: ${helpifyStatus.openai_preview}` : 'sk-...'}
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                OmniRoute Endpoint URL
              </label>
              <input
                type="text"
                value={omnirouteUrl}
                onChange={(e) => setOmnirouteUrl(e.target.value)}
                className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                placeholder="http://127.0.0.1:20128/v1/chat/completions or hosted URL"
              />
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                  OmniRoute API Key
                </label>
                <input
                  type="password"
                  value={omnirouteApiKey}
                  onChange={(e) => setOmnirouteApiKey(e.target.value)}
                  className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                  placeholder={helpifyStatus.omniroute_key_preview || 'Optional key'}
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                  OmniRoute Model
                </label>
                <input
                  type="text"
                  value={omnirouteModel}
                  onChange={(e) => setOmnirouteModel(e.target.value)}
                  className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                  placeholder="deepseek-ai/DeepSeek-V3"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                FreeLLMAPI Endpoint URL
              </label>
              <input
                type="text"
                value={freellmUrl}
                onChange={(e) => setFreellmUrl(e.target.value)}
                className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                placeholder="http://127.0.0.1:3001/v1/chat/completions or hosted URL"
              />
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                  FreeLLMAPI Key
                </label>
                <input
                  type="password"
                  value={freellmApiKey}
                  onChange={(e) => setFreellmApiKey(e.target.value)}
                  className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                  placeholder={helpifyStatus.freellm_key_preview || 'Optional key'}
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                  FreeLLMAPI Model
                </label>
                <input
                  type="text"
                  value={freellmModel}
                  onChange={(e) => setFreellmModel(e.target.value)}
                  className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                  placeholder="default"
                />
              </div>
            </div>
          </div>
        </div>

        {/* Email & OTP Delivery Configuration */}
        <div id="email-delivery" className="rounded-3xl border border-stone-200/80 bg-white/80 p-6 shadow-sm backdrop-blur-xl space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-stone-100">
            <div className="flex items-center space-x-2.5">
              <Mail className="h-5 w-5 text-indigo-600" />
              <div>
                <h2 className="text-sm font-bold text-stone-900">Email &amp; OTP Delivery (Gmail SMTP / Resend)</h2>
                <p className="text-xs text-stone-500">
                  Required to deliver student OTP codes and password reset emails to external inboxes. Gmail App Password works free with any recipient.
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-bold">
              {[
                { label: 'SMTP', active: emailStatus.smtp_configured },
                { label: 'Resend', active: emailStatus.resend_configured },
              ].map((p) => (
                <span
                  key={p.label}
                  className={`px-2.5 py-0.5 rounded-full border ${
                    p.active
                      ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                      : 'bg-stone-100 text-stone-500 border-stone-200'
                  }`}
                >
                  {p.label}: {p.active ? 'Active' : 'Not Set'}
                </span>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                SMTP Email / Gmail Address
              </label>
              <input
                type="email"
                value={smtpUser}
                onChange={(e) => setSmtpUser(e.target.value)}
                className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                placeholder="your-college-email@gmail.com"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                SMTP / Gmail 16-Digit App Password
              </label>
              <input
                type="password"
                value={smtpPassword}
                onChange={(e) => setSmtpPassword(e.target.value)}
                className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                placeholder={emailStatus.smtp_password_preview ? `Saved: ${emailStatus.smtp_password_preview}` : 'xxxx xxxx xxxx xxxx'}
              />
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                  SMTP Host
                </label>
                <input
                  type="text"
                  value={smtpHost}
                  onChange={(e) => setSmtpHost(e.target.value)}
                  className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                  placeholder="smtp.gmail.com"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                  SMTP Port
                </label>
                <input
                  type="text"
                  value={smtpPort}
                  onChange={(e) => setSmtpPort(e.target.value)}
                  className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                  placeholder="465"
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                  Resend API Key (Optional)
                </label>
                <input
                  type="password"
                  value={resendApiKey}
                  onChange={(e) => setResendApiKey(e.target.value)}
                  className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                  placeholder={emailStatus.resend_preview ? `Saved: ${emailStatus.resend_preview}` : 're_...'}
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">
                  Resend Verified From Email
                </label>
                <input
                  type="email"
                  value={resendFromEmail}
                  onChange={(e) => setResendFromEmail(e.target.value)}
                  className="w-full rounded-2xl border border-stone-200/80 bg-stone-50/80 py-2.5 px-3 text-xs text-stone-900 placeholder-stone-400 focus:bg-white focus:border-stone-400 focus:outline-none focus:ring-1 focus:ring-stone-400 transition"
                  placeholder="noreply@yourdomain.com"
                />
              </div>
            </div>
          </div>
        </div>

        {/* Database Governance & Danger Zone */}
        <div className="rounded-[2rem] bg-white border border-rose-200/80 p-6 sm:p-8 shadow-[0_4px_25px_rgba(244,63,94,0.04)] space-y-6">
          <div className="flex items-start justify-between border-b border-rose-100 pb-5">
            <div className="flex items-center space-x-3">
              <div className="h-10 w-10 rounded-2xl bg-rose-50 border border-rose-200 flex items-center justify-center text-rose-600">
                <Database className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-stone-900 flex items-center space-x-2">
                  <span>Data Cleanup & Database Reset</span>
                  <span className="px-2 py-0.5 rounded-full bg-rose-100 text-rose-700 text-[10px] font-bold">Admin Only</span>
                </h3>
                <p className="text-xs text-stone-500">
                  Options to clear sample records or reset system data.
                </p>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Purge Demo Data Box */}
            <div className="p-5 rounded-2xl bg-stone-50 border border-stone-200/80 space-y-3 flex flex-col justify-between">
              <div className="space-y-1.5">
                <span className="text-xs font-bold text-stone-900 block">Clear Sample Records</span>
                <p className="text-[11px] text-stone-500 leading-relaxed">
                  Removes pre-seeded demo students, sample attendance logs, and test sessions. Keeps your Admin account, teachers, and departments safe.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowWipeModal(true)}
                className="w-full py-2.5 px-4 rounded-xl bg-amber-500 hover:bg-amber-600 text-white text-xs font-bold transition shadow-xs flex items-center justify-center space-x-2 cursor-pointer"
              >
                <span>Clear Sample Data</span>
              </button>
            </div>

            {/* Factory Reset Box */}
            <div className="p-5 rounded-2xl bg-rose-50/50 border border-rose-200/80 space-y-3 flex flex-col justify-between">
              <div className="space-y-1.5">
                <span className="text-xs font-bold text-rose-950 block">Full System Reset</span>
                <p className="text-[11px] text-rose-700 leading-relaxed">
                  Permanently deletes all data and resets the installation back to the initial setup screen. Use only when re-installing the system.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowResetModal(true)}
                className="w-full py-2.5 px-4 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold transition shadow-xs flex items-center justify-center space-x-2 cursor-pointer"
              >
                <span>Reset All System Data</span>
              </button>
            </div>
          </div>
        </div>

        {/* Action Button Bar */}
        <div className="flex items-center justify-end space-x-4 pt-4">
          <Link
            href="/dashboard"
            className="px-5 py-2.5 rounded-2xl border border-stone-200/80 bg-white text-xs font-semibold text-stone-600 hover:bg-stone-100 transition shadow-xs"
          >
            Cancel
          </Link>
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center space-x-2 px-6 py-2.5 rounded-2xl bg-stone-900 hover:bg-stone-800 text-xs font-semibold text-white shadow-sm transition disabled:opacity-50"
          >
            {saving ? (
              <>
                <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                <span>Committing System Changes...</span>
              </>
            ) : (
              <>
                <Save className="h-3.5 w-3.5" />
                <span>Save Institutional Configurations</span>
              </>
            )}
          </button>
        </div>
      </form>

      {/* Wipe Demo Data Modal (Portalled to document.body) */}
      {mounted && typeof document !== 'undefined' && createPortal(
        showWipeModal ? (
          <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4 bg-stone-900/50 backdrop-blur-sm">
            <div className="fixed inset-0" onClick={() => setShowWipeModal(false)} />
            <div className="bg-white border border-stone-200 rounded-3xl p-6 sm:p-8 max-w-md w-full space-y-5 shadow-2xl relative z-10">
              <div className="h-12 w-12 rounded-2xl bg-amber-50 border border-amber-200 flex items-center justify-center text-amber-700">
                <Database className="h-6 w-6" />
              </div>
              <div>
                <h3 className="text-base font-bold text-stone-900">Confirm Demo Data Wipe</h3>
                <p className="text-xs text-stone-500 mt-1 leading-relaxed">
                  This will delete all sample student records and attendance logs. Faculty and administrator accounts will be preserved.
                </p>
              </div>
              <form onSubmit={handleWipeDemoData} className="space-y-4 text-xs">
                <div>
                  <label className="block text-stone-700 font-bold mb-1.5">
                    Type <span className="font-mono bg-stone-100 px-1.5 py-0.5 rounded text-amber-900">CLEAN-DEMO-DATA</span> to confirm:
                  </label>
                  <input
                    type="text"
                    required
                    value={wipeConfirmText}
                    onChange={(e) => setWipeConfirmText(e.target.value)}
                    placeholder="CLEAN-DEMO-DATA"
                    className="w-full bg-stone-50 border border-stone-200 rounded-xl px-3 py-2 text-stone-900 font-mono text-xs focus:bg-white focus:outline-none focus:ring-2 focus:ring-amber-500"
                  />
                </div>
                <div className="flex justify-end space-x-2 pt-2">
                  <button
                    type="button"
                    onClick={() => setShowWipeModal(false)}
                    className="px-4 py-2 rounded-xl bg-stone-100 text-stone-600 font-semibold hover:bg-stone-200 transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isWiping || wipeConfirmText.trim() !== 'CLEAN-DEMO-DATA'}
                    className="px-5 py-2 rounded-xl bg-amber-500 hover:bg-amber-600 text-white font-bold transition disabled:opacity-50 flex items-center space-x-1.5"
                  >
                    {isWiping ? <RefreshCw className="h-3.5 w-3.5 animate-spin" /> : null}
                    <span>{isWiping ? 'Wiping...' : 'Confirm Purge'}</span>
                  </button>
                </div>
              </form>
            </div>
          </div>
        ) : null,
        document.body
      )}

      {/* Factory Reset Modal (Portalled to document.body) */}
      {mounted && typeof document !== 'undefined' && createPortal(
        showResetModal ? (
          <div className="fixed inset-0 z-[9999] flex items-center justify-center p-4 bg-stone-900/50 backdrop-blur-sm">
            <div className="fixed inset-0" onClick={() => setShowResetModal(false)} />
            <div className="bg-white border border-rose-200 rounded-3xl p-6 sm:p-8 max-w-md w-full space-y-5 shadow-2xl relative z-10">
              <div className="h-12 w-12 rounded-2xl bg-rose-50 border border-rose-200 flex items-center justify-center text-rose-700">
                <Lock className="h-6 w-6" />
              </div>
              <div>
                <h3 className="text-base font-bold text-stone-900">⚠️ Factory Reset System</h3>
                <p className="text-xs text-stone-500 mt-1 leading-relaxed">
                  This will erase all students, teachers, classes, and logs, returning this system to Day-0 initialization.
                </p>
              </div>
              <form onSubmit={handleFactoryReset} className="space-y-4 text-xs">
                <div>
                  <label className="block text-stone-700 font-bold mb-1">
                    Enter Administrator Master Password:
                  </label>
                  <input
                    type="password"
                    required
                    value={resetAdminPassword}
                    onChange={(e) => setResetAdminPassword(e.target.value)}
                    placeholder="Master password"
                    className="w-full bg-stone-50 border border-stone-200 rounded-xl px-3 py-2 text-stone-900 text-xs focus:bg-white focus:outline-none focus:ring-2 focus:ring-rose-500"
                  />
                </div>
                <div>
                  <label className="block text-stone-700 font-bold mb-1">
                    Type <span className="font-mono bg-stone-100 px-1.5 py-0.5 rounded text-rose-900">RESET-ENTIRE-DATABASE</span>:
                  </label>
                  <input
                    type="text"
                    required
                    value={resetConfirmText}
                    onChange={(e) => setResetConfirmText(e.target.value)}
                    placeholder="RESET-ENTIRE-DATABASE"
                    className="w-full bg-stone-50 border border-stone-200 rounded-xl px-3 py-2 text-stone-900 font-mono text-xs focus:bg-white focus:outline-none focus:ring-2 focus:ring-rose-500"
                  />
                </div>
                <div className="flex justify-end space-x-2 pt-2">
                  <button
                    type="button"
                    onClick={() => setShowResetModal(false)}
                    className="px-4 py-2 rounded-xl bg-stone-100 text-stone-600 font-semibold hover:bg-stone-200 transition"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={isResetting || resetConfirmText.trim() !== 'RESET-ENTIRE-DATABASE' || !resetAdminPassword}
                    className="px-5 py-2 rounded-xl bg-rose-600 hover:bg-rose-700 text-white font-bold transition disabled:opacity-50 flex items-center space-x-1.5"
                  >
                    {isResetting ? <RefreshCw className="h-3.5 w-3.5 animate-spin" /> : null}
                    <span>{isResetting ? 'Resetting...' : 'Execute Factory Reset'}</span>
                  </button>
                </div>
              </form>
            </div>
          </div>
        ) : null,
        document.body
      )}
      </div>
    </AppleDeluxeShell>
  );
}
