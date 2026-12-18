import datetime
import pytest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

from app.main import app
from app.database import SessionLocal
from app.models import (
    DailyMatrixTask,
    FinancialJar,
    GigShiftPlan,
    JarTransaction,
    NotificationSetting,
    TelegramChatMessage,
)
from app.models_auth import User
from app.routers.auth import create_access_token, hash_password
from app.routers.focus.common import vn_today
from app.services.telegram_ai_service import (
    format_ai_text_for_telegram_html,
    resolve_friendly_first_name,
    split_telegram_chunks,
)

client = TestClient(app)


@pytest.fixture
def tg_ai_user():
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == "luanchanny_ai_test").first()
        if not user:
            pwd_hash, salt = hash_password("TelegramAI@123")
            user = User(
                username="luanchanny_ai_test",
                display_name="luân đẹp trai",
                password_hash=pwd_hash,
                salt=salt,
                is_active=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)

        from app.models import FinancialSubGoal, SchoolClassAttendance, SchoolClassSchedule, StudyGoal, StudySessionLog

        chat_id = "8887776661"
        db.query(TelegramChatMessage).filter(TelegramChatMessage.chat_id == chat_id).delete()
        db.query(DailyMatrixTask).filter(DailyMatrixTask.user_id == user.id).delete()
        db.query(GigShiftPlan).filter(GigShiftPlan.user_id == user.id).delete()
        db.query(JarTransaction).filter(JarTransaction.user_id == user.id).delete()
        db.query(FinancialSubGoal).filter(FinancialSubGoal.user_id == user.id).delete()
        db.query(FinancialJar).filter(FinancialJar.user_id == user.id).delete()
        db.query(StudySessionLog).filter(StudySessionLog.user_id == user.id).delete()
        db.query(StudyGoal).filter(StudyGoal.user_id == user.id).delete()
        db.query(SchoolClassAttendance).filter(SchoolClassAttendance.user_id == user.id).delete()
        db.query(SchoolClassSchedule).filter(SchoolClassSchedule.user_id == user.id).delete()

        ns = db.query(NotificationSetting).filter(NotificationSetting.user_id == user.id).first()
        if not ns:
            ns = NotificationSetting(
                user_id=user.id,
                telegram_enabled=True,
                telegram_bot_token="111222333:FAKE_AI_BOT_TOKEN",
                telegram_chat_id=chat_id,
            )
            db.add(ns)
        else:
            ns.telegram_enabled = True
            ns.telegram_bot_token = "111222333:FAKE_AI_BOT_TOKEN"
            ns.telegram_chat_id = chat_id
        db.commit()

        token = create_access_token(user.id, user.username, user.salt)
        return {
            "user_id": user.id,
            "chat_id": chat_id,
            "headers": {"Authorization": f"Bearer {token}"},
        }
    finally:
        db.close()


def test_friendly_name_resolution_and_html_sanitizer():
    """Kiểm tra trích xuất tên gọi thân mật ('tui - Luân' / 'tui - <Tên>') và chuyển đổi HTML an toàn."""
    u_luan = User(username="luanchanny1211", display_name="luân đẹp trai")
    u_minh = User(username="minh_nguyen99", display_name="Nguyễn Hoàng Minh")
    u_lan = User(username="lan_cute", display_name="Lan Xinh Gái")

    assert resolve_friendly_first_name(u_luan) == "Luân"
    assert resolve_friendly_first_name(u_minh) == "Hoàng Minh"
    assert resolve_friendly_first_name(u_lan) == "Lan"

    raw_md = "Chào **Luân**! Biểu thức `a < b && c > d` có độ phức tạp:\n```python\nif x < 10:\n    print('ok')\n```"
    safe_html = format_ai_text_for_telegram_html(raw_md)
    assert "<b>Luân</b>" in safe_html
    assert "<code>a &lt; b &amp;&amp; c &gt; d</code>" in safe_html
    assert "<pre>if x &lt; 10:" in safe_html

    long_txt = "\n\n".join([f"Đoạn số {i}: " + ("A" * 500) for i in range(10)])
    chunks = split_telegram_chunks(long_txt, max_len=1800)
    assert len(chunks) >= 3
    assert all(len(c) <= 1800 for c in chunks)


def test_venting_suggest_expense_then_confirm_and_undo(tg_ai_user, monkeypatch):
    """
    Mô phỏng đúng kịch bản người dùng yêu cầu:
    1. Nhắn tâm sự: 'Nay đi học về mệt ghê, tạt vào ăn bát phở 45k' -> Bot tâm sự 'tui - Luân',
       chưa trừ tiền vội mà hỏi xác nhận kèm nút '✅ Ghi chi 45,000đ' & '❌ Thôi khỏi'.
    2. Bấm nút '✅ Ghi chi 45,000đ' -> Trừ -45.000đ vào Hũ Sinh Hoạt và hiện nút '↩️ Hoàn tác'.
    3. Bấm nút '↩️ Hoàn tác' -> Cộng trả lại +45.000đ và xóa giao dịch sạch sẽ.
    """
    from app.routers.focus import telegram_chat as tg_router
    from app.services import telegram_ai_service as ai_svc

    sent_messages = []
    edited_messages = []

    monkeypatch.setattr(tg_router, "send_telegram_chat_action", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(tg_router, "answer_telegram_callback", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(
        tg_router,
        "send_telegram_interactive_msg",
        lambda tok, cid, txt, reply_markup=None, parse_mode="HTML": (
            sent_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )
    monkeypatch.setattr(
        tg_router,
        "edit_telegram_msg",
        lambda tok, cid, mid, txt, reply_markup=None: (
            edited_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )

    def fake_gemini(friendly_name, user_message, history, live_context):
        assert friendly_name == "Luân"
        return {
            "reply": "Ôi đi học cả buổi mệt rã rời thì làm bát phở nóng là chuẩn bài rồi Luân ơi! À nãy Luân chi **45k** ăn phở à, có muốn tui ghi khoản này vào Hũ Sinh Hoạt luôn không?",
            "actions": [
                {
                    "mode": "SUGGEST",
                    "type": "LOG_EXPENSE",
                    "title": "Ăn phở sau giờ học",
                    "amount": 45000,
                }
            ],
        }

    monkeypatch.setattr(ai_svc, "call_gemini_telegram_agent", fake_gemini)

    chat_id = int(tg_ai_user["chat_id"])
    uid = tg_ai_user["user_id"]

    # Khởi tạo hũ mặc định với số dư 200.000đ trong Hũ Sinh Hoạt
    jars_res = client.get("/api/finance/jars", headers=tg_ai_user["headers"])
    assert jars_res.status_code == 200
    living_id = next(j["id"] for j in jars_res.json() if j["jar_type"] == "LIVING")
    inc_res = client.post(
        "/api/finance/income",
        headers=tg_ai_user["headers"],
        json={"amount": 200000, "jar_id": living_id, "description": "Số dư đầu ngày"},
    )
    assert inc_res.status_code == 200

    # 1. Người dùng nhắn câu tâm sự có nhắc 45k
    webhook_res = client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 700001,
            "message": {
                "message_id": 50,
                "chat": {"id": chat_id},
                "text": "Nay đi học về mệt ghê, tạt vào ăn bát phở 45k",
            },
        },
    )
    assert webhook_res.status_code == 200
    assert len(sent_messages) == 1
    assert "Luân" in sent_messages[0]["text"]
    assert "<b>45k</b>" in sent_messages[0]["text"]

    # Kiểm tra chưa trừ tiền trước khi người dùng xác nhận
    jars_mid = client.get("/api/finance/jars", headers=tg_ai_user["headers"]).json()
    assert next(j["current_balance"] for j in jars_mid if j["id"] == living_id) == 200000

    # Lấy callback_data xác nhận từ bàn phím inline
    kb = sent_messages[0]["markup"]["inline_keyboard"][0]
    confirm_cb = kb[0]["callback_data"]
    assert confirm_cb.startswith("ai_confirm_")

    # 2. Gửi lại đúng update_id=700001 (Telegram retry) -> phải được khử trùng, không gửi tin thứ 2
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 700001,
            "message": {
                "message_id": 50,
                "chat": {"id": chat_id},
                "text": "Nay đi học về mệt ghê, tạt vào ăn bát phở 45k",
            },
        },
    )
    assert len(sent_messages) == 1

    # 3. Người dùng bấm nút '✅ Ghi chi 45,000đ'
    cb_res = client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 700002,
            "callback_query": {
                "id": "cq_confirm_1",
                "data": confirm_cb,
                "message": {"message_id": 51, "chat": {"id": chat_id}},
            },
        },
    )
    assert cb_res.status_code == 200
    jars_after_confirm = client.get("/api/finance/jars", headers=tg_ai_user["headers"]).json()
    assert next(j["current_balance"] for j in jars_after_confirm if j["id"] == living_id) == 155000

    # Tin nhắn được cập nhật sang nút Hoàn tác (ai_undo_<id>)
    undo_cb = edited_messages[-1]["markup"]["inline_keyboard"][0][0]["callback_data"]
    assert undo_cb.startswith("ai_undo_")

    # 4. Người dùng bấm nút '↩️ Hoàn tác' -> hoàn tiền về đúng 200.000đ
    undo_res = client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 700003,
            "callback_query": {
                "id": "cq_undo_1",
                "data": undo_cb,
                "message": {"message_id": 51, "chat": {"id": chat_id}},
            },
        },
    )
    assert undo_res.status_code == 200
    jars_after_undo = client.get("/api/finance/jars", headers=tg_ai_user["headers"]).json()
    assert next(j["current_balance"] for j in jars_after_undo if j["id"] == living_id) == 200000


