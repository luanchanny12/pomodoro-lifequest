from app.database import SessionLocal
from app.models import NotificationSetting, TelegramChatMessage
from app.routers import notifications as notif_mod
from app.routers.focus import telegram_chat
from app.services import telegram_ai_service as ai_svc
from tests.test_telegram_ai_chat import tg_ai_user  # noqa: F401


def test_gankenh_multi_topic_routing_and_isolated_memory(tg_ai_user, monkeypatch):
    owner_dm_id = tg_ai_user["chat_id"]
    uid = tg_ai_user["user_id"]
    group_chat_id = "-100999888777"

    sent_calls = []
    monkeypatch.setattr(telegram_chat, "send_telegram_chat_action", lambda *a, **k: True)

    def fake_send_interactive(token, chat_id, text, reply_markup=None, parse_mode="HTML", message_thread_id=None):
        eff_tid = message_thread_id if message_thread_id is not None else telegram_chat._current_telegram_thread_id.get()
        sent_calls.append({"chat_id": str(chat_id), "thread_id": eff_tid, "text": text})
        return {"ok": True}

    monkeypatch.setattr(telegram_chat, "send_telegram_interactive_msg", fake_send_interactive)

    # 1. Owner binds Topic #12 as 'lich', Topic #15 as 'taichinh', Topic #18 as 'tamsu'
    db = SessionLocal()
    try:
        db.query(TelegramChatMessage).filter(TelegramChatMessage.chat_id.like(f"{group_chat_id}%")).delete(synchronize_session=False)
        db.commit()
        for upd_id, tid, cmd in [
            (995001, 12, "/gankenh lich"),
            (995002, 15, "/gankenh taichinh"),
            (995003, 18, "/gankenh tamsu"),
        ]:
            telegram_chat.process_telegram_update_payload(
                {
                    "update_id": upd_id,
                    "message": {
                        "chat": {"id": int(group_chat_id), "type": "supergroup"},
                        "from": {"id": int(owner_dm_id)},
                        "message_thread_id": tid,
                        "text": cmd,
                    },
                },
                db,
            )

        setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == uid).first()
        assert notif_mod.resolve_telegram_route(setting, "lich") == (group_chat_id, 12)
        assert notif_mod.resolve_telegram_route(setting, "taichinh") == (group_chat_id, 15)
        assert notif_mod.resolve_telegram_route(setting, "tamsu") == (group_chat_id, 18)
        assert notif_mod.resolve_telegram_route(setting, "pomo") == (owner_dm_id, None)

        # Verify each /gankenh reply went back into the exact same topic
        assert sent_calls[0]["chat_id"] == group_chat_id and sent_calls[0]["thread_id"] == 12
        assert sent_calls[1]["chat_id"] == group_chat_id and sent_calls[1]["thread_id"] == 15
        assert sent_calls[2]["chat_id"] == group_chat_id and sent_calls[2]["thread_id"] == 18

        # 2. Verify AI chat in Topic #15 (taichinh) and Topic #18 (tamsu) get isolated histories & room hints
        seen_contexts = []

        def fake_gemini(friendly_name, user_message, history, live_context, media_part=None):
            seen_contexts.append({"msg": user_message, "hist_len": len(history), "ctx": live_context})
            return {"reply": f"Đã nhận ở phòng riêng: {user_message}", "actions": []}

        monkeypatch.setattr(ai_svc, "call_gemini_telegram_agent", fake_gemini)

        telegram_chat.process_telegram_update_payload(
            {
                "update_id": 995004,
                "message": {
                    "chat": {"id": int(group_chat_id), "type": "supergroup"},
                    "from": {"id": int(owner_dm_id)},
                    "message_thread_id": 15,
                    "text": "Hỏi tình hình chi tiêu tháng này",
                },
            },
            db,
        )
        telegram_chat.process_telegram_update_payload(
            {
                "update_id": 995005,
                "message": {
                    "chat": {"id": int(group_chat_id), "type": "supergroup"},
                    "from": {"id": int(owner_dm_id)},
                    "message_thread_id": 18,
                    "text": "Hôm nay tui hơi mệt muốn tâm sự chút",
                },
            },
            db,
        )

        assert len(seen_contexts) == 2
        assert "Chi Tiêu & Hũ Tết" in seen_contexts[0]["ctx"]
        assert "Tâm Sự & Phân Tích Sâu" in seen_contexts[1]["ctx"]
        # Topic #18 starts with fresh history (not polluted by Topic #15!)
        assert seen_contexts[1]["hist_len"] == 0

        # Verify DB stored isolated chat_id keys
        t15_cnt = db.query(TelegramChatMessage).filter(TelegramChatMessage.chat_id == f"{group_chat_id}:t15").count()
        t18_cnt = db.query(TelegramChatMessage).filter(TelegramChatMessage.chat_id == f"{group_chat_id}:t18").count()
        assert t15_cnt == 2 and t18_cnt == 2

        # 3. Verify /gankenh xoa all resets back to DM default
        telegram_chat.process_telegram_update_payload(
            {
                "update_id": 995006,
                "message": {
                    "chat": {"id": int(group_chat_id), "type": "supergroup"},
                    "from": {"id": int(owner_dm_id)},
                    "message_thread_id": 12,
                    "text": "/gankenh xoa all",
                },
            },
            db,
        )
        db.refresh(setting)
        assert notif_mod.resolve_telegram_route(setting, "lich") == (owner_dm_id, None)
    finally:
        db.close()
