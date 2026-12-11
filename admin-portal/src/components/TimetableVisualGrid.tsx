'use client';

import React, { useMemo } from 'react';
import { Clock, MapPin, UserCheck, Edit3, Trash2, Plus, BookOpen } from 'lucide-react';

const DAYS_ORDER = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

function parseMins(tStr?: string): number | null {
  if (!tStr) return null;
  const s = tStr.trim().toUpperCase();
  const ampm = s.match(/^(\d{1,2}):(\d{2})\s*(AM|PM)$/);
  if (ampm) {
    let h = parseInt(ampm[1], 10);
    const m = parseInt(ampm[2], 10);
    if (ampm[3] === 'AM' && h === 12) h = 0;
    if (ampm[3] === 'PM' && h !== 12) h += 12;
    return h * 60 + m;
  }
  const h24 = s.match(/^(\d{1,2}):(\d{2})$/);
  if (h24) return parseInt(h24[1], 10) * 60 + parseInt(h24[2], 10);
  return null;
}

function getTypeStyle(type?: string) {
  const t = (type || 'lecture').toLowerCase();
  if (t.includes('practical') || t.includes('lab')) {
    return {
      card: 'bg-emerald-50/90 hover:bg-emerald-50 border-emerald-200 border-l-4 border-l-emerald-600 text-emerald-950',
      badge: 'bg-emerald-100 text-emerald-800 border-emerald-300/70',
      label: 'Lab',
    };
  }
  if (t.includes('tutorial')) {
    return {
      card: 'bg-violet-50/90 hover:bg-violet-50 border-violet-200 border-l-4 border-l-violet-600 text-violet-950',
      badge: 'bg-violet-100 text-violet-800 border-violet-300/70',
      label: 'Tutorial',
    };
  }
  return {
    card: 'bg-sky-50/90 hover:bg-sky-50 border-sky-200 border-l-4 border-l-sky-600 text-sky-950',
    badge: 'bg-sky-100 text-sky-800 border-sky-300/70',
    label: 'Lecture',
  };
}

interface TimetableVisualGridProps {
  schedule: Record<string, any[]>;
  onEditSlot?: (slot: any) => void;
  onDeleteSlot?: (slotId: number) => void;
  onAddForDay?: (day: string) => void;
  readOnly?: boolean;
}