def test_direct_execute_task_memory_clear_and_stranger_block(tg_ai_user, monkeypatch):
    """
    - Khi yêu cầu trực tiếp ('Tối nay nhắc tui ôn chương 3 Quản trị dự án'), AI tự tạo task Ô 1 luôn kèm nút Hoàn tác.
    - Lịch sử hội thoại được truyền sang lượt tiếp theo, và lệnh /clear xóa sạch lịch sử.
    - Người lạ khác chat_id nhắn vào Bot bị chặn hoàn toàn.
    """
    from app.routers.focus import telegram_chat as tg_router
    from app.services import telegram_ai_service as ai_svc

    sent_messages = []
    captured_histories = []
    today = vn_today()

    monkeypatch.setattr(tg_router, "send_telegram_chat_action", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(
        tg_router,
        "send_telegram_interactive_msg",
        lambda tok, cid, txt, reply_markup=None, parse_mode="HTML": (
            sent_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )

    def fake_gemini_multi_turn(friendly_name, user_message, history, live_context):
        captured_histories.append(list(history))
        if "ôn chương 3" in user_message.lower():
            return {
                "reply": f"Okela {friendly_name}, tui thêm việc ôn chương 3 vào Ô 1 hôm nay cho {friendly_name} rồi nha!",
                "actions": [
                    {
                        "mode": "EXECUTE",
                        "type": "ADD_TASK",
                        "title": "Ôn chương 3 Quản trị dự án",
                        "date": today.isoformat(),
                        "quadrant": 1,
                    }
                ],
            }
        return {
            "reply": f"Tui vẫn nhớ nãy {friendly_name} vừa dặn ôn chương 3 nè!",
            "actions": [],
        }

    monkeypatch.setattr(ai_svc, "call_gemini_telegram_agent", fake_gemini_multi_turn)

    chat_id = int(tg_ai_user["chat_id"])

    # 1. Người lạ nhắn tin -> bị từ chối im lặng, không gọi Gemini
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 800001,
            "message": {"message_id": 1, "chat": {"id": 123123123}, "text": "Xin chào"},
        },
    )
    assert len(captured_histories) == 0
    assert len(sent_messages) == 0

    # 2. Lượt 1: Yêu cầu trực tiếp tạo task
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 800002,
            "message": {
                "message_id": 2,
                "chat": {"id": chat_id},
                "text": "Tối nay nhắc tui ôn chương 3 Quản trị dự án nhé",
            },
        },
    )
    tasks_today = client.get(
        f"/api/focus/matrix?date={today.isoformat()}",
        headers=tg_ai_user["headers"],
    ).json()
    assert any(t["title"] == "Ôn chương 3 Quản trị dự án" for t in tasks_today)

    # 3. Lượt 2: Hỏi nối tiếp -> history truyền vào Gemini phải chứa lượt 1 (user + assistant)
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 800003,
            "message": {
                "message_id": 3,
                "chat": {"id": chat_id},
                "text": "Nãy tui vừa dặn làm bài gì ấy nhỉ?",
            },
        },
    )
    assert len(captured_histories) == 2
    assert len(captured_histories[1]) >= 2
    assert any("ôn chương 3" in h["content"].lower() for h in captured_histories[1])

    # 4. Lệnh /clear dọn sạch bộ nhớ hội thoại
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 800004,
            "message": {"message_id": 4, "chat": {"id": chat_id}, "text": "/clear"},
        },
    )
    db = SessionLocal()
    try:
        remaining = db.query(TelegramChatMessage).filter(TelegramChatMessage.chat_id == str(chat_id)).count()
        assert remaining == 0
    finally:
        db.close()


