import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { DailyCashflowTab } from '../components/pomodoro/DailyCashflowTab'
import { MobileBottomNav } from '../components/pomodoro/MobileBottomNav'
import { MobileQuickActionSheet } from '../components/pomodoro/MobileQuickActionSheet'
import { MobileTodayFlatView } from '../components/pomodoro/MobileTodayFlatView'
import { PomodoroQuestCard } from '../components/pomodoro/PomodoroQuestCard'
import { ManualLogModal } from '../components/pomodoro/ManualLogModal'
import { focusService } from '../services/focusService'

vi.mock('../services/focusService', () => ({
  focusService: {
    getDailyCashflow: vi.fn(),
    getFinancialJars: vi.fn(),
    logExpense: vi.fn(),
    logDailyIncome: vi.fn(),
    syncWalletBalance: vi.fn(),
    deleteJarTransaction: vi.fn(),
    updateJarTransaction: vi.fn(),
    getSchoolSchedules: vi.fn(),
    getSchoolAttendance: vi.fn(),
    toggleSchoolAttendance: vi.fn(),
    getGigShifts: vi.fn(),
    completeGigShift: vi.fn(),
    getMatrixTasks: vi.fn(),
    createMatrixTask: vi.fn(),
    toggleMatrixTask: vi.fn(),
    deleteMatrixTask: vi.fn(),
    createSession: vi.fn(),
  },
}))

