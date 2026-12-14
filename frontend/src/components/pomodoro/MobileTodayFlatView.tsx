import React, { useEffect, useMemo, useState } from 'react'
import {
  Ban,
  Bike,
  Calendar,
  Check,
  CheckCircle2,
  GraduationCap,
  LayoutGrid,
  Play,
  Plus,
  RefreshCw,
  Trash2,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  focusService,
  type DailyMatrixTask,
  type GigShiftPlan,
  type SchoolScheduleItem,
} from '@/services/focusService'
import type {
  SchoolAttendanceItem,
  SchoolAttendanceStatus,
} from '@/utils/phenikaaSchedules'
import { getLocalTodayYmd } from '@/utils/deadlineUtils'
import { parseVietnameseMoney } from '@/utils/moneyUtils'
import { getMondayOfWeek } from './SchoolWeeklyTimetable'

interface MobileTodayFlatViewProps {
  onStartPomodoroWithTask?: (goalId: number | null, taskTitle: string) => void
  onOpenFullTimetable?: () => void
  onOpenFullMatrix?: () => void
  onOpenGigPlanner?: () => void
  onDataChanged?: () => void
}

const WEEKDAY_SHORT: Array<{ dow: number; short: string; full: string }> = [
  { dow: 2, short: 'T2', full: 'Thứ 2' },
  { dow: 3, short: 'T3', full: 'Thứ 3' },
  { dow: 4, short: 'T4', full: 'Thứ 4' },
  { dow: 5, short: 'T5', full: 'Thứ 5' },
  { dow: 6, short: 'T6', full: 'Thứ 6' },
  { dow: 7, short: 'T7', full: 'Thứ 7' },
  { dow: 8, short: 'CN', full: 'Chủ Nhật' },
]

function formatYmd(d: Date): string {
  const yy = d.getFullYear()
  const mm = String(d.getMonth() + 1).padStart(2, '0')
  const dd = String(d.getDate()).padStart(2, '0')
  return `${yy}-${mm}-${dd}`
}

