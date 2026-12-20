import React, { useEffect, useMemo, useState } from 'react'
import {
  Brain,
  CheckCircle2,
  Eye,
  FolderOpen,
  Lightbulb,
  Plus,
  RefreshCw,
  Rocket,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { toast } from 'sonner'
import {
  focusService,
  type SrsSummaryResponse,
  type StudyReviewCard,
} from '@/services/focusService'

interface SpacedRepetitionTabProps {
  onStartNewStudy?: () => void
}

export const SpacedRepetitionTab: React.FC<SpacedRepetitionTabProps> = ({ onStartNewStudy }) => {
  const [summary, setSummary] = useState<SrsSummaryResponse | null>(null)
  const [selectedSubject, setSelectedSubject] = useState<string>('') // '' = tất cả môn
  const [cards, setCards] = useState<StudyReviewCard[]>([])
  const [loading, setLoading] = useState<boolean>(true)

  // Flashcard study mode state
  const [studyingDue, setStudyingDue] = useState<boolean>(false)
  const [showHint, setShowHint] = useState<boolean>(false)
  const [showBack, setShowBack] = useState<boolean>(false)
  const [submittingReview, setSubmittingReview] = useState<boolean>(false)

  // Add new card form
  const [showAddForm, setShowAddForm] = useState<boolean>(false)
  const [newSubject, setNewSubject] = useState<string>('')
  const [newFront, setNewFront] = useState<string>('')
  const [newBack, setNewBack] = useState<string>('')
  const [newHint, setNewHint] = useState<string>('')
  const [savingCard, setSavingCard] = useState<boolean>(false)

  const loadData = async (subj: string = selectedSubject) => {
    setLoading(true)
    try {
      const [sumRes, cardsRes] = await Promise.all([
        focusService.getSrsSummary(),
        focusService.getSrsCards(subj || undefined, false),
      ])
      setSummary(sumRes)
      setCards(cardsRes)
      if (!subj && sumRes.decks.length > 0 && !selectedSubject) {
        // Giữ chế độ chọn môn linh hoạt; mặc định chọn môn đầu tiên nếu đang có môn
      }
    } catch {
      toast.error('Không thể tải kho thẻ ôn tập SRS!')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadData(selectedSubject)
  }, [selectedSubject])

  const dueCardsInView = useMemo(() => cards.filter((c) => c.is_due), [cards])
  const currentCard = dueCardsInView[0] || null

  const handleRateCard = async (quality: 1 | 3 | 4 | 5) => {
    if (!currentCard || submittingReview) return
    setSubmittingReview(true)
    try {
      const res = await focusService.reviewSrsCard(currentCard.id, quality)
      const labels: Record<number, string> = {
        1: '😵 Quên',
        3: '😓 Khó nhớ',
        4: '🙂 Nhớ tốt',
        5: '🚀 Quá dễ',
      }
      toast.success(
        `${labels[quality]} • Hẹn ôn sau ${res.next_interval_days} ngày (+${res.pearls_awarded} 💎)`
      )
      setShowBack(false)
      setShowHint(false)
      await loadData(selectedSubject)
      if (res.all_done_today) {
        setStudyingDue(false)
      }
    } catch {
      toast.error('Không thể lưu kết quả ôn tập!')
    } finally {
      setSubmittingReview(false)
    }
  }

  const handleCreateCard = async (e: React.FormEvent) => {
    e.preventDefault()
    const subj = (newSubject || selectedSubject || 'Tổng hợp').trim()
    if (!newFront.trim() || !newBack.trim()) {
      toast.error('Nhập đủ Câu hỏi/Từ vựng và Đáp án nhé!')
      return
    }
    setSavingCard(true)
    try {
      await focusService.createSrsCard({
        subject: subj,
        front: newFront.trim(),
        back: newBack.trim(),
        hint: newHint.trim() || undefined,
        due_today: true,
      })
      toast.success(`Đã thêm thẻ mới vào môn "${subj}"!`)
      setNewFront('')
      setNewBack('')
      setNewHint('')
      setShowAddForm(false)
      setSelectedSubject(subj)
      await loadData(subj)
    } catch {
      toast.error('Không thể tạo thẻ mới!')
    } finally {
      setSavingCard(false)
    }
  }

  const handleDeleteCard = async (cardId: number) => {
    try {
      await focusService.deleteSrsCard(cardId)
      toast.success('Đã xóa thẻ ôn tập!')
      await loadData(selectedSubject)
    } catch {
      toast.error('Không thể xóa thẻ!')
    }
  }

  const decks = summary?.decks || []

  return (
    <div className="space-y-4 text-white">
      {/* Header + 3 chỉ số tổng quan */}
      <div className="rounded-2xl bg-slate-900/80 border border-white/15 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm sm:text-base font-extrabold flex items-center gap-2 text-cyan-200">
              <Brain className="w-4 h-4 text-cyan-400" />
              <span>Kho Thẻ Ôn Tập Lặp Lại Ngắt Quãng (SM-2)</span>
            </h3>
            <p className="text-[11px] text-white/60">
              Đồng bộ 2 chiều với phòng Telegram <b>🧠 Ôn tập &amp; Ghi nhớ</b> • Tách riêng từng môn học
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setNewSubject(selectedSubject || '')
                setShowAddForm((v) => !v)
              }}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-bold text-xs cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Thêm thẻ</span>
            </button>
            <button
              type="button"
              onClick={() => loadData(selectedSubject)}
              className="p-1.5 rounded-xl bg-white/10 hover:bg-white/20 text-white/80 cursor-pointer"
              title="Làm mới"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        <div className="grid grid-cols-3 gap-2">
          <div className="p-2.5 rounded-xl bg-rose-500/15 border border-rose-400/30">
            <div className="text-[10px] font-bold text-rose-200">Cần ôn hôm nay</div>
            <div className="text-lg font-black font-mono text-rose-300">{summary?.due_today ?? 0}</div>
          </div>
          <div className="p-2.5 rounded-xl bg-sky-500/15 border border-sky-400/30">
            <div className="text-[10px] font-bold text-sky-200">Tổng số thẻ</div>
            <div className="text-lg font-black font-mono text-sky-300">{summary?.total_cards ?? 0}</div>
          </div>
          <div className="p-2.5 rounded-xl bg-emerald-500/15 border border-emerald-400/30">
            <div className="text-[10px] font-bold text-emerald-200">Thuộc sâu (≥14d)</div>
            <div className="text-lg font-black font-mono text-emerald-300">{summary?.mastered_cards ?? 0}</div>
          </div>
        </div>
      </div>

      {/* Form thêm thẻ mới */}
      {showAddForm && (
        <form
          onSubmit={handleCreateCard}
          className="rounded-2xl bg-slate-900/90 border border-cyan-400/40 p-4 space-y-2.5"
        >
          <div className="text-xs font-extrabold text-cyan-300">➕ Tạo thẻ kiến thức / từ vựng mới</div>
          <input
            type="text"
            value={newSubject}
            onChange={(e) => setNewSubject(e.target.value)}
            placeholder="Tên môn học (VD: Python, Thương mại điện tử, Tiếng Anh...)"
            className="w-full px-3 py-2 rounded-xl bg-black/40 border border-white/15 text-xs text-white"
            required
          />
          <textarea
            rows={2}
            value={newFront}
            onChange={(e) => setNewFront(e.target.value)}
            placeholder="Mặt trước: Câu hỏi kiểm tra hiểu sâu hoặc Từ vựng..."
            className="w-full px-3 py-2 rounded-xl bg-black/40 border border-white/15 text-xs text-white"
            required
          />
          <textarea
            rows={2}
            value={newBack}
            onChange={(e) => setNewBack(e.target.value)}
            placeholder="Mặt sau: Đáp án ngắn gọn, code mẫu hoặc nghĩa + ví dụ..."
            className="w-full px-3 py-2 rounded-xl bg-black/40 border border-white/15 text-xs text-white"
            required
          />
          <input
            type="text"
            value={newHint}
            onChange={(e) => setNewHint(e.target.value)}
            placeholder="Gợi ý nhỏ khi bí (không bắt buộc)"
            className="w-full px-3 py-2 rounded-xl bg-black/40 border border-white/15 text-xs text-white"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowAddForm(false)}
              className="px-3 py-1.5 rounded-xl bg-white/10 text-xs font-bold cursor-pointer"
            >
              Hủy
            </button>
            <button
              type="submit"
              disabled={savingCard}
              className="px-4 py-1.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold cursor-pointer"
            >
              {savingCard ? 'Đang lưu...' : '✅ Lưu thẻ'}
            </button>
          </div>
        </form>
      )}

      {/* Tách riêng từng Bộ Thẻ theo Môn Học (Subject Decks) */}
      <div className="rounded-2xl bg-slate-900/80 border border-white/15 p-3.5 space-y-2.5">
        <div className="text-xs font-bold text-white/80 flex items-center gap-1.5">
          <FolderOpen className="w-3.5 h-3.5 text-amber-400" />
          <span>Bộ thẻ tách riêng theo từng môn ({decks.length} môn)</span>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => {
              setSelectedSubject('')
              setStudyingDue(false)
            }}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold transition cursor-pointer ${
              selectedSubject === ''
                ? 'bg-white text-slate-950 shadow'
                : 'bg-white/10 text-white/80 hover:bg-white/15'
            }`}
          >
            📚 Tất cả môn ({summary?.total_cards ?? 0})
          </button>
          {decks.map((d) => (
            <button
              key={d.subject}
              type="button"
              onClick={() => {
                setSelectedSubject(d.subject)
                setStudyingDue(false)
              }}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold transition flex items-center gap-1.5 cursor-pointer ${
                selectedSubject === d.subject
                  ? 'bg-cyan-400 text-slate-950 shadow'
                  : 'bg-white/10 text-white/85 hover:bg-white/15'
              }`}
            >
              <span>{d.card_type === 'vocab' ? '🇬🇧' : '💻'} {d.subject}</span>
              <span className="text-[10px] px-1.5 py-0.5 rounded-md bg-black/25">
                {d.due_cards > 0 ? `${d.due_cards} cần ôn / ` : ''}
                {d.total_cards}
              </span>
            </button>
          ))}
        </div>
      </div>

      {/* Banner chúc mừng khi ôn sạch + Gợi nhắc học mới */}
      {summary && summary.all_done_today && (
        <div className="rounded-2xl bg-gradient-to-r from-emerald-500/20 to-cyan-500/20 border border-emerald-400/40 p-4 flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-0.5">
            <div className="text-sm font-extrabold text-emerald-200 flex items-center gap-1.5">
              <CheckCircle2 className="w-4 h-4 text-emerald-400" />
              <span>🎉 Ôn hết sạch thẻ hôm nay rồi!</span>
            </div>
            <p className="text-xs text-white/75">
              Não đang vào guồng rất tốt — chuyển sang Pomodoro để học kiến thức mới tiếp đi nào!
            </p>
          </div>
          {onStartNewStudy && (
            <button
              type="button"
              onClick={onStartNewStudy}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-400 hover:bg-emerald-300 text-slate-950 text-xs font-extrabold cursor-pointer"
            >
              <Rocket className="w-3.5 h-3.5" />
              <span>Học kiến thức mới ngay →</span>
            </button>
          )}
        </div>
      )}

      {/* Chế độ Lật Thẻ (Flashcard Flip) ngay trên Web */}
      {dueCardsInView.length > 0 && (
        <div className="rounded-2xl bg-slate-900/90 border border-amber-400/40 p-4 space-y-3">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-extrabold text-amber-300 flex items-center gap-1.5">
              <Sparkles className="w-4 h-4" />
              <span>
                {selectedSubject ? `Ôn môn ${selectedSubject}` : 'Ôn thẻ đến hạn'} ({dueCardsInView.length} thẻ)
              </span>
            </span>
            {!studyingDue && (
              <button
                type="button"
                onClick={() => {
                  setStudyingDue(true)
                  setShowBack(false)
                  setShowHint(false)
                }}
                className="px-3 py-1.5 rounded-xl bg-amber-400 hover:bg-amber-300 text-slate-950 text-xs font-extrabold cursor-pointer"
              >
                🎯 Bắt đầu lật thẻ
              </button>
            )}
          </div>

          {studyingDue && currentCard && (
            <div className="space-y-3 pt-1">
              <div className="p-4 rounded-xl bg-black/45 border border-white/15 space-y-2">
                <div className="text-[11px] font-bold text-cyan-300">
                  Môn: {currentCard.subject} • Lần nhớ liên tiếp: {currentCard.repetitions}
                </div>
                <div className="text-sm sm:text-base font-bold text-white whitespace-pre-wrap">
                  {currentCard.front}
                </div>
                {showHint && currentCard.hint && (
                  <div className="text-xs text-amber-200/90 italic pt-1">
                    💡 Gợi ý: {currentCard.hint}
                  </div>
                )}
                {showBack && (
                  <div className="mt-3 pt-3 border-t border-white/15 text-xs sm:text-sm text-emerald-200 whitespace-pre-wrap">
                    <div className="text-[11px] font-bold text-emerald-400 mb-1">✅ Đáp án &amp; Giải thích:</div>
                    {currentCard.back}
                  </div>
                )}
              </div>

              {!showBack ? (
                <div className="flex flex-wrap gap-2">
                  {currentCard.hint && !showHint && (
                    <button
                      type="button"
                      onClick={() => setShowHint(true)}
                      className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white/10 hover:bg-white/20 text-xs font-bold cursor-pointer"
                    >
                      <Lightbulb className="w-3.5 h-3.5 text-amber-300" />
                      <span>Hiện gợi ý</span>
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setShowBack(true)}
                    className="flex-1 inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-cyan-400 hover:bg-cyan-300 text-slate-950 text-xs font-extrabold cursor-pointer"
                  >
                    <Eye className="w-3.5 h-3.5" />
                    <span>👀 Xem đáp án</span>
                  </button>
                </div>
              ) : (
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  <button
                    type="button"
                    disabled={submittingReview}
                    onClick={() => handleRateCard(1)}
                    className="px-3 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-white text-xs font-extrabold cursor-pointer"
                  >
                    😵 Quên (1d)
                  </button>
                  <button
                    type="button"
                    disabled={submittingReview}
                    onClick={() => handleRateCard(3)}
                    className="px-3 py-2 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-extrabold cursor-pointer"
                  >
                    😓 Khó nhớ
                  </button>
                  <button
                    type="button"
                    disabled={submittingReview}
                    onClick={() => handleRateCard(4)}
                    className="px-3 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold cursor-pointer"
                  >
                    🙂 Nhớ tốt
                  </button>
                  <button
                    type="button"
                    disabled={submittingReview}
                    onClick={() => handleRateCard(5)}
                    className="px-3 py-2 rounded-xl bg-cyan-400 hover:bg-cyan-300 text-slate-950 text-xs font-extrabold cursor-pointer"
                  >
                    🚀 Quá dễ
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Danh sách thẻ của môn đang chọn */}
      <div className="rounded-2xl bg-slate-900/80 border border-white/15 p-3.5 space-y-2">
        <div className="text-xs font-bold text-white/80">
          {selectedSubject ? `Danh sách thẻ môn "${selectedSubject}"` : 'Danh sách tất cả thẻ'} ({cards.length})
        </div>
        {cards.length === 0 ? (
          <div className="py-6 text-center text-xs text-white/55">
            Chưa có thẻ nào. Hãy nhắn trong phòng Telegram <b>🧠 Ôn tập &amp; Ghi nhớ</b> (VD: <i>&quot;nay tôi vừa học Python&quot;</i>) hoặc bấm <b>+ Thêm thẻ</b> ở trên!
          </div>
        ) : (
          <div className="space-y-2 max-h-[360px] overflow-y-auto pr-1">
            {cards.map((c) => (
              <div
                key={c.id}
                className="p-3 rounded-xl bg-black/35 border border-white/10 flex items-start justify-between gap-2"
              >
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
                    <span className="px-2 py-0.5 rounded-md bg-cyan-500/20 text-cyan-200 font-bold">
                      {c.subject}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-md font-bold ${
                        c.is_due
                          ? 'bg-rose-500/25 text-rose-200'
                          : c.is_mastered
                          ? 'bg-emerald-500/25 text-emerald-200'
                          : 'bg-white/10 text-white/70'
                      }`}
                    >
                      {c.is_due ? '⏰ Cần ôn hôm nay' : `📅 Ôn lại: ${c.next_review_date} (${c.interval_days}d)`}
                    </span>
                  </div>
                  <div className="text-xs font-bold text-white">{c.front}</div>
                  <div className="text-[11px] text-white/65 line-clamp-2">{c.back}</div>
                </div>
                <button
                  type="button"
                  onClick={() => handleDeleteCard(c.id)}
                  className="p-1.5 rounded-lg text-white/40 hover:text-rose-400 hover:bg-rose-500/10 cursor-pointer shrink-0"
                  title="Xóa thẻ"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