def test_quick_buttons_real_jars_subgoals_real_schedule_and_admin_conflict_guard(tg_ai_user, monkeypatch):
    """
    Xác minh sửa triệt để 3 phản hồi thực tế của người dùng:
    1. Dù có bản ghi admin cũ trùng chat_id, Bot vẫn luôn lấy đúng tài khoản cá nhân thực tế.
    2. Bấm nút '🏺 Hũ tài chính' hiển thị đầy đủ các hũ + mục tiêu con & tiến độ gộp thật, không bao giờ trống.
    3. Bấm nút '📅 Lịch hôm nay', '🗓️ Lịch cả tuần', '✅ Việc cần làm' chỉ hiển thị dữ liệu thật (không còn dòng tự bịa 19:30-22:30),
       kèm bàn phím nút bấm cố định MAIN_REPLY_KEYBOARD và nút tick xong việc 1 chạm.
    """
    from app.routers.focus import telegram_chat as tg_router

    sent_messages = []
    edited_messages = []
    monkeypatch.setattr(tg_router, "answer_telegram_callback", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(
        tg_router,
        "send_telegram_interactive_msg",
        lambda tok, cid, txt, reply_markup=None, parse_mode="HTML": (
            sent_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )
    monkeypatch.setattr(
        tg_router,
        "edit_telegram_msg",
        lambda tok, cid, mid, txt, reply_markup=None: (
            edited_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )

    headers = tg_ai_user["headers"]
    chat_id = int(tg_ai_user["chat_id"])
    today = vn_today()

    # Giả lập có thêm 1 tài khoản admin trùng chat_id (như lỗi dữ liệu cũ trên production)
    db = SessionLocal()
    dup_ns_id = None
    try:
        admin_u = db.query(User).filter(User.username == "admin").first()
        if admin_u:
            dup_ns = NotificationSetting(
                user_id=admin_u.id,
                telegram_enabled=True,
                telegram_bot_token="111222333:FAKE_AI_BOT_TOKEN",
                telegram_chat_id=str(chat_id),
            )
            db.add(dup_ns)
            db.commit()
            db.refresh(dup_ns)
            dup_ns_id = dup_ns.id
    finally:
        db.close()

    try:
        # Tạo hũ Tết + mục tiêu con "Mua máy chiếu" 3.5tr đã hoàn thành + 1 công việc hôm nay
        jars = client.get("/api/finance/jars", headers=headers).json()
        tet_jar = next(j for j in jars if j["jar_type"] == "TET")
        client.post(
            f"/api/finance/jars/{tet_jar['id']}/sub-goals",
            headers=headers,
            json={"title": "Mua máy chiếu", "target_amount": 3500000, "is_completed": True, "icon": "📽️"},
        )
        task_res = client.post(
            "/api/focus/matrix",
            headers=headers,
            json={"title": "Làm bài tập Python chương 4", "quadrant": 1, "date": today.isoformat()},
        )
        task_id = task_res.json()["id"]

        # 1. Bấm nút bàn phím '🏺 Hũ tài chính'
        client.post(
            "/api/notifications/telegram-webhook",
            json={"update_id": 910001, "message": {"message_id": 10, "chat": {"id": chat_id}, "text": "🏺 Hũ tài chính"}},
        )
        hu_msg = sent_messages[-1]
        assert "Hũ Tiêu Tết" in hu_msg["text"]
        assert "Mua máy chiếu" in hu_msg["text"]
        assert "3,500,000đ" in hu_msg["text"]
        assert "Ca chạy cố định: 10h - 14h" not in hu_msg["text"]
        assert "keyboard" in hu_msg["markup"]

        # 2. Bấm nút bàn phím '📅 Lịch hôm nay' -> có task thật, KHÔNG có dòng tự bịa '19:30 - 22:30'
        client.post(
            "/api/notifications/telegram-webhook",
            json={"update_id": 910002, "message": {"message_id": 11, "chat": {"id": chat_id}, "text": "📅 Lịch hôm nay"}},
        )
        lich_msg = sent_messages[-1]
        assert "Làm bài tập Python chương 4" in lich_msg["text"]
        assert "19:30 - 22:30" not in lich_msg["text"]

        # 3. Bấm nút bàn phím '✅ Việc cần làm' rồi bấm nút inline 'quickdone_<task_id>'
        client.post(
            "/api/notifications/telegram-webhook",
            json={"update_id": 910003, "message": {"message_id": 12, "chat": {"id": chat_id}, "text": "✅ Việc cần làm"}},
        )
        viec_msg = sent_messages[-1]
        qd_cb = viec_msg["markup"]["inline_keyboard"][0][0]["callback_data"]
        assert qd_cb == f"quickdone_{task_id}"

        client.post(
            "/api/notifications/telegram-webhook",
            json={
                "update_id": 910004,
                "callback_query": {
                    "id": "cq_qd_1",
                    "data": qd_cb,
                    "message": {"message_id": 13, "chat": {"id": chat_id}},
                },
            },
        )
        assert "✅ <b>[Ô 1]</b> Làm bài tập Python chương 4" in edited_messages[-1]["text"]
    finally:
        if dup_ns_id:
            db = SessionLocal()
            db.query(NotificationSetting).filter(NotificationSetting.id == dup_ns_id).delete()
            db.commit()
            db.close()


def test_multi_expense_natural_sentence_confirm_and_undo(tg_ai_user, monkeypatch):
    """
    Kiểm tra đúng câu thực tế trên ảnh chụp Telegram của người dùng:
    'nay tôi tiêu 100k uống nước 50k cho hộp cóc'
    - Cả fallback tự nhiên lẫn Gemini đa hành động đều tách thành 2 khoản: 100.000đ + 50.000đ.
    - Nút xác nhận gộp hiển thị: '✅ Ghi cả 2 khoản chi (-150,000đ)'.
    - Khi bấm xác nhận: trừ đủ 150.000đ (tạo 2 JarTransaction); khi bấm Hoàn tác: hoàn đủ +150.000đ!
    """
    from app.routers.focus import telegram_chat as tg_router
    from app.services import telegram_ai_service as ai_svc

    sent_messages = []
    edited_messages = []

    monkeypatch.setattr(tg_router, "send_telegram_chat_action", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(tg_router, "answer_telegram_callback", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(
        tg_router,
        "send_telegram_interactive_msg",
        lambda tok, cid, txt, reply_markup=None, parse_mode="HTML": (
            sent_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )
    monkeypatch.setattr(
        tg_router,
        "edit_telegram_msg",
        lambda tok, cid, mid, txt, reply_markup=None: (
            edited_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )

    # Kiểm tra cả bộ tách đa khoản dự phòng khi Gemini không trả về
    fallback_res = ai_svc.build_fallback_agent_response(
        "Luân",
        "nay tôi tiêu 100k uống nước 50k cho hộp cóc",
        "",
    )
    assert len(fallback_res["actions"]) == 2
    assert fallback_res["actions"][0]["amount"] == 100000
    assert fallback_res["actions"][1]["amount"] == 50000

    # Cho phép đi qua luồng fallback thực tế (hoặc Gemini trả về 2 actions tương đương)
    monkeypatch.setattr(ai_svc, "call_gemini_telegram_agent", lambda *a, **kw: None)

    headers = tg_ai_user["headers"]
    chat_id = int(tg_ai_user["chat_id"])

    jars = client.get("/api/finance/jars", headers=headers).json()
    living_id = next(j["id"] for j in jars if j["jar_type"] == "LIVING")
    client.post(
        "/api/finance/income",
        headers=headers,
        json={"amount": 500000, "jar_id": living_id, "description": "Nạp đầu ngày"},
    )

    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 920001,
            "message": {
                "message_id": 21,
                "chat": {"id": chat_id},
                "text": "nay tôi tiêu 100k uống nước 50k cho hộp cóc",
            },
        },
    )
    assert len(sent_messages) == 1
    kb_row = sent_messages[0]["markup"]["inline_keyboard"][0]
    assert kb_row[0]["text"] == "✅ Ghi cả 2 khoản chi (-150,000đ)"
    confirm_cb = kb_row[0]["callback_data"]

    # Bấm xác nhận ghi cả 2 khoản (-150.000đ)
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 920002,
            "callback_query": {
                "id": "cq_multi_1",
                "data": confirm_cb,
                "message": {"message_id": 22, "chat": {"id": chat_id}},
            },
        },
    )
    jars_after = client.get("/api/finance/jars", headers=headers).json()
    assert next(j["current_balance"] for j in jars_after if j["id"] == living_id) == 350000

    # Bấm Hoàn tác -> hoàn trả đủ cả 2 khoản về 500.000đ
    undo_cb = edited_messages[-1]["markup"]["inline_keyboard"][0][0]["callback_data"]
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 920003,
            "callback_query": {
                "id": "cq_multi_undo",
                "data": undo_cb,
                "message": {"message_id": 22, "chat": {"id": chat_id}},
            },
        },
    )
    jars_restored = client.get("/api/finance/jars", headers=headers).json()
    assert next(j["current_balance"] for j in jars_restored if j["id"] == living_id) == 500000


def test_multi_account_isolation_no_phenikaa_leak_and_persona_memory(tg_ai_user, monkeypatch):
    """
    1. Tài khoản người dùng khác (VD: 'khánh ngọc') không bật đồng bộ Phenikaa:
       - GET /api/finance/school-schedule trả về [] (0 môn Phenikaa của Luân).
       - GET /api/focus/deadlines không tự động chèn 7 môn K17 của Luân.
       - Hồ sơ AI build_user_live_context xưng 'tui - Khánh Ngọc' và ghi rõ CHƯA CÓ lịch học trường.
    2. Khi người dùng tâm sự thói quen mới + muốn dời việc quá tải sang ngày mai (RESCHEDULE_TASK):
       - personal_memory_to_save được lưu vào NotificationSetting.ai_persona_memory và xuất hiện ở lượt chat sau.
       - RESCHEDULE_TASK dời đúng ngày và hỗ trợ Hoàn tác trả về ngày cũ.
    3. Hàm call_gemini_telegram_agent bỏ qua an toàn phần thought nội bộ của Gemini 2.5 Flash.
    """
    from app.models import PhenikaaSyncSetting, SchoolClassSchedule
    from app.routers.focus import telegram_chat as tg_router
    from app.services import telegram_ai_service as ai_svc

    db = SessionLocal()
    kn_user_id = None
    kn_chat_id = "8887776669"
    try:
        kn = db.query(User).filter(User.username == "khanhngoc_ai_test").first()
        if not kn:
            pwd_hash, salt = hash_password("KhanhNgoc@123")
            kn = User(
                username="khanhngoc_ai_test",
                display_name="khánh ngọc",
                password_hash=pwd_hash,
                salt=salt,
                is_active=True,
            )
            db.add(kn)
            db.commit()
            db.refresh(kn)
        kn_user_id = kn.id

        db.query(SchoolClassSchedule).filter(SchoolClassSchedule.user_id == kn.id).delete()
        db.query(PhenikaaSyncSetting).filter(PhenikaaSyncSetting.user_id == kn.id).delete()
        db.query(TelegramChatMessage).filter(TelegramChatMessage.chat_id == kn_chat_id).delete()
        db.query(DailyMatrixTask).filter(DailyMatrixTask.user_id == kn.id).delete()

        ns_kn = db.query(NotificationSetting).filter(NotificationSetting.user_id == kn.id).first()
        if not ns_kn:
            ns_kn = NotificationSetting(
                user_id=kn.id,
                telegram_enabled=True,
                telegram_bot_token="111222333:FAKE_KN_TOKEN",
                telegram_chat_id=kn_chat_id,
                ai_persona_memory=None,
            )
            db.add(ns_kn)
        else:
            ns_kn.telegram_enabled = True
            ns_kn.telegram_bot_token = "111222333:FAKE_KN_TOKEN"
            ns_kn.telegram_chat_id = kn_chat_id
            ns_kn.ai_persona_memory = None
        db.commit()

        assert resolve_friendly_first_name(kn) == "Khánh Ngọc"
        kn_headers = {"Authorization": f"Bearer {create_access_token(kn.id, kn.username, kn.salt)}"}
    finally:
        db.close()

    # 1. API lịch học & deadlines của Khánh Ngọc hoàn toàn sạch, không bị nhiễm 7 môn Phenikaa của Luân
    sched_res = client.get("/api/finance/school-schedule", headers=kn_headers)
    assert sched_res.status_code == 200
    assert sched_res.json() == []

    dl_res = client.get("/api/focus/deadlines", headers=kn_headers)
    assert dl_res.status_code == 200
    assert all(it.get("type") != "school_class" for it in dl_res.json()["items"])

    db = SessionLocal()
    try:
        kn_obj = db.query(User).filter(User.id == kn_user_id).first()
        ctx_initial = ai_svc.build_user_live_context(db, kn_obj)
        assert "Khánh Ngọc" in ctx_initial
        assert "CHƯA CÓ lịch học trường nào" in ctx_initial
        assert "Quản trị dự án CNTT" not in ctx_initial
    finally:
        db.close()

    # 2. Tâm sự mệt mỏi + tiết lộ thói quen cá nhân + dời việc sang ngày mai (RESCHEDULE_TASK)
    today = vn_today()
    tomorrow = today + datetime.timedelta(days=1)
    t_res = client.post(
        "/api/focus/matrix",
        headers=kn_headers,
        json={"title": "Viết tiểu luận Kinh tế vĩ mô", "quadrant": 1, "date": today.isoformat()},
    )
    kn_task_id = t_res.json()["id"]

    sent_messages = []
    edited_messages = []
    captured_contexts = []

    monkeypatch.setattr(tg_router, "send_telegram_chat_action", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(tg_router, "answer_telegram_callback", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(
        tg_router,
        "send_telegram_interactive_msg",
        lambda tok, cid, txt, reply_markup=None, parse_mode="HTML": (
            sent_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )
    monkeypatch.setattr(
        tg_router,
        "edit_telegram_msg",
        lambda tok, cid, mid, txt, reply_markup=None: (
            edited_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )

    def fake_gemini_kn(friendly_name, user_message, history, live_context):
        assert friendly_name == "Khánh Ngọc"
        captured_contexts.append(live_context)
        if "mệt" in user_message.lower():
            return {
                "reply": "Thương Khánh Ngọc ghê, đi làm part-time về tối muộn mệt rã rời rồi thì đừng cố ép bản thân nha! Để tui dời bài tiểu luận Kinh tế vĩ mô sang sáng mai cho Khánh Ngọc nghỉ ngơi nhé?",
                "personal_memory_to_save": "Sinh viên Kinh tế, buổi tối đi làm part-time nên thích học vào buổi sáng",
                "actions": [
                    {
                        "mode": "EXECUTE",
                        "type": "RESCHEDULE_TASK",
                        "title": "Viết tiểu luận Kinh tế vĩ mô",
                        "date": tomorrow.isoformat(),
                    }
                ],
            }
        return {"reply": "Chào buổi sáng Khánh Ngọc nha!", "actions": []}

    monkeypatch.setattr(ai_svc, "call_gemini_telegram_agent", fake_gemini_kn)

    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 930001,
            "message": {
                "message_id": 31,
                "chat": {"id": int(kn_chat_id)},
                "text": "Huhu nay đi làm thêm về mệt quá chả viết nổi tiểu luận Kinh tế vĩ mô, dời sang mai giúp mình đi",
            },
        },
    )

    # Kiểm tra công việc đã được dời sang ngày mai
    tomorrow_tasks = client.get(
        f"/api/focus/matrix?date={tomorrow.isoformat()}",
        headers=kn_headers,
    ).json()
    assert any(t["id"] == kn_task_id for t in tomorrow_tasks)

    # Lượt chat thứ 2: kiểm tra bộ nhớ cá nhân hóa đã tự động được bơm vào live_context của riêng Khánh Ngọc
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 930002,
            "message": {
                "message_id": 32,
                "chat": {"id": int(kn_chat_id)},
                "text": "Nay xếp lịch học sáng giúp mình nhé",
            },
        },
    )
    assert len(captured_contexts) == 2
    assert "Sinh viên Kinh tế, buổi tối đi làm part-time" in captured_contexts[1]

    # Hoàn tác thao tác dời lịch ở tin nhắn đầu -> việc quay về hôm nay
    undo_cb = sent_messages[0]["markup"]["inline_keyboard"][0][0]["callback_data"]
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 930003,
            "callback_query": {
                "id": "cq_resched_undo",
                "data": undo_cb,
                "message": {"message_id": 33, "chat": {"id": int(kn_chat_id)}},
            },
        },
    )
    today_tasks_restored = client.get(
        f"/api/focus/matrix?date={today.isoformat()}",
        headers=kn_headers,
    ).json()
    assert any(t["id"] == kn_task_id for t in today_tasks_restored)

    # 3. Kiểm tra call_gemini_telegram_agent thật lọc bỏ part thought của Gemini 2.5 Flash
    monkeypatch.undo()
    monkeypatch.setenv("GEMINI_API_KEY", "test_dummy_gemini_key")
    mock_http_resp = MagicMock()
    mock_http_resp.status_code = 200
    mock_http_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"thought": True, "text": "Internal reasoning thoughts that are not JSON..."},
                        {"text": '{"reply": "Hello Luân nha! Đang thức khuya thế?", "personal_memory_to_save": "", "actions": []}'},
                    ]
                }
            }
        ]
    }
    monkeypatch.setattr("app.services.telegram_ai_service.requests.post", lambda *a, **kw: mock_http_resp)
    parsed_thought_safe = ai_svc.call_gemini_telegram_agent("Luân", "hello", [], "ctx")
    assert parsed_thought_safe is not None
    assert parsed_thought_safe["reply"] == "Hello Luân nha! Đang thức khuya thế?"


