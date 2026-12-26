import html
import json
import os
import re
import time
import urllib.request
import urllib.parse
import urllib.error
from typing import Optional, Dict, Any, List
from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, HTTPException, status, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func

from app.database import get_db, SessionLocal
import datetime
from app.models import (
    NotificationSetting,
    FinancialJar,
    JarTransaction,
    MonthlyFixedBill,
    TetEarningPlan,
    GigShiftPlan,
    SchoolClassSchedule,
    SchoolClassAttendance,
    TelegramChatMessage,
    TelegramPomodoroTimer,
    DailyMatrixTask,
    StudyGoal,
)
from app.schemas import TelegramWebhookStatusResponse
from app.models_auth import User
from app.routers.auth import get_current_user_optional, get_current_user
from app.routers.focus.common import _get_real_user, vn_today, vn_now
from app.services.phenikaa_sync import is_class_scheduled_on_date

router = APIRouter()

DEFAULT_CLOUD_BACKEND_URL = "https://pomodoro-lifequest.onrender.com"
_local_poll_offsets: Dict[str, int] = {}
_webhook_active_cache: Dict[str, tuple] = {}  # token -> (checked_ts, has_webhook_bool)

# Bàn phím nút bấm cố định ngay dưới khung chat Telegram — người dùng chỉ cần chạm 1 phát không phải gõ lệnh
MAIN_REPLY_KEYBOARD: Dict[str, Any] = {
    "keyboard": [
        [{"text": "📅 Lịch hôm nay"}, {"text": "💸 Thu chi hôm nay"}],
        [{"text": "📌 Phí cố định"}, {"text": "🏺 Hũ tài chính"}],
        [{"text": "⏱️ Bấm giờ Pomo"}, {"text": "🛵 Ca chạy mục tiêu"}],
        [{"text": "🧠 Phân tích sâu"}, {"text": "🔮 Dự báo"}, {"text": "🌙 Chốt ngày"}],
    ],
    "resize_keyboard": True,
    "is_persistent": True,
    "input_field_placeholder": "Nhắn chữ, gửi Voice 🎙️, gửi Ảnh bill 📸 hoặc bấm nút dưới...",
}

BOT_SLASH_COMMANDS: List[Dict[str, str]] = [
    {"command": "pomo", "description": "⏱️ Bấm giờ học Pomodoro / Học tự do ngay trên Telegram"},
    {"command": "lich", "description": "📅 Xem lịch học, ca làm & việc hôm nay"},
    {"command": "tuan", "description": "🗓️ Xem thời khóa biểu & lịch trình cả tuần"},
    {"command": "viec", "description": "✅ Xem & tick nhanh công việc cần làm hôm nay"},
    {"command": "thuchi", "description": "💸 Xem Số Tiền Hiện Có & thu - chi hôm nay"},
    {"command": "phicodinh", "description": "📌 Giữ tiền & quản lý Phí cố định hằng tháng (AI, 4G...)"},
    {"command": "hu", "description": "🏺 Xem các Hũ tiết kiệm & Mục tiêu con"},
    {"command": "cachay", "description": "🛵 Xem lịch các ca chạy / ca làm mục tiêu"},
    {"command": "phantich", "description": "🧠 Phân tích sâu đa chiều 360° tài chính, Hũ Tết & nhịp học"},
    {"command": "dubao", "description": "🔮 Dự báo 3 kịch bản Hũ Tết, ETA mục tiêu & ngày quá tải 5 ngày tới"},
    {"command": "chotngay", "description": "🌙 Tổng kết chốt ngày & dời việc chưa xong sang mai"},
    {"command": "nho", "description": "🧠 Xem & quản lý các thói quen AI đang ghi nhớ về bạn"},
    {"command": "apikey", "description": "🔑 Xem & thêm API Key Gemini xoay vòng không giới hạn"},
    {"command": "clear", "description": "🧹 Xóa lịch sử trò chuyện cũ để đổi chủ đề AI"},
    {"command": "ontap", "description": "🧠 Ôn tập lặp lại ngắt quãng (SM-2) & gợi nhắc học mới"},
    {"command": "baothuc", "description": "⏰ Kết nối Báo thức thật trên iPhone (Apple Shortcuts)"},
    {"command": "gankenh", "description": "🗂️ Tách phòng thông báo Lịch / Chi tiêu / Tâm sự / Ôn tập"},
    {"command": "help", "description": "📋 Mở bảng nút bấm & hướng dẫn nhanh"},
]

from contextvars import ContextVar as _ContextVar

_current_telegram_thread_id: _ContextVar[Optional[int]] = _ContextVar("current_telegram_thread_id", default=None)

ROUTE_KEY_LABELS: Dict[str, str] = {
    "lich": "📅 Lịch học & Thông báo tự động",
    "taichinh": "💸 Chi tiêu & Hũ Tết",
    "tamsu": "💬 Tâm sự & Phân tích sâu AI",
    "ontap": "🧠 Ôn tập & Ghi nhớ (SRS SM-2)",
    "pomo": "⏱️ Học tập & Bấm giờ Pomodoro",
}


def _build_srs_question_payload(
    card: Any,
    remaining_count: int,
    show_hint: bool = False,
    show_back: bool = False,
) -> tuple:
    import html as _html
    from app.services.srs_service import compute_sm2_next

    subj = _html.escape(str(card.subject or "Tổng hợp"))
    front = _html.escape(str(card.front or ""))
    back = _html.escape(str(card.back or ""))
    hint = _html.escape(str(card.hint or "")) if card.hint else ""
    type_icon = "🇬🇧" if card.card_type == "vocab" else "💡"

    lines = [
        f"🧠 <b>ÔN TẬP LẶP LẠI NGẮT QUÃNG (SM-2)</b> • Còn <code>{remaining_count}</code> thẻ",
        f"📚 <b>Môn:</b> {type_icon} <code>{subj}</code> | Lần nhớ: <b>{int(card.repetitions or 0)}</b>\n",
        f"❓ <b>Câu hỏi / Từ vựng:</b>\n{front}",
    ]
    if show_hint and hint:
        lines.append(f"\n💡 <i>Gợi ý: {hint}</i>")

    if not show_back:
        row_btns = []
        if hint and not show_hint:
            row_btns.append({"text": "💡 Gợi ý", "callback_data": f"srs_hint_{card.id}"})
        row_btns.append({"text": "👀 Xem đáp án", "callback_data": f"srs_show_{card.id}"})
        kb = {"inline_keyboard": [row_btns]}
    else:
        lines.append(f"\n✅ <b>Đáp án & Giải thích:</b>\n{back}")
        lines.append("\n👇 <i>Bạn nhớ thẻ này ở mức nào? (Hệ thống tự tính lịch ôn tiếp theo SM-2):</i>")
        _, iv1, _, _, _ = compute_sm2_next(card.repetitions or 0, card.interval_days or 1, card.ease_factor or 2.5, 1)
        _, iv3, _, _, _ = compute_sm2_next(card.repetitions or 0, card.interval_days or 1, card.ease_factor or 2.5, 3)
        _, iv4, _, _, _ = compute_sm2_next(card.repetitions or 0, card.interval_days or 1, card.ease_factor or 2.5, 4)
        _, iv5, _, _, _ = compute_sm2_next(card.repetitions or 0, card.interval_days or 1, card.ease_factor or 2.5, 5)
        kb = {
            "inline_keyboard": [
                [
                    {"text": f"😵 Quên ({iv1}d)", "callback_data": f"srs_rate_{card.id}_1"},
                    {"text": f"😓 Khó ({iv3}d)", "callback_data": f"srs_rate_{card.id}_3"},
                ],
                [
                    {"text": f"🙂 Nhớ tốt ({iv4}d)", "callback_data": f"srs_rate_{card.id}_4"},
                    {"text": f"🚀 Quá dễ ({iv5}d)", "callback_data": f"srs_rate_{card.id}_5"},
                ],
            ]
        }
    return "\n".join(lines), kb


def _build_srs_all_done_payload(friendly_name: str, stats: Dict[str, Any], bonus_note: str = "") -> tuple:
    deck_lines = "\n".join(
        f"• <code>{d['subject']}</code>: {d['total_cards']} thẻ ({d['mastered_cards']} đã thuộc sâu)"
        for d in (stats.get("decks") or [])[:6]
    )
    msg = (
        f"🎉 <b>ĐỈNH QUÁ {friendly_name.upper()} ƠI! ĐÃ ÔN SẠCH HẾT THẺ HÔM NAY RỒI!</b>{bonus_note}\n\n"
        f"📊 <b>Kho trí nhớ của {friendly_name}:</b> {stats['total_cards']} thẻ • {stats['mastered_cards']} thẻ đã thuộc sâu (≥14 ngày)\n"
        f"{deck_lines}\n\n"
        f"🔥 <b>Não đang nóng máy cực tốt — ôn hết rồi thì HỌC KIẾN THỨC MỚI TIẾP ĐI NÀO!</b>\n"
        f"<i>(Học xong nhớ kể lại cho tui để tạo thêm thẻ ôn tập ngắt quãng nhé!)</i>"
    )
    kb = {
        "inline_keyboard": [
            [
                {"text": "⏱️ Học mới 25 phút", "callback_data": "pomostart_25_0"},
                {"text": "⚡ Học mới 45 phút", "callback_data": "pomostart_45_0"},
            ]
        ]
    }
    return msg, kb


def _detect_room_role_for_chat(
    setting: Optional[NotificationSetting],
    chat_id: str,
    thread_id: Optional[int],
) -> Optional[str]:
    from app.routers.notifications import parse_telegram_channel_routes

    routes = parse_telegram_channel_routes(setting)
    for r_key, info in routes.items():
        if not isinstance(info, dict):
            continue
        if str(info.get("chat_id", "")).strip() == str(chat_id).strip():
            r_tid = info.get("thread_id")
            if (r_tid is None and thread_id is None) or (r_tid is not None and thread_id is not None and int(r_tid) == int(thread_id)):
                return r_key
    return None


def _resolve_setting_for_chat_id(
    db: Session,
    chat_id: str,
    from_user_id: Optional[str] = None,
) -> Optional[NotificationSetting]:
    """
    Tìm đúng NotificationSetting của tài khoản cá nhân thực tế ứng với chat_id (hoặc from_user_id khi nhắn trong Nhóm/Topic).
    Nếu từng có bản ghi admin cũ trùng chat_id, luôn ưu tiên tài khoản cá nhân đang bật và mới cập nhật nhất.
    """
    def _pick_best(rows_list: List[NotificationSetting]) -> Optional[NotificationSetting]:
        if not rows_list:
            return None
        if len(rows_list) == 1:
            return rows_list[0]
        for s in rows_list:
            if not s.user_id:
                continue
            u = db.query(User).filter(User.id == s.user_id).first()
            if u and (u.username or "").lower() != "admin":
                return s
        return rows_list[0]

    rows = (
        db.query(NotificationSetting)
        .filter(NotificationSetting.telegram_chat_id == chat_id)
        .order_by(NotificationSetting.telegram_enabled.desc(), NotificationSetting.updated_at.desc(), NotificationSetting.id.desc())
        .all()
    )
    found = _pick_best(rows)
    if found:
        return found

    if from_user_id and str(from_user_id).strip() != str(chat_id).strip():
        owner_rows = (
            db.query(NotificationSetting)
            .filter(NotificationSetting.telegram_chat_id == str(from_user_id).strip())
            .order_by(NotificationSetting.telegram_enabled.desc(), NotificationSetting.updated_at.desc(), NotificationSetting.id.desc())
            .all()
        )
        return _pick_best(owner_rows)
    return None


def register_telegram_bot_commands(token: str) -> dict:
    """Đăng ký danh sách lệnh vào nút [☰ Menu] góc trái khung chat Telegram."""
    url = f"https://api.telegram.org/bot{token.strip()}/setMyCommands"
    payload = json.dumps({"commands": BOT_SLASH_COMMANDS}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as e:
        return {"ok": False, "error": str(e)}


def send_telegram_interactive_msg(
    token: str,
    chat_id: str,
    text: str,
    reply_markup: Optional[Dict[str, Any]] = None,
    parse_mode: Optional[str] = "HTML",
    message_thread_id: Optional[int] = None,
) -> dict:
    """Gửi tin nhắn Telegram kèm bàn phím inline hoặc markup tương tác (hỗ trợ Topic message_thread_id & tự fallback plain text)."""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body: Dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
    }
    eff_tid = message_thread_id if message_thread_id is not None else _current_telegram_thread_id.get()
    if eff_tid is not None:
        body["message_thread_id"] = int(eff_tid)
    if parse_mode:
        body["parse_mode"] = parse_mode
    if reply_markup:
        body["reply_markup"] = reply_markup

    payload = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as he:
        err_txt = he.read().decode("utf-8", errors="ignore")
        if parse_mode and "can't parse entities" in err_txt.lower():
            return send_telegram_interactive_msg(
                token,
                chat_id,
                text,
                reply_markup=reply_markup,
                parse_mode=None,
                message_thread_id=eff_tid,
            )
        return {"ok": False, "error": err_txt}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def send_telegram_chat_action(
    token: str,
    chat_id: str,
    action: str = "typing",
    message_thread_id: Optional[int] = None,
) -> dict:
    """Hiển thị trạng thái 'Bot đang gõ...' (typing) trên Telegram trong lúc chờ AI suy nghĩ."""
    url = f"https://api.telegram.org/bot{token}/sendChatAction"
    body: Dict[str, Any] = {"chat_id": chat_id, "action": action}
    eff_tid = message_thread_id if message_thread_id is not None else _current_telegram_thread_id.get()
    if eff_tid is not None:
        body["message_thread_id"] = int(eff_tid)
    payload = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as e:
        return {"ok": False, "error": str(e)}


def answer_telegram_callback(token: str, callback_query_id: str, text: Optional[str] = None) -> dict:
    """Trả lời CallbackQuery khi người dùng bấm nút trên Telegram để tắt biểu tượng loading."""
    url = f"https://api.telegram.org/bot{token}/answerCallbackQuery"
    body: Dict[str, Any] = {"callback_query_id": callback_query_id}
    if text:
        body["text"] = text
    payload = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as e:
        return {"ok": False, "error": str(e)}


def edit_telegram_msg(
    token: str,
    chat_id: str,
    message_id: int,
    text: str,
    reply_markup: Optional[Dict[str, Any]] = None,
) -> dict:
    """Chỉnh sửa tin nhắn Telegram sau khi người dùng bấm chọn một nút."""
    url = f"https://api.telegram.org/bot{token}/editMessageText"
    body: Dict[str, Any] = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
        "parse_mode": "HTML",
    }
    if reply_markup is not None:
        body["reply_markup"] = reply_markup
    payload = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as e:
        return {"ok": False, "error": str(e)}


def notify_bank_expense_detected(
    db: Session,
    user_id: Optional[int],
    amount: float,
    content: Optional[str] = None,
) -> bool:
    """
    Kích hoạt khi phát hiện biến động tài khoản TRỪ TIỀN (chuyển khoản đi).
    Gửi tin nhắn qua Telegram hỏi người dùng tiêu tiền vì việc gì kèm nút bấm nhanh.
    """
    settings = db.query(NotificationSetting).filter(
        NotificationSetting.user_id == user_id if user_id else NotificationSetting.user_id.is_(None)
    ).first()

    if not settings or not settings.telegram_bot_token or not settings.telegram_chat_id:
        return False

    token = settings.telegram_bot_token.strip()
    chat_id = settings.telegram_chat_id.strip()

    amt_int = int(abs(amount))
    amt_formatted = f"{amt_int:,.0f}đ"
    note_content = f"\n<i>Nội dung CK: {content}</i>" if content else ""

    text = (
        f"💳 <b>Phát hiện giao dịch chuyển tiền:</b> <code>{amt_formatted}</code>{note_content}\n\n"
        f"👉 <b>Bạn vừa chi tiêu việc gì thế?</b>\n"
        f"Hãy chọn danh mục bên dưới để mình ghi vào sổ và trừ vào <b>Hũ Sinh Hoạt</b> nhé:"
    )

    reply_markup = {
        "inline_keyboard": [
            [
                {"text": "🍜 Ăn uống", "callback_data": f"cat_an_uong_{amt_int}"},
                {"text": "⛽ Đổ xăng", "callback_data": f"cat_xang_xe_{amt_int}"},
            ],
            [
                {"text": "🛒 Mua sắm", "callback_data": f"cat_mua_sam_{amt_int}"},
                {"text": "📚 Học tập", "callback_data": f"cat_hoc_tap_{amt_int}"},
            ],
            [
                {"text": "💡 Chi tiêu khác", "callback_data": f"cat_khac_{amt_int}"},
                {"text": "❌ Không ghi nhận", "callback_data": "cancel_tx"},
            ],
        ]
    }

    res = send_telegram_interactive_msg(token, chat_id, text, reply_markup)
    return res.get("ok", False)


