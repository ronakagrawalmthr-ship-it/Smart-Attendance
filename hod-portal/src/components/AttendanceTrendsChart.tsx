'use client';

import React, { useState } from 'react';
import { 
  AreaChart, 
  Area, 
  BarChart, 
  Bar, 
  XAxis, 
  YAxis, 
  CartesianGrid, 
  Tooltip, 
  ResponsiveContainer, 
  ReferenceLine,
  Cell 
} from 'recharts';
import { TrendingUp, BarChart2, Calendar, CheckCircle, AlertTriangle, Sparkles } from 'lucide-react';
import { motion } from 'framer-motion';

interface WeeklyDataPoint {
  day: string;
  date: string;
  turnout: number;
  present: number;
  total: number;
}

interface SemesterDataPoint {
  semester: string;
  turnout: number;
  enrolled: number;
  present: number;
}

const DEFAULT_WEEKLY_DATA: WeeklyDataPoint[] = [];

const DEFAULT_SEMESTER_DATA: SemesterDataPoint[] = [];

// Custom Light Apple Tooltip for Recharts
const CustomTooltip = ({ active, payload, threshold = 75 }: any) => {
  if (active && payload && payload.length) {
    const data = payload[0].payload;
    return (
      <div className="rounded-2xl border border-stone-200 bg-white/95 p-3.5 shadow-xl backdrop-blur-md">
        <div className="flex items-center space-x-2 text-xs font-extrabold text-stone-900 mb-1">
          <span>{data.day ? `${data.day} (${data.date})` : data.semester}</span>
        </div>
        <div className="space-y-1 text-xs">
          <div className="flex items-center justify-between space-x-4">
            <span className="text-stone-500">Turnout:</span>
            <span className="font-extrabold text-emerald-700">{data.turnout}%</span>
          </div>
          <div className="flex items-center justify-between space-x-4">
            <span className="text-stone-500">Present:</span>
            <span className="font-semibold text-stone-800">
              {data.present} / {data.total || data.enrolled}
            </span>
          </div>
          {data.turnout >= threshold ? (
            <div className="mt-1 flex items-center space-x-1 text-[10px] font-bold text-emerald-700">
              <CheckCircle className="h-3 w-3" />
              <span>Above Minimum Threshold</span>
            </div>
          ) : (
            <div className="mt-1 flex items-center space-x-1 text-[10px] font-bold text-rose-600">
              <AlertTriangle className="h-3 w-3" />
              <span>Low Attendance Zone (&lt;{threshold}%)</span>
            </div>
          )}
        </div>
      </div>
    );
  }
  return null;
};

