import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { DeadlineAlertBanner } from '../components/pomodoro/DeadlineAlertBanner'
import { DeadlineCalendarModal } from '../components/pomodoro/DeadlineCalendarModal'
import { DeadlineHomeSection } from '../components/pomodoro/DeadlineHomeSection'
import { focusService } from '../services/focusService'
import { notificationService } from '../services/notificationService'
import { buildDeadlinesPayload } from '../utils/deadlineUtils'

vi.mock('../services/focusService', () => ({
  focusService: {
    getDeadlines: vi.fn(),
    createGoal: vi.fn(),
    updateGoal: vi.fn(),
    createMatrixTask: vi.fn(),
    updateMatrixTask: vi.fn(),
    toggleMatrixTask: vi.fn(),
  },
}))

vi.mock('../services/notificationService', () => ({
  notificationService: {
    sendDeadlineReminder: vi.fn(),
  },
}))

describe('DeadlineAlertBanner', () => {
  it('renders correctly when count > 0', () => {
    const handleOpen = vi.fn()
    render(<DeadlineAlertBanner count={3} onOpen={handleOpen} />)

    expect(screen.getByText(/Bạn có 3 hạn chót khẩn cấp/i)).toBeInTheDocument()
    const btn = screen.getByText(/Xem lịch/i)
    fireEvent.click(btn)
    expect(handleOpen).toHaveBeenCalledTimes(1)
  })

  it('does not render when count = 0', () => {
    const { container } = render(<DeadlineAlertBanner count={0} onOpen={vi.fn()} />)
    expect(container.firstChild).toBeNull()
  })

  it('can be dismissed with close button', () => {
    render(<DeadlineAlertBanner count={2} onOpen={vi.fn()} />)
    expect(screen.getByText(/Bạn có 2 hạn chót khẩn cấp/i)).toBeInTheDocument()
    const closeBtn = screen.getByTitle('Đóng thông báo')
    fireEvent.click(closeBtn)
    expect(screen.queryByText(/Bạn có 2 hạn chót khẩn cấp/i)).not.toBeInTheDocument()
  })
})