def notify_gig_income_detected(
    db: Session,
    user_id: Optional[int],
    amount: float,
    content: Optional[str] = None,
) -> bool:
    """
    Kích hoạt khi phát hiện biến động tài khoản CỘNG TIỀN (thu nhập ca chạy 10h-14h).
    Gửi tin nhắn chúc mừng và hỏi phân bổ vào Hũ Tết (60%) & Hũ Sinh Hoạt (40%).
    """
    settings = db.query(NotificationSetting).filter(
        NotificationSetting.user_id == user_id if user_id else NotificationSetting.user_id.is_(None)
    ).first()

    if not settings or not settings.telegram_bot_token or not settings.telegram_chat_id:
        return False

    token = settings.telegram_bot_token.strip()
    chat_id = settings.telegram_chat_id.strip()

    amt_int = int(abs(amount))
    amt_formatted = f"{amt_int:,.0f}đ"
    tet_amt = int(round(amt_int * 0.6))
    living_amt = amt_int - tet_amt

    text = (
        f"🎉 <b>Phát hiện tiền về tài khoản:</b> <code>{amt_formatted}</code>!\n\n"
        f"🛵 Bạn vừa hoàn thành ca chạy kiếm tiền đúng không? Bạn có muốn phân bổ vào các Hũ để chuẩn bị đón Tết không?\n\n"
        f"• 🧧 <b>Hũ Tiêu Tết (60%):</b> +{tet_amt:,.0f}đ\n"
        f"• 🍲 <b>Hũ Sinh Hoạt (40%):</b> +{living_amt:,.0f}đ"
    )

    today = vn_today()
    planned_today = (
        db.query(GigShiftPlan)
        .filter(
            GigShiftPlan.user_id == user_id if user_id else GigShiftPlan.user_id.is_(None),
            GigShiftPlan.shift_date == today,
            GigShiftPlan.status == "planned",
        )
        .order_by(GigShiftPlan.start_time.asc())
        .all()
    )

    keyboard_rows = []
    for sp in planned_today[:2]:
        keyboard_rows.append([
            {
                "text": f"🎯 Chốt ca hôm nay: {sp.title[:28]}",
                "callback_data": f"gigplan_{sp.id}_{amt_int}",
            }
        ])

    keyboard_rows.extend([
        [
            {"text": "✅ Phân bổ 60% Tết - 40% Sống", "callback_data": f"gig_split_{amt_int}"},
        ],
        [
            {"text": "🏺 Nạp 100% vào Hũ Tết", "callback_data": f"gig_tet100_{amt_int}"},
            {"text": "🍲 Nạp 100% vào Hũ Sinh Hoạt", "callback_data": f"gig_living100_{amt_int}"},
        ],
        [
            {"text": "❌ Bỏ qua", "callback_data": "cancel_tx"},
        ],
    ])
    reply_markup = {"inline_keyboard": keyboard_rows}

    res = send_telegram_interactive_msg(token, chat_id, text, reply_markup)
    return res.get("ok", False)


def _run_ai_conversation_worker(
    user_id: Optional[int],
    token: str,
    chat_id: str,
    user_text: str,
    update_id: Optional[int],
    media_file_id: Optional[str] = None,
    media_default_mime: str = "image/jpeg",
    media_kind: Optional[str] = None,
    message_thread_id: Optional[int] = None,
    room_role: Optional[str] = None,
) -> None:
    """Chạy hội thoại AI (hỗ trợ cả Text, Voice 🎙️, Ảnh 📸 & Topic tách bộ nhớ riêng) với phiên DB độc lập."""
    from app.services.telegram_ai_service import (
        download_telegram_media_as_inline_part,
        handle_natural_telegram_conversation,
    )

    tid_tok = _current_telegram_thread_id.set(message_thread_id)
    worker_db = SessionLocal()
    try:
        media_part = None
        if media_file_id:
            media_part = download_telegram_media_as_inline_part(
                token=token,
                file_id=media_file_id,
                default_mime=media_default_mime,
            )
        user_obj = worker_db.query(User).filter(User.id == user_id).first() if user_id else None
        memory_chat_key = f"{chat_id}:t{message_thread_id}" if message_thread_id is not None else chat_id
        result = handle_natural_telegram_conversation(
            db=worker_db,
            user=user_obj,
            chat_id=memory_chat_key,
            user_text=user_text,
            update_id=update_id,
            media_part=media_part,
            media_kind=media_kind,
            room_role=room_role,
        )
        if not result:
            return
        chunks: List[str] = result.get("html_chunks") or []
        markup = result.get("reply_markup")
        for idx, chunk in enumerate(chunks):
            attach_markup = (markup or MAIN_REPLY_KEYBOARD) if idx == len(chunks) - 1 else None
            send_telegram_interactive_msg(token, chat_id, chunk, reply_markup=attach_markup)
    except Exception as exc:
        print(f"[Telegram AI Worker Error] chat={chat_id} err={exc}", flush=True)
        try:
            send_telegram_interactive_msg(
                token,
                chat_id,
                "⚠️ Tui vừa gặp trục trặc kỹ thuật nhỏ khi xử lý tin nhắn này, bạn nhắn lại giúp tui sau vài giây nhé!",
            )
        except Exception:
            pass
    finally:
        worker_db.close()
        _current_telegram_thread_id.reset(tid_tok)


@router.post("/telegram-webhook")
async def telegram_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """
    Webhook tiếp nhận tin nhắn trò chuyện AI 2 chiều và tương tác nút bấm trực tiếp từ Telegram Bot.
    """
    try:
        body = await request.json()
    except Exception:
        return {"ok": False, "detail": "Invalid JSON"}

    return process_telegram_update_payload(body, db, background_tasks=background_tasks)