export const MobileTodayFlatView: React.FC<MobileTodayFlatViewProps> = ({
  onStartPomodoroWithTask,
  onOpenFullTimetable,
  onOpenFullMatrix,
  onOpenGigPlanner,
  onDataChanged,
}) => {
  const todayYmd = useMemo(() => getLocalTodayYmd(), [])
  const [selectedDate, setSelectedDate] = useState<string>(todayYmd)
  const [schedules, setSchedules] = useState<SchoolScheduleItem[]>([])
  const [attendanceItems, setAttendanceItems] = useState<SchoolAttendanceItem[]>([])
  const [shifts, setShifts] = useState<GigShiftPlan[]>([])
  const [tasks, setTasks] = useState<DailyMatrixTask[]>([])
  const [loading, setLoading] = useState<boolean>(false)

  // Quick inline task add
  const [newTaskTitle, setNewTaskTitle] = useState<string>('')
  const [newTaskQuadrant, setNewTaskQuadrant] = useState<number>(1)
  const [addingTask, setAddingTask] = useState<boolean>(false)

  // Quick inline gig shift complete
  const [completingShiftId, setCompletingShiftId] = useState<number | null>(null)
  const [shiftEarnedInput, setShiftEarnedInput] = useState<string>('')
  const [busyKey, setBusyKey] = useState<string | null>(null)

  const weekDays = useMemo(() => {
    const [y, m, d] = selectedDate.split('-').map(Number)
    const ref = y && m && d ? new Date(y, m - 1, d) : new Date()
    const monday = getMondayOfWeek(ref)
    return WEEKDAY_SHORT.map((w, idx) => {
      const dt = new Date(monday)
      dt.setDate(monday.getDate() + idx)
      const ymd = formatYmd(dt)
      return {
        ...w,
        ymd,
        dayNum: String(dt.getDate()).padStart(2, '0'),
        monthNum: String(dt.getMonth() + 1).padStart(2, '0'),
      }
    })
  }, [selectedDate])

  const weekStart = weekDays[0]?.ymd || todayYmd
  const weekEnd = weekDays[6]?.ymd || todayYmd

  const loadDayBundle = async (dateStr: string = selectedDate) => {
    setLoading(true)
    try {
      const [schedRes, attRes, shiftRes, taskRes] = await Promise.allSettled([
        typeof focusService.getSchoolSchedules === 'function'
          ? focusService.getSchoolSchedules()
          : Promise.resolve([]),
        typeof focusService.getSchoolAttendance === 'function'
          ? focusService.getSchoolAttendance(weekStart, weekEnd)
          : Promise.resolve({ items: [] }),
        typeof focusService.getGigShifts === 'function'
          ? focusService.getGigShifts(weekStart, weekEnd)
          : Promise.resolve([]),
        typeof focusService.getMatrixTasks === 'function'
          ? focusService.getMatrixTasks(dateStr)
          : Promise.resolve([]),
      ])

      if (schedRes.status === 'fulfilled' && Array.isArray(schedRes.value)) {
        setSchedules(schedRes.value)
      }
      if (attRes.status === 'fulfilled' && attRes.value?.items) {
        setAttendanceItems(attRes.value.items)
      }
      if (shiftRes.status === 'fulfilled' && Array.isArray(shiftRes.value)) {
        setShifts(shiftRes.value)
      }
      if (taskRes.status === 'fulfilled' && Array.isArray(taskRes.value)) {
        setTasks(taskRes.value)
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadDayBundle(selectedDate)
  }, [selectedDate, weekStart, weekEnd])

  useEffect(() => {
    if (import.meta.env.MODE === 'test') return
    const syncLive = () => {
      if (document.visibilityState === 'visible') {
        loadDayBundle(selectedDate)
      }
    }
    window.addEventListener('focus', syncLive)
    document.addEventListener('visibilitychange', syncLive)
    const timer = window.setInterval(syncLive, 15000)
    return () => {
      window.removeEventListener('focus', syncLive)
      document.removeEventListener('visibilitychange', syncLive)
      window.clearInterval(timer)
    }
  }, [selectedDate])

  const selectedDow = useMemo(() => {
    const found = weekDays.find((w) => w.ymd === selectedDate)
    return found ? found.dow : 2
  }, [weekDays, selectedDate])

  const dayClasses = useMemo(() => {
    return schedules
      .filter((s) => {
        if (!s.is_active || s.day_of_week !== selectedDow) return false
        if (s.start_date && selectedDate < s.start_date) return false
        if (s.end_date && selectedDate > s.end_date) return false
        return true
      })
      .sort((a, b) => (a.start_time || '').localeCompare(b.start_time || ''))
  }, [schedules, selectedDow, selectedDate])

  const dayShifts = useMemo(
    () =>
      shifts
        .filter((sp) => sp.shift_date.slice(0, 10) === selectedDate && sp.status !== 'skipped')
        .sort((a, b) => a.start_time.localeCompare(b.start_time)),
    [shifts, selectedDate]
  )

  const attendanceMap = useMemo(() => {
    const map = new Map<number, SchoolAttendanceItem>()
    for (const it of attendanceItems) {
      if (it.class_date.slice(0, 10) === selectedDate) {
        map.set(it.schedule_id, it)
      }
    }
    return map
  }, [attendanceItems, selectedDate])

  const handleAttendanceToggle = async (
    scheduleId: number,
    status: SchoolAttendanceStatus
  ) => {
    if (typeof focusService.toggleSchoolAttendance !== 'function') return
    setBusyKey(`att-${scheduleId}`)
    try {
      await focusService.toggleSchoolAttendance({
        schedule_id: scheduleId,
        class_date: selectedDate,
        status,
      })
      toast.success(
        status === 'attended'
          ? 'Đã điểm danh đi học! ✅'
          : status === 'cancelled'
          ? 'Đã báo nghỉ buổi học này.'
          : 'Đã đặt lại trạng thái.'
      )
      await loadDayBundle(selectedDate)
      onDataChanged?.()
    } catch {
      toast.error('Không thể cập nhật điểm danh!')
    } finally {
      setBusyKey(null)
    }
  }

  const handleAddTask = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newTaskTitle.trim()) return
    setAddingTask(true)
    try {
      await focusService.createMatrixTask({
        title: newTaskTitle.trim(),
        quadrant: newTaskQuadrant,
        date: selectedDate,
      })
      setNewTaskTitle('')
      toast.success('Đã thêm việc cần làm!')
      await loadDayBundle(selectedDate)
      onDataChanged?.()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Không thể thêm công việc!')
    } finally {
      setAddingTask(false)
    }
  }

  const handleToggleTask = async (task: DailyMatrixTask) => {
    setBusyKey(`task-${task.id}`)
    try {
      const updated = await focusService.toggleMatrixTask(task.id)
      setTasks((prev) => prev.map((t) => (t.id === task.id ? updated : t)))
      if (updated.is_completed) {
        toast.success(`Đã xong: ${updated.title} 🎉`)
      }
      onDataChanged?.()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Không thể cập nhật việc!')
    } finally {
      setBusyKey(null)
    }
  }

  const handleDeleteTask = async (task: DailyMatrixTask) => {
    setBusyKey(`del-${task.id}`)
    try {
      await focusService.deleteMatrixTask(task.id)
      setTasks((prev) => prev.filter((t) => t.id !== task.id))
      toast.success('Đã xóa công việc!')
      onDataChanged?.()
    } catch {
      toast.error('Không thể xóa việc!')
    } finally {
      setBusyKey(null)
    }
  }

  const handleCompleteShiftInline = async (sp: GigShiftPlan) => {
    const amt = parseVietnameseMoney(shiftEarnedInput)
    if (!Number.isFinite(amt) || amt <= 0) {
      toast.error('Nhập số tiền thực kiếm hợp lệ (VD: 320k, 400k)!')
      return
    }
    setBusyKey(`shift-${sp.id}`)
    try {
      const res = await focusService.completeGigShift(sp.id, { earned_amount: amt })
      toast.success(res.message || `Đã chốt ca +${amt.toLocaleString('vi-VN')}đ!`)
      setCompletingShiftId(null)
      setShiftEarnedInput('')
      await loadDayBundle(selectedDate)
      onDataChanged?.()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Không thể chốt ca chạy!')
    } finally {
      setBusyKey(null)
    }
  }

  const activeWeekdayInfo = weekDays.find((w) => w.ymd === selectedDate)

  return (
    <div className="mt-6 rounded-3xl border border-white/15 bg-slate-900/95 backdrop-blur-xl p-4 sm:p-5 shadow-2xl space-y-4 text-white animate-in fade-in duration-200">
      {/* Header + Thanh chọn nhanh T2..CN bằng 1 ngón cái */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-base sm:text-lg font-black text-white flex items-center gap-2">
            <Calendar className="w-5 h-5 text-cyan-400" />
            <span>
              Lịch & Việc Cần Làm — {activeWeekdayInfo?.full || 'Hôm nay'} (
              {selectedDate.slice(8, 10)}/{selectedDate.slice(5, 7)})
            </span>
          </h3>
          <p className="text-xs text-slate-400">
            Mọi việc trong ngày trên 1 mặt phẳng: Điểm danh học • Chốt ca chạy • Tick việc xong
          </p>
        </div>

        <div className="flex items-center gap-1.5">
          {selectedDate !== todayYmd && (
            <button
              type="button"
              onClick={() => setSelectedDate(todayYmd)}
              className="px-2.5 py-1 text-xs font-bold rounded-xl bg-cyan-500 text-slate-950 cursor-pointer"
            >
              Về hôm nay
            </button>
          )}
          <button
            type="button"
            onClick={() => loadDayBundle(selectedDate)}
            className="p-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 cursor-pointer"
            title="Làm mới"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Dải 7 nút T2..CN vừa khít màn hình điện thoại (không cần kéo ngang bảng) */}
      <div className="grid grid-cols-7 gap-1 sm:gap-2">
        {weekDays.map((w) => {
          const isSelected = w.ymd === selectedDate
          const isToday = w.ymd === todayYmd
          return (
            <button
              key={w.ymd}
              type="button"
              onClick={() => setSelectedDate(w.ymd)}
              className={`py-2 px-1 rounded-2xl border text-center transition cursor-pointer flex flex-col items-center justify-center ${
                isSelected
                  ? 'bg-gradient-to-b from-cyan-400 to-blue-600 text-white border-cyan-300 shadow-lg shadow-cyan-500/25 font-black'
                  : isToday
                  ? 'bg-amber-500/15 text-amber-300 border-amber-400/50 font-bold'
                  : 'bg-slate-800/80 text-slate-300 border-slate-700/70 hover:bg-slate-800'
              }`}
            >
              <span className="text-[11px] leading-tight">{w.short}</span>
              <span className="text-xs sm:text-sm font-mono mt-0.5">{w.dayNum}</span>
            </button>
          )
        })}
      </div>

      {/* ── KHỐI 1: LỊCH HỌC TRƯỜNG & ĐIỂM DANH 1 CHẠM ── */}
      <div className="rounded-2xl border border-sky-500/25 bg-sky-950/20 p-3.5 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="text-xs font-extrabold text-sky-300 flex items-center gap-1.5">
            <GraduationCap className="w-4 h-4" />
            🎓 Lịch Học Trường ({dayClasses.length} môn)
          </span>
          {onOpenFullTimetable && (
            <button
              type="button"
              onClick={onOpenFullTimetable}
              className="text-[11px] font-semibold text-sky-300 hover:underline cursor-pointer"
            >
              Xem TKB cả tuần →
            </button>
          )}
        </div>

        {dayClasses.length === 0 ? (
          <p className="text-xs text-slate-400 py-1">
            ✨ Ngày này trống lịch học trên trường.
          </p>
        ) : (
          <div className="space-y-2">
            {dayClasses.map((cls) => {
              const att = attendanceMap.get(cls.id)
              const st = att?.status || 'pending'
              return (
                <div
                  key={cls.id}
                  className="p-3 rounded-xl bg-slate-900/90 border border-slate-700/80 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5"
                >
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-xs font-mono font-bold px-2 py-0.5 rounded-md bg-sky-500/20 text-sky-300">
                        {cls.start_time} - {cls.end_time}
                      </span>
                      {cls.room && (
                        <span className="text-[11px] font-semibold text-amber-300">
                          📍 Phòng {cls.room}
                        </span>
                      )}
                    </div>
                    <div className="text-sm font-bold text-white mt-1">{cls.course_name}</div>
                  </div>

                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      disabled={busyKey === `att-${cls.id}`}
                      onClick={() =>
                        handleAttendanceToggle(
                          cls.id,
                          st === 'attended' ? 'pending' : 'attended'
                        )
                      }
                      className={`px-3 py-1.5 rounded-xl text-xs font-bold flex items-center gap-1 transition cursor-pointer ${
                        st === 'attended'
                          ? 'bg-emerald-500 text-slate-950 shadow-sm'
                          : 'bg-slate-800 text-emerald-300 border border-emerald-500/40 hover:bg-emerald-500/20'
                      }`}
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      <span>{st === 'attended' ? 'Đã đi học' : 'Điểm danh'}</span>
                    </button>
                    <button
                      type="button"
                      disabled={busyKey === `att-${cls.id}`}
                      onClick={() =>
                        handleAttendanceToggle(
                          cls.id,
                          st === 'cancelled' ? 'pending' : 'cancelled'
                        )
                      }
                      className={`px-2.5 py-1.5 rounded-xl text-xs font-semibold flex items-center gap-1 transition cursor-pointer ${
                        st === 'cancelled'
                          ? 'bg-rose-500/30 text-rose-200 border border-rose-400/50'
                          : 'bg-slate-800 text-slate-400 border border-slate-700 hover:text-rose-300'
                      }`}
                    >
                      <Ban className="w-3.5 h-3.5" />
                      <span>Nghỉ</span>
                    </button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* ── KHỐI 2: CA CHẠY SHIP / LÀM THÊM TRONG NGÀY ── */}
      <div className="rounded-2xl border border-emerald-500/25 bg-emerald-950/20 p-3.5 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="text-xs font-extrabold text-emerald-300 flex items-center gap-1.5">
            <Bike className="w-4 h-4" />
            🛵 Ca Chạy Mục Tiêu ({dayShifts.length} ca)
          </span>
          {onOpenGigPlanner && (
            <button
              type="button"
              onClick={onOpenGigPlanner}
              className="text-[11px] font-semibold text-emerald-300 hover:underline cursor-pointer"
            >
              + Lên lịch ca chạy →
            </button>
          )}
        </div>

        {dayShifts.length === 0 ? (
          <p className="text-xs text-slate-400 py-1">
            Chưa lên ca chạy nào cho ngày này (hoặc nhắn Telegram: <i>&quot;nay chạy ship được 300k&quot;</i> để chốt thẳng!).
          </p>
        ) : (
          <div className="space-y-2">
            {dayShifts.map((sp) => {
              const isDone = sp.status === 'completed' || sp.status === 'spent'
              return (
                <div
                  key={sp.id}
                  className="p-3 rounded-xl bg-slate-900/90 border border-slate-700/80 space-y-2"
                >
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-mono font-bold text-emerald-300">
                          {sp.start_time} - {sp.end_time}
                        </span>
                        {sp.target_amount > 0 && (
                          <span className="text-[11px] text-amber-300 font-mono">
                            Chỉ tiêu: {sp.target_amount.toLocaleString('vi-VN')}đ
                          </span>
                        )}
                      </div>
                      <div className="text-sm font-bold text-white mt-0.5">
                        {sp.icon || '🛵'} {sp.title}
                      </div>
                    </div>

                    {isDone ? (
                      <span className="px-3 py-1 rounded-xl bg-emerald-500/20 text-emerald-300 border border-emerald-400/40 text-xs font-bold self-start sm:self-center">
                        ✅ Đã chốt +{sp.earned_amount.toLocaleString('vi-VN')}đ
                      </span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => {
                          setCompletingShiftId(completingShiftId === sp.id ? null : sp.id)
                          setShiftEarnedInput(sp.target_amount > 0 ? String(sp.target_amount) : '')
                        }}
                        className="px-3 py-1.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold cursor-pointer self-start sm:self-center"
                      >
                        💰 Chốt tiền ca này
                      </button>
                    )}
                  </div>

                  {completingShiftId === sp.id && !isDone && (
                    <div className="flex items-center gap-2 pt-1">
                      <input
                        type="text"
                        inputMode="decimal"
                        value={shiftEarnedInput}
                        onChange={(e) => setShiftEarnedInput(e.target.value)}
                        placeholder="Kiếm được bao nhiêu? (VD: 320k)"
                        className="flex-1 px-3 py-1.5 text-xs font-mono font-bold rounded-xl bg-slate-800 border border-slate-600 text-white"
                      />
                      <button
                        type="button"
                        disabled={busyKey === `shift-${sp.id}`}
                        onClick={() => handleCompleteShiftInline(sp)}
                        className="px-3.5 py-1.5 rounded-xl bg-emerald-500 text-slate-950 text-xs font-extrabold cursor-pointer"
                      >
                        Chốt
                      </button>
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}
      </div>

      {/* ── KHỐI 3: VIỆC CẦN LÀM TRONG NGÀY (TICK XONG / THÊM NHANH 1 CHẠM) ── */}
      <div className="rounded-2xl border border-amber-500/25 bg-amber-950/15 p-3.5 space-y-3">
        <div className="flex items-center justify-between">
          <span className="text-xs font-extrabold text-amber-300 flex items-center gap-1.5">
            <LayoutGrid className="w-4 h-4" />
            🔥 Việc Cần Làm ({tasks.filter((t) => !t.is_completed).length} chưa xong / {tasks.length})
          </span>
          {onOpenFullMatrix && (
            <button
              type="button"
              onClick={onOpenFullMatrix}
              className="text-[11px] font-semibold text-amber-300 hover:underline cursor-pointer"
            >
              Mở Ma trận 4 Ô →
            </button>
          )}
        </div>

        {/* Ô gõ thêm việc nhanh ngay tại chỗ */}
        <form onSubmit={handleAddTask} className="flex items-center gap-1.5">
          <select
            value={newTaskQuadrant}
            onChange={(e) => setNewTaskQuadrant(Number(e.target.value))}
            className="px-2 py-2 text-xs font-bold rounded-xl bg-slate-800 border border-slate-700 text-amber-300 shrink-0"
            title="Mức ưu tiên"
          >
            <option value={1}>🔥 Ô 1 (Gấp)</option>
            <option value={2}>🎯 Ô 2 (Quan trọng)</option>
            <option value={3}>⚡ Ô 3</option>
            <option value={4}>🌱 Ô 4</option>
          </select>
          <input
            type="text"
            value={newTaskTitle}
            onChange={(e) => setNewTaskTitle(e.target.value)}
            placeholder="Thêm nhanh việc cần làm..."
            className="flex-1 min-w-0 px-3 py-2 text-xs rounded-xl bg-slate-900 border border-slate-700 text-white placeholder:text-slate-500"
          />
          <button
            type="submit"
            disabled={addingTask || !newTaskTitle.trim()}
            className="px-3 py-2 rounded-xl bg-amber-400 hover:bg-amber-300 text-slate-950 text-xs font-extrabold flex items-center gap-1 shrink-0 cursor-pointer disabled:opacity-40"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Thêm</span>
          </button>
        </form>

        {tasks.length === 0 ? (
          <p className="text-xs text-slate-400 py-2 text-center">
            Chưa có công việc nào trong ngày này. Gõ ở ô trên để thêm ngay 1 chạm!
          </p>
        ) : (
          <div className="space-y-1.5">
            {tasks.map((t) => (
              <div
                key={t.id}
                className={`p-2.5 rounded-xl border flex items-center justify-between gap-2 transition ${
                  t.is_completed
                    ? 'bg-slate-900/40 border-slate-800 opacity-65'
                    : 'bg-slate-900/90 border-slate-700/80'
                }`}
              >
                <button
                  type="button"
                  disabled={busyKey === `task-${t.id}`}
                  onClick={() => handleToggleTask(t)}
                  className="flex items-center gap-2.5 min-w-0 flex-1 text-left cursor-pointer"
                >
                  <span
                    className={`w-5 h-5 rounded-lg border flex items-center justify-center shrink-0 ${
                      t.is_completed
                        ? 'bg-emerald-500 border-emerald-400 text-slate-950'
                        : 'border-slate-500 hover:border-amber-400'
                    }`}
                  >
                    {t.is_completed && <Check className="w-3.5 h-3.5 stroke-[3]" />}
                  </span>
                  <div className="min-w-0">
                    <span
                      className={`text-xs sm:text-sm font-semibold block break-words ${
                        t.is_completed ? 'line-through text-slate-400' : 'text-white'
                      }`}
                    >
                      {t.title}
                    </span>
                    <span className="text-[10px] text-amber-300/80">Ô {t.quadrant}</span>
                  </div>
                </button>

                <div className="flex items-center gap-1 shrink-0">
                  {!t.is_completed && onStartPomodoroWithTask && (
                    <button
                      type="button"
                      onClick={() => onStartPomodoroWithTask(t.goal_id ?? null, t.title)}
                      className="px-2.5 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-300 border border-cyan-500/30 text-[11px] font-bold flex items-center gap-1 cursor-pointer"
                      title="Nhảy sang Pomodoro cày việc này ngay"
                    >
                      <Play className="w-3 h-3 fill-current" />
                      <span className="hidden sm:inline">Học</span>
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busyKey === `del-${t.id}`}
                    onClick={() => handleDeleteTask(t)}
                    className="p-1.5 rounded-lg text-slate-500 hover:text-rose-400 cursor-pointer"
                    title="Xóa việc"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
