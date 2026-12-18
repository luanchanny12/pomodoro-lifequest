import React, { useEffect, useMemo, useState } from 'react'
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Calendar,
  Check,
  ChevronLeft,
  ChevronRight,
  Edit3,
  Minus,
  PiggyBank,
  Plus,
  RefreshCw,
  Trash2,
  TrendingDown,
  TrendingUp,
  Wallet,
  X,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  focusService,
  type CashflowCategoryStat,
  type DailyCashflowResponse,
  type FinancialJar,
  type JarTransaction,
  type MonthlyFixedBill,
} from '@/services/focusService'
import { getLocalTodayYmd } from '@/utils/deadlineUtils'
import { parseVietnameseMoney } from '@/utils/moneyUtils'

export interface DailyCashflowTabProps {
  jars?: FinancialJar[]
  allTransactions?: JarTransaction[]
  onRefresh?: () => void
  standalone?: boolean
}

const EXPENSE_CATEGORIES = [
  { key: 'an_uong', label: '🍜 Ăn uống', color: '#F43F5E' },
  { key: 'xang_xe', label: '⛽ Xăng xe', color: '#F59E0B' },
  { key: 'mua_sam', label: '🛒 Mua sắm', color: '#8B5CF6' },
  { key: 'hoc_tap', label: '📚 Học tập', color: '#3B82F6' },
  { key: 'khac', label: '💡 Khác', color: '#64748B' },
]

const CATEGORY_COLORS: Record<string, string> = {
  an_uong: '#F43F5E',
  xang_xe: '#F59E0B',
  mua_sam: '#8B5CF6',
  hoc_tap: '#3B82F6',
  khac: '#64748B',
}

const EXPENSE_PRESETS = ['30k', '45k', '50k', '100k', '200k']
const INCOME_PRESETS = ['150k', '250k', '350k', '500k', '1tr']
const SAVE_PRESETS = ['100k', '200k', '500k', '1tr']

function shiftYmd(ymd: string, deltaDays: number): string {
  const [y, m, d] = ymd.split('-').map(Number)
  const dt = new Date(y, (m || 1) - 1, (d || 1) + deltaDays)
  const yy = dt.getFullYear()
  const mm = String(dt.getMonth() + 1).padStart(2, '0')
  const dd = String(dt.getDate()).padStart(2, '0')
  return `${yy}-${mm}-${dd}`
}

function formatDateLabelVn(ymd: string, todayYmd: string): string {
  if (!ymd) return 'Giao dịch'
  if (ymd === todayYmd) return `Hôm nay (${ymd.slice(8, 10)}/${ymd.slice(5, 7)})`
  if (ymd === shiftYmd(todayYmd, -1)) return `Hôm qua (${ymd.slice(8, 10)}/${ymd.slice(5, 7)})`
  const [y, m, d] = ymd.split('-')
  return `Ngày ${d}/${m}/${y}`
}