def process_telegram_update_payload(
    body: Dict[str, Any],
    db: Session,
    background_tasks: Optional[BackgroundTasks] = None,
) -> Dict[str, Any]:
    update_id = body.get("update_id")

    # 1. XỬ LÝ KHI NGƯỜI DÙNG BẤM NÚT (CALLBACK QUERY)
    if "callback_query" in body:
        cq = body["callback_query"]
        cq_id = cq["id"]
        data = cq.get("data", "")
        msg = cq.get("message", {})
        chat_id = str(msg.get("chat", {}).get("id", ""))
        from_user_id = str((cq.get("from") or {}).get("id", "")) or None
        raw_tid = msg.get("message_thread_id")
        thread_id = int(raw_tid) if raw_tid is not None else None
        message_id = msg.get("message_id")
        _current_telegram_thread_id.set(thread_id)

        # Tìm user tương ứng với chat_id hoặc from_user_id (hỗ trợ cả DM lẫn Nhóm/Topic)
        setting = _resolve_setting_for_chat_id(db, chat_id, from_user_id=from_user_id)
        token = setting.telegram_bot_token if setting else None
        user_id = setting.user_id if setting else None

        if not token:
            return {"ok": True}

        # Nút Học Lặp Lại Ngắt Quãng (SRS SM-2): srs_start, srs_hint_<id>, srs_show_<id>, srs_rate_<id>_<q>
        if data == "srs_start":
            from app.services.srs_service import get_due_cards, get_srs_summary_stats
            from app.services.telegram_ai_service import resolve_friendly_first_name

            user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
            friendly = resolve_friendly_first_name(user_obj)
            due = get_due_cards(db, user_id, limit=50)
            if not due:
                st = get_srs_summary_stats(db, user_id)
                done_msg, done_kb = _build_srs_all_done_payload(friendly, st)
                answer_telegram_callback(token, cq_id, "Bạn đã ôn sạch hết thẻ hôm nay rồi!")
                send_telegram_interactive_msg(token, chat_id, done_msg, reply_markup=done_kb)
                return {"ok": True}
            q_html, q_kb = _build_srs_question_payload(due[0], len(due))
            answer_telegram_callback(token, cq_id, f"Bắt đầu ôn {len(due)} thẻ!")
            send_telegram_interactive_msg(token, chat_id, q_html, reply_markup=q_kb)
            return {"ok": True}

        srs_view_cb = re.match(r"^srs_(hint|show)_(\d+)$", data)
        if srs_view_cb:
            from app.models import StudyReviewCard
            from app.services.srs_service import get_due_cards

            v_mode = srs_view_cb.group(1)
            cid_card = int(srs_view_cb.group(2))
            card = db.query(StudyReviewCard).filter(
                StudyReviewCard.id == cid_card,
                StudyReviewCard.user_id == user_id if user_id else StudyReviewCard.user_id.is_(None),
                StudyReviewCard.is_active == True,
            ).first()
            if not card:
                answer_telegram_callback(token, cq_id, "Không tìm thấy thẻ ôn tập!")
                return {"ok": True}
            due_cnt = max(1, len(get_due_cards(db, user_id, limit=100)))
            q_html, q_kb = _build_srs_question_payload(
                card,
                due_cnt,
                show_hint=(v_mode == "hint"),
                show_back=(v_mode == "show"),
            )
            answer_telegram_callback(token, cq_id, "Đã mở!" if v_mode == "show" else "Đã hiện gợi ý!")
            edit_telegram_msg(token, chat_id, message_id, q_html, reply_markup=q_kb)
            return {"ok": True}

        srs_rate_cb = re.match(r"^srs_rate_(\d+)_([1345])$", data)
        if srs_rate_cb:
            from app.models import StudyReviewCard
            from app.services.srs_service import get_due_cards, get_srs_summary_stats, submit_card_review
            from app.services.telegram_ai_service import resolve_friendly_first_name

            cid_card = int(srs_rate_cb.group(1))
            q_val = int(srs_rate_cb.group(2))
            card = db.query(StudyReviewCard).filter(
                StudyReviewCard.id == cid_card,
                StudyReviewCard.user_id == user_id if user_id else StudyReviewCard.user_id.is_(None),
                StudyReviewCard.is_active == True,
            ).first()
            if not card:
                answer_telegram_callback(token, cq_id, "Không tìm thấy thẻ ôn tập!")
                return {"ok": True}

            res = submit_card_review(db, card, q_val)
            q_labels = {1: "😵 Quên", 3: "😓 Khó nhớ", 4: "🙂 Nhớ tốt", 5: "🚀 Quá dễ"}
            answer_telegram_callback(token, cq_id, f"{q_labels.get(q_val, '')} • Hẹn ôn sau {res['next_interval_days']} ngày (+{res['pearls_awarded']}💎)")
            edit_telegram_msg(
                token,
                chat_id,
                message_id,
                f"✅ <b>Đã ôn:</b> {card.front[:120]}\n"
                f"• Mức nhớ: <b>{q_labels.get(q_val, '')}</b> → Hẹn ôn lại sau <code>{res['next_interval_days']} ngày</code> ({res['next_review_date']}) | <code>+{res['pearls_awarded']} 💎</code>",
                reply_markup={"inline_keyboard": []},
            )

            next_due = get_due_cards(db, user_id, limit=50)
            if next_due:
                nq_html, nq_kb = _build_srs_question_payload(next_due[0], len(next_due))
                send_telegram_interactive_msg(token, chat_id, nq_html, reply_markup=nq_kb)
            else:
                user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
                friendly = resolve_friendly_first_name(user_obj)
                st = get_srs_summary_stats(db, user_id)
                done_msg, done_kb = _build_srs_all_done_payload(friendly, st, bonus_note=f"\n💎 <i>Vừa cộng +{res['pearls_awarded']} Ngọc Pha Lê!</i>")
                send_telegram_interactive_msg(token, chat_id, done_msg, reply_markup=done_kb)
            return {"ok": True}

        # Nút điều khiển phiên Pomodoro trên Telegram: pomo_finish_<id>, pomo_add15_<id>, pomo_cancel_<id>
        pomo_cb = re.match(r"^pomo_(finish|add15|cancel)_(\d+)$", data)
        if pomo_cb:
            from app.services.telegram_ai_service import (
                build_pomodoro_control_keyboard,
                cancel_telegram_pomodoro_timer,
                extend_telegram_pomodoro_timer,
                finish_telegram_pomodoro_timer,
                resolve_friendly_first_name,
            )

            p_act = pomo_cb.group(1)
            tid = int(pomo_cb.group(2))
            timer = (
                db.query(TelegramPomodoroTimer)
                .filter(TelegramPomodoroTimer.id == tid, TelegramPomodoroTimer.chat_id == chat_id)
                .first()
            )
            user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
            friendly = resolve_friendly_first_name(user_obj)

            if not timer or timer.status != "running":
                answer_telegram_callback(token, cq_id, "Phiên Pomodoro này đã kết thúc trước đó rồi nha!")
                return {"ok": True}

            if p_act == "finish":
                res = finish_telegram_pomodoro_timer(db, timer, early=True)
                answer_telegram_callback(token, cq_id, f"Đã lưu +{res['minutes']} phút học lên Web!")
                gid_code = timer.goal_id or 0
                done_txt = (
                    f"🎉 <b>ĐÃ HOÀN THÀNH & LƯU GIỜ HỌC LÊN WEB!</b>\n\n"
                    f"• 📚 <b>Chủ đề:</b> {html.escape(timer.topic)}\n"
                    f"• ⏱️ <b>Thời gian thực học:</b> +{res['minutes']} phút (<code>+{res['hours']}h</code>)\n"
                    f"• 💎 <b>Cộng thưởng:</b> <code>+{res['pearls']} Ngọc Pha Lê</code> & cập nhật 🔥 Streak\n"
                    f"• 📌 <b>Phân loại:</b> {html.escape(res['mode_tag'])}\n\n"
                    f"<i>Nghỉ ngơi vài phút cho tỉnh táo nha {friendly}!</i>"
                )
                again_kb = {
                    "inline_keyboard": [
                        [
                            {"text": "🔁 Bấm tiếp 25 phút", "callback_data": f"pomostart_25_{gid_code}"},
                            {"text": "⚡ Bấm tiếp 45 phút", "callback_data": f"pomostart_45_{gid_code}"},
                        ]
                    ]
                }
                edit_telegram_msg(token, chat_id, message_id, done_txt, reply_markup=again_kb)
                return {"ok": True}

            if p_act == "add15":
                extend_telegram_pomodoro_timer(db, timer, extra_minutes=15)
                rem_mins = max(1, int(round((timer.ends_at - vn_now()).total_seconds() / 60)))
                answer_telegram_callback(token, cq_id, "Đã cộng thêm +15 phút tập trung!")
                ext_txt = (
                    f"⏱️ <b>ĐANG BẤM GIỜ POMODORO (+15 PHÚT)</b>\n\n"
                    f"• 📚 <b>Chủ đề:</b> {html.escape(timer.topic)}\n"
                    f"• 🕒 <b>Tổng thời lượng:</b> {timer.duration_minutes} phút (còn ~{rem_mins} phút)\n"
                    f"• 🔔 <b>Báo hết giờ lúc:</b> <code>{timer.ends_at.strftime('%H:%M')}</code>\n\n"
                    f"<i>Đang vào guồng quá đỉnh luôn {friendly} ơi, chiến tiếp nào! 🔥</i>"
                )
                edit_telegram_msg(
                    token,
                    chat_id,
                    message_id,
                    ext_txt,
                    reply_markup=build_pomodoro_control_keyboard(timer.id),
                )
                return {"ok": True}

            if p_act == "cancel":
                cancel_telegram_pomodoro_timer(db, timer)
                answer_telegram_callback(token, cq_id, "Đã hủy phiên bấm giờ.")
                edit_telegram_msg(
                    token,
                    chat_id,
                    message_id,
                    f"⏹️ Đã hủy phiên bấm giờ <b>{html.escape(timer.topic)}</b> (không ghi giờ lên Web).",
                    reply_markup={"inline_keyboard": []},
                )
                return {"ok": True}

        # Nút khởi động nhanh 1 chạm Pomodoro từ /pomo: pomostart_<minutes>_<goal_id_or_0>
        pstart_cb = re.match(r"^pomostart_(\d+)_(\d+)$", data)
        if pstart_cb:
            from app.services.telegram_ai_service import (
                build_pomodoro_control_keyboard,
                resolve_friendly_first_name,
                start_telegram_pomodoro_timer,
            )

            mins = int(pstart_cb.group(1))
            gid = int(pstart_cb.group(2))
            user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
            friendly = resolve_friendly_first_name(user_obj)
            goal_row = db.query(StudyGoal).filter(StudyGoal.id == gid, StudyGoal.user_id == user_id).first() if gid > 0 else None
            topic_name = goal_row.title if goal_row else "Học tự do / Môn ngoài mục tiêu lớn"
            timer, matched_g = start_telegram_pomodoro_timer(
                db=db,
                user=user_obj,
                chat_id=chat_id,
                topic=topic_name,
                duration_minutes=mins,
                explicit_goal_id=gid,
            )
            answer_telegram_callback(token, cq_id, f"Bắt đầu bấm giờ {mins} phút!")
            mode_line = f"🎯 Mục tiêu lớn: {html.escape(matched_g.title)}" if matched_g else "⚡ Học tự do (Không cộng nhầm vào Mục tiêu lớn)"
            msg_txt = (
                f"⏱️ <b>ĐỒNG HỒ POMODORO ĐANG CHẠY ({mins} PHÚT)!</b>\n\n"
                f"• 📚 <b>Chủ đề:</b> {html.escape(timer.topic)}\n"
                f"• 📌 <b>Chế độ:</b> {mode_line}\n"
                f"• 🔔 <b>Tự động báo nghỉ lúc:</b> <code>{timer.ends_at.strftime('%H:%M')}</code>\n\n"
                f"<i>Tập trung hết mình nha {friendly}! Hết giờ tui nhắn báo và cộng Ngọc Pha Lê lên Web liền! 💪</i>"
            )
            edit_telegram_msg(
                token,
                chat_id,
                message_id,
                msg_txt,
                reply_markup=build_pomodoro_control_keyboard(timer.id),
            )
            return {"ok": True}

        # Nút xóa ghi nhớ cá nhân của AI (/nho): delmem_<idx> hoặc clearmem
        delmem_cb = re.match(r"^delmem_(\d+)$", data)
        if delmem_cb:
            from app.services.telegram_ai_service import delete_user_personal_memory_at

            idx = int(delmem_cb.group(1))
            removed = delete_user_personal_memory_at(db, user_id, idx)
            answer_telegram_callback(
                token,
                cq_id,
                f"Đã xóa ghi nhớ: {removed[:28]}..." if removed else "Mục này đã được xóa!",
            )
            _dispatch_quick_view_command(db, token, chat_id, user_id, "nho", edit_message_id=message_id)
            return {"ok": True}

        if data == "clearmem":
            from app.services.telegram_ai_service import clear_user_personal_memories

            cnt = clear_user_personal_memories(db, user_id)
            answer_telegram_callback(token, cq_id, f"Đã xóa sạch {cnt} ghi nhớ cá nhân!")
            edit_telegram_msg(
                token,
                chat_id,
                message_id,
                "🧹 <b>Đã xóa toàn bộ ghi nhớ thói quen cá nhân cũ của AI!</b>\n<i>Từ giờ bạn tâm sự điều gì mới, AI sẽ học lại từ đầu nhé.</i>",
                reply_markup={"inline_keyboard": []},
            )
            return {"ok": True}

        # Nút xóa API Key phụ xoay vòng (/apikey): delkey_<idx>
        delkey_cb = re.match(r"^delkey_(\d+)$", data)
        if delkey_cb:
            from app.ai.gemini_pool import mask_api_key, parse_raw_keys_string

            k_idx = int(delkey_cb.group(1))
            if setting:
                saved_keys = parse_raw_keys_string(getattr(setting, "extra_gemini_keys", None))
                if 0 <= k_idx < len(saved_keys):
                    removed_k = saved_keys.pop(k_idx)
                    setting.extra_gemini_keys = "\n".join(saved_keys) if saved_keys else None
                    db.commit()
                    answer_telegram_callback(token, cq_id, f"Đã gỡ key {mask_api_key(removed_k)}!")
                else:
                    answer_telegram_callback(token, cq_id, "Key này đã được gỡ!")
            _dispatch_quick_view_command(db, token, chat_id, user_id, "apikey", edit_message_id=message_id)
            return {"ok": True}

        # Nút hướng dẫn khai báo lại Số tiền hiện có khi Ví bị lệch âm: ask_sync_wallet
        if data == "ask_sync_wallet":
            from app.services.telegram_ai_service import resolve_friendly_first_name

            user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
            friendly = resolve_friendly_first_name(user_obj)
            answer_telegram_callback(token, cq_id)
            send_telegram_interactive_msg(
                token,
                chat_id,
                f"💵 <b>{friendly} đếm xem hiện tại trong Tài khoản + Tiền mặt đang còn bao nhiêu</b>, rồi nhắn thẳng cho tui 1 câu kiểu:\n"
                f"• <i>\"Hiện số tiền đang có là 150k\"</i>\n"
                f"• Hoặc nếu vừa nhớ ra khoản thu quên nhập: <i>\"Nãy chạy ship được thêm 200k ghi vào giúp tui\"</i>\n\n"
                f"Tui sẽ khớp lại Ví trên Web ngay tức thì!",
                reply_markup=MAIN_REPLY_KEYBOARD,
            )
            return {"ok": True}

        # Nút 1 chạm Cất giữ / Thanh toán Phí cố định hằng tháng: resbill_<id> | paybill_<id>
        fb_cb = re.match(r"^(resbill|paybill)_(\d+)$", data)
        if fb_cb:
            from app.routers.focus.finance_jars import (
                pay_monthly_fixed_bill,
                reserve_money_for_fixed_bill,
            )

            fb_act = fb_cb.group(1)
            bid = int(fb_cb.group(2))
            user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
            try:
                if fb_act == "resbill":
                    updated_fb = reserve_money_for_fixed_bill(bill_id=bid, payload=None, db=db, user=user_obj)
                    answer_telegram_callback(
                        token,
                        cq_id,
                        f"🔒 Đã cất giữ đủ {int(updated_fb.reserved_amount):,}đ cho {updated_fb.title}!",
                    )
                else:
                    pay_res = pay_monthly_fixed_bill(bill_id=bid, allow_shortfall_sync=True, db=db, user=user_obj)
                    answer_telegram_callback(token, cq_id, pay_res["message"][:180])
                _dispatch_quick_view_command(db, token, chat_id, user_id, "phicodinh", edit_message_id=message_id)
            except HTTPException as he:
                answer_telegram_callback(token, cq_id, str(he.detail)[:180])
            return {"ok": True}

        # Nút tương tác bản tin Chốt Ngày 22:00: ev_rollover_<YYYY-MM-DD> | ev_doneall_<YYYY-MM-DD>
        ev_cb = re.match(r"^ev_(rollover|doneall)_(\d{4}-\d{2}-\d{2})$", data)
        if ev_cb:
            from app.cache import invalidate_user_cache
            from app.routers.focus.common import _normalize_task_title
            from app.routers.focus.matrix import _sync_task_completion_clones
            from app.services.telegram_ai_service import resolve_friendly_first_name

            ev_act = ev_cb.group(1)
            target_d = datetime.date.fromisoformat(ev_cb.group(2))
            next_d = target_d + datetime.timedelta(days=1)
            user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
            friendly = resolve_friendly_first_name(user_obj)

            pending = (
                db.query(DailyMatrixTask)
                .filter(
                    DailyMatrixTask.user_id == user_id if user_id else DailyMatrixTask.user_id.is_(None),
                    DailyMatrixTask.date == target_d,
                    DailyMatrixTask.is_completed == False,
                )
                .all()
            )
            if not pending:
                answer_telegram_callback(token, cq_id, "Hôm nay không còn việc nào chưa xong đâu nha!")
                return {"ok": True}

            if ev_act == "rollover":
                existing_next = (
                    db.query(DailyMatrixTask)
                    .filter(
                        DailyMatrixTask.user_id == user_id if user_id else DailyMatrixTask.user_id.is_(None),
                        DailyMatrixTask.date == next_d,
                    )
                    .all()
                )
                next_norms = {_normalize_task_title(x.title) for x in existing_next}
                moved_titles = []
                for pt in pending:
                    moved_titles.append(pt.title)
                    if _normalize_task_title(pt.title) in next_norms:
                        db.delete(pt)
                    else:
                        pt.date = next_d
                        pt.updated_at = datetime.datetime.utcnow()
                db.commit()
                invalidate_user_cache(user_obj)
                answer_telegram_callback(token, cq_id, f"Đã dời {len(moved_titles)} việc sang ngày mai!")
                items_str = "\n".join(f"  • {html.escape(tt)}" for tt in moved_titles[:8])
                edit_telegram_msg(
                    token,
                    chat_id,
                    message_id,
                    f"➡️ <b>Đã dời gọn {len(moved_titles)} việc chưa xong sang ngày mai ({next_d.strftime('%d/%m/%Y')}) trên Web!</b>\n\n"
                    f"{items_str}\n\n"
                    f"<i>Giờ nghỉ ngơi ngủ thật ngon nha {friendly}, mai dậy mình chiến tiếp! 🌙</i>",
                    reply_markup={"inline_keyboard": []},
                )
                return {"ok": True}

            if ev_act == "doneall":
                done_titles = []
                for pt in pending:
                    pt.is_completed = True
                    pt.completed_at = datetime.datetime.utcnow()
                    pt.updated_at = datetime.datetime.utcnow()
                    _sync_task_completion_clones(db, pt, user_obj)
                    done_titles.append(pt.title)
                db.commit()
                invalidate_user_cache(user_obj)
                answer_telegram_callback(token, cq_id, f"Đã đánh dấu xong cả {len(done_titles)} việc!")
                edit_telegram_msg(
                    token,
                    chat_id,
                    message_id,
                    f"🎉 <b>Quá đỉnh {friendly} ơi! Đã đánh dấu hoàn thành trọn vẹn cả {len(done_titles)} việc hôm nay trên Web!</b>\n\n"
                    f"<i>Chúc {friendly} một buổi tối thư giãn và ngủ thật ngon nhé! 🌙✨</i>",
                    reply_markup={"inline_keyboard": []},
                )
                return {"ok": True}

        # Nút bấm nhanh từ Menu Inline: cmd_lich, cmd_tuan, cmd_viec, cmd_hu, cmd_cachay, cmd_thuchi
        if data.startswith("cmd_"):
            cmd_key = data[4:]
            answer_telegram_callback(token, cq_id)
            _dispatch_quick_view_command(db, token, chat_id, user_id, cmd_key)
            return {"ok": True}

        # Nút tick nhanh hoàn thành công việc hôm nay: quickdone_<task_id>
        qd_match = re.match(r"^quickdone_(\d+)$", data)
        if qd_match:
            from app.routers.focus.matrix import _sync_task_completion_clones
            from app.cache import invalidate_user_cache

            tid = int(qd_match.group(1))
            user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
            t = db.query(DailyMatrixTask).filter(
                DailyMatrixTask.id == tid,
                DailyMatrixTask.user_id == user_id if user_id else DailyMatrixTask.user_id.is_(None),
            ).first()
            if not t:
                answer_telegram_callback(token, cq_id, "Không tìm thấy công việc này!")
                return {"ok": True}
            if not t.is_completed:
                t.is_completed = True
                t.completed_at = datetime.datetime.utcnow()
                t.updated_at = datetime.datetime.utcnow()
                _sync_task_completion_clones(db, t, user_obj)
                db.commit()
                invalidate_user_cache(user_obj)
            answer_telegram_callback(token, cq_id, f"Đã xong: {t.title[:28]}!")
            _dispatch_quick_view_command(db, token, chat_id, user_id, "viec", edit_message_id=message_id)
            return {"ok": True}

        # Nút Xác nhận / Bỏ qua / Hoàn tác hành động của Trợ lý AI: ai_confirm_<id>, ai_skip_<id>, ai_undo_<id>
        ai_cb_match = re.match(r"^ai_(confirm|skip|undo)_(\d+)$", data)
        if ai_cb_match:
            from app.services.telegram_ai_service import (
                execute_single_ai_action,
                format_ai_text_for_telegram_html,
                resolve_friendly_first_name,
                undo_executed_ai_actions,
            )

            ai_act = ai_cb_match.group(1)
            ai_msg_id = int(ai_cb_match.group(2))
            chat_row = (
                db.query(TelegramChatMessage)
                .filter(TelegramChatMessage.id == ai_msg_id, TelegramChatMessage.chat_id == chat_id)
                .first()
            )
            if not chat_row or not chat_row.action_meta:
                answer_telegram_callback(token, cq_id, "Thao tác này không còn hiệu lực!")
                return {"ok": True}

            user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
            friendly_name = resolve_friendly_first_name(user_obj)
            try:
                meta = json.loads(chat_row.action_meta)
            except Exception:
                meta = {}

            base_html = format_ai_text_for_telegram_html(chat_row.content)

            if ai_act == "confirm":
                if meta.get("mode") != "SUGGESTED":
                    answer_telegram_callback(token, cq_id, "Khoản này đã được xử lý rồi nha!")
                    return {"ok": True}
                executed = []
                for prop in meta.get("proposals") or []:
                    res_exec = execute_single_ai_action(db, user_obj, prop, chat_id=chat_id)
                    if res_exec:
                        executed.append(res_exec)
                chat_row.action_meta = json.dumps({"mode": "EXECUTED", "items": executed}, ensure_ascii=False)
                db.commit()
                summary_txt = "\n".join(f"✅ <code>{it['summary']}</code>" for it in executed) or "✅ Đã thực hiện xong!"
                shortfall_sum = round(sum(float(it.get("wallet_shortfall") or 0) for it in executed), 0)
                extra_warn_html = ""
                kb_rows_confirm = [
                    [{"text": "↩️ Hoàn tác thao tác vừa rồi", "callback_data": f"ai_undo_{chat_row.id}"}]
                ]
                if shortfall_sum > 0:
                    extra_warn_html = (
                        f"\n\n🤔 <b>Khoản này đang bị âm <code>-{int(shortfall_sum):,}đ</code> so với số dư Ví trên sổ đó {friendly_name}!</b>\n"
                        f"<i>{friendly_name} thử kiểm tra xem có quên nhập khoản tiền nào vừa nhận được hay nhập nhầm số không nhé? (Tạm thời tui neo Ví dừng ở 0đ cho khỏi âm ảo).</i>"
                    )
                    kb_rows_confirm.append(
                        [{"text": "💵 Báo lại tiền thực tế đang còn", "callback_data": "ask_sync_wallet"}]
                    )
                answer_telegram_callback(token, cq_id, f"Tui đã ghi sổ cho {friendly_name} rồi nha!")
                undo_markup = {"inline_keyboard": kb_rows_confirm}
                edit_telegram_msg(token, chat_id, message_id, f"{base_html}\n\n{summary_txt}{extra_warn_html}", reply_markup=undo_markup)
                return {"ok": True}

            if ai_act == "skip":
                chat_row.action_meta = json.dumps({"mode": "SKIPPED"}, ensure_ascii=False)
                db.commit()
                answer_telegram_callback(token, cq_id, f"Okela {friendly_name}, tui không ghi khoản này nhé!")
                edit_telegram_msg(
                    token,
                    chat_id,
                    message_id,
                    f"{base_html}\n\n<i>(Đã bỏ qua không ghi sổ theo ý {friendly_name})</i>",
                    reply_markup={"inline_keyboard": []},
                )
                return {"ok": True}

            if ai_act == "undo":
                if meta.get("mode") != "EXECUTED":
                    answer_telegram_callback(token, cq_id, "Thao tác này đã được hoàn tác trước đó!")
                    return {"ok": True}
                undone_list = undo_executed_ai_actions(db, user_obj, meta.get("items") or [])
                chat_row.action_meta = json.dumps({"mode": "UNDONE"}, ensure_ascii=False)
                db.commit()
                undone_note = "; ".join(undone_list) if undone_list else "Đã hoàn tác thành công"
                answer_telegram_callback(token, cq_id, "Đã hoàn tác!")
                edit_telegram_msg(
                    token,
                    chat_id,
                    message_id,
                    f"{base_html}\n\n↩️ <i>{undone_note}</i>",
                    reply_markup={"inline_keyboard": []},
                )
                return {"ok": True}

        # Nút đào sâu hội thoại theo ngữ cảnh: ai_ask_<msg_id>_<idx> hoặc ai_deep_review
        if data == "ai_deep_review":
            from app.services.telegram_ai_service import handle_natural_telegram_conversation

            answer_telegram_callback(token, cq_id, "🧠 Đang soi dữ liệu 360° cho bạn...")
            send_telegram_chat_action(token, chat_id, "typing")
            user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
            deep_prompt = (
                "Hãy phân tích sâu 360 độ giúp tui (chế độ Deep Coaching Mode) dựa trên 100% số liệu thật trong hồ sơ: "
                "1) Tài chính 30 ngày & Đường băng Hũ Tết (đang tiêu nhiều nhất vào đâu, còn thiếu bao nhiêu, cần chạy mấy ca/tuần); "
                "2) Nhịp học 14 ngày & việc Ô 1 tồn đọng; "
                "3) Đề xuất 2-3 nước đi cụ thể bám đúng buổi trống lịch 48 giờ tới + 1 câu hỏi ngược."
            )
            ai_res = handle_natural_telegram_conversation(db=db, user=user_obj, chat_id=chat_id, user_text=deep_prompt)
            chunks = (ai_res or {}).get("html_chunks") or []
            markup = (ai_res or {}).get("reply_markup")
            for idx_c, chunk in enumerate(chunks):
                kb_c = markup if idx_c == len(chunks) - 1 else None
                send_telegram_interactive_msg(token, chat_id, chunk, reply_markup=kb_c)
            return {"ok": True}

        ask_match = re.match(r"^ai_ask_(\d+)_(\d+)$", data)
        if ask_match:
            from app.services.telegram_ai_service import handle_natural_telegram_conversation

            src_msg_id = int(ask_match.group(1))
            fp_idx = int(ask_match.group(2))
            src_row = db.query(TelegramChatMessage).filter(TelegramChatMessage.id == src_msg_id).first()
            if not src_row or not src_row.action_meta:
                answer_telegram_callback(token, cq_id, "Gợi ý này đã cũ rồi, bạn cứ nhắn trực tiếp nhé!")
                return {"ok": True}
            try:
                src_meta = json.loads(src_row.action_meta)
            except Exception:
                src_meta = {}
            fups = src_meta.get("follow_ups") or []
            if fp_idx < 0 or fp_idx >= len(fups):
                answer_telegram_callback(token, cq_id, "Không tìm thấy nội dung gợi ý!")
                return {"ok": True}
            chosen_prompt = str(fups[fp_idx]).strip()
            answer_telegram_callback(token, cq_id, f"💬 {chosen_prompt[:45]}")
            send_telegram_chat_action(token, chat_id, "typing")
            user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
            ai_res = handle_natural_telegram_conversation(
                db=db,
                user=user_obj,
                chat_id=chat_id,
                user_text=f"{chosen_prompt} (hãy phân tích sâu dựa trên số liệu thật của tui nhé)",
            )
            chunks = (ai_res or {}).get("html_chunks") or []
            markup = (ai_res or {}).get("reply_markup")
            for idx_c, chunk in enumerate(chunks):
                kb_c = markup if idx_c == len(chunks) - 1 else None
                send_telegram_interactive_msg(token, chat_id, chunk, reply_markup=kb_c)
            return {"ok": True}

        # Nút Điểm danh đi học: attend_yes_<schedule_id>_<YYYY-MM-DD>, attend_off_..., attend_undo_...
        attend_match = re.match(r"^attend_(yes|off|undo)_(\d+)_(\d{4}-\d{2}-\d{2})$", data)
        if attend_match:
            act = attend_match.group(1)
            sched_id = int(attend_match.group(2))
            cls_date = datetime.date.fromisoformat(attend_match.group(3))

            sched = db.query(SchoolClassSchedule).filter(SchoolClassSchedule.id == sched_id).first()
            if not sched:
                answer_telegram_callback(token, cq_id, "Không tìm thấy môn học!")
                return {"ok": True}

            att_q = db.query(SchoolClassAttendance).filter(
                SchoolClassAttendance.schedule_id == sched_id,
                SchoolClassAttendance.class_date == cls_date,
            )
            if user_id:
                att_q = att_q.filter(SchoolClassAttendance.user_id == user_id)
            else:
                att_q = att_q.filter(SchoolClassAttendance.user_id.is_(None))
            att = att_q.first()

            new_status = "attended" if act == "yes" else ("cancelled" if act == "off" else "pending")
            now_dt = vn_now()
            if not att:
                att = SchoolClassAttendance(
                    user_id=user_id,
                    schedule_id=sched_id,
                    class_date=cls_date,
                    status=new_status,
                    checked_in_at=now_dt if new_status == "attended" else None,
                )
                db.add(att)
            else:
                att.status = new_status
                att.checked_in_at = now_dt if new_status == "attended" else None
            db.commit()

            if new_status == "attended":
                answer_telegram_callback(token, cq_id, f"Đã điểm danh {sched.course_name}!")
                status_banner = f"✅ <b>ĐÃ ĐI HỌC</b> (Check-in lúc {now_dt.strftime('%H:%M')})"
            elif new_status == "cancelled":
                answer_telegram_callback(token, cq_id, "Đã đánh dấu hôm nay nghỉ/hủy lớp.")
                status_banner = "🚫 <b>HÔM NAY NGHỈ / HỦY LỚP</b>"
            else:
                answer_telegram_callback(token, cq_id, "Đã đặt lại trạng thái chưa điểm danh.")
                status_banner = "⏳ <b>CHƯA ĐIỂM DANH</b>"

            reply_text = (
                f"{status_banner}\n\n"
                f"📚 <b>Môn:</b> {sched.course_name}\n"
                f"📅 <b>Ngày:</b> {cls_date.strftime('%d/%m/%Y')} ({sched.start_time} - {sched.end_time})\n"
                f"📍 <b>Phòng:</b> <code>{sched.room or 'Chưa rõ'}</code>"
            )
            undo_kb = {
                "inline_keyboard": [[
                    {"text": "✅ Đã đi học", "callback_data": f"attend_yes_{sched_id}_{cls_date.isoformat()}"},
                    {"text": "↩️ Hoàn tác", "callback_data": f"attend_undo_{sched_id}_{cls_date.isoformat()}"},
                ]]
            }
            edit_telegram_msg(token, chat_id, message_id, reply_text, reply_markup=undo_kb)
            return {"ok": True}

        # Nút Hủy
        if data == "cancel_tx":
            answer_telegram_callback(token, cq_id, "Đã hủy bỏ.")
            edit_telegram_msg(token, chat_id, message_id, "❌ Giao dịch này đã được bỏ qua và không ghi vào sổ.")
            return {"ok": True}

        # Xử lý chọn danh mục chi tiêu: cat_an_uong_50000
        cat_match = re.match(r"^cat_([a-z_]+)_(\d+)$", data)
        if cat_match:
            cat_code = cat_match.group(1)
            amt = float(cat_match.group(2))

            cat_labels = {
                "an_uong": "Ăn uống 🍜",
                "xang_xe": "Đổ xăng ⛽",
                "mua_sam": "Mua sắm 🛒",
                "hoc_tap": "Học tập 📚",
                "khac": "Chi tiêu khác 💡",
            }
            cat_label = cat_labels.get(cat_code, "Chi tiêu")

            # Lấy hũ Sinh Hoạt
            living_jar = db.query(FinancialJar).filter(
                FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None),
                FinancialJar.jar_type == "LIVING",
            ).first()

            if not living_jar:
                living_jar = db.query(FinancialJar).filter(
                    FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None),
                ).first()

            if living_jar:
                prev_b = round(float(living_jar.current_balance or 0), 0)
                after_b = round(prev_b - amt, 0)
                now_t = vn_now()
                if after_b < 0:
                    db.add(JarTransaction(
                        jar_id=living_jar.id, user_id=user_id, amount=abs(after_b),
                        transaction_type="BALANCE_SYNC", category="dong_bo_so_du",
                        description=f"Bù khớp tiền có sẵn ngoài sổ trước khi chi {cat_label}",
                        transaction_time=now_t,
                    ))
                    living_jar.current_balance = 0.0
                else:
                    living_jar.current_balance = after_b
                living_jar.updated_at = now_t
                tx = JarTransaction(
                    jar_id=living_jar.id,
                    user_id=user_id,
                    amount=-amt,
                    transaction_type="EXPENSE",
                    category=cat_code,
                    description=f"Chi {cat_label} (Telegram)",
                    transaction_time=now_t,
                )
                db.add(tx)
                db.commit()
                db.refresh(living_jar)

                rem_balance = f"{int(living_jar.current_balance):,.0f}đ"
                answer_telegram_callback(token, cq_id, f"Đã ghi nhận -{amt:,.0f}đ!")
                reply_text = (
                    f"✅ <b>Đã ghi nhận chi tiêu thành công!</b>\n\n"
                    f"• <b>Mục đích:</b> {cat_label}\n"
                    f"• <b>Số tiền:</b> -{amt:,.0f}đ\n"
                    f"• <b>Trừ từ:</b> {living_jar.name}\n"
                    f"• <b>Số dư hũ còn lại:</b> <code>{rem_balance}</code>\n\n"
                    f"💡 <i>Mẹo: Cân đối chi tiêu mỗi ngày để giữ trọn vẹn tiền tích lũy cho Hũ Tết nhé!</i>"
                )
                edit_telegram_msg(token, chat_id, message_id, reply_text)
            return {"ok": True}

        # Xử lý chốt trực tiếp vào Ca chạy mục tiêu hôm nay: gigplan_<shift_id>_<amount>
        gigplan_match = re.match(r"^gigplan_(\d+)_(\d+)$", data)
        if gigplan_match:
            from app.routers.focus.finance_jars import complete_gig_shift_record

            shift_id = int(gigplan_match.group(1))
            amt = float(gigplan_match.group(2))
            sp = db.query(GigShiftPlan).filter(
                GigShiftPlan.id == shift_id,
                GigShiftPlan.user_id == user_id if user_id else GigShiftPlan.user_id.is_(None),
            ).first()
            if not sp:
                answer_telegram_callback(token, cq_id, "Không tìm thấy ca chạy!")
                return {"ok": True}
            try:
                res = complete_gig_shift_record(db=db, sp=sp, earned_amount=amt)
                answer_telegram_callback(token, cq_id, "Đã chốt ca thành công!")
                edit_telegram_msg(token, chat_id, message_id, f"🎉 <b>{res['message']}</b>")
            except HTTPException as he:
                answer_telegram_callback(token, cq_id, str(he.detail))
            return {"ok": True}

        # Xử lý nạp tiền ca chạy: gig_split_260000, gig_tet100_260000, gig_living100_260000
        gig_match = re.match(r"^gig_(split|tet100|living100)_(\d+)$", data)
        if gig_match:
            action = gig_match.group(1)
            amt = float(gig_match.group(2))

            tet_jar = db.query(FinancialJar).filter(
                FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None),
                FinancialJar.jar_type == "TET",
            ).first()
            living_jar = db.query(FinancialJar).filter(
                FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None),
                FinancialJar.jar_type == "LIVING",
            ).first()

            now = vn_now()
            detail_lines = []

            if action == "split":
                tet_part = round(amt * 0.6)
                living_part = amt - tet_part
                if tet_jar:
                    tet_jar.current_balance = round(float(tet_jar.current_balance or 0) + tet_part, 0)
                    tet_jar.updated_at = now
                    db.add(JarTransaction(
                        jar_id=tet_jar.id, user_id=user_id, amount=tet_part,
                        transaction_type="INCOME_GIG", category="chay_xe_tet",
                        description="Nạp Hũ Tết 60% từ ca chạy", transaction_time=now,
                    ))
                    detail_lines.append(f"• 🧧 <b>Hũ Tiêu Tết:</b> +{tet_part:,.0f}đ (Số dư: {int(tet_jar.current_balance):,.0f}đ)")
                if living_jar:
                    living_jar.current_balance = round(float(living_jar.current_balance or 0) + living_part, 0)
                    living_jar.updated_at = now
                    db.add(JarTransaction(
                        jar_id=living_jar.id, user_id=user_id, amount=living_part,
                        transaction_type="INCOME_GIG", category="chay_xe_living",
                        description="Nạp Hũ Sinh Hoạt 40% từ ca chạy", transaction_time=now,
                    ))
                    detail_lines.append(f"• 🍲 <b>Hũ Sinh Hoạt:</b> +{living_part:,.0f}đ (Số dư: {int(living_jar.current_balance):,.0f}đ)")
            elif action == "tet100":
                if tet_jar:
                    tet_jar.current_balance = round(float(tet_jar.current_balance or 0) + amt, 0)
                    tet_jar.updated_at = now
                    db.add(JarTransaction(
                        jar_id=tet_jar.id, user_id=user_id, amount=amt,
                        transaction_type="INCOME_GIG", category="chay_xe_tet",
                        description="Nạp 100% vào Hũ Tết từ ca chạy", transaction_time=now,
                    ))
                    detail_lines.append(f"• 🧧 <b>Hũ Tiêu Tết:</b> +{amt:,.0f}đ (Số dư: {int(tet_jar.current_balance):,.0f}đ)")
            elif action == "living100":
                if living_jar:
                    living_jar.current_balance = round(float(living_jar.current_balance or 0) + amt, 0)
                    living_jar.updated_at = now
                    db.add(JarTransaction(
                        jar_id=living_jar.id, user_id=user_id, amount=amt,
                        transaction_type="INCOME_GIG", category="chay_xe_living",
                        description="Nạp 100% vào Hũ Sinh Hoạt từ ca chạy", transaction_time=now,
                    ))
                    detail_lines.append(f"• 🍲 <b>Hũ Sinh Hoạt:</b> +{amt:,.0f}đ (Số dư: {int(living_jar.current_balance):,.0f}đ)")

            db.commit()
            answer_telegram_callback(token, cq_id, "Nạp hũ thành công!")

            plan = db.query(TetEarningPlan).filter(
                TetEarningPlan.user_id == user_id if user_id else TetEarningPlan.user_id.is_(None)
            ).first()
            home_t = getattr(plan, "home_arrival_time", "15:00") if plan else "15:00"
            skill_t = getattr(plan, "primary_skill_focus", None) if plan else None
            skill_text = f"rèn luyện {skill_t}" if skill_t else "học tập và phát triển bản thân"

            success_text = (
                f"🎉 <b>Đã nạp thành công {amt:,.0f}đ vào các Hũ!</b>\n\n"
                + "\n".join(detail_lines) +
                f"\n\n⏰ <b>Kỷ luật:</b> Đúng {home_t} về đến nhà nghỉ ngơi.\n"
                f"Buổi chiều & tối hãy dành trọn vẹn để {skill_text} nhé bạn!"
            )
            edit_telegram_msg(token, chat_id, message_id, success_text)
            return {"ok": True}

        return {"ok": True}

    # 2. XỬ LÝ KHI NGƯỜI DÙNG NHẮN TIN VĂN BẢN, VOICE 🎙️, ẢNH 📸 HOẶC BẤM NÚT BÀN PHÍM DƯỚI
    if "message" in body:
        msg = body["message"]
        chat_id = str(msg.get("chat", {}).get("id", ""))
        from_user_id = str((msg.get("from") or {}).get("id", "")) or None
        raw_tid = msg.get("message_thread_id")
        thread_id = int(raw_tid) if raw_tid is not None else None
        _current_telegram_thread_id.set(thread_id)
        text = (msg.get("text") or "").strip()
        caption = (msg.get("caption") or "").strip()
        voice_obj = msg.get("voice") or msg.get("audio")
        photos = msg.get("photo") or []

        setting = _resolve_setting_for_chat_id(db, chat_id, from_user_id=from_user_id)
        token = setting.telegram_bot_token if setting else None
        user_id = setting.user_id if setting else None
        room_role = _detect_room_role_for_chat(setting, chat_id, thread_id) if setting else None

        if not token:
            return {"ok": True}

        # Nếu là tin nhắn Voice 🎙️ hoặc Ảnh chụp chuyển khoản/hóa đơn/lịch 📸 -> chuyển thẳng cho Gemini 2.5 Flash đa phương thức!
        if not text and (voice_obj or photos):
            media_kind = "voice" if voice_obj else "photo"
            if voice_obj:
                media_fid = voice_obj.get("file_id")
                default_mime = voice_obj.get("mime_type") or "audio/ogg"
            else:
                best_photo = photos[-1] if isinstance(photos, list) and photos else {}
                media_fid = best_photo.get("file_id")
                default_mime = "image/jpeg"

            if media_fid:
                send_telegram_chat_action(token, chat_id, action="typing")
                if background_tasks is not None:
                    background_tasks.add_task(
                        _run_ai_conversation_worker,
                        user_id,
                        token,
                        chat_id,
                        caption,
                        update_id,
                        media_fid,
                        default_mime,
                        media_kind,
                        thread_id,
                        room_role,
                    )
                else:
                    _run_ai_conversation_worker(
                        user_id,
                        token,
                        chat_id,
                        caption,
                        update_id,
                        media_file_id=media_fid,
                        media_default_mime=default_mime,
                        media_kind=media_kind,
                        message_thread_id=thread_id,
                        room_role=room_role,
                    )
            return {"ok": True}

        if not text:
            return {"ok": True}

        text_lower = text.lower()
        # Chuẩn hóa lệnh nếu có hậu tố @bot_username (VD: /lich@my_bot -> /lich)
        if text_lower.startswith("/"):
            first_tok = text_lower.split()[0]
            if "@" in first_tok:
                clean_first = first_tok.split("@", 1)[0]
                text_lower = clean_first + text_lower[len(first_tok):]

        user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
        from app.services.telegram_ai_service import resolve_friendly_first_name
        friendly_name = resolve_friendly_first_name(user_obj)

        # Lệnh /start, /help hoặc bấm nút "📋 Menu trợ giúp"
        if text_lower in ["/start", "/help", "tro giup", "menu", "📋 menu trợ giúp", "📋 trợ giúp"]:
            help_msg = (
                f"👋 <b>Chào {friendly_name}! Tui là người bạn đồng hành AI cá nhân của {friendly_name} đây!</b>\n\n"
                f"💬 <b>Nhắn chữ, gửi Voice 🎙️ hoặc chụp Ảnh bill chuyển khoản 📸 tự nhiên như chat với bạn thân:</b>\n"
                f"• 🎙️ <i>Giữ mic nói: \"Nay chạy ship được 320k, ăn bún hết 40k nha\"</i>\n"
                f"• 📸 <i>Gửi ảnh màn hình chuyển khoản ngân hàng / MoMo để tui tự đọc số tiền & ghi sổ</i>\n"
                f"• ⏱️ <i>\"Bắt đầu học Thương mại điện tử 45 phút nhé\" (hỗ trợ cả Học tự do ngoài Mục tiêu lớn!)</i>\n\n"
                f"👇 <b>Hoặc chạm 1 phát vào các nút bên dưới:</b>\n"
                f"• <b>⏱️ Bấm giờ Pomo</b> (<code>/pomo</code>) | <b>🌙 Chốt ngày</b> (<code>/chotngay</code>) | <b>🧠 Trí nhớ AI</b> (<code>/nho</code>)\n"
                f"• <b>📅 Lịch hôm nay</b> | <b>💸 Thu chi hôm nay</b> | <b>🏺 Hũ tài chính</b> | <b>🛵 Ca chạy</b>"
            )
            send_telegram_interactive_msg(token, chat_id, help_msg, reply_markup=MAIN_REPLY_KEYBOARD)
            return {"ok": True}

        # Lệnh /clear hoặc bấm nút "🧹 Xóa nhớ chat AI"
        if text_lower in ["/clear", "/reset", "/new", "🧹 xóa nhớ chat ai"]:
            db.query(TelegramChatMessage).filter(TelegramChatMessage.chat_id == chat_id).delete(synchronize_session=False)
            db.commit()
            send_telegram_interactive_msg(
                token,
                chat_id,
                f"🧹 Tui đã dọn sạch bộ nhớ cuộc trò chuyện cũ rồi nha <b>{friendly_name}</b>! Giờ mình bắt đầu chủ đề mới nào 😊",
                reply_markup=MAIN_REPLY_KEYBOARD,
            )
            return {"ok": True}

        # Ánh xạ cả nút bấm bàn phím lẫn lệnh gõ tắt sang dữ liệu thật 100%
        if text_lower in ["/hu", "hũ", "hu", "so du", "sodu", "🏺 hũ tài chính"]:
            _dispatch_quick_view_command(db, token, chat_id, user_id, "hu")
            return {"ok": True}

        if text_lower in ["/lich", "lich", "thoi khoa bieu", "tkb", "📅 lịch hôm nay"]:
            _dispatch_quick_view_command(db, token, chat_id, user_id, "lich")
            return {"ok": True}

        if text_lower in ["/tuan", "lich tuan", "🗓️ lịch cả tuần"]:
            _dispatch_quick_view_command(db, token, chat_id, user_id, "tuan")
            return {"ok": True}

        if text_lower in ["/viec", "viec", "✅ việc cần làm"]:
            _dispatch_quick_view_command(db, token, chat_id, user_id, "viec")
            return {"ok": True}

        if text_lower in ["/cachay", "ca chay", "🛵 ca chạy mục tiêu"]:
            _dispatch_quick_view_command(db, token, chat_id, user_id, "cachay")
            return {"ok": True}

        if text_lower in ["/thuchi", "thu chi", "💸 thu chi hôm nay"]:
            _dispatch_quick_view_command(db, token, chat_id, user_id, "thuchi")
            return {"ok": True}

        if text_lower in ["/phicodinh", "phí cố định", "phi co dinh", "📌 phí cố định"]:
            _dispatch_quick_view_command(db, token, chat_id, user_id, "phicodinh")
            return {"ok": True}

        # Lệnh /gankenh để tách phòng Thông báo Lịch / Chi tiêu / Tâm sự / Pomodoro (Telegram Topics / Nhóm riêng)
        if text_lower == "/gankenh" or text_lower.startswith("/gankenh "):
            from app.routers.notifications import parse_telegram_channel_routes

            parts_gk = text_lower.split()
            arg_gk = parts_gk[1] if len(parts_gk) >= 2 else "xem"
            routes = parse_telegram_channel_routes(setting)

            if arg_gk in ("lich", "taichinh", "tamsu", "ontap", "pomo"):
                routes[arg_gk] = {"chat_id": chat_id, "thread_id": thread_id}
                setting.telegram_channel_routes = json.dumps(routes, ensure_ascii=False)
                db.commit()
                tid_note = f" (Topic #{thread_id})" if thread_id is not None else " (Phòng chính)"
                send_telegram_interactive_msg(
                    token,
                    chat_id,
                    f"✅ <b>Đã gắn phòng này làm kênh {ROUTE_KEY_LABELS[arg_gk]}!</b>\n"
                    f"• Mã phòng: <code>{chat_id}</code>{tid_note}\n"
                    f"• Từ giờ mọi nội dung của luồng này sẽ đi đúng phòng này, không làm loãng các phòng khác nhé {friendly_name}!",
                )
                return {"ok": True}

            if arg_gk in ("xoa", "go", "reset"):
                target_rm = parts_gk[2] if len(parts_gk) >= 3 else "all"
                if target_rm == "all":
                    routes = {}
                elif target_rm in routes:
                    routes.pop(target_rm, None)
                setting.telegram_channel_routes = json.dumps(routes, ensure_ascii=False) if routes else None
                db.commit()
                send_telegram_interactive_msg(
                    token,
                    chat_id,
                    f"🧹 <b>Đã gỡ cấu hình phân luồng ({target_rm})!</b> Các thông báo sẽ quay lại chat riêng 1-1 mặc định.",
                )
                return {"ok": True}

            # Mặc định: xem danh sách kênh đang gắn + hướng dẫn siêu ngắn
            status_lines = ["🗂️ <b>PHÂN LUỒNG PHÒNG TELEGRAM (CHỐNG LOÃNG THÔNG BÁO):</b>\n"]
            for rk, rlabel in ROUTE_KEY_LABELS.items():
                entry = routes.get(rk)
                if isinstance(entry, dict) and entry.get("chat_id"):
                    t_s = f" • Topic #{entry['thread_id']}" if entry.get("thread_id") is not None else ""
                    status_lines.append(f"• {rlabel}: ✅ Đã gắn (<code>{entry['chat_id']}</code>{t_s})")
                else:
                    status_lines.append(f"• {rlabel}: <i>Chat riêng 1-1 mặc định</i>")
            status_lines.append(
                "\n💡 <b>Cách tách phòng trong 10 giây:</b>\n"
                "1) Tạo 1 Nhóm riêng có bạn + Bot (quyền Admin) → bật <b>Topics (Chủ đề)</b>.\n"
                "2) Vào từng Topic gõ đúng 1 lệnh:\n"
                "   • <code>/gankenh lich</code> → Nhận toàn bộ nhắc lịch học, deadline, sáng/tối, Weekly Review\n"
                "   • <code>/gankenh taichinh</code> → Phòng riêng ghi chi tiêu, Hũ Tết, Phí cố định\n"
                "   • <code>/gankenh tamsu</code> → Phòng riêng tâm sự & phân tích sâu (bộ nhớ tách biệt!)\n"
                "   • <code>/gankenh pomo</code> → Phòng bấm giờ Pomodoro (tùy chọn)\n"
                "   • <code>/gankenh xoa all</code> → Gỡ hết để về lại 1 khung chat như cũ"
            )
            send_telegram_interactive_msg(token, chat_id, "\n".join(status_lines))
            return {"ok": True}

        if text_lower in ["/baothuc", "báo thức", "bao thuc", "⏰ báo thức"] or text_lower.startswith("/baothuc "):
            from app.routers.notifications import ensure_ios_shortcut_token

            ios_tok = ensure_ios_shortcut_token(db, setting)
            api_base = (
                os.getenv("BACKEND_PUBLIC_URL")
                or os.getenv("RENDER_EXTERNAL_URL")
                or "https://pomodoro-lifequest.onrender.com"
            ).rstrip("/")
            alarms_url_chat = f"{api_base}/api/notifications/ios-alarms?token={ios_tok}&auto_ack=true&include_school=false"
            alarms_url_daily = f"{api_base}/api/notifications/ios-alarms?token={ios_tok}&auto_ack=true&include_school=true"
            trigger_url = f"{api_base}/api/notifications/ios-shortcut-trigger?name=SyncLifeQuestAlarm"

            bt_parts = text_lower.split()
            bt_arg = bt_parts[1] if len(bt_parts) >= 2 else ""

            if bt_arg in ("test", "thu", "thử"):
                target_dt = vn_now() + datetime.timedelta(minutes=5)
                t_hhmm = target_dt.strftime("%H:%M")
                test_task = DailyMatrixTask(
                    user_id=user_id,
                    title="⏰ Test báo thức iPhone từ Telegram",
                    date=target_dt.date(),
                    scheduled_time=t_hhmm,
                    quadrant=1,
                    is_completed=False,
                    alarm_synced_at=None,
                )
                db.add(test_task)
                db.commit()

                msg_test = (
                    f"🧪 <b>ĐÃ XẾP BÁO THỨC TEST LÚC <code>{t_hhmm}</code> ({target_dt.strftime('%d/%m')})!</b>\n\n"
                    f"• Cách 1 (0 chạm): <b>Vuốt thoát app Telegram</b> trên iPhone → đợi 2 giây → mở app <b>Đồng hồ (Clock)</b> kiểm tra báo thức <code>{t_hhmm}</code> đã tự bật chưa!\n"
                    f"• Cách 2 (1 chạm): Bấm luôn nút bên dưới để chạy Phím tắt <code>SyncLifeQuestAlarm</code> ngay lập tức."
                )
                kb_test = {
                    "inline_keyboard": [
                        [{"text": f"⏰ Đồng bộ báo thức test {t_hhmm} ngay", "url": trigger_url}]
                    ]
                }
                send_telegram_interactive_msg(token, chat_id, msg_test, reply_markup=kb_test)
                return {"ok": True}

            pending_cnt = (
                db.query(DailyMatrixTask)
                .filter(
                    DailyMatrixTask.user_id == user_id,
                    DailyMatrixTask.date >= vn_today(),
                    DailyMatrixTask.is_completed == False,
                    DailyMatrixTask.scheduled_time.isnot(None),
                    DailyMatrixTask.alarm_synced_at.is_(None),
                )
                .count()
                if user_id
                else 0
            )
            msg_bt = (
                f"⏰ <b>TỰ ĐỘNG BẮN BÁO THỨC TỪ TELEGRAM SANG IPHONE (0 CHẠM)</b>\n\n"
                f"• Hiện có <code>{pending_cnt}</code> báo thức mới đang chờ đồng bộ vào Đồng hồ iPhone.\n\n"
                f"1️⃣ <b>LINK 1 — Khi nhắn Bot xong vuốt thoát Telegram</b> <i>(chỉ lấy báo thức bạn vừa dặn Bot, siêu nhanh)</i>:\n"
                f"<code>{alarms_url_chat}</code>\n\n"
                f"2️⃣ <b>LINK 2 — Chạy lúc 06:00 sáng hằng ngày</b> <i>(tự đặt báo thức trước giờ học Phenikaa 60p + ca chạy)</i>:\n"
                f"<code>{alarms_url_daily}</code>\n\n"
                f"📱 <b>Cài 1 lần duy nhất (~45 giây trên iPhone):</b>\n"
                f"• Mở app <b>Phím tắt (Shortcuts)</b> → bấm <b>+</b> → đặt tên đúng là <code>SyncLifeQuestAlarm</code>:\n"
                f"  1) <b>Lấy nội dung của URL</b> → dán <b>Link 1</b> ở trên.\n"
                f"  2) <b>Lấy giá trị từ điển</b> (Khóa: <code>alarms</code>) → thêm <b>Lặp lại với từng mục</b>.\n"
                f"  3) Trong vòng lặp thêm <b>Tạo báo thức (Create Alarm)</b>: Giờ chọn <code>Mục lặp lại → datetime_str</code> (hoặc <code>time</code>), Nhãn chọn <code>Mục lặp lại → label</code>.\n"
                f"• Vào tab <b>Tự động hóa (Automation)</b> → bấm <b>+</b>:\n"
                f"  • Chọn <b>Ứng dụng (App) → Telegram → Đã đóng (Is Closed) → Chạy ngay lập tức (Run Immediately)</b> → chọn chạy <code>SyncLifeQuestAlarm</code>.\n"
                f"  • <i>(Tùy chọn)</i> Tạo thêm Phím tắt thứ 2 dán <b>Link 2</b> và gắn Tự động hóa <b>06:00 hằng ngày (Run Immediately)</b> cho lịch học Phenikaa!\n\n"
                f"🧪 <i>Cài xong gõ <code>/baothuc test</code> để tạo báo thức thử sau 5 phút và vuốt thoát Telegram kiểm tra ngay nhé {friendly_name}!</i>"
            )
            kb_bt = {
                "inline_keyboard": [
                    [{"text": "⏰ Chạy đồng bộ Báo thức iPhone ngay", "url": trigger_url}]
                ]
            }
            send_telegram_interactive_msg(token, chat_id, msg_bt, reply_markup=kb_bt)
            return {"ok": True}

        if text_lower == "/ontap" or text_lower.startswith("/ontap ") or text_lower in ["ôn tập", "on tap", "🧠 ôn tập"]:
            from app.services.srs_service import get_due_cards, get_srs_summary_stats

            subj_arg = text[6:].strip() if text_lower.startswith("/ontap ") else None
            due_cards = get_due_cards(db, user_id, subject=subj_arg, limit=50)
            st = get_srs_summary_stats(db, user_id)
            if due_cards:
                q_html, q_kb = _build_srs_question_payload(due_cards[0], len(due_cards))
                send_telegram_interactive_msg(token, chat_id, q_html, reply_markup=q_kb)
            elif st["total_cards"] == 0:
                send_telegram_interactive_msg(
                    token,
                    chat_id,
                    f"🧠 <b>Kho thẻ ôn tập lặp lại ngắt quãng của {friendly_name} đang trống!</b>\n\n"
                    f"💡 Cứ nhắn tự nhiên kiểu:\n"
                    f"• <i>\"Nay tui vừa học Python: list comprehension, lambda, decorator\"</i>\n"
                    f"• <i>\"Nay học TMĐT về mô hình B2B, B2C, C2C\"</i>\n"
                    f"• <i>\"Nay học Tiếng Anh có từ mới resilient, procrastinate\"</i>\n\n"
                    f"Tui sẽ tự tạo thẻ Active Recall và hẹn lịch ôn theo công thức SM-2 cho {friendly_name} nhớ siêu lâu nha!",
                )
            else:
                done_msg, done_kb = _build_srs_all_done_payload(friendly_name, st)
                send_telegram_interactive_msg(token, chat_id, done_msg, reply_markup=done_kb)
            return {"ok": True}

        if text_lower in ["/dubao", "dự báo", "du bao", "🔮 dự báo"]:
            from app.services.telegram_ai_service import handle_natural_telegram_conversation

            send_telegram_chat_action(token, chat_id, "typing")
            user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
            forecast_prompt = (
                "Hãy chạy DỰ BÁO ĐA CHIỀU & 3 KỊCH BẢN (Deep Coaching Mode) dựa trên 100% số liệu thật từ Engine: "
                "1) Dự báo 3 Kịch bản A / B / C về đích Hũ Tết (số tiền dự kiến, số ca/tuần, điểm rò rỉ chi tiêu theo thứ & áp lực phí cố định 15 ngày tới); "
                "2) Dự báo ETA hoàn thành từng Mục tiêu học tập & ngày dễ quá tải (Burnout Score) nhất trong 5 ngày tới; "
                "3) Phân tích tương quan chéo (chạy ship ảnh hưởng giờ học thế nào) và gợi ý phân bổ buổi trống 5 ngày tới + 1 câu hỏi ngược."
            )
            ai_res = handle_natural_telegram_conversation(db=db, user=user_obj, chat_id=chat_id, user_text=forecast_prompt)
            chunks = (ai_res or {}).get("html_chunks") or []
            markup = (ai_res or {}).get("reply_markup")
            for idx_c, chunk in enumerate(chunks):
                kb_c = markup if idx_c == len(chunks) - 1 else None
                send_telegram_interactive_msg(token, chat_id, chunk, reply_markup=kb_c)
            return {"ok": True}

        if text_lower in ["/phantich", "phân tích sâu", "phan tich sau", "🧠 phân tích sâu"]:
            from app.services.telegram_ai_service import handle_natural_telegram_conversation

            send_telegram_chat_action(token, chat_id, "typing")
            user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
            deep_prompt = (
                "Hãy thực hiện PHÂN TÍCH SÂU 360° (Deep Coaching Mode) cho tui dựa trên 100% số liệu thật trong hồ sơ: "
                "1) Tài chính 30 ngày & Đường băng Hũ Tết (chỉ mặt khoản chi lớn nhất, tổng đã chi vs đã kiếm, còn thiếu bao nhiêu & cần chạy mấy ca/tuần); "
                "2) Nhịp học 14 ngày (tăng hay giảm), mục tiêu sắp hạn & việc Ô 1 tồn đọng; "
                "3) Đề xuất 2 phương án hành động cụ thể bám đúng buổi trống lịch 48h tới + 1 câu hỏi ngược sắc bén."
            )
            ai_res = handle_natural_telegram_conversation(db=db, user=user_obj, chat_id=chat_id, user_text=deep_prompt)
            chunks = (ai_res or {}).get("html_chunks") or []
            markup = (ai_res or {}).get("reply_markup")
            for idx_c, chunk in enumerate(chunks):
                kb_c = markup if idx_c == len(chunks) - 1 else None
                send_telegram_interactive_msg(token, chat_id, chunk, reply_markup=kb_c)
            return {"ok": True}

        if text_lower in ["/chotngay", "chốt ngày", "chot ngay", "🌙 chốt ngày"]:
            _dispatch_quick_view_command(db, token, chat_id, user_id, "chotngay")
            return {"ok": True}

        if text_lower == "/nho" or text_lower in ["🧠 trí nhớ ai", "trí nhớ ai"]:
            _dispatch_quick_view_command(db, token, chat_id, user_id, "nho")
            return {"ok": True}

        if text_lower.startswith("/nho "):
            from app.services.telegram_ai_service import save_user_personal_memory

            arg_raw = text[4:].strip()
            arg_clean = re.sub(r"^(?:thêm|them|add)\s+", "", arg_raw, flags=re.IGNORECASE).strip()
            if arg_clean and user_id:
                save_user_personal_memory(db, user_id, arg_clean)
            _dispatch_quick_view_command(db, token, chat_id, user_id, "nho")
            return {"ok": True}

        if text_lower == "/apikey":
            _dispatch_quick_view_command(db, token, chat_id, user_id, "apikey")
            return {"ok": True}

        if text_lower.startswith("/apikey "):
            from app.ai.gemini_pool import mask_api_key, parse_raw_keys_string, validate_single_gemini_key

            raw_rest = text[8:].strip()
            raw_rest = re.sub(r"^(?:thêm|them|add)\s+", "", raw_rest, flags=re.IGNORECASE).strip()
            new_candidates = parse_raw_keys_string(raw_rest)
            if not new_candidates or not setting:
                send_telegram_interactive_msg(
                    token,
                    chat_id,
                    "⚠️ Hãy gửi đúng cú pháp: <code>/apikey thêm AIzaSy...</code> (có thể dán nhiều key cách nhau dấu phẩy hoặc dấu cách nhé!).",
                )
                return {"ok": True}

            existing_db_keys = parse_raw_keys_string(getattr(setting, "extra_gemini_keys", None))
            added_masked = []
            invalid_masked = []
            for cand_k in new_candidates:
                if validate_single_gemini_key(cand_k):
                    if cand_k not in existing_db_keys:
                        existing_db_keys.append(cand_k)
                    added_masked.append(mask_api_key(cand_k))
                else:
                    invalid_masked.append(mask_api_key(cand_k))

            if added_masked:
                setting.extra_gemini_keys = "\n".join(existing_db_keys)
                db.commit()

            note_parts = []
            if added_masked:
                note_parts.append(f"✅ Đã xác thực & nạp thêm <b>{len(added_masked)} API Key</b> vào bể xoay vòng Cloud: <code>{', '.join(added_masked)}</code>")
            if invalid_masked:
                note_parts.append(f"❌ Key không hợp lệ (bị Google từ chối): <code>{', '.join(invalid_masked)}</code>")
            send_telegram_interactive_msg(token, chat_id, "\n".join(note_parts))
            _dispatch_quick_view_command(db, token, chat_id, user_id, "apikey")
            return {"ok": True}

        if text_lower in ["/pomo", "pomo", "⏱️ bấm giờ pomo"]:
            _dispatch_quick_view_command(db, token, chat_id, user_id, "pomo")
            return {"ok": True}

        if text_lower.startswith("/pomo "):
            from app.services.telegram_ai_service import (
                build_pomodoro_control_keyboard,
                start_telegram_pomodoro_timer,
            )

            p_arg = text[5:].strip()
            m_lead = re.match(r"^(\d+)\s*(?:p|phút|phut|m)?\s*(.*)$", p_arg, flags=re.IGNORECASE)
            m_tail = re.match(r"^(.*?)\s+(\d+)\s*(?:p|phút|phut|m)?$", p_arg, flags=re.IGNORECASE)
            mins = 25
            topic_str = p_arg
            if m_lead:
                mins = int(m_lead.group(1))
                topic_str = m_lead.group(2).strip() or "Phiên học tập trung"
            elif m_tail and m_tail.group(1).strip():
                topic_str = m_tail.group(1).strip()
                mins = int(m_tail.group(2))
            timer, matched_g = start_telegram_pomodoro_timer(
                db=db,
                user=user_obj,
                chat_id=chat_id,
                topic=topic_str,
                duration_minutes=mins,
            )
            mode_line = f"🎯 Mục tiêu lớn: {html.escape(matched_g.title)}" if matched_g else "⚡ Học tự do (Không cộng nhầm vào Mục tiêu lớn)"
            msg_txt = (
                f"⏱️ <b>ĐỒNG HỒ POMODORO ĐANG CHẠY ({timer.duration_minutes} PHÚT)!</b>\n\n"
                f"• 📚 <b>Chủ đề:</b> {html.escape(timer.topic)}\n"
                f"• 📌 <b>Chế độ:</b> {mode_line}\n"
                f"• 🔔 <b>Tự động báo nghỉ lúc:</b> <code>{timer.ends_at.strftime('%H:%M')}</code>\n\n"
                f"<i>Cố lên {friendly_name}! Khi hết giờ tui sẽ tự nhắn báo nghỉ giải lao & cộng Ngọc Pha Lê lên Web nha! 🔥</i>"
            )
            send_telegram_interactive_msg(
                token,
                chat_id,
                msg_txt,
                reply_markup=build_pomodoro_control_keyboard(timer.id),
            )
            return {"ok": True}

        # Lệnh gõ tắt nhanh chi tiêu ở đầu câu: e.g. "chi 50k an trua", "tieu 40k xang"
        match_chi = re.match(r"^(?:chi|tieu)\s+(\d+)(?:k|000)?(?:\s+(.*))?$", text_lower)
        if match_chi:
            from app.routers.focus.finance_jars import _get_or_create_default_jars

            val_num = int(match_chi.group(1))
            amt = val_num * 1000 if ("k" in text_lower or val_num < 1000) else val_num
            desc = match_chi.group(2) or "Chi tiêu nhanh"

            jars = _get_or_create_default_jars(db, user_id)
            living_jar = next((j for j in jars if j.jar_type == "LIVING"), jars[0] if jars else None)

            if living_jar:
                prev_b = round(float(living_jar.current_balance or 0), 0)
                after_b = round(prev_b - amt, 0)
                now_t = vn_now()
                if after_b < 0:
                    db.add(JarTransaction(
                        jar_id=living_jar.id, user_id=user_id, amount=abs(after_b),
                        transaction_type="BALANCE_SYNC", category="dong_bo_so_du",
                        description=f"Bù khớp tiền có sẵn ngoài sổ trước khi chi ({desc.capitalize()})",
                        transaction_time=now_t,
                    ))
                    living_jar.current_balance = 0.0
                else:
                    living_jar.current_balance = after_b
                living_jar.updated_at = now_t
                db.add(JarTransaction(
                    jar_id=living_jar.id, user_id=user_id, amount=-amt,
                    transaction_type="EXPENSE", category="khac",
                    description=desc.capitalize(), transaction_time=now_t,
                ))
                db.commit()
                send_telegram_interactive_msg(
                    token, chat_id,
                    f"✅ <b>Đã trừ {amt:,.0f}đ từ {living_jar.name}!</b>\n"
                    f"Nội dung: {desc.capitalize()}\n"
                    f"Số dư còn lại: <code>{int(living_jar.current_balance):,.0f}đ</code>.",
                    reply_markup=MAIN_REPLY_KEYBOARD,
                )
                return {"ok": True}

        # Lệnh gõ tắt nhanh nạp ca chạy ở đầu câu: e.g. "chay duoc 260k" -> chuyển thẳng qua Trợ lý AI chốt ca & cộng Số Tiền Hiện Có!

        # Mọi tin nhắn tự nhiên, tâm sự, hỏi bài, hỏi lịch, kể chuyện chi tiêu -> Trợ lý AI Gemini xử lý!
        send_telegram_chat_action(token, chat_id, action="typing")
        if background_tasks is not None:
            background_tasks.add_task(
                _run_ai_conversation_worker,
                user_id,
                token,
                chat_id,
                text,
                update_id,
                None,
                "image/jpeg",
                None,
                thread_id,
                room_role,
            )
        else:
            _run_ai_conversation_worker(
                user_id,
                token,
                chat_id,
                text,
                update_id,
                message_thread_id=thread_id,
                room_role=room_role,
            )
        return {"ok": True}

    return {"ok": True}