def test_set_jar_balance_and_daily_cashflow_web_sync(tg_ai_user, monkeypatch):
    """
    Kiểm tra đồng bộ 100% giữa Telegram AI và Web (/api/finance/jars & /api/finance/daily-cashflow):
    1. Ghi chi tiêu qua Telegram ('nay tôi tiêu 100k uống nước 50k cho hộp cóc' -> Confirm) phải xuất hiện ngay
       trong today_expense = 150,000đ của /api/finance/daily-cashflow đúng ngày hôm nay theo GMT+7 (kể cả lúc 1h sáng).
    2. Khi người dùng báo số dư thực tế đang có ('ghi vào đi đó là số tiền hiện có là 770k'), SET_JAR_BALANCE
       cập nhật ngay Hũ Sinh Hoạt trên Web thành 770,000đ mà không làm sai lệch today_income / today_expense,
       và bấm Hoàn tác khôi phục lại số dư cũ.
    """
    from app.routers.focus import telegram_chat as tg_router
    from app.services import telegram_ai_service as ai_svc

    sent_messages = []
    edited_messages = []

    monkeypatch.setattr(tg_router, "send_telegram_chat_action", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(tg_router, "answer_telegram_callback", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(
        tg_router,
        "send_telegram_interactive_msg",
        lambda tok, cid, txt, reply_markup=None, parse_mode="HTML": (
            sent_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )
    monkeypatch.setattr(
        tg_router,
        "edit_telegram_msg",
        lambda tok, cid, mid, txt, reply_markup=None: (
            edited_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )
    monkeypatch.setattr(ai_svc, "call_gemini_telegram_agent", lambda *a, **kw: None)

    headers = tg_ai_user["headers"]
    chat_id = int(tg_ai_user["chat_id"])

    # 1. Chi 150k qua Telegram -> kiểm tra /api/finance/daily-cashflow hôm nay ghi nhận đủ today_expense = 150,000đ
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 940001,
            "message": {
                "message_id": 41,
                "chat": {"id": chat_id},
                "text": "nay tôi tiêu 100k uống nước 50k cho hộp cóc",
            },
        },
    )
    confirm_cb = sent_messages[-1]["markup"]["inline_keyboard"][0][0]["callback_data"]
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 940002,
            "callback_query": {
                "id": "cq_sync_1",
                "data": confirm_cb,
                "message": {"message_id": 42, "chat": {"id": chat_id}},
            },
        },
    )

    cf_after_exp = client.get("/api/finance/daily-cashflow", headers=headers).json()
    assert cf_after_exp["today_expense"] == 150000
    assert cf_after_exp["living_jar_balance"] == 0  # Tiền thực tế trong ví không bao giờ âm (< 0đ)

    # 2. Nhắn cập nhật số dư thực tế hiện có là 770k -> Web cập nhật ngay living_jar_balance = 770,000đ
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 940003,
            "message": {
                "message_id": 43,
                "chat": {"id": chat_id},
                "text": "ghi vào đi đó là số tiền hiện có là 770k",
            },
        },
    )
    cf_after_sync = client.get("/api/finance/daily-cashflow", headers=headers).json()
    assert cf_after_sync["living_jar_balance"] == 770000
    assert cf_after_sync["today_expense"] == 150000
    assert cf_after_sync["today_income"] == 0

    jars_web = client.get("/api/finance/jars", headers=headers).json()
    living_web = next(j for j in jars_web if j["jar_type"] == "LIVING")
    assert living_web["current_balance"] == 770000

    # 3. Bấm Hoàn tác SET_JAR_BALANCE -> khôi phục lại -150,000đ
    undo_sync_cb = sent_messages[-1]["markup"]["inline_keyboard"][0][0]["callback_data"]
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 940004,
            "callback_query": {
                "id": "cq_sync_undo",
                "data": undo_sync_cb,
                "message": {"message_id": 44, "chat": {"id": chat_id}},
            },
        },
    )
    cf_after_undo = client.get("/api/finance/daily-cashflow", headers=headers).json()
    assert cf_after_undo["living_jar_balance"] == 0


