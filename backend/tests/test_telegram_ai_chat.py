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

        chat_id = "8887776661"
        db.query(TelegramChatMessage).filter(TelegramChatMessage.chat_id == chat_id).delete()
        db.query(DailyMatrixTask).filter(DailyMatrixTask.user_id == user.id).delete()
        db.query(GigShiftPlan).filter(GigShiftPlan.user_id == user.id).delete()
        db.query(JarTransaction).filter(JarTransaction.user_id == user.id).delete()
        db.query(FinancialJar).filter(FinancialJar.user_id == user.id).delete()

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

