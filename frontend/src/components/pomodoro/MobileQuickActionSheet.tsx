import React, { useState } from 'react'
import { CheckSquare, Minus, Plus, Wallet, X } from 'lucide-react'
import { toast } from 'sonner'
import { focusService } from '@/services/focusService'
import { getLocalTodayYmd } from '@/utils/deadlineUtils'
import { parseVietnameseMoney } from '@/utils/moneyUtils'

interface MobileQuickActionSheetProps {
  isOpen: boolean
  onClose: () => void
  onCompleted?: () => void
}

const QUICK_EXPENSE_CHIPS = ['30k', '45k', '50k', '100k']
const QUICK_SHIP_CHIPS = ['150k', '250k', '350k', '500k']

const QUICK_CATEGORIES = [
  { key: 'an_uong', label: '🍜 Ăn uống' },
  { key: 'xang_xe', label: '⛽ Xăng xe' },
  { key: 'mua_sam', label: '🛒 Mua sắm' },
  { key: 'hoc_tap', label: '📚 Học tập' },
  { key: 'khac', label: '💡 Khác' },
]

export const MobileQuickActionSheet: React.FC<MobileQuickActionSheetProps> = ({
  isOpen,
  onClose,
  onCompleted,
}) => {
  const [mode, setMode] = useState<'expense' | 'ship' | 'task' | 'wallet'>('expense')
  const [amount, setAmount] = useState<string>('')
  const [text, setText] = useState<string>('')
  const [category, setCategory] = useState<string>('an_uong')
  const [submitting, setSubmitting] = useState<boolean>(false)

  if (!isOpen) return null

  const parsedMoney = parseVietnameseMoney(amount)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setSubmitting(true)
    try {
      if (mode === 'expense') {
        if (!Number.isFinite(parsedMoney) || parsedMoney <= 0) {
          toast.error('Nhập số tiền đã tiêu (VD: 45k)!')
          setSubmitting(false)
          return
        }
        const catLabel =
          QUICK_CATEGORIES.find((c) => c.key === category)?.label.replace(/^[^\s]+\s/, '') ||
          'Chi tiêu'
        await focusService.logExpense({
          amount: parsedMoney,
          category,
          description: text.trim() || catLabel,
          allow_negative: true,
        })
        toast.success(`Đã ghi chi -${parsedMoney.toLocaleString('vi-VN')}đ!`)
      } else if (mode === 'ship') {
        if (!Number.isFinite(parsedMoney) || parsedMoney <= 0) {
          toast.error('Nhập số tiền kiếm được (VD: 320k)!')
          setSubmitting(false)
          return
        }
        await focusService.logDailyIncome({
          amount: parsedMoney,
          category: 'chay_ship',
          description: text.trim() || '🛵 Tiền chạy ship hôm nay',
        })
        toast.success(`Đã cộng +${parsedMoney.toLocaleString('vi-VN')}đ vào Số Tiền Hiện Có!`)
      } else if (mode === 'task') {
        if (!text.trim()) {
          toast.error('Nhập tên việc cần làm hôm nay!')
          setSubmitting(false)
          return
        }
        await focusService.createMatrixTask({
          title: text.trim(),
          quadrant: 1,
          date: getLocalTodayYmd(),
        })
        toast.success(`Đã thêm việc: "${text.trim()}"!`)
      } else {
        if (!Number.isFinite(parsedMoney)) {
          toast.error('Nhập số tiền hiện có thực tế (VD: 770k)!')
          setSubmitting(false)
          return
        }
        const res = await focusService.syncWalletBalance(parsedMoney, text.trim() || undefined)
        toast.success(res.message)
      }
      setAmount('')
      setText('')
      onCompleted?.()
      onClose()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Không thể lưu thao tác!')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Thao tác nhanh 1 chạm"
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/70 backdrop-blur-sm animate-in fade-in duration-150"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg rounded-t-3xl bg-slate-900 border-t border-white/20 p-4 pb-[max(1.25rem,env(safe-area-inset-bottom))] text-white shadow-2xl space-y-3.5"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between">
          <span className="text-sm font-black text-white">⚡ Ghi Nhanh 2 Giây (Khỏi Vào Tab Con)</span>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-xl bg-slate-800 text-slate-300 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* 4 Nút chọn tác vụ nhanh */}
        <div className="grid grid-cols-4 gap-1.5 p-1 rounded-2xl bg-slate-950 border border-slate-800">
          <button
            type="button"
            onClick={() => setMode('expense')}
            className={`py-2 rounded-xl text-[11px] font-extrabold flex flex-col items-center gap-0.5 cursor-pointer ${
              mode === 'expense' ? 'bg-rose-600 text-white' : 'text-slate-400'
            }`}
          >
            <Minus className="w-4 h-4" />
            <span>Tiêu tiền</span>
          </button>
          <button
            type="button"
            onClick={() => setMode('ship')}
            className={`py-2 rounded-xl text-[11px] font-extrabold flex flex-col items-center gap-0.5 cursor-pointer ${
              mode === 'ship' ? 'bg-emerald-600 text-white' : 'text-slate-400'
            }`}
          >
            <Plus className="w-4 h-4" />
            <span>Ship / Thu</span>
          </button>
          <button
            type="button"
            onClick={() => setMode('task')}
            className={`py-2 rounded-xl text-[11px] font-extrabold flex flex-col items-center gap-0.5 cursor-pointer ${
              mode === 'task' ? 'bg-amber-500 text-slate-950' : 'text-slate-400'
            }`}
          >
            <CheckSquare className="w-4 h-4" />
            <span>Thêm việc</span>
          </button>
          <button
            type="button"
            onClick={() => setMode('wallet')}
            className={`py-2 rounded-xl text-[11px] font-extrabold flex flex-col items-center gap-0.5 cursor-pointer ${
              mode === 'wallet' ? 'bg-cyan-500 text-slate-950' : 'text-slate-400'
            }`}
          >
            <Wallet className="w-4 h-4" />
            <span>Sửa số dư</span>
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          {mode !== 'task' && (
            <>
              <div className="flex flex-wrap gap-1.5">
                {(mode === 'expense' ? QUICK_EXPENSE_CHIPS : QUICK_SHIP_CHIPS).map((c) => (
                  <button
                    key={c}
                    type="button"
                    onClick={() => setAmount(c)}
                    className={`px-3 py-1 rounded-xl text-xs font-bold border cursor-pointer ${
                      amount === c
                        ? 'bg-white text-slate-950 border-white'
                        : 'bg-slate-800 text-slate-200 border-slate-700'
                    }`}
                  >
                    {mode === 'expense' ? `-${c}` : mode === 'ship' ? `+${c}` : c}
                  </button>
                ))}
              </div>
              <input
                type="text"
                inputMode="decimal"
                autoFocus
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                placeholder={
                  mode === 'expense'
                    ? 'Số tiền tiêu (VD: 45k)'
                    : mode === 'ship'
                    ? 'Tiền chạy ship / thu (VD: 320k)'
                    : 'Số tiền hiện có thực tế (VD: 770k)'
                }
                required
                className="w-full px-3.5 py-2.5 text-base font-bold font-mono rounded-2xl bg-slate-950 border border-slate-700 text-white"
              />
            </>
          )}

          {mode === 'expense' && (
            <div className="flex flex-wrap gap-1.5">
              {QUICK_CATEGORIES.map((cat) => (
                <button
                  key={cat.key}
                  type="button"
                  onClick={() => setCategory(cat.key)}
                  className={`px-2.5 py-1 rounded-xl text-xs font-semibold border cursor-pointer ${
                    category === cat.key
                      ? 'bg-rose-600 text-white border-rose-500'
                      : 'bg-slate-800 text-slate-300 border-slate-700'
                  }`}
                >
                  {cat.label}
                </button>
              ))}
            </div>
          )}

          <input
            type="text"
            autoFocus={mode === 'task'}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={
              mode === 'expense'
                ? 'Tiêu việc gì? (VD: Ăn bún bò, Nước mía...)'
                : mode === 'ship'
                ? 'Ghi chú (VD: Chạy ca chiều...)'
                : mode === 'task'
                ? 'Tên việc cần làm hôm nay...'
                : 'Ghi chú (VD: 660k TK + 110k tiền mặt)'
            }
            required={mode === 'task'}
            className="w-full px-3.5 py-2.5 text-sm rounded-2xl bg-slate-950 border border-slate-700 text-white"
          />

          <button
            type="submit"
            disabled={submitting}
            className={`w-full py-3 rounded-2xl text-sm font-black shadow-lg cursor-pointer ${
              mode === 'expense'
                ? 'bg-rose-600 text-white'
                : mode === 'ship'
                ? 'bg-emerald-500 text-slate-950'
                : mode === 'task'
                ? 'bg-amber-400 text-slate-950'
                : 'bg-cyan-400 text-slate-950'
            }`}
          >
            {submitting ? 'Đang lưu...' : '✅ Lưu Ngay'}
          </button>
        </form>
      </div>
    </div>
  )
}
