import React, { useEffect, useState } from 'react'
import {
  ArrowLeftRight,
  Check,
  CheckCircle2,
  Circle,
  Edit3,
  Plus,
  Sparkles,
  Target,
  Trash2,
  Wallet,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  focusService,
  type FinancialJar,
  type FinancialSubGoal,
} from '@/services/focusService'

const SUBGOAL_ICONS = ['🎯', '📽️', '👕', '🎁', '🧧', '💻', '📱', '🛵', '✈️', '📚', '🏠', '💍']
const JAR_ICONS = ['🏺', '🧧', '🍲', '💻', '🛡️', '🎯', '✈️', '🚗', '🏠', '💎']
const JAR_COLORS = ['#EF4444', '#F59E0B', '#10B981', '#3B82F6', '#8B5CF6', '#EC4899', '#06B6D4']

interface SubGoalListProps {
  jar: FinancialJar
  onOpenCreate: (jar: FinancialJar) => void
  onOpenEdit: (jar: FinancialJar, sg: FinancialSubGoal) => void
  onOpenAllocate: (jar: FinancialJar, sg: FinancialSubGoal) => void
  onRefresh: () => void
}

export const JarSubGoalsSection: React.FC<SubGoalListProps> = ({
  jar,
  onOpenCreate,
  onOpenEdit,
  onOpenAllocate,
  onRefresh,
}) => {
  const [busyId, setBusyId] = useState<number | null>(null)
  const [expanded, setExpanded] = useState<boolean>(() => (jar.sub_goals?.length || 0) > 0 || jar.jar_type === 'TET')

  const subGoals = jar.sub_goals || []
  const completedCount = subGoals.filter((s) => s.is_completed).length
  const unallocated = Math.max(0, jar.unallocated_target_amount ?? (jar.target_amount - subGoals.reduce((a, b) => a + b.target_amount, 0)))

  const handleToggle = async (sg: FinancialSubGoal) => {
    if (busyId === sg.id) return
    setBusyId(sg.id)
    try {
      const updated = await focusService.toggleSubGoal(sg.id)
      toast.success(
        updated.is_completed
          ? `Đã hoàn thành mục tiêu con "${updated.title}"! 🎉`
          : `Đã chuyển "${updated.title}" về trạng thái đang tích.`
      )
      onRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Lỗi khi cập nhật mục tiêu con!')
    } finally {
      setBusyId(null)
    }
  }

  const handleDelete = async (sg: FinancialSubGoal) => {
    if (busyId === sg.id) return
    setBusyId(sg.id)
    try {
      await focusService.deleteSubGoal(sg.id)
      toast.success(`Đã xóa mục tiêu con "${sg.title}"`)
      onRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Lỗi khi xóa mục tiêu con!')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="mt-3 pt-2.5 border-t border-slate-100 dark:border-slate-700/60 space-y-2">
      <div className="flex items-center justify-between gap-1">
        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          className="text-[11px] font-bold text-slate-600 dark:text-slate-300 hover:text-blue-600 dark:hover:text-blue-400 flex items-center gap-1 cursor-pointer"
        >
          <Target className="w-3.5 h-3.5 text-amber-500" />
          <span>
            Mục tiêu con ({completedCount}/{subGoals.length})
          </span>
        </button>
        <button
          type="button"
          onClick={() => {
            setExpanded(true)
            onOpenCreate(jar)
          }}
          className="inline-flex items-center gap-0.5 px-2 py-0.5 text-[10px] font-bold rounded-md bg-blue-50 dark:bg-blue-950/50 text-blue-600 dark:text-blue-300 hover:bg-blue-100 dark:hover:bg-blue-900/60 transition cursor-pointer"
          title="Tách thêm mục tiêu nhỏ bên trong hũ này"
        >
          <Plus className="w-3 h-3" /> Tách mục tiêu
        </button>
      </div>

      {expanded && (
        <div className="space-y-1.5">
          {subGoals.length === 0 ? (
            <p className="text-[11px] text-slate-400 italic py-1">
              Chưa tách mục tiêu con. Bấm "+ Tách mục tiêu" để chia nhỏ quỹ {jar.target_amount.toLocaleString('vi-VN')}đ.
            </p>
          ) : (
            subGoals.map((sg) => {
              const isBusy = busyId === sg.id
              return (
                <div
                  key={sg.id}
                  className={`p-2 rounded-lg border text-[11px] transition-all ${
                    sg.is_completed
                      ? 'border-emerald-200/80 dark:border-emerald-900/60 bg-emerald-50/50 dark:bg-emerald-950/20'
                      : 'border-slate-200/80 dark:border-slate-700/70 bg-slate-50/70 dark:bg-slate-800/50'
                  }`}
                >
                  <div className="flex items-start justify-between gap-1.5">
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleToggle(sg)}
                      className="flex items-start gap-1.5 text-left flex-1 min-w-0 cursor-pointer group"
                      title={sg.is_completed ? 'Bấm để bỏ hoàn thành' : 'Bấm để đánh dấu đã tích & xong'}
                    >
                      {sg.is_completed ? (
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0 mt-0.5" />
                      ) : (
                        <Circle className="w-3.5 h-3.5 text-slate-400 group-hover:text-emerald-500 shrink-0 mt-0.5" />
                      )}
                      <span className="truncate font-semibold text-slate-800 dark:text-slate-100">
                        <span className="mr-1">{sg.icon || '🎯'}</span>
                        <span className={sg.is_completed ? 'line-through text-slate-500 dark:text-slate-400' : ''}>
                          {sg.title}
                        </span>
                      </span>
                    </button>

                    <div className="flex items-center gap-1 shrink-0">
                      {!sg.is_completed && jar.current_balance > 0 && (
                        <button
                          type="button"
                          onClick={() => onOpenAllocate(jar, sg)}
                          className="p-1 text-emerald-600 hover:bg-emerald-100 dark:hover:bg-emerald-950/60 rounded transition cursor-pointer"
                          title="Chuyển tiền từ hũ cha vào mục tiêu con này"
                        >
                          <Wallet className="w-3 h-3" />
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => onOpenEdit(jar, sg)}
                        className="p-1 text-slate-400 hover:text-blue-500 rounded transition cursor-pointer"
                        title="Sửa mục tiêu con"
                      >
                        <Edit3 className="w-3 h-3" />
                      </button>
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleDelete(sg)}
                        className="p-1 text-slate-400 hover:text-rose-500 rounded transition cursor-pointer"
                        title="Xóa mục tiêu con"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </div>
                  </div>

                  <div className="mt-1 flex items-center justify-between text-[10px] pl-5">
                    <span className={sg.is_completed ? 'text-emerald-600 dark:text-emerald-400 font-bold' : 'text-slate-500 dark:text-slate-400'}>
                      {sg.saved_amount.toLocaleString('vi-VN')}đ / {sg.target_amount.toLocaleString('vi-VN')}đ
                    </span>
                    <span className={`font-bold ${sg.is_completed ? 'text-emerald-600 dark:text-emerald-400' : 'text-slate-500'}`}>
                      {sg.progress_percent}%
                    </span>
                  </div>
                  <div className="mt-1 ml-5 h-1 rounded-full bg-slate-200 dark:bg-slate-700 overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all ${sg.is_completed ? 'bg-emerald-500' : 'bg-blue-500'}`}
                      style={{ width: `${sg.progress_percent}%` }}
                    />
                  </div>
                </div>
              )
            })
          )}

          {subGoals.length > 0 && jar.target_amount > 0 && (
            <div className="flex items-center justify-between text-[10px] px-1 pt-0.5 text-slate-500 dark:text-slate-400">
              <span>Chưa chia vào mục con:</span>
              <span className="font-mono font-bold text-slate-700 dark:text-slate-200">
                {unallocated.toLocaleString('vi-VN')}đ
              </span>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

interface SubGoalModalProps {
  isOpen: boolean
  jar: FinancialJar | null
  editingSubGoal: FinancialSubGoal | null
  onClose: () => void
  onSaved: () => void
}

export const SubGoalFormModal: React.FC<SubGoalModalProps> = ({
  isOpen,
  jar,
  editingSubGoal,
  onClose,
  onSaved,
}) => {
  const [title, setTitle] = useState('')
  const [targetAmount, setTargetAmount] = useState('')
  const [savedAmount, setSavedAmount] = useState('0')
  const [icon, setIcon] = useState('🎯')
  const [note, setNote] = useState('')
  const [isCompleted, setIsCompleted] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    if (!isOpen) return
    if (editingSubGoal) {
      setTitle(editingSubGoal.title)
      setTargetAmount(String(editingSubGoal.target_amount))
      setSavedAmount(String(editingSubGoal.saved_amount))
      setIcon(editingSubGoal.icon || '🎯')
      setNote(editingSubGoal.note || '')
      setIsCompleted(editingSubGoal.is_completed)
    } else {
      setTitle('')
      setTargetAmount('')
      setSavedAmount('0')
      setIcon('🎯')
      setNote('')
      setIsCompleted(false)
    }
  }, [isOpen, editingSubGoal])

  if (!isOpen || !jar) return null

  const unallocated = Math.max(0, jar.unallocated_target_amount ?? 0)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const targetVal = parseFloat(targetAmount.replace(/,/g, ''))
    const savedVal = parseFloat(savedAmount.replace(/,/g, '') || '0')
    if (!title.trim()) {
      toast.error('Vui lòng nhập tên mục tiêu con!')
      return
    }
    if (isNaN(targetVal) || targetVal <= 0) {
      toast.error('Số tiền mục tiêu con phải lớn hơn 0đ!')
      return
    }

    setSubmitting(true)
    try {
      if (editingSubGoal) {
        await focusService.updateSubGoal(editingSubGoal.id, {
          title: title.trim(),
          target_amount: targetVal,
          saved_amount: isNaN(savedVal) ? 0 : Math.max(0, savedVal),
          is_completed: isCompleted,
          icon,
          note: note.trim() || undefined,
        })
        toast.success(`Đã cập nhật mục tiêu con "${title.trim()}"!`)
      } else {
        await focusService.createSubGoal(jar.id, {
          title: title.trim(),
          target_amount: targetVal,
          saved_amount: isCompleted ? targetVal : isNaN(savedVal) ? 0 : Math.max(0, savedVal),
          is_completed: isCompleted,
          icon,
          note: note.trim() || undefined,
        })
        toast.success(`Đã tách mục tiêu con "${title.trim()}" trong ${jar.name}!`)
      }
      onSaved()
      onClose()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Lỗi khi lưu mục tiêu con!')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in">
      <div className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl shadow-2xl border border-slate-200 dark:border-slate-800 p-6 space-y-4">
        <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-3">
          <div>
            <h3 className="text-base font-bold text-slate-800 dark:text-slate-100 flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-amber-500" />
              {editingSubGoal ? 'Sửa Mục Tiêu Con' : `Tách Mục Tiêu Con — ${jar.name}`}
            </h3>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Tổng hũ cha: {jar.target_amount.toLocaleString('vi-VN')}đ • Chưa chia:{' '}
              {unallocated.toLocaleString('vi-VN')}đ
            </p>
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-600 cursor-pointer">
            ✕
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Biểu tượng
            </label>
            <div className="flex flex-wrap gap-1.5">
              {SUBGOAL_ICONS.map((ic) => (
                <button
                  key={ic}
                  type="button"
                  onClick={() => setIcon(ic)}
                  className={`w-8 h-8 rounded-lg border text-base flex items-center justify-center cursor-pointer transition ${
                    icon === ic
                      ? 'border-blue-500 bg-blue-50 dark:bg-blue-950/60 scale-105'
                      : 'border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800'
                  }`}
                >
                  {ic}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Tên mục tiêu con
            </label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Ví dụ: Mua máy chiếu, Quần áo Tết, Lì xì..."
              required
              className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                Số tiền cần cho mục tiêu này (VNĐ)
              </label>
              {!editingSubGoal && unallocated > 0 && (
                <button
                  type="button"
                  onClick={() => setTargetAmount(String(unallocated))}
                  className="text-[10px] font-bold text-blue-600 dark:text-blue-400 hover:underline cursor-pointer"
                >
                  Lấy phần còn lại ({unallocated.toLocaleString('vi-VN')}đ)
                </button>
              )}
            </div>
            <input
              type="number"
              step="10000"
              value={targetAmount}
              onChange={(e) => setTargetAmount(e.target.value)}
              placeholder="3500000"
              required
              className="w-full px-3 py-2 text-base font-bold font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <label className="flex items-start gap-2.5 p-3 rounded-xl border border-emerald-200 dark:border-emerald-900/50 bg-emerald-50/40 dark:bg-emerald-950/20 cursor-pointer">
            <input
              type="checkbox"
              checked={isCompleted}
              onChange={(e) => {
                const checked = e.target.checked
                setIsCompleted(checked)
                if (checked && targetAmount) {
                  setSavedAmount(targetAmount)
                }
              }}
              className="mt-0.5 w-4 h-4 rounded text-emerald-600 focus:ring-emerald-500"
            />
            <div>
              <span className="text-xs font-bold text-emerald-800 dark:text-emerald-300 block">
                Đã tích lũy & hoàn thành xong từ trước
              </span>
              <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                Tự động tính 100% mục tiêu này vào tổng tiến độ của {jar.name} mà không trừ tiền mặt hiện có.
              </span>
            </div>
          </label>

          {!isCompleted && (
            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                Số tiền đã tích riêng cho mục tiêu này (tuỳ chọn)
              </label>
              <input
                type="number"
                step="10000"
                value={savedAmount}
                onChange={(e) => setSavedAmount(e.target.value)}
                placeholder="0"
                className="w-full px-3 py-1.5 text-sm font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
              />
            </div>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Ghi chú (tuỳ chọn)
            </label>
            <input
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Ví dụ: Đã chốt đơn hoặc dự kiến mua tuần cuối tháng..."
              className="w-full px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
            />
          </div>

          <div className="pt-2 flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-xs font-medium text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg cursor-pointer"
            >
              Hủy
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-5 py-2 text-xs font-bold text-white bg-blue-600 hover:bg-blue-700 rounded-lg shadow-sm cursor-pointer inline-flex items-center gap-1.5"
            >
              <Check className="w-3.5 h-3.5" />
              {submitting ? 'Đang lưu...' : editingSubGoal ? 'Lưu Thay Đổi' : 'Thêm Mục Tiêu Con'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

interface JarEditorModalProps {
  isOpen: boolean
  editingJar: FinancialJar | null
  onClose: () => void
  onSaved: () => void
}

export const JarEditorModal: React.FC<JarEditorModalProps> = ({
  isOpen,
  editingJar,
  onClose,
  onSaved,
}) => {
  const [name, setName] = useState('')
  const [targetAmount, setTargetAmount] = useState('2000000')
  const [currentBalance, setCurrentBalance] = useState('0')
  const [icon, setIcon] = useState('🏺')
  const [color, setColor] = useState('#3B82F6')
  const [note, setNote] = useState('')
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    if (!isOpen) return
    if (editingJar) {
      setName(editingJar.name)
      setTargetAmount(String(editingJar.target_amount || 0))
      setCurrentBalance(String(editingJar.current_balance || 0))
      setIcon(editingJar.icon || '🏺')
      setColor(editingJar.color || '#3B82F6')
      setNote(editingJar.note || '')
    } else {
      setName('')
      setTargetAmount('2000000')
      setCurrentBalance('0')
      setIcon('🏺')
      setColor('#3B82F6')
      setNote('')
    }
  }, [isOpen, editingJar])

  if (!isOpen) return null

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const target = parseFloat(targetAmount.replace(/,/g, '') || '0')
    const bal = parseFloat(currentBalance.replace(/,/g, '') || '0')
    if (!name.trim()) {
      toast.error('Vui lòng nhập tên hũ tài chính!')
      return
    }
    if (target < 0 || bal < 0) {
      toast.error('Số tiền mục tiêu và số dư không được là số âm!')
      return
    }

    setSubmitting(true)
    try {
      if (editingJar) {
        await focusService.updateFinancialJar(editingJar.id, {
          name: name.trim(),
          target_amount: target,
          current_balance: bal,
          icon,
          color,
          note: note.trim() || undefined,
        })
        toast.success(`Đã cập nhật hũ "${name.trim()}"!`)
      } else {
        await focusService.createFinancialJar({
          name: name.trim(),
          jar_type: 'CUSTOM',
          target_amount: target,
          current_balance: bal,
          icon,
          color,
          note: note.trim() || undefined,
        })
        toast.success(`Đã tạo hũ mới "${name.trim()}"!`)
      }
      onSaved()
      onClose()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Lỗi khi lưu hũ tài chính!')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in">
      <div className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl shadow-2xl border border-slate-200 dark:border-slate-800 p-6 space-y-4">
        <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-3">
          <h3 className="text-base font-bold text-slate-800 dark:text-slate-100">
            {editingJar ? `Chỉnh Sửa Hũ: ${editingJar.name}` : 'Tạo Hũ Tài Chính Riêng Mới'}
          </h3>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-600 cursor-pointer">
            ✕
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Tên hũ
            </label>
            <input
              type="text"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Ví dụ: Quỹ Mua Máy Chiếu, Quỹ Du Lịch..."
              required
              className="w-full px-3 py-2 text-sm rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                Mục tiêu (VNĐ)
              </label>
              <input
                type="number"
                step="50000"
                value={targetAmount}
                onChange={(e) => setTargetAmount(e.target.value)}
                className="w-full px-3 py-2 text-sm font-bold font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
                Số dư tiền mặt (VNĐ)
              </label>
              <input
                type="number"
                step="10000"
                value={currentBalance}
                onChange={(e) => setCurrentBalance(e.target.value)}
                className="w-full px-3 py-2 text-sm font-bold font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Icon & Màu sắc
            </label>
            <div className="flex flex-wrap gap-1.5 mb-2">
              {JAR_ICONS.map((ic) => (
                <button
                  key={ic}
                  type="button"
                  onClick={() => setIcon(ic)}
                  className={`w-8 h-8 rounded-lg border text-base flex items-center justify-center cursor-pointer ${
                    icon === ic ? 'border-blue-500 bg-blue-50 dark:bg-blue-950/60' : 'border-slate-200 dark:border-slate-700'
                  }`}
                >
                  {ic}
                </button>
              ))}
            </div>
            <div className="flex gap-2">
              {JAR_COLORS.map((c) => (
                <button
                  key={c}
                  type="button"
                  onClick={() => setColor(c)}
                  className={`w-6 h-6 rounded-full cursor-pointer transition ${
                    color === c ? 'ring-2 ring-offset-2 ring-blue-500 scale-110' : ''
                  }`}
                  style={{ backgroundColor: c }}
                />
              ))}
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Ghi chú
            </label>
            <input
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Mô tả mục đích của hũ này..."
              className="w-full px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
            />
          </div>

          <div className="pt-2 flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-xs font-medium text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg cursor-pointer"
            >
              Hủy
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-5 py-2 text-xs font-bold text-white bg-blue-600 hover:bg-blue-700 rounded-lg shadow-sm cursor-pointer"
            >
              {submitting ? 'Đang lưu...' : editingJar ? 'Lưu Thay Đổi' : 'Tạo Hũ'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

interface TransferModalProps {
  isOpen: boolean
  jars: FinancialJar[]
  onClose: () => void
  onTransferred: () => void
}

export const JarTransferModal: React.FC<TransferModalProps> = ({
  isOpen,
  jars,
  onClose,
  onTransferred,
}) => {
  const [fromId, setFromId] = useState<number>(0)
  const [toId, setToId] = useState<number>(0)
  const [amount, setAmount] = useState('100000')
  const [note, setNote] = useState('')
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    if (isOpen && jars.length >= 2) {
      const living = jars.find((j) => j.current_balance > 0) || jars[0]
      const target = jars.find((j) => j.id !== living.id) || jars[1]
      setFromId(living.id)
      setToId(target.id)
      setAmount('100000')
      setNote('')
    }
  }, [isOpen, jars])

  if (!isOpen || jars.length < 2) return null

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const amt = parseFloat(amount.replace(/,/g, ''))
    if (isNaN(amt) || amt <= 0) {
      toast.error('Số tiền chuyển phải lớn hơn 0đ!')
      return
    }
    if (fromId === toId) {
      toast.error('Vui lòng chọn 2 hũ khác nhau!')
      return
    }

    setSubmitting(true)
    try {
      const res = await focusService.transferBetweenJars({
        from_jar_id: fromId,
        to_jar_id: toId,
        amount: amt,
        note: note.trim() || undefined,
      })
      toast.success(res.message)
      onTransferred()
      onClose()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Lỗi khi chuyển tiền giữa các hũ!')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in">
      <div className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl shadow-2xl border border-slate-200 dark:border-slate-800 p-6 space-y-4">
        <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-3">
          <h3 className="text-base font-bold text-slate-800 dark:text-slate-100 flex items-center gap-2">
            <ArrowLeftRight className="w-4 h-4 text-blue-500" /> Chuyển Tiền Giữa Các Hũ
          </h3>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-600 cursor-pointer">
            ✕
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Từ hũ nguồn
            </label>
            <select
              value={fromId}
              onChange={(e) => setFromId(Number(e.target.value))}
              className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
            >
              {jars.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.icon} {j.name} (Số dư: {j.current_balance.toLocaleString('vi-VN')}đ)
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Sang hũ đích
            </label>
            <select
              value={toId}
              onChange={(e) => setToId(Number(e.target.value))}
              className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
            >
              {jars.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.icon} {j.name} (Số dư: {j.current_balance.toLocaleString('vi-VN')}đ)
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Số tiền chuyển (VNĐ)
            </label>
            <input
              type="number"
              step="10000"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              required
              className="w-full px-3 py-2 text-base font-bold font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Ghi chú (tuỳ chọn)
            </label>
            <input
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Ví dụ: Dồn tiền tiết kiệm sang quỹ Tết..."
              className="w-full px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
            />
          </div>

          <div className="pt-2 flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-xs font-medium text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg cursor-pointer"
            >
              Hủy
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-5 py-2 text-xs font-bold text-white bg-blue-600 hover:bg-blue-700 rounded-lg shadow-sm cursor-pointer"
            >
              {submitting ? 'Đang chuyển...' : 'Xác Nhận Chuyển'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

interface AllocateModalProps {
  isOpen: boolean
  jar: FinancialJar | null
  subGoal: FinancialSubGoal | null
  onClose: () => void
  onAllocated: () => void
}

export const AllocateSubGoalModal: React.FC<AllocateModalProps> = ({
  isOpen,
  jar,
  subGoal,
  onClose,
  onAllocated,
}) => {
  const [amount, setAmount] = useState('')
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    if (isOpen && jar && subGoal) {
      const remaining = Math.max(0, subGoal.target_amount - subGoal.saved_amount)
      const suggested = Math.min(Math.max(0, jar.current_balance), remaining || jar.current_balance)
      setAmount(String(suggested || 0))
    }
  }, [isOpen, jar, subGoal])

  if (!isOpen || !jar || !subGoal) return null

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    const amt = parseFloat(amount.replace(/,/g, ''))
    if (isNaN(amt) || amt <= 0) {
      toast.error('Số tiền phân bổ phải lớn hơn 0đ!')
      return
    }
    setSubmitting(true)
    try {
      await focusService.allocateToSubGoal(subGoal.id, amt)
      toast.success(`Đã phân bổ ${amt.toLocaleString('vi-VN')}đ cho "${subGoal.title}"!`)
      onAllocated()
      onClose()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Lỗi khi phân bổ tiền!')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm animate-in fade-in">
      <div className="w-full max-w-sm bg-white dark:bg-slate-900 rounded-2xl shadow-2xl border border-slate-200 dark:border-slate-800 p-5 space-y-4">
        <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-3">
          <h3 className="text-sm font-bold text-slate-800 dark:text-slate-100">
            Phân Bổ Tiền Vào "{subGoal.title}"
          </h3>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-600 cursor-pointer">
            ✕
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            Số dư khả dụng trong <b>{jar.name}</b>:{' '}
            <b className="text-emerald-600 dark:text-emerald-400">
              {jar.current_balance.toLocaleString('vi-VN')}đ
            </b>
          </p>
          <div>
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300 mb-1">
              Số tiền muốn phân bổ (VNĐ)
            </label>
            <input
              type="number"
              step="10000"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              required
              className="w-full px-3 py-2 text-base font-bold font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800"
            />
          </div>
          <div className="pt-1 flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 text-xs text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg cursor-pointer"
            >
              Hủy
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-4 py-1.5 text-xs font-bold text-white bg-emerald-600 hover:bg-emerald-700 rounded-lg cursor-pointer"
            >
              {submitting ? 'Đang chuyển...' : 'Xác Nhận'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
