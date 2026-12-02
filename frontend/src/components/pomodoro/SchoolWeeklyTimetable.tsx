import React, { useMemo, useState, useEffect, startTransition } from 'react'
import {
  Ban,
  Check,
  ChevronLeft,
  ChevronRight,
  Clock,
  GraduationCap,
  MapPin,
  Pencil,
  User,
} from 'lucide-react'
import type { DeadlineItem } from '@/utils/deadlineUtils'
import {
  OFFICIAL_PHENIKAA_K17_SCHEDULE,
  type SchoolScheduleItem,
  type SchoolAttendanceItem,
  type SchoolAttendanceStatus,
} from '@/utils/phenikaaSchedules'
import { focusService } from '@/services/focusService'

export type TimetableSession = 'morning' | 'afternoon' | 'evening' | 'allday'

export interface SchoolWeeklyTimetableProps {
  schedules?: SchoolScheduleItem[]
  items?: DeadlineItem[]
  todayYmd: string
  selectedDate?: string
  onSelectDate?: (dateYmd: string) => void
  onStartPomodoro?: (goalId: number) => void
  onComplete?: (item: DeadlineItem) => Promise<void> | void
  onReschedule?: (item: DeadlineItem, newDate: string) => Promise<void> | void
  onOpenQuickAdd?: (dateYmd: string) => void
  busyKey?: string | null
  attendanceItems?: SchoolAttendanceItem[]
  attendanceStats?: { attended_count: number; total_scheduled: number; attendance_rate: number }
  onToggleAttendance?: (
    scheduleId: number,
    classDate: string,
    nextStatus?: SchoolAttendanceStatus
  ) => Promise<void> | void
  onEditCourse?: (course: SchoolScheduleItem) => void
}

export function getMondayOfWeek(d: Date): Date {
  const date = new Date(d)
  const day = date.getDay()
  const diff = date.getDate() - day + (day === 0 ? -6 : 1)
  const monday = new Date(date.setDate(diff))
  monday.setHours(0, 0, 0, 0)
  return monday
}

export function formatWeekRange(monday: Date): string {
  const sunday = new Date(monday)
  sunday.setDate(monday.getDate() + 6)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `Tuần từ ${pad(monday.getDate())}/${pad(monday.getMonth() + 1)} đến ${pad(sunday.getDate())}/${pad(sunday.getMonth() + 1)}/${sunday.getFullYear()}`
}

export function classifyTimeSession(startTime?: string): TimetableSession {
  if (!startTime) return 'morning'
  const match = startTime.match(/(\d{1,2}):(\d{2})/)
  if (!match) return 'morning'
  const hour = parseInt(match[1], 10)
  const min = parseInt(match[2], 10)
  const totalMin = hour * 60 + min
  if (totalMin < 12 * 60 + 35) {
    return 'morning'
  }
  if (totalMin < 18 * 60) {
    return 'afternoon'
  }
  return 'evening'
}

export function classifyItemSession(item: DeadlineItem): TimetableSession {
  let timeStr = item.time_range || ''
  if (!timeStr && item.notes) {
    const match = item.notes.match(/(?:Giờ học|Thời gian|Khung giờ):\s*(\d{1,2}:\d{2})/i)
    if (match) timeStr = match[1]
  }
  if (!timeStr && item.title) {
    const match = item.title.match(/(\d{1,2}:\d{2})/i)
    if (match) timeStr = match[1]
  }
  if (timeStr) {
    return classifyTimeSession(timeStr)
  }
  if (item.type === 'school_class') {
    return 'morning'
  }
  return 'allday'
}

