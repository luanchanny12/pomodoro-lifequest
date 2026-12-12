import React, { useEffect, useState } from 'react'
import {
  ArrowDownRight,
  ArrowUpRight,
  Calendar,
  ChevronLeft,
  ChevronRight,
  Clock,
  Minus,
  Plus,
  TrendingDown,
  TrendingUp,
  Wallet,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  focusService,
  type DailyCashflowResponse,
  type FinancialJar,
  type JarTransaction,
} from '@/services/focusService'
import { getLocalTodayYmd } from '@/utils/deadlineUtils'
import { parseVietnameseMoney } from '@/utils/moneyUtils'

interface DailyCashflowTabProps {
  jars: FinancialJar[]
  allTransactions: JarTransaction[]
  onRefresh: () => void
}

const EXPENSE_CATEGORIES = [
  { key: 'an_uong', label: '🍜 Ăn uống' },
  { key: 'xang_xe', label: '⛽ Xăng xe' },
  { key: 'mua_sam', label: '🛒 Mua sắm' },
  { key: 'hoc_tap', label: '📚 Học tập' },
  { key: 'khac', label: '💡 Khác' },
]

const INCOME_PRESETS = ['100k', '250k', '500k', '1tr']
const EXPENSE_PRESETS = ['30k', '50k', '100k', '200k']

function shiftYmd(ymd: string, deltaDays: number): string {
  const [y, m, d] = ymd.split('-').map(Number)
  const dt = new Date(y, (m || 1) - 1, (d || 1) + deltaDays)
  const yy = dt.getFullYear()
  const mm = String(dt.getMonth() + 1).padStart(2, '0')
  const dd = String(dt.getDate()).padStart(2, '0')
  return `${yy}-${mm}-${dd}`
}