export default function TimetableVisualGrid({
  schedule,
  onEditSlot,
  onDeleteSlot,
  onAddForDay,
  readOnly = false,
}: TimetableVisualGridProps) {
  const todayIst = useMemo(() => {
    try {
      return new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', weekday: 'long' }).format(new Date());
    } catch {
      return '';
    }
  }, []);

  const summary = useMemo(() => {
    let totalSlots = 0;
    let totalMins = 0;
    let labCount = 0;
    const subjects = new Set<string>();
    for (const day of DAYS_ORDER) {
      const list = schedule[day] || [];
      totalSlots += list.length;
      for (const s of list) {
        totalMins += Number(s.duration_minutes) || 60;
        const stype = String(s.session_type || '').toLowerCase();
        if (stype.includes('practical') || stype.includes('lab')) labCount += 1;
        if (s.subject_name) subjects.add(s.subject_name);
      }
    }
    return {
      totalSlots,
      totalHours: (totalMins / 60).toFixed(1),
      labCount,
      lectureCount: totalSlots - labCount,
      subjectCount: subjects.size,
    };
  }, [schedule]);

  return (
    <div className="space-y-4">
      {/* Weekly Workload Summary Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="rounded-2xl bg-stone-50/90 border border-stone-200/80 px-4 py-3">
          <span className="text-[10px] font-bold uppercase tracking-wider text-stone-400">Weekly Sessions</span>
          <p className="text-lg font-extrabold text-stone-900 font-mono mt-0.5">{summary.totalSlots}</p>
        </div>
        <div className="rounded-2xl bg-sky-50/70 border border-sky-200/70 px-4 py-3">
          <span className="text-[10px] font-bold uppercase tracking-wider text-sky-700">Teaching Load</span>
          <p className="text-lg font-extrabold text-sky-950 font-mono mt-0.5">{summary.totalHours} hrs/wk</p>
        </div>
        <div className="rounded-2xl bg-emerald-50/70 border border-emerald-200/70 px-4 py-3">
          <span className="text-[10px] font-bold uppercase tracking-wider text-emerald-700">Lectures vs Labs</span>
          <p className="text-lg font-extrabold text-emerald-950 font-mono mt-0.5">
            {summary.lectureCount}L • {summary.labCount}P
          </p>
        </div>
        <div className="rounded-2xl bg-violet-50/70 border border-violet-200/70 px-4 py-3">
          <span className="text-[10px] font-bold uppercase tracking-wider text-violet-700">Unique Courses</span>
          <p className="text-lg font-extrabold text-violet-950 font-mono mt-0.5">{summary.subjectCount}</p>
        </div>
      </div>

      {/* Horizontal-Scrollable 6-Column Apple Calendar Weekly Matrix */}
      <div className="overflow-x-auto pb-2 -mx-1 px-1">
        <div className="min-w-[920px] grid grid-cols-6 gap-3">
          {DAYS_ORDER.map((day) => {
            const isToday = day === todayIst;
            const slots = [...(schedule[day] || [])].sort((a, b) => {
              const ma = parseMins(a.start_time) ?? 9999;
              const mb = parseMins(b.start_time) ?? 9999;
              return ma - mb || (a.slot_index || 0) - (b.slot_index || 0);
            });

            return (
              <div
                key={day}
                className={`rounded-2xl border p-3 flex flex-col min-h-[260px] transition ${
                  isToday
                    ? 'bg-amber-50/35 border-amber-300/90 ring-1 ring-amber-300/40'
                    : 'bg-stone-50/60 border-stone-200/80'
                }`}
              >
                {/* Day Column Header */}
                <div className="flex items-center justify-between pb-2.5 mb-2.5 border-b border-stone-200/80">
                  <div className="flex items-center space-x-1.5">
                    <span className="text-xs font-extrabold text-stone-900">{day.slice(0, 3)}</span>
                    {isToday && (
                      <span className="text-[9px] font-black uppercase px-1.5 py-0.5 rounded-full bg-amber-400 text-stone-950">
                        Today
                      </span>
                    )}
                  </div>
                  <span className="text-[10px] font-mono font-bold text-stone-500 bg-white px-2 py-0.5 rounded-full border border-stone-200/80">
                    {slots.length}
                  </span>
                </div>

                {/* Day Time-Blocks Stack */}
                <div className="space-y-2.5 flex-1">
                  {slots.length === 0 ? (
                    <div className="h-36 flex flex-col items-center justify-center text-center border border-dashed border-stone-200 rounded-xl bg-white/50 p-2">
                      <span className="text-[11px] font-medium text-stone-400">No classes</span>
                      {!readOnly && onAddForDay && (
                        <button
                          type="button"
                          onClick={() => onAddForDay(day)}
                          className="mt-2 inline-flex items-center space-x-1 px-2.5 py-1 rounded-lg bg-stone-900 hover:bg-stone-800 text-white text-[10px] font-bold transition cursor-pointer"
                        >
                          <Plus className="h-3 w-3" />
                          <span>Add</span>
                        </button>
                      )}
                    </div>
                  ) : (
                    slots.map((slot) => {
                      const st = getTypeStyle(slot.session_type);
                      return (
                        <div
                          key={slot.id}
                          className={`group rounded-xl border p-2.5 space-y-1.5 transition shadow-2xs ${st.card}`}
                        >
                          <div className="flex items-center justify-between gap-1">
                            <span className="text-[10px] font-mono font-bold inline-flex items-center gap-1 opacity-85">
                              <Clock className="h-2.5 w-2.5 shrink-0" />
                              <span>{slot.start_time}</span>
                            </span>
                            <span className={`text-[9px] font-bold px-1.5 py-0.5 rounded-md border ${st.badge}`}>
                              {slot.duration_minutes || 60}m
                              {slot.sub_batch && slot.sub_batch !== 'All' ? ` • ${slot.sub_batch}` : ''}
                            </span>
                          </div>

                          <p className="text-xs font-extrabold leading-snug line-clamp-2 flex items-start gap-1">
                            <BookOpen className="h-3 w-3 mt-0.5 shrink-0 opacity-60" />
                            <span>{slot.subject_name}</span>
                          </p>

                          <div className="space-y-0.5 text-[10px] opacity-80">
                            <p className="truncate flex items-center gap-1 font-medium">
                              <UserCheck className="h-2.5 w-2.5 shrink-0" />
                              <span>{slot.teacher_name || 'Faculty'}</span>
                            </p>
                            <p className="truncate flex items-center gap-1 font-mono">
                              <MapPin className="h-2.5 w-2.5 shrink-0" />
                              <span>{slot.room_number || 'LH-101'} • ends {slot.end_time}</span>
                            </p>
                          </div>

                          {!readOnly && (onEditSlot || onDeleteSlot) && (
                            <div className="pt-1.5 mt-1 border-t border-black/10 flex items-center justify-end gap-1 opacity-100 sm:opacity-0 sm:group-hover:opacity-100 group-focus-within:opacity-100 transition-opacity">
                              {onEditSlot && (
                                <button
                                  type="button"
                                  onClick={() => onEditSlot(slot)}
                                  className="p-1 rounded-md bg-white/80 hover:bg-white text-stone-700 hover:text-stone-900 transition cursor-pointer"
                                  title="Edit Slot"
                                >
                                  <Edit3 className="h-3 w-3" />
                                </button>
                              )}
                              {onDeleteSlot && (
                                <button
                                  type="button"
                                  onClick={() => onDeleteSlot(slot.id)}
                                  className="p-1 rounded-md bg-white/80 hover:bg-rose-50 text-rose-600 transition cursor-pointer"
                                  title="Move to 7-Day Recovery Bin"
                                >
                                  <Trash2 className="h-3 w-3" />
                                </button>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })
                  )}
                </div>

                {!readOnly && slots.length > 0 && onAddForDay && (
                  <button
                    type="button"
                    onClick={() => onAddForDay(day)}
                    className="mt-2.5 w-full py-1.5 rounded-xl border border-dashed border-stone-300 hover:border-stone-500 text-[10px] font-bold text-stone-500 hover:text-stone-900 flex items-center justify-center space-x-1 transition cursor-pointer bg-white/40 hover:bg-white"
                  >
                    <Plus className="h-3 w-3" />
                    <span>Add Slot</span>
                  </button>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Color Legend */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-stone-500 pt-1">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-sky-600" />
            <span className="font-semibold text-stone-700">Theory Lecture</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-emerald-600" />
            <span className="font-semibold text-stone-700">Practical / Lab</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-violet-600" />
            <span className="font-semibold text-stone-700">Tutorial</span>
          </span>
        </div>
        <span className="text-[10px] text-stone-400">
          {readOnly ? 'Slots sorted chronologically by class timing' : 'Slots sorted chronologically • Deleted slots stay 7 days in Recovery Bin'}
        </span>
      </div>
    </div>
  );
}