def _dispatch_quick_view_command(
    db: Session,
    token: str,
    chat_id: str,
    user_id: Optional[int],
    cmd_key: str,
    edit_message_id: Optional[int] = None,
) -> None:
    """Hiển thị 100% dữ liệu thật từ DB (tuyệt đối không có dòng lịch mẫu tự bịa) khi người dùng bấm nút lệnh."""
    from app.routers.focus.finance_jars import _get_or_create_default_jars

    today = vn_today()
    day_names = {2: "Thứ 2", 3: "Thứ 3", 4: "Thứ 4", 5: "Thứ 5", 6: "Thứ 6", 7: "Thứ 7", 8: "Chủ Nhật"}
    weekday_vn = today.weekday() + 2
    semester_start = datetime.date(2026, 11, 30)

    def _deliver(msg_html: str, inline_kb: Optional[Dict[str, Any]] = None) -> None:
        if edit_message_id:
            edit_telegram_msg(token, chat_id, edit_message_id, msg_html, reply_markup=inline_kb or {"inline_keyboard": []})
        else:
            send_telegram_interactive_msg(token, chat_id, msg_html, reply_markup=inline_kb or MAIN_REPLY_KEYBOARD)

    if cmd_key == "hu":
        _get_or_create_default_jars(db, user_id)
        jars = (
            db.query(FinancialJar)
            .options(joinedload(FinancialJar.sub_goals))
            .filter(FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None))
            .order_by(FinancialJar.id.asc())
            .all()
        )
        living_j = next((j for j in jars if j.jar_type == "LIVING"), None)
        lines = ["🏺 <b>SỐ TIỀN HIỆN CÓ & CÁC HŨ MỤC TIÊU:</b>\n"]
        if living_j:
            lines.append(
                f"💰 <b>SỐ TIỀN HIỆN CÓ (Ví thực tế / {living_j.name}):</b> <code>{int(round(float(living_j.current_balance or 0), 0)):,}đ</code>\n"
            )
        lines.append("🎯 <b>Các Hũ Mục Tiêu Tiết Kiệm:</b>")
        for j in jars:
            if j.jar_type == "LIVING":
                continue
            sub_goals = sorted(j.sub_goals or [], key=lambda x: (x.order_index or 0, x.id or 0))
            sub_saved_sum = sum(float(sg.saved_amount or 0) for sg in sub_goals)
            achieved = round(max(0.0, float(j.current_balance or 0)) + sub_saved_sum, 0)
            target = round(float(j.target_amount or 0), 0)
            pct = min(100.0, round((achieved / target) * 100.0, 1)) if target > 0 else 0.0
            lines.append(
                f"{j.icon or '🏺'} <b>{j.name}</b>: <code>{int(achieved):,}đ</code> / {int(target):,}đ (<b>{pct}%</b>)"
            )
            if sub_goals:
                cash_bal = int(round(float(j.current_balance or 0), 0))
                if cash_bal != 0:
                    lines.append(f"   • 💰 <i>Tiền mặt chưa chia trong hũ:</i> <code>{cash_bal:,}đ</code>")
                for sg in sub_goals:
                    st = "✅" if sg.is_completed else "⏳"
                    lines.append(
                        f"   • {st} {sg.icon or '🎯'} {sg.title}: <code>{int(sg.saved_amount or 0):,}đ</code> / {int(sg.target_amount or 0):,}đ"
                    )

        plan = db.query(TetEarningPlan).filter(
            TetEarningPlan.user_id == user_id if user_id else TetEarningPlan.user_id.is_(None)
        ).first()
        from app.routers.focus.finance_jars import compute_cumulative_finance_summary

        cum = compute_cumulative_finance_summary(db, user_id, ref_date=today)
        lines.append("\n➕ <b>TỔNG HỢP CỘNG GỘP (HŨ TẾT + SỔ CHI TIÊU):</b>")
        lines.append(f"• 🧧 <b>{cum['tet_jar_name']} (mục tiêu đã chi/xong):</b> <code>{int(cum['tet_jar_earned_total']):,}đ</code>")
        lines.append(
            f"• 🧾 <b>Sổ Chi Tiêu hằng ngày:</b> Tháng {today.month}: <code>{int(cum['month_expense_total']):,}đ</code> "
            f"| Toàn bộ: <code>{int(cum['all_time_expense_total']):,}đ</code>"
        )
        lines.append(f"• ➕ <b>TỔNG CỘNG TẤT CẢ:</b> <code>{int(cum['grand_total_combined']):,}đ</code>")
        if plan and plan.tet_date:
            days_left = max(0, (plan.tet_date - today).days)
            lines.append(f"\n⏳ <i>Còn {days_left} ngày đến hạn kế hoạch ({plan.tet_date.strftime('%d/%m/%Y')}).</i>")

        _deliver("\n".join(lines))
        return

    if cmd_key == "lich":
        raw_classes = db.query(SchoolClassSchedule).filter(
            SchoolClassSchedule.user_id == user_id if user_id else SchoolClassSchedule.user_id.is_(None),
            SchoolClassSchedule.is_active == True,
        ).order_by(SchoolClassSchedule.start_time.asc()).all()
        classes = [
            c for c in raw_classes
            if is_class_scheduled_on_date(c, today)
            and (getattr(c, "start_date", None) is not None or today >= semester_start)
        ]
        att_rows = db.query(SchoolClassAttendance).filter(
            SchoolClassAttendance.user_id == user_id if user_id else SchoolClassAttendance.user_id.is_(None),
            SchoolClassAttendance.class_date == today,
        ).all()
        att_map = {a.schedule_id: a for a in att_rows}

        lines = [f"📅 <b>LỊCH THỰC TẾ HÔM NAY ({day_names.get(weekday_vn, '')} - {today.strftime('%d/%m/%Y')}):</b>\n"]
        if classes:
            sc_name = getattr(classes[0], "school_name", None) or "Trường học"
            lines.append(f"🎓 <b>Lịch học ({sc_name}):</b>")
            for c in classes:
                att = att_map.get(c.id)
                badge = "✅" if att and att.status == "attended" else ("🚫 Nghỉ" if att and att.status == "cancelled" else "⏳")
                eff_room = (att.override_room if att and att.override_room else c.room) or "Chưa rõ"
                eff_time = (att.override_time if att and att.override_time else f"{c.start_time} - {c.end_time}")
                lines.append(f"  {badge} <b>{eff_time}</b>: {c.course_name} (Phòng: <code>{eff_room}</code>)")
        elif raw_classes:
            lines.append("🎓 <b>Lịch học trường:</b> Hôm nay trống tiết học.")
            for offset in range(1, 8):
                cand_d = today + datetime.timedelta(days=offset)
                cand_cls = [
                    c for c in raw_classes
                    if is_class_scheduled_on_date(c, cand_d)
                    and (getattr(c, "start_date", None) is not None or cand_d >= semester_start)
                ]
                if cand_cls:
                    c0 = cand_cls[0]
                    c_dow = day_names.get(cand_d.weekday() + 2, "")
                    lines.append(
                        f"   ↳ <i>Buổi học gần nhất tiếp theo:</i> <b>{c_dow} ({cand_d.strftime('%d/%m')})</b> • {c0.start_time}-{c0.end_time} — {c0.course_name} (Phòng {c0.room or 'N/A'})"
                    )
                    break
        else:
            lines.append("🎓 <b>Lịch học trường:</b> Tài khoản chưa đăng ký thời khóa biểu trường học.")

        today_gig_shifts = db.query(GigShiftPlan).filter(
            GigShiftPlan.user_id == user_id if user_id else GigShiftPlan.user_id.is_(None),
            GigShiftPlan.shift_date == today,
            GigShiftPlan.status != "skipped",
        ).order_by(GigShiftPlan.start_time.asc()).all()

        plan = db.query(TetEarningPlan).filter(
            TetEarningPlan.user_id == user_id if user_id else TetEarningPlan.user_id.is_(None)
        ).first()
        s_enabled = bool(getattr(plan, "shift_enabled", False)) if plan else False

        if today_gig_shifts:
            lines.append("\n🛵 <b>Ca chạy mục tiêu hôm nay:</b>")
            for gs in today_gig_shifts:
                t_str = f" — Chỉ tiêu <code>{int(gs.target_amount):,}đ</code>" if (gs.target_amount and gs.target_amount > 0) else ""
                st_icon = "✅" if gs.status in ("completed", "spent") else "⏳"
                lines.append(f"  {st_icon} <b>{gs.start_time} - {gs.end_time}:</b> {gs.icon or '🛵'} {gs.title}{t_str}")
        elif s_enabled and plan:
            lines.append(
                f"\n🛵 <b>Ca lặp hằng ngày:</b> {plan.daily_shift_start} - {plan.daily_shift_end} ({plan.shift_name or 'Ca chạy xe'})"
            )
        else:
            lines.append("\n🛵 <b>Ca chạy hôm nay:</b> Chưa lên lịch ca chạy nào.")

        today_tasks = db.query(DailyMatrixTask).filter(
            DailyMatrixTask.user_id == user_id if user_id else DailyMatrixTask.user_id.is_(None),
            DailyMatrixTask.date == today,
        ).order_by(DailyMatrixTask.quadrant.asc(), DailyMatrixTask.id.asc()).all()
        if today_tasks:
            lines.append("\n📋 <b>Công việc trong Ma trận hôm nay:</b>")
            for t in today_tasks[:8]:
                st = "✅" if t.is_completed else "⏳"
                lines.append(f"  {st} [Ô {t.quadrant}] {t.title}")
        else:
            lines.append("\n📋 <b>Công việc hôm nay:</b> Chưa có việc nào trong Ma trận hôm nay.")

        _deliver("\n".join(lines))
        return

    if cmd_key == "tuan":
        monday = today - datetime.timedelta(days=today.weekday())
        sunday = monday + datetime.timedelta(days=6)
        raw_classes = db.query(SchoolClassSchedule).filter(
            SchoolClassSchedule.user_id == user_id if user_id else SchoolClassSchedule.user_id.is_(None),
            SchoolClassSchedule.is_active == True,
        ).order_by(SchoolClassSchedule.start_time.asc()).all()
        week_shifts = db.query(GigShiftPlan).filter(
            GigShiftPlan.user_id == user_id if user_id else GigShiftPlan.user_id.is_(None),
            GigShiftPlan.shift_date >= monday,
            GigShiftPlan.shift_date <= sunday,
            GigShiftPlan.status != "skipped",
        ).order_by(GigShiftPlan.shift_date.asc(), GigShiftPlan.start_time.asc()).all()

        sc_label = (getattr(raw_classes[0], "school_name", None) or "TRƯỜNG HỌC").upper() if raw_classes else "CÁ NHÂN"
        lines = [f"🗓️ <b>LỊCH TRÌNH {sc_label} & CA LÀM CẢ TUẦN ({monday.strftime('%d/%m')} - {sunday.strftime('%d/%m')}):</b>"]
        has_any = False
        for i in range(7):
            d = monday + datetime.timedelta(days=i)
            dow = i + 2
            d_classes = [
                c for c in raw_classes
                if is_class_scheduled_on_date(c, d)
                and (getattr(c, "start_date", None) is not None or d >= semester_start)
            ]
            d_shifts = [s for s in week_shifts if s.shift_date == d]
            if not d_classes and not d_shifts:
                continue
            has_any = True
            today_marker = " 📍<i>(Hôm nay)</i>" if d == today else ""
            lines.append(f"\n<b>▸ {day_names.get(dow, '')} ({d.strftime('%d/%m')}){today_marker}:</b>")
            for c in d_classes:
                lines.append(f"  🎓 <b>{c.start_time}-{c.end_time}:</b> {c.course_name} (<code>{c.room or 'N/A'}</code>)")
            for s in d_shifts:
                amt_txt = f" — {int(s.target_amount):,}đ" if (s.target_amount and s.target_amount > 0) else ""
                st = "✅" if s.status in ("completed", "spent") else "🛵"
                lines.append(f"  {st} <b>{s.start_time}-{s.end_time}:</b> {s.title}{amt_txt}")

        if not has_any:
            lines.append("\n✨ Tuần này hiện chưa có tiết học hay ca chạy nào được lên lịch.")

        _deliver("\n".join(lines))
        return

    if cmd_key == "viec":
        today_tasks = db.query(DailyMatrixTask).filter(
            DailyMatrixTask.user_id == user_id if user_id else DailyMatrixTask.user_id.is_(None),
            DailyMatrixTask.date == today,
        ).order_by(DailyMatrixTask.quadrant.asc(), DailyMatrixTask.id.asc()).all()
        deadlines = db.query(StudyGoal).filter(
            StudyGoal.user_id == user_id if user_id else StudyGoal.user_id.is_(None),
            StudyGoal.is_completed == False,
            StudyGoal.target_date.isnot(None),
        ).order_by(StudyGoal.target_date.asc()).limit(5).all()

        lines = [f"✅ <b>CÔNG VIỆC & DEADLINE HÔM NAY ({today.strftime('%d/%m/%Y')}):</b>\n"]
        kb_rows: List[List[Dict[str, str]]] = []
        if today_tasks:
            for t in today_tasks[:10]:
                st = "✅" if t.is_completed else "⏳"
                lines.append(f"{st} <b>[Ô {t.quadrant}]</b> {t.title}")
                if not t.is_completed and len(kb_rows) < 5:
                    kb_rows.append([{"text": f"☑️ Đánh dấu xong: {t.title[:28]}", "callback_data": f"quickdone_{t.id}"}])
        else:
            lines.append("✨ Hôm nay chưa có công việc nào trong Ma trận 4 Ô.\n<i>(Nhắn tự nhiên kiểu: \"Tối nay nhắc tui ôn chương 2 nhé\" để tui thêm liền cho!)</i>")

        if deadlines:
            lines.append("\n🚨 <b>Deadline mục tiêu sắp tới:</b>")
            for g in deadlines:
                d_left = (g.target_date - today).days
                tag = f"Còn {d_left} ngày" if d_left >= 0 else f"Quá hạn {abs(d_left)} ngày"
                lines.append(f"  • 🎯 <b>{g.title}</b> — {g.target_date.strftime('%d/%m')} ({tag})")

        inline_kb = {"inline_keyboard": kb_rows} if kb_rows else None
        _deliver("\n".join(lines), inline_kb=inline_kb)
        return

    if cmd_key == "cachay":
        shifts = db.query(GigShiftPlan).filter(
            GigShiftPlan.user_id == user_id if user_id else GigShiftPlan.user_id.is_(None),
            GigShiftPlan.shift_date >= today,
            GigShiftPlan.shift_date <= today + datetime.timedelta(days=14),
            GigShiftPlan.status != "skipped",
        ).order_by(GigShiftPlan.shift_date.asc(), GigShiftPlan.start_time.asc()).all()

        lines = ["🛵 <b>LỊCH CA CHẠY MỤC TIÊU (14 NGÀY TỚI):</b>\n"]
        if shifts:
            for s in shifts:
                dow = day_names.get(s.shift_date.weekday() + 2, "")
                amt_txt = f" — Chỉ tiêu <code>{int(s.target_amount):,}đ</code>" if (s.target_amount and s.target_amount > 0) else " — Chạy tự do"
                st = "✅ Đã chốt" if s.status in ("completed", "spent") else "⏳ Đã lên lịch"
                lines.append(
                    f"• <b>{dow} ({s.shift_date.strftime('%d/%m')}) • {s.start_time}-{s.end_time}:</b>\n"
                    f"  {s.icon or '🛵'} {s.title}{amt_txt} (<i>{st}</i>)"
                )
        else:
            lines.append(
                "Hiện chưa có ca chạy nào được lên lịch trong 14 ngày tới.\n\n"
                "💡 <i>Nhắn cho tui kiểu: \"Chủ nhật này lên ca chạy 10h-14h kiếm 400k đóng quỹ đá bóng\" là tui xếp lịch ngay!</i>"
            )
        _deliver("\n".join(lines))
        return

    if cmd_key == "thuchi":
        _get_or_create_default_jars(db, user_id)
        living_jar = db.query(FinancialJar).filter(
            FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None),
            FinancialJar.jar_type == "LIVING",
        ).first()
        start_dt = datetime.datetime.combine(today, datetime.time.min)
        end_dt = datetime.datetime.combine(today, datetime.time.max)
        txs = db.query(JarTransaction).filter(
            JarTransaction.user_id == user_id if user_id else JarTransaction.user_id.is_(None),
            JarTransaction.transaction_time >= start_dt,
            JarTransaction.transaction_time <= end_dt,
        ).order_by(JarTransaction.transaction_time.desc()).all()

        inc_total = sum(
            float(tx.amount)
            for tx in txs
            if (tx.amount or 0) > 0 and tx.transaction_type in ("INCOME", "INCOME_GIG")
        )
        exp_total = sum(
            abs(float(tx.amount))
            for tx in txs
            if (tx.amount or 0) < 0 and tx.transaction_type == "EXPENSE"
        )
        net_total = inc_total - exp_total

        from app.routers.focus.finance_jars import compute_cumulative_finance_summary

        cum = compute_cumulative_finance_summary(db, user_id, ref_date=today)
        lines = [
            f"💸 <b>TỔNG HỢP THU - CHI CỘNG GỘP ({today.strftime('%d/%m/%Y')}):</b>\n",
        ]
        lines.extend([
            f"• 🧧 <b>{cum['tet_jar_name']} (đã chi/hoàn thành):</b> <code>{int(cum['tet_jar_earned_total']):,}đ</code>",
            f"• 🧾 <b>Sổ Chi Tiêu Tháng {today.month}:</b> <code>{int(cum['month_expense_total']):,}đ</code> (Hôm nay: <code>+{int(exp_total):,}đ</code>)",
            f"• 📚 <b>Sổ Chi Tiêu Toàn bộ:</b> <code>{int(cum['all_time_expense_total']):,}đ</code>",
            f"• ➕ <b>TỔNG CỘNG (Hũ Tết + Sổ Chi):</b> <code>{int(cum['grand_total_combined']):,}đ</code>",
            f"• 🟢 <b>Kiếm thêm hôm nay:</b> <code>+{int(inc_total):,}đ</code>",
        ])
        if living_jar:
            lines.append(f"• 👛 <b>Ví tiêu vặt hiện có:</b> <code>{int(living_jar.current_balance or 0):,}đ</code>")

        if txs:
            lines.append("\n🧾 <b>Chi tiết giao dịch hôm nay:</b>")
            for tx in txs[:10]:
                sign = "+" if (tx.amount or 0) >= 0 else ""
                t_hm = tx.transaction_time.strftime("%H:%M") if tx.transaction_time else ""
                lines.append(f"  • [{t_hm}] <code>{sign}{int(tx.amount or 0):,}đ</code> — {tx.description or tx.category}")
        else:
            lines.append("\n✨ Hôm nay chưa phát sinh giao dịch thu/chi nào.")

        _deliver("\n".join(lines))
        return

    if cmd_key == "pomo":
        from app.services.telegram_ai_service import build_pomodoro_control_keyboard

        running = (
            db.query(TelegramPomodoroTimer)
            .filter(TelegramPomodoroTimer.chat_id == chat_id, TelegramPomodoroTimer.status == "running")
            .order_by(TelegramPomodoroTimer.id.desc())
            .first()
        )
        if running:
            rem_mins = max(1, int(round((running.ends_at - vn_now()).total_seconds() / 60)))
            txt = (
                f"⏱️ <b>PHIÊN POMODORO ĐANG CHẠY TRÊN TELEGRAM:</b>\n\n"
                f"• 📚 <b>Chủ đề:</b> {html.escape(running.topic)}\n"
                f"• ⏳ <b>Thời gian còn lại:</b> khoảng <code>{rem_mins} phút</code> / {running.duration_minutes} phút\n"
                f"• 🔔 <b>Báo hết giờ lúc:</b> <code>{running.ends_at.strftime('%H:%M')}</code>"
            )
            _deliver(txt, inline_kb=build_pomodoro_control_keyboard(running.id))
            return

        goals = (
            db.query(StudyGoal)
            .filter(StudyGoal.user_id == user_id, StudyGoal.is_completed == False)
            .order_by(StudyGoal.id.asc())
            .limit(4)
            .all()
            if user_id
            else []
        )
        kb_rows: List[List[Dict[str, str]]] = [
            [
                {"text": "⚡ Học tự do 25p (Môn khác)", "callback_data": "pomostart_25_0"},
                {"text": "⚡ Học tự do 45p (Môn khác)", "callback_data": "pomostart_45_0"},
            ]
        ]
        for g in goals:
            short_t = g.title[:20]
            kb_rows.append(
                [
                    {"text": f"🎯 {short_t} (25p)", "callback_data": f"pomostart_25_{g.id}"},
                    {"text": f"🎯 {short_t} (45p)", "callback_data": f"pomostart_45_{g.id}"},
                ]
            )
        txt = (
            "⏱️ <b>BẤM GIỜ HỌC POMODORO TRỰC TIẾP TRÊN TELEGRAM</b>\n\n"
            "• Chọn nhanh 1 nút bên dưới (hoặc nhắn tự nhiên kiểu: <i>\"Bắt đầu học Thương mại điện tử 45 phút nhé\"</i>).\n"
            "• Chế độ <b>⚡ Học tự do</b> giúp bạn học bất kỳ môn nào trên trường mà vẫn nhận đủ 💎 <b>Ngọc Pha Lê</b> & 🔥 <b>Streak</b>, không bị cộng nhầm giờ vào Mục tiêu lớn!"
        )
        _deliver(txt, inline_kb={"inline_keyboard": kb_rows})
        return

    if cmd_key == "nho":
        from app.services.telegram_ai_service import list_user_personal_memories, resolve_friendly_first_name

        user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
        friendly = resolve_friendly_first_name(user_obj)
        mems = list_user_personal_memories(db, user_id)
        lines = [f"🧠 <b>TRÍ NHỚ CÁ NHÂN HÓA AI ĐANG NHỚ VỀ {friendly.upper()}:</b>\n"]
        kb_rows = []
        if mems:
            for idx, m_txt in enumerate(mems):
                lines.append(f"<b>{idx + 1}.</b> {html.escape(m_txt)}")
            lines.append(
                "\n💡 <i>Bạn có thể gõ <code>/nho thêm &lt;thói quen mới&gt;</code> để dạy thêm cho AI, hoặc bấm nút bên dưới để xóa điều không còn đúng nữa:</i>"
            )
            row_buf: List[Dict[str, str]] = []
            for idx in range(len(mems)):
                row_buf.append({"text": f"🗑️ Xóa #{idx + 1}", "callback_data": f"delmem_{idx}"})
                if len(row_buf) == 3:
                    kb_rows.append(row_buf)
                    row_buf = []
            if row_buf:
                kb_rows.append(row_buf)
            kb_rows.append([{"text": "🧹 Xóa toàn bộ ghi nhớ cá nhân", "callback_data": "clearmem"}])
        else:
            lines.append(
                f"Hiện chưa có ghi nhớ cố định nào được lưu.\n\n"
                f"💡 <i>Khi {friendly} tâm sự về giờ học quen thuộc, công việc làm thêm, thói quen sinh hoạt... AI sẽ tự động ghi nhớ vào đây (hoặc gõ <code>/nho thêm Mình hay học khuya 22h-24h</code>)!</i>"
            )
        _deliver("\n".join(lines), inline_kb={"inline_keyboard": kb_rows} if kb_rows else None)
        return

    if cmd_key == "chotngay":
        from app.services.telegram_ai_service import build_interactive_evening_checkin_payload

        user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
        ev_html, ev_kb = build_interactive_evening_checkin_payload(db, user_obj)
        _deliver(ev_html, inline_kb=ev_kb)
        return

    if cmd_key == "apikey":
        from app.ai.gemini_pool import get_pool_status_summary, mask_api_key, parse_raw_keys_string

        setting_row = _resolve_setting_for_chat_id(db, chat_id)
        extra_raw = getattr(setting_row, "extra_gemini_keys", None) if setting_row else None
        st = get_pool_status_summary(extra_raw)
        db_keys = parse_raw_keys_string(extra_raw)

        est_rpm = st["healthy_slots"] * 12
        lines = [
            "🔑 <b>BỂ XOAY VÒNG HẠN MỨC GEMINI AI (ROUND-ROBIN 2 CHIỀU):</b>\n",
            f"• 🔄 <b>Quy mô lưới hiện tại:</b> <code>{st['key_count']} API Key × {st['model_count']} Model = {st['total_slots']} luồng độc lập</code>",
            f"• 🟢 <b>Luồng đang sẵn sàng:</b> <code>{st['healthy_slots']}/{st['total_slots']}</code> (~<code>{est_rpm}+ tin nhắn/phút</code> liên tục)",
            f"• 🤖 <b>4 Model xoay vòng tự động:</b> <code>{', '.join(st['models'])}</code>\n",
            "📋 <b>Danh sách API Key trong bể:</b>",
        ]
        for idx, ks in enumerate(st["keys"], 1):
            badge = "🟢 Hợp lệ" if ks["valid"] else "🔴 Sai key / Tạm khóa"
            lines.append(f"  {idx}. <code>{ks['masked']}</code> — {badge} ({ks['ready_models']}/{ks['total_models']} model)")

        lines.append(
            "\n💡 <b>Mẹo mở rộng hạn mức vô hạn 100% miễn phí:</b>\n"
            "Vào https://aistudio.google.com/apikey bằng 1–2 tài khoản Gmail phụ tạo thêm key miễn phí rồi nhắn ngay tại đây:\n"
            "<code>/apikey thêm AIzaSy...</code>\n"
            "<i>(Key lưu thẳng lên Database Cloud nên cả Web lẫn Bot 24/24 đều tự xoay vòng vĩnh viễn!)</i>"
        )
        kb_rows = []
        for idx, dk in enumerate(db_keys):
            kb_rows.append([{"text": f"🗑️ Gỡ key phụ {mask_api_key(dk)}", "callback_data": f"delkey_{idx}"}])
        _deliver("\n".join(lines), inline_kb={"inline_keyboard": kb_rows} if kb_rows else None)
        return

    if cmd_key == "phicodinh":
        from app.routers.focus.finance_jars import format_monthly_fixed_bill

        _get_or_create_default_jars(db, user_id)
        living_jar = db.query(FinancialJar).filter(
            FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None),
            FinancialJar.jar_type == "LIVING",
        ).first()
        wallet_bal = int(round(float(living_jar.current_balance or 0), 0)) if living_jar else 0

        rows = (
            db.query(MonthlyFixedBill)
            .filter(
                MonthlyFixedBill.user_id == user_id if user_id else MonthlyFixedBill.user_id.is_(None),
                MonthlyFixedBill.is_active == True,
            )
            .order_by(MonthlyFixedBill.due_day.asc(), MonthlyFixedBill.id.asc())
            .all()
        )
        fb_list = [format_monthly_fixed_bill(r, ref_date=today) for r in rows]
        total_monthly = int(sum(x.monthly_amount for x in fb_list))
        total_reserved = int(sum(x.reserved_amount for x in fb_list))

        lines = [
            f"📌 <b>NGĂN GIỮ TIỀN PHÍ CỐ ĐỊNH HẰNG THÁNG ({today.strftime('%m/%Y')}):</b>\n",
            f"• 💰 <b>Ví hiện có:</b> <code>{wallet_bal:,}đ</code>",
            f"• 🔒 <b>Đã cất giữ riêng chờ đóng:</b> <code>{total_reserved:,}đ</code> / Tổng định mức <code>{total_monthly:,}đ/tháng</code>\n",
        ]
        kb_rows = []
        if fb_list:
            for fb in fb_list:
                paid_badge = f"✅ Đã đóng T{today.month:02d}" if fb.is_paid_this_month else f"⏳ Chưa đóng T{today.month:02d}"
                due_dm = f"{fb.next_due_date[8:10]}/{fb.next_due_date[5:7]}/{fb.next_due_date[:4]}"
                lines.append(
                    f"{fb.icon} <b>{html.escape(fb.title)}</b> — <code>{int(fb.monthly_amount):,}đ/tháng</code>\n"
                    f"   • Kỳ hiện tại: <b>{paid_badge}</b> | Hạn kế tiếp: <code>{due_dm}</code> (còn {fb.days_until_due} ngày)\n"
                    f"   • 🔒 Đã giữ cho kỳ <code>{fb.target_cycle_ym}</code>: <code>{int(fb.reserved_amount):,}đ</code> / {int(fb.monthly_amount):,}đ"
                )
                row_btns: List[Dict[str, str]] = []
                if fb.remaining_to_reserve > 0:
                    row_btns.append(
                        {
                            "text": f"🔒 Cất giữ {int(fb.remaining_to_reserve):,}đ ({fb.title[:14]})",
                            "callback_data": f"resbill_{fb.id}",
                        }
                    )
                if not fb.is_paid_this_month or fb.days_until_due <= 7:
                    row_btns.append(
                        {
                            "text": f"✅ Đóng kỳ {fb.target_cycle_ym} ({fb.title[:12]})",
                            "callback_data": f"paybill_{fb.id}",
                        }
                    )
                if row_btns:
                    kb_rows.append(row_btns)
            lines.append(
                "\n💡 <i>Khi chạy ship có tiền, bấm <b>🔒 Cất giữ</b> để khóa riêng tiền này ra khỏi Ví tiêu hằng ngày — đến ngày gia hạn chắc chắn 100% có sẵn tiền đóng!</i>"
            )
        else:
            lines.append(
                "Hiện chưa có khoản phí cố định hằng tháng nào.\n"
                "💡 <i>Nhắn cho tui kiểu: \"Thêm phí cố định hằng tháng 135k tiền AI hạn mùng 1\" để tui tạo ngay!</i>"
            )
        _deliver("\n".join(lines), inline_kb={"inline_keyboard": kb_rows} if kb_rows else None)
        return