def test_zero_manual_entry_gig_ship_study_attendance_allocate_and_anti_hallucination(tg_ai_user, monkeypatch):
    """
    Kiểm tra trọn bộ tác vụ 'nhắn Telegram cập nhật thẳng lên Web khỏi cần nhập tay':
    1. Chốt chặn chống AI báo cập nhật ảo: Nếu Gemini trả về 'Tui đã cập nhật số dư 770k vào hệ thống rồi' nhưng quên sinh actions=[],
       hệ thống tự động cứu hộ và cập nhật thật Số Tiền Hiện Có = 770,000đ trên Web!
    2. Nhắn chạy ship kiếm được tiền ('nay chạy ship kiếm được 320k cập nhật luôn đi') -> tự chốt Lịch Ca Chạy trên Web,
       cộng Số Tiền Hiện Có từ 770k lên 1,090,000đ, và ghi Kiếm được hôm nay = +320,000đ (kèm Hoàn tác).
    3. Trích tiền góp mục tiêu con (ALLOCATE_TO_GOAL), ghi giờ tự học (LOG_STUDY_SESSION), điểm danh đi học (MARK_CLASS_ATTENDANCE)
       và xóa việc thừa (DELETE_TASK) đều đồng bộ tức thì với các API của Web.
    """
    from app.models import SchoolClassSchedule, StudyGoal
    from app.routers.focus import telegram_chat as tg_router
    from app.services import telegram_ai_service as ai_svc

    sent_messages = []
    edited_messages = []

    monkeypatch.setattr(tg_router, "send_telegram_chat_action", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(tg_router, "answer_telegram_callback", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(
        tg_router,
        "send_telegram_interactive_msg",
        lambda tok, cid, txt, reply_markup=None, parse_mode="HTML": (
            sent_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )
    monkeypatch.setattr(
        tg_router,
        "edit_telegram_msg",
        lambda tok, cid, mid, txt, reply_markup=None: (
            edited_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )

    headers = tg_ai_user["headers"]
    chat_id = int(tg_ai_user["chat_id"])
    uid = tg_ai_user["user_id"]
    today = vn_today()

    # 1. Giả lập Gemini lỡ trả về câu 'Tui đã cập nhật...' nhưng để actions=[] (đúng lỗi ảnh chụp của người dùng)
    monkeypatch.setattr(
        ai_svc,
        "call_gemini_telegram_agent",
        lambda *a, **kw: {
            "reply": "Tui đã cập nhật số dư thực tế tổng cộng 770k vào hệ thống rồi nha Luân!",
            "actions": [],
        },
    )
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 950001,
            "message": {
                "message_id": 51,
                "chat": {"id": chat_id},
                "text": "ghi vào đi đó là số tiền hiện có là 770k",
            },
        },
    )
    cf1 = client.get("/api/finance/daily-cashflow", headers=headers).json()
    assert cf1["living_jar_balance"] == 770000

    # 2. Nhắn chạy ship kiếm được 320k -> tự tạo & chốt ca chạy hôm nay trên Web + cộng Số Tiền Hiện Có = 1,090,000đ
    monkeypatch.setattr(ai_svc, "call_gemini_telegram_agent", lambda *a, **kw: None)
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 950002,
            "message": {
                "message_id": 52,
                "chat": {"id": chat_id},
                "text": "nay chạy ship kiếm được 320k cập nhật luôn cho tôi nhé",
            },
        },
    )
    cf2 = client.get("/api/finance/daily-cashflow", headers=headers).json()
    assert cf2["living_jar_balance"] == 1090000
    assert cf2["today_income"] == 320000
    shifts_web = client.get("/api/finance/gig-shifts", headers=headers).json()
    assert any(s["status"] == "completed" and s["earned_amount"] == 320000 for s in shifts_web)

    # 3. Chuẩn bị 1 mục tiêu con 'Mua giày cho bố' (1tr), 1 mục tiêu học '700 giờ học tiếng anh', 1 lớp học hôm nay & 1 task
    jars = client.get("/api/finance/jars", headers=headers).json()
    tet_jar = next(j for j in jars if j["jar_type"] == "TET")
    sg_res = client.post(
        f"/api/finance/jars/{tet_jar['id']}/sub-goals",
        headers=headers,
        json={"title": "Mua giày cho bố", "target_amount": 1000000, "is_completed": False, "icon": "👟"},
    )
    sg_id = sg_res.json()["id"]

    goal_res = client.post(
        "/api/focus/goals",
        headers=headers,
        json={"title": "700 giờ học tiếng anh", "target_hours": 700, "category": "Ngoại ngữ"},
    )
    goal_id = goal_res.json()["id"]

    task_res = client.post(
        "/api/focus/matrix",
        headers=headers,
        json={"title": "Việc nháp cần xóa", "quadrant": 2, "date": today.isoformat()},
    )
    del_task_id = task_res.json()["id"]

    db = SessionLocal()
    sched_id = None
    try:
        sc = SchoolClassSchedule(
            user_id=uid,
            school_name="Đại học Phenikaa",
            course_name="Quản trị dự án CNTT",
            day_of_week=today.weekday() + 2,
            start_time="07:00",
            end_time="09:40",
            room="A4-502",
            start_date=today - datetime.timedelta(days=7),
            end_date=today + datetime.timedelta(days=30),
            is_active=True,
        )
        db.add(sc)
        db.commit()
        db.refresh(sc)
        sched_id = sc.id
    finally:
        db.close()

    # Thực thi combo 4 tác vụ trong 1 lượt chat với Gemini: trích quỹ + ghi giờ học + điểm danh đi học + xóa việc nháp
    monkeypatch.setattr(
        ai_svc,
        "call_gemini_telegram_agent",
        lambda *a, **kw: {
            "reply": "Quá đỉnh Luân ơi! Tui đã trích 200k vào quỹ Mua giày cho bố, cộng 2.5h học tiếng Anh, điểm danh môn Quản trị dự án và dọn việc nháp trên Web cho Luân rồi nha!",
            "actions": [
                {"mode": "EXECUTE", "type": "ALLOCATE_TO_GOAL", "title": "Mua giày cho bố", "amount": 200000},
                {"mode": "EXECUTE", "type": "LOG_STUDY_SESSION", "title": "tiếng anh", "hours": 2.5},
                {"mode": "EXECUTE", "type": "MARK_CLASS_ATTENDANCE", "title": "Quản trị dự án", "attendance_status": "attended"},
                {"mode": "EXECUTE", "type": "DELETE_TASK", "title": "Việc nháp cần xóa"},
            ],
        },
    )
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 950003,
            "message": {
                "message_id": 53,
                "chat": {"id": chat_id},
                "text": "trích 200k vào quỹ mua giày cho bố, cộng 2.5h tiếng anh, điểm danh quản trị dự án và xóa việc nháp giúp tôi",
            },
        },
    )

    # Xác minh toàn bộ trên các API của Web
    cf3 = client.get("/api/finance/daily-cashflow", headers=headers).json()
    assert cf3["living_jar_balance"] == 890000  # 1,090,000 - 200,000

    jars3 = client.get("/api/finance/jars", headers=headers).json()
    tet3 = next(j for j in jars3 if j["id"] == tet_jar["id"])
    sg3 = next(s for s in tet3["sub_goals"] if s["id"] == sg_id)
    assert sg3["saved_amount"] == 200000

    goals3 = client.get("/api/focus/goals", headers=headers).json()
    g3 = next(g for g in goals3 if g["id"] == goal_id)
    assert g3["current_hours"] == 2.5

    att3 = client.get(
        f"/api/finance/school-attendance?start_date={today.isoformat()}&end_date={today.isoformat()}",
        headers=headers,
    ).json()
    assert any(a["schedule_id"] == sched_id and a["status"] == "attended" for a in att3["items"])

    tasks3 = client.get(f"/api/focus/matrix?date={today.isoformat()}", headers=headers).json()
    assert all(t["id"] != del_task_id for t in tasks3)


