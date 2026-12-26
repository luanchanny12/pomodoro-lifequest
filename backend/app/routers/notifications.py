import datetime
from datetime import date
import json
import os
import hmac
import threading
from typing import Optional
import urllib.request
import urllib.parse
from fastapi import APIRouter, Depends, HTTPException, Header, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import NotificationSetting, DailyMatrixTask, StudySessionLog, StudyGoal, SchoolClassSchedule, SchoolClassAttendance, TetEarningPlan, GigShiftPlan
from app.models_auth import User
from app.routers.auth import get_current_user_optional, get_current_user
from app.routers.focus.common import get_active_deduped_q1_tasks, _normalize_task_title
from app.services.phenikaa_sync import is_class_scheduled_on_date
from app.schemas import (
    NotificationSettingsResponse,
    NotificationSettingsUpdate,
    TelegramTestRequest,
    TelegramSummaryTestRequest,
    WindowsToastRequest,
)

router = APIRouter(prefix="/api/notifications", tags=["Notification Engine & Telegram"])


# Tránh 2 luồng (scheduler nền + API ping) gửi trùng cùng lúc
_send_lock = threading.Lock()

# Nếu server ngủ/restart đúng phút hẹn, vẫn gửi bù trong vòng 90 phút.
REMINDER_WINDOW_MINUTES = 90
VN_TZ = datetime.timezone(datetime.timedelta(hours=7))


def _vn_now() -> datetime.datetime:
    return datetime.datetime.now(VN_TZ)


def _vn_today() -> date:
    return _vn_now().date()


class _DeadlineEntry:
    def __init__(self, title: str, target_date: date, source: str = "goal", notes: Optional[str] = None):
        self.title = title
        self.target_date = target_date
        self.source = source
        self.notes = notes


def _format_entry_title(entry) -> str:
    title = getattr(entry, "title", "")
    raw_notes = getattr(entry, "notes", None)
    if not isinstance(raw_notes, str):
        return str(title)
    short_note = raw_notes.replace("\n", " ").strip()
    if not short_note:
        return str(title)
    if len(short_note) > 45:
        short_note = short_note[:42] + "..."
    return f"{title} ({short_note})"


def _format_deadline_badge(target_date: Optional[date], ref_date: date) -> str:
    if not target_date:
        return "📌 [Deadline]"
    days = (target_date - ref_date).days
    if days < 0:
        return f"🔥 [Quá hạn {abs(days)}d]"
    if days == 0:
        return "⚠️ [Hôm nay]"
    if days == 1:
        return f"⏳ [Ngày mai - {target_date.strftime('%d/%m')}]"
    return f"🗓️ [Còn {days} ngày - {target_date.strftime('%d/%m')}]"


def _query_user_deadlines(db: Session, user_id: Optional[int], today_vn: date) -> list:
    if not user_id:
        return []
    entries = []
    goals = (
        db.query(StudyGoal)
        .filter(
            StudyGoal.user_id == user_id,
            StudyGoal.target_date.isnot(None),
            StudyGoal.is_completed == False,
        )
        .order_by(StudyGoal.target_date.asc())
        .all()
    )
    for g in goals:
        entries.append(_DeadlineEntry(title=g.title, target_date=g.target_date, source="goal", notes=g.notes))

    min_date = today_vn - datetime.timedelta(days=3)
    max_date = today_vn + datetime.timedelta(days=3)
    # Lọc ĐÚNG Ô 1 (Làm ngay: Quan trọng & Khẩn cấp), đã khử trùng bản sao rollover & việc đã hoàn thành sau đó
    matrix_tasks = get_active_deduped_q1_tasks(
        db,
        user_id,
        min_date=min_date,
        max_date=max_date,
    )
    for t in matrix_tasks:
        entries.append(_DeadlineEntry(title=t.title, target_date=t.date, source="matrix", notes=t.description))

    entries.sort(key=lambda item: (item.target_date, 0 if item.source == "goal" else 1))
    return entries


def _deduplicate_daily_tasks(raw_tasks: list) -> list:
    """
    Khử trùng danh sách việc trong ngày theo tiêu đề chuẩn hóa:
    nếu một việc đã có bản ghi hoàn thành hôm nay thì loại bỏ mọi bản sao chưa hoàn thành trùng tên.
    """
    completed_norms = {
        _normalize_task_title(getattr(t, "title", ""))
        for t in raw_tasks
        if getattr(t, "is_completed", False) and _normalize_task_title(getattr(t, "title", ""))
    }
    seen_norms = set()
    deduped = []
    # Ưu tiên giữ bản đã hoàn thành trước để tính % tiến độ chính xác
    ordered = sorted(raw_tasks, key=lambda item: (0 if getattr(item, "is_completed", False) else 1, getattr(item, "id", 0) or 0))
    for t in ordered:
        norm = _normalize_task_title(getattr(t, "title", ""))
        if not norm:
            continue
        if norm in seen_norms:
            continue
        if not getattr(t, "is_completed", False) and norm in completed_norms:
            continue
        seen_norms.add(norm)
        deduped.append(t)
    deduped.sort(key=lambda item: (getattr(item, "quadrant", 2) or 2, getattr(item, "order_index", 0) or 0, getattr(item, "id", 0) or 0))
    return deduped


