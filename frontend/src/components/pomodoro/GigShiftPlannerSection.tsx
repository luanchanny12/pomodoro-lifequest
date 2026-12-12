import React, { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  Calendar,
  Check,
  CheckCircle2,
  Clock,
  Edit3,
  Plus,
  Sparkles,
  Target,
  Trash2,
  Wallet,
  X,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  focusService,
  type FinancialJar,
  type GigShiftPlan,
  type GigShiftPurposeType,
  type SchoolScheduleItem,
  type TetEarningPlan,
} from '@/services/focusService'
import { getLocalTodayYmd } from '@/utils/deadlineUtils'
import { parseVietnameseMoney } from '@/utils/moneyUtils'

interface GigShiftPlannerSectionProps {
  jars: FinancialJar[]
  plan: TetEarningPlan | null
  schoolSchedules: SchoolScheduleItem[]
  onRefresh: () => void
}

const SHIFT_ICONS = ['🛵', '⚽', '💒', '👟', '🧧', '🎁', '🎹', '🍜', '⛽', '💻']
const TIME_SLOTS = [
  { label: 'Sáng (07:00 - 10:00)', start: '07:00', end: '10:00' },
  { label: 'Trưa (10:00 - 14:00)', start: '10:00', end: '14:00' },
  { label: 'Chiều (13:00 - 17:00)', start: '13:00', end: '17:00' },
  { label: 'Tối (18:30 - 21:30)', start: '18:30', end: '21:30' },
]
const EARN_PRESETS = ['200k', '350k', '400k', '500k']

