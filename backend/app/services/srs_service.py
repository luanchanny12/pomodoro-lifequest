"""
Hệ thống Học Lặp Lại Ngắt Quãng (Spaced Repetition SM-2 + Active Recall) đa môn học:
- Áp dụng thuật toán SM-2 (Anki) kết hợp đường cong quên Ebbinghaus (1 -> 3 -> 7 -> 16 -> 35 ngày...).
- Hỗ trợ mọi môn học (Python, React, Thương mại điện tử, Tiếng Anh, Công thức...).
- Tự động cộng Ngọc Pha Lê (+5 💎/thẻ) khi ôn tập và trả về trạng thái đã ôn sạch 0 thẻ hay chưa.
"""
import datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.models import Player, StudyReviewCard
from app.routers.focus.common import vn_now, vn_today

PEARLS_PER_SRS_REVIEW = 5


def compute_sm2_next(
    repetitions: int,
    interval_days: int,
    ease_factor: float,
    quality: int,
    today: Optional[datetime.date] = None,
) -> Tuple[int, int, float, datetime.date, bool]:
    """
    Tính bước tiếp theo theo chuẩn SM-2 với 4 mức độ nhớ:
    - quality = 1 (Quên sạch): reset repetitions=0, interval=1 ngày, EF -= 0.30, is_lapse=True
    - quality = 3 (Khó nhớ): interval tăng nhẹ (1 -> max(1, round(iv*1.2))), EF -= 0.14
    - quality = 4 (Nhớ tốt): 1 -> 3 -> round(iv * EF), repetitions += 1
    - quality = 5 (Quá dễ): max(4, round(iv * EF * 1.3)), EF += 0.10, repetitions += 1
    """
    ref = today or vn_today()
    reps = max(0, int(repetitions or 0))
    iv = max(1, int(interval_days or 1))
    ef = max(1.3, float(ease_factor or 2.5))
    q = int(quality)

    is_lapse = False
    if q <= 2:
        new_reps = 0
        new_iv = 1
        new_ef = max(1.3, round(ef - 0.30, 2))
        is_lapse = True
    elif q == 3:
        new_reps = reps + 1
        new_iv = 1 if reps == 0 else max(2, int(round(iv * 1.2)))
        new_ef = max(1.3, round(ef - 0.14, 2))
    elif q == 4:
        if reps == 0:
            new_iv = 1
        elif reps == 1:
            new_iv = 3
        else:
            new_iv = max(iv + 1, int(round(iv * ef)))
        new_reps = reps + 1
        new_ef = round(ef, 2)
    else:
        # quality >= 5 (Quá dễ)
        if reps == 0:
            new_iv = 4
        elif reps == 1:
            new_iv = 7
        else:
            new_iv = max(iv + 2, int(round(iv * ef * 1.3)))
        new_reps = reps + 1
        new_ef = min(3.0, round(ef + 0.10, 2))

    next_date = ref + datetime.timedelta(days=new_iv)
    return new_reps, new_iv, new_ef, next_date, is_lapse


def format_review_card(card: StudyReviewCard, today: Optional[datetime.date] = None) -> Dict[str, Any]:
    ref = today or vn_today()
    is_due = bool(card.next_review_date and card.next_review_date <= ref)
    days_until = (card.next_review_date - ref).days if card.next_review_date else 0
    return {
        "id": card.id,
        "user_id": card.user_id,
        "subject": card.subject,
        "card_type": card.card_type,
        "front": card.front,
        "back": card.back,
        "hint": card.hint,
        "repetitions": int(card.repetitions or 0),
        "interval_days": int(card.interval_days or 1),
        "ease_factor": round(float(card.ease_factor or 2.5), 2),
        "next_review_date": card.next_review_date.isoformat() if card.next_review_date else ref.isoformat(),
        "is_due": is_due,
        "days_until_review": days_until,
        "is_mastered": int(card.interval_days or 0) >= 14,
        "total_reviews": int(card.total_reviews or 0),
        "lapses": int(card.lapses or 0),
        "last_reviewed_at": card.last_reviewed_at.isoformat() if card.last_reviewed_at else None,
        "created_at": card.created_at.isoformat() if card.created_at else None,
    }


def create_review_cards_bulk(
    db: Session,
    user_id: Optional[int],
    cards_data: List[Dict[str, Any]],
    due_today: bool = False,
) -> List[StudyReviewCard]:
    """Tạo 1 hoặc nhiều thẻ ôn tập SRS mới (mặc định hẹn ôn ngày mai, hoặc hôm nay nếu due_today=True)."""
    today = vn_today()
    first_due = today if due_today else (today + datetime.timedelta(days=1))
    created: List[StudyReviewCard] = []
    for raw in cards_data[:20]:
        front = str(raw.get("front") or "").strip()
        back = str(raw.get("back") or "").strip()
        if not front or not back:
            continue
        subj = str(raw.get("subject") or "Tổng hợp").strip()[:80] or "Tổng hợp"
        ctype = str(raw.get("card_type") or "concept").strip().lower()
        if ctype not in ("concept", "vocab"):
            ctype = "vocab" if any(w in subj.lower() for w in ("tiếng anh", "english", "ielts", "từ vựng")) else "concept"
        hint = str(raw.get("hint") or "").strip()[:300] or None

        card = StudyReviewCard(
            user_id=user_id,
            subject=subj,
            card_type=ctype,
            front=front[:600],
            back=back[:1500],
            hint=hint,
            repetitions=0,
            interval_days=1,
            ease_factor=2.5,
            next_review_date=first_due,
            total_reviews=0,
            lapses=0,
            is_active=True,
        )
        db.add(card)
        created.append(card)

    if created:
        db.commit()
        for c in created:
            db.refresh(c)
    return created


