import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { GigShiftPlannerSection } from '@/components/pomodoro/GigShiftPlannerSection'
import { deleteDeadlineItem } from '@/components/pomodoro/DeadlineShared'
import { focusService, type FinancialJar, type GigShiftPlan } from '@/services/focusService'
import type { DeadlineItem } from '@/utils/deadlineUtils'

vi.mock('sonner', () => ({
  toast: {
    success: vi.fn(),
    error: vi.fn(),
    info: vi.fn(),
  },
}))

describe('GigShiftPlannerSection & Purpose-Driven Shifts UI', () => {
  const sampleJars: FinancialJar[] = [
    {
      id: 1,
      name: 'Hũ Tiêu Tết',
      jar_type: 'TET',
      target_amount: 15000000,
      current_balance: 0,
      effective_achieved_amount: 0,
      progress_percent: 0,
      sub_goals: [],
    },
    {
      id: 2,
      name: 'Mua giày cho bố',
      jar_type: 'CUSTOM',
      target_amount: 1000000,
      current_balance: 400000,
      effective_achieved_amount: 400000,
      progress_percent: 40,
      sub_goals: [],
    },
  ]

  const sampleShifts: GigShiftPlan[] = [
    {
      id: 10,
      shift_date: '2026-12-07',
      day_name: 'Thứ 2',
      title: 'Đóng tiền quỹ đá bóng',
      icon: '⚽',
      start_time: '10:00',
      end_time: '14:00',
      target_amount: 400000,
      earned_amount: 0,
      progress_percent: 0,
      purpose_type: 'EXPENSE_EVENT',
      linked_jar_id: null,
      linked_jar_name: null,
      linked_sub_goal_id: null,
      linked_sub_goal_title: null,
      linked_goal_progress_percent: null,
      status: 'planned',
      is_expense_settled: false,
      school_conflicts: [],
    },
    {
      id: 11,
      shift_date: '2026-12-12',
      day_name: 'Thứ 7',
      title: 'Góp quỹ mua giày cho bố',
      icon: '👟',
      start_time: '09:00',
      end_time: '14:00',
      target_amount: 350000,
      earned_amount: 350000,
      progress_percent: 100,
      purpose_type: 'SAVINGS_GOAL',
      linked_jar_id: 2,
      linked_jar_name: 'Mua giày cho bố',
      linked_sub_goal_id: null,
      linked_sub_goal_title: null,
      linked_goal_progress_percent: 40,
      status: 'completed',
      is_expense_settled: false,
      school_conflicts: [],
    },
  ]

  beforeEach(() => {
    vi.restoreAllMocks()
    vi.spyOn(focusService, 'getGigShifts').mockResolvedValue(sampleShifts)
    vi.spyOn(focusService, 'createGigShift').mockResolvedValue(sampleShifts[0])
    vi.spyOn(focusService, 'completeGigShift').mockResolvedValue({
      status: 'success',
      message: 'Đã chốt ca +400,000đ!',
      shift: { ...sampleShifts[0], earned_amount: 400000, status: 'completed' },
    })
    vi.spyOn(focusService, 'deleteGigShift').mockResolvedValue({
      status: 'success',
      message: 'Đã xóa ca chạy',
    })
  })

  it('renders planned and completed purpose-driven shifts with goal progress', async () => {
    const onRefresh = vi.fn()
    render(
      <GigShiftPlannerSection
        jars={sampleJars}
        plan={null}
        schoolSchedules={[]}
        onRefresh={onRefresh}
      />
    )

    await waitFor(() => {
      expect(screen.getByText(/Đóng tiền quỹ đá bóng/i)).toBeTruthy()
    })
    expect(screen.getByText(/Góp quỹ mua giày cho bố/i)).toBeTruthy()
    expect(screen.getByText(/Góp quỹ: Mua giày cho bố \(40%\)/i)).toBeTruthy()

    fireEvent.click(screen.getByText(/Lên Lịch Ca Chạy Mới/i))
    expect(screen.getByPlaceholderText(/Đóng tiền quỹ đá bóng/i)).toBeTruthy()
  })

  it('calls deleteGigShift when deleting a gigplan_ deadline item', async () => {
    const item: DeadlineItem = {
      type: 'gig_shift',
      id: 'gigplan_10',
      gig_shift_id: 10,
      title: '⚽ Đóng tiền quỹ đá bóng',
      date: '2026-12-07',
      days_left: 1,
      urgency: 'urgent',
      current_hours: 0,
      target_hours: 4,
      progress_percent: 0,
      category: 'Ca Chạy Sự Kiện',
      color: '#10B981',
      planet_type: 'gig',
    }

    await deleteDeadlineItem(item)
    expect(focusService.deleteGigShift).toHaveBeenCalledWith(10)
  })
})
