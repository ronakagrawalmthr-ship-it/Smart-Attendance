'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { BookOpen, ArrowRight, Lock, Mail, AlertCircle, Sparkles, UserCheck } from 'lucide-react';
import { motion } from 'framer-motion';
import { getApiBaseUrl, authFetchWithRetry, formatApiError } from '@/lib/api';

export default function FacultyLogin() {
  const router = useRouter();
  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [existingUser, setExistingUser] = useState<string | null>(null);
  const [existingEmail, setExistingEmail] = useState<string | null>(null);

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search);
      const ssoToken = params.get('token') || params.get('sso_token') || params.get('access_token');
      if (ssoToken) {
        localStorage.setItem('teacher_token', ssoToken);
        localStorage.setItem('token', ssoToken);
        const name = params.get('name');
        if (name) localStorage.setItem('teacher_name', name);
        const dept = params.get('dept') || params.get('department');
        if (dept) localStorage.setItem('teacher_department', dept);
        router.replace('/teacher');
        return;
      }
      const existingToken = localStorage.getItem('teacher_token') || localStorage.getItem('token');
      const savedName = localStorage.getItem('teacher_name');
      const savedEmail = localStorage.getItem('teacher_email');
      if (existingToken) {
        setExistingUser(savedName || 'Faculty Member');
        setExistingEmail(savedEmail || '');
      }
    }
  }, [router]);

  const handleClearSession = () => {
    if (typeof window !== 'undefined') {
      localStorage.removeItem('teacher_token');
      localStorage.removeItem('token');
      localStorage.removeItem('teacher_name');
      localStorage.removeItem('teacher_department');
      localStorage.removeItem('teacher_email');
      setExistingUser(null);
      setExistingEmail(null);
    }
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    setErrorMessage(null);
    try {
      const res = await authFetchWithRetry(`${getApiBaseUrl()}/api/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: identifier.trim(), password })
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => ({}));
        throw new Error(errorData.detail || 'Invalid faculty credentials. Please check your email and password.');
      }

      const data = await res.json();
      const userRole = data.user?.role;
      if (userRole !== 'teacher' && userRole !== 'hod' && userRole !== 'admin') {
        throw new Error(
          `This account is registered with role '${userRole?.toUpperCase()}'. Faculty Console is restricted to teaching faculty and academic administrators.`
        );
      }

      if (typeof window !== 'undefined') {
        localStorage.setItem('teacher_token', data.access_token);
        localStorage.setItem('token', data.access_token);
        if (data.refresh_token) {
          localStorage.setItem('teacher_refresh_token', data.refresh_token);
          localStorage.setItem('refresh_token', data.refresh_token);
        }
        if (data.user?.full_name) localStorage.setItem('teacher_name', data.user.full_name);
        if (data.user?.email) localStorage.setItem('teacher_email', data.user.email);
        if (data.user?.department) localStorage.setItem('teacher_department', data.user.department);
      }
      router.push('/teacher');
    } catch (err: any) {
      setErrorMessage(formatApiError(err));
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-[85vh] flex flex-col justify-center items-center px-4 py-12 relative overflow-hidden">
      {/* Ambient Glow */}
      <div className="absolute top-1/4 left-1/2 -translate-x-1/2 w-[30rem] h-[30rem] bg-indigo-500/5 blur-[120px] rounded-full pointer-events-none" />

      <div className="max-w-md w-full mx-auto space-y-6 relative z-10">
        <div className="text-center space-y-2.5">
          <div className="inline-flex h-14 w-14 rounded-2xl bg-stone-900 items-center justify-center shadow-md mb-1 text-white">
            <BookOpen className="h-7 w-7" />
          </div>
          <h1 className="text-2xl font-bold text-stone-900 tracking-tight">
            Faculty Attendance Console
          </h1>
          <p className="text-xs text-stone-500 max-w-sm mx-auto">
            Sign in with your faculty email to take classroom attendance, start rotating QR sessions, and view student rosters.
          </p>
        </div>

        {/* Login Card */}
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          className="rounded-[28px] bg-white border border-stone-200/90 p-7 sm:p-8 shadow-sm space-y-5"
        >
          {existingUser && (
            <div className="p-3.5 rounded-2xl bg-emerald-50 border border-emerald-200/80 flex items-center justify-between text-xs text-emerald-950">
              <div className="flex items-center space-x-2 min-w-0">
                <UserCheck className="h-4 w-4 text-emerald-600 shrink-0" />
                <span className="truncate">Active: <strong>{existingUser}</strong></span>
              </div>
              <div className="flex items-center space-x-2 shrink-0">
                <Link
                  href="/teacher"
                  className="px-3 py-1 rounded-xl bg-emerald-700 text-white font-bold hover:bg-emerald-800 transition text-[11px] shadow-xs"
                >
                  Enter Console &rarr;
                </Link>
                <button
                  type="button"
                  onClick={handleClearSession}
                  className="text-stone-500 hover:text-rose-600 transition text-[11px] underline ml-1 cursor-pointer"
                  title="Clear saved session to sign in with a different account"
                >
                  Switch User
                </button>
              </div>
            </div>
          )}

          {errorMessage && (
            <div className="p-3.5 rounded-2xl bg-rose-50 border border-rose-200 text-rose-900 text-xs flex items-start space-x-2.5">
              <AlertCircle className="h-4 w-4 text-rose-600 shrink-0 mt-0.5" />
              <span className="font-medium leading-relaxed">{errorMessage}</span>
            </div>
          )}

          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-stone-700 mb-1.5">
                Faculty Email / ID
              </label>
              <div className="relative">
                <Mail className="absolute left-3.5 top-3.5 h-4 w-4 text-stone-400" />
                <input
                  type="text"
                  inputMode="email"
                  id="email"
                  name="email"
                  autoComplete="username"
                  required
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="e.g. teacher@college.edu or FAC-101"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl bg-stone-50 border border-stone-200 text-stone-900 text-xs font-medium placeholder-stone-400 focus:outline-none focus:bg-white focus:border-stone-400 focus:ring-1 focus:ring-stone-400 transition"
                />
              </div>
            </div>

            <div>
              <div className="flex justify-between items-center mb-1.5">
                <label className="block text-xs font-semibold text-stone-700">
                  Password
                </label>
              </div>
              <div className="relative">
                <Lock className="absolute left-3.5 top-3.5 h-4 w-4 text-stone-400" />
                <input
                  type="password"
                  id="password"
                  name="password"
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  className="w-full pl-10 pr-4 py-2.5 rounded-xl bg-stone-50 border border-stone-200 text-stone-900 text-xs font-medium placeholder-stone-400 focus:outline-none focus:bg-white focus:border-stone-400 focus:ring-1 focus:ring-stone-400 transition"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={isLoading}
              className="w-full py-3 px-4 rounded-xl bg-stone-900 hover:bg-stone-800 text-white font-bold text-xs shadow-sm transition flex items-center justify-center space-x-2 active:scale-[0.99] disabled:opacity-50 cursor-pointer"
            >
              <span>{isLoading ? 'Verifying Faculty Credentials...' : 'Sign In to Faculty Console'}</span>
              <ArrowRight className="h-4 w-4" />
            </button>
          </form>

          <div className="pt-3 border-t border-stone-100 flex items-center justify-between text-[11px] text-stone-500">
            <Link href="/" className="hover:text-stone-900 transition flex items-center space-x-1">
              <span>← Back to Campus Hub</span>
            </Link>
            <span className="text-stone-400">Password reset? Contact HOD / Admin</span>
          </div>
        </motion.div>
      </div>
    </div>
  );
}