def get_telegram_webhook_info_raw(token: str) -> Dict[str, Any]:
    api_url = f"https://api.telegram.org/bot{token.strip()}/getWebhookInfo"
    req = urllib.request.Request(api_url)
    with urllib.request.urlopen(req, timeout=8) as response:
        return json.loads(response.read().decode("utf-8"))


def delete_telegram_webhook_for_token(token: str, drop_pending: bool = False) -> Dict[str, Any]:
    """Gỡ Webhook (khi Cloud đang ở bản build cũ chưa có AI) để chuyển sang chế độ Polling trực tiếp."""
    clean_token = token.strip()
    drop_str = "true" if drop_pending else "false"
    api_url = f"https://api.telegram.org/bot{clean_token}/deleteWebhook?drop_pending_updates={drop_str}"
    req = urllib.request.Request(api_url)
    with urllib.request.urlopen(req, timeout=8) as response:
        res = json.loads(response.read().decode("utf-8"))
        _webhook_active_cache[clean_token] = (time.time(), False)
        return res


def is_remote_ai_backend_ready(base_url: str) -> bool:
    """Kiểm tra server Cloud đích đã lên bản >= 3.7.1 và GEMINI_API_KEY trên Cloud thực sự hợp lệ (không bị sai ký tự)."""
    health_url = f"{base_url.rstrip('/')}/api/health"
    try:
        req = urllib.request.Request(health_url)
        with urllib.request.urlopen(req, timeout=6) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8"))
            ver = str((data or {}).get("version") or "")
            return ver >= "3.7.1" and bool((data or {}).get("ai_ready"))
    except Exception:
        return False