def test_free_study_multimodal_voice_photo_pomodoro_evening_and_nho(tg_ai_user, monkeypatch):
    """
    Kiểm thử trọn bộ 5 nâng cấp Telegram AI 3.7.0 + Chế độ Học tự do (không cộng nhầm vào Mục tiêu lớn):
    1. LOG_STUDY_SESSION môn 'Thương mại điện tử' (2h) khi Mục tiêu lớn là '700 giờ học tiếng anh' ->
       lưu StudySessionLog(goal_id=None), KHÔNG cộng nhầm vào current_hours của '700 giờ học tiếng anh'!
    2. Gửi Voice (message.voice) & Ảnh chụp chuyển khoản (message.photo) ->
       download_telegram_media_as_inline_part nạp base64 inlineData cho Gemini 2.5 Flash & đồng bộ lên Web.
    3. Bấm giờ Pomodoro trực tiếp trên Telegram (START_POMODORO + pomo_add15 + check_and_complete_due_telegram_pomodoros).
    4. Quản lý trí nhớ cá nhân (/nho thêm, delmem_0, clearmem).
    5. Bản tin Chốt ngày (/chotngay + ev_rollover_<YYYY-MM-DD>) & Cảnh báo vượt ngưỡng chi tiêu kèm buổi trống lịch.
    """
    from app.models import StudyGoal, StudySessionLog, TelegramPomodoroTimer
    from app.routers.focus import telegram_chat as tg_router
    from app.routers.focus.common import vn_now, vn_today
    from app.services import telegram_ai_service as ai_svc

    headers = tg_ai_user["headers"]
    chat_id = int(tg_ai_user["chat_id"])
    uid = tg_ai_user["user_id"]
    today = vn_today()

    sent_messages = []
    edited_messages = []
    captured_media_parts = []

    monkeypatch.setattr(tg_router, "send_telegram_chat_action", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(tg_router, "answer_telegram_callback", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(
        tg_router,
        "send_telegram_interactive_msg",
        lambda tok, cid, txt, reply_markup=None, parse_mode="HTML": (
            sent_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )
    monkeypatch.setattr(
        tg_router,
        "edit_telegram_msg",
        lambda tok, cid, mid, txt, reply_markup=None: (
            edited_messages.append({"text": txt, "markup": reply_markup}) or {"ok": True}
        ),
    )

    # Chuẩn bị Mục tiêu lớn '700 giờ học tiếng anh' với 10.0h ban đầu
    db = SessionLocal()
    try:
        db.query(StudySessionLog).filter(StudySessionLog.user_id == uid).delete()
        db.query(StudyGoal).filter(StudyGoal.user_id == uid).delete()
        db.query(TelegramPomodoroTimer).filter(TelegramPomodoroTimer.user_id == uid).delete()
        eng_goal = StudyGoal(
            user_id=uid,
            title="700 giờ học tiếng anh",
            target_hours=700.0,
            current_hours=10.0,
            is_completed=False,
        )
        db.add(eng_goal)
        db.commit()
        db.refresh(eng_goal)
        eng_goal_id = eng_goal.id
    finally:
        db.close()

    # 1. Học tự do môn 'Thương mại điện tử' 2 tiếng -> KHÔNG được cộng vào '700 giờ học tiếng anh'
    monkeypatch.setattr(
        ai_svc,
        "call_gemini_telegram_agent",
        lambda *a, **kw: {
            "reply": "Quá chăm Luân ơi! Tui ghi 2h học tự do Thương mại điện tử lên Web cho Luân rồi nha!",
            "actions": [
                {"mode": "EXECUTE", "type": "LOG_STUDY_SESSION", "title": "Thương mại điện tử", "hours": 2.0}
            ],
        },
    )
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 970001,
            "message": {
                "message_id": 71,
                "chat": {"id": chat_id},
                "text": "nay học Thương mại điện tử 2 tiếng ghi giúp tôi",
            },
        },
    )
    goals_check = client.get("/api/focus/goals", headers=headers).json()
    eng_after = next(g for g in goals_check if g["id"] == eng_goal_id)
    assert eng_after["current_hours"] == 10.0  # Giữ nguyên 10.0h, tuyệt đối không bị cộng nhầm!
    sessions_check = client.get("/api/focus/sessions", headers=headers).json()
    free_sess = next(s for s in sessions_check if "Thương mại điện tử" in (s.get("topic_note") or ""))
    assert free_sess["goal_id"] is None
    assert free_sess["duration_hours"] == 2.0

    # 2. Gửi Voice message & Ảnh chụp bill chuyển khoản
    monkeypatch.setattr(
        ai_svc,
        "download_telegram_media_as_inline_part",
        lambda token, file_id, default_mime="image/jpeg": {
            "inlineData": {
                "mimeType": "audio/ogg" if "voice" in file_id else "image/jpeg",
                "data": "ZmFrZV9tZWRpYV9ieXRlcw==",
            }
        },
    )

    def _fake_multimodal_gemini(friendly_name, user_message, history, live_context, media_part=None):
        captured_media_parts.append(media_part)
        mime = ((media_part or {}).get("inlineData") or {}).get("mimeType")
        if mime == "audio/ogg":
            return {
                "reply": "Tui nghe rõ voice của Luân rồi! Chốt ca ship +280k luôn nha!",
                "actions": [{"mode": "EXECUTE", "type": "COMPLETE_GIG_SHIFT", "title": "Ca chạy ship voice", "amount": 280000}],
            }
        return {
            "reply": "Tui đọc thấy ảnh bill chuyển khoản 65,000đ mua sách rồi nè, ghi chi luôn nha Luân?",
            "actions": [{"mode": "SUGGEST", "type": "LOG_EXPENSE", "title": "Chuyển khoản mua sách", "amount": 65000}],
        }

    monkeypatch.setattr(ai_svc, "call_gemini_telegram_agent", _fake_multimodal_gemini)

    # 2a. Voice message
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 970002,
            "message": {
                "message_id": 72,
                "chat": {"id": chat_id},
                "voice": {"file_id": "voice_file_123", "mime_type": "audio/ogg", "duration": 4},
            },
        },
    )
    assert captured_media_parts[-1]["inlineData"]["mimeType"] == "audio/ogg"

    # 2b. Photo bill message
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 970003,
            "message": {
                "message_id": 73,
                "chat": {"id": chat_id},
                "photo": [
                    {"file_id": "photo_small", "width": 90, "height": 90},
                    {"file_id": "photo_hd_bill", "width": 1080, "height": 1920},
                ],
                "caption": "bill vừa chuyển khoản nè",
            },
        },
    )
    assert captured_media_parts[-1]["inlineData"]["mimeType"] == "image/jpeg"
    assert "65,000đ" in sent_messages[-1]["text"]

    # 3. Bấm giờ Pomodoro trực tiếp trên Telegram (/pomo 30 Quản trị mạng -> +15p -> tự động hết giờ báo nghỉ)
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 970004,
            "message": {
                "message_id": 74,
                "chat": {"id": chat_id},
                "text": "/pomo 30 Quản trị mạng",
            },
        },
    )
    pomo_kb = sent_messages[-1]["markup"]["inline_keyboard"]
    add15_cb = pomo_kb[0][1]["callback_data"]
    assert add15_cb.startswith("pomo_add15_")
    timer_id = int(add15_cb.split("_")[-1])

    # Bấm +15p -> tăng lên 45 phút
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 970005,
            "callback_query": {
                "id": "cq_pomo_add",
                "data": add15_cb,
                "message": {"message_id": 75, "chat": {"id": chat_id}},
            },
        },
    )
    assert "45 phút" in edited_messages[-1]["text"]

    # Tua ends_at về quá khứ và chạy check_and_complete_due_telegram_pomodoros -> tự bắn thông báo hết giờ & cộng giờ học tự do!
    db = SessionLocal()
    try:
        tm = db.query(TelegramPomodoroTimer).filter(TelegramPomodoroTimer.id == timer_id).first()
        assert tm is not None and tm.goal_id is None  # Học tự do, không dính vào Tiếng Anh!
        tm.ends_at = vn_now() - datetime.timedelta(seconds=5)
        db.commit()

        completed_cnt = ai_svc.check_and_complete_due_telegram_pomodoros(db)
        assert completed_cnt == 1
    finally:
        db.close()

    assert "HẾT GIỜ POMODORO RỒI" in sent_messages[-1]["text"]
    assert "Quản trị mạng" in sent_messages[-1]["text"]

    # 4. Lệnh /nho quản lý trí nhớ cá nhân (thêm + xóa mục #1)
    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 970006,
            "message": {
                "message_id": 76,
                "chat": {"id": chat_id},
                "text": "/nho thêm Mình chỉ tập trung tốt nhất khung 21h-23h30",
            },
        },
    )
    assert "21h-23h30" in sent_messages[-1]["text"]
    del_cb = sent_messages[-1]["markup"]["inline_keyboard"][0][0]["callback_data"]
    assert del_cb == "delmem_0"

    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 970007,
            "callback_query": {
                "id": "cq_delmem",
                "data": "delmem_0",
                "message": {"message_id": 77, "chat": {"id": chat_id}},
            },
        },
    )
    assert "chưa có ghi nhớ cố định" in edited_messages[-1]["text"]

    # 5. Bản tin Chốt ngày (/chotngay) + bấm 1 chạm Dời việc chưa xong sang mai (ev_rollover_<YYYY-MM-DD>)
    task_res = client.post(
        "/api/focus/matrix",
        headers=headers,
        json={"title": "Làm slide thuyết trình TMĐT", "quadrant": 1, "date": today.isoformat()},
    )
    assert task_res.status_code in (200, 201)
    rollover_tid = task_res.json()["id"]

    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 970008,
            "message": {
                "message_id": 78,
                "chat": {"id": chat_id},
                "text": "/chotngay",
            },
        },
    )
    assert "CHỐT NGÀY CÙNG" in sent_messages[-1]["text"]
    ev_rollover_cb = sent_messages[-1]["markup"]["inline_keyboard"][0][0]["callback_data"]
    assert ev_rollover_cb == f"ev_rollover_{today.isoformat()}"

    client.post(
        "/api/notifications/telegram-webhook",
        json={
            "update_id": 970009,
            "callback_query": {
                "id": "cq_ev_roll",
                "data": ev_rollover_cb,
                "message": {"message_id": 79, "chat": {"id": chat_id}},
            },
        },
    )
    tomorrow = today + datetime.timedelta(days=1)
    tomorrow_tasks = client.get(f"/api/focus/matrix?date={tomorrow.isoformat()}", headers=headers).json()
    assert any(t["id"] == rollover_tid or t["title"] == "Làm slide thuyết trình TMĐT" for t in tomorrow_tasks)


