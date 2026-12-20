"""
REST API Học Lặp Lại Ngắt Quãng (Spaced Repetition SM-2) đồng bộ 2 chiều giữa Web và Bot Telegram.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import StudyReviewCard
from app.models_auth import User
from app.routers.auth import get_current_user_optional
from app.routers.focus.common import _get_real_user, _verify_resource_ownership
from app.services.srs_service import (
    create_review_cards_bulk,
    format_review_card,
    get_due_cards,
    get_srs_summary_stats,
    submit_card_review,
)

router = APIRouter()


class ReviewCardCreate(BaseModel):
    subject: str = "Tổng hợp"
    card_type: str = "concept"
    front: str
    back: str
    hint: Optional[str] = None
    due_today: bool = True


class ReviewSubmitRequest(BaseModel):
    quality: int  # 1 (Quên), 3 (Khó), 4 (Nhớ tốt), 5 (Quá dễ)


@router.get("/summary")
def get_srs_summary(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    real_user = _get_real_user(user)
    uid = real_user.id if real_user else None
    return get_srs_summary_stats(db, uid)


@router.get("/cards")
def list_srs_cards(
    subject: Optional[str] = Query(None),
    due_only: bool = Query(False),
    limit: int = Query(100, ge=1, le=300),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    real_user = _get_real_user(user)
    uid = real_user.id if real_user else None
    if due_only:
        rows = get_due_cards(db, uid, subject=subject, limit=limit)
    else:
        q = db.query(StudyReviewCard).filter(
            StudyReviewCard.user_id == uid if uid else StudyReviewCard.user_id.is_(None),
            StudyReviewCard.is_active == True,
        )
        if subject and subject.strip():
            q = q.filter(StudyReviewCard.subject == subject.strip())
        rows = q.order_by(StudyReviewCard.next_review_date.asc(), StudyReviewCard.id.desc()).limit(limit).all()
    return [format_review_card(c) for c in rows]


@router.post("/cards", status_code=201)
def create_srs_card(
    payload: ReviewCardCreate,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    real_user = _get_real_user(user)
    uid = real_user.id if real_user else None
    if not payload.front.strip() or not payload.back.strip():
        raise HTTPException(status_code=400, detail="Vui lòng nhập cả Mặt trước (Câu hỏi/Từ) và Mặt sau (Đáp án)!")
    created = create_review_cards_bulk(
        db,
        uid,
        [payload.model_dump()],
        due_today=payload.due_today,
    )
    if not created:
        raise HTTPException(status_code=400, detail="Không thể tạo thẻ ôn tập!")
    return format_review_card(created[0])


@router.post("/cards/{card_id}/review")
def review_srs_card(
    card_id: int,
    payload: ReviewSubmitRequest,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    if payload.quality not in (1, 2, 3, 4, 5):
        raise HTTPException(status_code=400, detail="Mức độ nhớ quality phải nằm trong 1..5!")
    card = db.query(StudyReviewCard).filter(StudyReviewCard.id == card_id, StudyReviewCard.is_active == True).first()
    if not card:
        raise HTTPException(status_code=404, detail="Không tìm thấy thẻ ôn tập!")
    _verify_resource_ownership(card, user)
    return submit_card_review(db, card, payload.quality)


@router.delete("/cards/{card_id}")
def delete_srs_card(
    card_id: int,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    card = db.query(StudyReviewCard).filter(StudyReviewCard.id == card_id, StudyReviewCard.is_active == True).first()
    if not card:
        raise HTTPException(status_code=404, detail="Không tìm thấy thẻ ôn tập!")
    _verify_resource_ownership(card, user)
    card.is_active = False
    db.commit()
    return {"status": "deleted", "id": card_id}