def register_telegram_webhook_for_token(
    token: str,
    public_url: Optional[str] = None,
    require_remote_ai_ready: bool = True,
) -> Dict[str, Any]:
    clean_token = token.strip()
    resolved_base = (
        (public_url or "").strip()
        or (os.getenv("RENDER_EXTERNAL_URL") or "").strip()
        or (os.getenv("BACKEND_PUBLIC_URL") or "").strip()
        or DEFAULT_CLOUD_BACKEND_URL
    ).rstrip("/")

    register_telegram_bot_commands(clean_token)

    if require_remote_ai_ready and not os.getenv("TESTING") and not os.getenv("RENDER"):
        if not is_remote_ai_backend_ready(resolved_base):
            delete_telegram_webhook_for_token(clean_token, drop_pending=False)
            return {
                "status": "local_polling_fallback",
                "webhook_url": "",
                "detail": (
                    f"Server Cloud ({resolved_base}) hiện chưa cập nhật bản build AI mới, "
                    "hệ thống đã tự gỡ Webhook cũ để chạy trực tiếp Gemini 2.5 Flash từ máy của bạn!"
                ),
            }

    webhook_url = f"{resolved_base}/api/notifications/telegram-webhook"
    params = urllib.parse.urlencode({
        "url": webhook_url,
        "allowed_updates": json.dumps(["message", "callback_query"]),
    })
    api_url = f"https://api.telegram.org/bot{clean_token}/setWebhook?{params}"
    req = urllib.request.Request(api_url)
    with urllib.request.urlopen(req, timeout=10) as response:
        res_data = json.loads(response.read().decode("utf-8"))
        _webhook_active_cache[clean_token] = (time.time(), bool(res_data.get("ok")))
        return {
            "status": "success" if res_data.get("ok") else "error",
            "webhook_url": webhook_url,
            "telegram_response": res_data,
        }


