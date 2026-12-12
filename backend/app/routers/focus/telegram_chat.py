import json
import os
import re
import time
import urllib.request
import urllib.parse
import urllib.error
from typing import Optional, Dict, Any, List
from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.database import get_db, SessionLocal
import datetime
from app.models import (
    NotificationSetting,
    FinancialJar,
    JarTransaction,
    TetEarningPlan,
    GigShiftPlan,
    SchoolClassSchedule,
    SchoolClassAttendance,
    TelegramChatMessage,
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


def send_telegram_interactive_msg(
    token: str,
    chat_id: str,
    text: str,
    reply_markup: Optional[Dict[str, Any]] = None,
    parse_mode: Optional[str] = "HTML",
) -> dict:
    """Gửi tin nhắn Telegram kèm bàn phím inline hoặc markup tương tác (tự fallback plain text nếu lỗi thẻ HTML)."""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body: Dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
    }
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
            return send_telegram_interactive_msg(token, chat_id, text, reply_markup=reply_markup, parse_mode=None)
        return {"ok": False, "error": err_txt}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def send_telegram_chat_action(token: str, chat_id: str, action: str = "typing") -> dict:
    """Hiển thị trạng thái 'Bot đang gõ...' (typing) trên Telegram trong lúc chờ AI suy nghĩ."""
    url = f"https://api.telegram.org/bot{token}/sendChatAction"
    payload = json.dumps({"chat_id": chat_id, "action": action}).encode("utf-8")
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
) -> None:
    """Chạy hội thoại AI với phiên DB độc lập để trả 200 OK tức thì cho Telegram Webhook."""
    from app.services.telegram_ai_service import handle_natural_telegram_conversation

    worker_db = SessionLocal()
    try:
        user_obj = worker_db.query(User).filter(User.id == user_id).first() if user_id else None
        result = handle_natural_telegram_conversation(
            db=worker_db,
            user=user_obj,
            chat_id=chat_id,
            user_text=user_text,
            update_id=update_id,
        )
        if not result:
            return
        chunks: List[str] = result.get("html_chunks") or []
        markup = result.get("reply_markup")
        for idx, chunk in enumerate(chunks):
            attach_markup = markup if idx == len(chunks) - 1 else None
            send_telegram_interactive_msg(token, chat_id, chunk, reply_markup=attach_markup)
    finally:
        worker_db.close()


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
        message_id = msg.get("message_id")

        # Tìm user tương ứng với chat_id
        setting = db.query(NotificationSetting).filter(
            NotificationSetting.telegram_chat_id == chat_id
        ).first()
        token = setting.telegram_bot_token if setting else None
        user_id = setting.user_id if setting else None

        if not token:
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
                    res_exec = execute_single_ai_action(db, user_obj, prop)
                    if res_exec:
                        executed.append(res_exec)
                chat_row.action_meta = json.dumps({"mode": "EXECUTED", "items": executed}, ensure_ascii=False)
                db.commit()
                summary_txt = "\n".join(f"✅ <code>{it['summary']}</code>" for it in executed) or "✅ Đã thực hiện xong!"
                answer_telegram_callback(token, cq_id, f"Tui đã ghi sổ cho {friendly_name} rồi nha!")
                undo_markup = {
                    "inline_keyboard": [
                        [{"text": "↩️ Hoàn tác thao tác vừa rồi", "callback_data": f"ai_undo_{chat_row.id}"}]
                    ]
                }
                edit_telegram_msg(token, chat_id, message_id, f"{base_html}\n\n{summary_txt}", reply_markup=undo_markup)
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
                living_jar.current_balance = round(float(living_jar.current_balance or 0) - amt, 0)
                living_jar.updated_at = vn_now()
                tx = JarTransaction(
                    jar_id=living_jar.id,
                    user_id=user_id,
                    amount=-amt,
                    transaction_type="EXPENSE",
                    category=cat_code,
                    description=f"Chi {cat_label} (Telegram)",
                    transaction_time=vn_now(),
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

    # 2. XỬ LÝ KHI NGƯỜI DÙNG NHẮN TIN VĂN BẢN (TEXT COMMANDS)
    if "message" in body:
        msg = body["message"]
        chat_id = str(msg.get("chat", {}).get("id", ""))
        text = msg.get("text", "").strip()

        setting = db.query(NotificationSetting).filter(
            NotificationSetting.telegram_chat_id == chat_id
        ).first()
        token = setting.telegram_bot_token if setting else None
        user_id = setting.user_id if setting else None

        if not token or not text:
            return {"ok": True}

        text_lower = text.lower()

        user_obj = db.query(User).filter(User.id == user_id).first() if user_id else None
        from app.services.telegram_ai_service import resolve_friendly_first_name
        friendly_name = resolve_friendly_first_name(user_obj)

        # Lệnh /start hoặc /help
        if text_lower in ["/start", "/help", "tro giup", "menu"]:
            help_msg = (
                f"👋 <b>Chào {friendly_name}! Tui là người bạn đồng hành AI của {friendly_name} trên Telegram đây!</b>\n\n"
                f"💬 <b>Nhắn tin tự nhiên với tui như một con AI:</b>\n"
                f"• Tâm sự chuyện học hành, hỏi bài tập, nhờ giải thích code/tiếng Anh\n"
                f"• Hỏi tự do: <i>\"Nay tui có môn gì trên Phenikaa?\"</i>, <i>\"Xếp lịch chạy xe tuần này sao cho hợp lý?\"</i>\n"
                f"• Kể chuyện hoặc nhờ ghi sổ: <i>\"Nay đi học mệt ghé ăn phở 45k\"</i>, <i>\"Tối nay nhắc tui làm ngữ pháp A1\"</i>\n\n"
                f"⚡ <b>Lệnh xem nhanh:</b>\n"
                f"• <code>/hu</code>: Xem số dư các hũ tài chính & mục tiêu\n"
                f"• <code>/lich</code>: Xem thời khóa biểu trường & ca chạy hôm nay\n"
                f"• <code>/clear</code>: Xóa lịch sử hội thoại cũ để đổi chủ đề mới"
            )
            send_telegram_interactive_msg(token, chat_id, help_msg)
            return {"ok": True}

        # Lệnh /clear hoặc /reset xóa ngữ cảnh hội thoại AI
        if text_lower in ["/clear", "/reset", "/new"]:
            db.query(TelegramChatMessage).filter(TelegramChatMessage.chat_id == chat_id).delete(synchronize_session=False)
            db.commit()
            send_telegram_interactive_msg(
                token,
                chat_id,
                f"🧹 Tui đã dọn sạch bộ nhớ cuộc trò chuyện cũ rồi nha <b>{friendly_name}</b>! Giờ mình bắt đầu chủ đề mới nào 😊",
            )
            return {"ok": True}

        # Lệnh /hu
        if text_lower in ["/hu", "hũ", "hu", "so du", "sodu"]:
            jars = db.query(FinancialJar).filter(
                FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None)
            ).order_by(FinancialJar.id.asc()).all()

            lines = ["🏺 <b>TÌNH HÌNH CÁC HŨ TÀI CHÍNH CỦA BẠN:</b>\n"]
            for j in jars:
                pct = min(100.0, round(j.current_balance / j.target_amount * 100, 1)) if j.target_amount > 0 else 0
                lines.append(f"{j.icon} <b>{j.name}</b>: <code>{int(j.current_balance):,.0f}đ</code> / {int(j.target_amount):,.0f}đ ({pct}%)")

            # Kế hoạch Tết
            plan = db.query(TetEarningPlan).filter(
                TetEarningPlan.user_id == user_id if user_id else TetEarningPlan.user_id.is_(None)
            ).first()
            if plan:
                today = vn_today()
                tet_date = plan.tet_date or datetime.date(2027, 2, 6)
                days_left = max(1, (tet_date - today).days)
                lines.append(f"\n🎯 <b>Còn {days_left} ngày đến Tết Nguyên Đán.</b>")
                lines.append(f"⏰ <b>Ca chạy cố định:</b> 10h - 14h (15h về nhà học tập)")

            send_telegram_interactive_msg(token, chat_id, "\n".join(lines))
            return {"ok": True}

        # Lệnh /lich
        if text_lower in ["/lich", "lich", "thoi khoa bieu", "tkb"]:
            today = vn_today()
            weekday_vn = today.weekday() + 2
            day_names = {2: "Thứ 2", 3: "Thứ 3", 4: "Thứ 4", 5: "Thứ 5", 6: "Thứ 6", 7: "Thứ 7", 8: "Chủ Nhật"}
            raw_classes = db.query(SchoolClassSchedule).filter(
                SchoolClassSchedule.user_id == user_id if user_id else SchoolClassSchedule.user_id.is_(None),
                SchoolClassSchedule.is_active == True,
            ).order_by(SchoolClassSchedule.start_time.asc()).all()
            classes = [c for c in raw_classes if is_class_scheduled_on_date(c, today)]

            att_rows = db.query(SchoolClassAttendance).filter(
                SchoolClassAttendance.user_id == user_id if user_id else SchoolClassAttendance.user_id.is_(None),
                SchoolClassAttendance.class_date == today,
            ).all()
            att_map = {a.schedule_id: a for a in att_rows}

            plan = db.query(TetEarningPlan).filter(
                TetEarningPlan.user_id == user_id if user_id else TetEarningPlan.user_id.is_(None)
            ).first()
            s_name = getattr(plan, "shift_name", "Ca làm việc") if plan else "Ca làm việc"
            s_start = getattr(plan, "daily_shift_start", "10:00") if plan else "10:00"
            s_end = getattr(plan, "daily_shift_end", "14:00") if plan else "14:00"
            s_home = getattr(plan, "home_arrival_time", "15:00") if plan else "15:00"
            s_skill = getattr(plan, "primary_skill_focus", "Phát triển bản thân") if plan else "Phát triển bản thân"
            s_enabled = getattr(plan, "shift_enabled", False) if plan else False

            lines = [f"📅 <b>LỊCH TRÌNH HÔM NAY ({day_names.get(weekday_vn, '')} - {today.strftime('%d/%m')}):</b>\n"]
            if classes:
                sc_name = getattr(classes[0], "school_name", None) or "Trường học"
                lines.append(f"🎓 <b>Lịch học ({sc_name}):</b>")
                for c in classes:
                    att = att_map.get(c.id)
                    badge = "✅" if att and att.status == "attended" else ("🚫 Nghỉ" if att and att.status == "cancelled" else "⏳")
                    eff_room = (att.override_room if att and att.override_room else c.room) or "N/A"
                    eff_time = (att.override_time if att and att.override_time else f"{c.start_time} - {c.end_time}")
                    lines.append(f"  {badge} <b>{eff_time}</b>: {c.course_name} (Phòng: {eff_room})")
            else:
                lines.append("🎓 Hôm nay không có lịch học trường.")

            today_gig_shifts = db.query(GigShiftPlan).filter(
                GigShiftPlan.user_id == user_id if user_id else GigShiftPlan.user_id.is_(None),
                GigShiftPlan.shift_date == today,
                GigShiftPlan.status != "skipped",
            ).order_by(GigShiftPlan.start_time.asc()).all()

            if today_gig_shifts:
                lines.append("\n🛵 <b>Ca chạy mục tiêu hôm nay:</b>")
                for gs in today_gig_shifts:
                    t_str = f" — Chỉ tiêu {int(gs.target_amount):,.0f}đ" if (gs.target_amount and gs.target_amount > 0) else ""
                    st_icon = "✅" if gs.status in ("completed", "spent") else "⏳"
                    lines.append(f"  {st_icon} <b>{gs.start_time} - {gs.end_time}:</b> {gs.icon or '🛵'} {gs.title}{t_str}")
            elif s_enabled:
                lines.append(f"\n🛵 <b>{s_start} - {s_end}:</b> {s_name}")
                lines.append(f"🏠 <b>{s_end} - {s_home}:</b> Về nhà, ăn uống & nghỉ ngơi")
            lines.append(f"💻 <b>Khung học tập trung:</b> {s_skill}")
            lines.append("📚 <b>19:30 - 22:30:</b> Ôn tập kiến thức & làm Deadline")

            send_telegram_interactive_msg(token, chat_id, "\n".join(lines))
            return {"ok": True}

        # Lệnh gõ tắt nhanh chi tiêu ở đầu câu: e.g. "chi 50k an trua", "tieu 40k xang"
        match_chi = re.match(r"^(?:chi|tieu)\s+(\d+)(?:k|000)?(?:\s+(.*))?$", text_lower)
        if match_chi:
            val_num = int(match_chi.group(1))
            amt = val_num * 1000 if ("k" in text_lower or val_num < 1000) else val_num
            desc = match_chi.group(2) or "Chi tiêu nhanh"

            living_jar = db.query(FinancialJar).filter(
                FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None),
                FinancialJar.jar_type == "LIVING",
            ).first()

            if living_jar:
                living_jar.current_balance = round(float(living_jar.current_balance or 0) - amt, 0)
                living_jar.updated_at = vn_now()
                db.add(JarTransaction(
                    jar_id=living_jar.id, user_id=user_id, amount=-amt,
                    transaction_type="EXPENSE", category="khac",
                    description=desc.capitalize(), transaction_time=vn_now(),
                ))
                db.commit()
                send_telegram_interactive_msg(
                    token, chat_id,
                    f"✅ <b>Đã trừ {amt:,.0f}đ từ {living_jar.name}!</b>\n"
                    f"Nội dung: {desc.capitalize()}\n"
                    f"Số dư còn lại: <code>{int(living_jar.current_balance):,.0f}đ</code>."
                )
                return {"ok": True}

        # Lệnh gõ tắt nhanh nạp ca chạy ở đầu câu: e.g. "chay duoc 260k", "kiem duoc 270k"
        match_chay = re.match(r"^(?:chay|kiem)\s+(?:duoc\s+)?(\d+)(?:k|000)?$", text_lower)
        if match_chay:
            val_num = int(match_chay.group(1))
            amt = val_num * 1000 if ("k" in text_lower or val_num < 1000) else val_num
            notify_gig_income_detected(db, user_id, amt, "Tin nhắn báo từ người dùng")
            return {"ok": True}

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
            )
        else:
            _run_ai_conversation_worker(user_id, token, chat_id, text, update_id)
        return {"ok": True}

    return {"ok": True}


def get_telegram_webhook_info_raw(token: str) -> Dict[str, Any]:
    api_url = f"https://api.telegram.org/bot{token.strip()}/getWebhookInfo"
    req = urllib.request.Request(api_url)
    with urllib.request.urlopen(req, timeout=8) as response:
        return json.loads(response.read().decode("utf-8"))


def register_telegram_webhook_for_token(token: str, public_url: Optional[str] = None) -> Dict[str, Any]:
    clean_token = token.strip()
    resolved_base = (
        (public_url or "").strip()
        or (os.getenv("RENDER_EXTERNAL_URL") or "").strip()
        or (os.getenv("BACKEND_PUBLIC_URL") or "").strip()
        or DEFAULT_CLOUD_BACKEND_URL
    ).rstrip("/")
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