describe('DeadlineCalendarModal', () => {
  const mockDeadlines = {
    items: [
      {
        type: 'goal' as const,
        id: 1,
        title: 'Thi Giữa Kỳ Giải Tích',
        date: '2026-11-11',
        days_left: 0,
        urgency: 'today' as const,
        current_hours: 10,
        target_hours: 20,
        progress_percent: 50,
        category: 'Lịch thi',
        color: '#E24A4A',
        planet_type: 'mars',
        notes: '18:50 - 20:20 (Ca 6) | Phòng A4-201',
      },
      {
        type: 'task' as const,
        id: 2,
        title: 'Nộp Bài Tập Lớn AI',
        date: '2026-11-10',
        days_left: -1,
        urgency: 'overdue' as const,
        current_hours: 0,
        target_hours: 0,
        progress_percent: 0,
        category: 'Ma trận Ô 1',
        color: '#F59E0B',
        planet_type: 'task',
        quadrant: 1,
      },
      {
        type: 'goal' as const,
        id: 3,
        title: 'Thi Chứng Chỉ IELTS',
        date: '2026-11-20',
        days_left: 9,
        urgency: 'future' as const,
        current_hours: 30,
        target_hours: 100,
        progress_percent: 30,
        category: 'Ngoại ngữ',
        color: '#3B82F6',
        planet_type: 'earth',
      },
    ],
    summary: {
      overdue: 1,
      today: 1,
      urgent: 2,
      soon: 0,
      future: 1,
      total_active: 3,
    },
  }

  beforeEach(() => {
    vi.mocked(focusService.getDeadlines).mockResolvedValue(mockDeadlines)
  })

  it('renders modal with month calendar view and switches to list view', async () => {
    const handleClose = vi.fn()
    const handleStartPomodoro = vi.fn()

    render(
      <DeadlineCalendarModal
        isOpen={true}
        onClose={handleClose}
        onStartPomodoro={handleStartPomodoro}
      />
    )

    await waitFor(() => {
      expect(screen.getByText(/Lịch Thi & Deadline Cá Nhân/i)).toBeInTheDocument()
      expect(screen.getByText('Lịch Tháng')).toBeInTheDocument()
    })

    // Switch to List view
    const listBtn = screen.getByRole('button', { name: /Danh Sách/i })
    fireEvent.click(listBtn)

    await waitFor(() => {
      expect(screen.getByText('Thi Giữa Kỳ Giải Tích')).toBeInTheDocument()
      expect(screen.getByText('Nộp Bài Tập Lớn AI')).toBeInTheDocument()
      expect(screen.getByText('Thi Chứng Chỉ IELTS')).toBeInTheDocument()
    })

    // Check countdown badges
    expect(screen.getByText('HÔM NAY HẾT HẠN!')).toBeInTheDocument()
    expect(screen.getByText('Quá hạn 1 ngày')).toBeInTheDocument()
    expect(screen.getByText('Còn 9 ngày')).toBeInTheDocument()

    // Test start pomodoro action
    const startBtn = screen.getAllByText('Bắt đầu Pomodoro')[0]
    fireEvent.click(startBtn)
    expect(handleStartPomodoro).toHaveBeenCalledWith(1)
    expect(handleClose).toHaveBeenCalled()
  })

  it('filters items when switching tabs in list mode', async () => {
    render(
      <DeadlineCalendarModal
        isOpen={true}
        onClose={vi.fn()}
      />
    )

    await waitFor(() => {
      expect(screen.getByText(/Lịch Thi & Deadline Cá Nhân/i)).toBeInTheDocument()
    })

    // Switch to List view
    fireEvent.click(screen.getByRole('button', { name: /Danh Sách/i }))

    await waitFor(() => {
      expect(screen.getByText('Thi Giữa Kỳ Giải Tích')).toBeInTheDocument()
    })

    // Click Urgent tab (days_left <= 3)
    const urgentTab = screen.getByRole('button', { name: /Khẩn cấp/i })
    fireEvent.click(urgentTab)

    expect(screen.getByText('Thi Giữa Kỳ Giải Tích')).toBeInTheDocument()
    expect(screen.getByText('Nộp Bài Tập Lớn AI')).toBeInTheDocument()
    expect(screen.queryByText('Thi Chứng Chỉ IELTS')).not.toBeInTheDocument()

    // Click Future tab (> 7 days)
    const futureTab = screen.getByRole('button', { name: /Xa hơn/i })
    fireEvent.click(futureTab)

    expect(screen.queryByText('Thi Giữa Kỳ Giải Tích')).not.toBeInTheDocument()
    expect(screen.getByText('Thi Chứng Chỉ IELTS')).toBeInTheDocument()
  })
})