def ensure_all_cloud_telegram_webhooks(db: Session) -> None:
    """Khi chạy trên Cloud (Render), tự động đảm bảo các Bot đã bật đều đăng ký Webhook 2 chiều."""
    is_cloud = bool(os.getenv("RENDER") or os.getenv("RENDER_EXTERNAL_URL") or os.getenv("BACKEND_PUBLIC_URL"))
    if not is_cloud or os.getenv("TESTING"):
        return
    settings = (
        db.query(NotificationSetting)
        .filter(
            NotificationSetting.telegram_enabled == True,
            NotificationSetting.telegram_bot_token.isnot(None),
        )
        .all()
    )
    for s in settings:
        tok = (s.telegram_bot_token or "").strip()
        if not tok:
            continue
        try:
            info = get_telegram_webhook_info_raw(tok)
            current_url = (info.get("result") or {}).get("url") or ""
            if "/api/notifications/telegram-webhook" not in current_url:
                register_telegram_webhook_for_token(tok)
        except Exception:
            pass


def poll_telegram_updates_if_no_webhook(db: Session) -> None:
    """
    Dự phòng khi chạy máy cá nhân (Localhost chưa gán Webhook):
    tự động gọi getUpdates nhẹ nhàng để chat AI hoạt động ngay mà không cần mở tunnel.
    Nếu Bot đã có Webhook Cloud, hàm này tự nhường hoàn toàn để không gây xung đột 409.
    """
    if os.getenv("TESTING") or os.getenv("RENDER"):
        return
    settings = (
        db.query(NotificationSetting)
        .filter(
            NotificationSetting.telegram_enabled == True,
            NotificationSetting.telegram_bot_token.isnot(None),
            NotificationSetting.telegram_chat_id.isnot(None),
        )
        .all()
    )
    now_ts = time.time()
    for s in settings:
        tok = (s.telegram_bot_token or "").strip()
        if not tok:
            continue
        cached = _webhook_active_cache.get(tok)
        if not cached or (now_ts - cached[0]) > 300:
            try:
                info = get_telegram_webhook_info_raw(tok)
                wh_url = (info.get("result") or {}).get("url") or ""
                has_wh = bool(wh_url)
                if has_wh and "/api/notifications/telegram-webhook" in wh_url:
                    remote_base = wh_url.split("/api/notifications/telegram-webhook")[0]
                    if not is_remote_ai_backend_ready(remote_base):
                        # Tự động ngắt Webhook cũ tháng 11 trên Render để chạy Gemini AI mới ngay lập tức
                        delete_telegram_webhook_for_token(tok, drop_pending=False)
                        has_wh = False
                _webhook_active_cache[tok] = (now_ts, has_wh)
            except Exception:
                continue
        else:
            has_wh = cached[1]

        if has_wh:
            continue

        offset = _local_poll_offsets.get(tok, 0)
        qs = f"?timeout=1&allowed_updates={urllib.parse.quote(json.dumps(['message', 'callback_query']))}"
        if offset > 0:
            qs += f"&offset={offset}"
        try:
            req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/getUpdates{qs}")
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if not data.get("ok"):
                continue
            for upd in data.get("result") or []:
                uid_num = upd.get("update_id", 0)
                if uid_num >= offset:
                    _local_poll_offsets[tok] = uid_num + 1
                process_telegram_update_payload(upd, db, background_tasks=None)
        except Exception:
            continue