export const DailyCashflowTab: React.FC<DailyCashflowTabProps> = ({
  jars: externalJars,
  allTransactions: externalTxs,
  onRefresh,
  standalone = false,
}) => {
  const todayYmd = getLocalTodayYmd()
  const [selectedDate, setSelectedDate] = useState<string>(todayYmd)
  const [period, setPeriod] = useState<'day' | 'week' | 'month'>('day')
  const [localJars, setLocalJars] = useState<FinancialJar[]>([])
  const [cashflow, setCashflow] = useState<DailyCashflowResponse | null>(null)
  const [loadingCashflow, setLoadingCashflow] = useState<boolean>(false)

  // Quick Entry Unified Mode: 'expense' | 'income' | 'save'
  const [entryMode, setEntryMode] = useState<'expense' | 'income' | 'save'>('expense')
  const [amountInput, setAmountInput] = useState<string>('')
  const [descInput, setDescInput] = useState<string>('')
  const [expenseCategory, setExpenseCategory] = useState<string>('an_uong')
  const [incomeSourceType, setIncomeSourceType] = useState<'ship' | 'other'>('ship')
  const [incomeTarget, setIncomeTarget] = useState<string>('living')
  const [saveTargetRef, setSaveTargetRef] = useState<string>('')
  const [submittingEntry, setSubmittingEntry] = useState<boolean>(false)

  // Sync Actual Wallet Balance Inline Editor
  const [isSyncingWallet, setIsSyncingWallet] = useState<boolean>(false)
  const [walletSyncInput, setWalletSyncInput] = useState<string>('')
  const [walletSyncNote, setWalletSyncNote] = useState<string>('')
  const [submittingWalletSync, setSubmittingWalletSync] = useState<boolean>(false)

  // Inline Transaction Edit State + Quick Filter Pill
  const [editingTxId, setEditingTxId] = useState<number | null>(null)
  const [editTxAmount, setEditTxAmount] = useState<string>('')
  const [editTxDesc, setEditTxDesc] = useState<string>('')
  const [busyTxId, setBusyTxId] = useState<number | null>(null)
  const [txFilter, setTxFilter] = useState<'all' | 'expense' | 'income'>('all')

  const jars = externalJars && externalJars.length > 0 ? externalJars : localJars
  const livingJar = useMemo(
    () => jars.find((j) => j.jar_type === 'LIVING') || jars[0],
    [jars]
  )
  const savingsJars = useMemo(
    () => jars.filter((j) => j.jar_type !== 'LIVING'),
    [jars]
  )

  const saveDestinations = useMemo(() => {
    const opts: Array<{ value: string; label: string }> = []
    for (const j of savingsJars) {
      opts.push({ value: `jar:${j.id}`, label: `${j.icon || '🏺'} Hũ lớn: ${j.name}` })
      for (const sg of j.sub_goals || []) {
        if (!sg.is_completed) {
          opts.push({
            value: `sub:${sg.id}`,
            label: `   ↳ ${sg.icon || '🎯'} ${sg.title} (${sg.saved_amount.toLocaleString('vi-VN')}đ/${sg.target_amount.toLocaleString('vi-VN')}đ)`,
          })
        }
      }
    }
    return opts
  }, [savingsJars])

  useEffect(() => {
    if (!saveTargetRef && saveDestinations.length > 0) {
      setSaveTargetRef(saveDestinations[0].value)
    }
  }, [saveDestinations, saveTargetRef])

  const loadAll = async (dateStr: string = selectedDate, per: 'day' | 'week' | 'month' = period) => {
    setLoadingCashflow(true)
    try {
      const tasks: Array<Promise<any>> = []
      if (typeof focusService.getDailyCashflow === 'function') {
        tasks.push(focusService.getDailyCashflow(dateStr, per))
      } else {
        tasks.push(Promise.resolve(null))
      }
      if ((!externalJars || externalJars.length === 0) && typeof focusService.getFinancialJars === 'function') {
        tasks.push(focusService.getFinancialJars())
      }
      const [cfRes, jarsRes] = await Promise.allSettled(tasks)
      if (cfRes.status === 'fulfilled' && cfRes.value) {
        setCashflow(cfRes.value)
      }
      if (jarsRes && jarsRes.status === 'fulfilled' && Array.isArray(jarsRes.value)) {
        setLocalJars(jarsRes.value)
      }
    } catch {
      // Fall back gracefully
    } finally {
      setLoadingCashflow(false)
    }
  }

  useEffect(() => {
    loadAll(selectedDate, period)
  }, [selectedDate, period, externalTxs?.length, externalTxs?.[0]?.id, livingJar?.current_balance])

  useEffect(() => {
    if (!standalone || import.meta.env.MODE === 'test') return
    const syncLive = () => {
      if (document.visibilityState === 'visible') {
        loadAll(selectedDate, period)
      }
    }
    window.addEventListener('focus', syncLive)
    document.addEventListener('visibilitychange', syncLive)
    const timer = window.setInterval(syncLive, 45000)
    return () => {
      window.removeEventListener('focus', syncLive)
      document.removeEventListener('visibilitychange', syncLive)
      window.clearInterval(timer)
    }
  }, [standalone, selectedDate, period])

  const triggerFullRefresh = async () => {
    await loadAll(selectedDate, period)
    if (onRefresh) onRefresh()
  }

  const fallbackTxs = useMemo(
    () =>
      (externalTxs || []).filter(
        (t) => (t.transaction_time || t.created_at || '').slice(0, 10) === selectedDate
      ),
    [externalTxs, selectedDate]
  )

  const displayedTxs = cashflow?.transactions ?? fallbackTxs
  const livingBalance = cashflow?.living_jar_balance ?? livingJar?.current_balance ?? 0
  const todayIncome =
    cashflow?.today_income ??
    displayedTxs
      .filter((t) => t.amount > 0 && t.transaction_type !== 'TRANSFER' && t.transaction_type !== 'BALANCE_SYNC')
      .reduce((s, t) => s + t.amount, 0)
  const gigIncome =
    cashflow?.gig_income ??
    displayedTxs
      .filter((t) => t.amount > 0 && t.transaction_type === 'INCOME_GIG')
      .reduce((s, t) => s + t.amount, 0)
  const todayExpense =
    cashflow?.today_expense ??
    displayedTxs
      .filter((t) => t.amount < 0 && t.transaction_type === 'EXPENSE')
      .reduce((s, t) => s + Math.abs(t.amount), 0)
  const allocatedToSavings =
    cashflow?.allocated_to_savings ??
    displayedTxs
      .filter((t) => t.amount < 0 && (t.transaction_type === 'SUBGOAL_ALLOCATE' || t.transaction_type === 'TRANSFER'))
      .reduce((s, t) => s + Math.abs(t.amount), 0)
  const closingBalance = cashflow?.closing_balance ?? livingBalance
  const openingBalance =
    cashflow?.opening_balance ??
    closingBalance - todayIncome + todayExpense + allocatedToSavings - (cashflow?.balance_adjustment ?? 0)
  const categoryBreakdown: CashflowCategoryStat[] = cashflow?.category_breakdown ?? []

  const parsedEntryAmount = parseVietnameseMoney(amountInput)
  const parsedWalletSync = parseVietnameseMoney(walletSyncInput)

  const fixedBills: MonthlyFixedBill[] = cashflow?.fixed_bills ?? []
  const freeSpendable = cashflow?.free_spendable_balance ?? Math.max(0, livingBalance)
  const fixedReservedTotal = cashflow?.fixed_bills_reserved_total ?? 0
  const tetJar = useMemo(
    () => jars.find((j) => j.jar_type === 'TET') || savingsJars[0],
    [jars, savingsJars]
  )
  const tetJarName = cashflow?.tet_jar_name ?? tetJar?.name ?? 'Hũ Tiêu Tết'
  const tetJarEarnedTotal =
    cashflow?.tet_jar_earned_total ??
    (tetJar ? (tetJar.effective_achieved_amount ?? Math.max(0, tetJar.current_balance || 0)) : 0)
  const tetJarTargetAmount = cashflow?.tet_jar_target_amount ?? tetJar?.target_amount ?? 0
  const monthExpenseTotal =
    cashflow?.month_expense_total ??
    (externalTxs || [])
      .filter(
        (t) =>
          t.amount < 0 &&
          t.transaction_type === 'EXPENSE' &&
          (t.transaction_time || t.created_at || '').slice(0, 7) === selectedDate.slice(0, 7)
      )
      .reduce((s, t) => s + Math.abs(t.amount), 0)
  const allTimeExpenseTotal =
    cashflow?.all_time_expense_total ??
    (externalTxs || [])
      .filter((t) => t.amount < 0 && t.transaction_type === 'EXPENSE')
      .reduce((s, t) => s + Math.abs(t.amount), 0)
  const netRemainingVsTet =
    cashflow?.net_remaining_vs_tet ?? Math.round(tetJarEarnedTotal - allTimeExpenseTotal)
  const expenseShortfall =
    entryMode === 'expense' && Number.isFinite(parsedEntryAmount) && parsedEntryAmount > Math.max(0, livingBalance)
      ? Math.round(parsedEntryAmount - Math.max(0, livingBalance))
      : 0

  const [busyBillId, setBusyBillId] = useState<number | null>(null)
  const [showAddBill, setShowAddBill] = useState<boolean>(false)
  const [newBillTitle, setNewBillTitle] = useState<string>('')
  const [newBillAmount, setNewBillAmount] = useState<string>('')
  const [newBillDay, setNewBillDay] = useState<string>('1')

  const handleReserveBill = async (bill: MonthlyFixedBill) => {
    setBusyBillId(bill.id)
    try {
      await focusService.reserveFixedBill(bill.id)
      toast.success(`🔒 Đã cất giữ ${bill.remaining_to_reserve.toLocaleString('vi-VN')}đ cho ${bill.title} kỳ ${bill.target_cycle_ym}`)
      await triggerFullRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Không thể cất giữ tiền!')
    } finally {
      setBusyBillId(null)
    }
  }

  const handlePayBill = async (bill: MonthlyFixedBill) => {
    setBusyBillId(bill.id)
    try {
      const res = await focusService.payFixedBill(bill.id, false)
      toast.success(res.message)
      await triggerFullRefresh()
    } catch (err: any) {
      const detail: string = err?.response?.data?.detail || ''
      if (detail.startsWith('SHORTFALL:')) {
        const msg = detail.split('|')[1] || 'Ví trên sổ đang thiếu tiền!'
        if (window.confirm(`${msg}\n\nBấm OK nếu thực tế bạn CÓ tiền (quên nhập thu) để hệ thống tự bù & đóng phí.`)) {
          try {
            const res2 = await focusService.payFixedBill(bill.id, true)
            toast.success(res2.message)
            await triggerFullRefresh()
          } catch (e2: any) {
            toast.error(e2?.response?.data?.detail || 'Không thể đóng phí!')
          }
        }
      } else {
        toast.error(detail || err?.message || 'Không thể đóng phí!')
      }
    } finally {
      setBusyBillId(null)
    }
  }

  const handleAddBill = async (e: React.FormEvent) => {
    e.preventDefault()
    const amt = parseVietnameseMoney(newBillAmount)
    if (!newBillTitle.trim() || !Number.isFinite(amt) || amt <= 0) {
      toast.error('Nhập tên khoản và số tiền/tháng hợp lệ (VD: 135k)!')
      return
    }
    try {
      await focusService.createFixedBill({
        title: newBillTitle.trim(),
        monthly_amount: amt,
        due_day: Math.max(1, Math.min(31, Number(newBillDay) || 1)),
      })
      toast.success('Đã thêm khoản phí cố định hằng tháng!')
      setNewBillTitle('')
      setNewBillAmount('')
      setShowAddBill(false)
      await triggerFullRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Không thể thêm khoản cố định!')
    }
  }

  const handleDeleteBill = async (bill: MonthlyFixedBill) => {
    setBusyBillId(bill.id)
    try {
      const res = await focusService.deleteFixedBill(bill.id)
      toast.success(res.message)
      await triggerFullRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Không thể xóa!')
    } finally {
      setBusyBillId(null)
    }
  }

  const handleQuickSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!Number.isFinite(parsedEntryAmount) || parsedEntryAmount <= 0) {
      toast.error('Nhập số tiền hợp lệ nhé (VD: 45k, 150k, 1tr2)!')
      return
    }
    setSubmittingEntry(true)
    try {
      if (entryMode === 'expense') {
        const catObj = EXPENSE_CATEGORIES.find((c) => c.key === expenseCategory)
        const desc = descInput.trim() || catObj?.label.replace(/^[^\s]+\s/, '') || 'Chi tiêu hằng ngày'
        const res = await focusService.logExpense({
          amount: parsedEntryAmount,
          jar_id: livingJar?.id,
          category: expenseCategory,
          description: desc,
          allow_negative: true,
          cumulative_only: true,
        })
        toast.success(
          res.advice || `🧾 Đã cộng +${parsedEntryAmount.toLocaleString('vi-VN')}đ (${desc}) vào Sổ Chi Tiêu!`
        )
      } else if (entryMode === 'income') {
        const defaultDesc =
          incomeSourceType === 'ship' ? 'Tiền chạy ship hôm nay' : 'Thu nhập trong ngày'
        const desc = descInput.trim() || defaultDesc
        if (incomeTarget === 'split') {
          const res = await focusService.depositGigEarnings({
            amount: parsedEntryAmount,
            tet_percent: 60,
            living_percent: 40,
            description: desc,
          })
          toast.success(res.message)
        } else if (incomeSourceType === 'ship' && incomeTarget === 'living' && selectedDate === todayYmd && typeof focusService.createGigShift === 'function' && typeof focusService.completeGigShift === 'function') {
          // Ghi thu nhập chạy ship đồng thời cập nhật Ví Hiện Có
          const customTime = selectedDate !== todayYmd ? `${selectedDate}T12:00:00` : undefined
          const res = await focusService.logDailyIncome({
            amount: parsedEntryAmount,
            jar_id: livingJar?.id,
            category: 'chay_ship',
            description: `🛵 ${desc}`,
            transaction_time: customTime,
          })
          toast.success(res.advice || `Đã cộng +${parsedEntryAmount.toLocaleString('vi-VN')}đ tiền chạy ship vào Ví!`)
        } else {
          const destJarId =
            incomeTarget === 'living' ? livingJar?.id : Number(incomeTarget) || livingJar?.id
          const customTime = selectedDate !== todayYmd ? `${selectedDate}T12:00:00` : undefined
          const res = await focusService.logDailyIncome({
            amount: parsedEntryAmount,
            jar_id: destJarId,
            category: incomeSourceType === 'ship' ? 'chay_ship' : 'thu_nhap',
            description: desc,
            transaction_time: customTime,
          })
          toast.success(res.advice || `Đã cộng +${parsedEntryAmount.toLocaleString('vi-VN')}đ!`)
        }
      } else {
        // entryMode === 'save': Trích từ Ví Hiện Có cất vào Hũ tiết kiệm hoặc Mục tiêu con
        if (!livingJar) {
          toast.error('Chưa tìm thấy Ví Hiện Có!')
          return
        }
        if (saveTargetRef.startsWith('sub:')) {
          const subId = Number(saveTargetRef.slice(4))
          // Trích từ Ví Sinh Hoạt sang Hũ cha rồi phân bổ vào mục tiêu con (hoặc chuyển trực tiếp)
          const parentJar = savingsJars.find((j) => (j.sub_goals || []).some((sg) => sg.id === subId))
          if (parentJar) {
            await focusService.transferBetweenJars({
              from_jar_id: livingJar.id,
              to_jar_id: parentJar.id,
              amount: parsedEntryAmount,
              note: descInput.trim() || 'Trích từ Ví sang mục tiêu con',
            })
            await focusService.allocateToSubGoal(subId, parsedEntryAmount, descInput.trim() || undefined)
            toast.success(`Đã trích ${parsedEntryAmount.toLocaleString('vi-VN')}đ từ Ví cất vào mục tiêu con! 🎯`)
          }
        } else {
          const toJarId = saveTargetRef.startsWith('jar:')
            ? Number(saveTargetRef.slice(4))
            : savingsJars[0]?.id
          if (!toJarId) {
            toast.error('Chưa có Hũ tiết kiệm đích để cất tiền!')
            return
          }
          const res = await focusService.transferBetweenJars({
            from_jar_id: livingJar.id,
            to_jar_id: toJarId,
            amount: parsedEntryAmount,
            note: descInput.trim() || 'Cất tiền tiết kiệm từ Ví',
          })
          toast.success(res.message)
        }
      }
      setAmountInput('')
      setDescInput('')
      await triggerFullRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Không thể lưu giao dịch!')
    } finally {
      setSubmittingEntry(false)
    }
  }

  const handleWalletSyncSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!Number.isFinite(parsedWalletSync)) {
      toast.error('Nhập số tiền thực tế đang có trong ví/tài khoản (VD: 770k, 1tr2)!')
      return
    }
    setSubmittingWalletSync(true)
    try {
      const res = await focusService.syncWalletBalance(parsedWalletSync, walletSyncNote.trim() || undefined)
      toast.success(res.message)
      setIsSyncingWallet(false)
      setWalletSyncInput('')
      setWalletSyncNote('')
      await triggerFullRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Không thể cập nhật số dư ví!')
    } finally {
      setSubmittingWalletSync(false)
    }
  }

  const handleStartEditTx = (tx: JarTransaction) => {
    setEditingTxId(tx.id)
    setEditTxAmount(String(Math.abs(tx.amount)))
    setEditTxDesc(tx.description || '')
  }

  const handleSaveEditTx = async (txId: number) => {
    const newAmt = parseVietnameseMoney(editTxAmount)
    if (!Number.isFinite(newAmt) || newAmt <= 0) {
      toast.error('Số tiền sửa phải lớn hơn 0đ!')
      return
    }
    setBusyTxId(txId)
    try {
      await focusService.updateJarTransaction(txId, {
        amount: newAmt,
        description: editTxDesc.trim() || undefined,
      })
      toast.success('Đã cập nhật giao dịch & tính lại số dư Ví!')
      setEditingTxId(null)
      await triggerFullRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Không thể sửa giao dịch!')
    } finally {
      setBusyTxId(null)
    }
  }

  const handleDeleteTx = async (tx: JarTransaction) => {
    setBusyTxId(tx.id)
    try {
      const res = await focusService.deleteJarTransaction(tx.id)
      toast.success(res.message)
      await triggerFullRefresh()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Không thể xóa giao dịch!')
    } finally {
      setBusyTxId(null)
    }
  }

  const filteredTxs = useMemo(() => {
    if (txFilter === 'expense') {
      return displayedTxs.filter((tx) => tx.amount < 0 && tx.transaction_type === 'EXPENSE')
    }
    if (txFilter === 'income') {
      return displayedTxs.filter(
        (tx) => tx.amount > 0 && tx.transaction_type !== 'TRANSFER' && tx.transaction_type !== 'BALANCE_SYNC'
      )
    }
    return displayedTxs
  }, [displayedTxs, txFilter])

  const filteredTotalAmount = useMemo(() => {
    if (txFilter === 'expense') {
      return filteredTxs.reduce((s, tx) => s + Math.abs(tx.amount), 0)
    }
    if (txFilter === 'income') {
      return filteredTxs.reduce((s, tx) => s + tx.amount, 0)
    }
    return 0
  }, [filteredTxs, txFilter])

  // Group filtered transactions by YYYY-MM-DD for bank-statement clarity
  const groupedTxs = useMemo(() => {
    const groups: Array<{ date: string; items: JarTransaction[] }> = []
    for (const tx of filteredTxs) {
      const d = (tx.transaction_time || tx.created_at || selectedDate).slice(0, 10)
      const last = groups[groups.length - 1]
      if (last && last.date === d) {
        last.items.push(tx)
      } else {
        groups.push({ date: d, items: [tx] })
      }
    }
    return groups
  }, [filteredTxs, selectedDate])

  const periodLabel =
    period === 'day'
      ? selectedDate === todayYmd
        ? 'Hôm nay'
        : `Ngày ${selectedDate.slice(8, 10)}/${selectedDate.slice(5, 7)}`
      : period === 'week'
      ? '7 ngày qua'
      : `Tháng ${selectedDate.slice(5, 7)}/${selectedDate.slice(0, 4)}`

  const getTxBadge = (tx: JarTransaction) => {
    if (tx.transaction_type === 'BALANCE_SYNC') {
      return {
        label: '⚖️ Khớp số dư ví',
        cls: 'bg-indigo-100 text-indigo-700 dark:bg-indigo-950/70 dark:text-indigo-300',
      }
    }
    if (tx.transaction_type === 'SUBGOAL_ALLOCATE' || tx.transaction_type === 'TRANSFER') {
      return {
        label: '🎯 Cất tiết kiệm',
        cls: 'bg-amber-100 text-amber-800 dark:bg-amber-950/70 dark:text-amber-300',
      }
    }
    if (tx.transaction_type === 'INCOME_GIG' || tx.category === 'chay_ship') {
      return {
        label: '🛵 Chạy ship',
        cls: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-300',
      }
    }
    if (tx.amount > 0) {
      return {
        label: '🟢 Thu nhập',
        cls: 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950/70 dark:text-emerald-300',
      }
    }
    const catFound = EXPENSE_CATEGORIES.find((c) => c.key === tx.category)
    return {
      label: catFound ? catFound.label : '🔴 Chi tiêu',
      cls: 'bg-rose-100 text-rose-700 dark:bg-rose-950/70 dark:text-rose-300',
    }
  }

  const content = (
    <div className="space-y-4 text-slate-900 dark:text-slate-100">
      {/* ── KHỐI 0: ĐỐI CHIẾU 2 ĐỒNG HỒ CỘNG DỒN (KHÔNG BAO GIỜ ÂM) GẮN CẠNH HŨ TẾT ── */}
      <div className="rounded-2xl border border-amber-200/80 dark:border-amber-800/60 bg-gradient-to-br from-amber-50/80 via-white to-rose-50/50 dark:from-slate-900 dark:via-slate-900 dark:to-amber-950/20 p-4 shadow-sm space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-extrabold uppercase tracking-wider text-amber-800 dark:text-amber-300 flex items-center gap-1.5">
            📊 Đối Chiếu Kiếm Được vs Đã Chi Tiêu (Cộng Dồn — Không Âm)
          </span>
          <span className="text-[11px] font-medium text-slate-500 dark:text-slate-400">
            Mỗi khoản chi được cộng tăng lên kèm chi tiết, không làm âm ví
          </span>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          {/* Đồng hồ 1: Đã kiếm được (Hũ Tết) */}
          <div className="p-3 rounded-xl bg-emerald-50/90 dark:bg-emerald-950/35 border border-emerald-200/80 dark:border-emerald-800/60">
            <div className="text-[11px] font-bold text-emerald-700 dark:text-emerald-300 flex items-center justify-between">
              <span>💰 Đã kiếm ({tetJarName})</span>
              <TrendingUp className="w-3.5 h-3.5" />
            </div>
            <div className="text-lg sm:text-xl font-black font-mono text-emerald-700 dark:text-emerald-300 mt-1">
              {tetJarEarnedTotal.toLocaleString('vi-VN')}đ
            </div>
            {tetJarTargetAmount > 0 && (
              <div className="text-[10px] text-emerald-700/80 dark:text-emerald-400/80 mt-0.5">
                Mục tiêu: {tetJarTargetAmount.toLocaleString('vi-VN')}đ
              </div>
            )}
          </div>

          {/* Đồng hồ 2: Tổng đã chi tiêu (Tháng này + Toàn bộ) */}
          <div className="p-3 rounded-xl bg-rose-50/90 dark:bg-rose-950/35 border border-rose-200/80 dark:border-rose-800/60">
            <div className="text-[11px] font-bold text-rose-700 dark:text-rose-300 flex items-center justify-between">
              <span>🧾 Tổng đã chi (Tháng {selectedDate.slice(5, 7)})</span>
              <TrendingDown className="w-3.5 h-3.5" />
            </div>
            <div className="text-lg sm:text-xl font-black font-mono text-rose-600 dark:text-rose-400 mt-1">
              {monthExpenseTotal.toLocaleString('vi-VN')}đ
            </div>
            <div className="text-[10px] text-rose-700/80 dark:text-rose-300/80 mt-0.5 font-semibold">
              Toàn bộ đã tiêu: <span className="font-mono">{allTimeExpenseTotal.toLocaleString('vi-VN')}đ</span>
            </div>
          </div>

          {/* Đối chiếu: Còn lại (Kiếm - Chi) */}
          <div className="p-3 rounded-xl bg-indigo-50/90 dark:bg-indigo-950/35 border border-indigo-200/80 dark:border-indigo-800/60">
            <div className="text-[11px] font-bold text-indigo-700 dark:text-indigo-300 flex items-center justify-between">
              <span>⚖️ Còn lại (Kiếm − Chi)</span>
              <PiggyBank className="w-3.5 h-3.5" />
            </div>
            <div
              className={`text-lg sm:text-xl font-black font-mono mt-1 ${
                netRemainingVsTet >= 0
                  ? 'text-indigo-700 dark:text-indigo-300'
                  : 'text-amber-600 dark:text-amber-400'
              }`}
            >
              {netRemainingVsTet.toLocaleString('vi-VN')}đ
            </div>
            <div className="text-[10px] text-indigo-700/80 dark:text-indigo-300/80 mt-0.5">
              = {tetJarName} − Tổng đã chi toàn bộ
            </div>
          </div>
        </div>
      </div>

      {/* ── KHỐI 1: THẺ VÍ HIỆN CÓ & PHƯƠNG TRÌNH DÒNG TIỀN MINH BẠCH ── */}
      <div className="rounded-2xl border border-emerald-200/80 dark:border-emerald-800/60 bg-gradient-to-br from-emerald-50/80 via-white to-sky-50/50 dark:from-slate-900 dark:via-slate-900 dark:to-emerald-950/30 p-4 shadow-sm space-y-3.5">
        {/* Top Row: Số tiền hiện có + Nút Khớp tiền thực tế + Chọn kỳ */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-xs font-extrabold uppercase tracking-wider text-emerald-700 dark:text-emerald-300 flex items-center gap-1.5">
                <Wallet className="w-4 h-4 text-emerald-500" />
                💰 Số Tiền Hiện Có Trong Ví
              </span>
              <button
                type="button"
                onClick={() => {
                  setWalletSyncInput(String(livingBalance))
                  setIsSyncingWallet((prev) => !prev)
                }}
                className="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-bold rounded-lg bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 border border-slate-200 dark:border-slate-700 hover:border-emerald-400 transition cursor-pointer"
              >
                <Edit3 className="w-3 h-3 text-emerald-500" />
                <span>{isSyncingWallet ? 'Đóng' : 'Sửa khớp ví'}</span>
              </button>
              <button
                type="button"
                onClick={() => triggerFullRefresh()}
                className="p-1 text-slate-400 hover:text-emerald-500 rounded-lg transition cursor-pointer"
                title="Làm mới sổ ví"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${loadingCashflow ? 'animate-spin' : ''}`} />
              </button>
            </div>

            <div
              className={`text-2xl sm:text-3xl font-black font-mono mt-1 ${
                livingBalance >= 0
                  ? 'text-emerald-700 dark:text-emerald-300'
                  : 'text-rose-600 dark:text-rose-400'
              }`}
            >
              {livingBalance.toLocaleString('vi-VN')}đ
            </div>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Tiền mặt + Tài khoản để tiêu hằng ngày • Tự cộng/trừ khi bạn ghi trên Web hoặc nhắn Bot Telegram
            </p>
          </div>

          {/* Bộ chọn Kỳ xem (Hôm nay | 7 ngày | Tháng này) + Điều hướng ngày */}
          <div className="flex flex-col items-start sm:items-end gap-2">
            <div className="inline-flex rounded-xl bg-slate-100 dark:bg-slate-800 p-0.5 border border-slate-200 dark:border-slate-700">
              {(
                [
                  { id: 'day', label: 'Theo ngày' },
                  { id: 'week', label: '7 ngày' },
                  { id: 'month', label: 'Tháng này' },
                ] as const
              ).map((p) => (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => setPeriod(p.id)}
                  className={`px-2.5 py-1 text-xs font-bold rounded-lg transition cursor-pointer ${
                    period === p.id
                      ? 'bg-emerald-600 text-white shadow-xs'
                      : 'text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white'
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>

            <div className="flex items-center gap-1">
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
                className="px-2 py-1 text-xs font-mono font-bold rounded-lg bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700"
              />
              {selectedDate !== todayYmd && (
                <button
                  type="button"
                  onClick={() => setSelectedDate(todayYmd)}
                  className="px-2 py-1 text-[11px] font-bold rounded-lg bg-blue-600 text-white cursor-pointer"
                >
                  Hôm nay
                </button>
              )}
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
        </div>

        {/* Form nhỏ mở ra khi bấm "Sửa khớp ví" */}
        {isSyncingWallet && (
          <form
            onSubmit={handleWalletSyncSubmit}
            className="p-3 rounded-xl bg-white dark:bg-slate-800/90 border border-emerald-300 dark:border-emerald-700 flex flex-col sm:flex-row items-stretch sm:items-center gap-2 animate-in fade-in"
          >
            <input
              type="text"
              inputMode="decimal"
              value={walletSyncInput}
              onChange={(e) => setWalletSyncInput(e.target.value)}
              placeholder="Số tiền thực tế hiện có (VD: 770k, 1tr2)"
              required
              className="flex-1 px-3 py-2 text-xs font-bold font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
            />
            <input
              type="text"
              value={walletSyncNote}
              onChange={(e) => setWalletSyncNote(e.target.value)}
              placeholder="Ghi chú (VD: 660k TK + 110k tiền mặt)"
              className="flex-1 px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-slate-50 dark:bg-slate-900"
            />
            <button
              type="submit"
              disabled={submittingWalletSync}
              className="px-4 py-2 text-xs font-bold text-white bg-emerald-600 hover:bg-emerald-700 rounded-lg cursor-pointer shrink-0"
            >
              {submittingWalletSync ? 'Đang khớp...' : '✅ Chốt Số Dư'}
            </button>
          </form>
        )}

        {/* DẢI PHƯƠNG TRÌNH DÒNG TIỀN TRỰC QUAN: Đầu kỳ -> +Kiếm được -> -Đã tiêu -> (-Cất Hũ) = Cuối kỳ */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1">
          <div className="p-2.5 rounded-xl bg-white/90 dark:bg-slate-800/80 border border-slate-200/80 dark:border-slate-700/70">
            <div className="text-[10px] font-bold text-slate-500 dark:text-slate-400">
              1. Ví đầu kỳ ({periodLabel})
            </div>
            <div className="text-sm sm:text-base font-extrabold font-mono text-slate-800 dark:text-slate-100 mt-0.5">
              {openingBalance.toLocaleString('vi-VN')}đ
            </div>
          </div>

          <div className="p-2.5 rounded-xl bg-emerald-50/80 dark:bg-emerald-950/35 border border-emerald-200/80 dark:border-emerald-800/60">
            <div className="text-[10px] font-bold text-emerald-700 dark:text-emerald-300 flex items-center justify-between">
              <span>2. + Kiếm được</span>
              <TrendingUp className="w-3 h-3" />
            </div>
            <div className="text-sm sm:text-base font-extrabold font-mono text-emerald-600 dark:text-emerald-400 mt-0.5">
              +{todayIncome.toLocaleString('vi-VN')}đ
            </div>
            {gigIncome > 0 && (
              <div className="text-[10px] text-emerald-700/80 dark:text-emerald-300/80">
                🛵 Ship: +{gigIncome.toLocaleString('vi-VN')}đ
              </div>
            )}
          </div>

          <div className="p-2.5 rounded-xl bg-rose-50/80 dark:bg-rose-950/35 border border-rose-200/80 dark:border-rose-800/60">
            <div className="text-[10px] font-bold text-rose-700 dark:text-rose-300 flex items-center justify-between">
              <span>3. - Thực tiêu</span>
              <TrendingDown className="w-3 h-3" />
            </div>
            <div className="text-sm sm:text-base font-extrabold font-mono text-rose-600 dark:text-rose-400 mt-0.5">
              -{todayExpense.toLocaleString('vi-VN')}đ
            </div>
            {allocatedToSavings > 0 && (
              <div className="text-[10px] text-amber-700 dark:text-amber-300 font-semibold">
                🎯 Cất Hũ: {allocatedToSavings.toLocaleString('vi-VN')}đ
              </div>
            )}
          </div>

          <div className="p-2.5 rounded-xl bg-sky-50/90 dark:bg-sky-950/35 border border-sky-200/90 dark:border-sky-800/60">
            <div className="text-[10px] font-bold text-sky-700 dark:text-sky-300 flex items-center justify-between">
              <span>4. = Ví còn lại</span>
              <ArrowRight className="w-3 h-3" />
            </div>
            <div
              className={`text-sm sm:text-base font-extrabold font-mono mt-0.5 ${
                closingBalance >= 0
                  ? 'text-sky-700 dark:text-sky-300'
                  : 'text-rose-600 dark:text-rose-400'
              }`}
            >
              {closingBalance.toLocaleString('vi-VN')}đ
            </div>
          </div>
        </div>
      </div>

      {/* ── KHỐI 1B: NGĂN GIỮ TIỀN PHÍ CỐ ĐỊNH HẰNG THÁNG (AI, 4G...) ── */}
      <div className="rounded-2xl border border-indigo-200/80 dark:border-indigo-800/60 bg-indigo-50/60 dark:bg-indigo-950/25 p-3.5 space-y-2.5">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <span className="text-xs font-extrabold text-indigo-700 dark:text-indigo-300">
            📌 Phí Cố Định Hằng Tháng (giữ tiền không lo tiêu lẹm)
          </span>
          <span className="text-[11px] font-bold text-slate-600 dark:text-slate-300">
            🔒 Đang giữ: {fixedReservedTotal.toLocaleString('vi-VN')}đ • ✅ Tiêu tự do: {freeSpendable.toLocaleString('vi-VN')}đ
          </span>
        </div>
        {fixedBills.length === 0 && (
          <p className="text-[11px] text-slate-500">Chưa có khoản cố định nào. Bấm “+ Thêm khoản” hoặc nhắn Bot Telegram.</p>
        )}
        {fixedBills.map((b) => (
          <div
            key={b.id}
            className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-2.5 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700"
          >
            <div className="text-xs">
              <div className="font-extrabold">
                {b.icon} {b.title} — {b.monthly_amount.toLocaleString('vi-VN')}đ/tháng
              </div>
              <div className="text-[11px] text-slate-500 dark:text-slate-400">
                {b.is_paid_this_month ? '✅ Đã đóng kỳ này' : '⏳ Chưa đóng kỳ này'} • Hạn kế tiếp{' '}
                {b.next_due_date.slice(8, 10)}/{b.next_due_date.slice(5, 7)}/{b.next_due_date.slice(0, 4)} (còn {b.days_until_due} ngày) • 🔒 Giữ {b.reserved_amount.toLocaleString('vi-VN')}đ/{b.monthly_amount.toLocaleString('vi-VN')}đ
              </div>
            </div>
            <div className="flex items-center gap-1.5 shrink-0">
              {b.remaining_to_reserve > 0 && (
                <button
                  type="button"
                  disabled={busyBillId === b.id}
                  onClick={() => handleReserveBill(b)}
                  className="px-2.5 py-1.5 text-[11px] font-bold rounded-lg bg-indigo-600 text-white cursor-pointer disabled:opacity-50"
                >
                  🔒 Cất giữ {b.remaining_to_reserve.toLocaleString('vi-VN')}đ
                </button>
              )}
              <button
                type="button"
                disabled={busyBillId === b.id}
                onClick={() => handlePayBill(b)}
                className="px-2.5 py-1.5 text-[11px] font-bold rounded-lg bg-emerald-600 text-white cursor-pointer disabled:opacity-50"
              >
                ✅ Đóng kỳ {b.target_cycle_ym}
              </button>
              <button
                type="button"
                disabled={busyBillId === b.id}
                onClick={() => handleDeleteBill(b)}
                className="p-1.5 text-slate-400 hover:text-rose-500 cursor-pointer"
                title="Xóa khoản cố định"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        ))}
        {showAddBill ? (
          <form onSubmit={handleAddBill} className="flex flex-col sm:flex-row gap-2">
            <input value={newBillTitle} onChange={(e) => setNewBillTitle(e.target.value)} placeholder="Tên (VD: Gói AI)" className="flex-1 px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900" />
            <input value={newBillAmount} onChange={(e) => setNewBillAmount(e.target.value)} placeholder="135k" className="w-24 px-3 py-2 text-xs font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900" />
            <input value={newBillDay} onChange={(e) => setNewBillDay(e.target.value)} placeholder="Ngày" className="w-16 px-3 py-2 text-xs font-mono rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900" />
            <button type="submit" className="px-3 py-2 text-xs font-bold rounded-lg bg-indigo-600 text-white cursor-pointer">Lưu</button>
          </form>
        ) : (
          <button type="button" onClick={() => setShowAddBill(true)} className="text-[11px] font-bold text-indigo-600 dark:text-indigo-300 cursor-pointer">
            + Thêm khoản cố định
          </button>
        )}
      </div>

      {/* Cảnh báo khi khoản chi đang nhập sẽ làm Ví bị âm / lệch */}
      {expenseShortfall > 0 && (
        <div className="rounded-2xl border border-amber-300 bg-amber-50 dark:bg-amber-950/30 dark:border-amber-700 p-3 text-xs text-amber-900 dark:text-amber-200">
          🤔 Khoản chi này đang <b>âm -{expenseShortfall.toLocaleString('vi-VN')}đ</b> so với Ví hiện tại. Bạn có <b>quên nhập khoản tiền vừa nhận được</b> (chạy ship, tiền mặt...) hoặc <b>gõ nhầm số</b> không? Hãy chuyển sang “Ship / Thu” nhập khoản thu trước, hoặc sửa lại số tiền chi.
        </div>
      )}

      {/* ── KHỐI 2: KHUNG GHI NHANH 1 CHẠM GỘP CHUNG (GỌN CHO ĐIỆN THOẠI) ── */}
      <form
        onSubmit={handleQuickSubmit}
        className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/90 p-3.5 sm:p-4 shadow-xs space-y-3"
      >
        {/* 3 Nút Chuyển Chế Độ To Dễ Bấm Bằng Ngón Cái */}
        <div className="grid grid-cols-3 gap-1.5 p-1 rounded-xl bg-slate-100 dark:bg-slate-800">
          <button
            type="button"
            onClick={() => setEntryMode('expense')}
            className={`py-2 px-2 rounded-lg text-xs font-extrabold flex items-center justify-center gap-1 transition cursor-pointer ${
              entryMode === 'expense'
                ? 'bg-rose-600 text-white shadow-sm'
                : 'text-slate-600 dark:text-slate-300 hover:bg-white/60 dark:hover:bg-slate-700'
            }`}
          >
            <Minus className="w-3.5 h-3.5" />
            <span>Tiêu tiền</span>
          </button>
          <button
            type="button"
            onClick={() => setEntryMode('income')}
            className={`py-2 px-2 rounded-lg text-xs font-extrabold flex items-center justify-center gap-1 transition cursor-pointer ${
              entryMode === 'income'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-slate-600 dark:text-slate-300 hover:bg-white/60 dark:hover:bg-slate-700'
            }`}
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Ship / Thu</span>
          </button>
          <button
            type="button"
            onClick={() => setEntryMode('save')}
            className={`py-2 px-2 rounded-lg text-xs font-extrabold flex items-center justify-center gap-1 transition cursor-pointer ${
              entryMode === 'save'
                ? 'bg-amber-500 text-slate-950 shadow-sm'
                : 'text-slate-600 dark:text-slate-300 hover:bg-white/60 dark:hover:bg-slate-700'
            }`}
          >
            <PiggyBank className="w-3.5 h-3.5" />
            <span>Cất vào Hũ</span>
          </button>
        </div>

        {/* Hàng chọn nhanh chip số tiền */}
        <div className="flex flex-wrap items-center gap-1.5">
          {(entryMode === 'expense'
            ? EXPENSE_PRESETS
            : entryMode === 'income'
            ? INCOME_PRESETS
            : SAVE_PRESETS
          ).map((preset) => (
            <button
              key={preset}
              type="button"
              onClick={() => setAmountInput(preset)}
              className={`px-2.5 py-1 text-xs font-bold rounded-lg border transition cursor-pointer ${
                amountInput === preset
                  ? entryMode === 'expense'
                    ? 'bg-rose-600 text-white border-rose-600'
                    : entryMode === 'income'
                    ? 'bg-emerald-600 text-white border-emerald-600'
                    : 'bg-amber-500 text-slate-950 border-amber-500'
                  : 'bg-slate-50 dark:bg-slate-800 border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-200'
              }`}
            >
              {entryMode === 'expense' ? `-${preset}` : entryMode === 'income' ? `+${preset}` : preset}
            </button>
          ))}
          {Number.isFinite(parsedEntryAmount) && parsedEntryAmount > 0 && (
            <span className="ml-auto text-xs font-mono font-extrabold text-slate-700 dark:text-slate-200">
              {entryMode === 'expense' ? '-' : '+'}
              {parsedEntryAmount.toLocaleString('vi-VN')}đ
            </span>
          )}
        </div>

        {/* Tùy chọn ngữ cảnh theo từng chế độ */}
        {entryMode === 'expense' && (
          <div className="flex flex-wrap gap-1.5">
            {EXPENSE_CATEGORIES.map((cat) => (
              <button
                key={cat.key}
                type="button"
                onClick={() => setExpenseCategory(cat.key)}
                className={`px-2.5 py-1 text-xs font-semibold rounded-lg border transition cursor-pointer ${
                  expenseCategory === cat.key
                    ? 'bg-rose-600 text-white border-rose-600'
                    : 'bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700'
                }`}
              >
                {cat.label}
              </button>
            ))}
          </div>
        )}

        {entryMode === 'income' && (
          <div className="flex flex-col sm:flex-row gap-2">
            <div className="inline-flex rounded-lg bg-slate-100 dark:bg-slate-800 p-0.5 border border-slate-200 dark:border-slate-700 shrink-0">
              <button
                type="button"
                onClick={() => setIncomeSourceType('ship')}
                className={`px-2.5 py-1 text-xs font-bold rounded-md cursor-pointer ${
                  incomeSourceType === 'ship'
                    ? 'bg-emerald-600 text-white'
                    : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                🛵 Chạy ship
              </button>
              <button
                type="button"
                onClick={() => setIncomeSourceType('other')}
                className={`px-2.5 py-1 text-xs font-bold rounded-md cursor-pointer ${
                  incomeSourceType === 'other'
                    ? 'bg-emerald-600 text-white'
                    : 'text-slate-600 dark:text-slate-300'
                }`}
              >
                💼 Thu khác
              </button>
            </div>
            <select
              value={incomeTarget}
              onChange={(e) => setIncomeTarget(e.target.value)}
              className="flex-1 px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
            >
              <option value="living">💰 Cộng thẳng vào Số Tiền Hiện Có (Ví)</option>
              <option value="split">⚡ Tự chia 60% Hũ Tết / 40% Ví Hiện Có</option>
              {savingsJars.map((j) => (
                <option key={j.id} value={String(j.id)}>
                  {j.icon} Nạp thẳng vào: {j.name}
                </option>
              ))}
            </select>
          </div>
        )}

        {entryMode === 'save' && (
          <div className="space-y-1">
            <select
              value={saveTargetRef}
              onChange={(e) => setSaveTargetRef(e.target.value)}
              className="w-full px-3 py-2 text-xs font-semibold rounded-lg border border-amber-300 dark:border-amber-700 bg-amber-50/40 dark:bg-slate-900"
            >
              {saveDestinations.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
            <p className="text-[11px] text-amber-700 dark:text-amber-300">
              💡 Khoản này chuyển từ Ví sang Hũ tiết kiệm — tiền vẫn là của bạn, không tính vào tiền tiêu mất!
            </p>
          </div>
        )}

        {/* Hàng nhập số tiền + nội dung + nút Lưu 1 chạm */}
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            type="text"
            inputMode="decimal"
            value={amountInput}
            onChange={(e) => setAmountInput(e.target.value)}
            placeholder={
              entryMode === 'expense'
                ? 'Số tiền tiêu (VD: 45k, 120k)'
                : entryMode === 'income'
                ? 'Số tiền kiếm được (VD: 320k)'
                : 'Số tiền cất vào Hũ (VD: 200k)'
            }
            required
            className="sm:w-44 px-3 py-2 text-sm font-bold font-mono rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 focus:outline-none focus:ring-2 focus:ring-emerald-500"
          />
          <input
            type="text"
            value={descInput}
            onChange={(e) => setDescInput(e.target.value)}
            placeholder={
              entryMode === 'expense'
                ? 'Tiêu việc gì? (VD: Ăn phở, Đổ xăng, Uống nước...)'
                : entryMode === 'income'
                ? 'Ghi chú (VD: Ship ca trưa, Lương part-time...)'
                : 'Ghi chú cất tiền (tùy chọn)'
            }
            className="flex-1 px-3 py-2 text-xs rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950"
          />
          <button
            type="submit"
            disabled={submittingEntry}
            className={`px-5 py-2.5 text-xs font-extrabold text-white rounded-xl shadow-sm transition cursor-pointer shrink-0 ${
              entryMode === 'expense'
                ? 'bg-rose-600 hover:bg-rose-700'
                : entryMode === 'income'
                ? 'bg-emerald-600 hover:bg-emerald-700'
                : 'bg-amber-500 hover:bg-amber-600 text-slate-950'
            }`}
          >
            {submittingEntry
              ? 'Đang ghi...'
              : entryMode === 'expense'
              ? '− Ghi Chi Tiêu'
              : entryMode === 'income'
              ? '+ Cộng Vào Ví'
              : '🎯 Cất Vào Hũ'}
          </button>
        </div>
      </form>

      {/* ── KHỐI 3: THANH PHÂN TÍCH TIỀN ĐÃ TIÊU ĐI ĐÂU (%) ── */}
      {categoryBreakdown.length > 0 && todayExpense > 0 && (
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/80 p-3.5 space-y-2.5">
          <div className="flex items-center justify-between text-xs font-bold text-slate-700 dark:text-slate-200">
            <span>📊 Tiền tiêu đi đâu ({periodLabel})?</span>
            <span className="font-mono text-rose-600 dark:text-rose-400">
              Tổng tiêu: -{todayExpense.toLocaleString('vi-VN')}đ
            </span>
          </div>
          <div className="w-full h-2.5 rounded-full overflow-hidden flex bg-slate-100 dark:bg-slate-800">
            {categoryBreakdown.map((cat) => (
              <div
                key={cat.category}
                style={{
                  width: `${Math.max(4, cat.percent)}%`,
                  backgroundColor: CATEGORY_COLORS[cat.category] || '#64748B',
                }}
                title={`${cat.label}: ${cat.amount.toLocaleString('vi-VN')}đ (${cat.percent}%)`}
              />
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            {categoryBreakdown.map((cat) => (
              <span
                key={cat.category}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-50 dark:bg-slate-800/90 border border-slate-200/80 dark:border-slate-700 text-[11px] font-semibold"
              >
                <span
                  className="w-2 h-2 rounded-full"
                  style={{ backgroundColor: CATEGORY_COLORS[cat.category] || '#64748B' }}
                />
                <span>{cat.label}:</span>
                <b className="font-mono">{cat.amount.toLocaleString('vi-VN')}đ</b>
                <span className="text-slate-400">({cat.percent}%)</span>
              </span>
            ))}
          </div>
        </div>
      )}

      {/* ── KHỐI 4: SAO KÊ BIẾN ĐỘNG SỐ DƯ TỪNG DÒNG (CÓ "VÍ CÒN: ...Đ" + SỬA / XÓA) ── */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/90 p-3.5 sm:p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h4 className="text-xs sm:text-sm font-extrabold text-slate-800 dark:text-slate-100 flex items-center gap-1.5">
            <Calendar className="w-4 h-4 text-blue-500" />
            <span>Sao Kê Biến Động Ví ({filteredTxs.length} giao dịch)</span>
          </h4>
          <div className="flex items-center gap-1.5 flex-wrap">
            {(
              [
                { id: 'all', label: 'Tất cả' },
                { id: 'expense', label: '🧾 Chỉ Chi tiêu' },
                { id: 'income', label: '🟢 Chỉ Thu nhập' },
              ] as const
            ).map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setTxFilter(f.id)}
                className={`px-2.5 py-1 text-[11px] font-bold rounded-lg transition cursor-pointer ${
                  txFilter === f.id
                    ? f.id === 'expense'
                      ? 'bg-rose-600 text-white'
                      : f.id === 'income'
                      ? 'bg-emerald-600 text-white'
                      : 'bg-slate-800 dark:bg-slate-100 text-white dark:text-slate-900'
                    : 'bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-slate-700'
                }`}
              >
                {f.label}
              </button>
            ))}
            {txFilter !== 'all' && (
              <span
                className={`text-[11px] font-extrabold font-mono px-2 py-0.5 rounded-md ${
                  txFilter === 'expense'
                    ? 'bg-rose-100 text-rose-700 dark:bg-rose-950/60 dark:text-rose-300'
                    : 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300'
                }`}
              >
                Tổng: {filteredTotalAmount.toLocaleString('vi-VN')}đ
              </span>
            )}
          </div>
        </div>

        {groupedTxs.length === 0 ? (
          <div className="py-8 text-center text-xs text-slate-400 border border-dashed border-slate-200 dark:border-slate-800 rounded-xl space-y-1">
            <p className="font-semibold text-slate-500 dark:text-slate-300">
              Chưa phát sinh giao dịch nào trong {periodLabel.toLowerCase()}.
            </p>
            <p>
              Bạn có thể bấm nút bên trên hoặc nhắn thẳng cho Bot Telegram kiểu{' '}
              <i>&quot;nay chạy ship được 300k&quot;</i> / <i>&quot;nay tiêu 45k phở&quot;</i> nhé!
            </p>
          </div>
        ) : (
          <div className="space-y-3 max-h-[420px] overflow-y-auto pr-0.5">
            {groupedTxs.map((grp) => (
              <div key={grp.date} className="space-y-1.5">
                <div className="text-[11px] font-bold text-slate-500 dark:text-slate-400 px-1 flex items-center justify-between">
                  <span>{formatDateLabelVn(grp.date, todayYmd)}</span>
                  <span>{grp.items.length} khoản</span>
                </div>

                {grp.items.map((tx) => {
                  const isPositive = tx.amount >= 0
                  const badge = getTxBadge(tx)
                  const rawTime = tx.transaction_time || tx.created_at || ''
                  const timeHm = rawTime.length >= 16 ? rawTime.slice(11, 16) : ''
                  const isEditingThis = editingTxId === tx.id

                  return (
                    <div
                      key={tx.id}
                      className="p-3 rounded-xl border border-slate-100 dark:border-slate-800 bg-slate-50/80 dark:bg-slate-800/40 hover:border-slate-300 dark:hover:border-slate-700 transition"
                    >
                      {isEditingThis ? (
                        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
                          <input
                            type="text"
                            value={editTxAmount}
                            onChange={(e) => setEditTxAmount(e.target.value)}
                            className="sm:w-32 px-2.5 py-1.5 text-xs font-mono font-bold rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
                            placeholder="Số tiền"
                          />
                          <input
                            type="text"
                            value={editTxDesc}
                            onChange={(e) => setEditTxDesc(e.target.value)}
                            className="flex-1 px-2.5 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900"
                            placeholder="Nội dung"
                          />
                          <div className="flex items-center gap-1.5 justify-end">
                            <button
                              type="button"
                              disabled={busyTxId === tx.id}
                              onClick={() => handleSaveEditTx(tx.id)}
                              className="px-2.5 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-bold flex items-center gap-1 cursor-pointer"
                            >
                              <Check className="w-3.5 h-3.5" /> Lưu
                            </button>
                            <button
                              type="button"
                              onClick={() => setEditingTxId(null)}
                              className="p-1.5 rounded-lg bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300 cursor-pointer"
                            >
                              <X className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </div>
                      ) : (
                        <div className="flex items-center justify-between gap-2.5">
                          <div className="flex items-start gap-2.5 min-w-0">
                            <div
                              className={`p-2 rounded-xl shrink-0 mt-0.5 ${
                                tx.transaction_type === 'SUBGOAL_ALLOCATE' || tx.transaction_type === 'TRANSFER'
                                  ? 'bg-amber-100 text-amber-700 dark:bg-amber-950/70 dark:text-amber-300'
                                  : isPositive
                                  ? 'bg-emerald-100 text-emerald-600 dark:bg-emerald-950/70 dark:text-emerald-400'
                                  : 'bg-rose-100 text-rose-600 dark:bg-rose-950/70 dark:text-rose-400'
                              }`}
                            >
                              {isPositive ? (
                                <ArrowDownRight className="w-4 h-4" />
                              ) : (
                                <ArrowUpRight className="w-4 h-4" />
                              )}
                            </div>

                            <div className="min-w-0">
                              <div className="flex items-center gap-1.5 flex-wrap">
                                <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${badge.cls}`}>
                                  {badge.label}
                                </span>
                                {timeHm && (
                                  <span className="text-[10px] font-mono text-slate-400">{timeHm}</span>
                                )}
                              </div>
                              <div className="font-bold text-xs sm:text-sm text-slate-800 dark:text-slate-100 mt-0.5 break-words">
                                {tx.description || (isPositive ? 'Thu nhập' : 'Chi tiêu')}
                              </div>
                            </div>
                          </div>

                          <div className="flex items-center gap-2 shrink-0">
                            <div className="text-right">
                              <div
                                className={`text-xs sm:text-sm font-extrabold font-mono ${
                                  tx.transaction_type === 'SUBGOAL_ALLOCATE' || tx.transaction_type === 'TRANSFER'
                                    ? 'text-amber-600 dark:text-amber-400'
                                    : isPositive
                                    ? 'text-emerald-600 dark:text-emerald-400'
                                    : 'text-rose-600 dark:text-rose-400'
                                }`}
                              >
                                {isPositive ? '+' : ''}
                                {tx.amount.toLocaleString('vi-VN')}đ
                              </div>
                              {tx.balance_after !== undefined && tx.balance_after !== null && (
                                <div className="text-[10px] font-mono text-slate-500 dark:text-slate-400">
                                  Ví còn: <b>{tx.balance_after.toLocaleString('vi-VN')}đ</b>
                                </div>
                              )}
                            </div>

                            <div className="flex flex-col sm:flex-row items-center gap-1 border-l border-slate-200 dark:border-slate-700 pl-2">
                              {tx.transaction_type !== 'BALANCE_SYNC' && (
                                <button
                                  type="button"
                                  onClick={() => handleStartEditTx(tx)}
                                  className="p-1.5 rounded-lg text-slate-400 hover:text-blue-600 hover:bg-blue-50 dark:hover:bg-slate-700 transition cursor-pointer"
                                  title="Sửa số tiền / nội dung"
                                >
                                  <Edit3 className="w-3.5 h-3.5" />
                                </button>
                              )}
                              <button
                                type="button"
                                disabled={busyTxId === tx.id}
                                onClick={() => handleDeleteTx(tx)}
                                className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 dark:hover:bg-slate-700 transition cursor-pointer disabled:opacity-40"
                                title="Xóa khoản này & hoàn trả lại số dư Ví"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </div>
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )

  if (standalone) {
    return (
      <div className="mt-6 rounded-3xl border border-slate-200/80 dark:border-slate-700/80 bg-white/95 dark:bg-slate-900/95 p-4 sm:p-5 shadow-xl animate-in fade-in duration-200">
        {content}
      </div>
    )
  }

  return content
}
