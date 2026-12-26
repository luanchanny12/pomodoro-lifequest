import datetime

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import (
    DailyMatrixTask,
    NotificationSetting,
    SchoolClassAttendance,
    SchoolClassSchedule,
)
from app.models_auth import User
from app.routers.focus import telegram_chat
from app.routers.focus.common import vn_today
from app.routers.notifications import ensure_ios_shortcut_token
from app.services import telegram_ai_service as ai_svc
from tests.test_telegram_ai_chat import tg_ai_user  # noqa: F401

client = TestClient(app)


def test_14_day_exact_calendar_reasoning_and_holiday_cancelled(tg_ai_user):
    uid = tg_ai_user["user_id"]
    today = vn_today()
    future_d = today + datetime.timedelta(days=5)
    holiday_d = today + datetime.timedelta(days=3)

    db = SessionLocal()
    try:
        db.query(DailyMatrixTask).filter(DailyMatrixTask.user_id == uid).delete()
        db.query(SchoolClassAttendance).filter(SchoolClassAttendance.user_id == uid).delete()
        db.query(SchoolClassSchedule).filter(SchoolClassSchedule.user_id == uid).delete()

        # Schedule a class on holiday_d's weekday, then cancel holiday_d
        sc = SchoolClassSchedule(
            user_id=uid,
            school_name="Đại Học Phenikaa",
            course_name="Lập trình Python Nâng Cao",
            day_of_week=holiday_d.weekday() + 2,
            start_time="09:30",
            end_time="12:10",
            room="A6-201",
            start_date=today,
            end_date=today + datetime.timedelta(days=20),
            is_active=True,
        )
        db.add(sc)
        db.flush()
        db.add(
            SchoolClassAttendance(
                user_id=uid,
                schedule_id=sc.id,
                class_date=holiday_d,
                status="cancelled",
            )
        )
        # Future timed task on today + 5
        db.add(
            DailyMatrixTask(
                user_id=uid,
                title="Nộp bài tập lớn Python",
                date=future_d,
                scheduled_time="07:30",
                quadrant=1,
                is_completed=False,
            )
        )
        db.commit()

        user_obj = db.query(User).filter(User.id == uid).first()
        ctx = ai_svc.build_user_live_context(db, user_obj)
    finally:
        db.close()

    assert "[BẢN ĐỒ LỊCH CHÍNH XÁC TỪNG NGÀY — 14 NGÀY TỚI" in ctx
    assert f"[{holiday_d.isoformat()}]" in ctx
    assert "🚫 NGHỈ LỄ/HỦY: Lập trình Python Nâng Cao" in ctx
    assert f"[{future_d.isoformat()}]" in ctx
    assert "⏰ 07:30" in ctx and "Nộp bài tập lớn Python" in ctx


def test_timed_add_task_ios_alarm_api_dedup_and_baothuc_cmd(tg_ai_user, monkeypatch):
    uid = tg_ai_user["user_id"]
    chat_id = tg_ai_user["chat_id"]
    tomorrow = vn_today() + datetime.timedelta(days=1)

    db = SessionLocal()
    try:
        db.query(DailyMatrixTask).filter(DailyMatrixTask.user_id == uid).delete()
        db.commit()
        user_obj = db.query(User).filter(User.id == uid).first()
        setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == uid).first()
        ios_tok = ensure_ios_shortcut_token(db, setting)

        monkeypatch.setattr(
            ai_svc,
            "call_gemini_telegram_agent",
            lambda *a, **k: {
                "reply": "Okela tui lên lịch 07:30 sáng mai nộp bài cho Luân rồi nha!",
                "actions": [
                    {
                        "mode": "EXECUTE",
                        "type": "ADD_TASK",
                        "title": "Đi nộp bài thực hành",
                        "date": tomorrow.isoformat(),
                        "start_time": "7:30",
                        "quadrant": 1,
                    }
                ],
            },
        )
        res = ai_svc.handle_natural_telegram_conversation(
            db=db,
            user=user_obj,
            chat_id=chat_id,
            user_text="Mai 7h30 nhắc tui đi nộp bài thực hành",
            update_id=997001,
        )
        kb = res["reply_markup"]["inline_keyboard"]
        assert kb[0][0]["callback_data"].startswith("ai_undo_")
        assert "Đặt báo thức 07:30 trên iPhone" in kb[1][0]["text"]
        assert "ios-shortcut-trigger?name=SyncLifeQuestAlarm" in kb[1][0]["url"]
    finally:
        db.close()

    # 1st call to /api/notifications/ios-alarms -> returns the 07:30 task alarm (with datetime_str) and auto-acks
    r1 = client.get(
        "/api/notifications/ios-alarms",
        params={"token": ios_tok, "auto_ack": True, "include_school": False},
    )
    assert r1.status_code == 200
    alarms1 = r1.json()["alarms"]
    assert any(
        a["time"] == "07:30"
        and a["datetime_str"] == f"{tomorrow.isoformat()} 07:30"
        and "Đi nộp bài thực hành" in a["label"]
        for a in alarms1
    )

    # 2nd call -> task alarm already acked, no duplicate!
    r2 = client.get(
        "/api/notifications/ios-alarms",
        params={"token": ios_tok, "auto_ack": True, "include_school": False},
    )
    assert r2.status_code == 200
    assert not any("Đi nộp bài thực hành" in a["label"] for a in r2.json()["alarms"])

    # Trigger HTML redirect check
    r_trig = client.get("/api/notifications/ios-shortcut-trigger", params={"name": "SyncLifeQuestAlarm"})
    assert r_trig.status_code == 200
    assert "shortcuts://run-shortcut?name=SyncLifeQuestAlarm" in r_trig.text

    # /baothuc command check -> returns BOTH separate links (include_school=false & include_school=true)
    sent = []
    monkeypatch.setattr(
        telegram_chat,
        "send_telegram_interactive_msg",
        lambda tok, cid, txt, reply_markup=None, **kw: sent.append({"text": txt, "kb": reply_markup}) or {"ok": True},
    )
    db2 = SessionLocal()
    try:
        telegram_chat.process_telegram_update_payload(
            {"update_id": 997002, "message": {"chat": {"id": int(chat_id)}, "text": "/baothuc"}},
            db2,
        )
        telegram_chat.process_telegram_update_payload(
            {"update_id": 997003, "message": {"chat": {"id": int(chat_id)}, "text": "/baothuc test"}},
            db2,
        )
    finally:
        db2.close()

    assert len(sent) == 2
    assert ios_tok in sent[0]["text"]
    assert "include_school=false" in sent[0]["text"]
    assert "include_school=true" in sent[0]["text"]
    assert "SyncLifeQuestAlarm" in sent[0]["text"]
    assert "ĐÃ XẾP BÁO THỨC TEST" in sent[1]["text"]

    # Calling /api/notifications/ios-alarms right after /baothuc test returns the test alarm with datetime_str
    r_test = client.get(
        "/api/notifications/ios-alarms",
        params={"token": ios_tok, "auto_ack": True, "include_school": False},
    )
    assert r_test.status_code == 200
    test_alarms = r_test.json()["alarms"]
    assert any(
        "Test báo thức iPhone từ Telegram" in a["label"] and a.get("datetime_str")
        for a in test_alarms
    )