describe('DeadlineHomeSection', () => {
  const sampleData = {
    items: [
      {
        type: 'goal' as const,
        id: 11,
        title: 'Nộp Đồ Án Chuyên Ngành',
        date: '2026-11-11',
        days_left: 0,
        urgency: 'today' as const,
        current_hours: 4,
        target_hours: 10,
        progress_percent: 40,
        category: 'Deadline',
        color: '#f97316',
        planet_type: 'earth',
      },
      {
        type: 'goal' as const,
        id: 12,
        title: 'Thi IELTS Writing',
        date: '2026-11-13',
        days_left: 2,
        urgency: 'urgent' as const,
        current_hours: 10,
        target_hours: 30,
        progress_percent: 33,
        category: 'Lịch thi',
        color: '#f59e0b',
        planet_type: 'earth',
      },
    ],
    summary: {
      overdue: 0,
      today: 1,
      urgent: 1,
      soon: 0,
      future: 0,
      total_active: 2,
    },
  }

  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders guest prompt without errors when unauthenticated', () => {
    const onOpenAuthModal = vi.fn()
    render(
      <DeadlineHomeSection
        isAuthenticated={false}
        data={{ items: [], summary: { overdue: 0, today: 0, urgent: 0, soon: 0, future: 0, total_active: 0 } }}
        onRefresh={vi.fn()}
        onOpenCalendarModal={vi.fn()}
        onOpenAuthModal={onOpenAuthModal}
      />
    )
    expect(screen.getByText(/Lịch Deadline & Lịch Thi Của Bạn/i)).toBeInTheDocument()
    const loginBtn = screen.getByRole('button', { name: /Đăng nhập để bật Lịch/i })
    fireEvent.click(loginBtn)
    expect(onOpenAuthModal).toHaveBeenCalledTimes(1)
  })

  it('supports month calendar view, list toggle, inline add, and Telegram reminder', async () => {
    const onRefresh = vi.fn().mockResolvedValue(undefined)
    vi.mocked(focusService.createGoal).mockResolvedValue({} as never)
    vi.mocked(focusService.updateGoal).mockResolvedValue({} as never)
    vi.mocked(notificationService.sendDeadlineReminder).mockResolvedValue({
      message: 'Đã gửi nhắc nhở 2 deadline tới Telegram!',
      ok: true,
      count: 2,
    })

    render(
      <DeadlineHomeSection
        isAuthenticated={true}
        data={sampleData}
        onRefresh={onRefresh}
        onOpenCalendarModal={vi.fn()}
      />
    )

    // Verify calendar view buttons
    expect(screen.getByText('Lịch Tháng')).toBeInTheDocument()
    expect(screen.getByText('Danh Sách')).toBeInTheDocument()

    // Switch to List view to see all items
    fireEvent.click(screen.getByRole('button', { name: /Danh Sách/i }))
    expect(screen.getByText('Nộp Đồ Án Chuyên Ngành')).toBeInTheDocument()
    expect(screen.getByText('Thi IELTS Writing')).toBeInTheDocument()

    // Inline quick add
    fireEvent.click(screen.getByRole('button', { name: /\+ Thêm Lịch/i }))
    fireEvent.change(screen.getByPlaceholderText(/VD: Lịch thi: Thương mại điện tử/i), {
      target: { value: 'Nộp Slide Thuyết Trình' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Lưu Lịch/i }))

    await waitFor(() => {
      expect(focusService.createGoal).toHaveBeenCalledWith(
        expect.objectContaining({
          title: 'Nộp Slide Thuyết Trình',
          goal_type: 'deadline',
        })
      )
      expect(onRefresh).toHaveBeenCalled()
    })

    // Mark complete in list view
    const completeButtons = screen.getAllByRole('button', { name: /Xong/i })
    fireEvent.click(completeButtons[0])
    await waitFor(() => {
      expect(focusService.updateGoal).toHaveBeenCalledWith(11, { is_completed: true })
    })

    // Telegram nudge button
    fireEvent.click(screen.getByRole('button', { name: /Nhắc Telegram/i }))
    await waitFor(() => {
      expect(notificationService.sendDeadlineReminder).toHaveBeenCalledTimes(1)
    })
  })
})

describe('buildDeadlinesPayload Q1 deduplication', () => {
  it('excludes tasks completed on a later/same date and collapses rolled-over duplicates', () => {
    const now = new Date('2026-12-02T10:00:00')
    const baseTask = {
      description: '',
      quadrant: 1 as const,
      goal_id: null,
      goal_title: null,
      goal_color: null,
      reflection_note: null,
      order_index: 0,
      completed_at: null,
      created_at: '2026-11-15T00:00:00Z',
      updated_at: '2026-11-15T00:00:00Z',
    }
    const payload = buildDeadlinesPayload(
      [],
      [
        // Completed later -> old copies excluded
        { ...baseTask, id: 101, title: 'chép tmdt 9,10', date: '2026-11-15', is_completed: false },
        { ...baseTask, id: 102, title: 'chép tmdt 9,10', date: '2026-11-19', is_completed: false },
        { ...baseTask, id: 103, title: 'chép tmdt 9,10', date: '2026-11-19', is_completed: true },
        // Rolled-over uncompleted -> only latest kept (2026-12-02)
        { ...baseTask, id: 201, title: 'test tay web', date: '2026-11-30', is_completed: false },
        { ...baseTask, id: 202, title: 'test tay web', date: '2026-12-01', is_completed: false },
        { ...baseTask, id: 203, title: 'Test Tay Web', date: '2026-12-02', is_completed: false },
      ],
      now
    )

    expect(payload.items).toHaveLength(1)
    expect(payload.items[0].id).toBe(203)
    expect(payload.items[0].days_left).toBe(0)
    expect(payload.summary.overdue).toBe(0)
    expect(payload.summary.today).toBe(1)
  })
})