describe('Bank-Style Wallet Cashflow & Flat 1-Tap Mobile Views', () => {
  beforeEach(() => {
    vi.clearAllMocks()

    vi.mocked(focusService.getFinancialJars).mockResolvedValue([
      {
        id: 10,
        name: 'Hũ Sinh Hoạt Hàng Ngày',
        jar_type: 'LIVING',
        target_amount: 5000000,
        current_balance: 770000,
        progress_percent: 15.4,
        icon: '🍲',
        color: '#10B981',
      },
      {
        id: 9,
        name: 'Hũ Tiêu Tết',
        jar_type: 'TET',
        target_amount: 15000000,
        current_balance: 350000,
        effective_achieved_amount: 5850000,
        progress_percent: 39,
        icon: '🧧',
        color: '#F43F5E',
      },
    ])

    vi.mocked(focusService.getDailyCashflow).mockResolvedValue({
      date: '2026-12-14',
      period: 'day',
      opening_balance: 920000,
      closing_balance: 770000,
      today_income: 0,
      gig_income: 0,
      today_expense: 150000,
      allocated_to_savings: 0,
      balance_adjustment: 0,
      today_net: -150000,
      living_jar_id: 10,
      living_jar_balance: 770000,
      category_breakdown: [
        {
          category: 'an_uong',
          label: '🍜 Ăn uống',
          amount: 150000,
          percent: 100,
          count: 2,
        },
      ],
      transactions: [
        {
          id: 102,
          jar_id: 10,
          jar_name: 'Hũ Sinh Hoạt Hàng Ngày',
          amount: -50000,
          transaction_type: 'EXPENSE',
          category: 'an_uong',
          description: 'Hộp cóc',
          balance_after: 770000,
          transaction_time: '2026-12-14T01:11:10',
        },
        {
          id: 101,
          jar_id: 10,
          jar_name: 'Hũ Sinh Hoạt Hàng Ngày',
          amount: -100000,
          transaction_type: 'EXPENSE',
          category: 'an_uong',
          description: 'Uống nước',
          balance_after: 820000,
          transaction_time: '2026-12-14T01:11:08',
        },
      ],
    })

    vi.mocked(focusService.deleteJarTransaction).mockResolvedValue({
      status: 'success',
      restored_jar_balance: 820000,
      message: 'Đã xóa giao dịch và hoàn tiền!',
    })
  })

  it('renders Wallet Equation, Category Breakdown, Running Balance per row and supports deleting mistaken tx', async () => {
    render(<DailyCashflowTab standalone />)

    await waitFor(() => {
      expect(screen.getByText(/Số Tiền Hiện Có Trong Ví/i)).toBeInTheDocument()
    })

    // Opening 920,000đ -> Expense -150,000đ -> Running balance 820,000đ & 770,000đ
    expect(screen.getByText('920.000đ')).toBeInTheDocument()
    expect(screen.getByText('820.000đ')).toBeInTheDocument()
    expect(screen.getByText('Hộp cóc')).toBeInTheDocument()
    expect(screen.getByText('Uống nước')).toBeInTheDocument()

    // Delete first transaction (102)
    const delButtons = screen.getAllByTitle('Xóa khoản này & hoàn trả lại số dư Ví')
    fireEvent.click(delButtons[0])

    await waitFor(() => {
      expect(focusService.deleteJarTransaction).toHaveBeenCalledWith(102)
    })
  })

  it('renders MobileBottomNav defaulting to Pomodoro and dispatches 1-tap switches', () => {
    const onSelectSection = vi.fn()
    const onOpenQuickAdd = vi.fn()

    render(
      <MobileBottomNav
        activeSection="pomodoro"
        isTimerRunning={true}
        urgentCount={2}
        onSelectSection={onSelectSection}
        onOpenQuickAdd={onOpenQuickAdd}
      />
    )

    fireEvent.click(screen.getByText('Thu - Chi'))
    expect(onSelectSection).toHaveBeenCalledWith('cashflow')

    fireEvent.click(screen.getByText('Lịch & Việc'))
    expect(onSelectSection).toHaveBeenCalledWith('today')

    fireEvent.click(screen.getByLabelText(/Ghi nhanh chi tiêu/i))
    expect(onOpenQuickAdd).toHaveBeenCalled()
  })

  it('allows 2-second Quick Action Sheet expense & ship logging without nested tabs', async () => {
    vi.mocked(focusService.logDailyIncome).mockResolvedValue({
      status: 'success',
      transaction: { id: 99 },
      jar: {} as any,
      advice: 'ok',
    })
    const onClose = vi.fn()
    const onCompleted = vi.fn()

    render(<MobileQuickActionSheet isOpen={true} onClose={onClose} onCompleted={onCompleted} />)

    fireEvent.click(screen.getByText('Ship / Thu'))
    fireEvent.click(screen.getByText('+250k'))
    fireEvent.click(screen.getByText('✅ Lưu Ngay'))

    await waitFor(() => {
      expect(focusService.logDailyIncome).toHaveBeenCalledWith(
        expect.objectContaining({ amount: 250000, category: 'chay_ship' })
      )
      expect(onClose).toHaveBeenCalled()
    })
  })

  it('renders MobileTodayFlatView combining classes, shifts, and tasks on 1 flat screen', async () => {
    vi.mocked(focusService.getSchoolSchedules).mockResolvedValue([])
    vi.mocked(focusService.getSchoolAttendance).mockResolvedValue({
      start_date: '2026-12-14',
      end_date: '2026-12-20',
      items: [],
      attended_count: 0,
      absent_count: 0,
      cancelled_count: 0,
      total_scheduled: 0,
      attendance_rate: 0,
    })
    vi.mocked(focusService.getGigShifts).mockResolvedValue([])
    vi.mocked(focusService.getMatrixTasks).mockResolvedValue([
      {
        id: 55,
        title: 'Ôn đề cương tiếng Anh',
        quadrant: 1,
        date: '2026-12-14',
        is_completed: false,
        order_index: 0,
        created_at: '2026-12-14T08:00:00',
        updated_at: '2026-12-14T08:00:00',
      },
    ])

    render(<MobileTodayFlatView />)

    await waitFor(() => {
      expect(screen.getByText('Ôn đề cương tiếng Anh')).toBeInTheDocument()
    })
    expect(screen.getByText('T2')).toBeInTheDocument()
    expect(screen.getByText('CN')).toBeInTheDocument()
  })

  it('supports Free / Random Subject Study Mode on PomodoroQuestCard and ManualLogModal without polluting big StudyGoals', async () => {
    const onToggleFreeStudyMode = vi.fn()
    const onChangeSessionNote = vi.fn()

    const { rerender } = render(
      <PomodoroQuestCard
        goals={[
          {
            id: 1,
            title: '700 giờ học tiếng anh',
            target_hours: 700,
            current_hours: 42,
            remaining_hours: 658,
            progress_percent: 6,
            is_completed: false,
          } as any,
        ]}
        selectedGoalId={1}
        activeGoal={{
          id: 1,
          title: '700 giờ học tiếng anh',
          target_hours: 700,
          current_hours: 42,
          remaining_hours: 658,
          progress_percent: 6,
          is_completed: false,
        } as any}
        isFreeStudyMode={false}
        schoolSubjects={['Thương mại điện tử', 'Quản trị dự án CNTT']}
        currentUser={{ id: 12, username: 'luanchanny1211' }}
        sessionNote=""
        availablePearls={12.5}
        onSelectGoal={vi.fn()}
        onToggleFreeStudyMode={onToggleFreeStudyMode}
        onOpenManualModal={vi.fn()}
        onOpenGoalModal={vi.fn()}
        onOpenAuthModal={vi.fn()}
        onOpenRewardShop={vi.fn()}
        onChangeSessionNote={onChangeSessionNote}
      />
    )

    fireEvent.click(screen.getByText(/Học tự do \/ Môn khác/i))
    expect(onToggleFreeStudyMode).toHaveBeenCalledWith(true)

    rerender(
      <PomodoroQuestCard
        goals={[]}
        selectedGoalId={null}
        isFreeStudyMode={true}
        schoolSubjects={['Thương mại điện tử', 'Quản trị dự án CNTT']}
        currentUser={{ id: 12, username: 'luanchanny1211' }}
        sessionNote=""
        availablePearls={12.5}
        onSelectGoal={vi.fn()}
        onToggleFreeStudyMode={onToggleFreeStudyMode}
        onOpenManualModal={vi.fn()}
        onOpenGoalModal={vi.fn()}
        onOpenAuthModal={vi.fn()}
        onOpenRewardShop={vi.fn()}
        onChangeSessionNote={onChangeSessionNote}
      />
    )

    expect(screen.getByText(/Đang bật Học Tự Do \/ Môn Ngẫu Nhiên/i)).toBeInTheDocument()
    fireEvent.click(screen.getByText(/Thương mại điện tử/i))
    expect(onChangeSessionNote).toHaveBeenCalledWith('Thương mại điện tử')

    // ManualLogModal with defaultFreeStudy=true sends goal_id: null
    vi.mocked(focusService.createSession).mockResolvedValue({
      id: 501,
      goal_id: null,
      duration_minutes: 30,
      duration_hours: 0.5,
      session_date: '2026-12-14',
      topic_note: '⚡ Học tự do: Thương mại điện tử',
      source: 'manual',
    } as any)

    const onSuccess = vi.fn()
    render(
      <ManualLogModal
        isOpen={true}
        onClose={vi.fn()}
        goals={[
          {
            id: 1,
            title: '700 giờ học tiếng anh',
            target_hours: 700,
            current_hours: 42,
          } as any,
        ]}
        selectedGoalId={1}
        defaultFreeStudy={true}
        onSuccess={onSuccess}
      />
    )

    fireEvent.click(screen.getByText('Lưu giờ học'))
    await waitFor(() => {
      expect(focusService.createSession).toHaveBeenCalledWith(
        expect.objectContaining({ goal_id: null, duration_minutes: 30 })
      )
    })
  })
})