def parse_telegram_channel_routes(setting: Optional[NotificationSetting]) -> dict:
    """Đọc JSON cấu hình định tuyến Telegram Topics / Nhóm riêng từ NotificationSetting."""
    if not setting:
        return {}
    raw = (getattr(setting, "telegram_channel_routes", None) or "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def resolve_telegram_route(setting: Optional[NotificationSetting], route_key: str) -> tuple:
    """
    Trả về `(target_chat_id, target_thread_id)` cho luồng `route_key` (`lich` | `taichinh` | `tamsu` | `pomo`).
    Nếu chưa gắn phòng riêng -> tự động fallback về `(setting.telegram_chat_id, None)`.
    """
    default_chat = (getattr(setting, "telegram_chat_id", None) or "").strip() if setting else ""
    routes = parse_telegram_channel_routes(setting)
    entry = routes.get((route_key or "").strip().lower())
    if isinstance(entry, dict) and entry.get("chat_id"):
        cid = str(entry["chat_id"]).strip()
        tid_raw = entry.get("thread_id")
        try:
            tid = int(tid_raw) if tid_raw is not None and str(tid_raw).strip() != "" else None
        except Exception:
            tid = None
        return cid, tid
    return default_chat, None


def send_telegram_msg(
    token: str,
    chat_id: str,
    message: str,
    reply_markup: Optional[dict] = None,
    message_thread_id: Optional[int] = None,
) -> dict:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body: dict = {"chat_id": chat_id, "text": message, "parse_mode": "HTML"}
    if message_thread_id is not None:
        body["message_thread_id"] = int(message_thread_id)
    if reply_markup:
        body["reply_markup"] = reply_markup
    payload = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        res_body = response.read().decode("utf-8")
        return json.loads(res_body)


def _get_today_school_classes(db: Session, user_id: Optional[int], today_vn: date):
    """Lấy danh sách môn học hôm nay kèm bản ghi điểm danh/ghi đè phòng giờ."""
    if not user_id:
        return []
    raw_classes = db.query(SchoolClassSchedule).filter(
        SchoolClassSchedule.user_id == user_id,
        SchoolClassSchedule.is_active == True,
    ).order_by(SchoolClassSchedule.start_time.asc()).all()

    semester_start_date = date(2026, 11, 30)
    classes = [
        c for c in raw_classes
        if is_class_scheduled_on_date(c, today_vn)
        and (getattr(c, "start_date", None) is not None or today_vn >= semester_start_date)
    ]
    if not classes:
        return []

    att_rows = db.query(SchoolClassAttendance).filter(
        SchoolClassAttendance.user_id == user_id,
        SchoolClassAttendance.class_date == today_vn,
    ).all()
    att_map = {a.schedule_id: a for a in att_rows}
    results = []
    for c in classes:
        att = att_map.get(c.id)
        eff_room = (att.override_room if att and att.override_room else c.room) or "Chưa rõ"
        eff_time = (att.override_time if att and att.override_time else f"{c.start_time} - {c.end_time}")
        results.append((c, att, eff_time, eff_room))
    return results


def _build_school_daily_message(
    db: Session,
    user_id: Optional[int],
    display_name: str,
    today_vn: date,
    app_url: str = "https://pomodoro-lifequest.vercel.app",
):
    """Soạn tin nhắn tổng hợp Lịch Học Phenikaa hôm nay cho Telegram."""
    weekday_vn = today_vn.weekday() + 2
    day_names = {2: "Thứ Hai", 3: "Thứ Ba", 4: "Thứ Tư", 5: "Thứ Năm", 6: "Thứ Sáu", 7: "Thứ Bảy", 8: "Chủ Nhật"}
    day_name_str = day_names.get(weekday_vn, "Hôm nay")
    date_display_str = today_vn.strftime("%d/%m/%Y")

    rows = _get_today_school_classes(db, user_id, today_vn)
    active_rows = [(c, att, eff_time, eff_room) for c, att, eff_time, eff_room in rows if not (att and att.status == "cancelled")]

    plan = db.query(TetEarningPlan).filter(
        TetEarningPlan.user_id == user_id,
        TetEarningPlan.is_active == True,
    ).first() if user_id else None

    lines = [
        "🏛️ <b>LỊCH HỌC TRƯỜNG PHENIKAA HÔM NAY</b>",
        f"📅 <i>{day_name_str}, ngày {date_display_str}</i>\n",
        f"Chào <b>{display_name}</b>!",
    ]

    if active_rows:
        lines.append(f"Hôm nay bạn có <b>{len(active_rows)} môn học/tiết học</b> trên trường:")
        for idx, (c, att, eff_time, eff_room) in enumerate(active_rows, 1):
            status_tag = " ✅ <i>(Đã đi học)</i>" if att and att.status == "attended" else ""
            room_str = f" | 📍 Phòng: <code>{eff_room}</code>" if eff_room else ""
            lecturer_str = f" | GV: {c.lecturer}" if c.lecturer else ""
            lines.append(
                f"<b>{idx}. {c.course_name}</b>{status_tag}\n"
                f"   ⏰ <b>{eff_time}</b>{room_str}{lecturer_str}"
            )
    else:
        lines.append("🎉 Hôm nay bạn <b>không có tiết học nào</b> trên trường Đại học Phenikaa!")

    today_gig_shifts = (
        db.query(GigShiftPlan)
        .filter(
            GigShiftPlan.user_id == user_id,
            GigShiftPlan.shift_date == today_vn,
            GigShiftPlan.status != "skipped",
        )
        .order_by(GigShiftPlan.start_time.asc())
        .all()
    ) if user_id else []

    if today_gig_shifts:
        lines.append("\n🛵 <b>Ca chạy mục tiêu hôm nay:</b>")
        for gs in today_gig_shifts:
            target_part = f" — Chỉ tiêu: <b>{int(gs.target_amount):,.0f}đ</b>" if (gs.target_amount and gs.target_amount > 0) else ""
            done_part = " ✅" if gs.status in ("completed", "spent") else ""
            lines.append(f"   • {gs.icon or '🛵'} <b>{gs.start_time} - {gs.end_time}:</b> {gs.title}{target_part}{done_part}")
    elif plan and getattr(plan, "shift_enabled", False):
        s_name = getattr(plan, "shift_name", "Ca làm việc") or "Ca làm việc"
        s_start = getattr(plan, "daily_shift_start", "10:00")
        s_end = getattr(plan, "daily_shift_end", "14:00")
        lines.append(f"\n🛵 <b>Ca kiếm tiền hôm nay:</b> {s_start} - {s_end} ({s_name})")

    lines.append("\n💡 <i>Hệ thống sẽ nhắc lại trước mỗi tiết 60 phút. Đến lớp nhớ tick điểm danh nhé! 🚀</i>")
    lines.append(f"👉 <a href='{app_url}'>Mở Thời Khóa Biểu & Điểm Danh</a>")
    return "\n".join(lines), len(active_rows)


def _parse_hhmm(value, fallback: str):
    for raw in (value, fallback):
        try:
            hour, minute = str(raw).strip().split(":")[:2]
            hour, minute = int(hour), int(minute)
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                return hour, minute
        except (TypeError, ValueError):
            continue
    return 8, 0


def _is_due(now_vn: datetime.datetime, target_hhmm: str, last_sent_date, today_str: str) -> bool:
    if last_sent_date == today_str:
        return False
    hour, minute = _parse_hhmm(target_hhmm, "00:00")
    scheduled = now_vn.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return scheduled <= now_vn < scheduled + datetime.timedelta(minutes=REMINDER_WINDOW_MINUTES)


def _is_interval_due(
    now_vn: datetime.datetime,
    setting: NotificationSetting,
    uncompleted_count: int,
    urgent_deadlines_count: int = 0,
) -> bool:
    interval_hours = getattr(setting, "telegram_interval_hours", 0) or 0
    if interval_hours <= 0:
        return False
    # Nhắc nhở khi còn công việc chưa hoàn thành hoặc còn deadline gấp (<= 1 ngày)
    if (uncompleted_count + urgent_deadlines_count) <= 0:
        return False
    # Giới hạn khung giờ hoạt động (08:00 đến 22:00) tránh làm phiền ban đêm
    if now_vn.hour < 8 or now_vn.hour >= 22:
        return False

    last_sent = getattr(setting, "last_interval_sent_at", None)
    if not last_sent:
        # Chưa từng gửi nhắc định kỳ: kiểm tra xem đã qua giờ sáng ít nhất interval_hours chưa
        morning_hour, morning_minute = _parse_hhmm(setting.morning_reminder_time, "08:00")
        morning_dt = now_vn.replace(hour=morning_hour, minute=morning_minute, second=0, microsecond=0)
        return now_vn >= morning_dt + datetime.timedelta(hours=interval_hours)

    if last_sent.tzinfo is None:
        last_sent_vn = last_sent.replace(tzinfo=datetime.timezone.utc).astimezone(
            datetime.timezone(datetime.timedelta(hours=7))
        )
    else:
        last_sent_vn = last_sent.astimezone(datetime.timezone(datetime.timedelta(hours=7)))

    delta_seconds = (now_vn - last_sent_vn).total_seconds()
    # Biên độ dung sai 60 giây
    return delta_seconds >= (interval_hours * 3600 - 60)


def _is_deadline_nudge_due(
    now_vn: datetime.datetime,
    setting: NotificationSetting,
    has_urgent_deadlines: bool,
    today_str: str,
) -> bool:
    enabled = getattr(setting, "telegram_deadline_reminder_enabled", True)
    if enabled is False:
        return False
    if not has_urgent_deadlines:
        return False
    return _is_due(now_vn, "15:00", getattr(setting, "last_deadline_nudge_date", None), today_str)


def format_telegram_task_message(
    display_name: str,
    app_url: str,
    tasks: list,
    today_hours: float,
    mode: str,
    date_str: str,
    include_task_details: bool = True,
    deadlines: Optional[list] = None,
    today_vn: Optional[date] = None,
) -> str:
    ref_date = today_vn or _vn_today()
    completed = [t for t in tasks if getattr(t, "is_completed", False)]
    uncompleted = [t for t in tasks if not getattr(t, "is_completed", False)]
    total_tasks = len(tasks)

    if mode == "morning":
        lines = [
            "🌅 <b>[Pomodoro LifeQuest] Khởi Động Ngày Mới!</b>",
            f"Xin chào <b>{display_name}</b>, chúc bạn một ngày mới tràn đầy năng lượng! ✨",
            "",
        ]
        if include_task_details and total_tasks > 0:
            lines.append(f"📋 <b>CÔNG VIỆC HÔM NAY ({date_str}):</b>")
            q1_tasks = [t for t in uncompleted if getattr(t, "quadrant", 2) == 1]
            q2_tasks = [t for t in uncompleted if getattr(t, "quadrant", 2) == 2]
            other_tasks = [t for t in uncompleted if getattr(t, "quadrant", 2) in (3, 4)]

            if q1_tasks:
                lines.append("🔥 <b>Ô 1 (Làm Ngay - Quan trọng & Khẩn):</b>")
                for t in q1_tasks[:5]:
                    lines.append(f"  ▫️ {t.title}")
            if q2_tasks:
                lines.append("⭐ <b>Ô 2 (Mục Tiêu Lớn - Dài hạn):</b>")
                for t in q2_tasks[:5]:
                    lines.append(f"  ▫️ {t.title}")
            if other_tasks:
                lines.append("⚡ <b>Ô 3 & 4 (Khác):</b>")
                for t in other_tasks[:3]:
                    lines.append(f"  ▫️ {t.title}")

            lines.append("")
            lines.append(f"💡 <i>Mục tiêu hôm nay: {total_tasks} việc. Hãy bắt đầu ngay với việc Ô 1 nhé!</i>")
        else:
            lines.append("✨ <b>Hôm nay bạn chưa lên lịch Ma Trận 4 Ô!</b>")
            lines.append("Hãy dành 3 phút mở app lên lịch để có ngày làm việc thật năng suất và rõ ràng nhé!")
        
        if deadlines:
            lines.append("")
            lines.append("🚨 <b>DEADLINE CẦN CHÚ Ý:</b>")
            for d in deadlines[:4]:
                d_date = getattr(d, "target_date", None)
                badge = _format_deadline_badge(d_date, ref_date)
                lines.append(f"  ▫️ {badge} {_format_entry_title(d)}")

        lines.append("")
        lines.append(f"👉 <a href='{app_url}'>Mở Focus Hub & Bắt đầu Pomodoro</a>")
        return "\n".join(lines)

    elif mode == "evening":
        percent = int((len(completed) / total_tasks * 100)) if total_tasks > 0 else 0
        lines = [
            f"🌙 <b>[Pomodoro LifeQuest] Tổng Kết Ngày ({date_str})</b>",
            f"Chào <b>{display_name}</b>, cùng nhìn lại thành quả hôm nay nhé:",
            "",
            f"📊 <b>Tiến độ: {len(completed)}/{total_tasks} việc ({percent}%)</b> | ⏱️ <b>{today_hours}h Focus</b>",
            "",
        ]

        if include_task_details:
            if completed:
                lines.append("✅ <b>CÔNG VIỆC ĐÃ HOÀN THÀNH:</b>")
                for t in completed[:6]:
                    lines.append(f"  ✔ {t.title}")
                lines.append("")

            if uncompleted:
                lines.append("⏳ <b>CÔNG VIỆC CHƯA HOÀN THÀNH:</b>")
                for t in uncompleted[:6]:
                    q_label = f" (Ô {t.quadrant})" if getattr(t, "quadrant", None) else ""
                    lines.append(f"  ▫️ {t.title}{q_label}")
                lines.append("")

        if total_tasks > 0 and len(uncompleted) == 0:
            lines.append("🎉 <i>Xuất sắc! Bạn đã hoàn thành trọn vẹn 100% mục tiêu hôm nay! Hãy nghỉ ngơi thật ngon nhé!</i>")
        elif total_tasks > 0:
            lines.append("💡 <i>Đừng lo nếu chưa xong hết! Hãy nghỉ ngơi và chuyển giao sang ngày mai để tiếp tục chinh phục nhé!</i>")
        else:
            lines.append("📝 <i>Hãy dành 3 phút lên trước Ma Trận 4 Ô cho ngày mai để sáng dậy có lộ trình rõ ràng nhé!</i>")

        if deadlines:
            lines.append("")
            lines.append("🚨 <b>HẠN CHÓT SẮP ĐẾN (CHUẨN BỊ):</b>")
            for d in deadlines[:4]:
                d_date = getattr(d, "target_date", None)
                badge = _format_deadline_badge(d_date, ref_date)
                lines.append(f"  ▫️ {badge} {_format_entry_title(d)}")

        lines.append("")
        lines.append(f"👉 <a href='{app_url}'>Mở ứng dụng tổng kết & lên lịch ngày mai</a>")
        return "\n".join(lines)

    elif mode == "interval":
        if len(uncompleted) > 0:
            header_line = f"<b>{display_name}</b> ơi, bạn vẫn còn <b>{len(uncompleted)} công việc</b> chưa hoàn thành hôm nay:"
        else:
            header_line = f"<b>{display_name}</b> ơi, bạn đang có <b>Deadline gấp</b> sắp đến hạn cần chú ý:"

        lines = [
            "⏰ <b>[Pomodoro LifeQuest] Nhắc Nhở Công Việc Đang Chờ!</b>",
            header_line,
            "",
        ]
        q1_tasks = [t for t in uncompleted if getattr(t, "quadrant", 2) == 1]
        q2_tasks = [t for t in uncompleted if getattr(t, "quadrant", 2) == 2]

        if q1_tasks:
            lines.append("🔥 <b>Việc ưu tiên cần làm ngay:</b>")
            for t in q1_tasks[:3]:
                lines.append(f"  ▫️ {t.title}")
        if q2_tasks:
            lines.append("⭐ <b>Mục tiêu dài hạn:</b>")
            for t in q2_tasks[:3]:
                lines.append(f"  ▫️ {t.title}")
        if not q1_tasks and not q2_tasks:
            for t in uncompleted[:4]:
                lines.append(f"  ▫️ {t.title}")

        if deadlines:
            urgent_deadlines = [
                d for d in deadlines
                if getattr(d, "target_date", None) and (d.target_date - ref_date).days <= 1
            ]
            if urgent_deadlines:
                lines.append("")
                lines.append("🚨 <b>DEADLINE GẤP CẦN XỬ LÝ:</b>")
                for d in urgent_deadlines[:3]:
                    badge = _format_deadline_badge(d.target_date, ref_date)
                    lines.append(f"  ▫️ {badge} {_format_entry_title(d)}")

        lines.append("")
        lines.append("⏱️ Hãy bật ngay 1 phiên Pomodoro 25 phút để dứt điểm việc này thôi nào! Cố lên nhé! 💪")
        lines.append("")
        lines.append(f"👉 <a href='{app_url}'>Bấm vào đây để vào phiên Focus ngay</a>")
        return "\n".join(lines)

    elif mode == "deadline_nudge":
        lines = [
            "🚨 <b>[Pomodoro LifeQuest] Nhắc Nhở Quên Deadline!</b>",
            f"<b>{display_name}</b> ơi, kiểm tra gấp các hạn chót đang chờ xử lý ({date_str}):",
            "",
        ]
        if deadlines:
            for d in deadlines[:8]:
                d_date = getattr(d, "target_date", None)
                badge = _format_deadline_badge(d_date, ref_date)
                source_tag = " [Việc]" if getattr(d, "source", None) == "matrix" else ""
                lines.append(f"  ▫️ {badge} {_format_entry_title(d)}{source_tag}")
        else:
            lines.append("✨ Hiện không có deadline nào bị sót! Tiếp tục giữ vững phong độ nhé! 💪")

        lines.append("")
        lines.append("⏱️ Hãy mở app ngay để hoàn thành hoặc gia hạn trước khi trễ hạn nhé!")
        lines.append("")
        lines.append(f"👉 <a href='{app_url}'>Mở Lịch Deadline & Tập Trung Ngay</a>")
        return "\n".join(lines)

    return ""


def check_and_send_scheduled_reminders(db: Session, force: bool = False) -> dict:
    with _send_lock:
        return _check_and_send_scheduled_reminders_locked(db, force)


def _check_and_send_scheduled_reminders_locked(db: Session, force: bool = False) -> dict:
    settings = db.query(NotificationSetting).filter(
        NotificationSetting.telegram_enabled == True,
        NotificationSetting.telegram_bot_token.isnot(None),
        NotificationSetting.telegram_chat_id.isnot(None),
    ).all()
    if not settings:
        return {"status": "skipped", "reason": "Không có tài khoản nào bật Telegram nhắc nhở"}

    tz_vn = datetime.timezone(datetime.timedelta(hours=7))
    now_vn = datetime.datetime.now(tz_vn)
    today_vn = now_vn.date()
    today_str = now_vn.strftime("%Y-%m-%d")
    date_display_str = now_vn.strftime("%d/%m/%Y")
    current_time_str = now_vn.strftime("%H:%M")

    sent_any = False
    details = []

    for setting in settings:
        bot_token = (setting.telegram_bot_token or "").strip()
        chat_id = (setting.telegram_chat_id or "").strip()
        if not bot_token or not chat_id:
            continue
        alert_chat_id, alert_thread_id = resolve_telegram_route(setting, "lich")

        app_url = (setting.app_public_url or os.getenv("APP_PUBLIC_URL") or "https://pomodoro-lifequest.vercel.app").rstrip("/")
        morning_time = setting.morning_reminder_time or "08:00"
        evening_time = setting.evening_reminder_time or "21:30"
        include_details = getattr(setting, "telegram_task_reminder_enabled", True)
        if include_details is None:
            include_details = True

        # Lấy danh sách nhiệm vụ hôm nay và giờ học của user
        tasks = []
        today_hours = 0.0
        deadlines = []
        display_name = "Bạn"

        if setting.user_id:
            user_record = db.query(User).filter(User.id == setting.user_id).first()
            if user_record and user_record.display_name:
                display_name = user_record.display_name

            raw_tasks = (
                db.query(DailyMatrixTask)
                .filter(DailyMatrixTask.user_id == setting.user_id, DailyMatrixTask.date == today_vn)
                .order_by(DailyMatrixTask.quadrant.asc(), DailyMatrixTask.order_index.asc())
                .all()
            )
            tasks = _deduplicate_daily_tasks(raw_tasks)

            sessions = (
                db.query(StudySessionLog)
                .filter(StudySessionLog.user_id == setting.user_id, StudySessionLog.session_date == today_vn)
                .all()
            )
            today_hours = round(sum(s.duration_hours for s in sessions), 1)
            deadlines = _query_user_deadlines(db, setting.user_id, today_vn)

        # Chỉ đếm việc quan trọng (Ô 1 & Ô 2) chưa hoàn thành khi xét nhắc nhở định kỳ tránh spam vì ghi chú Ô 3/4
        priority_uncompleted_count = len([
            t for t in tasks
            if not getattr(t, "is_completed", False) and getattr(t, "quadrant", 2) in (1, 2)
        ])
        urgent_deadlines = [
            d for d in deadlines
            if getattr(d, "target_date", None) and (d.target_date - today_vn).days <= 1
        ]
        critical_deadlines = [
            d for d in deadlines
            if getattr(d, "target_date", None) and (d.target_date - today_vn).days <= 0
        ]

        # 1. Check Morning
        morning_due = _is_due(now_vn, morning_time, setting.last_morning_sent_date, today_str)
        if force or morning_due:
            msg = format_telegram_task_message(
                display_name=display_name,
                app_url=app_url,
                tasks=tasks,
                today_hours=today_hours,
                mode="morning",
                date_str=date_display_str,
                include_task_details=include_details,
                deadlines=deadlines,
                today_vn=today_vn,
            )
            if setting.user_id:
                try:
                    from app.models import MonthlyFixedBill
                    from app.routers.focus.finance_jars import format_monthly_fixed_bill

                    raw_fbs = (
                        db.query(MonthlyFixedBill)
                        .filter(
                            MonthlyFixedBill.user_id == setting.user_id,
                            MonthlyFixedBill.is_active == True,
                            MonthlyFixedBill.auto_remind == True,
                        )
                        .all()
                    )
                    due_soon_lines = []
                    for r_fb in raw_fbs:
                        fb_st = format_monthly_fixed_bill(r_fb, ref_date=today_vn)
                        if (not fb_st.is_paid_this_month and fb_st.days_until_due <= 2) or (0 <= fb_st.days_until_due <= 2):
                            d_tag = "HÔM NAY" if fb_st.days_until_due == 0 else (
                                f"còn {fb_st.days_until_due} ngày ({fb_st.next_due_date[8:10]}/{fb_st.next_due_date[5:7]})"
                                if fb_st.days_until_due > 0
                                else f"quá hạn {abs(fb_st.days_until_due)} ngày"
                            )
                            res_tag = (
                                f"đã giữ sẵn đủ {int(fb_st.reserved_amount):,}đ ✅"
                                if fb_st.remaining_to_reserve <= 0
                                else f"đang giữ {int(fb_st.reserved_amount):,}đ, còn thiếu {int(fb_st.remaining_to_reserve):,}đ"
                            )
                            due_soon_lines.append(
                                f"  • {fb_st.icon} <b>{fb_st.title}</b> (<code>{int(fb_st.monthly_amount):,}đ</code>) — Hạn: <b>{d_tag}</b> ({res_tag})"
                            )
                    if due_soon_lines:
                        msg += "\n\n📌 <b>SẮP ĐẾN HẠN PHÍ CỐ ĐỊNH HẰNG THÁNG:</b>\n" + "\n".join(due_soon_lines)
                except Exception:
                    pass
            try:
                send_telegram_msg(bot_token, alert_chat_id, msg, message_thread_id=alert_thread_id)
                if morning_due:
                    setting.last_morning_sent_date = today_str
                    db.commit()
                sent_any = True
                details.append(f"Đã gửi thông báo sáng tới Chat ID {chat_id[:4]}***")
            except Exception as e:
                db.rollback()
                details.append(f"Lỗi gửi sáng (Chat ID {chat_id[:4]}***): {str(e)}")

        # 2. Check Evening (Tích hợp Số Tiền Hiện Có, Thu/Chi hôm nay & Nút 1 chạm Dời việc sang mai / Đánh dấu xong hết)
        evening_due = _is_due(now_vn, evening_time, setting.last_evening_sent_date, today_str)
        if force or evening_due:
            msg = format_telegram_task_message(
                display_name=display_name,
                app_url=app_url,
                tasks=tasks,
                today_hours=today_hours,
                mode="evening",
                date_str=date_display_str,
                include_task_details=include_details,
                deadlines=deadlines,
                today_vn=today_vn,
            )
            ev_kb = None
            if setting.user_id:
                try:
                    from app.models import FinancialJar, JarTransaction
                    living_j = (
                        db.query(FinancialJar)
                        .filter(FinancialJar.user_id == setting.user_id, FinancialJar.jar_type == "LIVING")
                        .first()
                    )
                    start_t = datetime.datetime.combine(today_vn, datetime.time.min)
                    day_txs = (
                        db.query(JarTransaction)
                        .filter(JarTransaction.user_id == setting.user_id, JarTransaction.transaction_time >= start_t)
                        .all()
                    )
                    inc_v = int(sum(float(x.amount or 0) for x in day_txs if (x.amount or 0) > 0 and x.transaction_type in ("INCOME", "INCOME_GIG")))
                    exp_v = int(sum(abs(float(x.amount or 0)) for x in day_txs if (x.amount or 0) < 0 and x.transaction_type == "EXPENSE"))
                    bal_v = int(round(float(living_j.current_balance or 0), 0)) if living_j else 0
                    msg += (
                        f"\n\n💰 <b>Ví hiện có:</b> <code>{bal_v:,}đ</code> "
                        f"(Thu <code>+{inc_v:,}đ</code> | Chi <code>-{exp_v:,}đ</code>)"
                    )
                except Exception:
                    pass
                uncompleted_today = [t for t in tasks if not getattr(t, "is_completed", False)]
                if uncompleted_today:
                    ev_kb = {
                        "inline_keyboard": [
                            [{"text": f"➡️ Dời {len(uncompleted_today)} việc chưa xong sang mai", "callback_data": f"ev_rollover_{today_str}"}],
                            [{"text": "✅ Đánh dấu đã xong hết hôm nay", "callback_data": f"ev_doneall_{today_str}"}],
                        ]
                    }
            try:
                if ev_kb:
                    send_telegram_msg(bot_token, alert_chat_id, msg, reply_markup=ev_kb, message_thread_id=alert_thread_id)
                else:
                    send_telegram_msg(bot_token, alert_chat_id, msg, message_thread_id=alert_thread_id)
                if evening_due:
                    setting.last_evening_sent_date = today_str
                    db.commit()
                sent_any = True
                details.append(f"Đã gửi thông báo tối tới Chat ID {chat_id[:4]}***")
            except Exception as e:
                db.rollback()
                details.append(f"Lỗi gửi tối (Chat ID {chat_id[:4]}***): {str(e)}")

        # 3. Check Afternoon 15:00 Deadline Forgotten Nudge
        nudge_due = _is_deadline_nudge_due(now_vn, setting, len(critical_deadlines) > 0, today_str)
        if nudge_due and not morning_due and not evening_due:
            msg = format_telegram_task_message(
                display_name=display_name,
                app_url=app_url,
                tasks=tasks,
                today_hours=today_hours,
                mode="deadline_nudge",
                date_str=date_display_str,
                include_task_details=include_details,
                deadlines=urgent_deadlines or critical_deadlines,
                today_vn=today_vn,
            )
            try:
                send_telegram_msg(bot_token, alert_chat_id, msg, message_thread_id=alert_thread_id)
                setting.last_deadline_nudge_date = today_str
                db.commit()
                sent_any = True
                details.append(f"Đã gửi nhắc nhở quên Deadline tới Chat ID {chat_id[:4]}***")
            except Exception as e:
                db.rollback()
                details.append(f"Lỗi gửi nhắc quên Deadline (Chat ID {chat_id[:4]}***): {str(e)}")

        # 4. Check In-Day Periodic Interval Reminder (nhắc nhở việc quan trọng/deadline chưa xong sau mỗi N giờ)
        interval_due = _is_interval_due(now_vn, setting, priority_uncompleted_count, len(urgent_deadlines))
        if interval_due and not morning_due and not evening_due and not nudge_due:
            msg = format_telegram_task_message(
                display_name=display_name,
                app_url=app_url,
                tasks=tasks,
                today_hours=today_hours,
                mode="interval",
                date_str=date_display_str,
                include_task_details=include_details,
                deadlines=deadlines,
                today_vn=today_vn,
            )
            try:
                send_telegram_msg(bot_token, alert_chat_id, msg, message_thread_id=alert_thread_id)
                setting.last_interval_sent_at = datetime.datetime.utcnow()
                db.commit()
                sent_any = True
                details.append(f"Đã gửi nhắc nhở việc chưa xong (định kỳ) tới Chat ID {chat_id[:4]}***")
            except Exception as e:
                db.rollback()
                details.append(f"Lỗi gửi nhắc định kỳ (Chat ID {chat_id[:4]}***): {str(e)}")

        # 5. Check Daily Morning School Schedule Reminder (mặc định 06:15 sáng GMT+7, chỉ gửi ngày có lịch)
        school_daily_enabled = getattr(setting, "telegram_school_daily_enabled", True)
        if school_daily_enabled is not False and setting.user_id:
            school_time = getattr(setting, "school_daily_reminder_time", None) or "06:15"
            school_due = _is_due(now_vn, school_time, getattr(setting, "last_school_daily_sent_date", None), today_str)
            if school_due:
                school_msg, class_count = _build_school_daily_message(db, setting.user_id, display_name, today_vn, app_url)
                if class_count > 0:
                    try:
                        send_telegram_msg(bot_token, alert_chat_id, school_msg, message_thread_id=alert_thread_id)
                        setting.last_school_daily_sent_date = today_str
                        db.commit()
                        sent_any = True
                        details.append(f"Đã gửi lịch học Phenikaa ({class_count} môn) tới Chat ID {chat_id[:4]}***")
                    except Exception as e:
                        db.rollback()
                        details.append(f"Lỗi gửi lịch học ngày (Chat ID {chat_id[:4]}***): {str(e)}")
                else:
                    setting.last_school_daily_sent_date = today_str
                    db.commit()

        # 6. Check Pre-Class Reminder (~60 phút trước giờ vào lớp)
        pre_class_enabled = getattr(setting, "telegram_pre_class_enabled", True)
        if pre_class_enabled is not False and setting.user_id:
            lead_minutes = getattr(setting, "pre_class_reminder_minutes", None) or 60
            today_classes = _get_today_school_classes(db, setting.user_id, today_vn)
            for sc, att, eff_time, eff_room in today_classes:
                if att and (att.status in ("attended", "absent", "cancelled") or att.reminded_pre_class_at is not None):
                    continue
                raw_start = eff_time.split("-")[0].strip()
                c_hour, c_min = _parse_hhmm(raw_start, sc.start_time or "07:00")
                class_start_dt = now_vn.replace(hour=c_hour, minute=c_min, second=0, microsecond=0)
                mins_until = (class_start_dt - now_vn).total_seconds() / 60.0
                if 0 < mins_until <= (lead_minutes + 5):
                    mins_display = max(1, int(round(mins_until)))
                    lec_str = f"\n👨‍🏫 <b>Giảng viên:</b> {sc.lecturer}" if sc.lecturer else ""
                    pre_msg = (
                        f"🎒 <b>[Sắp Đến Giờ Học - Còn ~{mins_display} phút!]</b>\n\n"
                        f"📚 <b>Môn học:</b> {sc.course_name}\n"
                        f"⏰ <b>Thời gian:</b> {eff_time}\n"
                        f"📍 <b>Phòng học:</b> <code>{eff_room}</code>{lec_str}\n\n"
                        f"💡 <i>Chuẩn bị đồ đạc/tài liệu lên đường nhé {display_name}! Đến lớp bấm nút bên dưới để điểm danh:</i>\n"
                        f"👉 <a href='{app_url}'>Mở Web Tick Điểm Danh</a>"
                    )
                    kb = {
                        "inline_keyboard": [[
                            {"text": "✅ Đã đi học", "callback_data": f"attend_yes_{sc.id}_{today_str}"},
                            {"text": "🚫 Hôm nay nghỉ", "callback_data": f"attend_off_{sc.id}_{today_str}"},
                        ]]
                    }
                    try:
                        send_telegram_msg(bot_token, alert_chat_id, pre_msg, reply_markup=kb, message_thread_id=alert_thread_id)
                        if att is None:
                            att = SchoolClassAttendance(
                                user_id=setting.user_id,
                                schedule_id=sc.id,
                                class_date=today_vn,
                                status="pending",
                                reminded_pre_class_at=datetime.datetime.utcnow(),
                            )
                            db.add(att)
                        else:
                            att.reminded_pre_class_at = datetime.datetime.utcnow()
                        db.commit()
                        sent_any = True
                        details.append(f"Đã nhắc trước giờ học môn {sc.course_name} tới Chat ID {chat_id[:4]}***")
                    except Exception as e:
                        db.rollback()
                        details.append(f"Lỗi nhắc trước giờ học (Chat ID {chat_id[:4]}***): {str(e)}")

        # 7. Weekly Deep Review (Tối Chủ Nhật 20:30 GMT+7 — chống gửi trùng theo tuần ISO qua TelegramChatMessage)
        if setting.user_id and now_vn.weekday() == 6 and (now_vn.hour > 20 or (now_vn.hour == 20 and now_vn.minute >= 30)):
            from app.models import TelegramChatMessage

            iso_yr, iso_wk, _ = today_vn.isocalendar()
            week_marker = f"{iso_yr}-W{iso_wk:02d}"
            already_weekly = (
                db.query(TelegramChatMessage)
                .filter(
                    TelegramChatMessage.user_id == setting.user_id,
                    TelegramChatMessage.role == "weekly_review_marker",
                    TelegramChatMessage.content == week_marker,
                )
                .first()
            )
            if not already_weekly:
                try:
                    from app.models import JarTransaction
                    from app.routers.focus.finance_jars import compute_cumulative_finance_summary

                    cum_w = compute_cumulative_finance_summary(db, setting.user_id, ref_date=today_vn)
                    week_start_dt = datetime.datetime.combine(today_vn - datetime.timedelta(days=6), datetime.time.min)
                    prev_week_start_d = today_vn - datetime.timedelta(days=13)
                    week_txs = (
                        db.query(JarTransaction)
                        .filter(
                            JarTransaction.user_id == setting.user_id,
                            JarTransaction.transaction_time >= week_start_dt,
                        )
                        .all()
                    )
                    wk_inc = round(
                        sum(float(t.amount or 0) for t in week_txs if float(t.amount or 0) > 0 and t.transaction_type in ("INCOME", "INCOME_GIG")),
                        0,
                    )
                    wk_exp_rows = [t for t in week_txs if float(t.amount or 0) < 0 and t.transaction_type == "EXPENSE"]
                    wk_exp = round(sum(abs(float(t.amount or 0)) for t in wk_exp_rows), 0)
                    top_exp_row = max(wk_exp_rows, key=lambda t: abs(float(t.amount or 0)), default=None)

                    sessions_14d = (
                        db.query(StudySessionLog)
                        .filter(
                            StudySessionLog.user_id == setting.user_id,
                            StudySessionLog.session_date >= prev_week_start_d,
                        )
                        .all()
                    )
                    w_start_d = today_vn - datetime.timedelta(days=6)
                    wk_hrs = round(sum(float(s.duration_hours or 0) for s in sessions_14d if s.session_date >= w_start_d), 1)
                    prev_hrs = round(sum(float(s.duration_hours or 0) for s in sessions_14d if s.session_date < w_start_d), 1)
                    h_diff = round(wk_hrs - prev_hrs, 1)
                    h_trend = f"tăng +{h_diff}h" if h_diff > 0 else (f"giảm {h_diff}h" if h_diff < 0 else "ngang tuần trước")

                    top_exp_line = (
                        f"\n• 🔎 <b>Khoản chi lớn nhất tuần:</b> <code>{int(abs(float(top_exp_row.amount or 0))):,}đ</code> ({top_exp_row.description or top_exp_row.category})"
                        if top_exp_row
                        else ""
                    )
                    weekly_msg = (
                        f"📊 <b>[TỔNG KẾT CHIẾN LƯỢC TUẦN {week_marker}]</b>\n"
                        f"Chào <b>{display_name}</b>, cùng nhìn lại 7 ngày vừa qua trước khi bước vào tuần mới nhé:\n\n"
                        f"💸 <b>Tài chính tuần qua &amp; Hũ Tết:</b>\n"
                        f"• 🟢 <b>Kiếm thêm tuần này:</b> <code>+{int(wk_inc):,}đ</code>\n"
                        f"• 🧾 <b>Đã chi tuần này:</b> <code>{int(wk_exp):,}đ</code> (Tháng {today_vn.month}: <code>{int(cum_w['month_expense_total']):,}đ</code>){top_exp_line}\n"
                        f"• 🧧 <b>{cum_w['tet_jar_name']}:</b> <code>{int(cum_w['tet_jar_earned_total']):,}đ</code> / {int(cum_w['tet_jar_target_amount']):,}đ • ➕ <b>Tổng cộng (Hũ Tết + Sổ Chi):</b> <code>{int(cum_w['grand_total_combined']):,}đ</code>\n\n"
                        f"📚 <b>Nhịp độ học tập:</b>\n"
                        f"• ⏱️ <b>Tuần này:</b> <code>{wk_hrs}h</code> ({h_trend} — tuần trước <code>{prev_hrs}h</code>)\n\n"
                        f"💡 <i>Bấm nút bên dưới để AI soi sâu &amp; lên chiến lược cụ thể cho tuần mới nhé!</i>"
                    )
                    weekly_kb = {
                        "inline_keyboard": [
                            [{"text": "🧠 Hỏi AI lập chiến lược tuần tới", "callback_data": "ai_deep_review"}]
                        ]
                    }
                    send_telegram_msg(bot_token, alert_chat_id, weekly_msg, reply_markup=weekly_kb, message_thread_id=alert_thread_id)
                    db.add(
                        TelegramChatMessage(
                            user_id=setting.user_id,
                            chat_id=chat_id,
                            role="weekly_review_marker",
                            content=week_marker,
                        )
                    )
                    db.commit()
                    sent_any = True
                    details.append(f"Đã gửi Weekly Deep Review ({week_marker}) tới Chat ID {chat_id[:4]}***")
                except Exception as e:
                    db.rollback()
                    details.append(f"Lỗi gửi Weekly Deep Review (Chat ID {chat_id[:4]}***): {str(e)}")

        # 8. Spaced Repetition (SM-2) Active Recall Reminders — 3 mốc trong ngày (08:00, 14:00, 20:00), tự tắt khi ôn sạch 0 thẻ!
        if setting.user_id:
            srs_slot = None
            if now_vn.hour == 8:
                srs_slot = "morning"
            elif now_vn.hour == 14:
                srs_slot = "afternoon"
            elif now_vn.hour == 20:
                srs_slot = "evening"

            if srs_slot:
                from app.models import TelegramChatMessage
                from app.services.srs_service import get_srs_summary_stats

                srs_marker = f"{today_str}:{srs_slot}"
                already_srs = (
                    db.query(TelegramChatMessage.id)
                    .filter(
                        TelegramChatMessage.user_id == setting.user_id,
                        TelegramChatMessage.role == "srs_reminder_marker",
                        TelegramChatMessage.content == srs_marker,
                    )
                    .first()
                )
                if not already_srs:
                    try:
                        srs_st = get_srs_summary_stats(db, setting.user_id, today=today_vn)
                        if srs_st["due_today"] > 0:
                            srs_cid, srs_tid = resolve_telegram_route(setting, "ontap")
                            if srs_cid == chat_id and srs_tid is None:
                                # Nếu chưa gắn riêng phòng ontap thì rơi về phòng lich (nếu có)
                                srs_cid, srs_tid = alert_chat_id, alert_thread_id
                            deck_summary = " • ".join(
                                f"<b>{d['subject']}</b> ({d['due_cards']})"
                                for d in srs_st["decks"]
                                if d["due_cards"] > 0
                            )
                            slot_greeting = {
                                "morning": "🌅 <b>[Ôn Tập Buổi Sáng - SM-2]</b>",
                                "afternoon": "☀️ <b>[Nhắc Ôn Nhanh Buổi Chiều - SM-2]</b>",
                                "evening": "🌙 <b>[Chốt Ôn Tập Tối Nay - SM-2]</b>",
                            }[srs_slot]
                            srs_msg = (
                                f"{slot_greeting}\n"
                                f"Chào <b>{display_name}</b>, hôm nay bạn còn <code>{srs_st['due_today']} thẻ</code> đến hạn ôn lặp lại ngắt quãng:\n"
                                f"📚 {deck_summary}\n\n"
                                f"💡 <i>Bấm ôn nhanh 3 phút để giữ trí nhớ dài hạn, ôn sạch rồi học kiến thức mới tiếp nhé!</i>"
                            )
                            srs_kb = {
                                "inline_keyboard": [
                                    [{"text": f"🎯 Bắt đầu ôn ngay ({srs_st['due_today']} thẻ)", "callback_data": "srs_start"}]
                                ]
                            }
                            send_telegram_msg(bot_token, srs_cid, srs_msg, reply_markup=srs_kb, message_thread_id=srs_tid)
                            db.add(
                                TelegramChatMessage(
                                    user_id=setting.user_id,
                                    chat_id=chat_id,
                                    role="srs_reminder_marker",
                                    content=srs_marker,
                                )
                            )
                            db.commit()
                            sent_any = True
                            details.append(f"Đã gửi nhắc ôn tập SRS ({srs_slot}, {srs_st['due_today']} thẻ) tới Chat ID {chat_id[:4]}***")
                    except Exception as e:
                        db.rollback()
                        details.append(f"Lỗi gửi nhắc ôn tập SRS (Chat ID {chat_id[:4]}***): {str(e)}")

        # 9. Timed Task Exact-Time Reminder (Nhắc đúng giờ các việc đã lên lịch có scheduled_time HH:MM)
        if setting.user_id:
            try:
                timed_tasks = (
                    db.query(DailyMatrixTask)
                    .filter(
                        DailyMatrixTask.user_id == setting.user_id,
                        DailyMatrixTask.date == today_vn,
                        DailyMatrixTask.is_completed == False,
                        DailyMatrixTask.scheduled_time.isnot(None),
                        DailyMatrixTask.reminded_at.is_(None),
                    )
                    .all()
                )
                for tk in timed_tasks:
                    t_hr, t_min = _parse_hhmm(tk.scheduled_time, "00:00")
                    due_dt = now_vn.replace(hour=t_hr, minute=t_min, second=0, microsecond=0)
                    mins_left = (due_dt - now_vn).total_seconds() / 60.0
                    if -2.0 <= mins_left <= 5.0:
                        rem_msg = (
                            f"⏰ <b>[Đến Giờ Hẹn — {tk.scheduled_time}!]</b>\n\n"
                            f"📌 <b>Công việc:</b> {tk.title}\n"
                            f"🎯 <b>Mức ưu tiên:</b> Ô {tk.quadrant}\n\n"
                            f"💡 <i>Bắt tay vào làm ngay nhé {display_name}!</i>"
                        )
                        send_telegram_msg(bot_token, alert_chat_id, rem_msg, message_thread_id=alert_thread_id)
                        tk.reminded_at = datetime.datetime.utcnow()
                        db.commit()
                        sent_any = True
                        details.append(f"Đã nhắc việc hẹn giờ {tk.scheduled_time} ({tk.title[:30]})")
            except Exception as e:
                db.rollback()
                details.append(f"Lỗi nhắc việc hẹn giờ (Chat ID {chat_id[:4]}***): {str(e)}")

    return {
        "status": "success",
        "current_time_vn": current_time_str,
        "sent_any": sent_any,
        "details": details,
    }


def _get_or_create_settings(db: Session, user_id: Optional[int] = None) -> NotificationSetting:
    if user_id:
        setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == user_id).first()
        if not setting:
            setting = NotificationSetting(
                user_id=user_id,
                web_notifications_enabled=True,
                pomodoro_end_enabled=True,
                break_end_enabled=True,
                inactivity_reminder_minutes=60,
                morning_reminder_time="08:00",
                evening_reminder_time="21:30",
                telegram_enabled=False,
                telegram_interval_hours=0,
                telegram_task_reminder_enabled=True,
                telegram_deadline_reminder_enabled=True,
                telegram_school_daily_enabled=True,
                school_daily_reminder_time="06:15",
                telegram_pre_class_enabled=True,
                pre_class_reminder_minutes=60,
                updated_at=datetime.datetime.utcnow(),
            )
            db.add(setting)
            db.commit()
            db.refresh(setting)
        return setting

    # Khách vãng lai: Trả về cài đặt mặc định hoàn toàn an toàn, tuyệt đối không truy cập/tiết lộ bot token của ai
    return NotificationSetting(
        id=0,
        user_id=None,
        web_notifications_enabled=True,
        pomodoro_end_enabled=True,
        break_end_enabled=True,
        inactivity_reminder_minutes=60,
        morning_reminder_time="08:00",
        evening_reminder_time="21:30",
        telegram_enabled=False,
        telegram_bot_token=None,
        telegram_chat_id=None,
        telegram_interval_hours=0,
        telegram_task_reminder_enabled=True,
        telegram_deadline_reminder_enabled=True,
        telegram_school_daily_enabled=True,
        school_daily_reminder_time="06:15",
        telegram_pre_class_enabled=True,
        pre_class_reminder_minutes=60,
        updated_at=datetime.datetime.utcnow(),
    )