export default function AttendanceTrendsChart({
  weeklyData = DEFAULT_WEEKLY_DATA,
  semesterData = DEFAULT_SEMESTER_DATA,
  threshold = 75
}: {
  weeklyData?: WeeklyDataPoint[];
  semesterData?: SemesterDataPoint[];
  threshold?: number;
}) {
  const [chartMode, setChartMode] = useState<'timeline' | 'semesters'>('timeline');

  const safeWeeklyData = Array.isArray(weeklyData) ? weeklyData : DEFAULT_WEEKLY_DATA;
  const safeSemesterData = Array.isArray(semesterData) ? semesterData : DEFAULT_SEMESTER_DATA;

  return (
    <div className="rounded-3xl border border-stone-200/80 bg-white/85 p-4 sm:p-6 md:p-8 shadow-sm backdrop-blur-xl">
      {/* Header & Controls */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-5 sm:mb-6 pb-4 border-b border-stone-200/80">
        <div>
          <div className="flex items-center space-x-2">
            <TrendingUp className="h-5 w-5 text-emerald-600 shrink-0" />
            <h3 className="text-base font-extrabold text-stone-900">Department Turnout Overview</h3>
          </div>
          <p className="text-xs text-stone-500 mt-1">
            Weekday turnout trends and semester compliance against the {threshold}% cutoff.
          </p>
        </div>

        {/* Tab Controls - Apple Segmented Pill */}
        <div className="flex items-center space-x-1 bg-stone-100 p-1 rounded-full border border-stone-200/80 shrink-0 self-start sm:self-auto">
          <button
            onClick={() => setChartMode('timeline')}
            className={`flex items-center space-x-1.5 px-3 sm:px-3.5 py-1.5 rounded-full text-xs font-bold transition ${
              chartMode === 'timeline'
                ? 'bg-white text-stone-900 shadow-sm'
                : 'text-stone-500 hover:text-stone-900'
            }`}
          >
            <Calendar className="h-3.5 w-3.5 text-emerald-600" />
            <span>Weekly Trend</span>
          </button>
          <button
            onClick={() => setChartMode('semesters')}
            className={`flex items-center space-x-1.5 px-3 sm:px-3.5 py-1.5 rounded-full text-xs font-bold transition ${
              chartMode === 'semesters'
                ? 'bg-white text-stone-900 shadow-sm'
                : 'text-stone-500 hover:text-stone-900'
            }`}
          >
            <BarChart2 className="h-3.5 w-3.5 text-emerald-600" />
            <span>Semester Bars</span>
          </button>
        </div>
      </div>

      {/* Quick KPI Badges */}
      {safeWeeklyData.length > 0 && (
        <div className="grid grid-cols-3 gap-2 sm:gap-3 mb-5 sm:mb-6">
          <div className="rounded-2xl border border-stone-200/80 bg-stone-50/70 p-3 sm:p-3.5">
            <div className="text-[10px] sm:text-[11px] font-bold text-stone-500 truncate">Peak Turnout</div>
            <div className="text-base sm:text-lg font-extrabold text-emerald-700 mt-0.5">
              {Math.max(...safeWeeklyData.map(d => d.turnout)).toFixed(1)}%
            </div>
          </div>
          <div className="rounded-2xl border border-stone-200/80 bg-stone-50/70 p-3 sm:p-3.5">
            <div className="text-[10px] sm:text-[11px] font-bold text-stone-500 truncate">Weekly Avg</div>
            <div className="text-base sm:text-lg font-extrabold text-teal-700 mt-0.5">
              {(safeWeeklyData.reduce((acc, d) => acc + d.turnout, 0) / safeWeeklyData.length).toFixed(1)}%
            </div>
          </div>
          <div className="rounded-2xl border border-stone-200/80 bg-stone-50/70 p-3 sm:p-3.5">
            <div className="text-[10px] sm:text-[11px] font-bold text-stone-500 truncate">Compliance</div>
            <div className="text-base sm:text-lg font-extrabold text-sky-700 mt-0.5">
              {((safeWeeklyData.filter(d => d.turnout >= threshold).length / safeWeeklyData.length) * 100).toFixed(0)}% &ge; {threshold}%
            </div>
          </div>
        </div>
      )}

      {/* Chart Canvas Area */}
      <div className="h-60 sm:h-72 w-full">
        {chartMode === 'timeline' ? (
          safeWeeklyData.length === 0 ? (
            <div className="h-full rounded-2xl border border-dashed border-stone-200 bg-stone-50/60 flex flex-col items-center justify-center text-center px-4">
              <Calendar className="h-7 w-7 text-stone-300 mb-2" />
              <p className="text-xs font-semibold text-stone-600">No session attendance recorded yet</p>
              <p className="text-[11px] text-stone-400 mt-0.5">Daily attendance trajectory appears automatically after faculty complete sessions.</p>
            </div>
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={safeWeeklyData} margin={{ top: 10, right: 10, left: -18, bottom: 0 }}>
                <defs>
                  <linearGradient id="turnoutGradient" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#059669" stopOpacity={0.3} />
                    <stop offset="95%" stopColor="#059669" stopOpacity={0.0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" vertical={false} />
                <XAxis 
                  dataKey="day" 
                  stroke="#a8a29e" 
                  fontSize={11} 
                  tickLine={false}
                  axisLine={{ stroke: '#e7e5e4' }} 
                />
                <YAxis 
                  domain={[0, 100]} 
                  stroke="#a8a29e" 
                  fontSize={11} 
                  tickLine={false}
                  axisLine={{ stroke: '#e7e5e4' }}
                  tickFormatter={(val) => `${val}%`}
                />
                <Tooltip content={<CustomTooltip threshold={threshold} />} />
                <ReferenceLine 
                  y={threshold} 
                  stroke="#f43f5e" 
                  strokeDasharray="4 4" 
                  label={{ value: `${threshold}% Cutoff`, fill: '#e11d48', fontSize: 10, position: 'insideBottomRight' }} 
                />
                <Area 
                  type="monotone" 
                  dataKey="turnout" 
                  stroke="#059669" 
                  strokeWidth={3} 
                  fillOpacity={1} 
                  fill="url(#turnoutGradient)" 
                  activeDot={{ r: 6, fill: '#10b981', stroke: '#ffffff', strokeWidth: 2 }}
                />
              </AreaChart>
            </ResponsiveContainer>
          )
        ) : safeSemesterData.length === 0 ? (
          <div className="h-full rounded-2xl border border-dashed border-stone-200 bg-stone-50/60 flex flex-col items-center justify-center text-center px-4">
            <BarChart2 className="h-7 w-7 text-stone-300 mb-2" />
            <p className="text-xs font-semibold text-stone-600">No semester attendance data available</p>
            <p className="text-[11px] text-stone-400 mt-0.5">Enroll students and record classes to compare semester-wise turnout.</p>
          </div>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={safeSemesterData} margin={{ top: 10, right: 10, left: -18, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" vertical={false} />
              <XAxis 
                dataKey="semester" 
                stroke="#a8a29e" 
                fontSize={11} 
                tickLine={false}
                axisLine={{ stroke: '#e7e5e4' }} 
              />
              <YAxis 
                domain={[0, 100]} 
                stroke="#a8a29e" 
                fontSize={11} 
                tickLine={false}
                axisLine={{ stroke: '#e7e5e4' }}
                tickFormatter={(val) => `${val}%`}
              />
              <Tooltip content={<CustomTooltip threshold={threshold} />} />
              <ReferenceLine 
                y={threshold} 
                stroke="#f43f5e" 
                strokeDasharray="4 4" 
                label={{ value: `${threshold}% Cutoff`, fill: '#e11d48', fontSize: 10, position: 'insideBottomRight' }} 
              />
              <Bar dataKey="turnout" radius={[8, 8, 0, 0]} maxBarSize={48}>
                {safeSemesterData.map((entry, index) => {
                  const color = entry.turnout >= 88 ? '#059669' : entry.turnout >= threshold ? '#0284c7' : '#e11d48';
                  return <Cell key={`cell-${index}`} fill={color} />;
                })}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  );
}