def test_2d_round_robin_multi_key_and_4_model_pool_rotation(monkeypatch):
    """
    Kiểm thử Bể Xoay Vòng Hạn Mức 2 Chiều (Multi-API-Key × 4 Model Round-Robin):
    1. Mỗi lượt gọi tự động xoay sang luồng (Key, Model) kế tiếp, không dồn tải vào 1 model 5 RPM.
    2. Nếu Key 1 bị sai ký tự (400 API key not valid) và Model đầu của Key 2 bị 429 Too Many Requests,
       bể tự động cách ly Key 1 + tạm nghỉ slot 429 và nhảy sang Model kế tiếp của Key 2 ngay trong cùng 1 lượt gọi!
    """
    from app.ai import gemini_pool

    monkeypatch.setenv("GEMINI_API_KEYS", "bad_render_key_FA00_1234567890,good_key_A_FA0O_1234567890,good_key_B_9999_1234567890")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    gemini_pool._slot_cooldown_until.clear()
    gemini_pool._bad_key_until.clear()
    gemini_pool._rr_cursor = 0

    called_urls = []

    class FakeResp:
        def __init__(self, status_code, body_dict=None, text=""):
            self.status_code = status_code
            self._body = body_dict or {}
            self.text = text

        def json(self):
            return self._body

    def fake_post(url, json=None, timeout=28):
        called_urls.append(url)
        if "bad_render_key_FA00" in url:
            return FakeResp(400, text="API key not valid. Please pass a valid API key.")
        if "good_key_A" in url and "gemini-2.5-flash:" in url:
            return FakeResp(429, text="Resource has been exhausted (e.g. check quota).")
        return FakeResp(
            200,
            body_dict={"candidates": [{"content": {"parts": [{"text": '{"reply":"ok","actions":[]}'}]}}]},
        )

    res1 = gemini_pool.generate_content_with_rotation({"contents": []}, post_fn=fake_post)
    assert res1 is not None
    _, model1, _ = res1

    res2 = gemini_pool.generate_content_with_rotation({"contents": []}, post_fn=fake_post)
    assert res2 is not None
    _, model2, _ = res2

    res3 = gemini_pool.generate_content_with_rotation({"contents": []}, post_fn=fake_post)
    assert res3 is not None
    _, model3, _ = res3

    # Lượt 2 & 3 không bao giờ gọi lại bad_render_key_FA00 (đã bị cách ly tự động!) và xoay vòng qua các model khác nhau
    assert len({model1, model2, model3}) >= 2
    assert sum(1 for u in called_urls if "bad_render_key_FA00" in u) == 1