@router.get("/settings", response_model=NotificationSettingsResponse)
def get_notification_settings(
    user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db)
):
    return _get_or_create_settings(db, user_id=user.id if user else None)


@router.put("/settings", response_model=NotificationSettingsResponse)
def update_notification_settings(
    data: NotificationSettingsUpdate,
    user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db)
):
    # Khách vãng lai muốn cấu hình Telegram bắt buộc phải đăng nhập
    if (data.telegram_enabled or data.telegram_bot_token or data.telegram_chat_id) and not user:
        raise HTTPException(
            status_code=401,
            detail="Vui lòng đăng nhập tài khoản để liên kết Bot Telegram cá nhân an toàn!"
        )

    user_id = user.id if user else None

    # Khách vãng lai: trả về cài đặt client-side
    if not user_id:
        dummy = _get_or_create_settings(db, None)
        for field, val in data.model_dump(exclude_unset=True).items():
            if hasattr(dummy, field):
                setattr(dummy, field, val)
        return dummy

    # Ràng buộc độc quyền: 1 Telegram Chat ID chỉ thuộc 1 tài khoản
    if data.telegram_chat_id and data.telegram_chat_id.strip():
        clean_chat_id = data.telegram_chat_id.strip()
        existing = db.query(NotificationSetting).filter(
            NotificationSetting.telegram_chat_id == clean_chat_id,
            NotificationSetting.user_id != user_id
        ).first()
        if existing and existing.user_id is not None and user_id is not None:
            raise HTTPException(
                status_code=400,
                detail="Mã Telegram Chat ID này đã được liên kết với một tài khoản khác! Mỗi tài khoản chỉ được dùng 1 Telegram duy nhất."
            )

    setting = _get_or_create_settings(db, user_id=user_id)
    for field, val in data.model_dump(exclude_unset=True).items():
        setattr(setting, field, val)
    if user_id and not setting.user_id:
        setting.user_id = user_id
    setting.updated_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(setting)

    # Nếu chạy trên Cloud và người dùng vừa lưu Bot Token hợp lệ, tự động đăng ký Webhook 2 chiều
    if (
        not os.getenv("TESTING")
        and (os.getenv("RENDER") or os.getenv("RENDER_EXTERNAL_URL") or os.getenv("BACKEND_PUBLIC_URL"))
        and setting.telegram_enabled
        and setting.telegram_bot_token
    ):
        try:
            from app.routers.focus.telegram_chat import register_telegram_webhook_for_token
            register_telegram_webhook_for_token(setting.telegram_bot_token)
        except Exception:
            pass

    return setting