function formatYmdFromDate(dt: Date): string {
  const y = dt.getFullYear()
  const m = String(dt.getMonth() + 1).padStart(2, '0')
  const d = String(dt.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

function getUpcomingWeekdayYmd(targetDow2to8: number): string {
  const now = new Date()
  const currentDow = now.getDay() === 0 ? 8 : now.getDay() + 1
  let diff = targetDow2to8 - currentDow
  if (diff < 0) diff += 7
  const target = new Date(now.getFullYear(), now.getMonth(), now.getDate() + diff)
  return formatYmdFromDate(target)
}

export const GigShiftPlannerSection: React.FC<GigShiftPlannerSectionProps> = ({
  jars,
  plan,
  schoolSchedules,
  onRefresh,
}) => {
  const todayYmd = getLocalTodayYmd()
  const [shifts, setShifts] = useState<GigShiftPlan[]>([])
  const [loading, setLoading] = useState<boolean>(false)

  // Form tạo / sửa ca chạy
  const [isFormOpen, setIsFormOpen] = useState<boolean>(false)
  const [editingShift, setEditingShift] = useState<GigShiftPlan | null>(null)
  const [shiftDate, setShiftDate] = useState<string>(todayYmd)
  const [title, setTitle] = useState<string>('')
  const [icon, setIcon] = useState<string>('🛵')
  const [startTime, setStartTime] = useState<string>('10:00')
  const [endTime, setEndTime] = useState<string>('14:00')
  const [targetAmount, setTargetAmount] = useState<string>('')
  const [purposeType, setPurposeType] = useState<GigShiftPurposeType>('EXPENSE_EVENT')
  const [goalLinkMode, setGoalLinkMode] = useState<'existing' | 'create_new'>('existing')
  const [selectedGoalRef, setSelectedGoalRef] = useState<string>('') // "jar:9" or "sub:2"
  const [newGoalTitle, setNewGoalTitle] = useState<string>('')
  const [newGoalTarget, setNewGoalTarget] = useState<string>('1tr')
  const [note, setNote] = useState<string>('')
  const [submittingForm, setSubmittingForm] = useState<boolean>(false)

  // Modal chốt ca chạy
  const [completingShift, setCompletingShift] = useState<GigShiftPlan | null>(null)
  const [earnedInput, setEarnedInput] = useState<string>('')
  const [surplusJarId, setSurplusJarId] = useState<number>(0)
  const [settleNow, setSettleNow] = useState<boolean>(false)
  const [submittingComplete, setSubmittingComplete] = useState<boolean>(false)
  const [togglingAutoShift, setTogglingAutoShift] = useState<boolean>(false)

  const savingsJars = useMemo(
    () => jars.filter((j) => j.jar_type !== 'LIVING'),
    [jars]
  )

  const goalOptions = useMemo(() => {
    const opts: Array<{ value: string; label: string }> = []
    const targetList = savingsJars.length > 0 ? savingsJars : jars
    for (const j of targetList) {
      opts.push({
        value: `jar:${j.id}`,
        label: `${j.icon} Mục tiêu lớn: ${j.name} (${j.target_amount.toLocaleString('vi-VN')}đ)`,
      })
      for (const sg of j.sub_goals || []) {
        if (!sg.is_completed) {
          opts.push({
            value: `sub:${sg.id}`,
            label: `   ↳ ${sg.icon || '🎯'} Mục con (${j.name}): ${sg.title} (${sg.saved_amount.toLocaleString('vi-VN')}đ/${sg.target_amount.toLocaleString('vi-VN')}đ)`,
          })
        }
      }
    }
    return opts
  }, [savingsJars, jars])

  const loadShifts = async () => {
    if (typeof focusService.getGigShifts !== 'function') return
    setLoading(true)
    try {
      const data = await focusService.getGigShifts()
      setShifts(Array.isArray(data) ? data : [])
    } catch {
      // ignore offline
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadShifts()
    if (import.meta.env.MODE === 'test') return
    const syncShifts = () => {
      if (document.visibilityState === 'visible') {
        loadShifts()
      }
    }
    window.addEventListener('focus', syncShifts)
    document.addEventListener('visibilitychange', syncShifts)
    const timer = window.setInterval(syncShifts, 15000)
    return () => {
      window.removeEventListener('focus', syncShifts)
      document.removeEventListener('visibilitychange', syncShifts)
      window.clearInterval(timer)
    }
  }, [])

  const selectedDaySchoolClasses = useMemo(() => {
    const [y, m, d] = shiftDate.split('-').map(Number)
    if (!y || !m || !d) return []
    const dt = new Date(y, m - 1, d)
    const dow = dt.getDay() === 0 ? 8 : dt.getDay() + 1
    return schoolSchedules.filter((s) => s.is_active && s.day_of_week === dow)
  }, [shiftDate, schoolSchedules])

  const openCreateForm = (presetDate?: string) => {
    setEditingShift(null)
    setShiftDate(presetDate || todayYmd)
    setTitle('')
    setIcon('🛵')
    setStartTime('10:00')
    setEndTime('14:00')
    setTargetAmount('')
    setPurposeType('EXPENSE_EVENT')
    setGoalLinkMode(goalOptions.length > 0 ? 'existing' : 'create_new')
    setSelectedGoalRef(goalOptions[0]?.value || '')
    setNewGoalTitle('')
    setNewGoalTarget('1tr')
    setNote('')
    setIsFormOpen(true)
  }

  const openEditForm = (sp: GigShiftPlan) => {
    setEditingShift(sp)
    setShiftDate(sp.shift_date.slice(0, 10))
    setTitle(sp.title)
    setIcon(sp.icon || '🛵')
    setStartTime(sp.start_time)
    setEndTime(sp.end_time)
    setTargetAmount(sp.target_amount > 0 ? String(sp.target_amount) : '')
    setPurposeType(sp.purpose_type)
    setGoalLinkMode('existing')
    if (sp.linked_sub_goal_id) {
      setSelectedGoalRef(`sub:${sp.linked_sub_goal_id}`)
    } else if (sp.linked_jar_id) {
      setSelectedGoalRef(`jar:${sp.linked_jar_id}`)
    } else {
      setSelectedGoalRef(goalOptions[0]?.value || '')
    }
    setNote(sp.note || '')
    setIsFormOpen(true)
  }

  const parsedTarget = targetAmount.trim() ? parseVietnameseMoney(targetAmount) : 0
  const parsedNewGoalTarget = parseVietnameseMoney(newGoalTarget)
  const parsedEarned = parseVietnameseMoney(earnedInput)

  const handleSaveShift = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!title.trim()) {
      toast.error('Vui lòng nhập mục đích ca chạy (VD: Đóng quỹ đá bóng, Đi ăn cưới bạn...)!')
      return
    }
    if (targetAmount.trim() && (!Number.isFinite(parsedTarget) || parsedTarget < 0)) {
      toast.error('Số tiền chỉ tiêu không hợp lệ (VD: 400k, 500k hoặc để trống)!')
      return
    }
    if (startTime >= endTime) {
      toast.error('Giờ bắt đầu ca chạy phải sớm hơn giờ kết thúc!')
      return
    }

    let linkedJarId: number | null = null
    let linkedSubId: number | null = null
    let autoTitle: string | undefined
    let autoTarget: number | undefined

    if (purposeType === 'SAVINGS_GOAL') {
      if (!editingShift && goalLinkMode === 'create_new') {
        const gName = newGoalTitle.trim() || title.trim()
        if (!Number.isFinite(parsedNewGoalTarget) || parsedNewGoalTarget <= 0) {
          toast.error('Vui lòng nhập tổng số tiền của quỹ mới (VD: 1tr)!')
          return
        }
        autoTitle = gName
        autoTarget = parsedNewGoalTarget
      } else if (selectedGoalRef.startsWith('sub:')) {
        linkedSubId = Number(selectedGoalRef.slice(4))
      } else if (selectedGoalRef.startsWith('jar:')) {
        linkedJarId = Number(selectedGoalRef.slice(4))
      }
    }

    setSubmittingForm(true)
    try {
      const safeTarget = Number.isFinite(parsedTarget) && parsedTarget > 0 ? parsedTarget : 0
      if (editingShift) {
        await focusService.updateGigShift(editingShift.id, {
          shift_date: shiftDate,
          title: title.trim(),
          icon,
          start_time: startTime,
          end_time: endTime,
          target_amount: safeTarget,
          purpose_type: purposeType,
          linked_jar_id: linkedJarId ?? 0,
          linked_sub_goal_id: linkedSubId ?? 0,
          note: note.trim() || undefined,
        })
        toast.success(`Đã cập nhật ca chạy "${title.trim()}"!`)
      } else {
        await focusService.createGigShift({
          shift_date: shiftDate,
          title: title.trim(),
          icon,
          start_time: startTime,
          end_time: endTime,
          target_amount: safeTarget,
          purpose_type: purposeType,
          linked_jar_id: linkedJarId,
          linked_sub_goal_id: linkedSubId,
          auto_create_goal_title: autoTitle,
          auto_create_goal_target: autoTarget,
          note: note.trim() || undefined,
        })
        toast.success(`Đã lên lịch ca chạy "${title.trim()}" vào ngày ${shiftDate}!`)
      }
      setIsFormOpen(false)
      await loadShifts()
      onRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Không thể lưu lịch ca chạy!')
    } finally {
      setSubmittingForm(false)
    }
  }

  const handleOpenComplete = (sp: GigShiftPlan) => {
    setCompletingShift(sp)
    setEarnedInput(sp.target_amount > 0 ? String(sp.target_amount) : '')
    setSurplusJarId(savingsJars[0]?.id || 0)
    setSettleNow(false)
  }

  const handleSubmitComplete = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!completingShift) return
    if (!Number.isFinite(parsedEarned) || parsedEarned <= 0) {
      toast.error('Vui lòng nhập số tiền thực tế kiếm được (VD: 400k, 450k)!')
      return
    }
    setSubmittingComplete(true)
    try {
      const hasSurplus =
        completingShift.purpose_type === 'EXPENSE_EVENT' &&
        completingShift.target_amount > 0 &&
        parsedEarned > completingShift.target_amount &&
        surplusJarId > 0
      const res = await focusService.completeGigShift(completingShift.id, {
        earned_amount: parsedEarned,
        surplus_destination_jar_id: hasSurplus ? surplusJarId : undefined,
        settle_expense_now:
          completingShift.purpose_type === 'EXPENSE_EVENT' ? settleNow : false,
      })
      toast.success(res.message)
      setCompletingShift(null)
      await loadShifts()
      onRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Lỗi khi chốt ca chạy!')
    } finally {
      setSubmittingComplete(false)
    }
  }

  const handleSettleLater = async (sp: GigShiftPlan) => {
    try {
      const res = await focusService.settleGigShiftExpense(sp.id)
      toast.success(res.message)
      await loadShifts()
      onRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Lỗi khi tất toán khoản chi!')
    }
  }

  const handleDeleteShift = async (sp: GigShiftPlan) => {
    try {
      await focusService.deleteGigShift(sp.id)
      toast.success(`Đã xóa ca chạy "${sp.title}"`)
      await loadShifts()
      onRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Không thể xóa ca chạy!')
    }
  }

  const handleToggleDailyAutoShift = async () => {
    if (!plan) return
    setTogglingAutoShift(true)
    try {
      const nextEnabled = !plan.shift_enabled
      await focusService.updateTetEarningPlan({ shift_enabled: nextEnabled })
      toast.success(
        nextEnabled
          ? 'Đã bật lặp ca chạy mặc định hằng ngày.'
          : 'Đã tắt ca lặp tự động: Lịch sẽ chỉ hiện những ngày bạn tự lên ca chạy!'
      )
      onRefresh()
    } catch {
      toast.error('Không thể cập nhật cài đặt ca lặp!')
    } finally {
      setTogglingAutoShift(false)
    }
  }

  const quickDayPresets = [
    { label: 'Hôm nay', ymd: todayYmd },
    { label: 'Chủ Nhật', ymd: getUpcomingWeekdayYmd(8) },
    { label: 'Thứ 2', ymd: getUpcomingWeekdayYmd(2) },
    { label: 'Thứ 3', ymd: getUpcomingWeekdayYmd(3) },
    { label: 'Thứ 7', ymd: getUpcomingWeekdayYmd(7) },
  ]

  return (
    <div className="space-y-4">
      {/* Thanh tiêu đề & Điều khiển nhanh */}
      <div className="flex flex-wrap items-center justify-between gap-3 p-3.5 rounded-xl bg-emerald-50/60 dark:bg-emerald-950/20 border border-emerald-200/80 dark:border-emerald-900/50">
        <div>
          <h4 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <span>🛵 Lịch Ca Chạy Theo Mục Tiêu Từng Ngày</span>
            <span className="px-2 py-0.5 text-[10px] font-bold rounded-full bg-emerald-100 dark:bg-emerald-900/60 text-emerald-700 dark:text-emerald-300">
              {shifts.length} ca
            </span>
          </h4>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
            Đặt đích ngắm riêng cho từng ngày (đóng quỹ đá bóng, ăn cưới, hoặc góp quỹ mua quà cho bố) — chốt ca tự hạch toán chuẩn xác!
          </p>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {plan && (
            <button
              type="button"
              disabled={togglingAutoShift}
              onClick={handleToggleDailyAutoShift}
              className={`px-2.5 py-1.5 text-[11px] font-semibold rounded-lg border transition cursor-pointer ${
                plan.shift_enabled
                  ? 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                  : 'bg-sky-50 dark:bg-sky-950/40 text-sky-700 dark:text-sky-300 border-sky-200 dark:border-sky-800'
              }`}
              title="Tắt ca lặp mỗi ngày để Lịch Tháng chỉ hiện đúng những ngày bạn tự lên ca chạy"
            >
              {plan.shift_enabled ? 'Đang lặp ca mỗi ngày (Bấm để chỉ hiện ngày tự chọn)' : '✓ Chỉ hiện ngày tự lên lịch'}
            </button>
          )}
          <button
            type="button"
            onClick={() => openCreateForm()}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-bold text-white bg-emerald-600 hover:bg-emerald-700 rounded-lg shadow-sm transition cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" /> Lên Lịch Ca Chạy Mới
          </button>
        </div>
      </div>

      {/* Form thêm / sửa ca chạy */}
      {isFormOpen && (
        <form
          onSubmit={handleSaveShift}
          className="p-4 rounded-2xl border-2 border-emerald-400/60 dark:border-emerald-700/70 bg-white dark:bg-slate-900 shadow-lg space-y-4 animate-in fade-in"
        >
          <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-2.5">
            <h5 className="text-sm font-bold text-slate-800 dark:text-slate-100 flex items-center gap-1.5">
              <Sparkles className="w-4 h-4 text-emerald-500" />
              {editingShift ? 'Chỉnh Sửa Ca Chạy' : 'Thêm Ca Chạy Có Mục Đích Cụ Thể'}
            </h5>
            <button
              type="button"
              onClick={() => setIsFormOpen(false)}
              className="p-1 text-slate-400 hover:text-slate-600 cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          {/* Chọn ngày nhanh + Khung giờ */}
          <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
            <div className="md:col-span-6 space-y-1.5">
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300">
                Ngày đi chạy
              </label>
              <div className="flex items-center gap-2">
                <input
                  type="date"
                  value={shiftDate}
                  onChange={(e) => e.target.value && setShiftDate(e.target.value)}
                  required
                  className="px-3 py-1.5 text-xs font-mono font-bold rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
                />
                <div className="flex flex-wrap gap-1">
                  {quickDayPresets.map((p) => (
                    <button
                      key={p.label}
                      type="button"
                      onClick={() => setShiftDate(p.ymd)}
                      className={`px-2 py-1 text-[10px] font-bold rounded-md border cursor-pointer ${
                        shiftDate === p.ymd
                          ? 'bg-emerald-600 text-white border-emerald-600'
                          : 'bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                      }`}
                    >
                      {p.label}
                    </button>
                  ))}
                </div>
              </div>
              {selectedDaySchoolClasses.length > 0 && (
                <div className="text-[11px] text-sky-700 dark:text-sky-300 bg-sky-50 dark:bg-sky-950/40 px-2.5 py-1.5 rounded-lg border border-sky-200/70 dark:border-sky-800/60">
                  📚 Lịch Phenikaa ngày này:{' '}
                  {selectedDaySchoolClasses
                    .map((c) => `${c.course_name} (${c.start_time}-${c.end_time})`)
                    .join(' • ')}
                </div>
              )}
            </div>

            <div className="md:col-span-6 space-y-1.5">
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300">
                Khung giờ chạy
              </label>
              <div className="flex items-center gap-2">
                <input
                  type="time"
                  value={startTime}
                  onChange={(e) => setStartTime(e.target.value)}
                  className="px-2.5 py-1.5 text-xs font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
                />
                <span className="text-xs text-slate-400">đến</span>
                <input
                  type="time"
                  value={endTime}
                  onChange={(e) => setEndTime(e.target.value)}
                  className="px-2.5 py-1.5 text-xs font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
                />
              </div>
              <div className="flex flex-wrap gap-1">
                {TIME_SLOTS.map((sl) => (
                  <button
                    key={sl.label}
                    type="button"
                    onClick={() => {
                      setStartTime(sl.start)
                      setEndTime(sl.end)
                    }}
                    className="px-2 py-0.5 text-[10px] font-medium rounded bg-slate-100 dark:bg-slate-800 hover:bg-emerald-50 dark:hover:bg-emerald-950/50 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700 cursor-pointer"
                  >
                    {sl.label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Icon + Tên mục đích + Số tiền chỉ tiêu */}
          <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
            <div className="md:col-span-7 space-y-1.5">
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300">
                Hôm đó bạn chạy để làm gì?
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="VD: Đóng tiền quỹ đá bóng, Đi ăn cưới bạn, Góp mua giày cho bố..."
                required
                className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-emerald-500"
              />
              <div className="flex flex-wrap gap-1 pt-0.5">
                {SHIFT_ICONS.map((ic) => (
                  <button
                    key={ic}
                    type="button"
                    onClick={() => setIcon(ic)}
                    className={`w-7 h-7 rounded-md border text-sm flex items-center justify-center cursor-pointer ${
                      icon === ic
                        ? 'border-emerald-500 bg-emerald-50 dark:bg-emerald-950/60 scale-105'
                        : 'border-slate-200 dark:border-slate-700'
                    }`}
                  >
                    {ic}
                  </button>
                ))}
              </div>
            </div>

            <div className="md:col-span-5 space-y-1.5">
              <div className="flex items-center justify-between">
                <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300">
                  Chỉ tiêu ca này (để trống = tự do)
                </label>
                {Number.isFinite(parsedTarget) && parsedTarget > 0 && (
                  <span className="text-[11px] font-mono font-bold text-emerald-600 dark:text-emerald-400">
                    = {parsedTarget.toLocaleString('vi-VN')}đ
                  </span>
                )}
              </div>
              <input
                type="text"
                inputMode="decimal"
                value={targetAmount}
                onChange={(e) => setTargetAmount(e.target.value)}
                placeholder="VD: 400k, 500k (hoặc bỏ trống)"
                className="w-full px-3 py-2 text-sm font-bold font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
              />
              <div className="flex flex-wrap gap-1">
                {EARN_PRESETS.map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => setTargetAmount(p)}
                    className="px-2 py-0.5 text-[10px] font-semibold rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700 cursor-pointer"
                  >
                    {p}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Phân loại 2 mục đích: Chi sự kiện vs Góp quỹ tích lũy */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
            <button
              type="button"
              onClick={() => setPurposeType('EXPENSE_EVENT')}
              className={`p-3 rounded-xl border text-left transition cursor-pointer ${
                purposeType === 'EXPENSE_EVENT'
                  ? 'border-amber-500 bg-amber-50/70 dark:bg-amber-950/30'
                  : 'border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800/50'
              }`}
            >
              <div className="text-xs font-bold text-slate-800 dark:text-slate-100">
                💸 Chạy lấy tiền chi sự kiện sắp tới
              </div>
              <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                Đóng quỹ bóng đá, đi ăn cưới bạn/chị... Giữ riêng tiền và bấm tất toán khi chi xong.
              </div>
            </button>

            <button
              type="button"
              onClick={() => setPurposeType('SAVINGS_GOAL')}
              className={`p-3 rounded-xl border text-left transition cursor-pointer ${
                purposeType === 'SAVINGS_GOAL'
                  ? 'border-emerald-500 bg-emerald-50/70 dark:bg-emerald-950/30'
                  : 'border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800/50'
              }`}
            >
              <div className="text-xs font-bold text-slate-800 dark:text-slate-100">
                🐷 Chạy để góp vào Quỹ / Mục tiêu tiết kiệm
              </div>
              <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                VD: Góp vào quỹ 1tr mua giày cho bố, Hũ Tết, Mua đàn... Chốt ca cộng thẳng vào quỹ!
              </div>
            </button>
          </div>

          {/* Cấu hình Quỹ tích lũy nếu chọn SAVINGS_GOAL */}
          {purposeType === 'SAVINGS_GOAL' && (
            <div className="p-3.5 rounded-xl bg-emerald-50/40 dark:bg-emerald-950/20 border border-emerald-200/70 dark:border-emerald-800/60 space-y-2.5">
              {!editingShift && (
                <div className="flex items-center gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => setGoalLinkMode('existing')}
                    className={`px-2.5 py-1 rounded-lg font-bold cursor-pointer ${
                      goalLinkMode === 'existing'
                        ? 'bg-emerald-600 text-white'
                        : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700'
                    }`}
                  >
                    Chọn quỹ có sẵn
                  </button>
                  <button
                    type="button"
                    onClick={() => setGoalLinkMode('create_new')}
                    className={`px-2.5 py-1 rounded-lg font-bold cursor-pointer ${
                      goalLinkMode === 'create_new'
                        ? 'bg-emerald-600 text-white'
                        : 'bg-white dark:bg-slate-800 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700'
                    }`}
                  >
                    ✨ Tạo luôn quỹ mới (VD: Mua giày cho bố 1tr)
                  </button>
                </div>
              )}

              {editingShift || goalLinkMode === 'existing' ? (
                <select
                  value={selectedGoalRef}
                  onChange={(e) => setSelectedGoalRef(e.target.value)}
                  className="w-full px-3 py-2 text-xs font-semibold rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
                >
                  {goalOptions.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  <div>
                    <label className="block text-[11px] font-semibold text-slate-600 dark:text-slate-300 mb-1">
                      Tên quỹ tích lũy mới
                    </label>
                    <input
                      type="text"
                      value={newGoalTitle}
                      onChange={(e) => setNewGoalTitle(e.target.value)}
                      placeholder={title || 'VD: Mua giày cho bố'}
                      className="w-full px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
                    />
                  </div>
                  <div>
                    <div className="flex items-center justify-between mb-1">
                      <label className="text-[11px] font-semibold text-slate-600 dark:text-slate-300">
                        Tổng số tiền cần gom (VD: 1tr)
                      </label>
                      {Number.isFinite(parsedNewGoalTarget) && parsedNewGoalTarget > 0 && (
                        <span className="text-[10px] font-mono font-bold text-emerald-600 dark:text-emerald-400">
                          = {parsedNewGoalTarget.toLocaleString('vi-VN')}đ
                        </span>
                      )}
                    </div>
                    <input
                      type="text"
                      inputMode="decimal"
                      value={newGoalTarget}
                      onChange={(e) => setNewGoalTarget(e.target.value)}
                      placeholder="1tr hoặc 1000000"
                      className="w-full px-3 py-1.5 text-xs font-mono font-bold rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
                    />
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={() => setIsFormOpen(false)}
              className="px-4 py-1.5 text-xs font-medium text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg cursor-pointer"
            >
              Hủy
            </button>
            <button
              type="submit"
              disabled={submittingForm}
              className="px-5 py-1.5 text-xs font-bold text-white bg-emerald-600 hover:bg-emerald-700 rounded-lg shadow-sm cursor-pointer inline-flex items-center gap-1.5"
            >
              <Check className="w-3.5 h-3.5" />
              {submittingForm ? 'Đang lưu...' : editingShift ? 'Lưu Thay Đổi' : 'Lưu Ca Chạy'}
            </button>
          </div>
        </form>
      )}

      {/* Danh sách các ca chạy đã lên lịch */}
      {loading ? (
        <p className="text-xs text-slate-400 py-6 text-center">Đang tải lịch ca chạy...</p>
      ) : shifts.length === 0 ? (
        <div className="p-6 text-center rounded-xl border border-dashed border-slate-300 dark:border-slate-700 space-y-2">
          <Calendar className="w-7 h-7 text-emerald-500 mx-auto" />
          <p className="text-xs font-semibold text-slate-700 dark:text-slate-200">
            Bạn chưa lên lịch ca chạy riêng nào cho các ngày tới.
          </p>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            Bấm <b>"+ Lên Lịch Ca Chạy Mới"</b> để đặt mục tiêu cho Chủ Nhật (đá bóng 400k), Thứ 2 & Thứ 3 (ăn cưới), Thứ 7 (góp mua giày cho bố)...
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
          {shifts.map((sp) => {
            const isToday = sp.shift_date.slice(0, 10) === todayYmd
            const isDone = sp.status === 'completed' || sp.status === 'spent'
            const linkedLabel = sp.linked_sub_goal_title
              ? `${sp.linked_sub_goal_title} (${sp.linked_jar_name || 'Hũ'})`
              : sp.linked_jar_name

            return (
              <div
                key={sp.id}
                className={`p-4 rounded-xl border transition-all flex flex-col justify-between gap-3 ${
                  isDone
                    ? 'border-emerald-300/70 dark:border-emerald-900/60 bg-emerald-50/35 dark:bg-emerald-950/15'
                    : isToday
                    ? 'border-amber-400/80 dark:border-amber-600/70 bg-amber-50/30 dark:bg-amber-950/15 shadow-sm'
                    : 'border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-800/40'
                }`}
              >
                <div className="space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="text-2xl shrink-0">{sp.icon || '🛵'}</span>
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          <span className="px-2 py-0.5 text-[10px] font-extrabold rounded bg-slate-100 dark:bg-slate-700 text-slate-700 dark:text-slate-200">
                            {sp.day_name} • {sp.shift_date.slice(0, 10)}
                          </span>
                          {isToday && (
                            <span className="px-1.5 py-0.5 text-[10px] font-bold rounded bg-amber-500 text-white">
                              HÔM NAY
                            </span>
                          )}
                          <span className="text-[11px] text-slate-500 dark:text-slate-400 flex items-center gap-0.5">
                            <Clock className="w-3 h-3" /> {sp.start_time} - {sp.end_time}
                          </span>
                        </div>
                        <h5 className="font-bold text-sm text-slate-900 dark:text-slate-100 mt-1 truncate">
                          {sp.title}
                        </h5>
                      </div>
                    </div>

                    <div className="flex items-center gap-1 shrink-0">
                      {!isDone && (
                        <button
                          type="button"
                          onClick={() => openEditForm(sp)}
                          className="p-1 text-slate-400 hover:text-blue-500 rounded cursor-pointer"
                          title="Sửa ca chạy"
                        >
                          <Edit3 className="w-3.5 h-3.5" />
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => handleDeleteShift(sp)}
                        className="p-1 text-slate-400 hover:text-rose-500 rounded cursor-pointer"
                        title="Xóa ca chạy"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  {/* Cảnh báo trùng lịch học Phenikaa */}
                  {sp.school_conflicts && sp.school_conflicts.length > 0 && (
                    <div className="p-2 rounded-lg bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-[11px] text-rose-700 dark:text-rose-300 flex items-start gap-1.5">
                      <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                      <div>{sp.school_conflicts.join(' • ')}</div>
                    </div>
                  )}

                  {/* Nhãn loại mục đích & tiến độ */}
                  <div className="flex items-center justify-between text-xs pt-1">
                    {sp.purpose_type === 'SAVINGS_GOAL' ? (
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
                        <Target className="w-3.5 h-3.5" />
                        Góp quỹ: {linkedLabel || 'Tiết kiệm'}
                        {typeof sp.linked_goal_progress_percent === 'number' &&
                          ` (${sp.linked_goal_progress_percent}%)`}
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-amber-700 dark:text-amber-300">
                        <Wallet className="w-3.5 h-3.5" />
                        Khoản chi sự kiện
                      </span>
                    )}

                    <span className="font-mono font-bold text-slate-800 dark:text-slate-100">
                      {isDone ? (
                        <span className="text-emerald-600 dark:text-emerald-400">
                          Đã kiếm +{sp.earned_amount.toLocaleString('vi-VN')}đ
                        </span>
                      ) : sp.target_amount > 0 ? (
                        `Chỉ tiêu: ${sp.target_amount.toLocaleString('vi-VN')}đ`
                      ) : (
                        'Chỉ tiêu mở (tự do)'
                      )}
                    </span>
                  </div>

                  {sp.target_amount > 0 && (
                    <div className="w-full h-1.5 rounded-full bg-slate-100 dark:bg-slate-700 overflow-hidden">
                      <div
                        className="h-full rounded-full bg-emerald-500 transition-all"
                        style={{ width: `${sp.progress_percent}%` }}
                      />
                    </div>
                  )}
                </div>

                {/* Nút hành động chốt ca / tất toán */}
                <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-100 dark:border-slate-700/60">
                  {!isDone ? (
                    <button
                      type="button"
                      onClick={() => handleOpenComplete(sp)}
                      className="w-full py-1.5 px-3 text-xs font-bold text-white bg-emerald-600 hover:bg-emerald-700 rounded-lg shadow-xs transition cursor-pointer flex items-center justify-center gap-1.5"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> Chốt Ca & Hạch Toán Tiền
                    </button>
                  ) : sp.purpose_type === 'EXPENSE_EVENT' && !sp.is_expense_settled ? (
                    <div className="w-full flex items-center justify-between gap-2">
                      <span className="text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
                        ✓ Đã gom tiền chờ chi
                      </span>
                      <button
                        type="button"
                        onClick={() => handleSettleLater(sp)}
                        className="px-3 py-1 text-[11px] font-bold text-amber-800 dark:text-amber-200 bg-amber-100 dark:bg-amber-900/60 hover:bg-amber-200 rounded-lg cursor-pointer"
                      >
                        💸 Đã chi khoản này
                      </button>
                    </div>
                  ) : (
                    <span className="text-[11px] font-bold text-emerald-600 dark:text-emerald-400 flex items-center gap-1">
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      {sp.is_expense_settled
                        ? 'Đã chạy & tất toán khoản chi hoàn tất!'
                        : 'Đã chốt ca & cộng vào quỹ tiết kiệm!'}
                    </span>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* Modal Chốt Ca Chạy */}
      {completingShift && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in">
          <div className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl shadow-2xl border border-slate-200 dark:border-slate-800 p-6 space-y-4">
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-3">
              <div>
                <h3 className="text-base font-bold text-slate-800 dark:text-slate-100 flex items-center gap-2">
                  <span>{completingShift.icon}</span> Chốt Ca: {completingShift.title}
                </h3>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  {completingShift.day_name} ({completingShift.shift_date.slice(0, 10)}) •{' '}
                  {completingShift.target_amount > 0
                    ? `Chỉ tiêu: ${completingShift.target_amount.toLocaleString('vi-VN')}đ`
                    : 'Chạy tự do'}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setCompletingShift(null)}
                className="text-slate-400 hover:text-slate-600 cursor-pointer"
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleSubmitComplete} className="space-y-3.5">
              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                    Hôm nay ca này bạn chạy được bao nhiêu?
                  </label>
                  {Number.isFinite(parsedEarned) && parsedEarned > 0 && (
                    <span className="text-xs font-mono font-bold text-emerald-600 dark:text-emerald-400">
                      = {parsedEarned.toLocaleString('vi-VN')}đ
                    </span>
                  )}
                </div>
                <input
                  type="text"
                  inputMode="decimal"
                  value={earnedInput}
                  onChange={(e) => setEarnedInput(e.target.value)}
                  placeholder="VD: 400k, 450k, 500000"
                  required
                  className="w-full px-3 py-2 text-base font-bold font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
                <div className="flex flex-wrap gap-1 mt-1.5">
                  {EARN_PRESETS.map((p) => (
                    <button
                      key={p}
                      type="button"
                      onClick={() => setEarnedInput(p)}
                      className="px-2 py-0.5 text-[10px] font-semibold rounded bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 cursor-pointer"
                    >
                      {p}
                    </button>
                  ))}
                </div>
              </div>

              {completingShift.purpose_type === 'EXPENSE_EVENT' &&
                completingShift.target_amount > 0 &&
                Number.isFinite(parsedEarned) &&
                parsedEarned > completingShift.target_amount &&
                savingsJars.length > 0 && (
                  <div className="p-3 rounded-xl bg-emerald-50/60 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800 space-y-1.5">
                    <div className="text-xs font-bold text-emerald-800 dark:text-emerald-300">
                      🎉 Bạn chạy vượt chỉ tiêu +
                      {(parsedEarned - completingShift.target_amount).toLocaleString('vi-VN')}đ!
                    </div>
                    <label className="block text-[11px] text-slate-600 dark:text-slate-300">
                      Chuyển phần tiền dư này vào đâu?
                    </label>
                    <select
                      value={surplusJarId}
                      onChange={(e) => setSurplusJarId(Number(e.target.value))}
                      className="w-full px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
                    >
                      <option value={0}>🍲 Giữ luôn trong Quỹ Sinh Hoạt</option>
                      {savingsJars.map((j) => (
                        <option key={j.id} value={j.id}>
                          {j.icon} Đẩy sang: {j.name}
                        </option>
                      ))}
                    </select>
                  </div>
                )}

              {completingShift.purpose_type === 'EXPENSE_EVENT' && (
                <label className="flex items-center gap-2 p-2.5 rounded-xl border border-slate-200 dark:border-slate-700 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={settleNow}
                    onChange={(e) => setSettleNow(e.target.checked)}
                    className="w-4 h-4 rounded text-amber-600"
                  />
                  <span className="text-xs text-slate-700 dark:text-slate-300">
                    Tôi cũng đã chi luôn khoản <b>{completingShift.title}</b> rồi (trừ luôn khỏi sổ)
                  </span>
                </label>
              )}

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setCompletingShift(null)}
                  className="px-4 py-2 text-xs font-medium text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={submittingComplete}
                  className="px-5 py-2 text-xs font-bold text-white bg-emerald-600 hover:bg-emerald-700 rounded-lg shadow-sm cursor-pointer"
                >
                  {submittingComplete ? 'Đang chốt...' : 'Xác Nhận Chốt Ca'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}
