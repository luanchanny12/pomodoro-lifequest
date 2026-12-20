import React, { useState, useEffect, useRef, useMemo, useCallback, startTransition, lazy, Suspense } from 'react'
import {
  Play,
  Pause,
  SkipForward,
  RotateCcw,
  Plus,
  Target,
  Clock,
  CheckCircle,
  BookOpen,
  Settings as SettingsIcon,
  BarChart3,
  Volume2,
  VolumeX,
  Trophy,
  Trash2,
  Edit2,
  CloudRain,
  Waves,
  Timer as TimerIcon,
  Sparkles,
  Image as ImageIcon,
  Check,
  Gift,
  Mail,
  Orbit,
  Compass,
  LayoutGrid,
  Bell,
  User as UserIcon,
  LogOut,
  Shield,
  Lock,
  Rocket,
  Tv,
  Maximize2,
  Smartphone,
  Brain,
  Radio,
  ChevronDown,
  Flame,
  Users,
  Calendar,
  AlertCircle,
  Wallet,
  Coins,
  Zap,
} from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { format } from 'date-fns'
import { toast } from 'sonner'
import { formatSafeDate } from '@/utils/dateUtils'

import {
  focusService,
  StudyGoal,
  StudySessionLog,
  FocusStats,
} from '@/services/focusService'
import { soundManager } from '@/utils/soundEffects'
import type { PomodoroSettings } from '@/components/pomodoro/SettingsModal'
import {
  DynamicBackground,
  BackgroundConfig,
  PRESET_THEMES,
} from '@/components/pomodoro/DynamicBackground'
import { DailyQuoteCard } from '@/components/pomodoro/DailyQuoteCard'
import { AIFloatingBuddy } from '@/components/pomodoro/AIFloatingBuddy'
import { PomodoroCockpit, TimerPanel } from '@/components/pomodoro/PomodoroCockpit'
import { PomodoroQuestCard } from '@/components/pomodoro/PomodoroQuestCard'
import { raceService, CheerItem } from '@/services/raceService'
import { Footer } from '@/components/common/Footer'
import { pipTimerManager } from '@/utils/pipTimer'
import { CloudStatusBanner } from '@/components/common/CloudStatusBanner'
import { usePWAInstall } from '@/utils/usePWAInstall'
import { authService, UserProfile } from '@/services/authService'
import { notificationManager } from '@/utils/notificationManager'
import { trackVisit } from '@/utils/analytics'
import { useQuery } from '@tanstack/react-query'
import { queryClient } from '@/lib/queryClient'
import { setTimeLeft, getTimeLeft, useTimeLeft } from '@/lib/timerStore'

// ── LAZY-LOADED SECONDARY VIEWS & MODALS (Eliminates ~1.4MB bundle from initial load) ──
const PomodoroStatsChart = lazy(() => import('@/components/pomodoro/PomodoroStatsChart'))
const ManualLogModal = lazy(() => import('@/components/pomodoro/ManualLogModal').then(m => ({ default: m.ManualLogModal })))
const GoalModal = lazy(() => import('@/components/pomodoro/GoalModal').then(m => ({ default: m.GoalModal })))
const SettingsModal = lazy(() => import('@/components/pomodoro/SettingsModal').then(m => ({ default: m.SettingsModal })))
const BackgroundPickerModal = lazy(() => import('@/components/pomodoro/BackgroundPickerModal').then(m => ({ default: m.BackgroundPickerModal })))
const RewardShopModal = lazy(() => import('@/components/pomodoro/RewardShopModal').then(m => ({ default: m.RewardShopModal })))
const TopicGalaxyView = lazy(() => import('@/components/pomodoro/TopicGalaxyView').then(m => ({ default: m.TopicGalaxyView })))
const TimeWarpCard = lazy(() => import('@/components/pomodoro/TimeWarpCard').then(m => ({ default: m.TimeWarpCard })))
const SpacedRepetitionTab = lazy(() => import('@/components/pomodoro/SpacedRepetitionTab').then(m => ({ default: m.SpacedRepetitionTab })))
const TimeCapsuleModal = lazy(() => import('@/components/pomodoro/TimeCapsuleModal').then(m => ({ default: m.TimeCapsuleModal })))
const EisenhowerMatrixView = lazy(() => import('@/components/pomodoro/EisenhowerMatrixView').then(m => ({ default: m.EisenhowerMatrixView })))
const NotificationSettingsModal = lazy(() => import('@/components/pomodoro/NotificationSettingsModal').then(m => ({ default: m.NotificationSettingsModal })))
const AuthModal = lazy(() => import('@/components/auth/AuthModal').then(m => ({ default: m.AuthModal })))
const ChangePasswordModal = lazy(() => import('@/components/auth/ChangePasswordModal').then(m => ({ default: m.ChangePasswordModal })))
const CosmicRaceTrackModal = lazy(() => import('@/components/race/CosmicRaceTrackModal').then(m => ({ default: m.CosmicRaceTrackModal })))
const StudySquadModal = lazy(() => import('@/components/squads/StudySquadModal').then(m => ({ default: m.StudySquadModal })))
const CheerCelebrationModal = lazy(() => import('@/components/race/CheerCelebrationModal').then(m => ({ default: m.CheerCelebrationModal })))
const CheerHistoryModal = lazy(() => import('@/components/race/CheerHistoryModal').then(m => ({ default: m.CheerHistoryModal })))
const DonateModal = lazy(() => import('@/components/common/DonateModal').then(m => ({ default: m.DonateModal })))
const FeedbackModal = lazy(() => import('@/components/common/FeedbackModal').then(m => ({ default: m.FeedbackModal })))
const ZenDeskClockModal = lazy(() => import('@/components/pomodoro/ZenDeskClockModal').then(m => ({ default: m.ZenDeskClockModal })))
const ShareableAchievementModal = lazy(() => import('@/components/pomodoro/ShareableAchievementModal').then(m => ({ default: m.ShareableAchievementModal })))
const DeadlineCalendarModal = lazy(() => import('@/components/pomodoro/DeadlineCalendarModal').then(m => ({ default: m.DeadlineCalendarModal })))
import { DeadlineAlertBanner } from '@/components/pomodoro/DeadlineAlertBanner'
import { DeadlineHomeSection } from '@/components/pomodoro/DeadlineHomeSection'
const FinancialJarsCard = lazy(() => import('@/components/pomodoro/FinancialJarsCard').then(m => ({ default: m.FinancialJarsCard })))
const DailyCashflowTab = lazy(() => import('@/components/pomodoro/DailyCashflowTab').then(m => ({ default: m.DailyCashflowTab })))
const MobileTodayFlatView = lazy(() => import('@/components/pomodoro/MobileTodayFlatView').then(m => ({ default: m.MobileTodayFlatView })))
import { MobileBottomNav, type MobilePrimarySection } from '@/components/pomodoro/MobileBottomNav'
import { MobileQuickActionSheet } from '@/components/pomodoro/MobileQuickActionSheet'
import { FinanceScheduleHubCard } from '@/components/pomodoro/FinanceScheduleHubCard'
const FinanceScheduleHubModal = lazy(() => import('@/components/pomodoro/FinanceScheduleHubModal').then(m => ({ default: m.FinanceScheduleHubModal })))
import type { HubTab } from '@/components/pomodoro/FinanceScheduleHubModal'
import { buildDeadlinesPayload, type DeadlinesResponse } from '@/utils/deadlineUtils'

type TimerMode = 'pomodoro' | 'shortBreak' | 'longBreak'

const DEFAULT_SETTINGS: PomodoroSettings = {
  focusMinutes: 25,
  shortBreakMinutes: 5,
  longBreakMinutes: 15,
  longBreakInterval: 4,
  autoStartBreaks: false,
  autoStartPomodoro: false,
  alarmSound: 'bell',
  alarmVolume: 0.6,
  ambientVolume: 0.6,
}

const THEME_COLORS: Record<TimerMode, { bg: string; buttonText: string }> = {
  pomodoro: { bg: '#BA4949', buttonText: 'text-[#BA4949]' },
  shortBreak: { bg: '#38858A', buttonText: 'text-[#38858A]' },
  longBreak: { bg: '#397097', buttonText: 'text-[#397097]' },
}

const POMO_PRESETS = [15, 25, 30, 45, 60, 90]
const SHORT_BREAK_PRESETS = [3, 5, 10, 15]
const LONG_BREAK_PRESETS = [10, 15, 20, 30]

type MainFlatTab =
  | 'cashflow'
  | 'today'
  | 'jars'
  | 'goals'
  | 'matrix'
  | 'galaxy'
  | 'timewarp'
  | 'srs'
  | 'logs'
  | 'stats'

function GuestFeatureLockCard({
  tab,
  onOpenAuth,
}: {
  tab: MainFlatTab
  onOpenAuth: () => void
}) {
  const tabInfo: Record<
    string,
    { title: string; desc: string; icon: React.ReactNode; color: string }
  > = {
    cashflow: {
      title: 'Mở Khóa Sổ Ví Thu – Chi Minh Bạch',
      desc: 'Theo dõi Số Tiền Hiện Có, sao kê số dư sau từng giao dịch kiểu App Ngân hàng và tự động đồng bộ 2 chiều với Bot AI Telegram.',
      icon: <Wallet className="w-7 h-7 text-emerald-400" />,
      color: 'from-emerald-500/20 to-teal-500/10 border-emerald-500/30',
    },
    today: {
      title: 'Mở Khóa Lịch Học, Điểm Danh & Việc Hôm Nay',
      desc: 'Xem và thao tác 1 chạm toàn bộ Lịch học, Ca chạy và Việc cần làm trong ngày trên một màn hình phẳng duy nhất.',
      icon: <Calendar className="w-7 h-7 text-sky-400" />,
      color: 'from-sky-500/20 to-blue-500/10 border-sky-500/30',
    },
    jars: {
      title: 'Mở Khóa Hũ Tiết Kiệm & Lịch Ca Chạy Mục Tiêu',
      desc: 'Chia mục tiêu lớn thành các mục tiêu con dễ đạt và lên lịch ca chạy kiếm tiền theo mục đích từng ngày.',
      icon: <Coins className="w-7 h-7 text-amber-400" />,
      color: 'from-amber-500/20 to-orange-500/10 border-amber-500/30',
    },
    goals: {
      title: 'Mở Khóa Quản Lý Mục Tiêu 1000 Giờ',
      desc: 'Tạo các môn học, kỹ năng cần chinh phục, đo lường từng giờ học tập trung và thắp sáng chòm sao thiên hà của riêng bạn.',
      icon: <Target className="w-7 h-7 text-cyan-400" />,
      color: 'from-cyan-500/20 to-blue-500/10 border-cyan-500/30',
    },
    matrix: {
      title: 'Mở Khóa Ma Trận 4 Ô Eisenhower',
      desc: 'Lên kế hoạch việc ngày thông minh theo mức độ Khẩn Cấp & Quan Trọng, tích hợp ghi chú phản tư cá nhân.',
      icon: <LayoutGrid className="w-7 h-7 text-amber-400" />,
      color: 'from-amber-500/20 to-rose-500/10 border-amber-500/30',
    },
    galaxy: {
      title: 'Mở Khóa Thiên Hà Tri Thức & Chòm Sao',
      desc: 'Xây dựng hệ mặt trời kiến thức của riêng bạn, biến mỗi giờ học thành một tinh cầu phát sáng rực rỡ.',
      icon: <Orbit className="w-7 h-7 text-purple-400" />,
      color: 'from-purple-500/20 to-indigo-500/10 border-purple-500/30',
    },
    timewarp: {
      title: 'Mở Khóa Hòm Thư Gửi Tương Lai',
      desc: 'Gửi những lá thư động viên đến chính bạn khi đạt các cột mốc 10h, 50h, 100h, 500h và 1000h tập trung.',
      icon: <Mail className="w-7 h-7 text-rose-400" />,
      color: 'from-rose-500/20 to-pink-500/10 border-rose-500/30',
    },
    logs: {
      title: 'Mở Khóa Lịch Sử Phiên Học Pomodoro',
      desc: 'Lưu vết tự động từng buổi học, thời gian, chủ đề và nhật ký tiến bộ xuyên suốt hành trình.',
      icon: <BookOpen className="w-7 h-7 text-emerald-400" />,
      color: 'from-emerald-500/20 to-teal-500/10 border-emerald-500/30',
    },
    stats: {
      title: 'Mở Khóa Biểu Đồ & Báo Cáo Thống Kê',
      desc: 'Theo dõi tổng số giờ học tuần, tháng, tỷ lệ tập trung cao điểm và chuỗi ngày rèn luyện liên tục.',
      icon: <BarChart3 className="w-7 h-7 text-yellow-400" />,
      color: 'from-yellow-500/20 to-amber-500/10 border-yellow-500/30',
    },
  }

  const current = tabInfo[tab] || tabInfo.goals

  return (
    <div className={`mt-6 bg-gradient-to-b ${current.color} bg-[#0c101a] border rounded-3xl p-6 sm:p-8 text-center shadow-2xl relative overflow-hidden animate-in fade-in duration-300`}>
      <div className="absolute top-0 right-1/4 w-72 h-72 bg-amber-500/10 rounded-full blur-3xl pointer-events-none" />
      <div className="absolute bottom-0 left-1/4 w-72 h-72 bg-cyan-500/10 rounded-full blur-3xl pointer-events-none" />

      <div className="relative z-10 max-w-lg mx-auto space-y-4">
        <div className="w-14 h-14 mx-auto rounded-2xl bg-black/50 border border-white/20 flex items-center justify-center shadow-lg">
          {current.icon}
        </div>

        <div>
          <span className="text-[10px] font-bold uppercase tracking-wider px-2.5 py-1 rounded-full bg-amber-400/20 text-amber-300 border border-amber-400/30 inline-block mb-2">
            🔒 Tính Năng Dành Cho Thành Viên
          </span>
          <h3 className="text-lg sm:text-xl font-black text-white tracking-tight">
            {current.title}
          </h3>
          <p className="text-xs text-slate-300 mt-1 leading-relaxed">
            {current.desc}
          </p>
        </div>

        <div className="pt-2">
          <button
            onClick={onOpenAuth}
            className="w-full sm:w-auto px-7 py-2.5 rounded-2xl bg-gradient-to-r from-amber-400 via-amber-300 to-yellow-400 hover:from-amber-300 hover:to-yellow-300 text-black font-black text-xs sm:text-sm transition active:scale-95 shadow-xl shadow-amber-400/20 flex items-center justify-center gap-2 mx-auto"
          >
            <Rocket className="w-4 h-4 text-black" />
            <span>Tạo Tài Khoản / Đăng Nhập Miễn Phí</span>
          </button>
          <p className="text-[10px] text-white/50 mt-2">
            ⚡ Chỉ mất 10 giây để nhận Siêu Xe Đua riêng và bắt đầu so tài cùng bạn bè!
          </p>
        </div>
      </div>
    </div>
  )
}