@router.post("/test-windows")
def test_windows_notification(user: User = Depends(get_current_user)):
    """
    Triggers a native Windows Toast notification directly on the host machine.
    """
    import sys
    if sys.platform != "win32":
        return {
            "message": "Hệ thống đang chạy trên Linux Cloud (Render). Thông báo Windows Native chỉ hoạt động trên máy tính cá nhân Windows.",
            "success": False,
        }
    from windows_notifier import send_windows_toast

    success = send_windows_toast(
        "🔔 Pomodoro Focus Hub: Thông Báo Windows",
        "Thử nghiệm thông báo Windows Native gốc thành công! Dù bạn tắt trình duyệt vẫn nhận được nhé!",
    )
    if not success:
        raise HTTPException(
            status_code=500, detail="Không thể gửi thông báo Windows Toast"
        )
    return {"message": "Đã gửi thông báo Windows Toast thành công!", "success": True}


@router.post("/send-windows")
def send_windows_notification(
    data: WindowsToastRequest,
    user: User = Depends(get_current_user)
):
    """
    Triggers a native Windows Toast notification directly on the host machine for real app events
    (Pomodoro finished, break ended, study reminders).
    Yêu cầu xác thực danh tính để chống RCE / Command Injection.
    """
    import sys
    if sys.platform != "win32":
        return {"success": False, "message": "Chỉ khả dụng trên Windows."}
    from windows_notifier import send_windows_toast
    success = send_windows_toast(data.title, data.message)
    return {"success": success, "message": "Notification dispatched."}