@router.get("/telegram-webhook-status", response_model=TelegramWebhookStatusResponse)
def get_telegram_webhook_status(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Kiểm tra trạng thái kết nối Chat AI 2 chiều của Telegram Bot."""
    real_user = _get_real_user(user)
    if not real_user:
        return TelegramWebhookStatusResponse(configured=False, webhook_active=False)

    setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == real_user.id).first()
    tok = (setting.telegram_bot_token or "").strip() if setting else ""
    ai_ready = bool((os.getenv("GEMINI_API_KEY") or "").strip())
    ai_model = (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()

    if not tok:
        return TelegramWebhookStatusResponse(
            configured=False,
            webhook_active=False,
            ai_ready=ai_ready,
            ai_model=ai_model,
        )

    wh_url = ""
    pending_cnt = 0
    last_err = None
    bot_username = None
    try:
        info = get_telegram_webhook_info_raw(tok)
        res = info.get("result") or {}
        wh_url = res.get("url") or ""
        pending_cnt = int(res.get("pending_update_count") or 0)
        last_err = res.get("last_error_message")
    except Exception as exc:
        last_err = str(exc)

    try:
        me_req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/getMe")
        with urllib.request.urlopen(me_req, timeout=5) as me_res:
            me_data = json.loads(me_res.read().decode("utf-8"))
            if me_data.get("ok"):
                bot_username = (me_data.get("result") or {}).get("username")
    except Exception:
        pass

    return TelegramWebhookStatusResponse(
        configured=True,
        webhook_active=bool(wh_url and "/api/notifications/telegram-webhook" in wh_url),
        webhook_url=wh_url,
        pending_update_count=pending_cnt,
        ai_ready=ai_ready,
        ai_model=ai_model,
        bot_username=bot_username,
        last_error_message=last_err,
    )


@router.post("/telegram-setup-webhook")
def setup_telegram_webhook(
    public_url: Optional[str] = Query(None, description="URL công khai của backend (mặc định dùng Cloud Render URL)"),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Cài đặt Webhook URL cho Telegram Bot để nhận tin nhắn AI 2 chiều và bấm nút inline."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    setting = db.query(NotificationSetting).filter(
        NotificationSetting.user_id == user_id if user_id else NotificationSetting.user_id.is_(None)
    ).first()

    if not setting or not setting.telegram_bot_token:
        raise HTTPException(status_code=400, detail="Chưa cấu hình Telegram Bot Token! Hãy lưu Bot Token trước.")

    try:
        return register_telegram_webhook_for_token(setting.telegram_bot_token, public_url=public_url)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi khi thiết lập Telegram Webhook: {str(e)}")