const GoalCardItem = React.memo(function GoalCardItem({
  goal,
  onRecordHours,
  onEditGoal,
  onToggleComplete,
}: {
  goal: StudyGoal
  onRecordHours: (id: number) => void
  onEditGoal: (g: StudyGoal) => void
  onToggleComplete: (g: StudyGoal) => void
}) {
  return (
    <div className="bg-black/35 backdrop-blur-xl border border-white/20 rounded-2xl p-4 transition hover:border-white/40">
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1">
          <div className="flex items-center gap-2">
            <span
              className="w-3 h-3 rounded-full flex-shrink-0"
              style={{ backgroundColor: goal.color || '#E24A4A' }}
            />
            <h3 className="font-semibold text-base text-white">{goal.title}</h3>
            {goal.is_completed && (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 bg-yellow-400 text-black text-[10px] font-bold rounded-full">
                <Trophy className="w-3 h-3" /> DONE
              </span>
            )}
          </div>
          {goal.notes && <p className="text-xs text-white/70 mt-1">{goal.notes}</p>}
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation()
              onToggleComplete(goal)
            }}
            className={`p-2 sm:p-1.5 min-h-[36px] min-w-[36px] flex items-center justify-center active:scale-95 rounded-xl text-xs gap-1 transition cursor-pointer ${
              goal.is_completed
                ? 'bg-amber-400/20 text-amber-200 hover:bg-amber-400/30 border border-amber-400/30'
                : 'bg-emerald-500/20 text-emerald-200 hover:bg-emerald-500/30 border border-emerald-400/30'
            }`}
            title={goal.is_completed ? 'Mở lại mục tiêu (chưa hoàn thành)' : 'Đánh dấu đã hoàn thành mục tiêu'}
          >
            <CheckCircle className={`w-4 h-4 ${goal.is_completed ? 'text-amber-300' : 'text-emerald-400'}`} />
            <span className="hidden sm:inline">{goal.is_completed ? 'Mở lại' : 'Hoàn thành'}</span>
          </button>
          <button
            onClick={() => onRecordHours(goal.id)}
            className="p-2 sm:p-1.5 min-h-[36px] min-w-[36px] flex items-center justify-center text-white/80 hover:text-white bg-white/10 active:scale-95 rounded-xl text-xs gap-1 transition"
            title="Thêm giờ cho mục tiêu này"
          >
            <Plus className="w-4 h-4 text-emerald-400" />
            <span className="hidden sm:inline">Ghi giờ</span>
          </button>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation()
              onEditGoal(goal)
            }}
            className="p-2 sm:p-1.5 min-h-[40px] min-w-[40px] flex items-center justify-center text-white/70 hover:text-white active:scale-95 rounded-xl hover:bg-white/10 transition touch-manipulation cursor-pointer"
            title="Chỉnh sửa mục tiêu"
          >
            <Edit2 className="w-4 h-4 text-sky-300" />
          </button>
        </div>
      </div>

      {/* Progress bar */}
      <div className="mt-3">
        <div className="flex justify-between text-xs text-white/80 mb-1">
          <span>
            {goal.current_hours} / {goal.target_hours} giờ
          </span>
          <span className="font-semibold">{goal.progress_percent}%</span>
        </div>
        <div className="w-full bg-black/40 rounded-full h-2.5 overflow-hidden border border-white/10">
          <div
            className={`h-full rounded-full transition-all duration-300 ${
              goal.is_completed
                ? 'bg-gradient-to-r from-yellow-400 to-amber-500'
                : 'bg-white'
            }`}
            style={{ width: `${Math.min(100, goal.progress_percent)}%` }}
          />
        </div>
        <div className="mt-1 text-[11px] text-white/60 text-right">
          {goal.is_completed
            ? '🎉 Hoàn thành mục tiêu!'
            : `Còn ${goal.remaining_hours} giờ`}
        </div>
      </div>
    </div>
  )
})

const SessionLogRowItem = React.memo(function SessionLogRowItem({
  session,
  onDeleteSession,
}: {
  session: StudySessionLog
  onDeleteSession: (id: number) => void
}) {
  return (
    <div className="bg-black/35 backdrop-blur-xl border border-white/20 rounded-2xl p-3.5 flex items-start justify-between gap-3 text-xs">
      <div className="space-y-1">
        <div className="flex items-center gap-2">
          <span
            className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
              session.source === 'pomodoro'
                ? 'bg-red-500/30 text-red-200'
                : 'bg-emerald-500/30 text-emerald-200'
            }`}
          >
            {session.source === 'pomodoro' ? '🍅 Pomodoro' : '✍️ Thủ công'}
          </span>
          <span className="font-bold text-white text-sm">
            +{session.duration_minutes} phút ({session.duration_hours}h)
          </span>
          <span className="text-white/60">
            {formatSafeDate(session.session_date, 'dd/MM/yyyy')}
          </span>
        </div>

        {session.goal_title ? (
          <div className="text-white/90 font-medium">
            🎯 Mục tiêu: {session.goal_title}
          </div>
        ) : (
          <div className="text-cyan-300 font-medium">
            ⚡ Học tự do / Môn ngoài mục tiêu lớn
          </div>
        )}

        {session.topic_note && (
          <p className="text-white/80 italic text-[11px] bg-black/40 px-2.5 py-1 rounded-lg">
            "{session.topic_note}"
          </p>
        )}
      </div>

      <button
        onClick={() => onDeleteSession(session.id)}
        className="p-1.5 text-white/40 hover:text-red-300 rounded-lg hover:bg-red-500/20 transition"
        title="Xóa buổi học này"
      >
        <Trash2 className="w-3.5 h-3.5" />
      </button>
    </div>
  )
})

const GoalsPanel = React.memo(function GoalsPanel({
  goals,
  filteredGoals,
  goalFilter,
  setGoalFilter,
  onOpenAddGoal,
  onRecordHours,
  onEditGoal,
  onToggleComplete,
}: {
  goals: StudyGoal[]
  filteredGoals: StudyGoal[]
  goalFilter: 'all' | 'active' | 'completed'
  setGoalFilter: (f: 'all' | 'active' | 'completed') => void
  onOpenAddGoal: () => void
  onRecordHours: (id: number) => void
  onEditGoal: (g: StudyGoal) => void
  onToggleComplete: (g: StudyGoal) => void
}) {
  return (
    <div className="mt-6 space-y-4">
      <div className="flex items-center justify-between">
        {/* Filter pills */}
        <div className="flex items-center gap-1.5 text-xs">
          <button
            onClick={() => setGoalFilter('all')}
            className={`px-2.5 py-1 rounded-lg ${
              goalFilter === 'all' ? 'bg-white/25 text-white font-medium' : 'text-white/70'
            }`}
          >
            Tất cả
          </button>
          <button
            onClick={() => setGoalFilter('active')}
            className={`px-2.5 py-1 rounded-lg ${
              goalFilter === 'active' ? 'bg-white/25 text-white font-medium' : 'text-white/70'
            }`}
          >
            Đang học
          </button>
          <button
            onClick={() => setGoalFilter('completed')}
            className={`px-2.5 py-1 rounded-lg ${
              goalFilter === 'completed'
                ? 'bg-white/25 text-white font-medium'
                : 'text-white/70'
            }`}
          >
            Đã xong ({goals.filter((g) => g.is_completed).length})
          </button>
        </div>

        <button
          onClick={onOpenAddGoal}
          className="text-xs sm:text-sm bg-white/20 hover:bg-white/30 text-white px-3.5 py-2.5 sm:py-1.5 min-h-[42px] sm:min-h-0 rounded-xl font-bold flex items-center justify-center gap-1.5 active:scale-95 transition shadow-sm"
        >
          <Plus className="w-4 h-4 text-emerald-400" /> Thêm mục tiêu
        </button>
      </div>

      {filteredGoals.length === 0 ? (
        <div className="text-center py-8 bg-black/30 rounded-2xl border border-white/10 text-white/70 text-sm">
          Không có mục tiêu nào trong bộ lọc này.
        </div>
      ) : (
        filteredGoals.map((g) => (
          <GoalCardItem
            key={g.id}
            goal={g}
            onRecordHours={onRecordHours}
            onEditGoal={onEditGoal}
            onToggleComplete={onToggleComplete}
          />
        ))
      )}
    </div>
  )
})

const LogsPanel = React.memo(function LogsPanel({
  sessions,
  onOpenManualModal,
  onDeleteSession,
}: {
  sessions: StudySessionLog[]
  onOpenManualModal: () => void
  onDeleteSession: (id: number) => void
}) {
  return (
    <div className="mt-6 space-y-3">
      <div className="flex items-center justify-between text-xs text-white/80">
        <span>Lịch sử các buổi học (gần nhất)</span>
        <button
          onClick={onOpenManualModal}
          className="text-white hover:underline flex items-center gap-1"
        >
          <Plus className="w-3.5 h-3.5" /> Thêm buổi học offline
        </button>
      </div>

      {sessions.length === 0 ? (
        <div className="text-center py-8 bg-black/30 rounded-2xl border border-white/10 text-white/70 text-sm">
          Chưa có buổi học nào được ghi lại.
        </div>
      ) : (
        sessions.map((s) => (
          <SessionLogRowItem
            key={s.id}
            session={s}
            onDeleteSession={onDeleteSession}
          />
        ))
      )}
    </div>
  )
})

const StatsPanel = React.memo(function StatsPanel({
  stats,
}: {
  stats: FocusStats | null
}) {
  return (
    <div className="mt-6 space-y-5">
      {/* 4 Summary Cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <div className="bg-black/35 backdrop-blur-xl border border-white/20 rounded-2xl p-3 text-center">
          <span className="text-[11px] text-white/70">Hôm nay</span>
          <p className="text-xl font-bold text-white mt-1">
            {stats?.today_hours || 0} <span className="text-xs font-normal">giờ</span>
          </p>
        </div>
        <div className="bg-black/35 backdrop-blur-xl border border-white/20 rounded-2xl p-3 text-center">
          <span className="text-[11px] text-white/70">Tuần này</span>
          <p className="text-xl font-bold text-white mt-1">
            {stats?.week_hours || 0} <span className="text-xs font-normal">giờ</span>
          </p>
        </div>
        <div className="bg-black/35 backdrop-blur-xl border border-white/20 rounded-2xl p-3 text-center">
          <span className="text-[11px] text-white/70">Tổng giờ</span>
          <p className="text-xl font-bold text-white mt-1">
            {stats?.total_hours || 0} <span className="text-xs font-normal">giờ</span>
          </p>
        </div>
        <div className="bg-black/35 backdrop-blur-xl border border-white/20 rounded-2xl p-3 text-center">
          <span className="text-[11px] text-white/70">Phiên Pomodoro</span>
          <p className="text-xl font-bold text-white mt-1">
            {stats?.pomodoro_sessions || 0}
          </p>
        </div>
      </div>

      {/* Recharts 7-Day Chart (Lazy-Loaded) */}
      <Suspense fallback={<div className="h-44 w-full bg-white/5 rounded-2xl animate-pulse" />}>
        <PomodoroStatsChart stats={stats} />
      </Suspense>
    </div>
  )
})

// ── TIMER SIDE-EFFECTS (document title + Picture-in-Picture) ──
// Small leaf component that subscribes to the countdown store: the giant
// PomodoroApp page no longer re-renders every tick — only this does.
interface TimerHeadSyncProps {
  mode: TimerMode
  goals: StudyGoal[]
  selectedGoalId: number | null
  isFreeStudyMode?: boolean
  settings: PomodoroSettings
  sessionNote: string
  isRunning: boolean
}

const TimerHeadSync: React.FC<TimerHeadSyncProps> = ({
  mode,
  goals,
  selectedGoalId,
  isFreeStudyMode = false,
  settings,
  sessionNote,
  isRunning,
}) => {
  const timeLeft = useTimeLeft()

  // Update browser document title
  useEffect(() => {
    const mins = Math.floor(timeLeft / 60)
    const secs = timeLeft % 60
    const timeStr = `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`

    const activeGoal = isFreeStudyMode ? undefined : goals.find((g) => g.id === selectedGoalId)
    const goalTitle = isFreeStudyMode
      ? (sessionNote.trim() || 'Học tự do')
      : activeGoal
      ? activeGoal.title
      : 'Học tập'
    const modeLabel = mode === 'pomodoro' ? 'Pomodoro' : 'Nghỉ ngơi'

    document.title = `${timeStr} - ${goalTitle} (${modeLabel})`
  }, [timeLeft, mode, goals, selectedGoalId, isFreeStudyMode, sessionNote])

  // Sync Picture-in-Picture Floating Window
  useEffect(() => {
    if (pipTimerManager.isActive()) {
      const mins = Math.floor(timeLeft / 60)
      const secs = timeLeft % 60
      const timeStr = `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
      const activeGoal = isFreeStudyMode ? undefined : goals.find((g) => g.id === selectedGoalId)
      const goalTitle = isFreeStudyMode
        ? (sessionNote.trim() || 'Học tự do')
        : activeGoal
        ? activeGoal.title
        : 'Học tập'
      const totalSecs = (mode === 'pomodoro' ? settings.focusMinutes : mode === 'shortBreak' ? settings.shortBreakMinutes : settings.longBreakMinutes) * 60
      const progressPercent = totalSecs > 0 ? ((totalSecs - timeLeft) / totalSecs) * 100 : 0

      pipTimerManager.update({
        timeStr,
        progressPercent,
        modeLabel: mode === 'pomodoro' ? 'Pomodoro' : mode === 'shortBreak' ? 'Nghỉ ngắn' : 'Nghỉ dài',
        topicNote: sessionNote || goalTitle || 'Tập trung học tập',
        isRunning,
      })
    }
  }, [timeLeft, mode, isRunning, goals, selectedGoalId, isFreeStudyMode, sessionNote, settings])

  return null
}