def get_due_cards(
    db: Session,
    user_id: Optional[int],
    subject: Optional[str] = None,
    today: Optional[datetime.date] = None,
    limit: int = 50,
) -> List[StudyReviewCard]:
    ref = today or vn_today()
    q = db.query(StudyReviewCard).filter(
        StudyReviewCard.user_id == user_id if user_id else StudyReviewCard.user_id.is_(None),
        StudyReviewCard.is_active == True,
        StudyReviewCard.next_review_date <= ref,
    )
    if subject and subject.strip():
        q = q.filter(StudyReviewCard.subject == subject.strip())
    return q.order_by(StudyReviewCard.next_review_date.asc(), StudyReviewCard.id.asc()).limit(limit).all()


def get_srs_summary_stats(
    db: Session,
    user_id: Optional[int],
    today: Optional[datetime.date] = None,
) -> Dict[str, Any]:
    """Thống kê tổng quan + tách riêng từng Bộ Thẻ theo Môn Học (Subject Decks)."""
    ref = today or vn_today()
    rows = (
        db.query(StudyReviewCard)
        .filter(
            StudyReviewCard.user_id == user_id if user_id else StudyReviewCard.user_id.is_(None),
            StudyReviewCard.is_active == True,
        )
        .order_by(StudyReviewCard.subject.asc(), StudyReviewCard.next_review_date.asc())
        .all()
    )

    due_total = 0
    mastered_total = 0
    reviewed_today_total = 0
    decks_map: Dict[str, Dict[str, Any]] = {}

    for c in rows:
        subj = (c.subject or "Tổng hợp").strip()
        is_due = bool(c.next_review_date and c.next_review_date <= ref)
        is_mastered = int(c.interval_days or 0) >= 14
        rev_today = bool(c.last_reviewed_at and c.last_reviewed_at.date() == ref)

        if is_due:
            due_total += 1
        if is_mastered:
            mastered_total += 1
        if rev_today:
            reviewed_today_total += 1

        d = decks_map.setdefault(
            subj,
            {
                "subject": subj,
                "total_cards": 0,
                "due_cards": 0,
                "mastered_cards": 0,
                "card_type": c.card_type or "concept",
            },
        )
        d["total_cards"] += 1
        if is_due:
            d["due_cards"] += 1
        if is_mastered:
            d["mastered_cards"] += 1

    decks = sorted(decks_map.values(), key=lambda x: (-x["due_cards"], -x["total_cards"], x["subject"].lower()))
    return {
        "total_cards": len(rows),
        "due_today": due_total,
        "mastered_cards": mastered_total,
        "reviewed_today": reviewed_today_total,
        "all_done_today": len(rows) > 0 and due_total == 0,
        "decks": decks,
    }


def submit_card_review(
    db: Session,
    card: StudyReviewCard,
    quality: int,
    today: Optional[datetime.date] = None,
) -> Dict[str, Any]:
    """Chấm điểm SM-2 cho 1 thẻ, cộng +5 💎 Ngọc Pha Lê và kiểm tra còn bao nhiêu thẻ đến hạn."""
    ref = today or vn_today()
    new_reps, new_iv, new_ef, next_date, is_lapse = compute_sm2_next(
        repetitions=card.repetitions or 0,
        interval_days=card.interval_days or 1,
        ease_factor=card.ease_factor or 2.5,
        quality=quality,
        today=ref,
    )
    card.repetitions = new_reps
    card.interval_days = new_iv
    card.ease_factor = new_ef
    card.next_review_date = next_date
    card.last_reviewed_at = vn_now()
    card.total_reviews = int(card.total_reviews or 0) + 1
    if is_lapse:
        card.lapses = int(card.lapses or 0) + 1

    pearls_awarded = PEARLS_PER_SRS_REVIEW
    if card.user_id:
        player = db.query(Player).filter(Player.user_id == card.user_id).first()
        if player:
            player.coins = int(getattr(player, "coins", 0) or 0) + pearls_awarded

    db.commit()
    db.refresh(card)

    remaining_due = len(get_due_cards(db, card.user_id, today=ref, limit=200))
    return {
        "card": format_review_card(card, today=ref),
        "pearls_awarded": pearls_awarded,
        "next_interval_days": new_iv,
        "next_review_date": next_date.isoformat(),
        "remaining_due_today": remaining_due,
        "all_done_today": remaining_due == 0,
    }