@router.api_route("/telegram-trigger-check", methods=["GET", "POST"])
def trigger_telegram_check(
    force: bool = False,
    x_pinger_token: Optional[str] = Header(None, alias="X-Pinger-Token"),
    token: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """
    Called periodically by background scheduler or external pingers (Cron-job.org / UptimeRobot)
    to check scheduled notifications and keep cloud backend awake 24/7.
    Chống lạm dụng bot: Chỉ chấp nhận force=True khi có token pinger bí mật hoặc quyền Admin.
    """
    expected_token = os.getenv("PINGER_SECRET_TOKEN")
    provided_token = x_pinger_token or token
    is_authorized_pinger = bool(
        expected_token and provided_token and hmac.compare_digest(provided_token.strip(), expected_token.strip())
    )
    is_admin = bool(user and getattr(user, "is_admin", False))

    if force and not (is_authorized_pinger or is_admin):
        raise HTTPException(
            status_code=403,
            detail="Bạn không có quyền cưỡng ép (force=true) gửi thông báo Telegram toàn hệ thống!"
        )

    return check_and_send_scheduled_reminders(db, force=bool(force and (is_authorized_pinger or is_admin)))


@router.post("/test-telegram")
def test_telegram_notification(
    data: TelegramTestRequest,
    user: User = Depends(get_current_user)
):
    """
    Sends a test message to the user's Telegram via Telegram Bot API.
    Bắt buộc đăng nhập để chống kẻ xấu biến server thành proxy spam tin nhắn ẩn danh.
    """
    token = data.bot_token.strip()
    chat_id = data.chat_id.strip()
    if not token or not chat_id:
        raise HTTPException(status_code=400, detail="Vui lòng cung cấp Bot Token và Chat ID")

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    text = (
        data.message
        or "🔔 Pomodoro Focus Hub: Kết nối Telegram thành công! Từ bây giờ, bạn sẽ nhận được thông báo nhắc nhở học tập ngay trên điện thoại di động!"
    )

    payload = json.dumps({"chat_id": chat_id, "text": text, "parse_mode": "HTML"}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            res_body = response.read().decode("utf-8")
            res_data = json.loads(res_body)
            if not res_data.get("ok"):
                raise HTTPException(status_code=400, detail="Lỗi phản hồi từ Telegram: " + str(res_data))
            return {"message": "Đã gửi tin nhắn đến Telegram thành công!", "ok": True}
    except urllib.error.HTTPError as e:
        err_raw = e.read().decode("utf-8", errors="ignore")
        if "chat not found" in err_raw.lower():
            bot_username = "bot của bạn"
            try:
                me_req = urllib.request.Request(f"https://api.telegram.org/bot{token}/getMe")
                with urllib.request.urlopen(me_req, timeout=5) as me_res:
                    me_data = json.loads(me_res.read().decode("utf-8"))
                    if me_data.get("ok"):
                        b_user = me_data.get("result", {}).get("username")
                        if b_user:
                            bot_username = f"@{b_user} (https://t.me/{b_user})"
            except Exception:
                pass
            raise HTTPException(
                status_code=400,
                detail=(
                    f"⚠️ Bot chưa thể gửi tin vì bạn chưa bấm START trong Telegram! "
                    f"Theo bảo mật của Telegram: Người dùng phải là người bắt đầu trò chuyện trước. "
                    f"👉 Hãy mở bot {bot_username}, bấm nút 'START' (Bắt đầu) hoặc gửi '/start'. "
                    f"Sau đó quay lại đây bấm 'Bắn Thử Tin Nhắn' là nhận được ngay!"
                ),
            )
        elif "unauthorized" in err_raw.lower():
            raise HTTPException(
                status_code=400,
                detail="⚠️ Bot Token không hợp lệ. Vui lòng kiểm tra lại mã Token được cấp bởi @BotFather.",
            )
        else:
            raise HTTPException(status_code=400, detail=f"Telegram API Error ({e.code}): {err_raw}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Không thể kết nối Telegram: {str(e)}")


def _send_telegram_with_friendly_errors(
    bot_token: str,
    chat_id: str,
    msg: str,
    message_thread_id: Optional[int] = None,
) -> None:
    try:
        if message_thread_id is not None:
            res = send_telegram_msg(bot_token, chat_id, msg, message_thread_id=message_thread_id)
        else:
            res = send_telegram_msg(bot_token, chat_id, msg)
        if not res.get("ok"):
            raise HTTPException(status_code=400, detail="Lỗi Telegram: " + str(res))
    except HTTPException:
        raise
    except urllib.error.HTTPError as e:
        err_raw = e.read().decode("utf-8", errors="ignore")
        if "chat not found" in err_raw.lower():
            raise HTTPException(
                status_code=400,
                detail="⚠️ Bot chưa gửi được tin nhắn vì bạn chưa bấm START trong Telegram! Hãy mở bot, gõ /start và thử lại.",
            )
        elif "unauthorized" in err_raw.lower():
            raise HTTPException(
                status_code=400,
                detail="⚠️ Bot Token không hợp lệ. Vui lòng kiểm tra lại token được cấp bởi @BotFather.",
            )
        else:
            raise HTTPException(status_code=400, detail=f"Telegram API Error ({e.code}): {err_raw}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Không thể gửi tin Telegram: {str(e)}")


@router.post("/test-telegram-summary")
def test_telegram_summary_notification(
    data: TelegramSummaryTestRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Sends a test summary message (morning, evening, interval, or deadline_nudge) to user's Telegram
    using their actual daily tasks, deadlines, and study time today.
    """
    setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == user.id).first()
    if not setting or not setting.telegram_bot_token or not setting.telegram_chat_id:
        raise HTTPException(
            status_code=400,
            detail="Bạn chưa lưu cấu hình Telegram Bot Token hoặc Chat ID. Vui lòng điền và bấm 'Lưu Cài Đặt' trước khi thử!",
        )

    bot_token = setting.telegram_bot_token.strip()
    chat_id = setting.telegram_chat_id.strip()

    now_vn = _vn_now()
    today_vn = now_vn.date()
    date_display_str = today_vn.strftime("%d/%m/%Y")

    display_name = user.display_name or "Bạn"
    app_url = setting.app_public_url or "https://pomodoro-lifequest.vercel.app"
    include_details = getattr(setting, "telegram_task_reminder_enabled", True)
    if include_details is None:
        include_details = True

    raw_tasks = (
        db.query(DailyMatrixTask)
        .filter(DailyMatrixTask.user_id == user.id, DailyMatrixTask.date == today_vn)
        .order_by(DailyMatrixTask.quadrant.asc(), DailyMatrixTask.order_index.asc())
        .all()
    )
    tasks = _deduplicate_daily_tasks(raw_tasks)

    sessions = (
        db.query(StudySessionLog)
        .filter(StudySessionLog.user_id == user.id, StudySessionLog.session_date == today_vn)
        .all()
    )
    today_hours = round(sum(s.duration_hours for s in sessions), 1)
    deadlines = _query_user_deadlines(db, user.id, today_vn)

    msg = format_telegram_task_message(
        display_name=display_name,
        app_url=app_url,
        tasks=tasks,
        today_hours=today_hours,
        mode=data.mode,
        date_str=date_display_str,
        include_task_details=include_details,
        deadlines=deadlines,
        today_vn=today_vn,
    )

    _send_telegram_with_friendly_errors(bot_token, chat_id, msg)
    return {
        "message": f"Đã bắn thử tin nhắn tổng kết ({data.mode}) thành công đến Telegram!",
        "ok": True,
        "preview": msg[:150] + "...",
    }


@router.post("/send-deadline-reminder")
def send_deadline_reminder_now(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Sends an immediate Telegram reminder listing all active Goal and Matrix Task deadlines.
    """
    setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == user.id).first()
    if not setting or not setting.telegram_bot_token or not setting.telegram_chat_id:
        raise HTTPException(
            status_code=400,
            detail="Bạn chưa lưu cấu hình Telegram Bot Token hoặc Chat ID. Vui lòng mở Cài đặt Thông báo → Bot Telegram để liên kết trước!",
        )

    bot_token = setting.telegram_bot_token.strip()
    chat_id = setting.telegram_chat_id.strip()

    now_vn = _vn_now()
    today_vn = now_vn.date()
    date_display_str = today_vn.strftime("%d/%m/%Y")
    display_name = user.display_name or "Bạn"
    app_url = (setting.app_public_url or os.getenv("APP_PUBLIC_URL") or "https://pomodoro-lifequest.vercel.app").rstrip("/")
    deadlines = _query_user_deadlines(db, user.id, today_vn)

    msg = format_telegram_task_message(
        display_name=display_name,
        app_url=app_url,
        tasks=[],
        today_hours=0.0,
        mode="deadline_nudge",
        date_str=date_display_str,
        include_task_details=True,
        deadlines=deadlines,
        today_vn=today_vn,
    )

    target_cid, target_tid = resolve_telegram_route(setting, "lich")
    _send_telegram_with_friendly_errors(bot_token, target_cid, msg, message_thread_id=target_tid)
    return {
        "message": f"Đã gửi nhắc nhở {len(deadlines)} deadline tới Telegram!",
        "ok": True,
        "count": len(deadlines),
        "preview": msg[:150] + "...",
    }


@router.post("/send-school-schedule-reminder")
def send_school_schedule_reminder_now(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Gửi ngay thông báo nhắc nhở Lịch Học Trường Phenikaa (PKA) hôm nay qua Telegram.
    Tách biệt hoàn toàn với danh sách việc cần làm (to-do) và mục tiêu cá nhân.
    """
    setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == user.id).first()
    if not setting or not setting.telegram_bot_token or not setting.telegram_chat_id:
        raise HTTPException(
            status_code=400,
            detail="Bạn chưa lưu cấu hình Telegram Bot Token hoặc Chat ID. Vui lòng mở Cài đặt Thông báo → Bot Telegram để liên kết trước!",
        )

    bot_token = setting.telegram_bot_token.strip()
    chat_id = setting.telegram_chat_id.strip()

    now_vn = _vn_now()
    today_vn = now_vn.date()
    display_name = user.display_name or "Bạn"
    app_url = (setting.app_public_url or os.getenv("APP_PUBLIC_URL") or "https://pomodoro-lifequest.vercel.app").rstrip("/")

    msg, class_count = _build_school_daily_message(db, user.id, display_name, today_vn, app_url)
    target_cid, target_tid = resolve_telegram_route(setting, "lich")
    _send_telegram_with_friendly_errors(bot_token, target_cid, msg, message_thread_id=target_tid)
    return {
        "message": f"Đã gửi nhắc nhở {class_count} môn học Phenikaa hôm nay tới Telegram!",
        "ok": True,
        "count": class_count,
        "preview": msg[:150] + "...",
    }


def ensure_ios_shortcut_token(db: Session, setting: NotificationSetting) -> str:
    """Đảm bảo mỗi user có mã bảo mật riêng cho Apple Shortcuts đồng bộ Báo thức iPhone."""
    import secrets

    tok = (getattr(setting, "ios_shortcut_token", None) or "").strip()
    if not tok:
        tok = secrets.token_urlsafe(18)
        setting.ios_shortcut_token = tok
        db.commit()
        db.refresh(setting)
    return tok


@router.get("/ios-alarms")
def get_ios_alarms_for_shortcut(
    token: str = Query(..., description="Mã bảo mật cá nhân lấy từ lệnh /baothuc"),
    auto_ack: bool = Query(True, description="Tự đánh dấu đã đồng bộ để iPhone không tạo trùng báo thức"),
    include_school: bool = Query(True, description="Gộp báo thức trước giờ học Phenikaa 60 phút"),
    days: int = Query(2, ge=1, le=7),
    db: Session = Depends(get_db),
):
    """
    Endpoint JSON gọn nhẹ cho Apple Shortcuts trên iPhone:
    Kéo danh sách các khung giờ cần đặt Báo thức thật trong ứng dụng Đồng hồ iPhone.
    """
    clean_tok = (token or "").strip()
    if len(clean_tok) < 8:
        raise HTTPException(status_code=401, detail="Thiếu hoặc sai mã token đồng bộ iPhone!")

    setting = (
        db.query(NotificationSetting)
        .filter(NotificationSetting.ios_shortcut_token == clean_tok)
        .first()
    )
    if not setting or not setting.user_id:
        raise HTTPException(status_code=401, detail="Mã token đồng bộ iPhone không hợp lệ!")

    uid = setting.user_id
    now_vn = _vn_now()
    today_vn = now_vn.date()
    end_d = today_vn + datetime.timedelta(days=days - 1)

    alarms: List[dict] = []
    seen_keys = set()

    # 1. Các việc đã lên lịch có giờ cụ thể chưa đồng bộ
    timed_tasks = (
        db.query(DailyMatrixTask)
        .filter(
            DailyMatrixTask.user_id == uid,
            DailyMatrixTask.date >= today_vn,
            DailyMatrixTask.date <= end_d,
            DailyMatrixTask.is_completed == False,
            DailyMatrixTask.scheduled_time.isnot(None),
            DailyMatrixTask.alarm_synced_at.is_(None),
        )
        .order_by(DailyMatrixTask.date.asc(), DailyMatrixTask.scheduled_time.asc())
        .all()
    )
    for tk in timed_tasks:
        hh, mm = _parse_hhmm(tk.scheduled_time, "08:00")
        t_str = f"{hh:02d}:{mm:02d}"
        k = (tk.date.isoformat(), t_str, tk.title[:40])
        if k not in seen_keys:
            seen_keys.add(k)
            alarms.append({
                "hour": hh,
                "minute": mm,
                "time": t_str,
                "datetime_str": f"{tk.date.isoformat()} {t_str}",
                "date": tk.date.isoformat(),
                "label": f"{tk.title[:60]} ({tk.date.strftime('%d/%m')})",
                "source": "task",
            })
        if auto_ack:
            tk.alarm_synced_at = datetime.datetime.utcnow()

    # 2. Ca chạy mục tiêu hôm nay & ngày mai (báo trước 30 phút)
    try:
        from app.models import GigShiftPlan

        shifts = (
            db.query(GigShiftPlan)
            .filter(
                GigShiftPlan.user_id == uid,
                GigShiftPlan.shift_date >= today_vn,
                GigShiftPlan.shift_date <= end_d,
                GigShiftPlan.status == "planned",
            )
            .all()
        )
        for sp in shifts:
            hh, mm = _parse_hhmm(sp.start_time, "10:00")
            dt_s = datetime.datetime.combine(sp.shift_date, datetime.time(hh, mm)) - datetime.timedelta(minutes=30)
            if dt_s >= now_vn.replace(tzinfo=None):
                t_str = dt_s.strftime("%H:%M")
                k = (sp.shift_date.isoformat(), t_str, f"gig:{sp.id}")
                if k not in seen_keys:
                    seen_keys.add(k)
                    alarms.append({
                        "hour": dt_s.hour,
                        "minute": dt_s.minute,
                        "time": t_str,
                        "datetime_str": f"{dt_s.date().isoformat()} {t_str}",
                        "date": sp.shift_date.isoformat(),
                        "label": f"🛵 Chuẩn bị ca chạy {sp.start_time}: {sp.title[:40]}",
                        "source": "gig_shift",
                    })
    except Exception:
        pass

    # 3. Báo thức trước giờ học Phenikaa 60 phút (tùy chọn)
    if include_school:
        lead_mins = int(getattr(setting, "pre_class_reminder_minutes", None) or 60)
        for offset in range(days):
            d = today_vn + datetime.timedelta(days=offset)
            day_classes = _get_today_school_classes(db, uid, d)
            for sc, att, eff_time, eff_room in day_classes:
                if att and att.status in ("attended", "absent", "cancelled"):
                    continue
                raw_st = (eff_time or sc.start_time or "07:00").split("-")[0].strip()
                hh, mm = _parse_hhmm(raw_st, "07:00")
                dt_alarm = datetime.datetime.combine(d, datetime.time(hh, mm)) - datetime.timedelta(minutes=lead_mins)
                if dt_alarm >= now_vn.replace(tzinfo=None):
                    t_str = dt_alarm.strftime("%H:%M")
                    k = (d.isoformat(), t_str, f"school:{sc.id}")
                    if k not in seen_keys:
                        seen_keys.add(k)
                        alarms.append({
                            "hour": dt_alarm.hour,
                            "minute": dt_alarm.minute,
                            "time": t_str,
                            "datetime_str": f"{dt_alarm.date().isoformat()} {t_str}",
                            "date": d.isoformat(),
                            "label": f"🎒 Đi học {sc.course_name[:35]} ({raw_st}, {eff_room[:18]})",
                            "source": "school",
                        })

    if auto_ack and timed_tasks:
        db.commit()

    alarms.sort(key=lambda a: (a["date"], a["time"]))
    return {
        "ok": True,
        "count": len(alarms),
        "alarms": alarms,
    }


@router.get("/ios-shortcut-trigger")
def trigger_ios_shortcut_redirect(
    name: str = Query("SyncLifeQuestAlarm"),
):
    """Mở thẳng ứng dụng Apple Shortcuts trên iPhone từ nút bấm Telegram để đặt báo thức ngay 1 chạm."""
    from fastapi.responses import HTMLResponse
    import html as _html
    import urllib.parse

    safe_name = urllib.parse.quote((name or "SyncLifeQuestAlarm").strip()[:80])
    shortcut_url = f"shortcuts://run-shortcut?name={safe_name}"
    display_name = _html.escape((name or "SyncLifeQuestAlarm").strip()[:80])
    html_body = f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Đặt Báo Thức iPhone - LifeQuest</title>
  <meta http-equiv="refresh" content="0;url={shortcut_url}" />
</head>
<body style="font-family:-apple-system,sans-serif;background:#0f172a;color:#f8fafc;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;padding:24px;text-align:center;">
  <div style="max-width:360px;">
    <h2 style="margin-bottom:8px;">⏰ Đang mở Apple Shortcuts...</h2>
    <p style="color:#94a3b8;font-size:14px;">Nếu iPhone chưa tự chuyển, bấm nút bên dưới để chạy Phím tắt <b>{display_name}</b>:</p>
    <a href="{shortcut_url}" style="display:inline-block;margin-top:16px;padding:12px 24px;border-radius:12px;background:#10b981;color:#022c22;font-weight:700;text-decoration:none;">⏰ Mở Phím Tắt Đặt Báo Thức</a>
  </div>
  <script>window.location.href = "{shortcut_url}";</script>
</body>
</html>"""
    return HTMLResponse(content=html_body)
