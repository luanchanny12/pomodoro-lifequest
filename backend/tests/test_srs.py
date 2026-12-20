import datetime

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import StudyReviewCard
from app.routers.focus import telegram_chat
from app.services import telegram_ai_service as ai_svc
from app.services.srs_service import compute_sm2_next
from tests.test_telegram_ai_chat import tg_ai_user  # noqa: F401

client = TestClient(app)


def test_sm2_algorithm_progression_and_lapse():
    base = datetime.date(2026, 12, 20)
    # 1st good review -> +1d
    r1, iv1, ef1, d1, lapse1 = compute_sm2_next(0, 1, 2.5, quality=4, today=base)
    assert (r1, iv1, lapse1) == (1, 1, False)
    assert d1 == base + datetime.timedelta(days=1)

    # 2nd good review -> +3d
    r2, iv2, ef2, d2, lapse2 = compute_sm2_next(r1, iv1, ef1, quality=4, today=d1)
    assert (r2, iv2, lapse2) == (2, 3, False)

    # 3rd good review -> round(3 * 2.5) = 8d
    r3, iv3, ef3, d3, lapse3 = compute_sm2_next(r2, iv2, ef2, quality=4, today=d2)
    assert r3 == 3 and iv3 >= 7 and lapse3 is False

    # Easy review -> higher EF & interval
    r4, iv4, ef4, _, _ = compute_sm2_next(r3, iv3, ef3, quality=5, today=d3)
    assert ef4 > ef3 and iv4 > iv3

    # Forgot (quality=1) -> reset repetitions=0, interval=1, EF decreases
    rf, ivf, eff, _, lapsef = compute_sm2_next(r4, iv4, ef4, quality=1, today=d3)
    assert (rf, ivf, lapsef) == (0, 1, True)
    assert eff < ef4 and eff >= 1.3


def test_srs_rest_api_multi_subject_decks_and_telegram_quiz_flow(tg_ai_user, monkeypatch):
    headers = tg_ai_user["headers"]
    chat_id = tg_ai_user["chat_id"]
    uid = tg_ai_user["user_id"]

    # Clean old cards for user
    db = SessionLocal()
    try:
        db.query(StudyReviewCard).filter(StudyReviewCard.user_id == uid).delete()
        db.commit()
    finally:
        db.close()

    # 1. Create cards across 2 subjects (Python + TMĐT — no English required!)
    c1 = client.post(
        "/api/srs/cards",
        headers=headers,
        json={
            "subject": "Python",
            "front": "List comprehension khác gì vòng lặp for thường?",
            "back": "[x for x in lst if cond] gọn hơn và nhanh hơn append.",
            "hint": "Nghĩ tới cú pháp ngoặc vuông []",
            "due_today": True,
        },
    )
    assert c1.status_code == 201
    c2 = client.post(
        "/api/srs/cards",
        headers=headers,
        json={
            "subject": "Thương mại điện tử",
            "front": "Phân biệt B2B và B2C?",
            "back": "B2B bán cho doanh nghiệp, B2C bán trực tiếp cho người tiêu dùng.",
            "due_today": True,
        },
    )
    assert c2.status_code == 201

    # Verify Subject Decks separation via summary & filter
    summary = client.get("/api/srs/summary", headers=headers).json()
    assert summary["total_cards"] == 2
    assert summary["due_today"] == 2
    deck_subjects = {d["subject"] for d in summary["decks"]}
    assert deck_subjects == {"Python", "Thương mại điện tử"}

    py_cards = client.get("/api/srs/cards", params={"subject": "Python"}, headers=headers).json()
    assert len(py_cards) == 1 and py_cards[0]["subject"] == "Python"

    # 2. Review card 1 via REST API (quality=4)
    rev1 = client.post(f"/api/srs/cards/{c1.json()['id']}/review", headers=headers, json={"quality": 4})
    assert rev1.status_code == 200
    assert rev1.json()["pearls_awarded"] == 5
    assert rev1.json()["remaining_due_today"] == 1

    # 3. Review remaining card via Telegram /ontap -> srs_show -> srs_rate -> "HỌC KIẾN THỨC MỚI TIẾP ĐI NÀO!"
    sent = []
    edited = []
    monkeypatch.setattr(telegram_chat, "answer_telegram_callback", lambda *a, **k: True)
    monkeypatch.setattr(
        telegram_chat,
        "send_telegram_interactive_msg",
        lambda tok, cid, text, reply_markup=None, **kw: sent.append({"text": text, "kb": reply_markup}) or {"ok": True},
    )
    monkeypatch.setattr(
        telegram_chat,
        "edit_telegram_msg",
        lambda tok, cid, mid, text, reply_markup=None: edited.append({"text": text, "kb": reply_markup}) or {"ok": True},
    )

    db2 = SessionLocal()
    try:
        telegram_chat.process_telegram_update_payload(
            {"update_id": 996001, "message": {"chat": {"id": int(chat_id)}, "text": "/ontap"}},
            db2,
        )
        assert len(sent) == 1
        assert "Phân biệt B2B và B2C" in sent[0]["text"]
        card2_id = c2.json()["id"]

        # Tap srs_show_<id>
        telegram_chat.process_telegram_update_payload(
            {
                "update_id": 996002,
                "callback_query": {
                    "id": "cq_srs_show",
                    "data": f"srs_show_{card2_id}",
                    "message": {"message_id": 801, "chat": {"id": int(chat_id)}, "text": "q"},
                },
            },
            db2,
        )
        assert len(edited) == 1 and "B2B bán cho doanh nghiệp" in edited[0]["text"]

        # Tap srs_rate_<id>_4 -> finishes last card and sends "HỌC KIẾN THỨC MỚI TIẾP ĐI NÀO!" + Pomodoro buttons
        telegram_chat.process_telegram_update_payload(
            {
                "update_id": 996003,
                "callback_query": {
                    "id": "cq_srs_rate",
                    "data": f"srs_rate_{card2_id}_4",
                    "message": {"message_id": 801, "chat": {"id": int(chat_id)}, "text": "q"},
                },
            },
            db2,
        )
        assert len(sent) == 2
        assert "HỌC KIẾN THỨC MỚI TIẾP ĐI NÀO" in sent[1]["text"]
        assert sent[1]["kb"]["inline_keyboard"][0][0]["callback_data"] == "pomostart_25_0"
    finally:
        db2.close()