const MiniMobileTimerPill: React.FC<{
  isRunning: boolean
  activeGoalTitle?: string
  onToggleStartPause: () => void
  onBackToPomodoro: () => void
}> = ({ isRunning, activeGoalTitle, onToggleStartPause, onBackToPomodoro }) => {
  const timeLeft = useTimeLeft()
  const mins = Math.floor(timeLeft / 60)
  const secs = timeLeft % 60
  const timeStr = `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`

  return (
    <div className="mb-3 rounded-2xl bg-black/80 backdrop-blur-xl border border-white/15 px-3.5 py-2 flex items-center justify-between gap-2 shadow-lg">
      <button
        type="button"
        onClick={onBackToPomodoro}
        className="flex items-center gap-2 min-w-0 text-left cursor-pointer"
      >
        <TimerIcon className={`w-4 h-4 shrink-0 ${isRunning ? 'text-emerald-400 animate-pulse' : 'text-cyan-300'}`} />
        <span className="font-mono font-black text-sm text-white">{timeStr}</span>
        <span className="text-xs text-white/70 truncate">
          • {activeGoalTitle || 'Quay lại Pomodoro'}
        </span>
      </button>
      <div className="flex items-center gap-1.5 shrink-0">
        <button
          type="button"
          onClick={onToggleStartPause}
          className={`px-2.5 py-1 rounded-xl text-xs font-extrabold flex items-center gap-1 cursor-pointer ${
            isRunning ? 'bg-amber-400 text-slate-950' : 'bg-emerald-500 text-slate-950'
          }`}
        >
          {isRunning ? <Pause className="w-3 h-3" /> : <Play className="w-3 h-3" />}
          <span>{isRunning ? 'Dừng' : 'Chạy'}</span>
        </button>
        <button
          type="button"
          onClick={onBackToPomodoro}
          className="px-2.5 py-1 rounded-xl bg-white/10 text-xs font-bold text-cyan-300 cursor-pointer"
        >
          Mở giờ
        </button>
      </div>
    </div>
  )
}

