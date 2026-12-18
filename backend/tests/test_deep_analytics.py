import datetime

from fastapi.testclient import TestClient

from app.ai import gemini_pool
from app.database import SessionLocal
from app.main import app
from app.models import StudyGoal, StudySessionLog, TetEarningPlan
from app.routers.focus.common import vn_today
from app.services.deep_analytics_engine import (
    compute_multidimensional_forecast,
    format_multidimensional_context,
)
from app.services.telegram_ai_service import format_ai_text_for_telegram_html
from tests.test_telegram_ai_chat import tg_ai_user  # noqa: F401

client = TestClient(app)


def test_multidimensional_forecast_engine_all_3_axes(tg_ai_user):
    headers = tg_ai_user["headers"]
    uid = tg_ai_user["user_id"]
    today = vn_today()

    jars = client.get("/api/finance/jars", headers=headers).json()
    living = next(j for j in jars if j["jar_type"] == "LIVING")
    tet = next(j for j in jars if j["jar_type"] == "TET")

    # Seed 2 gig shifts (400k + 300k => avg 350k) and expenses
    client.post(
        "/api/finance/income",
        headers=headers,
        json={"amount": 400000, "jar_id": tet["id"], "category": "chay_ship", "description": "Ca chạy 1"},
    )
    client.post(
        "/api/finance/income",
        headers=headers,
        json={"amount": 300000, "jar_id": tet["id"], "category": "chay_ship", "description": "Ca chạy 2"},
    )
    client.post(
        "/api/finance/expense",
        headers=headers,
        json={
            "amount": 600000,
            "jar_id": living["id"],
            "category": "an_uong",
            "description": "Uống bia cùng bạn",
            "cumulative_only": True,
        },
    )

    db = SessionLocal()
    try:
        plan = db.query(TetEarningPlan).filter(TetEarningPlan.user_id == uid).first()
        if not plan:
            plan = TetEarningPlan(
                user_id=uid,
                plan_name="Kế hoạch Tết",
                tet_target_amount=15000000,
                tet_date=today + datetime.timedelta(days=49),
            )
            db.add(plan)

        goal = StudyGoal(
            user_id=uid,
            title="Fullstack 100h",
            target_hours=100.0,
            current_hours=40.0,
            target_date=today + datetime.timedelta(days=20),
            is_completed=False,
        )
        db.add(goal)
        db.flush()

        # Study sessions on today (gig day) vs yesterday (non-gig day)
        db.add(StudySessionLog(user_id=uid, goal_id=goal.id, session_date=today, duration_hours=1.5))
        db.add(
            StudySessionLog(
                user_id=uid,
                goal_id=goal.id,
                session_date=today - datetime.timedelta(days=1),
                duration_hours=3.5,
            )
        )
        db.commit()

        rep = compute_multidimensional_forecast(db, uid, ref_date=today)
        txt = format_multidimensional_context(rep)
    finally:
        db.close()

    assert rep["has_data"] is True
    assert rep["finance"]["total_exp_30d"] >= 600000
    assert rep["finance"]["dow_leak"] is not None
    assert rep["finance"]["tet_scenarios"]["scenario_c_sprint"]["shifts_per_week"] > 0
    assert len(rep["study"]["goal_etas"]) >= 1
    assert rep["study"]["goal_etas"][0]["projected_eta"] is not None
    assert len(rep["study"]["burnout_5d"]) == 5
    assert rep["cross_domain"]["avg_study_on_gig_day"] == 1.5
    assert rep["cross_domain"]["avg_study_on_non_gig_day"] == 3.5

    assert "[ENGINE PHÂN TÍCH ĐA CHIỀU & DỰ BÁO ĐỊNH LƯỢNG" in txt
    assert "Kịch bản A" in txt and "Kịch bản B" in txt and "Kịch bản C" in txt
    assert "Tương quan chéo" in txt


def test_telegram_html_formatter_converts_italic_and_bold_cleanly():
    raw = "• *Nếu thực tế trong túi còn dư tiền:* bấm **nút** `0đ` bên dưới!"
    out = format_ai_text_for_telegram_html(raw)
    assert "<i>Nếu thực tế trong túi còn dư tiền:</i>" in out
    assert "<b>nút</b>" in out
    assert "<code>0đ</code>" in out
    assert "*" not in out


def test_gemini_pool_prefer_deep_model_routes_to_primary_first(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyDeepRouteTestKey1234567890123456")
    monkeypatch.delenv("GEMINI_API_KEYS", raising=False)
    gemini_pool._slot_cooldown_until.clear()
    gemini_pool._bad_key_until.clear()
    # Push round-robin cursor to a flash-lite slot
    gemini_pool._rr_cursor = 2

    called_models = []

    class FakeResp:
        status_code = 200
        text = ""

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": '{"reply":"ok","actions":[]}'}]}}]}

    def fake_post(url, json=None, timeout=28):
        m = url.split("/models/")[1].split(":generateContent")[0]
        called_models.append(m)
        return FakeResp()

    res = gemini_pool.generate_content_with_rotation(
        {"contents": []},
        post_fn=fake_post,
        prefer_deep_model=True,
    )
    assert res is not None
    assert called_models[0] == gemini_pool.get_rotation_models()[0]


def test_dubao_command_triggers_deep_forecast(tg_ai_user, monkeypatch):
    from app.routers.focus import telegram_chat
    from app.services import telegram_ai_service as ai_svc

    chat_id = tg_ai_user["chat_id"]
    sent_msgs = []
    monkeypatch.setattr(telegram_chat, "send_telegram_chat_action", lambda *a, **k: True)
    monkeypatch.setattr(
        telegram_chat,
        "send_telegram_interactive_msg",
        lambda tok, cid, text, reply_markup=None: sent_msgs.append({"text": text, "kb": reply_markup}),
    )

    captured_deep_flags = []

    def fake_rot(payload, extra_keys_raw=None, timeout=32, post_fn=None, prefer_deep_model=False):
        captured_deep_flags.append(prefer_deep_model)
        return (
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": '{"thinking":"check 3 scenarios","reply":"**Dự báo 3 kịch bản** *rất rõ ràng*","follow_up_prompts":["Xếp ca chạy bù"],"actions":[]}'
                                }
                            ]
                        }
                    }
                ]
            },
            "gemini-2.5-flash",
            "AIza...1234",
        )

    monkeypatch.setattr(ai_svc, "collect_gemini_api_keys", lambda *a, **k: ["AIzaSyFakeKey123456789012345678901234"])
    monkeypatch.setattr(ai_svc, "generate_content_with_rotation", fake_rot)

    db = SessionLocal()
    try:
        telegram_chat.process_telegram_update_payload(
            {"update_id": 992001, "message": {"chat": {"id": int(chat_id)}, "text": "/dubao"}},
            db,
        )
    finally:
        db.close()

    assert captured_deep_flags == [True]
    assert len(sent_msgs) == 1
    assert "<b>Dự báo 3 kịch bản</b>" in sent_msgs[0]["text"]
    assert "<i>rất rõ ràng</i>" in sent_msgs[0]["text"]
    assert "*" not in sent_msgs[0]["text"]