export const DailyCashflowTab: React.FC<DailyCashflowTabProps> = ({
  jars,
  allTransactions,
  onRefresh,
}) => {
  const todayYmd = getLocalTodayYmd()
  const [selectedDate, setSelectedDate] = useState<string>(todayYmd)
  const [cashflow, setCashflow] = useState<DailyCashflowResponse | null>(null)
  const [loadingCashflow, setLoadingCashflow] = useState<boolean>(false)
  const [txViewMode, setTxViewMode] = useState<'day' | 'recent'>('day')

  // Form A: Thu nhập hôm nay
  const [incomeAmount, setIncomeAmount] = useState<string>('')
  const [incomeDesc, setIncomeDesc] = useState<string>('')
  const [incomeTarget, setIncomeTarget] = useState<string>('living')
  const [submittingIncome, setSubmittingIncome] = useState<boolean>(false)

  // Form B: Chi tiêu hằng ngày
  const [expenseAmount, setExpenseAmount] = useState<string>('')
  const [expenseCategory, setExpenseCategory] = useState<string>('an_uong')
  const [expenseDesc, setExpenseDesc] = useState<string>('')
  const [submittingExpense, setSubmittingExpense] = useState<boolean>(false)

  const livingJar = jars.find((j) => j.jar_type === 'LIVING') || jars[0]
  const savingsJars = jars.filter((j) => j.jar_type !== 'LIVING')

  const loadCashflow = async (dateStr: string = selectedDate) => {
    if (typeof focusService.getDailyCashflow !== 'function') return
    setLoadingCashflow(true)
    try {
      const data = await focusService.getDailyCashflow(dateStr)
      setCashflow(data)
    } catch {
      // Fall back gracefully using local transaction filter if API unavailable
    } finally {
      setLoadingCashflow(false)
    }
  }

  useEffect(() => {
    loadCashflow(selectedDate)
  }, [selectedDate, allTransactions.length, allTransactions[0]?.id, livingJar?.current_balance])

  const parsedIncome = parseVietnameseMoney(incomeAmount)
  const parsedExpense = parseVietnameseMoney(expenseAmount)

  const handleSubmitIncome = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!Number.isFinite(parsedIncome) || parsedIncome <= 0) {
      toast.error('Vui lòng nhập số tiền kiếm được hợp lệ (VD: 260k, 500k, 1tr2)!')
      return
    }
    setSubmittingIncome(true)
    try {
      const desc = incomeDesc.trim() || 'Thu nhập trong ngày'
      if (incomeTarget === 'split') {
        const res = await focusService.depositGigEarnings({
          amount: parsedIncome,
          tet_percent: 60,
          living_percent: 40,
          description: desc,
        })
        toast.success(res.message)
      } else {
        const destJarId =
          incomeTarget === 'living' ? livingJar?.id : Number(incomeTarget) || livingJar?.id
        const customTime =
          selectedDate !== todayYmd ? `${selectedDate}T12:00:00` : undefined
        const res = await focusService.logDailyIncome({
          amount: parsedIncome,
          jar_id: destJarId,
          category: 'thu_nhap',
          description: desc,
          transaction_time: customTime,
        })
        toast.success(res.advice || `Đã cộng +${parsedIncome.toLocaleString('vi-VN')}đ!`)
      }
      setIncomeAmount('')
      setIncomeDesc('')
      await loadCashflow(selectedDate)
      onRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Lỗi khi ghi nhận thu nhập!')
    } finally {
      setSubmittingIncome(false)
    }
  }

  const handleSubmitExpense = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!Number.isFinite(parsedExpense) || parsedExpense <= 0) {
      toast.error('Vui lòng nhập số tiền chi tiêu hợp lệ (VD: 35k, 50k, 120k)!')
      return
    }
    setSubmittingExpense(true)
    try {
      const res = await focusService.logExpense({
        amount: parsedExpense,
        jar_id: livingJar?.id,
        category: expenseCategory,
        description: expenseDesc.trim() || 'Chi tiêu hằng ngày',
        allow_negative: true,
      })
      toast.success(res.advice || `Đã ghi chi -${parsedExpense.toLocaleString('vi-VN')}đ!`)
      setExpenseAmount('')
      setExpenseDesc('')
      await loadCashflow(selectedDate)
      onRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Lỗi khi ghi nhận chi tiêu!')
    } finally {
      setSubmittingExpense(false)
    }
  }

  const dayTxs = cashflow?.transactions ?? allTransactions.filter((t) => (t.transaction_time || t.created_at || '').slice(0, 10) === selectedDate)
  const displayedTxs = txViewMode === 'day' ? dayTxs : allTransactions

  const todayIncome = cashflow?.today_income ?? dayTxs.filter((t) => t.amount > 0).reduce((s, t) => s + t.amount, 0)
  const todayExpense = cashflow?.today_expense ?? dayTxs.filter((t) => t.amount < 0).reduce((s, t) => s + Math.abs(t.amount), 0)
  const todayNet = cashflow?.today_net ?? todayIncome - todayExpense
  const livingBalance = cashflow?.living_jar_balance ?? livingJar?.current_balance ?? 0

  return (
    <div className="space-y-5">
      {/* Thanh chọn ngày */}
      <div className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200 dark:border-slate-700/70">
        <div className="flex items-center gap-2 text-xs font-bold text-slate-700 dark:text-slate-200">
          <Calendar className="w-4 h-4 text-blue-500" />
          <span>Sổ Thu - Chi Hằng Ngày</span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setSelectedDate((d) => shiftYmd(d, -1))}
            className="p-1.5 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700 cursor-pointer"
            title="Ngày trước"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
          </button>
          <input
            type="date"
            value={selectedDate}
            onChange={(e) => e.target.value && setSelectedDate(e.target.value)}
            className="px-2.5 py-1 text-xs font-mono font-bold rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700"
          />
          <button
            type="button"
            onClick={() => setSelectedDate(todayYmd)}
            className={`px-2.5 py-1 text-xs font-semibold rounded-lg border cursor-pointer ${
              selectedDate === todayYmd
                ? 'bg-blue-600 text-white border-blue-600'
                : 'bg-white dark:bg-slate-800 border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300'
            }`}
          >
            Hôm nay
          </button>
          <button
            type="button"
            onClick={() => setSelectedDate((d) => shiftYmd(d, 1))}
            className="p-1.5 rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700 cursor-pointer"
            title="Ngày sau"
          >
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* 4 KPI Cards: SỐ TIỀN HIỆN CÓ + Kiếm được + Đã tiêu + Chênh lệch ròng */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
        <div className="p-4 rounded-xl border-2 border-amber-300/80 dark:border-amber-700/60 bg-gradient-to-br from-amber-50/70 to-emerald-50/40 dark:from-amber-950/25 dark:to-emerald-950/20">
          <div className="flex items-center justify-between text-xs font-bold text-amber-800 dark:text-amber-300 mb-1">
            <span>💰 Số Tiền Hiện Có</span>
            <Wallet className="w-4 h-4 text-amber-600" />
          </div>
          <div
            className={`text-xl font-extrabold font-mono ${
              livingBalance >= 0
                ? 'text-emerald-700 dark:text-emerald-300'
                : 'text-rose-600 dark:text-rose-400'
            }`}
          >
            {livingBalance.toLocaleString('vi-VN')}đ
          </div>
          <div className="text-[10px] text-slate-500 dark:text-slate-400 mt-1">
            Đồng bộ tự động khi báo tiền / chạy ship trên Telegram
          </div>
        </div>

        <div className="p-4 rounded-xl border border-emerald-200/80 dark:border-emerald-900/60 bg-emerald-50/50 dark:bg-emerald-950/20">
          <div className="flex items-center justify-between text-xs font-bold text-emerald-700 dark:text-emerald-300 mb-1">
            <span>Kiếm được ({selectedDate === todayYmd ? 'Hôm nay' : selectedDate})</span>
            <TrendingUp className="w-4 h-4" />
          </div>
          <div className="text-xl font-extrabold font-mono text-emerald-700 dark:text-emerald-300">
            +{todayIncome.toLocaleString('vi-VN')}đ
          </div>
          <div className="text-[10px] text-slate-500 dark:text-slate-400 mt-1">
            Nhắn Tele: &quot;nay chạy ship được 300k&quot;
          </div>
        </div>

        <div className="p-4 rounded-xl border border-rose-200/80 dark:border-rose-900/60 bg-rose-50/50 dark:bg-rose-950/20">
          <div className="flex items-center justify-between text-xs font-bold text-rose-700 dark:text-rose-300 mb-1">
            <span>Đã tiêu ({selectedDate === todayYmd ? 'Hôm nay' : selectedDate})</span>
            <TrendingDown className="w-4 h-4" />
          </div>
          <div className="text-xl font-extrabold font-mono text-rose-600 dark:text-rose-400">
            -{todayExpense.toLocaleString('vi-VN')}đ
          </div>
          <div className="text-[10px] text-slate-500 dark:text-slate-400 mt-1">
            Nhắn Tele: &quot;nay tiêu 45k ăn phở&quot;
          </div>
        </div>

        <div className="p-4 rounded-xl border border-blue-200/80 dark:border-blue-900/60 bg-blue-50/50 dark:bg-blue-950/20">
          <div className="flex items-center justify-between text-xs font-bold text-blue-700 dark:text-blue-300 mb-1">
            <span>Thu - Chi ròng trong ngày</span>
            <Wallet className="w-4 h-4" />
          </div>
          <div
            className={`text-xl font-extrabold font-mono ${
              todayNet >= 0
                ? 'text-blue-700 dark:text-blue-300'
                : 'text-rose-600 dark:text-rose-400'
            }`}
          >
            {todayNet >= 0 ? '+' : ''}
            {todayNet.toLocaleString('vi-VN')}đ
          </div>
          <div className="text-[10px] text-slate-500 dark:text-slate-400 mt-1">
            Tự cộng/trừ thẳng vào Số Tiền Hiện Có
          </div>
        </div>
      </div>

      {/* 2 Form Nhập Xuất Nhanh: Kiếm được (+) và Tiêu gì (-) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Form A: Nhập tiền kiếm được */}
        <form
          onSubmit={handleSubmitIncome}
          className="p-4 rounded-xl border border-emerald-200/80 dark:border-emerald-900/60 bg-white dark:bg-slate-800/40 space-y-3"
        >
          <div className="flex items-center justify-between">
            <h5 className="text-xs font-bold text-emerald-700 dark:text-emerald-300 flex items-center gap-1.5">
              <Plus className="w-4 h-4" /> Ghi Tiền Kiếm Được (+ Thu nhập)
            </h5>
            {Number.isFinite(parsedIncome) && parsedIncome > 0 && (
              <span className="text-[11px] font-mono font-bold text-emerald-600 dark:text-emerald-400">
                +{parsedIncome.toLocaleString('vi-VN')}đ
              </span>
            )}
          </div>

          <div>
            <input
              type="text"
              inputMode="decimal"
              value={incomeAmount}
              onChange={(e) => setIncomeAmount(e.target.value)}
              placeholder="Số tiền kiếm được (VD: 260k, 500k, 1tr2)"
              required
              className="w-full px-3 py-2 text-sm font-bold font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
            <div className="flex flex-wrap gap-1 mt-1.5">
              {INCOME_PRESETS.map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => setIncomeAmount(p)}
                  className="px-2 py-0.5 text-[10px] font-semibold rounded bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 cursor-pointer"
                >
                  +{p}
                </button>
              ))}
            </div>
          </div>

          <input
            type="text"
            value={incomeDesc}
            onChange={(e) => setIncomeDesc(e.target.value)}
            placeholder="Nguồn tiền (VD: Chạy xe ca trưa, Freelance, Phụ huynh cho...)"
            className="w-full px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
          />

          <div className="flex flex-col sm:flex-row gap-2">
            <select
              value={incomeTarget}
              onChange={(e) => setIncomeTarget(e.target.value)}
              className="flex-1 px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
            >
              <option value="living">🍲 Vào Quỹ Sinh Hoạt Hàng Ngày</option>
              <option value="split">⚡ Chia tự động 60% Hũ Tết / 40% Sinh hoạt</option>
              {savingsJars.map((j) => (
                <option key={j.id} value={String(j.id)}>
                  {j.icon} Nạp thẳng vào: {j.name}
                </option>
              ))}
            </select>
            <button
              type="submit"
              disabled={submittingIncome}
              className="px-4 py-1.5 text-xs font-bold text-white bg-emerald-600 hover:bg-emerald-700 rounded-lg shadow-sm cursor-pointer shrink-0"
            >
              {submittingIncome ? 'Đang lưu...' : '+ Ghi Thu Nhập'}
            </button>
          </div>
        </form>

        {/* Form B: Xuất tiền chi tiêu hằng ngày */}
        <form
          onSubmit={handleSubmitExpense}
          className="p-4 rounded-xl border border-rose-200/80 dark:border-rose-900/60 bg-white dark:bg-slate-800/40 space-y-3"
        >
          <div className="flex items-center justify-between">
            <h5 className="text-xs font-bold text-rose-700 dark:text-rose-300 flex items-center gap-1.5">
              <Minus className="w-4 h-4" /> Ghi Khoản Đã Tiêu Hôm Nay (- Chi tiêu)
            </h5>
            {Number.isFinite(parsedExpense) && parsedExpense > 0 && (
              <span className="text-[11px] font-mono font-bold text-rose-600 dark:text-rose-400">
                -{parsedExpense.toLocaleString('vi-VN')}đ
              </span>
            )}
          </div>

          <div>
            <input
              type="text"
              inputMode="decimal"
              value={expenseAmount}
              onChange={(e) => setExpenseAmount(e.target.value)}
              placeholder="Số tiền đã tiêu (VD: 35k, 50k, 150k)"
              required
              className="w-full px-3 py-2 text-sm font-bold font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 focus:outline-none focus:ring-2 focus:ring-rose-500"
            />
            <div className="flex flex-wrap gap-1 mt-1.5">
              {EXPENSE_PRESETS.map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => setExpenseAmount(p)}
                  className="px-2 py-0.5 text-[10px] font-semibold rounded bg-rose-50 dark:bg-rose-950/50 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800 cursor-pointer"
                >
                  -{p}
                </button>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap gap-1">
            {EXPENSE_CATEGORIES.map((cat) => (
              <button
                key={cat.key}
                type="button"
                onClick={() => setExpenseCategory(cat.key)}
                className={`px-2 py-1 text-[10px] font-semibold rounded-md border cursor-pointer transition ${
                  expenseCategory === cat.key
                    ? 'bg-rose-600 text-white border-rose-600'
                    : 'bg-slate-50 dark:bg-slate-900 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                }`}
              >
                {cat.label}
              </button>
            ))}
          </div>

          <div className="flex gap-2">
            <input
              type="text"
              value={expenseDesc}
              onChange={(e) => setExpenseDesc(e.target.value)}
              placeholder="Hôm nay tiêu cái gì (VD: Cơm trưa, Đổ xăng, Cà phê...)"
              className="flex-1 px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
            />
            <button
              type="submit"
              disabled={submittingExpense}
              className="px-4 py-1.5 text-xs font-bold text-white bg-rose-600 hover:bg-rose-700 rounded-lg shadow-sm cursor-pointer shrink-0"
            >
              {submittingExpense ? 'Đang lưu...' : '- Ghi Chi Tiêu'}
            </button>
          </div>
        </form>
      </div>

      {/* Lịch sử Thu - Chi */}
      <div>
        <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
          <span className="text-xs font-bold text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
            <Clock className="w-3.5 h-3.5" /> Chi tiết giao dịch {loadingCashflow ? '(đang tải...)' : ''}
          </span>
          <div className="flex items-center gap-1 bg-slate-100 dark:bg-slate-800 p-0.5 rounded-lg text-[11px]">
            <button
              type="button"
              onClick={() => setTxViewMode('day')}
              className={`px-2.5 py-1 rounded-md font-semibold cursor-pointer transition ${
                txViewMode === 'day'
                  ? 'bg-white dark:bg-slate-700 text-slate-900 dark:text-white shadow-xs'
                  : 'text-slate-500'
              }`}
            >
              Trong ngày ({dayTxs.length})
            </button>
            <button
              type="button"
              onClick={() => setTxViewMode('recent')}
              className={`px-2.5 py-1 rounded-md font-semibold cursor-pointer transition ${
                txViewMode === 'recent'
                  ? 'bg-white dark:bg-slate-700 text-slate-900 dark:text-white shadow-xs'
                  : 'text-slate-500'
              }`}
            >
              Gần đây ({allTransactions.length})
            </button>
          </div>
        </div>

        {displayedTxs.length === 0 ? (
          <p className="text-xs text-slate-400 italic py-6 text-center border border-dashed border-slate-200 dark:border-slate-800 rounded-xl">
            Chưa có giao dịch nào trong {txViewMode === 'day' ? `ngày ${selectedDate}` : 'lịch sử gần đây'}.
          </p>
        ) : (
          <div className="space-y-1.5 max-h-80 overflow-y-auto pr-1">
            {displayedTxs.map((tx) => {
              const isPositive = tx.amount > 0
              const rawTime = tx.transaction_time || tx.created_at
              const timeStr = rawTime ? rawTime.slice(11, 16) : ''
              const dateStr = rawTime ? rawTime.slice(0, 10) : ''
              return (
                <div
                  key={tx.id}
                  className="px-3.5 py-2 rounded-lg border border-slate-100 dark:border-slate-800/80 bg-slate-50/70 dark:bg-slate-800/30 flex items-center justify-between text-xs gap-2"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <div
                      className={`p-1.5 rounded-md shrink-0 ${
                        isPositive
                          ? 'bg-emerald-100 text-emerald-600 dark:bg-emerald-950/60 dark:text-emerald-400'
                          : 'bg-rose-100 text-rose-600 dark:bg-rose-950/60 dark:text-rose-400'
                      }`}
                    >
                      {isPositive ? (
                        <ArrowDownRight className="w-3.5 h-3.5" />
                      ) : (
                        <ArrowUpRight className="w-3.5 h-3.5" />
                      )}
                    </div>
                    <div className="min-w-0">
                      <div className="font-semibold text-slate-800 dark:text-slate-200 truncate">
                        {tx.description || (isPositive ? 'Thu nhập' : 'Chi tiêu')}
                      </div>
                      <div className="text-[10px] text-slate-400 flex items-center gap-1.5">
                        <span>{tx.jar_name || 'Hũ'}</span>
                        {dateStr && (
                          <span>
                            • {dateStr} {timeStr}
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                  <span
                    className={`font-mono font-bold shrink-0 ${
                      isPositive
                        ? 'text-emerald-600 dark:text-emerald-400'
                        : 'text-rose-600 dark:text-rose-400'
                    }`}
                  >
                    {isPositive ? '+' : ''}
                    {tx.amount.toLocaleString('vi-VN')}đ
                  </span>
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