export default function PomodoroApp() {
  const navigate = useNavigate()
  // ── Settings ──
  const [settings, setSettings] = useState<PomodoroSettings>(() => {
    try {
      const saved = localStorage.getItem('pomodoro_settings')
      if (saved) {
        return { ...DEFAULT_SETTINGS, ...JSON.parse(saved) }
      }
      return DEFAULT_SETTINGS
    } catch {
      return DEFAULT_SETTINGS
    }
  })
  const settingsRef = useRef<PomodoroSettings>(settings)
  settingsRef.current = settings

  // ── Background Configuration (Synchronized with Mood & Ambient) ──
  const [bgConfig, setBgConfig] = useState<BackgroundConfig>(() => {
    try {
      const saved = localStorage.getItem('pomodoro_bg_theme')
      if (saved) {
        const parsed = JSON.parse(saved)
        if (parsed.id) return parsed
      }
      return PRESET_THEMES[0] // 🌧️ Mưa rơi bên khung cửa
    } catch {
      return PRESET_THEMES[0]
    }
  })

  // ── State ──
  const [mode, setMode] = useState<TimerMode>('pomodoro')
  const modeRef = useRef<TimerMode>(mode)
  modeRef.current = mode

  // Countdown lives in an external store (timerStore) so each tick only
  // re-renders components that display the time — not this whole page.
  const timeLeftInitRef = useRef(false)
  if (!timeLeftInitRef.current) {
    timeLeftInitRef.current = true
    setTimeLeft(settings.focusMinutes * 60)
  }

  const [isRunning, setIsRunning] = useState<boolean>(false)
  const isRunningRef = useRef<boolean>(isRunning)
  useEffect(() => {
    isRunningRef.current = isRunning
  }, [isRunning])
  const [sessionCount, setSessionCount] = useState<number>(1)
  const [activeTab, setActiveTab] = useState<MainFlatTab>('goals')
  const [mobileSection, setMobileSection] = useState<MobilePrimarySection>('pomodoro')
  const [jarsInitialTab, setJarsInitialTab] = useState<'goals' | 'shifts' | 'daily'>('goals')
  const [isQuickActionOpen, setIsQuickActionOpen] = useState<boolean>(false)
  const flatTabsAnchorRef = useRef<HTMLDivElement | null>(null)

  // Ambient sound
  const [ambientSound, setAmbientSound] = useState<'none' | 'rain' | 'waves' | 'ticking' | 'fire' | 'binaural' | 'lofi'>('none')

  // PWA Install hook
  const { canInstall, installPWA } = usePWAInstall()

  // Zen Desk Clock & Floating PiP state
  const [isZenClockOpen, setIsZenClockOpen] = useState<boolean>(false)
  const [isPipActive, setIsPipActive] = useState<boolean>(false)
  const [isShareModalOpen, setIsShareModalOpen] = useState<boolean>(false)
  const [isProfileMenuOpen, setIsProfileMenuOpen] = useState<boolean>(false)
  const profileMenuRef = useRef<HTMLDivElement | null>(null)

  // Modals
  const [isManualModalOpen, setIsManualModalOpen] = useState<boolean>(false)
  const [isGoalModalOpen, setIsGoalModalOpen] = useState<boolean>(false)
  const [isSettingsModalOpen, setIsSettingsModalOpen] = useState<boolean>(false)
  const [isBgPickerOpen, setIsBgPickerOpen] = useState<boolean>(false)
  const [isRewardShopOpen, setIsRewardShopOpen] = useState<boolean>(false)
  const [isTimeCapsuleOpen, setIsTimeCapsuleOpen] = useState<boolean>(false)
  const [isNotificationModalOpen, setIsNotificationModalOpen] = useState<boolean>(false)
  const [isAuthModalOpen, setIsAuthModalOpen] = useState<boolean>(false)
  const [isRaceModalOpen, setIsRaceModalOpen] = useState<boolean>(false)
  const [isDonateModalOpen, setIsDonateModalOpen] = useState<boolean>(false)
  const [isFeedbackModalOpen, setIsFeedbackModalOpen] = useState<boolean>(false)
  const [isChangePasswordOpen, setIsChangePasswordOpen] = useState<boolean>(false)
  const [currentUser, setCurrentUser] = useState<UserProfile | null>(() => authService.getCurrentUser())
  const currentUserRef = useRef<UserProfile | null>(currentUser)
  currentUserRef.current = currentUser

  const [goalToEdit, setGoalToEdit] = useState<StudyGoal | null>(null)

  // Cheer Delivery & Anti-Double-Click state
  const [unreadCheers, setUnreadCheers] = useState<CheerItem[]>([])
  const [isCheerModalOpen, setIsCheerModalOpen] = useState<boolean>(false)
  const [isCheerHistoryModalOpen, setIsCheerHistoryModalOpen] = useState<boolean>(false)
  const [isSquadsModalOpen, setIsSquadsModalOpen] = useState<boolean>(false)
  const [isDeadlineModalOpen, setIsDeadlineModalOpen] = useState<boolean>(false)
  const [isHubModalOpen, setIsHubModalOpen] = useState<boolean>(false)
  const [hubInitialTab, setHubInitialTab] = useState<HubTab>('schedule')
  const [isTimerToggling, setIsTimerToggling] = useState<boolean>(false)
  const [isSavingEarly, setIsSavingEarly] = useState<boolean>(false)
  const isSavingEarlyRef = useRef<boolean>(false)
  isSavingEarlyRef.current = isSavingEarly

  // ── Data via React Query ──
  // Instant paint from localStorage snapshot + background revalidation.
  // Cache survives navigation (gcTime) and is deduped/invalidated centrally.
  const focusKey = currentUser?.id ?? null
  const liveSyncInterval = import.meta.env.MODE === 'test' ? false : 15000
  const goalsQuery = useQuery({
    queryKey: ['focus', focusKey, 'goals'],
    queryFn: () => focusService.getGoals(),
    enabled: !!currentUser,
    initialData: () => focusService.getCachedGoals(),
    initialDataUpdatedAt: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
    refetchInterval: liveSyncInterval,
  })
  const sessionsQuery = useQuery({
    queryKey: ['focus', focusKey, 'sessions'],
    queryFn: () => focusService.getSessions({ limit: 50 }),
    enabled: !!currentUser,
    initialData: () => focusService.getCachedSessions(),
    initialDataUpdatedAt: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
    refetchInterval: liveSyncInterval,
  })
  const statsQuery = useQuery<FocusStats | null>({
    queryKey: ['focus', focusKey, 'stats'],
    queryFn: () => focusService.getStats(),
    enabled: !!currentUser,
    initialData: () => focusService.getCachedStats(),
    initialDataUpdatedAt: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: true,
    refetchInterval: liveSyncInterval,
  })
  const rewardsQuery = useQuery({
    queryKey: ['focus', focusKey, 'rewards'],
    queryFn: () => focusService.getRewards(),
    enabled: !!currentUser,
  })
  const matrixQuery = useQuery({
    queryKey: ['focus', focusKey, 'matrix'],
    queryFn: () => focusService.getMatrixTasks(),
    enabled: !!currentUser,
    refetchOnWindowFocus: true,
    refetchInterval: liveSyncInterval,
  })
  const deadlinesQuery = useQuery<DeadlinesResponse>({
    queryKey: ['focus', focusKey, 'deadlines'],
    queryFn: () => focusService.getDeadlines(),
    enabled: !!currentUser,
    refetchOnWindowFocus: true,
    refetchInterval: liveSyncInterval,
  })
  const schoolSchedulesQuery = useQuery({
    queryKey: ['focus', focusKey, 'school-schedules'],
    queryFn: () =>
      typeof focusService.getSchoolSchedules === 'function'
        ? focusService.getSchoolSchedules()
        : Promise.resolve([]),
    enabled: !!currentUser,
    staleTime: 60000,
  })

  const goals = useMemo<StudyGoal[]>(() => goalsQuery.data ?? [], [goalsQuery.data])
  const matrixTasks = useMemo(() => matrixQuery.data ?? [], [matrixQuery.data])
  const clientDeadlines = useMemo(
    () => buildDeadlinesPayload(goals, matrixTasks),
    [goals, matrixTasks]
  )
  const deadlinesData = useMemo<DeadlinesResponse>(() => {
    if (deadlinesQuery.data && !deadlinesQuery.data.fallback) {
      return deadlinesQuery.data
    }
    return clientDeadlines
  }, [deadlinesQuery.data, clientDeadlines])
  const deadlineSummary = currentUser ? deadlinesData.summary : null
  const goalsRef = useRef<StudyGoal[]>(goals)
  goalsRef.current = goals

  const [selectedGoalId, setSelectedGoalId] = useState<number | null>(() => {
    const cached = focusService.getCachedGoals()
    return cached.length > 0 ? cached[0].id : null
  })
  const selectedGoalIdRef = useRef<number | null>(selectedGoalId)
  selectedGoalIdRef.current = selectedGoalId

  const [isFreeStudyMode, setIsFreeStudyMode] = useState<boolean>(false)
  const isFreeStudyModeRef = useRef<boolean>(isFreeStudyMode)
  isFreeStudyModeRef.current = isFreeStudyMode

  const [sessionNote, setSessionNote] = useState<string>('')
  const sessionNoteRef = useRef<string>(sessionNote)
  sessionNoteRef.current = sessionNote

  const sessions = useMemo<StudySessionLog[]>(() => sessionsQuery.data ?? [], [sessionsQuery.data])
  const schoolSubjectSuggestions = useMemo<string[]>(() => {
    const set = new Set<string>()
    const rawSchedules = schoolSchedulesQuery.data
    if (Array.isArray(rawSchedules)) {
      for (const item of rawSchedules) {
        const name = item?.course_name?.trim()
        if (name) set.add(name)
      }
    }
    for (const s of sessions) {
      if (!s.goal_id && s.topic_note) {
        const cleaned = s.topic_note.replace(/^⚡\s*(Học tự do:\s*)?/i, '').trim()
        if (cleaned && cleaned !== 'Phiên học tự do' && cleaned !== 'Phiên học Pomodoro') {
          set.add(cleaned)
        }
      }
    }
    return Array.from(set).slice(0, 8)
  }, [schoolSchedulesQuery.data, sessions])
  const stats = useMemo<FocusStats | null>(() => statsQuery.data ?? null, [statsQuery.data])
  const availablePearls = rewardsQuery.data?.balance.available_pearls ?? 0
  const [goalFilter, setGoalFilter] = useState<'all' | 'active' | 'completed'>('all')

  // Celebration state
  const [showCelebration, setShowCelebration] = useState<{ title: string; hours: number } | null>(null)

  // Timer Ref
  const timerRef = useRef<number | null>(null)
  const endTimeRef = useRef<number | null>(null)

  // Automatically open StudySquadModal when visiting /squads route
  useEffect(() => {
    if (window.location.pathname === '/squads') {
      setIsSquadsModalOpen(true)
    }
  }, [])

  // ── Load Data ──
  // After any mutation: invalidate the React Query caches so all views refetch.
  const refreshProfile = useCallback(() => {
    // Tự động làm mới profile người dùng nếu các trường (streak, level, exp, coins) thật sự thay đổi
    authService.getMe().then((u) => {
      setCurrentUser((prev) => {
        if (!prev || prev.id !== u.id || prev.streak !== u.streak || prev.level !== u.level || prev.exp !== u.exp || prev.coins !== u.coins) {
          return u
        }
        return prev
      })
    }).catch(() => {})
  }, [])

  const focusUserIdRef = useRef<number | undefined>(currentUser?.id)
  focusUserIdRef.current = currentUser?.id

  const loadData = useCallback(async () => {
    const uid = focusUserIdRef.current
    if (uid !== undefined) {
      await queryClient.invalidateQueries({ queryKey: ['focus', uid] })
    } else {
      await queryClient.invalidateQueries({ queryKey: ['focus'] })
    }

    // Kích hoạt ngầm kiểm tra rollover tự động và nạp sẵn cache ma trận cho hôm nay
    focusService.getMatrixTasks().catch(() => {})

    refreshProfile()
  }, [refreshProfile])

  // Tự động chọn mục tiêu theo dữ liệu mới nhất (giữ lựa chọn hiện tại nếu còn hợp lệ)
  const goalsData = goalsQuery.data
  useEffect(() => {
    if (goalsData === undefined) return
    if (goalsData.length > 0) {
      setSelectedGoalId((prev) => {
        if (prev !== null && goalsData.some((g) => g.id === prev)) {
          return prev
        }
        return goalsData[0].id
      })
    } else {
      setSelectedGoalId(null)
    }
  }, [goalsData])

  useEffect(() => {
    if (!currentUser) return
    focusService.syncPendingSessions().catch(() => {})
    queryClient.invalidateQueries({ queryKey: ['focus', currentUser.id] })
    // Nạp sẵn cache ma trận (rollover) + làm mới profile sau khi đăng nhập
    focusService.getMatrixTasks().catch(() => {})
    refreshProfile()
  }, [currentUser?.id, refreshProfile])

  // Track visit for analytics
  useEffect(() => {
    trackVisit()
  }, [])

  // Close profile menu on click outside
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (profileMenuRef.current && !profileMenuRef.current.contains(e.target as Node)) {
        setIsProfileMenuOpen(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    return () => document.removeEventListener('mousedown', handleClickOutside)
  }, [])

  // Scheduled background notifications check (Golden hours & inactivity)
  useEffect(() => {
    const reminderInterval = setInterval(() => {
      if (document.hidden) return
      notificationManager.checkScheduledReminders()
    }, 30 * 1000)
    return () => clearInterval(reminderInterval)
  }, [])

  // Check auth session & listen for session expiration
  useEffect(() => {
    if (authService.getToken()) {
      authService
        .getMe()
        .then(setCurrentUser)
        .catch(() => {
          authService.logout()
          setCurrentUser(null)
        })
    }

    const handleAuthExpired = () => {
      if (isExplicitLogoutRef.current) return
      setCurrentUser(null)
      toast.error('Phiên đăng nhập đã hết hạn hoặc không còn tồn tại. Vui lòng đăng nhập lại!')
    }

    window.addEventListener('pomodoro_auth_expired', handleAuthExpired)
    return () => window.removeEventListener('pomodoro_auth_expired', handleAuthExpired)
  }, [])

  // Check unread cheers from admin/friends & periodic poll
  useEffect(() => {
    if (!currentUser) {
      setUnreadCheers([])
      return
    }

    const fetchUnread = () => {
      raceService
        .getUnreadCheers()
        .then((res) => {
          if (res && Array.isArray(res.cheers)) {
            setUnreadCheers(res.cheers)
          }
        })
        .catch(() => {})
    }

    fetchUnread()
    const interval = setInterval(() => {
      if (!document.hidden) fetchUnread()
    }, 45 * 1000)
    const handleActive = () => fetchUnread()
    window.addEventListener('focus', handleActive)
    document.addEventListener('visibilitychange', handleActive)

    return () => {
      clearInterval(interval)
      window.removeEventListener('focus', handleActive)
      document.removeEventListener('visibilitychange', handleActive)
    }
  }, [currentUser?.id])

  const handleAcknowledgeAllCheers = async () => {
    try {
      await raceService.markAllCheersAsRead()
      setUnreadCheers([])
      setIsCheerModalOpen(false)
      toast.success('Đã tiếp nhận toàn bộ năng lượng cổ vũ! Chúc bạn học tốt! 🔥')
    } catch {
      setIsCheerModalOpen(false)
    }
  }

  const isExplicitLogoutRef = useRef(false)
  const handleLogout = () => {
    isExplicitLogoutRef.current = true
    authService.logout()
    setCurrentUser(null)
    toast.info('Đã đăng xuất tài khoản')
    loadData()
    setTimeout(() => {
      isExplicitLogoutRef.current = false
    }, 1500)
  }

  // Save settings
  const handleSaveSettings = (newSettings: PomodoroSettings, showToast = false) => {
    setSettings(newSettings)
    settingsRef.current = newSettings
    localStorage.setItem('pomodoro_settings', JSON.stringify(newSettings))

    // Update current time if timer is idle
    if (!isRunning) {
      if (mode === 'pomodoro') setTimeLeft(newSettings.focusMinutes * 60)
      if (mode === 'shortBreak') setTimeLeft(newSettings.shortBreakMinutes * 60)
      if (mode === 'longBreak') setTimeLeft(newSettings.longBreakMinutes * 60)
    }
    if (showToast) {
      toast.success('Đã lưu cài đặt')
    }
  }

  // Save background theme and synchronize ambient sound
  const handleSelectBackground = (theme: BackgroundConfig) => {
    setBgConfig(theme)
    localStorage.setItem('pomodoro_bg_theme', JSON.stringify(theme))
    toast.success(`Đã đổi không gian: ${theme.name}`)

    // Sync ambient sound to match theme
    if (theme.id === 'rain' || theme.id === 'waves' || theme.id === 'fire' || theme.id === 'ticking') {
      soundManager.startAmbient(theme.id, settings.ambientVolume || 0.6)
      setAmbientSound(theme.id)
    }
  }

  // ── Quick Study Time Setting ──
  const handleSetStudyTime = useCallback((minutes: number) => {
    if (isRunningRef.current) {
      if (!confirm(`Đồng hồ đang chạy. Bạn có muốn đổi thời gian sang ${minutes} phút và bắt đầu lại?`)) {
        return
      }
      setIsRunning(false)
      endTimeRef.current = null
      if (timerRef.current) clearInterval(timerRef.current)
    }

    setMode((currentMode) => {
      const currentSettings = settingsRef.current
      if (currentMode === 'pomodoro') {
        const updated = { ...currentSettings, focusMinutes: minutes }
        setSettings(updated)
        settingsRef.current = updated
        localStorage.setItem('pomodoro_settings', JSON.stringify(updated))
        setTimeLeft(minutes * 60)
        toast.success(`Đã đặt thời gian học: ${minutes} phút`)
      } else if (currentMode === 'shortBreak') {
        const updated = { ...currentSettings, shortBreakMinutes: minutes }
        setSettings(updated)
        settingsRef.current = updated
        localStorage.setItem('pomodoro_settings', JSON.stringify(updated))
        setTimeLeft(minutes * 60)
        toast.success(`Đã đặt nghỉ ngắn: ${minutes} phút`)
      } else {
        const updated = { ...currentSettings, longBreakMinutes: minutes }
        setSettings(updated)
        settingsRef.current = updated
        localStorage.setItem('pomodoro_settings', JSON.stringify(updated))
        setTimeLeft(minutes * 60)
        toast.success(`Đã đặt nghỉ dài: ${minutes} phút`)
      }
      return currentMode
    })
  }, [])

  // ── Timer Logic ──
  const switchMode = useCallback((newMode: TimerMode, autoStart = false) => {
    const currentSettings = settingsRef.current
    setMode(newMode)
    let minutes = currentSettings.focusMinutes
    if (newMode === 'shortBreak') minutes = currentSettings.shortBreakMinutes
    if (newMode === 'longBreak') minutes = currentSettings.longBreakMinutes

    const seconds = minutes * 60
    setTimeLeft(seconds)
    setIsRunning(autoStart)

    if (autoStart) {
      endTimeRef.current = Date.now() + seconds * 1000
    } else {
      endTimeRef.current = null
      if (timerRef.current) clearInterval(timerRef.current)
    }
  }, [])

  const lastTimerToggleRef = useRef<number>(0)
  const handleStartPause = useCallback(() => {
    const now = Date.now()
    if (now - lastTimerToggleRef.current < 350) return // Chống nhấp đúp
    lastTimerToggleRef.current = now

    soundManager.playClick()
    if (isRunningRef.current) {
      // Pause
      setIsRunning(false)
      endTimeRef.current = null
      if (timerRef.current) clearInterval(timerRef.current)
    } else {
      // Start
      setIsRunning(true)
      endTimeRef.current = Date.now() + getTimeLeft() * 1000
    }
  }, [])

  const handleSkip = useCallback(() => {
    soundManager.playClick()
    if (!confirm('Bạn có muốn chuyển sang phiên tiếp theo?')) return
    if (onTimerCompleteRef.current) {
      onTimerCompleteRef.current(false)
    }
  }, [])

  const handleFinishEarly = useCallback(async () => {
    if (isSavingEarlyRef.current) return
    const elapsedMinutes = Math.floor((settingsRef.current.focusMinutes * 60 - getTimeLeft()) / 60)
    if (elapsedMinutes < 1) {
      toast.info('Bạn cần tập trung ít nhất 1 phút để ghi nhận phiên học.')
      return
    }
    isSavingEarlyRef.current = true
    setIsSavingEarly(true)
    soundManager.playClick()
    setIsRunning(false)
    endTimeRef.current = null
    if (timerRef.current) clearInterval(timerRef.current)

    try {
      if (onTimerCompleteRef.current) {
        await onTimerCompleteRef.current(true, elapsedMinutes)
      }
    } finally {
      isSavingEarlyRef.current = false
      setIsSavingEarly(false)
    }
  }, [])

  const handleReset = useCallback(() => {
    soundManager.playClick()
    setIsRunning(false)
    endTimeRef.current = null
    if (timerRef.current) clearInterval(timerRef.current)

    setMode((currentMode) => {
      let minutes = settingsRef.current.focusMinutes
      if (currentMode === 'shortBreak') minutes = settingsRef.current.shortBreakMinutes
      if (currentMode === 'longBreak') minutes = settingsRef.current.longBreakMinutes
      setTimeLeft(minutes * 60)
      return currentMode
    })
  }, [])

  const handleOpenZenClock = useCallback(() => setIsZenClockOpen(true), [])
  const handleStopAmbient = useCallback(() => {
    soundManager.stopAmbient()
    setAmbientSound('none')
  }, [])

  // Stable memoized callbacks for modals and panels
  const handleSelectGoal = useCallback((id: number | null) => {
    setIsFreeStudyMode(false)
    setSelectedGoalId(id)
  }, [])
  const handleToggleFreeStudyMode = useCallback((free: boolean) => {
    setIsFreeStudyMode(free)
  }, [])
  const handleOpenManualModal = useCallback(() => setIsManualModalOpen(true), [])
  const handleOpenGoalModal = useCallback(() => {
    setGoalToEdit(null)
    setIsGoalModalOpen(true)
  }, [])
  const handleOpenAuthModal = useCallback(() => setIsAuthModalOpen(true), [])
  const handleOpenRewardShop = useCallback(() => {
    if (!currentUserRef.current) {
      toast.info('Vui lòng đăng nhập để mở Cửa Hàng Đổi Thưởng!')
      setIsAuthModalOpen(true)
      return
    }
    setIsRewardShopOpen(true)
  }, [])
  const handleChangeSessionNote = useCallback((note: string) => setSessionNote(note), [])

  // Stable memoized callbacks to prevent re-rendering memoized children
  const handleOpenDonate = useCallback(() => setIsDonateModalOpen(true), [])
  const handleOpenFeedback = useCallback(() => setIsFeedbackModalOpen(true), [])
  const handleOpenRace = useCallback(() => setIsRaceModalOpen(true), [])
  const handleOpenDeadlineModal = useCallback(() => setIsDeadlineModalOpen(true), [])
  const handleOpenHubModal = useCallback((tab: HubTab = 'schedule') => {
    setHubInitialTab(tab)
    setIsHubModalOpen(true)
  }, [])
  const handleOpenNotificationModal = useCallback(() => setIsNotificationModalOpen(true), [])
  const handleStartPomodoroFromDeadline = useCallback((goalId: number) => {
    setIsFreeStudyMode(false)
    setSelectedGoalId(goalId)
    setMobileSection('pomodoro')
    if (typeof window !== 'undefined') {
      document.getElementById('pomodoro-timer-top')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  }, [])

  const handleStartMatrixPomodoro = useCallback((goalId?: number, taskTitle?: string) => {
    setMobileSection('pomodoro')
    if (goalId) {
      setIsFreeStudyMode(false)
      setSelectedGoalId(goalId)
      const g = goals.find((item) => item.id === goalId)
      if (g) setSessionNote(taskTitle || g.title)
    } else if (taskTitle) {
      setIsFreeStudyMode(true)
      setSessionNote(taskTitle)
    }
    window.scrollTo({ top: 0, behavior: 'smooth' })
    if (!isRunningRef.current) {
      handleStartPause()
    }
    toast.success(`Đang cày Pomodoro: "${taskTitle || 'Mục tiêu'}" 🚀`)
  }, [goals])

  const handleAIBuddyAction = useCallback((actionType: string, target?: string, goalId?: number) => {
    if (actionType === 'start_pomodoro') {
      setMobileSection('pomodoro')
      if (goalId) {
        setIsFreeStudyMode(false)
        setSelectedGoalId(goalId)
        const g = goals.find((item) => item.id === goalId)
        if (g) setSessionNote(g.title)
      }
      window.scrollTo({ top: 0, behavior: 'smooth' })
      if (!isRunningRef.current) {
        handleStartPause()
      }
    } else if (actionType === 'open_matrix' || actionType === 'plan_tomorrow') {
      setMobileSection('pomodoro')
      setActiveTab('matrix')
      window.scrollTo({ top: 400, behavior: 'smooth' })
    } else if (actionType === 'navigate_tab' && target) {
      if (target === 'cashflow' || target === 'today' || target === 'jars') {
        setMobileSection(target)
        setActiveTab(target)
      } else {
        setMobileSection('pomodoro')
        setActiveTab(target as MainFlatTab)
      }
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }
  }, [goals])

  const onTimerCompleteRef = useRef<((recordSession?: boolean, customMinutes?: number) => void) | null>(null)

  // Timer tick
  useEffect(() => {
    if (isRunning) {
      timerRef.current = window.setInterval(() => {
        if (!endTimeRef.current) return
        const remaining = Math.max(0, Math.round((endTimeRef.current - Date.now()) / 1000))
        setTimeLeft(remaining)

        if (remaining <= 0) {
          if (timerRef.current) clearInterval(timerRef.current)
          setIsRunning(false)
          endTimeRef.current = null
          if (onTimerCompleteRef.current) {
            onTimerCompleteRef.current(true)
          }
        }
      }, 500)
    } else {
      if (timerRef.current) clearInterval(timerRef.current)
    }

    return () => {
      if (timerRef.current) clearInterval(timerRef.current)
    }
  }, [isRunning, mode])

  // Cleanup PiP on unmount
  useEffect(() => {
    return () => {
      pipTimerManager.stop()
    }
  }, [])

  // Toggle PiP Floating Window
  const handleTogglePip = useCallback(async () => {
    // Tự động phát hiện điện thoại / mobile: PiP từ canvas stream không được hỗ trợ trên mobile và ném AbortError
    const isMobile = /Android|webOS|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini/i.test(navigator.userAgent)
    if (isMobile) {
      setIsZenClockOpen(true)
      toast.info('📱 Chế độ PiP cửa sổ nổi chỉ hỗ trợ trên Máy tính. Đã tự động bật Đồng hồ để bàn Zen Clock toàn màn hình cho điện thoại của bạn!', { duration: 4500 })
      return
    }

    try {
      const currentSeconds = getTimeLeft()
      const mins = Math.floor(currentSeconds / 60)
      const secs = currentSeconds % 60
      const timeStr = `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
      const activeGoal = goalsRef.current.find((g) => g.id === selectedGoalIdRef.current)
      const goalTitle = activeGoal ? activeGoal.title : 'Học tập'
      const curSettings = settingsRef.current
      const curMode = modeRef.current
      const totalSecs = (curMode === 'pomodoro' ? curSettings.focusMinutes : curMode === 'shortBreak' ? curSettings.shortBreakMinutes : curSettings.longBreakMinutes) * 60
      const progressPercent = totalSecs > 0 ? ((totalSecs - currentSeconds) / totalSecs) * 100 : 0

      const active = await pipTimerManager.togglePip(
        {
          timeStr,
          progressPercent,
          modeLabel: curMode === 'pomodoro' ? 'Pomodoro' : curMode === 'shortBreak' ? 'Nghỉ ngắn' : 'Nghỉ dài',
          topicNote: sessionNoteRef.current || goalTitle || 'Tập trung học tập',
          isRunning: isRunningRef.current,
        },
        () => {
          handleStartPause()
        },
        () => {
          setIsPipActive(false)
        }
      )
      setIsPipActive(active)
      if (active) {
        toast.success('Đã mở cửa sổ nổi ghim trên màn hình! 🖥️')
      } else {
        toast.info('Đã thu hồi cửa sổ nổi')
      }
    } catch (err: any) {
      if (err?.name === 'AbortError' || err?.message?.toLowerCase().includes('aborted') || isMobile) {
        setIsZenClockOpen(true)
        toast.info('📱 Trình duyệt điện thoại đã tự động chuyển sang chế độ Đồng hồ Zen Desk Clock toàn màn hình!', { duration: 4500 })
        return
      }
      toast.error(err.message || 'Không thể mở cửa sổ nổi')
    }
  }, [handleStartPause])

  // Timer complete handler
  const onTimerComplete = async (recordSession = true, customMinutes?: number) => {
    const currentSettings = settingsRef.current
    // Play alarm sound
    if (currentSettings.alarmSound === 'bell') {
      soundManager.playBell(currentSettings.alarmVolume ?? 0.6)
    } else {
      soundManager.playDing(currentSettings.alarmVolume ?? 0.6)
    }

    if (mode === 'pomodoro') {
      // Nếu bật Học tự do (môn ngẫu nhiên ngoài mục tiêu lớn) -> goal_id = null, không cộng dồn vào Mục tiêu lớn
      const isFreeStudy = isFreeStudyModeRef.current
      const effectiveGoalId = isFreeStudy
        ? null
        : (selectedGoalId || activeGoal?.id || (goals.length > 0 ? goals[0].id : null))
      const targetGoal = isFreeStudy
        ? null
        : (goals.find((g) => g.id === effectiveGoalId) || activeGoal)

      notificationManager.notifyPomodoroEnd(
        isFreeStudy ? (sessionNote.trim() || 'Phiên học tự do') : targetGoal?.title
      )
      notificationManager.recordActivity()

      if (!currentUser) {
        soundManager.playPearlDrop()
        toast.success('🎉 Tuyệt vời! Bạn vừa hoàn thành 1 phiên tập trung! Hãy tạo tài khoản để lưu kỷ lục vào Đường Đua bạn bè!')
      } else if (recordSession) {
        try {
          const durationMins = customMinutes || currentSettings.focusMinutes
          const res = await focusService.createSession({
            goal_id: effectiveGoalId,
            duration_minutes: durationMins,
            session_date: format(new Date(), 'yyyy-MM-dd'),
            topic_note:
              sessionNote.trim() ||
              (isFreeStudy ? '⚡ Phiên học tự do / Môn khác' : 'Phiên học Pomodoro'),
            source: 'pomodoro',
          })

          const newCurrentHours = (targetGoal?.current_hours || 0) + res.duration_hours
          const targetHours = targetGoal?.target_hours || 0

          // Dopamine chime & pearl drop
          soundManager.playPearlDrop()
          const earnedPearls = Number((durationMins / 60).toFixed(1))
          toast.success(`🎉 +${earnedPearls} 💎 Ngọc Pha Lê được cộng vào lọ!`)

          if (targetHours > 0 && newCurrentHours >= targetHours && targetGoal) {
            setShowCelebration({
              title: targetGoal.title,
              hours: targetHours,
            })
            const checkRes = await focusService.checkConstellations()
            if (checkRes.newly_unlocked) {
              soundManager.playConstellationVictory()
              toast.success(`⭐ Khai mở Chòm Sao ${checkRes.newly_unlocked.title}!`)
            }
          }
          await loadData()
        } catch (err: any) {
          toast.error('Lỗi lưu phiên học: ' + err.message)
        }
      }

      // Next mode: short break or long break
      const isLongBreak = sessionCount % currentSettings.longBreakInterval === 0
      const nextMode = isLongBreak ? 'longBreak' : 'shortBreak'
      if (recordSession) {
        setSessionCount((prev) => prev + 1)
      }
      switchMode(nextMode, currentSettings.autoStartBreaks)
    } else {
      // Finished a break -> back to pomodoro
      notificationManager.notifyBreakEnd()
      toast.info('Hết giờ nghỉ! Hãy sẵn sàng cho phiên tập trung mới nhé.')
      switchMode('pomodoro', currentSettings.autoStartPomodoro)
    }
  }
  onTimerCompleteRef.current = onTimerComplete

  // ── Ambient sounds handler with automatic background synchronization ──
  const toggleAmbientSound = useCallback(async (type: 'rain' | 'waves' | 'ticking' | 'fire' | 'binaural' | 'lofi') => {
    setAmbientSound((currentSound) => {
      if (currentSound === type) {
        soundManager.stopAmbient()
        toast.info('Đã tắt âm nền')
        return 'none'
      } else {
        soundManager.startAmbient(type, settingsRef.current.ambientVolume || 0.6)
        let matching = PRESET_THEMES.find((t) => t.id === type)
        if (!matching && type === 'binaural') {
          matching = PRESET_THEMES.find((t) => t.id === 'cyberpunk')
        } else if (!matching && type === 'lofi') {
          matching = PRESET_THEMES.find((t) => t.id === 'lofi')
        }

        if (matching) {
          setBgConfig(matching)
          localStorage.setItem('pomodoro_bg_theme', JSON.stringify(matching))
        }

        const labels: Record<string, string> = {
          rain: 'Tiếng mưa rơi 🌧️ (Đã chuyển không gian Mưa)',
          waves: 'Tiếng sóng biển 🌊 (Đã chuyển không gian Biển)',
          ticking: 'Tiếng tích tắc ⏰ (Đã chuyển không gian Bàn học)',
          fire: 'Tiếng lò sưởi 🔥 (Đã chuyển không gian Lò sưởi)',
          binaural: 'Sóng não Gamma 40Hz 🧠 (Kích hoạt tập trung sâu & trí nhớ)',
          lofi: 'Lo-Fi Chill Cozy 🎵 (Hợp âm thư giãn êm ái & tiếng đĩa than)',
        }
        toast.success(labels[type] || `Đang phát: ${type}`)
        return type
      }
    })
  }, [])

  const handleAmbientVolumeChange = useCallback((vol: number) => {
    const updated = { ...settingsRef.current, ambientVolume: vol }
    setSettings(updated)
    settingsRef.current = updated
    localStorage.setItem('pomodoro_settings', JSON.stringify(updated))
    soundManager.setAmbientVolume(vol)
  }, [])

  // Cleanup ambient on unmount
  useEffect(() => {
    return () => {
      soundManager.stopAmbient()
    }
  }, [])

  // Format time
  const formatTimeDisplay = (seconds: number) => {
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`
  }

  // Active Goal & Effective Timer Display Title
  const activeGoal = useMemo(() => {
    return goals.find((g) => g.id === selectedGoalId) || goals[0] || null
  }, [goals, selectedGoalId])

  const effectiveTimerGoalTitle = useMemo(() => {
    if (isFreeStudyMode) {
      return sessionNote.trim() ? `⚡ ${sessionNote.trim()}` : '⚡ Học tự do / Môn khác'
    }
    return activeGoal?.title
  }, [isFreeStudyMode, sessionNote, activeGoal])

  // Filtered Goals
  const filteredGoals = useMemo(() => {
    if (goalFilter === 'active') return goals.filter((g) => !g.is_completed)
    if (goalFilter === 'completed') return goals.filter((g) => g.is_completed)
    return goals
  }, [goals, goalFilter])

  const handleRecordHours = useCallback((id: number) => {
    setIsFreeStudyMode(false)
    setSelectedGoalId(id)
    setIsManualModalOpen(true)
  }, [])

  const handleEditGoal = useCallback((g: StudyGoal) => {
    setGoalToEdit(g)
    setIsGoalModalOpen(true)
  }, [])

  const handleToggleGoalComplete = useCallback(async (g: StudyGoal) => {
    const nextState = !g.is_completed
    try {
      await focusService.updateGoal(g.id, { is_completed: nextState })
      toast.success(
        nextState
          ? `Chúc mừng! Đã hoàn thành mục tiêu "${g.title}"! 🎉`
          : `Đã mở lại mục tiêu "${g.title}"`
      )
      await loadData()
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || err?.message || 'Không thể cập nhật trạng thái mục tiêu')
    }
  }, [loadData])

  // Delete session
  const handleDeleteSession = useCallback(async (sessionId: number) => {
    if (!confirm('Bạn có chắc muốn xóa bản ghi này? Số giờ tương ứng sẽ được trừ lại.')) return
    try {
      await focusService.deleteSession(sessionId)
      toast.success('Đã xóa bản ghi')
      await loadData()
    } catch (err: any) {
      toast.error('Lỗi xóa: ' + err.message)
    }
  }, [])

  const currentTheme = THEME_COLORS[mode]
  const currentPresets =
    mode === 'pomodoro'
      ? POMO_PRESETS
      : mode === 'shortBreak'
      ? SHORT_BREAK_PRESETS
      : LONG_BREAK_PRESETS
  const currentMinutesSetting =
    mode === 'pomodoro'
      ? settings.focusMinutes
      : mode === 'shortBreak'
      ? settings.shortBreakMinutes
      : settings.longBreakMinutes

  const handleSelectDirectSection = useCallback(
    (section: 'cashflow' | 'today' | 'shifts' | 'jars') => {
      startTransition(() => {
        if (section === 'cashflow') {
          setActiveTab('cashflow')
          setMobileSection('cashflow')
        } else if (section === 'today') {
          setActiveTab('today')
          setMobileSection('today')
        } else if (section === 'shifts') {
          setJarsInitialTab('shifts')
          setActiveTab('jars')
          setMobileSection('jars')
        } else {
          setJarsInitialTab('goals')
          setActiveTab('jars')
          setMobileSection('jars')
        }
      })
      if (typeof window !== 'undefined') {
        window.scrollTo({ top: 0, behavior: 'smooth' })
      }
    },
    []
  )

  const handleMobileNavSelect = useCallback((sec: MobilePrimarySection) => {
    startTransition(() => {
      setMobileSection(sec)
      if (sec === 'cashflow') setActiveTab('cashflow')
      else if (sec === 'today') setActiveTab('today')
      else if (sec === 'jars') {
        setJarsInitialTab('goals')
        setActiveTab('jars')
      } else if (sec === 'goals') {
        setActiveTab('goals')
      } else if (sec === 'pomodoro') {
        setActiveTab((prev) =>
          prev === 'cashflow' || prev === 'today' || prev === 'jars' ? 'goals' : prev
        )
      }
    })
    if (typeof window !== 'undefined') {
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }
  }, [])

  return (
    <div className="min-h-screen text-white relative selection:bg-white/30">
      {/* ── DYNAMIC BACKGROUND (ANIMATED / WALLPAPER / CANVAS) ── */}
      <DynamicBackground config={bgConfig} fallbackColor={currentTheme.bg} />

      {/* Countdown side-effects (document title + PiP) — isolated from page renders */}
      <TimerHeadSync
        mode={mode}
        goals={goals}
        selectedGoalId={selectedGoalId}
        isFreeStudyMode={isFreeStudyMode}
        settings={settings}
        sessionNote={sessionNote}
        isRunning={isRunning}
      />

      {/* ── FLOATING GLASS ISLAND TOP NAVIGATION ── */}
      <header className="max-w-6xl mx-auto px-4 pt-3 pb-1 relative z-30">
        <div className="bg-black/75 backdrop-blur-md border border-white/15 rounded-3xl px-4 sm:px-6 py-2.5 shadow-2xl flex items-center justify-between gap-3">
          {/* Brand logo & Streak */}
          <div className="flex items-center gap-2.5 sm:gap-3">
            <div className="w-9 h-9 rounded-2xl bg-gradient-to-tr from-cyan-500 to-blue-600 flex items-center justify-center text-lg shadow-lg shadow-cyan-500/20 font-black text-black flex-shrink-0">
              ⌛
            </div>
            <div>
              <div className="text-sm font-black text-white tracking-tight leading-none flex items-center gap-1.5">
                <span className="bg-gradient-to-r from-white via-cyan-100 to-cyan-300 bg-clip-text text-transparent">
                  LifeQuest
                </span>
                <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-cyan-400/20 text-cyan-300 font-mono font-bold border border-cyan-400/30">
                  3.0
                </span>
              </div>
              {currentUser ? (
                <div className="text-[11px] text-amber-300 font-semibold flex items-center gap-1.5 mt-0.5">
                  <span>🔥 {currentUser.streak ?? 0}d streak</span>
                  <span className="text-white/30">•</span>
                  <span className="text-cyan-300 font-mono text-[10px]">Lv.{currentUser.level || 1}</span>
                </div>
              ) : (
                <div className="text-[10px] text-white/50 mt-0.5">Khách tập trung tự do</div>
              )}
            </div>
          </div>

          {/* Quick Actions & Profile Dropdown */}
          <div className="flex items-center gap-2">
            {/* Quick manual log button (Desktop) */}
            <button
              onClick={() => {
                if (!currentUser) {
                  toast.info('Vui lòng đăng nhập để ghi nhận giờ học vào mục tiêu cá nhân!')
                  setIsAuthModalOpen(true)
                  return
                }
                setIsManualModalOpen(true)
              }}
              className="hidden lg:flex items-center gap-1 px-3 py-1.5 rounded-xl bg-white/10 hover:bg-white/20 text-white text-xs font-semibold border border-white/10 transition active:scale-95"
              title="Ghi nhận giờ học offline"
            >
              <Plus className="w-3.5 h-3.5 text-emerald-400" />
              <span>Ghi giờ</span>
            </button>

            {/* Shareable Achievement Button */}
            <button
              onClick={() => setIsShareModalOpen(true)}
              className="hidden sm:flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-amber-400/15 hover:bg-amber-400/25 text-amber-300 border border-amber-400/30 text-xs font-bold transition active:scale-95 shadow-sm"
              title="Khoe Bảng Vàng Chiến Tích"
            >
              <Sparkles className="w-3.5 h-3.5 text-amber-300" />
              <span className="hidden md:inline">Khoe Bảng Vàng</span>
            </button>

            {/* Cheer Messages Bell/Flame */}
            {currentUser && (
              <button
                type="button"
                onClick={() => {
                  if (unreadCheers.length > 0) {
                    setIsCheerModalOpen(true)
                  } else {
                    setIsCheerHistoryModalOpen(true)
                  }
                }}
                className="relative p-2 rounded-xl bg-amber-400/15 hover:bg-amber-400/25 border border-amber-400/30 text-amber-300 transition active:scale-95 flex items-center justify-center min-w-[36px] min-h-[36px]"
                title={
                  unreadCheers.length > 0
                    ? `Bạn có ${unreadCheers.length} lời cổ vũ mới! Bấm để nhận năng lượng!`
                    : 'Hộp thư cổ vũ & Tiếp lửa từ bạn bè'
                }
              >
                <Flame className={`w-4 h-4 fill-amber-400 text-amber-400 ${unreadCheers.length > 0 ? 'animate-pulse' : ''}`} />
                {unreadCheers.length > 0 && (
                  <span className="absolute -top-1.5 -right-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-gradient-to-r from-rose-500 to-amber-500 text-white font-black text-[10px] flex items-center justify-center animate-bounce shadow-md ring-2 ring-[#0B0D14]">
                    {unreadCheers.length}
                  </span>
                )}
              </button>
            )}

            {/* Study Squads Button */}
            <button
              type="button"
              onClick={() => setIsSquadsModalOpen(true)}
              onMouseEnter={() => import('@/components/squads/StudySquadModal')}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-extrabold bg-gradient-to-r from-cyan-600/30 to-blue-600/30 hover:from-cyan-600/50 hover:to-blue-600/50 text-cyan-300 rounded-xl border border-cyan-400/30 transition active:scale-95 shadow-sm"
              title="Hội Nhóm Học Cùng & Đường Đua F1 Thu Nhỏ"
            >
              <Users className="w-3.5 h-3.5 text-cyan-400" />
              <span className="hidden sm:inline">Nhóm Học F1</span>
            </button>
            
            {/* Deadline & Finance Hub Button */}
            <button
              type="button"
              onClick={() => handleOpenHubModal('schedule')}
              className={`relative p-2 rounded-xl bg-amber-400/15 hover:bg-amber-400/25 border border-amber-400/30 text-amber-300 transition active:scale-95 flex items-center justify-center min-w-[36px] min-h-[36px] cursor-pointer`}
              title="Thời Khóa Biểu & Hũ Tài Chính"
            >
              <Calendar className="w-4 h-4" />
              {deadlineSummary && (deadlineSummary.overdue + deadlineSummary.today > 0) && (
                  <span className="absolute -top-1.5 -right-1.5 min-w-[18px] h-[18px] px-1 rounded-full bg-red-500 text-white font-black text-[10px] flex items-center justify-center animate-bounce shadow-md">
                    {(deadlineSummary.overdue || 0) + (deadlineSummary.today || 0)}
                  </span>
              )}
            </button>

            {/* Cosmic Race Track Button (Main CTA) */}
            <button
              onClick={() => setIsRaceModalOpen(true)}
              onMouseEnter={() => import('@/components/race/CosmicRaceTrackModal')}
              className="flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-extrabold bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-white rounded-xl shadow-lg shadow-cyan-500/25 border border-cyan-400/40 transition active:scale-95"
              title="Đường Đua Bạn Bè & Bảng Vàng Pomodoro"
            >
              <Trophy className="w-3.5 h-3.5 text-amber-300" />
              <span className="hidden sm:inline">Đường Đua F1</span>
              <span className="sm:hidden">Đua F1</span>
            </button>

            {/* User Profile Avatar Capsule or Login Button */}
            {currentUser ? (
              <div className="relative" ref={profileMenuRef}>
                <button
                  onClick={() => setIsProfileMenuOpen(!isProfileMenuOpen)}
                  className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-2xl bg-white/10 hover:bg-white/15 border border-white/20 transition active:scale-95 text-xs shadow-sm"
                  title="Menu tài khoản & Cài đặt"
                >
                  <span className="text-base leading-none">
                    {currentUser.racer_avatar === 'cyber_car' ? '🏎️' :
                     currentUser.racer_avatar === 'quantum_saucer' ? '🛸' :
                     currentUser.racer_avatar === 'lightning' ? '⚡' :
                     currentUser.racer_avatar === 'lightcycle' ? '🏍️' : '🚀'}
                  </span>
                  <span className="font-bold text-white max-w-[80px] truncate hidden md:inline">
                    {currentUser.display_name}
                  </span>
                  <ChevronDown className={`w-3.5 h-3.5 text-white/60 transition-transform ${isProfileMenuOpen ? 'rotate-180' : ''}`} />
                </button>

                {/* Dropdown Menu */}
                {isProfileMenuOpen && (
                  <div className="absolute right-0 mt-2 w-64 rounded-2xl bg-[#0f1422]/95 backdrop-blur-2xl border border-white/15 shadow-2xl p-2 z-50 animate-in fade-in zoom-in-95 duration-150 text-xs">
                    {/* User Profile Mini Header */}
                    <div className="p-2.5 rounded-xl bg-white/5 border border-white/10 mb-1.5">
                      <div className="flex items-center justify-between">
                        <div className="font-bold text-white truncate">{currentUser.display_name}</div>
                        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-cyan-500/20 text-cyan-300">
                          Lv.{currentUser.level || 1}
                        </span>
                      </div>
                      <div className="text-[11px] text-white/50 font-mono">@{currentUser.username}</div>
                    </div>

                    <div className="space-y-0.5">
                      <button
                        onClick={() => {
                          setIsManualModalOpen(true)
                          setIsProfileMenuOpen(false)
                        }}
                        className="w-full px-2.5 py-2 rounded-xl text-left text-white/80 hover:text-white hover:bg-white/10 flex items-center gap-2 transition"
                      >
                        <Plus className="w-3.5 h-3.5 text-emerald-400" />
                        <span>Ghi nhận giờ học offline</span>
                      </button>

                      <button
                        onClick={() => {
                          setIsBgPickerOpen(true)
                          setIsProfileMenuOpen(false)
                        }}
                        className="w-full px-2.5 py-2 rounded-xl text-left text-white/80 hover:text-white hover:bg-white/10 flex items-center gap-2 transition"
                      >
                        <ImageIcon className="w-3.5 h-3.5 text-purple-400" />
                        <span>Đổi không gian & hình nền</span>
                      </button>

                      <button
                        onClick={() => {
                          setIsTimeCapsuleOpen(true)
                          setIsProfileMenuOpen(false)
                        }}
                        className="w-full px-2.5 py-2 rounded-xl text-left text-white/80 hover:text-white hover:bg-white/10 flex items-center gap-2 transition"
                      >
                        <Mail className="w-3.5 h-3.5 text-pink-400" />
                        <span>Hòm thư gửi tương lai</span>
                      </button>

                      <button
                        onClick={() => {
                          setIsNotificationModalOpen(true)
                          setIsProfileMenuOpen(false)
                        }}
                        className="w-full px-2.5 py-2 rounded-xl text-left text-white/80 hover:text-white hover:bg-white/10 flex items-center gap-2 transition"
                      >
                        <Bell className="w-3.5 h-3.5 text-amber-400" />
                        <span>Cài đặt thông báo & Telegram</span>
                      </button>

                      <button
                        onClick={() => {
                          setIsSettingsModalOpen(true)
                          setIsProfileMenuOpen(false)
                        }}
                        className="w-full px-2.5 py-2 rounded-xl text-left text-white/80 hover:text-white hover:bg-white/10 flex items-center gap-2 transition"
                      >
                        <SettingsIcon className="w-3.5 h-3.5 text-cyan-400" />
                        <span>Cài đặt Pomodoro & Chuông</span>
                      </button>

                      {canInstall && (
                        <button
                          onClick={() => {
                            installPWA()
                            setIsProfileMenuOpen(false)
                          }}
                          className="w-full px-2.5 py-2 rounded-xl text-left text-emerald-300 hover:bg-emerald-500/20 flex items-center gap-2 transition"
                        >
                          <Smartphone className="w-3.5 h-3.5" />
                          <span>Cài đặt App ra màn hình chính</span>
                        </button>
                      )}

                      {currentUser.is_admin && (
                        <button
                          onClick={() => {
                            navigate('/admin')
                            setIsProfileMenuOpen(false)
                          }}
                          className="w-full px-2.5 py-2 rounded-xl text-left text-amber-300 font-bold hover:bg-amber-500/20 flex items-center gap-2 transition"
                        >
                          <Shield className="w-3.5 h-3.5" />
                          <span>Cổng Quản Trị Viên (Admin)</span>
                        </button>
                      )}

                      <button
                        onClick={() => {
                          setIsChangePasswordOpen(true)
                          setIsProfileMenuOpen(false)
                        }}
                        className="w-full px-2.5 py-2 rounded-xl text-left text-white/80 hover:text-white hover:bg-white/10 flex items-center gap-2 transition"
                      >
                        <Lock className="w-3.5 h-3.5 text-slate-300" />
                        <span>Đổi mật khẩu</span>
                      </button>

                      <div className="my-1 border-t border-white/10" />

                      <button
                        onClick={() => {
                          handleLogout()
                          setIsProfileMenuOpen(false)
                        }}
                        className="w-full px-2.5 py-2 rounded-xl text-left text-rose-400 hover:bg-rose-500/20 flex items-center gap-2 transition"
                      >
                        <LogOut className="w-3.5 h-3.5" />
                        <span>Đăng xuất</span>
                      </button>
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <button
                onClick={() => setIsAuthModalOpen(true)}
                className="flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-bold bg-amber-400 hover:bg-amber-300 text-black rounded-xl transition active:scale-95 shadow-md"
              >
                <UserIcon className="w-3.5 h-3.5" />
                <span>Đăng nhập</span>
              </button>
            )}
          </div>
        </div>
      </header>

      {/* ── MAIN CONTENT CONTAINER ── */}
      <main id="pomodoro-timer-top" className="max-w-6xl mx-auto px-4 pt-4 sm:pt-5 pb-24 md:pb-16 relative z-10">
        {/* ── THANH CHUYỂN 4 KHÔNG GIAN CHÍNH TRÊN MÁY TÍNH (MẶC ĐỊNH MỞ VÀO POMODORO) ── */}
        <div
          data-testid="desktop-workspace-switcher"
          className="hidden md:grid grid-cols-4 gap-2 max-w-4xl mx-auto mb-5 p-1.5 rounded-2xl bg-black/75 backdrop-blur-md border border-white/15 shadow-xl"
        >
          <button
            type="button"
            onClick={() => handleMobileNavSelect('pomodoro')}
            className={`px-3.5 py-2.5 text-xs sm:text-sm font-extrabold rounded-xl flex items-center justify-center gap-2 transition cursor-pointer ${
              mobileSection === 'pomodoro' || mobileSection === 'goals'
                ? 'bg-gradient-to-r from-cyan-400 to-sky-500 text-slate-950 shadow-lg shadow-cyan-500/25'
                : 'text-white/75 hover:text-white hover:bg-white/10'
            }`}
          >
            <TimerIcon className="w-4 h-4" />
            <span>⏱️ Tập trung Pomodoro</span>
          </button>

          <button
            type="button"
            onClick={() => handleMobileNavSelect('today')}
            className={`px-3.5 py-2.5 text-xs sm:text-sm font-extrabold rounded-xl flex items-center justify-center gap-2 transition cursor-pointer ${
              mobileSection === 'today'
                ? 'bg-gradient-to-r from-sky-500 to-blue-600 text-white shadow-lg shadow-sky-500/25'
                : 'text-sky-300 hover:text-white hover:bg-white/10'
            }`}
          >
            <Calendar className="w-4 h-4" />
            <span>📅 Hôm nay & Lịch {!currentUser && '🔒'}</span>
          </button>

          <button
            type="button"
            onClick={() => handleMobileNavSelect('cashflow')}
            className={`px-3.5 py-2.5 text-xs sm:text-sm font-extrabold rounded-xl flex items-center justify-center gap-2 transition cursor-pointer ${
              mobileSection === 'cashflow'
                ? 'bg-gradient-to-r from-emerald-500 to-teal-500 text-slate-950 shadow-lg shadow-emerald-500/25'
                : 'text-emerald-300 hover:text-white hover:bg-white/10'
            }`}
          >
            <Wallet className="w-4 h-4" />
            <span>💸 Ví Thu – Chi {!currentUser && '🔒'}</span>
          </button>

          <button
            type="button"
            onClick={() => handleMobileNavSelect('jars')}
            className={`px-3.5 py-2.5 text-xs sm:text-sm font-extrabold rounded-xl flex items-center justify-center gap-2 transition cursor-pointer ${
              mobileSection === 'jars'
                ? 'bg-gradient-to-r from-amber-400 to-orange-500 text-slate-950 shadow-lg shadow-amber-500/25'
                : 'text-amber-300 hover:text-white hover:bg-white/10'
            }`}
          >
            <Coins className="w-4 h-4" />
            <span>🏺 Hũ & Ca Chạy {!currentUser && '🔒'}</span>
          </button>
        </div>

        {/* Thanh Đồng Hồ Mini luôn hiển thị khi chuyển sang Thu-Chi / Lịch & Việc / Hũ / Mục tiêu */}
        {mobileSection !== 'pomodoro' && (
          <MiniMobileTimerPill
            isRunning={isRunning}
            activeGoalTitle={effectiveTimerGoalTitle}
            onToggleStartPause={handleStartPause}
            onBackToPomodoro={() => handleMobileNavSelect('pomodoro')}
          />
        )}

        {/* ── KHÔNG GIAN POMODORO MẶC ĐỊNH ── */}
        {mobileSection === 'pomodoro' && (
          <div>
            {/* ── POMODORO TIMER CARD (CYBER FOCUS COCKPIT / TIMER PANEL) ── */}
            <TimerPanel
              mode={mode}
              isRunning={isRunning}
              sessionCount={sessionCount}
              isPipActive={isPipActive}
              currentMinutesSetting={currentMinutesSetting}
              currentPresets={currentPresets}
              activeGoalTitle={effectiveTimerGoalTitle}
              isSavingEarly={isSavingEarly}
              focusMinutesSetting={settings.focusMinutes}
              defaultMinutesForMode={
                mode === 'pomodoro'
                  ? settings.focusMinutes
                  : mode === 'shortBreak'
                  ? settings.shortBreakMinutes
                  : settings.longBreakMinutes
              }
              ambientSound={ambientSound}
              ambientVolume={settings.ambientVolume ?? 0.6}
              onTogglePip={handleTogglePip}
              onOpenZenClock={handleOpenZenClock}
              onSwitchMode={switchMode}
              onSetStudyTime={handleSetStudyTime}
              onStartPause={handleStartPause}
              onSkip={handleSkip}
              onReset={handleReset}
              onFinishEarly={handleFinishEarly}
              onToggleAmbientSound={toggleAmbientSound}
              onAmbientVolumeChange={handleAmbientVolumeChange}
              onStopAmbient={handleStopAmbient}
            />

            {/* ── DAILY MOTIVATIONAL QUOTE CARD ("BUFF ĐỘNG LỰC") ── */}
            <div className="mt-5">
              <DailyQuoteCard />
            </div>

            {deadlineSummary && (deadlineSummary.overdue > 0 || deadlineSummary.today > 0) && (
              <DeadlineAlertBanner count={(deadlineSummary.overdue || 0) + (deadlineSummary.today || 0)} onOpen={handleOpenDeadlineModal} />
            )}

            {/* ── UNIFIED FINANCE & SCHEDULE HUB CARD (COMPACT WIDGET + 4 NÚT MỞ THẲNG 1 CHẠM) ── */}
            <FinanceScheduleHubCard
              isAuthenticated={!!currentUser}
              deadlinesData={deadlinesData}
              deadlinesLoading={!!currentUser && (goalsQuery.isLoading || matrixQuery.isLoading)}
              onRefreshDeadlines={loadData}
              onStartPomodoro={handleStartPomodoroFromDeadline}
              onOpenHubModal={handleOpenHubModal}
              onSelectDirectSection={handleSelectDirectSection}
              onOpenNotificationSettings={handleOpenNotificationModal}
              onOpenAuthModal={handleOpenAuthModal}
            />

            {/* ── UNIFIED EPIC QUEST & FREE STUDY CARD ── */}
            <PomodoroQuestCard
              goals={goals}
              selectedGoalId={selectedGoalId}
              activeGoal={activeGoal}
              isFreeStudyMode={isFreeStudyMode}
              schoolSubjects={schoolSubjectSuggestions}
              currentUser={currentUser}
              sessionNote={sessionNote}
              availablePearls={availablePearls}
              onSelectGoal={handleSelectGoal}
              onToggleFreeStudyMode={handleToggleFreeStudyMode}
              onOpenManualModal={handleOpenManualModal}
              onOpenGoalModal={handleOpenGoalModal}
              onOpenAuthModal={handleOpenAuthModal}
              onOpenRewardShop={handleOpenRewardShop}
              onChangeSessionNote={handleChangeSessionNote}
            />
          </div>
        )}

        {/* ── KHÔNG GIAN RIÊNG CẤP 1: VÍ THU – CHI / LỊCH & VIỆC / HŨ & CA CHẠY ── */}
        {(mobileSection === 'cashflow' || mobileSection === 'today' || mobileSection === 'jars') && (
          <div ref={flatTabsAnchorRef}>
            {!currentUser ? (
              <GuestFeatureLockCard
                tab={mobileSection}
                onOpenAuth={() => setIsAuthModalOpen(true)}
              />
            ) : (
              <Suspense fallback={<div className="p-6 text-center text-xs text-slate-400 animate-pulse">Đang tải dữ liệu...</div>}>
                {mobileSection === 'cashflow' && (
                  <DailyCashflowTab standalone onRefresh={loadData} />
                )}

                {mobileSection === 'today' && (
                  <MobileTodayFlatView
                    onStartPomodoroWithTask={(gid, title) => {
                      setMobileSection('pomodoro')
                      handleStartMatrixPomodoro(gid ?? undefined, title)
                    }}
                    onOpenFullTimetable={() => handleOpenHubModal('schedule')}
                    onOpenFullMatrix={() => {
                      setMobileSection('pomodoro')
                      setActiveTab('matrix')
                    }}
                    onOpenGigPlanner={() => {
                      setJarsInitialTab('shifts')
                      setMobileSection('jars')
                      setActiveTab('jars')
                    }}
                    onDataChanged={loadData}
                  />
                )}

                {mobileSection === 'jars' && (
                  <div className="mt-2 animate-in fade-in duration-200">
                    <FinancialJarsCard initialTab={jarsInitialTab} />
                  </div>
                )}
              </Suspense>
            )}
          </div>
        )}

        {/* ── THANH TAB GỌN GÀNG DƯỚI MỤC TIÊU LỚN (CHỈ ĐÚNG 3 NÚT TRÊN 1 HÀNG DUY NHẤT) ── */}
        {(mobileSection === 'pomodoro' || mobileSection === 'goals') && (
          <>
            <div
              ref={flatTabsAnchorRef}
              data-testid="study-bottom-3tabs"
              className={`${mobileSection === 'goals' ? 'mt-1' : 'mt-7'} max-w-2xl mx-auto p-1.5 rounded-2xl bg-black/75 backdrop-blur-md border border-white/15 grid grid-cols-3 gap-1.5 shadow-xl`}
            >
              <button
                type="button"
                onClick={() => startTransition(() => setActiveTab('goals'))}
                className={`px-3 py-2.5 text-xs sm:text-sm font-extrabold rounded-xl flex items-center justify-center gap-1.5 transition cursor-pointer ${
                  activeTab === 'goals'
                    ? 'bg-white text-black shadow-lg'
                    : 'text-white/75 hover:text-white hover:bg-white/10'
                }`}
              >
                <Target className="w-4 h-4 text-rose-500 shrink-0" />
                <span className="truncate">Mục tiêu {!currentUser ? '🔒' : `(${goals.length})`}</span>
              </button>

              <button
                type="button"
                onClick={() => startTransition(() => setActiveTab('matrix'))}
                className={`px-3 py-2.5 text-xs sm:text-sm font-extrabold rounded-xl flex items-center justify-center gap-1.5 transition cursor-pointer ${
                  activeTab === 'matrix'
                    ? 'bg-gradient-to-r from-amber-500 to-rose-500 text-white shadow-lg shadow-amber-500/25'
                    : 'text-white/75 hover:text-white hover:bg-white/10'
                }`}
              >
                <LayoutGrid className="w-4 h-4 text-amber-300 shrink-0" />
                <span className="truncate">Ma trận 4 Ô {!currentUser && '🔒'}</span>
              </button>

              <button
                type="button"
                onClick={() =>
                  startTransition(() => {
                    if (!['logs', 'stats', 'galaxy', 'timewarp', 'srs'].includes(activeTab)) {
                      setActiveTab('logs')
                    }
                  })
                }
                className={`px-3 py-2.5 text-xs sm:text-sm font-extrabold rounded-xl flex items-center justify-center gap-1.5 transition cursor-pointer ${
                  ['logs', 'stats', 'galaxy', 'timewarp', 'srs'].includes(activeTab)
                    ? 'bg-gradient-to-r from-cyan-500 to-blue-600 text-white shadow-lg shadow-cyan-500/25'
                    : 'text-white/75 hover:text-white hover:bg-white/10'
                }`}
              >
                <BarChart3 className="w-4 h-4 text-cyan-300 shrink-0" />
                <span className="truncate">Nhật ký & Khác {!currentUser && '🔒'}</span>
              </button>
            </div>

            {/* Bộ chọn phụ gọn nhẹ khi người dùng bấm vào "Nhật ký & Khác" */}
            {['logs', 'stats', 'galaxy', 'timewarp', 'srs'].includes(activeTab) && (
              <div className="mt-3 max-w-xl mx-auto flex flex-wrap items-center justify-center gap-1.5">
                <button
                  type="button"
                  onClick={() => startTransition(() => setActiveTab('srs'))}
                  className={`px-3 py-1.5 rounded-xl text-xs font-bold flex items-center gap-1.5 transition cursor-pointer ${
                    activeTab === 'srs'
                      ? 'bg-cyan-400 text-slate-950 shadow'
                      : 'bg-white/10 text-white/75 hover:text-white hover:bg-white/15'
                  }`}
                >
                  <Brain className="w-3.5 h-3.5" />
                  <span>Ôn tập SRS</span>
                </button>
                <button
                  type="button"
                  onClick={() => startTransition(() => setActiveTab('logs'))}
                  className={`px-3 py-1.5 rounded-xl text-xs font-bold flex items-center gap-1.5 transition cursor-pointer ${
                    activeTab === 'logs'
                      ? 'bg-emerald-400 text-slate-950 shadow'
                      : 'bg-white/10 text-white/75 hover:text-white hover:bg-white/15'
                  }`}
                >
                  <BookOpen className="w-3.5 h-3.5" />
                  <span>Nhật ký ({sessions.length})</span>
                </button>
                <button
                  type="button"
                  onClick={() => startTransition(() => setActiveTab('stats'))}
                  className={`px-3 py-1.5 rounded-xl text-xs font-bold flex items-center gap-1.5 transition cursor-pointer ${
                    activeTab === 'stats'
                      ? 'bg-amber-400 text-slate-950 shadow'
                      : 'bg-white/10 text-white/75 hover:text-white hover:bg-white/15'
                  }`}
                >
                  <BarChart3 className="w-3.5 h-3.5" />
                  <span>Thống kê</span>
                </button>
                <button
                  type="button"
                  onClick={() => startTransition(() => setActiveTab('galaxy'))}
                  className={`px-3 py-1.5 rounded-xl text-xs font-bold flex items-center gap-1.5 transition cursor-pointer ${
                    activeTab === 'galaxy'
                      ? 'bg-cyan-400 text-slate-950 shadow'
                      : 'bg-white/10 text-white/75 hover:text-white hover:bg-white/15'
                  }`}
                >
                  <Orbit className="w-3.5 h-3.5" />
                  <span>Thiên hà</span>
                </button>
                <button
                  type="button"
                  onClick={() => startTransition(() => setActiveTab('timewarp'))}
                  className={`px-3 py-1.5 rounded-xl text-xs font-bold flex items-center gap-1.5 transition cursor-pointer ${
                    activeTab === 'timewarp'
                      ? 'bg-purple-400 text-slate-950 shadow'
                      : 'bg-white/10 text-white/75 hover:text-white hover:bg-white/15'
                  }`}
                >
                  <Compass className="w-3.5 h-3.5" />
                  <span>Hòm thư tương lai</span>
                </button>
              </div>
            )}

            {/* ── STUDY SUB-PANELS (GUEST FEATURE GATED) ── */}
            {!currentUser ? (
              <GuestFeatureLockCard
                tab={activeTab}
                onOpenAuth={() => setIsAuthModalOpen(true)}
              />
            ) : (
              <>
                {activeTab === 'matrix' && (
                  <div className="mt-6 space-y-4 animate-in fade-in duration-200">
                    <Suspense fallback={<div className="py-12 flex justify-center"><div className="w-6 h-6 border-2 border-amber-500/20 border-t-amber-500 rounded-full animate-spin" /></div>}>
                      <EisenhowerMatrixView
                        onStartPomodoroWithGoal={handleStartMatrixPomodoro}
                      />
                    </Suspense>
                  </div>
                )}

                {activeTab === 'galaxy' && (
                  <div className="mt-6 space-y-4 animate-in fade-in duration-200">
                    <Suspense fallback={<div className="py-12 flex justify-center"><div className="w-6 h-6 border-2 border-cyan-500/20 border-t-cyan-500 rounded-full animate-spin" /></div>}>
                      <TopicGalaxyView onBackToGoals={() => setActiveTab('goals')} />
                    </Suspense>
                  </div>
                )}

                {activeTab === 'srs' && (
                  <div className="mt-6 space-y-5 animate-in fade-in duration-200">
                    <Suspense fallback={<div className="py-12 flex justify-center"><div className="w-6 h-6 border-2 border-cyan-500/20 border-t-cyan-400 rounded-full animate-spin" /></div>}>
                      <SpacedRepetitionTab
                        onStartNewStudy={() => {
                          setActiveTab('goals')
                          window.scrollTo({ top: 0, behavior: 'smooth' })
                        }}
                      />
                    </Suspense>
                  </div>
                )}

                {activeTab === 'timewarp' && (
                  <div className="mt-6 space-y-5 animate-in fade-in duration-200">
                    <Suspense fallback={<div className="py-12 flex justify-center"><div className="w-6 h-6 border-2 border-rose-500/20 border-t-rose-500 rounded-full animate-spin" /></div>}>
                      <TimeWarpCard />
                    </Suspense>

                    <div className="bg-gradient-to-r from-amber-500/15 via-rose-500/15 to-indigo-500/15 border border-amber-500/30 rounded-3xl p-5 backdrop-blur-xl flex flex-col sm:flex-row sm:items-center justify-between gap-4 shadow-xl">
                      <div className="flex items-center gap-3">
                        <div className="w-10 h-10 rounded-xl bg-amber-500/20 border border-amber-500/30 flex items-center justify-center text-amber-300 flex-shrink-0">
                          <Mail className="w-5 h-5" />
                        </div>
                        <div>
                          <h4 className="text-sm font-bold text-amber-200">
                            Hòm Thư Gửi Tương Lai (Milestone Capsules)
                          </h4>
                          <p className="text-xs text-white/70 mt-0.5">
                            Gửi tâm thư đến chính bạn khi cán mốc 10h, 50h, 100h, 500h, 1000h!
                          </p>
                        </div>
                      </div>
                      <button
                        onClick={() => setIsTimeCapsuleOpen(true)}
                        className="px-4 py-2.5 rounded-xl bg-gradient-to-r from-amber-500 to-rose-500 hover:opacity-95 text-white text-xs font-bold shadow-lg shadow-amber-500/25 flex items-center justify-center gap-1.5 flex-shrink-0 transition active:scale-95"
                      >
                        <Mail className="w-4 h-4" />
                        <span>Mở Hòm Thư</span>
                      </button>
                    </div>
                  </div>
                )}

                {activeTab === 'goals' && (
                  <GoalsPanel
                    goals={goals}
                    filteredGoals={filteredGoals}
                    goalFilter={goalFilter}
                    setGoalFilter={setGoalFilter}
                    onOpenAddGoal={handleOpenGoalModal}
                    onRecordHours={handleRecordHours}
                    onEditGoal={handleEditGoal}
                    onToggleComplete={handleToggleGoalComplete}
                  />
                )}

                {activeTab === 'logs' && (
                  <LogsPanel
                    sessions={sessions}
                    onOpenManualModal={handleOpenManualModal}
                    onDeleteSession={handleDeleteSession}
                  />
                )}

                {activeTab === 'stats' && (
                  <StatsPanel stats={stats} />
                )}
              </>
            )}
          </>
        )}
      </main>

      {/* ── FOOTER (DONATE & FEEDBACK & BRAND) ── */}
      <Footer
        onOpenDonate={handleOpenDonate}
        onOpenFeedback={handleOpenFeedback}
        onOpenRace={handleOpenRace}
        isAdmin={currentUser?.is_admin}
      />

      {/* ── CELEBRATION MODAL (WHEN GOAL REACHED) ── */}
      {showCelebration && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md animate-in fade-in duration-300">
          <div className="bg-[#1F232B] border border-yellow-500/40 rounded-3xl p-8 max-w-sm w-full text-center text-white shadow-2xl relative overflow-hidden">
            <div className="text-5xl mb-3 animate-bounce">🎉</div>
            <h2 className="text-2xl font-black text-yellow-400 mb-1">XUẤT SẮC!</h2>
            <p className="text-sm text-white/80 mb-4">
              Bạn đã chính thức chinh phục đủ <strong>{showCelebration.hours} giờ</strong> của mục tiêu:
            </p>
            <div className="p-3 bg-yellow-500/20 border border-yellow-500/40 rounded-2xl mb-6">
              <span className="font-bold text-yellow-300 text-base">
                🎯 {showCelebration.title}
              </span>
            </div>
            <button
              onClick={() => setShowCelebration(null)}
              className="w-full py-3 bg-yellow-500 hover:bg-yellow-400 text-black font-bold rounded-2xl shadow-lg transition"
            >
              Tiếp tục phát huy!
            </button>
          </div>
        </div>
      )}

      {/* ── MODALS (LAZY-LOADED ON DEMAND) ── */}
      <Suspense fallback={null}>
        {isManualModalOpen && (
          <ManualLogModal
            isOpen={isManualModalOpen}
            onClose={() => setIsManualModalOpen(false)}
            goals={goals}
            selectedGoalId={selectedGoalId}
            defaultFreeStudy={isFreeStudyMode}
            onSuccess={async (newHours, isCompleted, goalTitle) => {
              soundManager.playPearlDrop()
              toast.success('💎 Đã ghi nhận giờ học & cộng ngọc pha lê vào lọ!')
              if (isCompleted) {
                setShowCelebration({
                  title: goalTitle,
                  hours: newHours,
                })
                const checkRes = await focusService.checkConstellations()
                if (checkRes.newly_unlocked) {
                  soundManager.playConstellationVictory()
                  toast.success(`⭐ Khai mở Chòm Sao ${checkRes.newly_unlocked.title}!`)
                }
              }
              await loadData()
            }}
          />
        )}

        {isGoalModalOpen && (
          <GoalModal
            isOpen={isGoalModalOpen}
            onClose={() => {
              setIsGoalModalOpen(false)
              setGoalToEdit(null)
            }}
            goalToEdit={goalToEdit}
            onSuccess={loadData}
          />
        )}

        {isSettingsModalOpen && (
          <SettingsModal
            isOpen={isSettingsModalOpen}
            onClose={() => setIsSettingsModalOpen(false)}
            settings={settings}
            onSave={(newSettings) => handleSaveSettings(newSettings, false)}
          />
        )}

        {isBgPickerOpen && (
          <BackgroundPickerModal
            isOpen={isBgPickerOpen}
            onClose={() => setIsBgPickerOpen(false)}
            currentConfig={bgConfig}
            onSelect={handleSelectBackground}
          />
        )}

        {isRewardShopOpen && (
          <RewardShopModal
            isOpen={isRewardShopOpen}
            onClose={() => setIsRewardShopOpen(false)}
            onRewardRedeemed={loadData}
          />
        )}

        {isTimeCapsuleOpen && (
          <TimeCapsuleModal
            isOpen={isTimeCapsuleOpen}
            onClose={() => setIsTimeCapsuleOpen(false)}
            currentHours={stats?.total_hours || 0}
          />
        )}

        {isNotificationModalOpen && (
          <NotificationSettingsModal
            isOpen={isNotificationModalOpen}
            onClose={() => setIsNotificationModalOpen(false)}
          />
        )}

        {isAuthModalOpen && (
          <AuthModal
            isOpen={isAuthModalOpen}
            onClose={() => setIsAuthModalOpen(false)}
            onSuccess={(u) => {
              setCurrentUser(u)
              loadData()
            }}
          />
        )}

        {isRaceModalOpen && (
          <CosmicRaceTrackModal
            isOpen={isRaceModalOpen}
            onClose={() => setIsRaceModalOpen(false)}
            onOpenAuth={() => setIsAuthModalOpen(true)}
            currentUser={currentUser}
          />
        )}

        {isDonateModalOpen && (
          <DonateModal
            isOpen={isDonateModalOpen}
            onClose={() => setIsDonateModalOpen(false)}
          />
        )}

        {isFeedbackModalOpen && (
          <FeedbackModal
            isOpen={isFeedbackModalOpen}
            onClose={() => setIsFeedbackModalOpen(false)}
            currentUser={currentUser}
          />
        )}

        {isChangePasswordOpen && (
          <ChangePasswordModal
            isOpen={isChangePasswordOpen}
            onClose={() => setIsChangePasswordOpen(false)}
          />
        )}

        {/* ── ZEN DESK CLOCK FULLSCREEN MODAL ── */}
        {isZenClockOpen && (
          <ZenDeskClockModal
            isOpen={isZenClockOpen}
            onClose={() => setIsZenClockOpen(false)}
            isRunning={isRunning}
            mode={mode}
            onStartPause={handleStartPause}
            onReset={handleReset}
            onSkip={handleSkip}
            onSwitchMode={switchMode}
            totalDurationSeconds={
              (mode === 'pomodoro'
                ? settings.focusMinutes
                : mode === 'shortBreak'
                ? settings.shortBreakMinutes
                : settings.longBreakMinutes) * 60
            }
            topicNote={sessionNote}
            goalTitle={effectiveTimerGoalTitle}
          />
        )}

        {/* ── SHAREABLE ACHIEVEMENT INFOGRAPHIC MODAL ── */}
        {isShareModalOpen && (
          <ShareableAchievementModal
            isOpen={isShareModalOpen}
            onClose={() => setIsShareModalOpen(false)}
            currentUser={currentUser}
            stats={stats}
          />
        )}

        {/* ── CHEER CELEBRATION MODAL ── */}
        {isCheerModalOpen && (
          <CheerCelebrationModal
            isOpen={isCheerModalOpen}
            cheers={unreadCheers}
            onClose={() => setIsCheerModalOpen(false)}
            onAcknowledgeAll={handleAcknowledgeAllCheers}
            onOpenHistory={() => {
              setIsCheerModalOpen(false)
              setIsCheerHistoryModalOpen(true)
            }}
          />
        )}

        {/* ── CHEER HISTORY MODAL ── */}
        {isCheerHistoryModalOpen && (
          <CheerHistoryModal
            isOpen={isCheerHistoryModalOpen}
            onClose={() => setIsCheerHistoryModalOpen(false)}
            currentUser={currentUser}
            onOpenRaceTrack={() => setIsRaceModalOpen(true)}
          />
        )}

        {/* ── STUDY SQUADS MODAL ── */}
        {isSquadsModalOpen && (
          <StudySquadModal
            isOpen={isSquadsModalOpen}
            onClose={() => setIsSquadsModalOpen(false)}
            userGoals={goals}
            currentUser={currentUser}
          />
        )}
        {isDeadlineModalOpen && (
          <DeadlineCalendarModal
            isOpen={isDeadlineModalOpen}
            onClose={() => setIsDeadlineModalOpen(false)}
            onStartPomodoro={handleStartPomodoroFromDeadline}
            onDataChanged={loadData}
            onOpenNotificationSettings={handleOpenNotificationModal}
            initialData={deadlinesData}
          />
        )}
        {isHubModalOpen && (
          <FinanceScheduleHubModal
            isOpen={isHubModalOpen}
            onClose={() => setIsHubModalOpen(false)}
            initialTab={hubInitialTab}
            isAuthenticated={!!currentUser}
            deadlinesData={deadlinesData}
            deadlinesLoading={!!currentUser && (goalsQuery.isLoading || matrixQuery.isLoading)}
            onRefreshDeadlines={loadData}
            onStartPomodoro={handleStartPomodoroFromDeadline}
            onOpenNotificationSettings={handleOpenNotificationModal}
            onOpenAuthModal={handleOpenAuthModal}
          />
        )}
      </Suspense>

      {/* ── THANH ĐIỀU HƯỚNG ĐÁY 1 CHẠM & KHAY GHI NHANH 2 GIÂY TRÊN ĐIỆN THOẠI ── */}
      {currentUser && (
        <>
          <MobileBottomNav
            activeSection={mobileSection}
            isTimerRunning={isRunning}
            urgentCount={(deadlineSummary?.overdue || 0) + (deadlineSummary?.today || 0)}
            onSelectSection={handleMobileNavSelect}
            onOpenQuickAdd={() => setIsQuickActionOpen(true)}
          />
          <MobileQuickActionSheet
            isOpen={isQuickActionOpen}
            onClose={() => setIsQuickActionOpen(false)}
            onCompleted={loadData}
          />
        </>
      )}

      {/* ── AI FLOATING BUDDY COMPANION ── */}
      <AIFloatingBuddy
        isTimerRunning={isRunning}
        onAction={handleAIBuddyAction}
      />
    </div>
  )
}
