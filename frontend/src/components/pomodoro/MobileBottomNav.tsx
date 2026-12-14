import React from 'react'
import { Calendar, Coins, Plus, Target, Timer, Wallet } from 'lucide-react'

export type MobilePrimarySection = 'pomodoro' | 'cashflow' | 'today' | 'jars' | 'goals'

interface MobileBottomNavProps {
  activeSection: MobilePrimarySection
  isTimerRunning?: boolean
  urgentCount?: number
  onSelectSection: (section: MobilePrimarySection) => void
  onOpenQuickAdd: () => void
}

export const MobileBottomNav: React.FC<MobileBottomNavProps> = ({
  activeSection,
  isTimerRunning = false,
  urgentCount = 0,
  onSelectSection,
  onOpenQuickAdd,
}) => {
  return (
    <nav
      aria-label="Điều hướng nhanh trên điện thoại"
      className="md:hidden fixed bottom-0 inset-x-0 z-40 bg-[#0b0f1a]/95 backdrop-blur-xl border-t border-white/15 px-2 pt-1.5 pb-[max(0.5rem,env(safe-area-inset-bottom))] shadow-[0_-8px_30px_rgba(0,0,0,0.45)]"
    >
      <div className="grid grid-cols-5 items-center max-w-md mx-auto">
        {/* 1. Pomodoro (Mặc định) */}
        <button
          type="button"
          onClick={() => onSelectSection('pomodoro')}
          className={`flex flex-col items-center justify-center py-1 rounded-xl transition cursor-pointer relative ${
            activeSection === 'pomodoro' ? 'text-cyan-300 font-extrabold' : 'text-slate-400'
          }`}
        >
          <div className="relative">
            <Timer className="w-5 h-5" />
            {isTimerRunning && (
              <span className="absolute -top-0.5 -right-1 w-2 h-2 rounded-full bg-emerald-400 animate-ping" />
            )}
          </div>
          <span className="text-[10px] mt-0.5">Pomodoro</span>
        </button>

        {/* 2. Sổ Ví Thu - Chi (1 chạm ra luôn) */}
        <button
          type="button"
          onClick={() => onSelectSection('cashflow')}
          className={`flex flex-col items-center justify-center py-1 rounded-xl transition cursor-pointer ${
            activeSection === 'cashflow' ? 'text-emerald-300 font-extrabold' : 'text-slate-400'
          }`}
        >
          <Wallet className="w-5 h-5" />
          <span className="text-[10px] mt-0.5">Thu - Chi</span>
        </button>

        {/* 3. Nút ➕ Ghi Nhanh 2 giây ở giữa ngón cái */}
        <div className="flex items-center justify-center">
          <button
            type="button"
            onClick={onOpenQuickAdd}
            aria-label="Ghi nhanh chi tiêu, tiền chạy ship hoặc việc cần làm"
            className="-mt-5 w-12 h-12 rounded-2xl bg-gradient-to-tr from-emerald-500 via-cyan-400 to-blue-500 text-slate-950 shadow-lg shadow-cyan-500/35 border-2 border-white/30 flex items-center justify-center active:scale-95 transition cursor-pointer"
          >
            <Plus className="w-6 h-6 stroke-[2.8]" />
          </button>
        </div>

        {/* 4. Lịch & Việc Hôm Nay */}
        <button
          type="button"
          onClick={() => onSelectSection('today')}
          className={`flex flex-col items-center justify-center py-1 rounded-xl transition cursor-pointer relative ${
            activeSection === 'today' ? 'text-sky-300 font-extrabold' : 'text-slate-400'
          }`}
        >
          <div className="relative">
            <Calendar className="w-5 h-5" />
            {urgentCount > 0 && (
              <span className="absolute -top-1 -right-2 min-w-[15px] h-[15px] px-1 rounded-full bg-rose-500 text-white text-[9px] font-black flex items-center justify-center">
                {urgentCount}
              </span>
            )}
          </div>
          <span className="text-[10px] mt-0.5">Lịch & Việc</span>
        </button>

        {/* 5. Hũ & Mục tiêu */}
        <button
          type="button"
          onClick={() => onSelectSection('jars')}
          className={`flex flex-col items-center justify-center py-1 rounded-xl transition cursor-pointer ${
            activeSection === 'jars' || activeSection === 'goals'
              ? 'text-amber-300 font-extrabold'
              : 'text-slate-400'
          }`}
        >
          {activeSection === 'goals' ? <Target className="w-5 h-5" /> : <Coins className="w-5 h-5" />}
          <span className="text-[10px] mt-0.5">Hũ & Mục tiêu</span>
        </button>
      </div>
    </nav>
  )
}