const SchoolWeeklyTimetableComponent: React.FC<SchoolWeeklyTimetableProps> = ({
  schedules = [],
  items = [],
  todayYmd,
  selectedDate,
  onSelectDate,
  onOpenQuickAdd,
  attendanceItems,
  attendanceStats,
  onToggleAttendance,
  onEditCourse,
}) => {
  const [currentWeekMonday, setCurrentWeekMonday] = useState<Date>(() => {
    const now = new Date()
    return getMondayOfWeek(now)
  })
  const [compactEmptyDays, setCompactEmptyDays] = useState<boolean>(false)
  const [fetchedSchedules, setFetchedSchedules] = useState<SchoolScheduleItem[]>([])
  const [localAttendanceItems, setLocalAttendanceItems] = useState<SchoolAttendanceItem[]>([])
  const [togglingKey, setTogglingKey] = useState<string | null>(null)

  useEffect(() => {
    if (schedules && schedules.length > 0) return
    if (typeof focusService.getSchoolSchedules !== 'function') return
    let mounted = true
    focusService
      .getSchoolSchedules()
      .then((data) => {
        if (mounted && Array.isArray(data) && data.length > 0) {
          setFetchedSchedules(data)
        }
      })
      .catch(() => {})
    return () => {
      mounted = false
    }
  }, [schedules])

  // 7 days of current week
  const weekDays = useMemo(() => {
    const days = []
    const dayLabels = ['Thứ 2', 'Thứ 3', 'Thứ 4', 'Thứ 5', 'Thứ 6', 'Thứ 7', 'Chủ Nhật']
    const pad = (n: number) => String(n).padStart(2, '0')
    for (let i = 0; i < 7; i++) {
      const d = new Date(currentWeekMonday)
      d.setDate(currentWeekMonday.getDate() + i)
      const ymd = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
      days.push({
        dayIndex: i,
        dayOfWeek: i + 2, // Thứ 2 = 2, Thứ 7 = 7, Chủ Nhật = 8
        label: dayLabels[i],
        date: d,
        ymd,
        displayDate: `${pad(d.getDate())}/${pad(d.getMonth() + 1)}`,
        isToday: ymd === todayYmd,
        isSelected: ymd === selectedDate,
      })
    }
    return days
  }, [currentWeekMonday, todayYmd, selectedDate])

  useEffect(() => {
    if (attendanceItems !== undefined) return
    if (typeof focusService.getSchoolAttendance !== 'function') return
    if (weekDays.length < 7) return
    let mounted = true
    focusService
      .getSchoolAttendance(weekDays[0].ymd, weekDays[6].ymd)
      .then((res) => {
        if (mounted && res && Array.isArray(res.items)) {
          setLocalAttendanceItems(res.items)
        }
      })
      .catch(() => {})
    return () => {
      mounted = false
    }
  }, [attendanceItems, weekDays])

  const attendanceLookup = useMemo(() => {
    const src = attendanceItems !== undefined ? attendanceItems : localAttendanceItems
    const map = new Map<string, SchoolAttendanceItem>()
    for (const item of src) {
      map.set(`${item.schedule_id}_${item.class_date}`, item)
    }
    return map
  }, [attendanceItems, localAttendanceItems])

  const handleAttendanceClick = async (
    scheduleId: number,
    classDate: string,
    nextStatus?: SchoolAttendanceStatus
  ) => {
    const key = `${scheduleId}_${classDate}`
    if (onToggleAttendance) {
      await onToggleAttendance(scheduleId, classDate, nextStatus)
      return
    }
    if (typeof focusService.toggleSchoolAttendance !== 'function') return
    try {
      setTogglingKey(key)
      const updated = await focusService.toggleSchoolAttendance({
        schedule_id: scheduleId,
        class_date: classDate,
        status: nextStatus,
      })
      setLocalAttendanceItems((prev) => {
        const filtered = prev.filter(
          (p) => !(p.schedule_id === scheduleId && p.class_date === classDate)
        )
        return [...filtered, updated]
      })
    } catch {
      // ignore fallback errors silently
    } finally {
      setTogglingKey(null)
    }
  }

  // Chỉ lấy Lịch học trường & Ca chạy kiếm tiền (TUYỆT ĐỐI KHÔNG LẤY MỤC TIÊU HOẶC TO-DO VÀO TKB)
  const academicItems = useMemo(() => {
    return items.filter(
      (it) => it.type === 'school_class' || it.type === 'gig_shift'
    )
  }, [items])

  const handlePrevWeek = () => {
    startTransition(() => {
      setCurrentWeekMonday((prev) => {
        const d = new Date(prev)
        d.setDate(d.getDate() - 7)
        if (onSelectDate) {
          const pad = (n: number) => String(n).padStart(2, '0')
          onSelectDate(`${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`)
        }
        return d
      })
    })
  }

  const handleNextWeek = () => {
    startTransition(() => {
      setCurrentWeekMonday((prev) => {
        const d = new Date(prev)
        d.setDate(d.getDate() + 7)
        if (onSelectDate) {
          const pad = (n: number) => String(n).padStart(2, '0')
          onSelectDate(`${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`)
        }
        return d
      })
    })
  }

  const handleCurrentWeek = () => {
    startTransition(() => {
      const nowMonday = getMondayOfWeek(new Date())
      setCurrentWeekMonday(nowMonday)
      if (onSelectDate) {
        onSelectDate(todayYmd)
      }
    })
  }

  // Fallback chuẩn thời khóa biểu Phenikaa K17 khi schedules chưa load hoặc trống
  const activeSchedules = useMemo(() => {
    if (schedules && schedules.length > 0) {
      return schedules
    }
    if (fetchedSchedules.length > 0) {
      return fetchedSchedules
    }
    return OFFICIAL_PHENIKAA_K17_SCHEDULE
  }, [schedules, fetchedSchedules])

  // Lấy các lớp học cho từng ngày theo thứ trong tuần (dayOfWeek: 2..8) và khung ngày học
  const getClassesForDay = (dow: number, ymd: string) => {
    if (activeSchedules && activeSchedules.length > 0) {
      return activeSchedules.filter((s) => {
        if (!s.is_active || s.day_of_week !== dow) return false
        if (s.start_date && ymd < s.start_date) return false
        if (s.end_date && ymd > s.end_date) return false
        return true
      })
    }

    return academicItems.filter((it) => it.date?.slice(0, 10) === ymd)
  }

  const displayedDays = useMemo(() => {
    if (!compactEmptyDays) return weekDays
    const nonEmpty = weekDays.filter((d) => getClassesForDay(d.dayOfWeek, d.ymd).length > 0)
    return nonEmpty.length > 0 ? nonEmpty : weekDays
  }, [compactEmptyDays, weekDays, activeSchedules, academicItems])

  // Count classes & attendance in week
  const weekItemCount = useMemo(() => {
    if (activeSchedules && activeSchedules.length > 0) {
      return activeSchedules.filter((s) => s.is_active).length
    }
    return academicItems.length
  }, [activeSchedules, academicItems])

  const computedAttendanceStats = useMemo(() => {
    if (attendanceStats) return attendanceStats
    let total = 0
    let attended = 0
    for (const d of weekDays) {
      const classes = getClassesForDay(d.dayOfWeek, d.ymd)
      for (const c of classes) {
        if ('type' in c) continue
        const att = attendanceLookup.get(`${c.id}_${d.ymd}`)
        if (att?.status === 'cancelled') continue
        total += 1
        if (att?.status === 'attended') attended += 1
      }
    }
    return {
      attended_count: attended,
      total_scheduled: total,
      attendance_rate: total > 0 ? Math.round((attended / total) * 100) : 0,
    }
  }, [attendanceStats, weekDays, activeSchedules, attendanceLookup])

  // Render thẻ môn học chuẩn Phenikaa + Nút điểm danh
  const renderCourseCard = (course: SchoolScheduleItem | DeadlineItem, key: string, dateYmd: string) => {
    const isDeadlineFormat = 'type' in course
    const sched = !isDeadlineFormat ? (course as SchoolScheduleItem) : null
    const att = sched ? attendanceLookup.get(`${sched.id}_${dateYmd}`) : undefined
    const attStatus: SchoolAttendanceStatus =
      att?.status ||
      (isDeadlineFormat ? (course as DeadlineItem).attendance_status || 'pending' : 'pending')

    const title = isDeadlineFormat
      ? (course as DeadlineItem).title.replace(/^📚\s*/, '')
      : sched!.course_name
    const timeRange =
      att?.override_time ||
      (isDeadlineFormat
        ? (course as DeadlineItem).time_range || 'Tiết học'
        : `${sched!.start_time} - ${sched!.end_time}`)
    const room =
      att?.override_room ||
      (isDeadlineFormat ? (course as DeadlineItem).room || '' : sched!.room || '')
    let lecturer = !isDeadlineFormat ? sched!.lecturer || '' : ''
    if (isDeadlineFormat && (course as DeadlineItem).notes) {
      const lecMatch = (course as DeadlineItem).notes!.match(/GV:\s*([^|]+)/i)
      if (lecMatch) {
        lecturer = lecMatch[1].trim()
      }
    }
    const isGig = isDeadlineFormat && (course as DeadlineItem).type === 'gig_shift'
    const periodLabel =
      sched?.start_period && sched?.end_period ? `T${sched.start_period}-${sched.end_period}` : null
    const isBusy = sched ? togglingKey === `${sched.id}_${dateYmd}` : false

    if (isGig) {
      return (
        <div
          key={key}
          className="group relative rounded-xl border border-emerald-500/40 bg-gradient-to-br from-emerald-950/80 via-slate-900/90 to-teal-950/80 p-2.5 shadow-md hover:border-emerald-400 transition-all text-xs"
        >
          <div className="flex items-center justify-between gap-1 mb-1">
            <span className="inline-flex items-center gap-1 font-bold px-1.5 py-0.5 rounded-md bg-emerald-500/25 text-emerald-300 border border-emerald-400/35 text-[10px]">
              <Clock className="w-3 h-3 text-emerald-400" />
              <span>{timeRange}</span>
            </span>
            <span className="text-[10px] font-semibold text-emerald-400">🛵 Ca Kiếm Tiền</span>
          </div>
          <div className="font-bold text-emerald-200 text-[11px] leading-tight">
            {title.replace(/^🛵\s*/, '')}
          </div>
          <p className="text-[10px] text-slate-400 mt-1 line-clamp-1">
            Nạp hũ Tết • Về nhà tập trung học
          </p>
        </div>
      )
    }

    const cardBorder =
      attStatus === 'attended'
        ? 'border-emerald-500/60 bg-gradient-to-br from-emerald-950/75 via-slate-900/95 to-teal-950/70 shadow-emerald-500/10'
        : attStatus === 'cancelled'
        ? 'border-slate-700/80 bg-slate-900/60 opacity-65'
        : 'border-blue-500/40 bg-gradient-to-br from-blue-950/90 via-slate-900/90 to-indigo-950/80 hover:border-blue-400 hover:shadow-blue-500/20'

    return (
      <div
        key={key}
        className={`group relative rounded-xl border p-2.5 shadow-md transition-all text-xs ${cardBorder}`}
      >
        {/* Header Tag: Time + Period + Room */}
        <div className="flex items-center justify-between gap-1 mb-1.5 flex-wrap">
          <div className="flex items-center gap-1 flex-wrap">
            <span className="inline-flex items-center gap-1 font-bold px-1.5 py-0.5 rounded-md bg-blue-500/25 text-blue-300 border border-blue-400/35 text-[11px]">
              <Clock className="w-3 h-3 text-blue-400 shrink-0" />
              <span>{timeRange}</span>
            </span>
            {periodLabel && (
              <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300 border border-slate-700 text-[9px] font-mono">
                {periodLabel}
              </span>
            )}
          </div>
          {room && (
            <span className="inline-flex items-center gap-1 font-semibold px-1.5 py-0.5 rounded-md bg-amber-500/20 text-amber-300 border border-amber-500/35 text-[10px]">
              <MapPin className="w-2.5 h-2.5 text-amber-400 shrink-0" />
              <span className="truncate max-w-[115px]">{room}</span>
            </span>
          )}
        </div>

        {/* Subject Name */}
        <div className="font-bold text-white text-[12px] leading-snug line-clamp-2 group-hover:text-sky-300 transition-colors">
          {title}
        </div>

        {/* Lecturer & Actions */}
        <div className="mt-1.5 pt-1.5 border-t border-slate-800/80 flex items-center justify-between gap-1 text-[10px] text-slate-400">
          {lecturer ? (
            <span className="inline-flex items-center gap-1 truncate text-slate-300">
              <User className="w-2.5 h-2.5 text-sky-400 shrink-0" />
              <span className="truncate">{lecturer}</span>
            </span>
          ) : (
            <span className="text-slate-400">ĐH Phenikaa</span>
          )}

          {sched && onEditCourse && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation()
                onEditCourse(sched)
              }}
              className="p-1 rounded bg-slate-800/90 hover:bg-slate-700 text-slate-300 hover:text-sky-300 transition cursor-pointer shrink-0"
              title="Sửa môn học"
            >
              <Pencil className="w-2.5 h-2.5" />
            </button>
          )}
        </div>

        {/* Attendance Check-in Bar */}
        {sched && (
          <div className="mt-1.5 pt-1.5 border-t border-slate-800/70 flex items-center justify-between gap-1">
            <button
              type="button"
              disabled={isBusy}
              onClick={(e) => {
                e.stopPropagation()
                handleAttendanceClick(
                  sched.id,
                  dateYmd,
                  attStatus === 'attended' ? 'pending' : 'attended'
                )
              }}
              className={`flex-1 inline-flex items-center justify-center gap-1 px-2 py-1 rounded-lg text-[10px] font-bold transition cursor-pointer ${
                attStatus === 'attended'
                  ? 'bg-emerald-500/25 text-emerald-200 border border-emerald-400/50 hover:bg-emerald-500/35'
                  : 'bg-slate-800/90 text-slate-300 border border-slate-700 hover:bg-emerald-500/20 hover:text-emerald-300 hover:border-emerald-500/40'
              }`}
              title={attStatus === 'attended' ? 'Bấm để bỏ đánh dấu' : 'Tick đánh dấu đã đi học'}
            >
              <Check className="w-3 h-3" />
              <span>{attStatus === 'attended' ? 'Đã đi học' : 'Tick đi học'}</span>
            </button>

            <button
              type="button"
              disabled={isBusy}
              onClick={(e) => {
                e.stopPropagation()
                handleAttendanceClick(
                  sched.id,
                  dateYmd,
                  attStatus === 'cancelled' ? 'pending' : 'cancelled'
                )
              }}
              className={`px-1.5 py-1 rounded-lg text-[10px] font-semibold transition cursor-pointer ${
                attStatus === 'cancelled'
                  ? 'bg-rose-500/25 text-rose-200 border border-rose-400/40'
                  : 'bg-slate-800/70 text-slate-400 border border-slate-700/70 hover:text-rose-300'
              }`}
              title={attStatus === 'cancelled' ? 'Khôi phục buổi học' : 'Đánh dấu hôm nay nghỉ'}
            >
              <Ban className="w-3 h-3" />
            </button>
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="space-y-3">
      {/* Top Controller Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3 rounded-2xl bg-slate-900/90 border border-slate-700/80 shadow-md">
        {/* Navigation buttons */}
        <div className="flex items-center gap-1.5 flex-wrap">
          <button
            type="button"
            onClick={handlePrevWeek}
            className="p-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition cursor-pointer"
            title="Xem tuần trước"
          >
            <ChevronLeft className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={handleCurrentWeek}
            className="px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 text-xs font-semibold transition cursor-pointer"
          >
            Hôm nay
          </button>
          <button
            type="button"
            onClick={handleNextWeek}
            className="p-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 transition cursor-pointer"
            title="Xem tuần sau"
          >
            <ChevronRight className="w-4 h-4" />
          </button>
          <span className="ml-1 text-xs sm:text-sm font-bold text-white tracking-wide">
            {formatWeekRange(currentWeekMonday)}
          </span>
        </div>

        {/* Legend / Status + Attendance Stats + Compact Toggle */}
        <div className="flex items-center gap-2 text-xs flex-wrap">
          <div className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-blue-500 shadow-sm shadow-blue-500/50" />
            <span className="text-slate-300 font-medium">Môn học Phenikaa</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 shadow-sm shadow-emerald-500/50" />
            <span className="text-slate-300 font-medium">Ca kiếm tiền</span>
          </div>
          {computedAttendanceStats.total_scheduled > 0 && (
            <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/35 text-[11px] font-bold">
              ✅ Chuyên cần tuần: {computedAttendanceStats.attended_count}/{computedAttendanceStats.total_scheduled} buổi ({computedAttendanceStats.attendance_rate}%)
            </span>
          )}
          <span className="px-2 py-0.5 rounded-full bg-slate-800 text-slate-400 border border-slate-700 text-[11px]">
            {weekItemCount} môn học
          </span>
          <button
            type="button"
            onClick={() => setCompactEmptyDays((v) => !v)}
            className={`px-2.5 py-1 rounded-lg border text-[11px] font-semibold transition cursor-pointer ${
              compactEmptyDays
                ? 'bg-sky-500/20 text-sky-200 border-sky-400/40'
                : 'bg-slate-800 text-slate-300 border-slate-700 hover:bg-slate-700'
            }`}
            title="Ẩn các ngày không có lịch học để bảng rộng và dễ đọc hơn"
          >
            {compactEmptyDays ? 'Hiện đủ 7 ngày' : 'Thu gọn ngày trống'}
          </button>
        </div>
      </div>

      {/* Main Timetable Matrix: 3 SESSIONS ONLY (Sáng / Chiều / Tối) - KHÔNG GỘP TO-DO */}
      <div className="overflow-x-auto rounded-2xl border border-slate-700/80 bg-slate-950/60 shadow-xl pb-1">
        <table className={`w-full ${compactEmptyDays ? 'min-w-[540px]' : 'min-w-[780px]'} border-collapse text-left`}>
          {/* Header Days */}
          <thead>
            <tr className="border-b border-slate-800 bg-slate-900/90">
              <th className="w-24 sm:w-28 p-3 text-xs font-bold text-slate-400 uppercase tracking-wider text-center border-r border-slate-800/80">
                Khung Giờ
              </th>
              {displayedDays.map((d) => (
                <th
                  key={d.ymd}
                  onClick={() => onSelectDate && onSelectDate(d.ymd)}
                  className={`p-2 text-center border-r border-slate-800/80 last:border-r-0 transition-colors cursor-pointer group ${
                    d.isSelected
                      ? 'bg-sky-500/15 border-b-2 border-b-sky-400'
                      : d.isToday
                      ? 'bg-orange-500/10'
                      : 'hover:bg-slate-800/50'
                  }`}
                >
                  <div className="flex flex-col items-center">
                    <span
                      className={`text-xs font-bold transition-colors ${
                        d.isSelected
                          ? 'text-sky-300'
                          : d.isToday
                          ? 'text-orange-400'
                          : 'text-slate-300 group-hover:text-white'
                      }`}
                    >
                      {d.label}
                    </span>
                    <span
                      className={`text-[11px] font-semibold mt-0.5 px-2 py-0.5 rounded-full transition-all ${
                        d.isToday
                          ? 'bg-orange-500 text-slate-950 font-extrabold shadow-sm shadow-orange-500/30'
                          : d.isSelected
                          ? 'bg-sky-500/30 text-sky-200 border border-sky-400/40'
                          : 'text-slate-400 group-hover:text-slate-200'
                      }`}
                    >
                      {d.displayDate}
                    </span>
                  </div>
                </th>
              ))}
            </tr>
          </thead>

          <tbody>
            {/* ── ROW 1: BUỔI SÁNG (06:45 - 12:30 | Tiết 1 - 6) ── */}
            <tr className="border-b border-slate-800/80 hover:bg-slate-900/20 transition-colors">
              <td className="p-3 align-top border-r border-slate-800/80 bg-slate-900/50">
                <div className="flex flex-col items-center text-center space-y-1">
                  <span className="text-base">🌅</span>
                  <span className="text-xs font-extrabold text-amber-300">Buổi Sáng</span>
                  <span className="text-[10px] text-slate-400 font-mono">06:45 - 12:30</span>
                  <span className="text-[9px] px-1.5 py-0.2 rounded bg-slate-800 text-slate-400 border border-slate-700">
                    Tiết 1 - 6
                  </span>
                </div>
              </td>
              {displayedDays.map((d) => {
                const dayCourses = getClassesForDay(d.dayOfWeek, d.ymd)
                const morningCourses = dayCourses.filter((c) => {
                  const sTime = 'start_time' in c ? (c as SchoolScheduleItem).start_time : (c as DeadlineItem).time_range
                  return classifyTimeSession(sTime) === 'morning'
                })
                return (
                  <td
                    key={`morning-${d.ymd}`}
                    className={`p-2 align-top border-r border-slate-800/80 last:border-r-0 min-h-[112px] ${
                      d.isSelected
                        ? 'bg-sky-500/[0.06]'
                        : d.isToday
                        ? 'bg-orange-500/[0.04]'
                        : ''
                    }`}
                  >
                    <div className="space-y-1.5">
                      {morningCourses.map((c, idx) =>
                        renderCourseCard(c, `morning-${d.ymd}-${idx}`, d.ymd)
                      )}
                      {morningCourses.length === 0 && (
                        <div
                          onClick={() => onOpenQuickAdd && onOpenQuickAdd(d.ymd)}
                          className="h-20 flex flex-col items-center justify-center text-[11px] text-slate-600/70 border border-dashed border-slate-800/60 rounded-xl hover:border-slate-700 hover:text-slate-400 hover:bg-slate-900/40 transition-colors cursor-pointer"
                        >
                          <span className="text-xs text-slate-600">+</span>
                          <span className="text-[10px] text-slate-500 mt-0.5">Trống</span>
                        </div>
                      )}
                    </div>
                  </td>
                )
              })}
            </tr>

            {/* ── ROW 2: BUỔI CHIỀU (12:45 - 18:15 | Tiết 7 - 12) ── */}
            <tr className="border-b border-slate-800/80 hover:bg-slate-900/20 transition-colors">
              <td className="p-3 align-top border-r border-slate-800/80 bg-slate-900/50">
                <div className="flex flex-col items-center text-center space-y-1">
                  <span className="text-base">☀️</span>
                  <span className="text-xs font-extrabold text-sky-300">Buổi Chiều</span>
                  <span className="text-[10px] text-slate-400 font-mono">12:45 - 18:15</span>
                  <span className="text-[9px] px-1.5 py-0.2 rounded bg-slate-800 text-slate-400 border border-slate-700">
                    Tiết 7 - 12
                  </span>
                </div>
              </td>
              {displayedDays.map((d) => {
                const dayCourses = getClassesForDay(d.dayOfWeek, d.ymd)
                const afternoonCourses = dayCourses.filter((c) => {
                  const sTime = 'start_time' in c ? (c as SchoolScheduleItem).start_time : (c as DeadlineItem).time_range
                  return classifyTimeSession(sTime) === 'afternoon'
                })
                return (
                  <td
                    key={`afternoon-${d.ymd}`}
                    className={`p-2 align-top border-r border-slate-800/80 last:border-r-0 min-h-[112px] ${
                      d.isSelected
                        ? 'bg-sky-500/[0.06]'
                        : d.isToday
                        ? 'bg-orange-500/[0.04]'
                        : ''
                    }`}
                  >
                    <div className="space-y-1.5">
                      {afternoonCourses.map((c, idx) =>
                        renderCourseCard(c, `afternoon-${d.ymd}-${idx}`, d.ymd)
                      )}
                      {afternoonCourses.length === 0 && (
                        <div
                          onClick={() => onOpenQuickAdd && onOpenQuickAdd(d.ymd)}
                          className="h-20 flex flex-col items-center justify-center text-[11px] text-slate-600/70 border border-dashed border-slate-800/60 rounded-xl hover:border-slate-700 hover:text-slate-400 hover:bg-slate-900/40 transition-colors cursor-pointer"
                        >
                          <span className="text-xs text-slate-600">+</span>
                          <span className="text-[10px] text-slate-500 mt-0.5">Trống</span>
                        </div>
                      )}
                    </div>
                  </td>
                )
              })}
            </tr>

            {/* ── ROW 3: BUỔI TỐI (18:15 - 21:00 | Tiết 13 - 16) ── */}
            <tr className="hover:bg-slate-900/20 transition-colors">
              <td className="p-3 align-top border-r border-slate-800/80 bg-slate-900/50">
                <div className="flex flex-col items-center text-center space-y-1">
                  <span className="text-base">🌙</span>
                  <span className="text-xs font-extrabold text-indigo-300">Buổi Tối</span>
                  <span className="text-[10px] text-slate-400 font-mono">18:15 - 21:00</span>
                  <span className="text-[9px] px-1.5 py-0.2 rounded bg-slate-800 text-slate-400 border border-slate-700">
                    Tiết 13 - 16
                  </span>
                </div>
              </td>
              {displayedDays.map((d) => {
                const dayCourses = getClassesForDay(d.dayOfWeek, d.ymd)
                const eveningCourses = dayCourses.filter((c) => {
                  const sTime = 'start_time' in c ? (c as SchoolScheduleItem).start_time : (c as DeadlineItem).time_range
                  return classifyTimeSession(sTime) === 'evening'
                })
                return (
                  <td
                    key={`evening-${d.ymd}`}
                    className={`p-2 align-top border-r border-slate-800/80 last:border-r-0 min-h-[100px] ${
                      d.isSelected
                        ? 'bg-sky-500/[0.06]'
                        : d.isToday
                        ? 'bg-orange-500/[0.04]'
                        : ''
                    }`}
                  >
                    <div className="space-y-1.5">
                      {eveningCourses.map((c, idx) =>
                        renderCourseCard(c, `evening-${d.ymd}-${idx}`, d.ymd)
                      )}
                      {eveningCourses.length === 0 && (
                        <div
                          onClick={() => onOpenQuickAdd && onOpenQuickAdd(d.ymd)}
                          className="h-16 flex flex-col items-center justify-center text-[11px] text-slate-600/70 border border-dashed border-slate-800/60 rounded-xl hover:border-slate-700 hover:text-slate-400 hover:bg-slate-900/40 transition-colors cursor-pointer"
                        >
                          <span className="text-xs text-slate-600">+</span>
                          <span className="text-[10px] text-slate-500 mt-0.5">Trống</span>
                        </div>
                      )}
                    </div>
                  </td>
                )
              })}
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  )
}

export const SchoolWeeklyTimetable = React.memo(SchoolWeeklyTimetableComponent)