def test_deep_analytics_context_cot_follow_ups_and_phantich(tg_ai_user, monkeypatch):
    from app.database import SessionLocal
    from app.models import TetEarningPlan
    from app.models_auth import User
    from app.routers.focus.common import vn_today
    from app.services import telegram_ai_service as ai_svc
    from app.routers.focus import telegram_chat

    headers = tg_ai_user["headers"]
    chat_id = tg_ai_user["chat_id"]
    uid = tg_ai_user["user_id"]

    # Seed Hũ Tết, 30-day expense, and TetEarningPlan
    jars = client.get("/api/finance/jars", headers=headers).json()
    living = next(j for j in jars if j["jar_type"] == "LIVING")
    tet = next(j for j in jars if j["jar_type"] == "TET")
    client.post("/api/finance/income", headers=headers, json={"amount": 2000000, "jar_id": tet["id"], "description": "Chạy ship Tết"})
    client.post(
        "/api/finance/expense",
        headers=headers,
        json={"amount": 600000, "jar_id": living["id"], "category": "an_uong", "description": "Uống bia cùng bạn", "cumulative_only": True},
    )

    db = SessionLocal()
    try:
        plan = db.query(TetEarningPlan).filter(TetEarningPlan.user_id == uid).first()
        if not plan:
            plan = TetEarningPlan(
                user_id=uid,
                plan_name="Kế hoạch Tết",
                tet_target_amount=15000000,
                tet_date=vn_today() + datetime.timedelta(days=45),
            )
            db.add(plan)
            db.commit()
        user_obj = db.query(User).filter(User.id == uid).first()
        ctx = ai_svc.build_user_live_context(db, user_obj)
    finally:
        db.close()

    assert "[NHỊP ĐỘ TẬP TRUNG POMODORO & TỐC ĐỘ MỤC TIÊU 14 NGÀY]" in ctx
    assert "[PHÂN TÍCH XU HƯỚNG CHI TIÊU 30 NGÀY & 10 KHOẢN CHI GẦN NHẤT]" in ctx
    assert "Uống bia cùng bạn" in ctx
    assert "[ĐƯỜNG BĂNG MỤC TIÊU TẾT (TET RUNWAY)]" in ctx
    assert "thinking" in ai_svc.TELEGRAM_AGENT_SCHEMA["properties"]
    assert "follow_up_prompts" in ai_svc.TELEGRAM_AGENT_SCHEMA["properties"]

    sent_msgs = []
    monkeypatch.setattr(telegram_chat, "send_telegram_chat_action", lambda *a, **k: True)
    monkeypatch.setattr(telegram_chat, "answer_telegram_callback", lambda *a, **k: True)
    monkeypatch.setattr(
        telegram_chat,
        "send_telegram_interactive_msg",
        lambda tok, cid, text, reply_markup=None: sent_msgs.append({"text": text, "kb": reply_markup}),
    )

    received_prompts = []

    def fake_gemini(friendly_name, user_message, history, live_context, media_part=None):
        received_prompts.append(user_message)
        return {
            "thinking": "SECRET_INTERNAL_REASONING_SHOULD_NOT_LEAK",
            "reply": "Phân tích sâu 360°: Tuần này bạn chi 600k uống bia, cần chạy thêm 3 ca/tuần để kịp Hũ Tết.",
            "follow_up_prompts": ["Soi top khoản chi tháng này", "Xếp lịch chạy bù tuần này"],
            "actions": [],
        }

    monkeypatch.setattr(ai_svc, "call_gemini_telegram_agent", fake_gemini)

    # 1. Trigger /phantich
    db1 = SessionLocal()
    try:
        telegram_chat.process_telegram_update_payload(
            {"update_id": 991001, "message": {"chat": {"id": int(chat_id)}, "text": "/phantich"}},
            db1,
        )
    finally:
        db1.close()
    assert len(sent_msgs) == 1
    assert "SECRET_INTERNAL_REASONING_SHOULD_NOT_LEAK" not in sent_msgs[0]["text"]
    assert "Phân tích sâu 360°" in sent_msgs[0]["text"]
    kb0 = sent_msgs[0]["kb"]["inline_keyboard"]
    assert len(kb0) == 2
    cb_data = kb0[0][0]["callback_data"]
    assert cb_data.startswith("ai_ask_") and cb_data.endswith("_0")

    # 2. Tap smart follow-up button ai_ask_<msg_id>_0
    db2 = SessionLocal()
    try:
        telegram_chat.process_telegram_update_payload(
            {
                "update_id": 991002,
                "callback_query": {
                    "id": "cq_ask_1",
                    "data": cb_data,
                    "message": {"message_id": 555, "chat": {"id": int(chat_id)}, "text": "prev"},
                },
            },
            db2,
        )
    finally:
        db2.close()
    assert len(sent_msgs) == 2
    assert any("Soi top khoản chi tháng này" in p for p in received_prompts)






