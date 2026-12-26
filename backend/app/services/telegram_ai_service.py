import base64
import contextvars
import datetime
import html
import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import requests
from sqlalchemy.orm import Session, joinedload

from app.ai.gemini_pool import collect_gemini_api_keys, generate_content_with_rotation
from app.cache import invalidate_user_cache
from app.models import (
    DailyMatrixTask,
    FinancialJar,
    FinancialSubGoal,
    GigShiftPlan,
    JarTransaction,
    MonthlyFixedBill,
    NotificationSetting,
    Player,
    SchoolClassAttendance,
    SchoolClassSchedule,
    StudyGoal,
    StudySessionLog,
    TelegramChatMessage,
    TelegramPomodoroTimer,
    TetEarningPlan,
)
from app.models_auth import User
from app.routers.focus.common import (
    _normalize_task_title,
    get_active_deduped_q1_tasks,
    vn_now,
    vn_today,
)
from app.services.phenikaa_sync import is_class_scheduled_on_date

logger = logging.getLogger(__name__)
_current_extra_keys_var: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "current_extra_gemini_keys", default=None
)
_user_live_context_cache: Dict[int, Tuple[float, str]] = {}
_LIVE_CONTEXT_TTL_SECONDS = 15.0


def invalidate_telegram_context_cache(user_id: Optional[int]) -> None:
    """Xóa bộ nhớ đệm ngữ cảnh AI khi user vừa ghi thu/chi/tác vụ mới để lượt chat kế tiếp luôn đọc dữ liệu mới nhất."""
    if user_id is not None:
        _user_live_context_cache.pop(int(user_id), None)

DAY_NAMES_VN = {
    2: "Thứ Hai",
    3: "Thứ Ba",
    4: "Thứ Tư",
    5: "Thứ Năm",
    6: "Thứ Sáu",
    7: "Thứ Bảy",
    8: "Chủ Nhật",
}

HONORIFIC_NOISE = {
    "đẹp",
    "dep",
    "trai",
    "xinh",
    "gái",
    "gai",
    "pro",
    "vip",
    "cute",
    "official",
    "admin",
}


def resolve_friendly_first_name(user: Optional[User]) -> str:
    """
    Trích xuất tên gọi thân mật của người dùng để Bot xưng 'tui - <Tên>'.
    VD: 'luân đẹp trai' / 'luanchanny1211' -> 'Luân'; 'khánh ngọc' -> 'Khánh Ngọc'; 'Nguyễn Hoàng Minh' -> 'Hoàng Minh'.
    """
    if not user:
        return "bạn"

    uname = (user.username or "").strip().lower()
    dname = (user.display_name or "").strip()

    if "luanchanny" in uname or dname.lower() in ("luân", "luân đẹp trai", "luan dep trai"):
        return "Luân"

    if dname:
        cleaned = re.sub(r"\([^)]*\)", " ", dname)
        cleaned = re.sub(r"[^\w\sÀ-ỹ]", " ", cleaned)
        words = [w for w in cleaned.split() if w and not w.isdigit()]
        filtered = [w for w in words if w.lower() not in HONORIFIC_NOISE]
        target_words = filtered or words
        if target_words:
            if len(target_words) >= 3:
                return " ".join(w.capitalize() for w in target_words[-2:])
            return " ".join(w.capitalize() for w in target_words)

    if uname:
        alpha_only = re.sub(r"[^a-zA-ZÀ-ỹ]+", "", uname)
        if alpha_only:
            return alpha_only[:12].capitalize()

    return "bạn"


def format_ai_text_for_telegram_html(raw_text: str) -> str:
    """
    Chuyển đổi văn bản/Markdown từ Gemini sang chuẩn HTML an toàn của Telegram:
    - Escape &, <, > trước để không bao giờ lỗi 400 Bad Request parse entities.
    - Hỗ trợ ```code block```, `inline code`, **in đậm**.
    """
    if not raw_text:
        return ""

    escaped = html.escape(raw_text.strip(), quote=False)

    code_blocks: List[str] = []

    def _stash_pre(match: re.Match) -> str:
        inner = match.group(2).strip("\n")
        idx = len(code_blocks)
        code_blocks.append(f"<pre>{inner}</pre>")
        return f"@@TG_PRE_{idx}@@"

    escaped = re.sub(r"```([a-zA-Z0-9_+-]*)\n?([\s\S]*?)```", _stash_pre, escaped)

    inline_codes: List[str] = []

    def _stash_code(match: re.Match) -> str:
        idx = len(inline_codes)
        inline_codes.append(f"<code>{match.group(1)}</code>")
        return f"@@TG_CODE_{idx}@@"

    escaped = re.sub(r"`([^`\n]+)`", _stash_code, escaped)

    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"(?m)^\s*\*\s+", "• ", escaped)
    escaped = re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r"<i>\1</i>", escaped)

    for idx, val in enumerate(inline_codes):
        escaped = escaped.replace(f"@@TG_CODE_{idx}@@", val)
    for idx, val in enumerate(code_blocks):
        escaped = escaped.replace(f"@@TG_PRE_{idx}@@", val)

    return escaped


def split_telegram_chunks(text: str, max_len: int = 3800) -> List[str]:
    """Tách tin nhắn dài thành các đoạn < 4096 ký tự theo dòng/đoạn văn."""
    if len(text) <= max_len:
        return [text]

    chunks: List[str] = []
    remaining = text
    while len(remaining) > max_len:
        split_at = remaining.rfind("\n\n", 0, max_len)
        if split_at < max_len // 3:
            split_at = remaining.rfind("\n", 0, max_len)
        if split_at < max_len // 3:
            split_at = max_len
        chunks.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


def _get_classes_for_date(
    db: Session,
    user_id: Optional[int],
    target_date: datetime.date,
    schedules: List[SchoolClassSchedule],
) -> List[str]:
    semester_start = datetime.date(2026, 11, 30)
    day_classes = [
        c
        for c in schedules
        if is_class_scheduled_on_date(c, target_date)
        and (getattr(c, "start_date", None) is not None or target_date >= semester_start)
    ]
    if not day_classes:
        return []

    att_rows = (
        db.query(SchoolClassAttendance)
        .filter(
            SchoolClassAttendance.user_id == user_id,
            SchoolClassAttendance.class_date == target_date,
        )
        .all()
    )
    att_map = {a.schedule_id: a for a in att_rows}
    lines = []
    for c in day_classes:
        att = att_map.get(c.id)
        if att and att.status == "cancelled":
            lines.append(f"- {c.course_name} ({c.start_time}-{c.end_time}): Đã báo nghỉ/hủy lớp")
            continue
        eff_time = att.override_time if (att and att.override_time) else f"{c.start_time}-{c.end_time}"
        eff_room = (att.override_room if (att and att.override_room) else c.room) or "Chưa rõ phòng"
        done_tag = " [Đã điểm danh đi học]" if (att and att.status == "attended") else ""
        lines.append(f"- {eff_time} | {c.course_name} | Phòng {eff_room}{done_tag}")
    return lines


def list_user_personal_memories(db: Session, user_id: Optional[int]) -> List[str]:
    """Lấy danh sách các ghi nhớ cá nhân hóa đã lưu của user."""
    if not user_id:
        return []
    setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == user_id).first()
    if not setting:
        return []
    existing_raw = (getattr(setting, "ai_persona_memory", None) or "").strip()
    return [line.lstrip("-• ").strip() for line in existing_raw.splitlines() if line.strip()]


def save_user_personal_memory(db: Session, user_id: Optional[int], new_fact: str) -> Optional[str]:
    """Lưu thêm một ghi nhớ cá nhân hóa (thói quen, giờ rảnh, mục tiêu, hoàn cảnh riêng) cho đúng user_id."""
    if not user_id or not new_fact or not new_fact.strip():
        return None
    clean_fact = re.sub(r"\s+", " ", new_fact.strip())[:180]
    setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == user_id).first()
    if not setting:
        return None

    bullets = list_user_personal_memories(db, user_id)
    lower_set = {b.lower() for b in bullets}
    if clean_fact.lower() not in lower_set:
        bullets.append(clean_fact)
    # Giữ tối đa 12 ghi nhớ mới nhất để prompt luôn gọn & sắc bén
    bullets = bullets[-12:]
    setting.ai_persona_memory = "\n".join(f"- {b}" for b in bullets)
    db.commit()
    return clean_fact


def delete_user_personal_memory_at(db: Session, user_id: Optional[int], idx: int) -> Optional[str]:
    """Xóa 1 mục ghi nhớ cá nhân theo chỉ số 0-based."""
    if not user_id or idx < 0:
        return None
    setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == user_id).first()
    if not setting:
        return None
    bullets = list_user_personal_memories(db, user_id)
    if idx >= len(bullets):
        return None
    removed = bullets.pop(idx)
    setting.ai_persona_memory = "\n".join(f"- {b}" for b in bullets) if bullets else None
    db.commit()
    return removed


def clear_user_personal_memories(db: Session, user_id: Optional[int]) -> int:
    """Xóa toàn bộ ghi nhớ cá nhân của user."""
    if not user_id:
        return 0
    setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == user_id).first()
    if not setting:
        return 0
    bullets = list_user_personal_memories(db, user_id)
    count = len(bullets)
    setting.ai_persona_memory = None
    db.commit()
    return count


def download_telegram_media_as_inline_part(
    token: str,
    file_id: str,
    default_mime: str = "image/jpeg",
) -> Optional[Dict[str, Any]]:
    """
    Tải file Voice / Audio / Photo từ Telegram Bot API và mã hóa base64 inlineData cho Gemini 2.5 Flash.
    Giới hạn an toàn 12MB để tránh quá tải bộ nhớ.
    """
    if not token or not file_id:
        return None
    clean_tok = token.strip()
    try:
        info_resp = requests.get(
            f"https://api.telegram.org/bot{clean_tok}/getFile",
            params={"file_id": file_id},
            timeout=10,
        )
        if info_resp.status_code != 200:
            return None
        info_json = info_resp.json()
        if not info_json.get("ok"):
            return None
        result = info_json.get("result") or {}
        file_path = result.get("file_path") or ""
        file_size = int(result.get("file_size") or 0)
        if not file_path or file_size > 12 * 1024 * 1024:
            return None

        dl_resp = requests.get(
            f"https://api.telegram.org/file/bot{clean_tok}/{file_path}",
            timeout=20,
        )
        if dl_resp.status_code != 200 or not dl_resp.content:
            return None
        if len(dl_resp.content) > 12 * 1024 * 1024:
            return None

        low_path = file_path.lower()
        mime = default_mime
        if low_path.endswith((".oga", ".ogg", ".opus")):
            mime = "audio/ogg"
        elif low_path.endswith(".mp3"):
            mime = "audio/mpeg"
        elif low_path.endswith((".m4a", ".mp4")):
            mime = "audio/mp4"
        elif low_path.endswith(".wav"):
            mime = "audio/wav"
        elif low_path.endswith(".png"):
            mime = "image/png"
        elif low_path.endswith(".webp"):
            mime = "image/webp"
        elif low_path.endswith((".jpg", ".jpeg")):
            mime = "image/jpeg"

        b64_data = base64.b64encode(dl_resp.content).decode("ascii")
        return {"inlineData": {"mimeType": mime, "data": b64_data}}
    except Exception as exc:
        logger.warning(f"Failed downloading Telegram media {file_id}: {exc}")
        return None


def compute_upcoming_empty_school_slots(
    schedules: List[SchoolClassSchedule],
    existing_shifts: List[GigShiftPlan],
    start_date: datetime.date,
    days_ahead: int = 5,
) -> List[str]:
    """
    Tìm các buổi Sáng (08:00-12:00) hoặc Chiều (13:00-17:30) trống cả Lịch học lẫn Ca chạy
    trong `days_ahead` ngày tới để AI gợi ý xếp lịch chạy ca bù chi tiêu / ôn tập hợp lý.
    """
    semester_start = datetime.date(2026, 11, 30)
    free_slots: List[str] = []
    shift_dates_morning = set()
    shift_dates_afternoon = set()
    for sp in existing_shifts:
        if sp.status == "skipped" or not sp.shift_date:
            continue
        st = (sp.start_time or "10:00")[:5]
        if st < "12:30":
            shift_dates_morning.add(sp.shift_date)
        else:
            shift_dates_afternoon.add(sp.shift_date)

    for offset in range(0, days_ahead):
        d = start_date + datetime.timedelta(days=offset)
        day_cls = [
            c
            for c in schedules
            if is_class_scheduled_on_date(c, d)
            and (getattr(c, "start_date", None) is not None or d >= semester_start)
        ]
        has_morning_cls = any((c.start_time or "07:00") < "12:00" for c in day_cls)
        has_afternoon_cls = any((c.end_time or "13:00") > "12:30" and (c.start_time or "13:00") >= "12:00" for c in day_cls)
        dow = DAY_NAMES_VN.get(d.weekday() + 2, "")
        day_tag = "Hôm nay" if offset == 0 else ("Ngày mai" if offset == 1 else f"{dow} ({d.strftime('%d/%m')})")

        if not has_morning_cls and d not in shift_dates_morning:
            if offset > 0 or vn_now().hour < 10:
                free_slots.append(f"Sáng {day_tag} [{d.isoformat()}] (08:00-12:00 trống lịch)")
        if not has_afternoon_cls and d not in shift_dates_afternoon:
            if offset > 0 or vn_now().hour < 15:
                free_slots.append(f"Chiều {day_tag} [{d.isoformat()}] (13:30-17:30 trống lịch)")
        if len(free_slots) >= 5:
            break
    return free_slots


def build_user_live_context(
    db: Session,
    user: Optional[User],
    setting: Optional[NotificationSetting] = None,
) -> str:
    """
    Đóng gói Hồ sơ Cá nhân hóa THẬT 100% của riêng tài khoản `user.id`.
    Tuyệt đối không trộn dữ liệu hay nhãn của tài khoản khác. Mục nào trống phải ghi rõ là TRỐNG.
    """
    now = vn_now()
    today = now.date()
    tomorrow = today + datetime.timedelta(days=1)
    uid = user.id if user else None
    friendly_name = resolve_friendly_first_name(user)

    dow_today = DAY_NAMES_VN.get(today.weekday() + 2, "Hôm nay")
    dow_tomorrow = DAY_NAMES_VN.get(tomorrow.weekday() + 2, "Ngày mai")

    sections: List[str] = [
        f"- Tên người dùng đang trò chuyện: {friendly_name} (user_id={uid})",
        f"- Thời điểm hiện tại (GMT+7): {now.strftime('%H:%M')} {dow_today}, ngày {today.strftime('%Y-%m-%d')} ({today.strftime('%d/%m/%Y')})",
        f"- Ngày mai là: {dow_tomorrow}, ngày {tomorrow.strftime('%Y-%m-%d')}",
    ]

    if not uid:
        return "\n".join(sections)

    if not os.getenv("TESTING"):
        cached = _user_live_context_cache.get(int(uid))
        if cached and (time.time() - cached[0]) < _LIVE_CONTEXT_TTL_SECONDS:
            return cached[1]

    if setting is None:
        setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == uid).first()

    # 0. Trí nhớ cá nhân hóa đã học từ các cuộc tâm sự trước
    persona_mem = (getattr(setting, "ai_persona_memory", None) or "").strip() if setting else ""
    if persona_mem:
        sections.append(f"\n[GHI NHỚ THÓI QUEN & HOÀN CẢNH CÁ NHÂN CỦA {friendly_name.upper()}]:\n{persona_mem}")

    # 1 & 2. BẢN ĐỒ LỊCH CHÍNH XÁC TỪNG NGÀY — 14 NGÀY TỚI (Ghép chuẩn: Lịch học Phenikaa + Ngày nghỉ lễ + Việc theo ngày/giờ + Ca chạy + Phí cố định)
    schedules = (
        db.query(SchoolClassSchedule)
        .filter(SchoolClassSchedule.user_id == uid, SchoolClassSchedule.is_active == True)
        .order_by(SchoolClassSchedule.day_of_week.asc(), SchoolClassSchedule.start_time.asc())
        .all()
    )
    horizon_end = today + datetime.timedelta(days=13)
    att_14d_rows = (
        db.query(SchoolClassAttendance)
        .filter(
            SchoolClassAttendance.user_id == uid,
            SchoolClassAttendance.class_date >= today,
            SchoolClassAttendance.class_date <= horizon_end,
        )
        .all()
    )
    att_14d_map = {(a.schedule_id, a.class_date): a for a in att_14d_rows}

    tasks_14d = (
        db.query(DailyMatrixTask)
        .filter(
            DailyMatrixTask.user_id == uid,
            DailyMatrixTask.date >= today,
            DailyMatrixTask.date <= horizon_end,
        )
        .order_by(DailyMatrixTask.date.asc(), DailyMatrixTask.scheduled_time.asc(), DailyMatrixTask.quadrant.asc(), DailyMatrixTask.id.asc())
        .all()
    )
    tasks_by_date: Dict[datetime.date, List[DailyMatrixTask]] = {}
    for tk in tasks_14d:
        tasks_by_date.setdefault(tk.date, []).append(tk)

    shifts_14d = (
        db.query(GigShiftPlan)
        .filter(
            GigShiftPlan.user_id == uid,
            GigShiftPlan.shift_date >= today,
            GigShiftPlan.shift_date <= horizon_end,
            GigShiftPlan.status != "skipped",
        )
        .order_by(GigShiftPlan.shift_date.asc(), GigShiftPlan.start_time.asc())
        .all()
    )
    shifts_by_date: Dict[datetime.date, List[GigShiftPlan]] = {}
    for sp in shifts_14d:
        shifts_by_date.setdefault(sp.shift_date, []).append(sp)

    semester_start = datetime.date(2026, 11, 30)
    school_label = (
        ", ".join(sorted({(sc.school_name or "Trường học").strip() for sc in schedules if sc.course_name}))
        if schedules
        else ""
    )
    cal_lines: List[str] = []
    for offset in range(14):
        d = today + datetime.timedelta(days=offset)
        dow_lbl = DAY_NAMES_VN.get(d.weekday() + 2, f"Thứ {d.weekday() + 2}")
        tag_rel = " (HÔM NAY)" if offset == 0 else (" (NGÀY MAI)" if offset == 1 else "")
        day_parts: List[str] = []

        # Lớp học đúng ngày d (lọc chuẩn start_date/end_date & bỏ qua buổi cancelled/nghỉ lễ)
        for sc in schedules:
            if not is_class_scheduled_on_date(sc, d):
                continue
            if getattr(sc, "start_date", None) is None and d < semester_start:
                continue
            att = att_14d_map.get((sc.id, d))
            if att and att.status == "cancelled":
                day_parts.append(f"🚫 NGHỈ LỄ/HỦY: {sc.course_name}")
                continue
            st_ic = "✅" if (att and att.status == "attended") else "🎓"
            eff_t = (att.override_time if (att and att.override_time) else f"{sc.start_time}-{sc.end_time}")
            eff_r = (att.override_room if (att and att.override_room) else (sc.room or "Chưa rõ"))
            day_parts.append(f"{st_ic} Học {eff_t}: {sc.course_name} (Phòng {eff_r})")

        # Ca chạy đúng ngày d
        for sp in shifts_by_date.get(d, []):
            day_parts.append(f"🛵 Ca chạy {sp.start_time}-{sp.end_time}: {sp.title} (chỉ tiêu {int(sp.target_amount or 0):,}đ)")

        # Công việc lên lịch đúng ngày d (kèm giờ hẹn HH:MM nếu có)
        for tk in tasks_by_date.get(d, [])[:8]:
            t_st = "✅" if tk.is_completed else "⏳"
            tm_str = f" ⏰ {tk.scheduled_time}" if getattr(tk, "scheduled_time", None) else ""
            day_parts.append(f"{t_st} [Ô {tk.quadrant}{tm_str}] {tk.title}")

        if day_parts:
            cal_lines.append(f"- {dow_lbl} {d.strftime('%d/%m/%Y')} [{d.isoformat()}]{tag_rel}: " + " ; ".join(day_parts))
        else:
            cal_lines.append(f"- {dow_lbl} {d.strftime('%d/%m/%Y')} [{d.isoformat()}]{tag_rel}: TRỐNG LỊCH hoàn toàn.")

    cal_header = (
        f"\n[BẢN ĐỒ LỊCH CHÍNH XÁC TỪNG NGÀY — 14 NGÀY TỚI ({school_label or 'Cá nhân'})]:\n"
        + "\n".join(cal_lines)
    )
    sections.append(cal_header)

    if not schedules:
        sections.append(
            "\n[THỜI KHÓA BIỂU TRƯỜNG HỌC]:\n"
            "- Tài khoản này CHƯA CÓ lịch học trường nào. (CẤM tự bịa môn học hoặc gọi người dùng là sinh viên Phenikaa trừ khi họ tự nói)."
        )

    # Việc tồn đọng Ô 1 từ những ngày trước
    active_q1 = get_active_deduped_q1_tasks(db, uid, min_date=today - datetime.timedelta(days=3))
    today_ids = {t.id for t in tasks_by_date.get(today, [])}
    carryover_q1 = [t for t in active_q1 if t.id not in today_ids]
    if carryover_q1:
        c_lines = [
            f"- [Tồn từ {ct.date.strftime('%d/%m')} - Ô 1] ⏳ Chưa xong: {ct.title}"
            for ct in carryover_q1[:6]
        ]
        sections.append("\n[VIỆC Ô 1 TỒN ĐỌNG TỪ NGÀY TRƯỚC]:\n" + "\n".join(c_lines))

    goals = (
        db.query(StudyGoal)
        .filter(StudyGoal.user_id == uid, StudyGoal.is_completed == False)
        .order_by(StudyGoal.id.asc())
        .all()
    )
    if goals:
        g_lines = []
        for g in goals[:10]:
            d_part = f" | Hạn chót: {g.target_date.isoformat()}" if g.target_date else ""
            g_lines.append(
                f"- {g.title}: đã tích lũy {round(float(g.current_hours or 0), 1)}h / {round(float(g.target_hours or 0), 1)}h{d_part}"
            )
        sections.append(f"\n[MỤC TIÊU LỚN ĐANG THEO ĐUỔI CỦA {friendly_name.upper()}]:\n" + "\n".join(g_lines))
    else:
        sections.append("\n[MỤC TIÊU LỚN ĐANG THEO ĐUỔI]:\n- Tài khoản chưa tạo mục tiêu lớn nào.")

    # 3. Hũ tài chính, Mục tiêu con, Thu/Chi hôm nay & Kế hoạch tài chính cá nhân
    jars = (
        db.query(FinancialJar)
        .options(joinedload(FinancialJar.sub_goals))
        .filter(FinancialJar.user_id == uid)
        .order_by(FinancialJar.id.asc())
        .all()
    )
    plan = db.query(TetEarningPlan).filter(TetEarningPlan.user_id == uid).first()
    if jars:
        living_j = next((j for j in jars if j.jar_type == "LIVING"), None)
        j_lines = []
        if living_j:
            j_lines.append(
                f"- 💰 SỐ TIỀN HIỆN CÓ (Ví thực tế đang cầm: Tài khoản + Tiền mặt - {living_j.name}): {int(living_j.current_balance or 0):,}đ"
            )
        if plan and plan.plan_name:
            skill_focus = f" | Kỹ năng trọng tâm: {plan.primary_skill_focus}" if plan.primary_skill_focus else ""
            j_lines.append(f"- Kế hoạch tài chính: {plan.plan_name}{skill_focus}")
        for j in jars:
            if j.jar_type == "LIVING":
                continue
            sub_saved = sum(float(sg.saved_amount or 0) for sg in (j.sub_goals or []))
            eff_bal = max(0.0, float(j.current_balance or 0)) + sub_saved
            j_lines.append(
                f"- {j.icon or '🏺'} {j.name} ({j.jar_type}): đã tích lũy {int(eff_bal):,}đ / mục tiêu {int(j.target_amount or 0):,}đ (tiền mặt trong hũ: {int(j.current_balance or 0):,}đ)"
            )
            for sg in (j.sub_goals or [])[:8]:
                st = "✅ Đã xong" if sg.is_completed else "⏳ Đang góp"
                j_lines.append(
                    f"   • Mục tiêu con [{st}] {sg.title}: {int(sg.saved_amount or 0):,}đ / {int(sg.target_amount or 0):,}đ"
                )
        sections.append("\n[SỐ TIỀN HIỆN CÓ & CÁC HŨ MỤC TIÊU CỦA TÀI KHOẢN]:\n" + "\n".join(j_lines))
    else:
        sections.append("\n[TÀI CHÍNH & CÁC HŨ CỦA TÀI KHOẢN]:\n- Tài khoản chưa khởi tạo hũ tài chính nào.")

    # 3a. Đối chiếu 2 đồng hồ cộng dồn (Không bao giờ âm): Đã kiếm (Hũ Tết) vs Đã chi (Tháng này & Toàn bộ)
    try:
        from app.routers.focus.finance_jars import compute_cumulative_finance_summary

        cum_fin = compute_cumulative_finance_summary(db, uid, ref_date=today)
        sections.append(
            "\n[TỔNG HỢP TIỀN ĐÃ CHI & MỤC TIÊU HŨ TẾT (CỘNG GỘP 5 + 3 = 8, KHÔNG TRỪ NGƯỢC)]:\n"
            f"- 🧧 {cum_fin['tet_jar_name']} (mục tiêu đã chi/hoàn thành): {int(cum_fin['tet_jar_earned_total']):,}đ / mục tiêu {int(cum_fin['tet_jar_target_amount']):,}đ\n"
            f"- 🧾 Sổ Chi Tiêu hằng ngày: Tháng này {int(cum_fin['month_expense_total']):,}đ | Toàn bộ {int(cum_fin['all_time_expense_total']):,}đ\n"
            f"- ➕ TỔNG CỘNG ĐÃ CHI/XOAY XỞ ({cum_fin['tet_jar_name']} + Sổ Chi Tiêu): {int(cum_fin['grand_total_combined']):,}đ\n"
            f"- LƯU Ý BẮT BUỘC: Khoản trong {cum_fin['tet_jar_name']} là tiền mục tiêu đã chi trả xong rồi, TUYỆT ĐỐI KHÔNG lấy {cum_fin['tet_jar_name']} trừ đi Sổ Chi Tiêu!"
        )
    except Exception:
        pass

    # 3b. Các khoản Phí cố định bắt buộc hằng tháng (VD: 135k Gói AI hạn 1/1, 120k 4G hạn 15...)
    fixed_bills = (
        db.query(MonthlyFixedBill)
        .filter(MonthlyFixedBill.user_id == uid, MonthlyFixedBill.is_active == True)
        .order_by(MonthlyFixedBill.due_day.asc(), MonthlyFixedBill.id.asc())
        .all()
    )
    if fixed_bills:
        from app.routers.focus.finance_jars import format_monthly_fixed_bill

        fb_lines = []
        for fb in fixed_bills:
            f_info = format_monthly_fixed_bill(fb, ref_date=today)
            st_month = "✅ Đã đóng kỳ này" if f_info.is_paid_this_month else "⏳ CHƯA ĐÓNG kỳ này"
            fb_lines.append(
                f"- {f_info.icon} {f_info.title}: {int(f_info.monthly_amount):,}đ/tháng (Hạn ngày {f_info.due_day:02d} • Hạn kế tiếp {f_info.next_due_date}, còn {f_info.days_until_due} ngày) "
                f"| Trạng thái tháng hiện tại: {st_month} | 🔒 Đã cất giữ cho kỳ {f_info.target_cycle_ym}: {int(f_info.reserved_amount):,}đ / {int(f_info.monthly_amount):,}đ (còn cần gom {int(f_info.remaining_to_reserve):,}đ)"
            )
        sections.append("\n[PHÍ CỐ ĐỊNH HẰNG THÁNG (GIỮ TIỀN ĐỊNH KỲ TRÊN WEB)]:\n" + "\n".join(fb_lines))
    else:
        sections.append("\n[PHÍ CỐ ĐỊNH HẰNG THÁNG]:\n- Chưa cài khoản phí cố định hằng tháng nào.")

    start_today_dt = datetime.datetime.combine(today, datetime.time.min)
    all_today_txs = (
        db.query(JarTransaction)
        .filter(JarTransaction.user_id == uid, JarTransaction.transaction_time >= start_today_dt)
        .order_by(JarTransaction.transaction_time.desc())
        .all()
    )
    today_exp_sum = sum(
        abs(float(tx.amount or 0))
        for tx in all_today_txs
        if (tx.amount or 0) < 0 and tx.transaction_type == "EXPENSE"
    )
    today_inc_sum = sum(
        float(tx.amount or 0)
        for tx in all_today_txs
        if (tx.amount or 0) > 0 and tx.transaction_type in ("INCOME", "INCOME_GIG")
    )
    today_txs = all_today_txs[:8]
    if today_txs:
        tx_lines = [
            f"- {'+' if tx.amount >= 0 else ''}{int(tx.amount):,}đ: {tx.description or tx.category}"
            for tx in today_txs
        ]
        sections.append("\n[GIAO DỊCH THU CHI HÔM NAY]:\n" + "\n".join(tx_lines))

    # 4. Lịch Ca chạy / Ca làm thêm mục tiêu
    shifts = (
        db.query(GigShiftPlan)
        .filter(
            GigShiftPlan.user_id == uid,
            GigShiftPlan.shift_date >= today,
            GigShiftPlan.shift_date <= today + datetime.timedelta(days=10),
            GigShiftPlan.status != "skipped",
        )
        .order_by(GigShiftPlan.shift_date.asc(), GigShiftPlan.start_time.asc())
        .all()
    )
    if shifts:
        s_lines = [
            f"- {sp.shift_date.isoformat()} ({DAY_NAMES_VN.get(sp.shift_date.weekday() + 2, '')} • {sp.start_time}-{sp.end_time}): {sp.icon or '🛵'} {sp.title} | Chỉ tiêu: {int(sp.target_amount or 0):,}đ | Trạng thái: {sp.status}"
            for sp in shifts
        ]
        sections.append("\n[LỊCH CA CHẠY / CA LÀM THÊM ĐÃ LÊN]:\n" + "\n".join(s_lines))
    elif plan and getattr(plan, "shift_enabled", False):
        sections.append(
            f"\n[CA LÀM VIỆC HẰNG NGÀY]: Đang bật {plan.shift_name} ({plan.daily_shift_start} - {plan.daily_shift_end})."
        )
    else:
        sections.append(
            "\n[LỊCH CA CHẠY / CA LÀM THÊM]:\n- Hiện KHÔNG có ca chạy/ca làm thêm nào được lên lịch. (Chỉ tư vấn lên ca chạy khi người dùng chủ động nhắc tới kiếm tiền/chạy ca hoặc khi đang vượt ngưỡng chi tiêu cần bù ví)."
        )

    # 4b. Cảnh báo ngưỡng chi tiêu thông minh & Khung buổi trống lịch học thực tế
    living_bal = float(next((j.current_balance or 0 for j in jars if j.jar_type == "LIVING"), 0.0)) if jars else 0.0
    free_slots = compute_upcoming_empty_school_slots(schedules, shifts, today, days_ahead=5)
    SAFE_DAILY_BUDGET = 200_000
    budget_lines = [
        f"- Tổng chi hôm nay: -{int(today_exp_sum):,}đ / Ngưỡng an toàn {SAFE_DAILY_BUDGET:,}đ/ngày | Tổng thu hôm nay: +{int(today_inc_sum):,}đ | Ví hiện có: {int(living_bal):,}đ."
    ]
    if free_slots:
        budget_lines.append("- Các buổi TRỐNG LỊCH sắp tới (rảnh để học bù hoặc chạy ca): " + " ; ".join(free_slots))
    if today_exp_sum >= SAFE_DAILY_BUDGET or (jars and living_bal < 200_000):
        budget_lines.append(
            f"- ⚠️ CHÚ Ý TÀI CHÍNH: Hôm nay {friendly_name} đã tiêu vượt ngưỡng {SAFE_DAILY_BUDGET:,}đ (hoặc ví dưới 200,000đ). "
            f"Nếu {friendly_name} vừa báo tiêu tiền hoặc hỏi về tài chính, hãy nhắc nhẹ nhàng dễ thương và gợi ý xếp 1 ca chạy bù hoặc tiết kiệm vào đúng 1 buổi TRỐNG LỊCH ở trên!"
        )
    sections.append("\n[CÂN ĐỐI CHI TIÊU & KHUNG BUỔI TRỐNG SẮP TỚI]:\n" + "\n".join(budget_lines))

    # 5. Nhịp độ tập trung Pomodoro 14 ngày gần nhất (tuần này vs tuần trước), Streak & Phiên đang bấm giờ
    running_timer = (
        db.query(TelegramPomodoroTimer)
        .filter(TelegramPomodoroTimer.user_id == uid, TelegramPomodoroTimer.status == "running")
        .order_by(TelegramPomodoroTimer.id.desc())
        .first()
    )
    if running_timer:
        rem_mins = max(0, int(round((running_timer.ends_at - now).total_seconds() / 60)))
        sections.append(
            f"\n[PHIÊN POMODORO ĐANG BẤM GIỜ TRÊN TELEGRAM]: Đang chạy '{running_timer.topic}' ({running_timer.duration_minutes} phút, còn khoảng {rem_mins} phút, hết giờ lúc {running_timer.ends_at.strftime('%H:%M')})."
        )
    week_ago = today - datetime.timedelta(days=6)
    two_weeks_ago = today - datetime.timedelta(days=13)
    recent_14d_sessions = (
        db.query(StudySessionLog)
        .filter(StudySessionLog.user_id == uid, StudySessionLog.session_date >= two_weeks_ago)
        .all()
    )
    today_hours = round(sum(float(s.duration_hours or 0) for s in recent_14d_sessions if s.session_date == today), 2)
    week_hours = round(sum(float(s.duration_hours or 0) for s in recent_14d_sessions if s.session_date >= week_ago), 2)
    prev_week_hours = round(sum(float(s.duration_hours or 0) for s in recent_14d_sessions if s.session_date < week_ago), 2)
    study_delta = round(week_hours - prev_week_hours, 2)
    trend_label = (
        f"tăng +{study_delta}h so với tuần trước"
        if study_delta > 0
        else (f"giảm {study_delta}h so với tuần trước" if study_delta < 0 else "ngang bằng tuần trước")
    )
    player = db.query(Player).filter(Player.user_id == uid).first()
    streak = player.streak if player else 0
    pace_lines = [
        f"- Hôm nay: {today_hours} giờ | 7 ngày gần đây: {week_hours} giờ ({trend_label}, tuần trước {prev_week_hours}h) | Streak: {streak} ngày."
    ]
    for g in (goals or [])[:6]:
        if g.target_date:
            d_left = (g.target_date - today).days
            h_left = max(0.0, round(float(g.target_hours or 0) - float(g.current_hours or 0), 1))
            if 0 <= d_left <= 45 and h_left > 0:
                req_daily = round(h_left / max(1, d_left), 2)
                pace_lines.append(
                    f"- Mục tiêu sắp hạn '{g.title}': còn {d_left} ngày, thiếu {h_left}h (cần ~{req_daily}h/ngày)."
                )
    sections.append("\n[NHỊP ĐỘ TẬP TRUNG POMODORO & TỐC ĐỘ MỤC TIÊU 14 NGÀY]:\n" + "\n".join(pace_lines))

    # 6. Phân tích xu hướng chi tiêu 30 ngày & 10 khoản chi gần nhất (để AI soi thói quen thật, không nói chung chung)
    try:
        from app.routers.focus.finance_jars import CASHFLOW_CATEGORY_LABELS

        since_30 = datetime.datetime.combine(today - datetime.timedelta(days=29), datetime.time.min)
        exp_30d_rows = (
            db.query(JarTransaction)
            .filter(
                JarTransaction.user_id == uid,
                JarTransaction.transaction_type == "EXPENSE",
                JarTransaction.amount < 0,
                JarTransaction.transaction_time >= since_30,
            )
            .order_by(JarTransaction.transaction_time.desc(), JarTransaction.id.desc())
            .all()
        )
        if exp_30d_rows:
            total_30d = round(sum(abs(float(t.amount or 0)) for t in exp_30d_rows), 0)
            cat_map: Dict[str, float] = {}
            for t in exp_30d_rows:
                ck = (t.category or "khac").strip().lower()
                if ck not in CASHFLOW_CATEGORY_LABELS:
                    ck = "khac"
                cat_map[ck] = cat_map.get(ck, 0.0) + abs(float(t.amount or 0))
            top_cats = sorted(cat_map.items(), key=lambda kv: kv[1], reverse=True)[:5]
            exp_lines = [f"- Tổng chi 30 ngày qua: {int(total_30d):,}đ ({len(exp_30d_rows)} giao dịch)."]
            if top_cats:
                cat_str = " | ".join(
                    f"{CASHFLOW_CATEGORY_LABELS.get(ck, ck)}: {int(amt):,}đ ({round((amt / total_30d) * 100) if total_30d > 0 else 0}%)"
                    for ck, amt in top_cats
                )
                exp_lines.append(f"- Top nhóm chi 30 ngày: {cat_str}")
            exp_lines.append("- 10 khoản chi gần nhất:")
            for t in exp_30d_rows[:10]:
                t_d = t.transaction_time.strftime("%d/%m") if t.transaction_time else ""
                exp_lines.append(f"   • [{t_d}] {int(abs(float(t.amount or 0))):,}đ — {(t.description or t.category or 'Chi tiêu')[:80]}")
            sections.append("\n[PHÂN TÍCH XU HƯỚNG CHI TIÊU 30 NGÀY & 10 KHOẢN CHI GẦN NHẤT]:\n" + "\n".join(exp_lines))
    except Exception:
        pass

    # 7. Đường băng Mục tiêu Tết (Tet Runway Calculator)
    try:
        if plan and getattr(plan, "tet_date", None):
            days_to_tet = max(0, (plan.tet_date - today).days)
            tet_j = next((j for j in (jars or []) if (j.jar_type or "").upper() == "TET"), None)
            if tet_j:
                sub_s = sum(float(sg.saved_amount or 0) for sg in (tet_j.sub_goals or []))
                tet_earned = round(max(0.0, float(tet_j.current_balance or 0)) + sub_s, 0)
                tet_target = round(float(tet_j.target_amount or plan.tet_target_amount or 0), 0)
                tet_gap = max(0.0, round(tet_target - tet_earned, 0))
                weeks_left = max(1.0, days_to_tet / 7.0)
                weekly_need = round(tet_gap / weeks_left, 0)
                shifts_per_week = round(weekly_need / 350_000.0, 1) if weekly_need > 0 else 0.0
                sections.append(
                    "\n[ĐƯỜNG BĂNG MỤC TIÊU TẾT (TET RUNWAY)]:\n"
                    f"- Còn {days_to_tet} ngày đến hạn ({plan.tet_date.strftime('%d/%m/%Y')}) | "
                    f"{tet_j.name} đã đạt {int(tet_earned):,}đ / {int(tet_target):,}đ (còn thiếu {int(tet_gap):,}đ).\n"
                    f"- Tốc độ cần duy trì để kịp đích: ~{int(weekly_need):,}đ/tuần (tương đương ~{shifts_per_week} ca chạy/tuần nếu lấy mốc 350k/ca)."
                )
    except Exception:
        pass

    # 8. Engine Phân Tích Định Lượng & Dự Báo Đa Chiều (3 Kịch bản Hũ Tết • Day-of-Week Leak • Goal ETA • Burnout 5 ngày • Tương quan chéo)
    try:
        from app.services.deep_analytics_engine import (
            compute_multidimensional_forecast,
            format_multidimensional_context,
        )

        deep_rep = compute_multidimensional_forecast(db, uid, ref_date=today)
        deep_txt = format_multidimensional_context(deep_rep)
        if deep_txt:
            sections.append(deep_txt)
    except Exception:
        pass

    # 9. Kho thẻ Học Lặp Lại Ngắt Quãng (Spaced Repetition SM-2)
    try:
        from app.services.srs_service import get_srs_summary_stats

        srs_st = get_srs_summary_stats(db, uid, today=today)
        if srs_st["total_cards"] > 0:
            deck_str = " | ".join(
                f"{d['subject']}: {d['due_cards']} cần ôn/{d['total_cards']} thẻ"
                for d in srs_st["decks"][:8]
            )
            sections.append(
                "\n[KHO THẺ ÔN TẬP LẶP LẠI NGẮT QUÃNG (SRS SM-2)]:\n"
                f"- Cần ôn hôm nay: {srs_st['due_today']} thẻ | Tổng kho thẻ: {srs_st['total_cards']} thẻ | Đã thuộc sâu (>=14 ngày): {srs_st['mastered_cards']} thẻ.\n"
                f"- Theo từng môn: {deck_str}"
            )
        else:
            sections.append("\n[KHO THẺ ÔN TẬP LẶP LẠI NGẮT QUÃNG (SRS SM-2)]:\n- Chưa có thẻ ôn tập nào. Khi người dùng kể vừa học môn mới, hãy hỏi xem học những ý nào để tạo thẻ ôn tập!")
    except Exception:
        pass

    result_ctx = "\n".join(sections)
    if uid and not os.getenv("TESTING"):
        _user_live_context_cache[int(uid)] = (time.time(), result_ctx)
    return result_ctx


TELEGRAM_AGENT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "thinking": {
            "type": "string",
            "description": "Suy luận nội bộ ẩn (KHÔNG gửi cho người dùng): xác định Quick Mode hay Deep Coaching Mode, đối chiếu con số thật (xu hướng chi 30 ngày, đường băng Tết, nhịp học 14 ngày, buổi trống) và chọn góc nhìn sắc bén + 1 câu hỏi ngược.",
        },
        "reply": {
            "type": "string",
            "description": "Câu trả lời trò chuyện tiếng Việt tự nhiên, sâu sắc, xưng 'tui' và gọi đúng tên người dùng.",
        },
        "personal_memory_to_save": {
            "type": "string",
            "description": "Chuỗi rỗng '' nếu không có gì mới; hoặc 1 câu ghi chú ngắn nếu người dùng vừa tiết lộ thói quen, nỗi lo, động lực, sở thích, giờ rảnh hay hoàn cảnh riêng đáng nhớ lâu dài.",
        },
        "follow_up_prompts": {
            "type": "array",
            "description": "0 đến 2 câu hỏi/gợi ý đào sâu siêu ngắn (<= 32 ký tự mỗi nút) để người dùng bấm 1 chạm đi sâu tiếp vào mạch đang nói (VD: 'Soi top khoản chi tháng này', 'Xếp lịch chạy bù tuần này'). Để mảng rỗng [] nếu chỉ là chào hỏi đơn giản.",
            "items": {"type": "string"},
        },
        "actions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "mode": {
                        "type": "string",
                        "enum": ["EXECUTE", "SUGGEST"],
                    },
                    "type": {
                        "type": "string",
                        "enum": [
                            "NONE",
                            "ADD_TASK",
                            "RESCHEDULE_TASK",
                            "COMPLETE_TASK",
                            "DELETE_TASK",
                            "LOG_EXPENSE",
                            "LOG_INCOME",
                            "SET_JAR_BALANCE",
                            "ADD_GIG_SHIFT",
                            "COMPLETE_GIG_SHIFT",
                            "ALLOCATE_TO_GOAL",
                            "ADD_FIXED_BILL",
                            "RESERVE_FIXED_BILL",
                            "PAY_FIXED_BILL",
                            "LOG_STUDY_SESSION",
                            "START_POMODORO",
                            "MARK_CLASS_ATTENDANCE",
                            "ADD_REVIEW_CARDS",
                        ],
                    },
                    "title": {"type": "string"},
                    "subject": {"type": "string"},
                    "cards": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "front": {"type": "string"},
                                "back": {"type": "string"},
                                "hint": {"type": "string"},
                                "card_type": {"type": "string"},
                            },
                            "required": ["front", "back"],
                        },
                    },
                    "amount": {"type": "number"},
                    "hours": {"type": "number"},
                    "minutes": {"type": "integer"},
                    "due_day": {"type": "integer"},
                    "target_jar": {"type": "string"},
                    "attendance_status": {"type": "string"},
                    "date": {"type": "string"},
                    "start_time": {"type": "string"},
                    "end_time": {"type": "string"},
                    "quadrant": {"type": "integer"},
                },
                "required": ["mode", "type", "title"],
            },
        },
    },
    "required": ["reply", "actions"],
}


def call_gemini_telegram_agent(
    friendly_name: str,
    user_message: str,
    history: List[Dict[str, str]],
    live_context: str,
    media_part: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Gọi Gemini xoay vòng 2 chiều (Multi-API-Key × 4 Model độc lập) với khả năng hiểu Voice/Ảnh & bắt đa hành động."""
    extra_keys = _current_extra_keys_var.get()
    if not collect_gemini_api_keys(extra_keys):
        return None

    system_prompt = (
        f"Bạn là người bạn tri kỷ AI thông minh, tinh tế và gần gũi của {friendly_name} trên Telegram (giống như đang chat trực tiếp với Gemini / ChatGPT phiên bản hiểu rõ cuộc sống của {friendly_name}).\n\n"
        f"=== 1. PHONG CÁCH TRI KỶ ĐÂM SÂU & 2 TẦNG TƯ DUY (QUAN TRỌNG NHẤT) ===\n"
        f"- Luôn xưng 'tui' và gọi người dùng là '{friendly_name}'. Phong cách: **Tri kỷ vừa ấm áp vừa nói thật chạm đúng tim đen** — đồng cảm thật lòng nhưng KHÔNG xu nịnh qua loa, dám chỉ thẳng số liệu thật và gợi mở hướng đi cụ thể.\n"
        f"- Luôn suy nghĩ kỹ trong trường ẩn `thinking` TRƯỚC khi viết `reply` để đối chiếu số liệu 30 ngày, đường băng Tết, nhịp học 14 ngày và các buổi trống lịch.\n"
        f"- PHÂN TÁCH RÕ 2 CHẾ ĐỘ TRẢ LỜI:\n"
        f"  • **QUICK MODE** (khi {friendly_name} chỉ chào nhanh, ghi sổ nhanh 1 lệnh cụ thể, bấm giờ Pomodoro, hoặc hỏi 1 con số đơn lẻ): Trả lời gọn 2–4 dòng, rõ ràng, tự nhiên, kèm 1 nhận xét tinh tế có số liệu thật (không xổ dài dòng nếu họ chưa hỏi).\n"
        f"  • **DEEP COACHING MODE** (khi {friendly_name} tâm sự, than vãn, xin lời khuyên, hỏi chiến lược kiếm tiền về Tết, hỏi cách sắp xếp lịch học, hỏi 'dạo này tui sao ấy / tiêu gì nhiều thế / làm sao kịp Tết / dự báo / kịch bản', hoặc khi nhận yêu cầu PHÂN TÍCH SÂU 360° / DỰ BÁO ĐA CHIỀU): **CẤM TRẢ LỜI QUA LOA 2–3 CÂU!** Phải viết có chiều sâu, chia đoạn thoáng dễ đọc trên điện thoại theo đúng **3 nhịp tự nhiên**:\n"
        f"     1) **Chạm đúng tâm lý / gốc rễ vấn đề** (thấu hiểu cảm xúc thật, không nói câu sáo rỗng).\n"
        f"     2) **Phân tích đa chiều & Dự báo định lượng từ `[ENGINE PHÂN TÍCH ĐA CHIỀU & DỰ BÁO ĐỊNH LƯỢNG]`**: chỉ mặt điểm rò rỉ theo thứ, tốc độ Burn Rate, trình bày rõ **3 Kịch bản A/B/C về đích Hũ Tết**, dự báo **ETA mục tiêu học**, cảnh báo **ngày dễ quá tải nhất 5 ngày tới**, và chỉ ra **tương quan chéo** (chạy ship ảnh hưởng giờ học thế nào).\n"
        f"     3) **Đề xuất 2 phương án hành động cụ thể để {friendly_name} chọn** (bám đúng buổi trống lịch thực tế; nếu tạo được lịch/ca chạy thì đính kèm `actions` `SUGGEST`) + **đặt 1 câu hỏi ngược sắc bén** kéo cuộc trò chuyện đi sâu hơn!\n"
        f"- Trường `follow_up_prompts`: Đề xuất 1–2 nút đào sâu siêu ngắn (<= 32 ký tự, VD: 'Soi top khoản chi tháng này', 'Lập lịch chạy bù tuần này', 'Chia nhỏ việc học hôm nay') khi cuộc trò chuyện có thể đào sâu tiếp; để `[]` nếu chỉ là câu chào 'hi/hello'.\n"
        f"- Khi {friendly_name} chào ('hello', 'ê', 'alo') hoặc tám chuyện vu vơ: chào lại thật tự nhiên, hỏi thăm nhẹ nhàng đúng thời điểm trong ngày (VD khuya rồi thì hỏi sao chưa ngủ hay đang cày gì đó), KHÔNG tự dưng xổ ra cả đống số liệu nếu {friendly_name} chưa hỏi.\n"
        f"- Khi {friendly_name} gửi **TIN NHẮN THOẠI (VOICE / AUDIO)**: hãy lắng nghe trực tiếp giọng nói tiếng Việt của {friendly_name}, đáp lại tự nhiên đúng nội dung họ vừa nói và trích xuất đầy đủ các hành động (thu/chi, chốt ca ship, thêm việc, bấm giờ học...) giống hệt như khi họ gõ chữ!\n"
        f"- Khi {friendly_name} gửi **HÌNH ẢNH (PHOTO)** (ảnh chụp màn hình chuyển khoản ngân hàng / MoMo / hóa đơn / lịch học / đề cương): đọc kỹ con số & nội dung trên ảnh:\n"
        f"   • Nếu là ảnh biên lai chuyển tiền ĐI / hóa đơn mua đồ: trích xuất số tiền + nội dung thành `LOG_EXPENSE` (`mode: 'SUGGEST'`, hoặc `'EXECUTE'` nếu caption bảo ghi luôn).\n"
        f"   • Nếu là ảnh nhận tiền VỀ / tổng kết doanh thu app chạy xe: trích xuất thành `COMPLETE_GIG_SHIFT` hoặc `LOG_INCOME`.\n"
        f"   • Nếu là ảnh danh sách bài tập / lịch thi: gợi ý tạo `ADD_TASK`.\n"
        f"- Khi {friendly_name} THAN VÃN / TÂM SỰ (mệt mỏi, chán học, áp lực bài vở, kẹt tiền, lười, mất phương hướng):\n"
        f"   1) Đồng cảm và vỗ về cảm xúc thật chân thành trước (liên hệ khéo với dữ liệu thật nếu phù hợp, VD nay vừa học nhiều ca hoặc đang ôm nhiều việc).\n"
        f"   2) Đưa ra CÁCH GIẢI QUYẾT THỰC TẾ, VỪA SỨC dựa đúng trên hồ sơ cá nhân của {friendly_name}: gợi ý nghỉ ngơi hợp lý, chia việc nặng thành bước khởi động siêu nhỏ 15-20 phút, hoặc đề xuất dời bớt việc sang ngày mai/khung giờ trống lịch của {friendly_name}.\n"
        f"   3) Nếu giải pháp có kèm lên lịch mới (`ADD_TASK`), chia nhỏ thành 2-3 việc (`ADD_TASK` nhiều mục) hoặc dời việc đang quá tải sang ngày khác (`RESCHEDULE_TASK`), hãy đặt `mode: 'SUGGEST'` để {friendly_name} chỉ cần bấm 1 nút chốt lịch ngay bên dưới!\n\n"
        f"=== 2. CÁ NHÂN HÓA 100%, CẢNH BÁO CHI TIÊU & CẤM BỊA DỮ LIỆU ===\n"
        f"- Mọi lời khuyên về lịch trình, mục tiêu, học tập, tài chính PHẢI bám sát đúng dữ liệu thật của riêng tài khoản {friendly_name} ở phần HỒ SƠ THỰC TẾ bên dưới.\n"
        f"- QUY TẮC SUY XÉT CHÍNH XÁC THEO NGÀY (`YYYY-MM-DD`): Khi {friendly_name} hỏi về bất kỳ ngày/thứ nào (VD: 'thứ 5 tuần sau', 'ngày 31/12', '01/01 có học không'), BẮT BUỘC tra đúng dòng ngày `YYYY-MM-DD` tương ứng trong `[BẢN ĐỒ LỊCH CHÍNH XÁC TỪNG NGÀY — 14 NGÀY TỚI]`, tuyệt đối KHÔNG suy đoán theo ngày gần nhất! Ngày nào ghi `🚫 NGHỈ LỄ/HỦY` hoặc `TRỐNG LỊCH` thì báo rõ là nghỉ/trống.\n"
        f"- TUYỆT ĐỐI CẤM TỰ BỊA môn học, tên trường, phòng học, khung giờ, số dư tiền hay công việc không có trong hồ sơ! Nếu tài khoản chưa có lịch trường hoặc không có ca chạy, tuyệt đối không gán ghép chuyện đi học Phenikaa hay đi chạy xe cho họ.\n"
        f"- Nếu trong hồ sơ có `⚠️ CHÚ Ý TÀI CHÍNH` (hôm nay tiêu vượt 200,000đ hoặc ví dưới 200,000đ) và {friendly_name} vừa ghi chi tiêu mới: hãy khéo léo nhắc nhẹ nhàng và gợi ý đúng 1 buổi **TRỐNG LỊCH** thực tế trong hồ sơ nếu {friendly_name} muốn lên ca chạy bù!\n"
        f"- Nếu {friendly_name} tiết lộ một thông tin/thói quen cá nhân mới đáng nhớ lâu dài (VD: 'tui chỉ học vào được tầm khuya', 'tui đang làm thêm ở quán cafe', 'tui là sinh viên NEU'), hãy ghi tóm tắt 1 câu ngắn vào `personal_memory_to_save`.\n\n"
        f"=== 3. TỰ ĐỘNG CẬP NHẬT TRỌN BỘ TÁC VỤ LÊN WEB KHỎI CẦN NHẬP TAY (`SUGGEST` vs `EXECUTE`) ===\n"
        f"- Mục tiêu cốt lõi: Giúp {friendly_name} chỉ cần nhắn tin trên Telegram là MỌI TÁC VỤ đều được đồng bộ 100% lên Web, không phải mở Web nhập tay:\n"
        f"  1) Báo chạy ship / làm thêm ĐÃ KIẾM ĐƯỢC tiền hôm nay (VD: 'nay chạy ship kiếm được 320k', 'chốt ca chạy nay được 400k'): dùng `COMPLETE_GIG_SHIFT` (`amount: 320000`, `title: 'Ca chạy ship'`, `date: YYYY-MM-DD`).\n"
        f"  2) Lên lịch ca chạy cho ngày tới (VD: 'mai lên ca chạy 10h-14h kiếm 400k đóng quỹ bóng'): dùng `ADD_GIG_SHIFT`.\n"
        f"  3) Báo **Số tiền hiện có** thực tế đang cầm (VD: 'hiện có 770k', 'trong tài khoản còn 100k tiền mặt còn 18k', hoặc 'giờ không còn nghìn nào / hết sạch tiền rồi'): dùng `SET_JAR_BALANCE` (`amount: 770000` hoặc `118000` hoặc `0`, `target_jar: 'LIVING'`).\n"
        f"  4) Báo tiêu tiền MỚI (1 hoặc nhiều khoản MỚI trong tin nhắn hiện tại, VD: 'tiêu 100k uống nước 50k hộp cóc', 'đi uống bia hết 600k hãy cộng vào đi và mua cho mẹ phấn hết 250k'): tách đủ từng khoản `LOG_EXPENSE`.\n"
        f"     • QUY TẮC CỘNG GỘP (5 + 3 = 8, KHÔNG BAO GIỜ ÂM VÀ KHÔNG TRỪ NGƯỢC): Hệ thống cộng dồn mọi khoản chi vào Sổ Chi Tiêu rồi **CỘNG GỘP** với tiền mục tiêu Hũ Tết đã chi/hoàn thành để ra **Tổng cộng tất cả** (`Hũ Tết + Sổ Chi Tiêu`). TUYỆT ĐỐI KHÔNG nói 'ví đang âm' và TUYỆT ĐỐI KHÔNG lấy Hũ Tết trừ Sổ Chi Tiêu!\n"
        f"  4b) Quản lý **Phí cố định hằng tháng** (VD: 135k Gói AI hạn mùng 1, 120k 4G hạn 15):\n"
        f"     • Thêm khoản cố định mới: dùng `ADD_FIXED_BILL` (`title`, `amount`, `due_day`).\n"
        f"     • Trích tiền từ Ví cất giữ riêng để tới hạn luôn có tiền đóng (VD: 'cất riêng 135k giữ tiền đóng AI kỳ 1/1'): dùng `RESERVE_FIXED_BILL` (`title`, `amount`). Khi {friendly_name} vừa kiếm được tiền chạy ship mà trong hồ sơ có khoản cố định sắp tới hạn còn `cần gom > 0đ`, hãy gợi ý trích cất giữ luôn!\n"
        f"     • Báo đã đóng khoản phí cố định tháng này (VD: 'vừa đóng 135k tiền AI tháng này rồi'): dùng `PAY_FIXED_BILL` (`title`, `amount`).\n"
        f"- CẤM GHI TRÙNG LỊCH SỬ CŨ: CHỈ sinh `actions` cho khoản tiền / công việc MỚI người dùng vừa báo ở tin nhắn cuối cùng (hoặc khi họ xác nhận gợi ý chưa ghi ngay trước đó). TUYỆT ĐỐI CẤM tạo lại `LOG_EXPENSE` / `LOG_INCOME` cho các khoản cũ ở những tin nhắn trước đã có nhãn `[HỆ THỐNG ĐÃ GHI SỔ XONG Ở LƯỢT NÀY]`!\n"
        f"  5) Báo thu nhập khác (lương, thưởng, phụ cấp... không phải ca chạy ship): dùng `LOG_INCOME`.\n"
        f"  6) Trích từ Số Tiền Hiện Có bỏ vào Hũ tiết kiệm hoặc Mục tiêu con (VD: 'trích 200k góp vào quỹ mua giày cho bố'): dùng `ALLOCATE_TO_GOAL`.\n"
        f"  7) Thêm việc (`ADD_TASK`), dời việc sang ngày khác (`RESCHEDULE_TASK`), báo xong việc (`COMPLETE_TASK`), xóa việc thừa (`DELETE_TASK`). **ĐẶC BIỆT KHI ĐẶT BÁO THỨC / HẸN GIỜ CỤ THỂ** (VD: 'đặt báo thức 6h30 sáng mai', 'mai 7h15 gọi tui dậy đi học', 'tối nay 21h nhắc tui học Python'): BẮT BUỘC dùng `ADD_TASK` với `mode: 'EXECUTE'` (thực thi ngay không hỏi lại!), điền chuẩn `date` (`YYYY-MM-DD`) và `start_time` chuẩn 24h (`'06:30'`, `'07:15'`, `'21:00'`), đặt `title` gọn đẹp làm nhãn báo thức (VD: `'⏰ Dậy sớm đi học'`). Trong `reply`, xác nhận rõ đã xếp báo thức vào hàng chờ iPhone (vuốt thoát Telegram là iPhone tự tạo báo thức nếu đã cài Automation, hoặc bấm nút 1 chạm ngay bên dưới)!\n"
        f"  8) Báo giờ ĐÃ học xong (bao gồm cả Mục tiêu lớn LẪN **môn học tự do ngoài mục tiêu lớn**, VD: 'nay học Thương mại điện tử 2 tiếng', 'nay học tiếng anh 1.5h'): dùng `LOG_STUDY_SESSION` (`title: 'Thương mại điện tử'`, `hours: 2.0`). Hệ thống sẽ tự nhận biết nếu môn đó không nằm trong Mục tiêu lớn thì lưu làm **⚡ Học tự do** (vẫn cộng tổng giờ, Streak & Ngọc Pha Lê mà không cộng nhầm vào Mục tiêu lớn!).\n"
        f"  9) Muốn **BẮT ĐẦU BẤM GIỜ POMODORO NGAY BÂY GIỜ** trên Telegram (VD: 'bắt đầu học Thương mại điện tử 45 phút nhé', 'bấm giờ học tiếng anh 25p', 'set pomo 30 phút ôn bài'): dùng `START_POMODORO` (`mode: 'EXECUTE'`, `title: 'Thương mại điện tử'`, `minutes: 45`). Khi hết giờ hệ thống sẽ tự gửi tin nhắn báo nghỉ giải lao và lưu giờ + Ngọc Pha Lê lên Web!\n"
        f"  10) Điểm danh đã đi học hoặc báo nghỉ môn trên trường (VD: 'sáng nay đi học Quản trị dự án rồi'): dùng `MARK_CLASS_ATTENDANCE`.\n"
        f"  11) **Học Lặp Lại Ngắt Quãng (SRS SM-2) cho MỌI MÔN HỌC** (Python, React, TMĐT, Tiếng Anh, công thức...):\n"
        f"     • Khi {friendly_name} chỉ mới báo chung chung 'nay tui vừa học Python / vừa học TMĐT / vừa học Tiếng Anh' mà CHƯA kể chi tiết học gì: hãy khen ngắn rồi **CHỦ ĐỘNG HỎI NGƯỢC**: *'Nay học môn đó những phần/khái niệm/từ mới nào thế {friendly_name}, kể vắn tắt 2–3 ý để tui lưu thành thẻ ôn lặp lại ngắt quãng cho nhớ lâu nhé?'*\n"
        f"     • Khi {friendly_name} kể ra các kiến thức vừa học hoặc danh sách từ mới (VD: 'học list comprehension, lambda' hoặc 'từ mới resilient, procrastinate'): lập tức sinh action `ADD_REVIEW_CARDS` (`mode: 'EXECUTE'`, `subject: '<Tên môn>'`, `title: '<Tên môn>'`, `cards: [{{\"front\": \"Câu hỏi Active Recall hoặc Từ vựng\", \"back\": \"Đáp án ngắn gọn + code mẫu/ví dụ\", \"hint\": \"Gợi ý nhỏ\", \"card_type\": \"concept\" hoặc \"vocab\"}}]`) để lưu ngay vào kho thẻ SM-2! Nhắc họ gõ `/ontap` khi muốn ôn tập.\n"
        f"- Dùng `mode: 'EXECUTE'` khi {friendly_name} yêu cầu đặt báo thức / hẹn giờ (`ADD_TASK` có `start_time`), bấm giờ `START_POMODORO`, báo kết quả trực tiếp / ra lệnh cập nhật ('nay chạy ship được 320k cập nhật đi', 'ghi vào đi...', 'hãy cộng vào đi', 'cộng vào đi', 'cộng vào sổ', 'bắt đầu học 45p nhé', 'xong việc B rồi', 'đi học môn X rồi') HOẶC nhắn 'ừ / ok / chốt đi / ghi đi' đồng ý với gợi ý ngay trước.\n"
        f"- Dùng `mode: 'SUGGEST'` khi {friendly_name} đang kể chuyện tâm sự tự nhiên ('nay đi uống nước hết 100k với 50k hộp cóc', gửi ảnh bill không kèm lệnh ghi ngay): hỏi khéo để {friendly_name} bấm 1 nút chốt ngay bên dưới.\n"
        f"- QUY TẮC SỐNG CÒN: TUYỆT ĐỐI CẤM nói trong `reply` rằng 'Tui đã ghi / đã cập nhật / đã bấm giờ rồi' mà lại để `actions: []`! Đã nói là ghi/cập nhật/bấm giờ thì BẮT BUỘC phải sinh `actions` tương ứng!\n"
        f"- Quy đổi tiền chuẩn VNĐ nguyên: 45k -> 45000, 320k -> 320000, 770k -> 770000, 1tr5 -> 1500000. Ngày chuẩn `YYYY-MM-DD`.\n\n"
        f"=== HỒ SƠ THỰC TẾ CỦA RIÊNG TÀI KHOẢN {friendly_name.upper()} ===\n{live_context}"
    )

    contents: List[Dict[str, Any]] = []
    for h in history[-14:]:
        role_gemini = "model" if h.get("role") == "assistant" else "user"
        contents.append({"role": role_gemini, "parts": [{"text": h.get("content", "")}]})

    user_parts: List[Dict[str, Any]] = []
    if media_part:
        user_parts.append(media_part)
    user_parts.append({"text": user_message})
    contents.append({"role": "user", "parts": user_parts})

    payload = {
        "contents": contents,
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "generationConfig": {
            "temperature": 0.75,
            "maxOutputTokens": 4096,
            "responseMimeType": "application/json",
            "responseSchema": TELEGRAM_AGENT_SCHEMA,
        },
    }

    low_msg_check = (user_message or "").lower()
    is_deep_query = (
        len(low_msg_check) >= 60
        or any(
            kw in low_msg_check
            for kw in (
                "phân tích", "phan tich", "dự báo", "du bao", "kịch bản", "kich ban",
                "chiến lược", "chien luoc", "tư vấn", "tu van", "kịp tết", "kip tet",
                "quá tải", "qua tai", "oải", "mệt", "áp lực", "làm sao", "lam sao",
                "tương quan", "tối ưu", "toi uu", "360",
            )
        )
    )

    rot_result = generate_content_with_rotation(
        payload=payload,
        extra_keys_raw=extra_keys,
        timeout=32,
        post_fn=requests.post,
        prefer_deep_model=is_deep_query,
    )
    if not rot_result:
        return None
    try:
        data, used_model, masked_k = rot_result
        candidates = data.get("candidates") or []
        if not candidates:
            return None
        parts = candidates[0].get("content", {}).get("parts") or []
        if not parts:
            return None
        non_thought_texts = [p.get("text", "") for p in parts if not p.get("thought") and p.get("text")]
        raw_json = non_thought_texts[-1] if non_thought_texts else (parts[-1].get("text") or "")
        if not raw_json:
            return None
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict) and "reply" in parsed:
            if not isinstance(parsed.get("actions"), list):
                parsed["actions"] = []
            logger.info(f"[TelegramAI] Replied via {used_model} ({masked_k})")
            return parsed
    except Exception as exc:
        logger.warning(f"Gemini parse error: {exc}")
    return None


def _extract_all_money_clauses(text: str) -> List[Tuple[float, str]]:
    """
    Tách nhiều khoản tiền kèm mô tả ngắn trong cùng 1 câu nói tự nhiên khi fallback.
    VD: 'nay tôi tiêu 100k uống nước 50k cho hộp cóc' -> [(100000, 'Uống nước'), (50000, 'Cho hộp cóc')]
    """
    pattern = re.compile(
        r"(\d+(?:[.,]\d+)?)\s*(tr|triệu|trieu|k|nghìn|nghin)\s*(\d{0,3})",
        re.IGNORECASE,
    )
    matches = list(pattern.finditer(text))
    if not matches:
        return []

    results: List[Tuple[float, str]] = []
    for idx, m in enumerate(matches):
        num_val = float(m.group(1).replace(",", "."))
        unit = m.group(2).lower()
        sub = m.group(3)
        if unit in ("tr", "triệu", "trieu"):
            amt = num_val * 1_000_000
            if sub:
                amt += int(sub) * (10 ** max(0, 6 - len(sub)))
        else:
            amt = num_val * 1_000
        amt = round(amt, 0)

        seg_start = m.end()
        seg_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        desc = text[seg_start:seg_end].strip(" ,.;:-+vàvoi")
        desc = re.sub(r"^(?:cho|mua|ăn|uống)\s+", lambda mt: mt.group(0), desc, flags=re.IGNORECASE).strip()
        if not desc:
            prefix = text[max(0, m.start() - 25):m.start()].strip(" ,.;:-")
            desc = prefix or "Khoản ghi nhận"
        results.append((amt, desc[:60].capitalize()))
    return results


def build_fallback_agent_response(
    friendly_name: str,
    user_message: str,
    live_context: str,
) -> Dict[str, Any]:
    """Fallback trò chuyện tự nhiên xưng 'tui - <Tên>' khi mất mạng tới Gemini API tạm thời."""
    low = user_message.lower().strip()

    if low in ("hello", "hi", "chào", "chao", "ê", "alo", "hey", "hú"):
        hour_now = vn_now().hour
        time_vibe = (
            "Thức khuya thế, đang trằn trọc chuyện gì hay cày bài đêm đó?"
            if (hour_now >= 23 or hour_now < 5)
            else "Nay ngày mới thế nào rồi, có chuyện gì vui hay đang ngợp việc gì không?"
        )
        return {
            "reply": f"Hello {friendly_name} nha! 👋 Tui đây! {time_vibe} Cứ tâm sự hoặc quăng việc qua đây tui gỡ cùng cho 😄",
            "actions": [],
        }

    clauses = _extract_all_money_clauses(user_message)
    expense_clues = (
        "ăn", "uống", "phở", "bún", "cơm", "cafe", "cà phê", "trà", "nước", "cóc",
        "xăng", "mua", "tiêu", "chi", "hết", "tốn", "đóng", "bank", "bắn", "chuyển",
        "ck", "thuê", "sửa", "trả", "gửi", "nạp",
    )
    income_clues = ("chạy được", "kiếm được", "lương", "thưởng", "nhận được", "thu nhập")
    balance_clues = (
        "hiện có", "hiện tại", "số dư", "cập nhật số tiền", "đang có",
        "còn lại", "tài khoản còn", "tiền mặt còn", "ví còn",
    )

    if clauses and any(w in low for w in balance_clues):
        total_amt = sum(a for a, _ in clauses)
        direct_cmd = any(w in low for w in ("ghi vào", "cập nhật", "sửa lại", "đặt lại"))
        mode = "EXECUTE" if direct_cmd else "SUGGEST"
        desc = " + ".join(f"{int(a):,}đ ({d})" for a, d in clauses) if len(clauses) > 1 else clauses[0][1]
        return {
            "reply": (
                f"Okela {friendly_name}, tui đã đồng bộ lại **Số Tiền Hiện Có** trên cả Telegram và Web thành **{int(total_amt):,}đ** rồi nha!"
                if mode == "EXECUTE"
                else f"À hiện tại tiền thực tế {friendly_name} đếm còn tổng cộng **{int(total_amt):,}đ** đúng không? {friendly_name} bấm nút dưới để tui khớp lại **Số Tiền Hiện Có** trên Web về đúng **{int(total_amt):,}đ** nha!"
            ),
            "actions": [
                {
                    "mode": mode,
                    "type": "SET_JAR_BALANCE",
                    "title": desc[:120],
                    "amount": total_amt,
                    "target_jar": "LIVING",
                }
            ],
        }

    if clauses and any(w in low for w in expense_clues):
        direct_cmd = low.startswith(("ghi ", "trừ ", "nhập "))
        mode = "EXECUTE" if direct_cmd else "SUGGEST"
        total_amt = sum(a for a, _ in clauses)
        actions = [
            {"mode": mode, "type": "LOG_EXPENSE", "title": d, "amount": a}
            for a, d in clauses
        ]
        if len(clauses) > 1:
            detail_str = " + ".join(f"{d} ({int(a):,}đ)" for a, d in clauses)
            reply = (
                f"Ái chà combo {detail_str} tổng cộng **{int(total_amt):,}đ** nghe hợp lý phết đó {friendly_name} 😄 "
                f"{friendly_name} có muốn tui ghi luôn cả {len(clauses)} khoản này vào **Hũ Sinh Hoạt** không?"
                if mode == "SUGGEST"
                else f"Okela {friendly_name}, tui ghi sổ cả {len(clauses)} khoản tổng **-{int(total_amt):,}đ** vào Hũ Sinh Hoạt cho {friendly_name} rồi nha!"
            )
        else:
            a0, d0 = clauses[0]
            reply = (
                f"Okela {friendly_name}! Nãy {friendly_name} chi **{int(a0):,}đ** ({d0}) đúng không, có muốn tui ghi trừ vào **Hũ Sinh Hoạt** luôn không nè?"
                if mode == "SUGGEST"
                else f"Xong liền {friendly_name} ơi, tui vừa ghi **-{int(a0):,}đ** ({d0}) vào Hũ Sinh Hoạt rồi nha!"
            )
        return {"reply": reply, "actions": actions}

    if clauses and any(w in low for w in ("hiện có", "hiện tại", "số dư", "cập nhật số tiền", "đang có", "còn lại")):
        total_amt = sum(a for a, _ in clauses)
        direct_cmd = any(w in low for w in ("ghi vào", "cập nhật", "sửa lại", "đặt lại"))
        mode = "EXECUTE" if direct_cmd else "SUGGEST"
        desc = " + ".join(f"{int(a):,}đ ({d})" for a, d in clauses) if len(clauses) > 1 else clauses[0][1]
        return {
            "reply": (
                f"Okela {friendly_name}, tui đã đồng bộ lại số dư thực tế của **Hũ Sinh Hoạt** thành **{int(total_amt):,}đ** trên cả Telegram và Web rồi nha!"
                if mode == "EXECUTE"
                else f"À hóa ra hiện tại {friendly_name} đang có tổng cộng **{int(total_amt):,}đ**! {friendly_name} có muốn tui cập nhật lại số dư **Hũ Sinh Hoạt** trên Web thành **{int(total_amt):,}đ** luôn không?"
            ),
            "actions": [
                {
                    "mode": mode,
                    "type": "SET_JAR_BALANCE",
                    "title": desc[:120],
                    "amount": total_amt,
                    "target_jar": "LIVING",
                }
            ],
        }

    gig_earn_clues = ("chạy ship", "đi ship", "chạy xe", "chốt ca", "chạy được", "ship được")
    if clauses and any(w in low for w in gig_earn_clues):
        total_amt = sum(a for a, _ in clauses)
        direct_cmd = any(w in low for w in ("ghi", "cập nhật", "chốt", "nhập", "vào đi"))
        mode = "EXECUTE" if direct_cmd else "SUGGEST"
        desc = clauses[0][1] if clauses[0][1] and clauses[0][1].lower() != "khoản ghi nhận" else "Ca chạy ship hôm nay"
        return {
            "reply": (
                f"Đỉnh quá {friendly_name} ơi! 🛵 Tui đã chốt ca chạy ship **+{int(total_amt):,}đ** hôm nay và cộng luôn vào **Số Tiền Hiện Có** trên Web cho {friendly_name} rồi nha!"
                if mode == "EXECUTE"
                else f"Quá năng suất luôn {friendly_name} ơi! 🛵 Nay chạy ship kiếm được **+{int(total_amt):,}đ** hả, để tui chốt ca chạy hôm nay và cộng thẳng vào **Số Tiền Hiện Có** trên Web cho {friendly_name} luôn nhé?"
            ),
            "actions": [
                {
                    "mode": mode,
                    "type": "COMPLETE_GIG_SHIFT",
                    "title": desc[:120],
                    "amount": total_amt,
                }
            ],
        }

    if clauses and any(w in low for w in income_clues):
        total_amt = sum(a for a, _ in clauses)
        actions = [
            {"mode": "SUGGEST", "type": "LOG_INCOME", "title": d, "amount": a}
            for a, d in clauses
        ]
        return {
            "reply": (
                f"Quá ngon lành luôn {friendly_name} ơi! Vừa có thêm **+{int(total_amt):,}đ** đúng không, "
                f"để tui ghi khoản thu này vào sổ hôm nay cho {friendly_name} nha?"
            ),
            "actions": actions,
        }

    # Nhận diện yêu cầu BẮT ĐẦU BẤM GIỜ POMODORO ngay trên Telegram (VD: "bắt đầu học Thương mại điện tử 45 phút")
    pomo_trigger = any(
        kw in low
        for kw in ("bắt đầu học", "bat dau hoc", "bấm giờ", "bam gio", "set pomo", "bật pomo", "chạy pomo")
    )
    if pomo_trigger:
        min_match = re.search(r"(\d+)\s*(?:phút|phut|p\b|min)", low)
        hr_match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:tiếng|tieng|giờ|gio|h\b)", low)
        mins = 25
        if min_match:
            mins = max(1, min(240, int(min_match.group(1))))
        elif hr_match:
            mins = max(1, min(240, int(round(float(hr_match.group(1).replace(",", ".")) * 60))))
        cleaned_topic = re.sub(
            r"(?:bắt đầu học|bat dau hoc|bấm giờ học|bấm giờ|bam gio|set pomo|bật pomo|chạy pomo|nhé|nha|đi|giúp tui|\d+\s*(?:phút|phut|p\b|min|tiếng|tieng|giờ|gio|h\b))",
            " ",
            user_message,
            flags=re.IGNORECASE,
        )
        cleaned_topic = re.sub(r"\s+", " ", cleaned_topic).strip(" ,.;:-") or "Phiên học tập trung"
        return {
            "reply": (
                f"Chốt luôn {friendly_name} ơi! ⏱️ Tui bấm đồng hồ **{mins} phút** tập trung cho **'{cleaned_topic}'** ngay đây! "
                f"Cất xao nhãng qua một bên nhé, khi nào hết giờ tui nhắn báo {friendly_name} nghỉ giải lao liền 💪"
            ),
            "actions": [
                {
                    "mode": "EXECUTE",
                    "type": "START_POMODORO",
                    "title": cleaned_topic[:140],
                    "minutes": mins,
                }
            ],
        }

    # Nhận diện báo cáo ĐÃ HỌC XONG (bao gồm cả môn tự do ngoài mục tiêu lớn, VD: "nay học Thương mại điện tử 2 tiếng")
    study_done_match = re.search(
        r"(?:nay\s+|vừa\s+|đã\s+)?(?:ngồi\s+)?(?:học|ôn)\s+(.+?)\s+(?:được\s+)?(\d+(?:[.,]\d+)?)\s*(tiếng|tieng|giờ|gio|h\b|phút|phut|p\b)",
        user_message,
        flags=re.IGNORECASE,
    )
    if study_done_match and not clauses:
        subj = study_done_match.group(1).strip(" ,.;:-")
        val = float(study_done_match.group(2).replace(",", "."))
        unit = study_done_match.group(3).lower()
        hrs = round(val / 60.0, 2) if unit.startswith("p") else round(val, 2)
        if 0 < hrs <= 16:
            direct_cmd = any(w in low for w in ("ghi", "cập nhật", "lưu", "cộng"))
            mode = "EXECUTE" if direct_cmd else "SUGGEST"
            return {
                "reply": (
                    f"Chăm chỉ quá {friendly_name} ơi! 🔥 Tui đã ghi nhận **+{hrs} giờ** học môn **'{subj}'** lên Web (cộng Streak & Ngọc Pha Lê đầy đủ) cho {friendly_name} rồi nha!"
                    if mode == "EXECUTE"
                    else f"Quá đỉnh luôn {friendly_name} ơi! 🔥 Vừa cày **'{subj}'** được **{hrs} giờ** hả, để tui lưu phiên học này lên Web cộng Streak & Ngọc Pha Lê cho {friendly_name} nhé?"
                ),
                "actions": [
                    {
                        "mode": mode,
                        "type": "LOG_STUDY_SESSION",
                        "title": subj[:140],
                        "hours": hrs,
                    }
                ],
            }

    if any(w in low for w in ("mệt", "chán", "oải", "áp lực", "lười", "buồn", "ngợp", "stress")):
        tomorrow_str = (vn_today() + datetime.timedelta(days=1)).isoformat()
        return {
            "reply": (
                f"Nghe thương thế {friendly_name} ơi, có những hôm năng lượng tụt đáy thật sự mà, đừng tự ép mình quá nha 🫂 "
                f"Giờ {friendly_name} cứ nghỉ ngơi uống miếng nước cho nhẹ đầu trước đã. Nếu đang vướng việc gì nặng quá thì kể tui nghe, "
                f"tui chia nhỏ ra từng chặng 15-20 phút hoặc dời bớt sang ngày mai ({tomorrow_str}) cho {friendly_name} dễ thở hơn nhé!"
            ),
            "actions": [],
        }

    if any(k in low for k in ("lịch", "môn gì", "học gì", "phòng nào", "tkb")):
        return {
            "reply": f"Để tui xem ngay hồ sơ lịch trình thật hiện tại của {friendly_name} nha:\n\n{live_context[:1300]}",
            "actions": [],
        }

    return {
        "reply": (
            f"Tui đang nghe {friendly_name} đây! {friendly_name} cứ kể rõ hơn cho tui nghe đi — dù là chuyện học hành, "
            f"muốn lên lại lịch cho đỡ ngợp hay cân đối chi tiêu, tui đều dựa đúng tình hình của {friendly_name} để gỡ cùng nè 😊"
        ),
        "actions": [],
    }


def _ensure_living_jar(db: Session, user_id: Optional[int]) -> FinancialJar:
    from app.routers.focus.finance_jars import _get_or_create_default_jars

    jars = _get_or_create_default_jars(db, user_id)
    living = next((j for j in jars if j.jar_type == "LIVING"), jars[0] if jars else None)
    if not living:
        living = FinancialJar(
            user_id=user_id,
            name="Hũ Sinh Hoạt Hàng Ngày",
            jar_type="LIVING",
            target_amount=3000000.0,
            current_balance=0.0,
            icon="🍲",
            color="#10B981",
        )
        db.add(living)
        db.flush()
    return living


def _resolve_target_jar(db: Session, user_id: Optional[int], target_hint: Optional[str]) -> FinancialJar:
    """Tìm đúng Hũ tài chính theo mã hoặc tên người dùng nhắc tới; mặc định là Hũ Sinh Hoạt."""
    from app.routers.focus.finance_jars import _get_or_create_default_jars

    jars = _get_or_create_default_jars(db, user_id)
    hint = (target_hint or "").strip().lower()
    if hint and jars:
        for j in jars:
            if (j.jar_type or "").lower() == hint or hint in (j.name or "").lower():
                return j
        if any(k in hint for k in ("tết", "tet")):
            found = next((j for j in jars if j.jar_type == "TET"), None)
            if found:
                return found
        if any(k in hint for k in ("kỹ năng", "ky nang", "học", "skill")):
            found = next((j for j in jars if j.jar_type == "SKILL"), None)
            if found:
                return found
        if any(k in hint for k in ("dự phòng", "du phong", "khẩn cấp", "emergency")):
            found = next((j for j in jars if j.jar_type == "EMERGENCY"), None)
            if found:
                return found
    return _ensure_living_jar(db, user_id)


def _parse_safe_iso_date(raw_date: Optional[str], default_date: datetime.date) -> datetime.date:
    if not raw_date:
        return default_date
    try:
        return datetime.date.fromisoformat(str(raw_date).strip()[:10])
    except ValueError:
        return default_date


_STUDY_STOPWORDS = {"hoc", "on", "mon", "bai", "gio", "tieng", "muc", "tieu", "lon", "tap", "luyen", "cay"}


def _strip_study_stopwords(norm_str: str) -> str:
    tokens = [t for t in norm_str.split() if t and not t.isdigit() and t not in _STUDY_STOPWORDS]
    return " ".join(tokens)


def match_study_goal_or_free_study(goals: List[StudyGoal], raw_title: Optional[str]) -> Optional[StudyGoal]:
    """
    Khớp tên môn với Mục tiêu lớn (StudyGoal).
    Nếu người dùng nêu tên môn KHÔNG khớp với bất kỳ Mục tiêu lớn nào (VD: 'Thương mại điện tử' trong khi mục tiêu lớn là '700 giờ học tiếng anh'),
    trả về None để ghi nhận là ⚡ Học tự do (goal_id=None), TUYỆT ĐỐI KHÔNG cộng nhầm vào goals[0]!
    """
    if not goals:
        return None
    clean = (raw_title or "").strip()
    if not clean:
        return None
    nt = _normalize_task_title(clean)
    if nt in ("muc tieu lon", "muc tieu"):
        return goals[0]
    if any(k in nt for k in ("hoc tu do", "tu do", "ngau nhien", "mon khac")):
        return None

    core_nt = _strip_study_stopwords(nt)
    if not core_nt:
        return None

    for g in goals:
        ng = _normalize_task_title(g.title)
        core_ng = _strip_study_stopwords(ng)
        if not core_ng:
            continue
        if core_nt in core_ng or core_ng in core_nt:
            return g
    return None


def build_pomodoro_control_keyboard(timer_id: int) -> Dict[str, Any]:
    """Bàn phím điều khiển trực tiếp phiên Pomodoro đang chạy ngay trong Telegram."""
    return {
        "inline_keyboard": [
            [
                {"text": "⏹️ Dừng sớm & Lưu giờ", "callback_data": f"pomo_finish_{timer_id}"},
                {"text": "➕ Thêm 15p", "callback_data": f"pomo_add15_{timer_id}"},
            ],
            [
                {"text": "❌ Hủy phiên này", "callback_data": f"pomo_cancel_{timer_id}"},
            ],
        ]
    }


def start_telegram_pomodoro_timer(
    db: Session,
    user: Optional[User],
    chat_id: str,
    topic: str,
    duration_minutes: int = 25,
    explicit_goal_id: Optional[int] = None,
) -> Tuple[TelegramPomodoroTimer, Optional[StudyGoal]]:
    """Khởi tạo phiên bấm giờ Pomodoro trực tiếp trên Telegram (hỗ trợ cả Mục tiêu lớn & ⚡ Học tự do)."""
    uid = user.id if user else None
    now = vn_now()
    mins = max(1, min(240, int(duration_minutes or 25)))
    clean_topic = (topic or "").strip() or "Phiên học tập trung"

    # Đóng các phiên running cũ bị treo của cùng chat_id (nếu có) để tránh chạy chồng
    stale_timers = (
        db.query(TelegramPomodoroTimer)
        .filter(TelegramPomodoroTimer.chat_id == chat_id, TelegramPomodoroTimer.status == "running")
        .all()
    )
    for st in stale_timers:
        st.status = "cancelled"

    goals = (
        db.query(StudyGoal)
        .filter(StudyGoal.user_id == uid, StudyGoal.is_completed == False)
        .all()
        if uid
        else []
    )
    matched_g: Optional[StudyGoal] = None
    if explicit_goal_id is not None:
        if explicit_goal_id > 0:
            matched_g = next((g for g in goals if g.id == explicit_goal_id), None)
            if matched_g and clean_topic == "Phiên học tập trung":
                clean_topic = matched_g.title
    else:
        matched_g = match_study_goal_or_free_study(goals, clean_topic)

    timer = TelegramPomodoroTimer(
        user_id=uid,
        chat_id=str(chat_id),
        topic=clean_topic[:180],
        goal_id=matched_g.id if matched_g else None,
        duration_minutes=mins,
        started_at=now,
        ends_at=now + datetime.timedelta(minutes=mins),
        status="running",
        created_at=now,
    )
    db.add(timer)
    db.commit()
    db.refresh(timer)
    return timer, matched_g


def finish_telegram_pomodoro_timer(
    db: Session,
    timer: TelegramPomodoroTimer,
    early: bool = False,
) -> Dict[str, Any]:
    """Hoàn tất phiên Pomodoro trên Telegram -> lưu StudySessionLog, cộng Ngọc Pha Lê, Streak & đồng bộ Web."""
    now = vn_now()
    today = now.date()
    if early:
        elapsed_sec = max(60.0, (now - timer.started_at).total_seconds())
        mins = max(1, min(timer.duration_minutes, int(round(elapsed_sec / 60.0))))
    else:
        mins = max(1, int(timer.duration_minutes or 25))

    hrs = round(mins / 60.0, 2)
    matched_g = (
        db.query(StudyGoal).filter(StudyGoal.id == timer.goal_id).first()
        if timer.goal_id
        else None
    )
    note_text = timer.topic if matched_g else f"⚡ Học tự do: {timer.topic}"
    sess = StudySessionLog(
        user_id=timer.user_id,
        goal_id=matched_g.id if matched_g else None,
        duration_minutes=mins,
        duration_hours=hrs,
        session_date=today,
        topic_note=note_text[:240],
        source="pomodoro",
    )
    db.add(sess)
    if matched_g:
        from app.routers.focus.common import _propagate_goal_hours
        matched_g.current_hours = round(float(matched_g.current_hours or 0) + hrs, 2)
        _propagate_goal_hours(db, matched_g.parent_id, hrs, datetime.datetime.utcnow())

    user_obj = db.query(User).filter(User.id == timer.user_id).first() if timer.user_id else None
    if timer.user_id:
        from app.services.streak import update_user_streak
        update_user_streak(db, timer.user_id)

    timer.status = "completed"
    db.flush()
    timer.session_log_id = sess.id
    db.commit()
    db.refresh(sess)
    if user_obj:
        invalidate_user_cache(user_obj)

    pearls = round(mins / 60.0, 1)
    mode_tag = f"🎯 Mục tiêu: {matched_g.title} ({round(float(matched_g.current_hours or 0), 1)}h/{round(float(matched_g.target_hours or 0), 1)}h)" if matched_g else "⚡ Học tự do / Môn ngoài mục tiêu lớn"
    return {
        "session_id": sess.id,
        "minutes": mins,
        "hours": hrs,
        "pearls": pearls,
        "goal_title": matched_g.title if matched_g else None,
        "mode_tag": mode_tag,
    }


def extend_telegram_pomodoro_timer(
    db: Session,
    timer: TelegramPomodoroTimer,
    extra_minutes: int = 15,
) -> TelegramPomodoroTimer:
    extra = max(5, min(60, int(extra_minutes)))
    timer.duration_minutes = int(timer.duration_minutes or 25) + extra
    base_end = max(timer.ends_at, vn_now())
    timer.ends_at = base_end + datetime.timedelta(minutes=extra)
    db.commit()
    db.refresh(timer)
    return timer


def cancel_telegram_pomodoro_timer(db: Session, timer: TelegramPomodoroTimer) -> None:
    timer.status = "cancelled"
    db.commit()


def check_and_complete_due_telegram_pomodoros(db: Session) -> int:
    """
    Quét các phiên Pomodoro trên Telegram đã hết giờ (`ends_at <= vn_now()`),
    tự động lưu giờ học + Ngọc Pha Lê lên Web và bắn tin nhắn báo nghỉ giải lao về Telegram!
    """
    from app.routers.focus.telegram_chat import _resolve_setting_for_chat_id, send_telegram_interactive_msg

    now = vn_now()
    due_list = (
        db.query(TelegramPomodoroTimer)
        .filter(
            TelegramPomodoroTimer.status == "running",
            TelegramPomodoroTimer.ends_at <= now,
        )
        .all()
    )
    if not due_list:
        return 0

    completed_count = 0
    for timer in due_list:
        try:
            raw_t_cid = str(timer.chat_id or "")
            parsed_tid = None
            base_cid = raw_t_cid
            if ":t" in raw_t_cid:
                b_part, t_part = raw_t_cid.rsplit(":t", 1)
                base_cid = b_part
                try:
                    parsed_tid = int(t_part)
                except Exception:
                    parsed_tid = None
            setting = (
                db.query(NotificationSetting).filter(NotificationSetting.user_id == timer.user_id).first()
                if timer.user_id
                else _resolve_setting_for_chat_id(db, base_cid)
            )
            token = (setting.telegram_bot_token or "").strip() if setting else ""
            user_obj = db.query(User).filter(User.id == timer.user_id).first() if timer.user_id else None
            friendly = resolve_friendly_first_name(user_obj)
            res = finish_telegram_pomodoro_timer(db, timer, early=False)
            completed_count += 1
            if token:
                from app.routers.notifications import resolve_telegram_route

                pomo_cid, pomo_tid = resolve_telegram_route(setting, "pomo")
                has_pomo_route = bool(setting and getattr(setting, "telegram_channel_routes", None) and '"pomo"' in setting.telegram_channel_routes)
                target_p_cid = pomo_cid if has_pomo_route else base_cid
                target_p_tid = pomo_tid if has_pomo_route else parsed_tid
                gid_code = timer.goal_id or 0
                next_kb = {
                    "inline_keyboard": [
                        [
                            {
                                "text": "🔁 Học tiếp 25 phút nữa",
                                "callback_data": f"pomostart_25_{gid_code}",
                            },
                            {
                                "text": "⚡ Học tiếp 45 phút",
                                "callback_data": f"pomostart_45_{gid_code}",
                            },
                        ]
                    ]
                }
                alert_html = (
                    f"🔔 <b>HẾT GIỜ POMODORO RỒI {friendly.upper()} ƠI!</b> 🎉\n\n"
                    f"• 📚 <b>Chủ đề:</b> {html.escape(timer.topic)}\n"
                    f"• ⏱️ <b>Thời lượng:</b> +{res['minutes']} phút (<code>+{res['hours']}h</code>)\n"
                    f"• 💎 <b>Phần thưởng:</b> <code>+{res['pearls']} Ngọc Pha Lê</code> & giữ vững 🔥 Streak\n"
                    f"• 📌 <b>Phân loại:</b> {html.escape(res['mode_tag'])}\n\n"
                    f"<i>Đứng dậy vươn vai, uống ngụm nước nghỉ giải lao 5–10 phút nha {friendly}! Tui đồng bộ thẳng lên Web cho {friendly} rồi đó!</i>"
                )
                if target_p_tid is not None:
                    send_telegram_interactive_msg(
                        token,
                        target_p_cid,
                        alert_html,
                        reply_markup=next_kb,
                        message_thread_id=target_p_tid,
                    )
                else:
                    send_telegram_interactive_msg(token, target_p_cid, alert_html, reply_markup=next_kb)
        except Exception as exc:
            logger.warning(f"Failed completing due Telegram Pomodoro {timer.id}: {exc}")
    return completed_count


def build_interactive_evening_checkin_payload(
    db: Session,
    user: Optional[User],
) -> Tuple[str, Optional[Dict[str, Any]]]:
    """
    Bản tin Chốt Ngày Tương Tác 22:00 (hoặc khi gõ /chotngay):
    Tổng kết Giờ học hôm nay + Thu/Chi + Số Tiền Hiện Có + Việc chưa xong kèm nút 1 chạm Dời sang mai / Đánh dấu xong hết!
    """
    uid = user.id if user else None
    friendly = resolve_friendly_first_name(user)
    today = vn_today()

    sessions = (
        db.query(StudySessionLog)
        .filter(StudySessionLog.user_id == uid, StudySessionLog.session_date == today)
        .all()
        if uid
        else []
    )
    today_hours = round(sum(float(s.duration_hours or 0) for s in sessions), 2)

    living_jar = _ensure_living_jar(db, uid) if uid else None
    wallet_bal = int(round(float(living_jar.current_balance or 0), 0)) if living_jar else 0

    start_dt = datetime.datetime.combine(today, datetime.time.min)
    txs = (
        db.query(JarTransaction)
        .filter(JarTransaction.user_id == uid, JarTransaction.transaction_time >= start_dt)
        .all()
        if uid
        else []
    )
    inc_sum = int(
        sum(
            float(tx.amount or 0)
            for tx in txs
            if (tx.amount or 0) > 0 and tx.transaction_type in ("INCOME", "INCOME_GIG")
        )
    )
    exp_sum = int(
        sum(
            abs(float(tx.amount or 0))
            for tx in txs
            if (tx.amount or 0) < 0 and tx.transaction_type == "EXPENSE"
        )
    )

    today_tasks = (
        db.query(DailyMatrixTask)
        .filter(DailyMatrixTask.user_id == uid, DailyMatrixTask.date == today)
        .order_by(DailyMatrixTask.quadrant.asc(), DailyMatrixTask.id.asc())
        .all()
        if uid
        else []
    )
    done_tasks = [t for t in today_tasks if t.is_completed]
    pending_tasks = [t for t in today_tasks if not t.is_completed]

    lines = [
        f"🌙 <b>CHỐT NGÀY CÙNG {friendly.upper()} ({today.strftime('%d/%m/%Y')}):</b>\n",
        f"• ⏱️ <b>Tập trung hôm nay:</b> <code>{today_hours} giờ</code> ({len(sessions)} phiên)",
        f"• 💰 <b>Số tiền hiện có:</b> <code>{wallet_bal:,}đ</code> (Thu <code>+{inc_sum:,}đ</code> | Chi <code>-{exp_sum:,}đ</code>)",
        f"• ✅ <b>Công việc trong ngày:</b> Hoàn thành <b>{len(done_tasks)}/{len(today_tasks)}</b> việc",
    ]

    kb_rows: List[List[Dict[str, str]]] = []
    if pending_tasks:
        lines.append("\n⏳ <b>Việc hôm nay chưa kịp xong:</b>")
        for pt in pending_tasks[:6]:
            lines.append(f"  ▫️ [Ô {pt.quadrant}] {html.escape(pt.title)}")
        lines.append(
            f"\n💬 <i>{friendly} muốn dời gọn {len(pending_tasks)} việc này sang ngày mai để tối nay nghỉ ngơi nhẹ đầu, hay thực ra đã làm xong hết rồi? Chạm 1 nút bên dưới nhé:</i>"
        )
        iso_d = today.isoformat()
        kb_rows.append([{"text": f"➡️ Dời {len(pending_tasks)} việc chưa xong sang mai", "callback_data": f"ev_rollover_{iso_d}"}])
        kb_rows.append([{"text": "✅ Đánh dấu đã xong hết hôm nay", "callback_data": f"ev_doneall_{iso_d}"}])
    else:
        lines.append(
            f"\n🎉 <i>Quá trọn vẹn luôn {friendly} ơi! Hôm nay không còn việc nào tồn đọng cả — nghỉ ngơi sớm lấy sức mai chiến tiếp nha!</i>"
        )

    markup = {"inline_keyboard": kb_rows} if kb_rows else None
    return "\n".join(lines), markup


def execute_single_ai_action(
    db: Session,
    user: Optional[User],
    action: Dict[str, Any],
    chat_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Thực thi 1 hành động AI vào DB và trả về metadata phục vụ hiển thị tóm tắt & nút Hoàn tác (Undo).
    """
    act_type = (action.get("type") or "NONE").upper()
    if act_type == "NONE":
        return None

    uid = user.id if user else None
    today = vn_today()
    tomorrow = today + datetime.timedelta(days=1)
    now = vn_now()
    raw_title = (action.get("title") or "").strip()

    if act_type == "ADD_TASK":
        title = raw_title or "Công việc mới từ Telegram"
        t_date = _parse_safe_iso_date(action.get("date"), today)
        quad = int(action.get("quadrant") or 1)
        if quad < 1 or quad > 4:
            quad = 1
        raw_st = str(action.get("start_time") or "").strip()
        norm_st = None
        if raw_st:
            tm_m = re.search(r"(\d{1,2})\s*[:hH]\s*(\d{0,2})", raw_st)
            if tm_m:
                hh = max(0, min(23, int(tm_m.group(1))))
                mm = max(0, min(59, int(tm_m.group(2) or 0)))
                norm_st = f"{hh:02d}:{mm:02d}"
        time_hint = ""
        if norm_st:
            time_hint = f"Khung giờ hẹn: {norm_st}" + (
                f" - {action.get('end_time')}" if action.get("end_time") else ""
            )
        new_task = DailyMatrixTask(
            user_id=uid,
            title=title[:250],
            description=time_hint or None,
            date=t_date,
            scheduled_time=norm_st,
            quadrant=quad,
            is_completed=False,
            order_index=0,
        )
        db.add(new_task)
        db.commit()
        db.refresh(new_task)
        invalidate_user_cache(user)
        tm_badge = f" lúc {norm_st}" if norm_st else ""
        return {
            "status": "EXECUTED",
            "type": "ADD_TASK",
            "record_id": new_task.id,
            "scheduled_time": norm_st,
            "date": t_date.isoformat(),
            "summary": f"Đã lên lịch việc Ô {quad} ({t_date.strftime('%d/%m')}{tm_badge}): {new_task.title}",
        }

    if act_type == "RESCHEDULE_TASK":
        if not raw_title:
            return None
        new_date = _parse_safe_iso_date(action.get("date"), tomorrow)
        norm_target = _normalize_task_title(raw_title)
        candidates = (
            db.query(DailyMatrixTask)
            .filter(
                DailyMatrixTask.user_id == uid if uid else DailyMatrixTask.user_id.is_(None),
                DailyMatrixTask.date >= today - datetime.timedelta(days=3),
                DailyMatrixTask.is_completed == False,
            )
            .order_by(DailyMatrixTask.date.desc(), DailyMatrixTask.id.desc())
            .all()
        )
        matched = None
        for c in candidates:
            norm_c = _normalize_task_title(c.title)
            if norm_c and (norm_target in norm_c or norm_c in norm_target):
                matched = c
                break
        if not matched:
            return None

        prev_date_iso = matched.date.isoformat() if matched.date else today.isoformat()
        matched.date = new_date
        matched.updated_at = datetime.datetime.utcnow()
        # Xóa bản sao rollover chưa hoàn thành trùng ở ngày mới nếu có
        for dup in candidates:
            if dup.id != matched.id and dup.date == new_date and _normalize_task_title(dup.title) == _normalize_task_title(matched.title):
                if "chuyển từ" in (dup.reflection_note or "").lower():
                    db.delete(dup)
        db.commit()
        invalidate_user_cache(user)
        return {
            "status": "EXECUTED",
            "type": "RESCHEDULE_TASK",
            "record_id": matched.id,
            "prev_date": prev_date_iso,
            "summary": f"Đã dời '{matched.title}' sang ngày {new_date.strftime('%d/%m')}",
        }

    if act_type == "COMPLETE_TASK":
        if not raw_title:
            return None
        from app.routers.focus.matrix import _sync_task_completion_clones

        norm_target = _normalize_task_title(raw_title)
        candidates = (
            db.query(DailyMatrixTask)
            .filter(
                DailyMatrixTask.user_id == uid if uid else DailyMatrixTask.user_id.is_(None),
                DailyMatrixTask.date == today,
                DailyMatrixTask.is_completed == False,
            )
            .all()
        )
        matched = None
        for c in candidates:
            norm_c = _normalize_task_title(c.title)
            if norm_c and (norm_target in norm_c or norm_c in norm_target):
                matched = c
                break
        if not matched:
            return None

        matched.is_completed = True
        matched.completed_at = datetime.datetime.utcnow()
        matched.updated_at = datetime.datetime.utcnow()
        _sync_task_completion_clones(db, matched, user)
        db.commit()
        invalidate_user_cache(user)
        return {
            "status": "EXECUTED",
            "type": "COMPLETE_TASK",
            "record_id": matched.id,
            "summary": f"Đã đánh dấu hoàn thành: {matched.title}",
        }

    if act_type == "DELETE_TASK":
        if not raw_title:
            return None
        norm_target = _normalize_task_title(raw_title)
        candidates = (
            db.query(DailyMatrixTask)
            .filter(
                DailyMatrixTask.user_id == uid if uid else DailyMatrixTask.user_id.is_(None),
                DailyMatrixTask.date >= today - datetime.timedelta(days=3),
            )
            .order_by(DailyMatrixTask.date.desc(), DailyMatrixTask.id.desc())
            .all()
        )
        matched = None
        for c in candidates:
            norm_c = _normalize_task_title(c.title)
            if norm_c and (norm_target in norm_c or norm_c in norm_target):
                matched = c
                break
        if not matched:
            return None
        snapshot = {
            "title": matched.title,
            "description": matched.description,
            "date": matched.date.isoformat() if matched.date else today.isoformat(),
            "quadrant": matched.quadrant,
            "is_completed": bool(matched.is_completed),
        }
        del_id = matched.id
        db.delete(matched)
        db.commit()
        invalidate_user_cache(user)
        return {
            "status": "EXECUTED",
            "type": "DELETE_TASK",
            "record_id": del_id,
            "snapshot": snapshot,
            "summary": f"Đã xóa việc '{snapshot['title']}' khỏi Ma trận trên Web",
        }

    if act_type == "LOG_EXPENSE":
        amt = round(abs(float(action.get("amount") or 0)), 0)
        if amt <= 0 or amt > 500_000_000:
            return None
        target_jar = _resolve_target_jar(db, uid, action.get("target_jar"))
        prev_bal = round(float(target_jar.current_balance or 0), 0)
        raw_after = round(prev_bal - amt, 0)
        desc = (raw_title or "Chi tiêu ghi qua Trợ lý AI Telegram")[:250]

        # Tiền thực tế trong túi/tài khoản không bao giờ âm (< 0đ):
        # Nếu chi vượt số dư ghi trên sổ (do có tiền lẻ ngoài sổ chưa nhập thu), tự bù khớp về 0đ thay vì hiện số âm vô lý!
        sync_tx = None
        if raw_after < 0:
            shortfall = abs(raw_after)
            sync_tx = JarTransaction(
                jar_id=target_jar.id,
                user_id=uid,
                amount=shortfall,
                transaction_type="BALANCE_SYNC",
                category="dong_bo_so_du",
                description=f"Bù khớp tiền thực tế có sẵn ngoài sổ trước khi chi ({desc})"[:250],
                transaction_time=now,
            )
            db.add(sync_tx)
            db.flush()
            target_jar.current_balance = 0.0
        else:
            target_jar.current_balance = raw_after

        target_jar.updated_at = now
        tx = JarTransaction(
            jar_id=target_jar.id,
            user_id=uid,
            amount=-amt,
            transaction_type="EXPENSE",
            category="an_uong" if any(w in desc.lower() for w in ("ăn", "uống", "nước", "cóc", "phở", "bún", "cơm", "cafe", "trà")) else "khac",
            description=desc,
            transaction_time=now,
        )
        db.add(tx)
        db.commit()
        db.refresh(tx)
        invalidate_user_cache(user)
        from app.routers.focus.finance_jars import compute_cumulative_finance_summary

        cum_fin = compute_cumulative_finance_summary(db, uid, ref_date=vn_today())
        bal_note = (
            f"T{vn_today().month}: {int(cum_fin['month_expense_total']):,}đ | "
            f"Sổ Chi: {int(cum_fin['all_time_expense_total']):,}đ + "
            f"{cum_fin['tet_jar_name']}: {int(cum_fin['tet_jar_earned_total']):,}đ = "
            f"Tổng cộng: {int(cum_fin['grand_total_combined']):,}đ"
        )
        return {
            "status": "EXECUTED",
            "type": "LOG_EXPENSE",
            "record_id": tx.id,
            "sync_tx_id": sync_tx.id if sync_tx else None,
            "wallet_shortfall": 0.0,
            "prev_balance": prev_bal,
            "jar_id": target_jar.id,
            "amount": amt,
            "summary": f"Đã cộng +{int(amt):,}đ ({desc}) vào Sổ Chi Tiêu ({bal_note})",
        }

    if act_type == "LOG_INCOME":
        amt = round(abs(float(action.get("amount") or 0)), 0)
        if amt <= 0 or amt > 500_000_000:
            return None
        target_jar = _resolve_target_jar(db, uid, action.get("target_jar"))
        target_jar.current_balance = round(float(target_jar.current_balance or 0) + amt, 0)
        target_jar.updated_at = now
        desc = (raw_title or "Thu nhập ghi qua Trợ lý AI Telegram")[:250]
        tx = JarTransaction(
            jar_id=target_jar.id,
            user_id=uid,
            amount=amt,
            transaction_type="INCOME",
            category="thu_nhap",
            description=desc,
            transaction_time=now,
        )
        db.add(tx)
        db.commit()
        db.refresh(tx)
        invalidate_user_cache(user)
        return {
            "status": "EXECUTED",
            "type": "LOG_INCOME",
            "record_id": tx.id,
            "jar_id": target_jar.id,
            "amount": amt,
            "summary": f"Đã ghi thu +{int(amt):,}đ ({desc}) vào {target_jar.name} (số dư {int(target_jar.current_balance):,}đ)",
        }

    if act_type == "SET_JAR_BALANCE":
        new_bal = round(float(action.get("amount") or 0), 0)
        if abs(new_bal) > 5_000_000_000:
            return None
        target_jar = _resolve_target_jar(db, uid, action.get("target_jar"))
        prev_bal = round(float(target_jar.current_balance or 0), 0)
        delta = round(new_bal - prev_bal, 0)
        target_jar.current_balance = new_bal
        target_jar.updated_at = now
        note_part = f" ({raw_title})" if raw_title else ""
        desc = f"Đồng bộ số dư thực tế{note_part}: {int(new_bal):,}đ"[:250]
        tx = JarTransaction(
            jar_id=target_jar.id,
            user_id=uid,
            amount=delta,
            transaction_type="BALANCE_SYNC",
            category="dong_bo_so_du",
            description=desc,
            transaction_time=now,
        )
        db.add(tx)
        db.commit()
        db.refresh(tx)
        invalidate_user_cache(user)
        return {
            "status": "EXECUTED",
            "type": "SET_JAR_BALANCE",
            "record_id": tx.id,
            "jar_id": target_jar.id,
            "prev_balance": prev_bal,
            "new_balance": new_bal,
            "summary": f"Đã cập nhật số dư {target_jar.name} thành {int(new_bal):,}đ",
        }

    if act_type == "ADD_GIG_SHIFT":
        title = (raw_title or "Ca chạy mục tiêu")[:140]
        s_date = _parse_safe_iso_date(action.get("date"), today)
        s_time = (action.get("start_time") or "10:00").strip()[:5]
        e_time = (action.get("end_time") or "14:00").strip()[:5]
        if not re.match(r"^\d{2}:\d{2}$", s_time):
            s_time = "10:00"
        if not re.match(r"^\d{2}:\d{2}$", e_time) or s_time >= e_time:
            e_time = "14:00" if s_time < "14:00" else "21:00"
        target_amt = max(0.0, round(float(action.get("amount") or 0), 0))
        sp = GigShiftPlan(
            user_id=uid,
            shift_date=s_date,
            title=title,
            icon="🛵",
            start_time=s_time,
            end_time=e_time,
            target_amount=target_amt,
            earned_amount=0.0,
            purpose_type="EXPENSE_EVENT",
            status="planned",
            is_expense_settled=False,
            created_at=now,
            updated_at=now,
        )
        db.add(sp)
        db.commit()
        db.refresh(sp)
        amt_label = f" (Chỉ tiêu {int(target_amt):,}đ)" if target_amt > 0 else ""
        return {
            "status": "EXECUTED",
            "type": "ADD_GIG_SHIFT",
            "record_id": sp.id,
            "summary": f"Đã lên lịch ca chạy {s_date.strftime('%d/%m')} ({s_time}-{e_time}): {sp.title}{amt_label}",
        }

    if act_type == "COMPLETE_GIG_SHIFT":
        amt = round(abs(float(action.get("amount") or 0)), 0)
        if amt <= 0 or amt > 500_000_000:
            return None
        s_date = _parse_safe_iso_date(action.get("date"), today)
        planned_list = (
            db.query(GigShiftPlan)
            .filter(
                GigShiftPlan.user_id == uid if uid else GigShiftPlan.user_id.is_(None),
                GigShiftPlan.shift_date == s_date,
                GigShiftPlan.status == "planned",
            )
            .order_by(GigShiftPlan.start_time.asc())
            .all()
        )
        matched_sp = None
        if planned_list and raw_title:
            nt = _normalize_task_title(raw_title)
            for cand in planned_list:
                nc = _normalize_task_title(cand.title)
                if nc and nt and (nt in nc or nc in nt):
                    matched_sp = cand
                    break
        if not matched_sp and planned_list:
            matched_sp = planned_list[0]

        created_new_shift = False
        if not matched_sp:
            created_new_shift = True
            matched_sp = GigShiftPlan(
                user_id=uid,
                shift_date=s_date,
                title=(raw_title or "Ca chạy ship")[:140],
                icon="🛵",
                start_time="10:00",
                end_time="14:00",
                target_amount=amt,
                earned_amount=amt,
                purpose_type="EXPENSE_EVENT",
                status="completed",
                completed_at=now,
                is_expense_settled=False,
                created_at=now,
                updated_at=now,
            )
            db.add(matched_sp)
            db.flush()
            dest_jar = _resolve_target_jar(db, uid, action.get("target_jar"))
            dest_jar.current_balance = round(float(dest_jar.current_balance or 0) + amt, 0)
            dest_jar.updated_at = now
            tx = JarTransaction(
                jar_id=dest_jar.id,
                user_id=uid,
                amount=amt,
                transaction_type="INCOME_GIG",
                category="chay_ship",
                description=f"Chạy ship ({s_date.strftime('%d/%m')}): {matched_sp.title}",
                transaction_time=now,
            )
            db.add(tx)
            db.commit()
            db.refresh(matched_sp)
            db.refresh(tx)
            invalidate_user_cache(user)
            return {
                "status": "EXECUTED",
                "type": "COMPLETE_GIG_SHIFT",
                "record_id": matched_sp.id,
                "created_new_shift": True,
                "tx_id": tx.id,
                "jar_id": dest_jar.id,
                "amount": amt,
                "summary": f"Đã chốt ca chạy +{int(amt):,}đ ({matched_sp.title}) -> Số tiền hiện có ({dest_jar.name}): {int(dest_jar.current_balance):,}đ",
            }

        # Nếu có sẵn ca chạy planned trên Web
        matched_sp.earned_amount = amt
        matched_sp.status = "completed"
        matched_sp.completed_at = now
        matched_sp.updated_at = now

        if matched_sp.purpose_type == "SAVINGS_GOAL" and matched_sp.linked_sub_goal_id:
            sg = db.query(FinancialSubGoal).filter(FinancialSubGoal.id == matched_sp.linked_sub_goal_id).first()
            if sg:
                prev_sg_saved = float(sg.saved_amount or 0)
                prev_sg_done = bool(sg.is_completed)
                sg.saved_amount = round(prev_sg_saved + amt, 0)
                if sg.target_amount and sg.saved_amount >= sg.target_amount:
                    sg.is_completed = True
                    sg.completed_at = sg.completed_at or now
                sg.updated_at = now
                tx = JarTransaction(
                    jar_id=sg.jar_id,
                    user_id=uid,
                    amount=amt,
                    transaction_type="INCOME_GIG",
                    category="ca_chay_muc_tieu",
                    description=f"Ca chạy ({matched_sp.title}) -> Góp vào '{sg.title}'",
                    transaction_time=now,
                )
                db.add(tx)
                db.commit()
                db.refresh(tx)
                invalidate_user_cache(user)
                return {
                    "status": "EXECUTED",
                    "type": "COMPLETE_GIG_SHIFT",
                    "record_id": matched_sp.id,
                    "created_new_shift": False,
                    "tx_id": tx.id,
                    "sub_goal_id": sg.id,
                    "prev_sub_saved": prev_sg_saved,
                    "prev_sub_done": prev_sg_done,
                    "amount": amt,
                    "summary": f"Đã chốt ca '{matched_sp.title}' +{int(amt):,}đ -> Góp vào '{sg.title}' ({int(sg.saved_amount):,}đ/{int(sg.target_amount):,}đ)",
                }

        dest_jar = (
            db.query(FinancialJar).filter(FinancialJar.id == matched_sp.linked_jar_id).first()
            if (matched_sp.purpose_type == "SAVINGS_GOAL" and matched_sp.linked_jar_id)
            else _resolve_target_jar(db, uid, action.get("target_jar"))
        ) or _ensure_living_jar(db, uid)
        dest_jar.current_balance = round(float(dest_jar.current_balance or 0) + amt, 0)
        dest_jar.updated_at = now
        tx = JarTransaction(
            jar_id=dest_jar.id,
            user_id=uid,
            amount=amt,
            transaction_type="INCOME_GIG",
            category="ca_chay_su_kien",
            description=f"Chốt ca chạy: {matched_sp.title}",
            transaction_time=now,
        )
        db.add(tx)
        db.commit()
        db.refresh(tx)
        invalidate_user_cache(user)
        return {
            "status": "EXECUTED",
            "type": "COMPLETE_GIG_SHIFT",
            "record_id": matched_sp.id,
            "created_new_shift": False,
            "tx_id": tx.id,
            "jar_id": dest_jar.id,
            "amount": amt,
            "summary": f"Đã chốt ca '{matched_sp.title}' +{int(amt):,}đ -> {dest_jar.name}: {int(dest_jar.current_balance):,}đ",
        }

    if act_type == "ALLOCATE_TO_GOAL":
        amt = round(abs(float(action.get("amount") or 0)), 0)
        if amt <= 0 or amt > 500_000_000:
            return None
        living = _ensure_living_jar(db, uid)
        living.current_balance = round(float(living.current_balance or 0) - amt, 0)
        living.updated_at = now

        # Tìm mục tiêu con đang hoạt động khớp tên trước (chỉ khớp mục tiêu thuộc Hũ đang tồn tại, ưu tiên chưa xong)
        all_sgs = (
            db.query(FinancialSubGoal)
            .join(FinancialJar, FinancialSubGoal.jar_id == FinancialJar.id)
            .filter(FinancialSubGoal.user_id == uid)
            .order_by(FinancialSubGoal.is_completed.asc(), FinancialSubGoal.id.desc())
            .all()
        )
        matched_sg = None
        if raw_title:
            nt = _normalize_task_title(raw_title)
            for sg in all_sgs:
                ns = _normalize_task_title(sg.title)
                if ns and nt and (nt in ns or ns in nt):
                    matched_sg = sg
                    break

        if matched_sg:
            prev_saved = float(matched_sg.saved_amount or 0)
            prev_done = bool(matched_sg.is_completed)
            matched_sg.saved_amount = round(prev_saved + amt, 0)
            if matched_sg.target_amount and matched_sg.saved_amount >= matched_sg.target_amount:
                matched_sg.is_completed = True
                matched_sg.completed_at = matched_sg.completed_at or now
            matched_sg.updated_at = now
            tx = JarTransaction(
                jar_id=living.id,
                user_id=uid,
                amount=-amt,
                transaction_type="SUBGOAL_ALLOCATE",
                category="muc_tieu_con",
                description=f"Trích vào mục tiêu '{matched_sg.title}'",
                transaction_time=now,
            )
            db.add(tx)
            db.commit()
            db.refresh(tx)
            invalidate_user_cache(user)
            return {
                "status": "EXECUTED",
                "type": "ALLOCATE_TO_GOAL",
                "record_id": tx.id,
                "source_jar_id": living.id,
                "sub_goal_id": matched_sg.id,
                "prev_sub_saved": prev_saved,
                "prev_sub_done": prev_done,
                "amount": amt,
                "summary": f"Đã trích {int(amt):,}đ từ Số Tiền Hiện Có vào '{matched_sg.title}' ({int(matched_sg.saved_amount):,}đ/{int(matched_sg.target_amount):,}đ)",
            }

        dest_jar = _resolve_target_jar(db, uid, action.get("target_jar") or raw_title or "TET")
        if dest_jar.id == living.id:
            from app.routers.focus.finance_jars import _get_or_create_default_jars
            all_j = _get_or_create_default_jars(db, uid)
            dest_jar = next((j for j in all_j if j.jar_type == "TET"), dest_jar)
        dest_jar.current_balance = round(float(dest_jar.current_balance or 0) + amt, 0)
        dest_jar.updated_at = now
        tx = JarTransaction(
            jar_id=living.id,
            user_id=uid,
            amount=-amt,
            transaction_type="TRANSFER",
            category="chuyen_hu",
            description=f"Trích sang {dest_jar.name}" + (f" ({raw_title})" if raw_title else ""),
            transaction_time=now,
        )
        db.add(tx)
        db.commit()
        db.refresh(tx)
        invalidate_user_cache(user)
        return {
            "status": "EXECUTED",
            "type": "ALLOCATE_TO_GOAL",
            "record_id": tx.id,
            "source_jar_id": living.id,
            "dest_jar_id": dest_jar.id,
            "amount": amt,
            "summary": f"Đã trích {int(amt):,}đ từ Số Tiền Hiện Có sang {dest_jar.name} (Ví còn {int(living.current_balance):,}đ)",
        }

    if act_type == "LOG_STUDY_SESSION":
        hrs = float(action.get("hours") or action.get("amount") or 0)
        if hrs <= 0 or hrs > 24:
            return None
        hrs = round(hrs, 2)
        mins = max(1, int(round(hrs * 60)))
        s_date = _parse_safe_iso_date(action.get("date"), today)
        goals = db.query(StudyGoal).filter(StudyGoal.user_id == uid, StudyGoal.is_completed == False).all()
        matched_g = match_study_goal_or_free_study(goals, raw_title)

        is_free = matched_g is None
        clean_subj = raw_title or "Phiên tự học"
        note_val = f"⚡ Học tự do: {clean_subj}" if (is_free and raw_title) else (raw_title or "Ghi nhận giờ học qua Telegram AI")

        sess = StudySessionLog(
            user_id=uid,
            goal_id=matched_g.id if matched_g else None,
            duration_minutes=mins,
            duration_hours=hrs,
            session_date=s_date,
            topic_note=note_val[:240],
            source="manual",
        )
        db.add(sess)
        if matched_g:
            from app.routers.focus.common import _propagate_goal_hours
            matched_g.current_hours = round(float(matched_g.current_hours or 0) + hrs, 2)
            _propagate_goal_hours(db, matched_g.parent_id, hrs, datetime.datetime.utcnow())
        if uid:
            from app.services.streak import update_user_streak
            update_user_streak(db, uid)
        db.commit()
        db.refresh(sess)
        invalidate_user_cache(user)
        if matched_g:
            g_prog = f" ({round(float(matched_g.current_hours or 0), 1)}h/{round(float(matched_g.target_hours or 0), 1)}h)"
            summary_msg = f"Đã cộng +{hrs} giờ học vào Mục tiêu lớn '{matched_g.title}'{g_prog} trên Web"
        else:
            summary_msg = f"Đã ghi +{hrs} giờ ⚡ Học tự do môn '{clean_subj}' (vẫn cộng tổng giờ, Streak & Ngọc Pha Lê, không cộng nhầm vào Mục tiêu lớn)"
        return {
            "status": "EXECUTED",
            "type": "LOG_STUDY_SESSION",
            "record_id": sess.id,
            "goal_id": matched_g.id if matched_g else None,
            "hours": hrs,
            "summary": summary_msg,
        }

    if act_type == "START_POMODORO":
        mins = int(action.get("minutes") or 0)
        if mins <= 0 and action.get("hours"):
            mins = int(round(float(action.get("hours")) * 60))
        if mins <= 0:
            mins = 25
        mins = max(1, min(240, mins))
        eff_chat_id = str(chat_id or "")
        if not eff_chat_id and uid:
            st = db.query(NotificationSetting).filter(NotificationSetting.user_id == uid).first()
            if st and st.telegram_chat_id:
                eff_chat_id = str(st.telegram_chat_id)
        if not eff_chat_id:
            return None
        topic = raw_title or "Phiên học tập trung"
        timer, matched_g = start_telegram_pomodoro_timer(
            db=db,
            user=user,
            chat_id=eff_chat_id,
            topic=topic,
            duration_minutes=mins,
        )
        end_hm = timer.ends_at.strftime("%H:%M")
        tag = f"Mục tiêu: {matched_g.title}" if matched_g else "⚡ Học tự do / Môn ngoài mục tiêu lớn"
        return {
            "status": "EXECUTED",
            "type": "START_POMODORO",
            "record_id": timer.id,
            "timer_id": timer.id,
            "duration_minutes": mins,
            "ends_at_hm": end_hm,
            "summary": f"Đang bấm giờ Pomodoro {mins} phút: '{timer.topic}' ({tag}) — Hết giờ lúc {end_hm}",
        }

    if act_type == "MARK_CLASS_ATTENDANCE":
        c_date = _parse_safe_iso_date(action.get("date"), today)
        schedules = db.query(SchoolClassSchedule).filter(
            SchoolClassSchedule.user_id == uid,
            SchoolClassSchedule.is_active == True,
        ).all()
        if not schedules:
            return None
        matched_sc = None
        nt = _normalize_task_title(raw_title) if raw_title else ""
        day_scs = [sc for sc in schedules if is_class_scheduled_on_date(sc, c_date)]
        pool = day_scs or schedules
        for sc in pool:
            nc = _normalize_task_title(sc.course_name)
            if nt and nc and (nt in nc or nc in nt):
                matched_sc = sc
                break
        if not matched_sc and len(day_scs) == 1:
            matched_sc = day_scs[0]
        if not matched_sc:
            return None

        att_status = (action.get("attendance_status") or "attended").strip().lower()
        if att_status not in ("attended", "cancelled", "absent"):
            att_status = "attended"
        att = db.query(SchoolClassAttendance).filter(
            SchoolClassAttendance.user_id == uid,
            SchoolClassAttendance.schedule_id == matched_sc.id,
            SchoolClassAttendance.class_date == c_date,
        ).first()
        prev_status = att.status if att else None
        if not att:
            att = SchoolClassAttendance(
                user_id=uid,
                schedule_id=matched_sc.id,
                class_date=c_date,
                status=att_status,
                checked_in_at=now if att_status == "attended" else None,
            )
            db.add(att)
        else:
            att.status = att_status
            att.checked_in_at = now if att_status == "attended" else None
        db.commit()
        db.refresh(att)
        invalidate_user_cache(user)
        label_vn = "Đã điểm danh đi học" if att_status == "attended" else "Đã báo nghỉ học"
        return {
            "status": "EXECUTED",
            "type": "MARK_CLASS_ATTENDANCE",
            "record_id": att.id,
            "prev_status": prev_status,
            "summary": f"{label_vn} môn '{matched_sc.course_name}' ({c_date.strftime('%d/%m')}) trên Thời khóa biểu Web",
        }

    if act_type == "ADD_REVIEW_CARDS":
        from app.services.srs_service import create_review_cards_bulk

        subj = (action.get("subject") or raw_title or "Tổng hợp").strip()[:80]
        raw_cards = action.get("cards") or []
        norm_cards = []
        for rc in raw_cards[:15]:
            if isinstance(rc, dict) and rc.get("front") and rc.get("back"):
                norm_cards.append({
                    "subject": subj,
                    "card_type": rc.get("card_type") or ("vocab" if any(w in subj.lower() for w in ("tiếng anh", "english", "ielts", "từ vựng")) else "concept"),
                    "front": str(rc.get("front")).strip(),
                    "back": str(rc.get("back")).strip(),
                    "hint": str(rc.get("hint") or "").strip(),
                })
        if not norm_cards:
            return None
        created_cards = create_review_cards_bulk(db, uid, norm_cards, due_today=False)
        if not created_cards:
            return None
        invalidate_user_cache(user)
        return {
            "status": "EXECUTED",
            "type": "ADD_REVIEW_CARDS",
            "record_id": created_cards[0].id,
            "card_ids": [c.id for c in created_cards],
            "summary": f"Đã tạo {len(created_cards)} thẻ ôn tập SM-2 môn '{subj}' (hẹn ôn lần 1 vào ngày mai, gõ /ontap để ôn thử ngay)",
        }

    if act_type == "ADD_FIXED_BILL":
        amt = round(abs(float(action.get("amount") or 0)), 0)
        if amt <= 0 or amt > 500_000_000:
            return None
        due_d = max(1, min(31, int(action.get("due_day") or 1)))
        title = (raw_title or "Phí cố định hằng tháng")[:120]
        icon = "🤖" if "ai" in title.lower() else ("📶" if "4g" in title.lower() or "mạng" in title.lower() else "📌")
        bill = MonthlyFixedBill(
            user_id=uid,
            title=title,
            icon=icon,
            monthly_amount=amt,
            due_day=due_d,
            reserved_amount=0.0,
            reserved_month=today.strftime("%Y-%m"),
            last_paid_month=None,
            auto_remind=True,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        db.add(bill)
        db.commit()
        db.refresh(bill)
        invalidate_user_cache(user)
        return {
            "status": "EXECUTED",
            "type": "ADD_FIXED_BILL",
            "record_id": bill.id,
            "summary": f"Đã thêm Phí cố định hằng tháng: {icon} {bill.title} ({int(amt):,}đ/tháng • hạn ngày {due_d:02d})",
        }

    if act_type in ("RESERVE_FIXED_BILL", "PAY_FIXED_BILL"):
        from app.routers.focus.finance_jars import _next_month_ym, format_monthly_fixed_bill

        bills = (
            db.query(MonthlyFixedBill)
            .filter(MonthlyFixedBill.user_id == uid, MonthlyFixedBill.is_active == True)
            .all()
        )
        if not bills:
            return None
        matched_b = None
        nt = _normalize_task_title(raw_title) if raw_title else ""
        for b in bills:
            nb = _normalize_task_title(b.title)
            if nt and nb and (nt in nb or nb in nt):
                matched_b = b
                break
        if not matched_b and len(bills) == 1:
            matched_b = bills[0]
        if not matched_b:
            return None

        f_info = format_monthly_fixed_bill(matched_b, ref_date=today)
        living = _ensure_living_jar(db, uid)

        if act_type == "RESERVE_FIXED_BILL":
            req_amt = round(abs(float(action.get("amount") or f_info.remaining_to_reserve)), 0)
            res_amt = min(req_amt, f_info.remaining_to_reserve) if f_info.remaining_to_reserve > 0 else 0.0
            if res_amt <= 0:
                return None
            living_bal = round(float(living.current_balance or 0), 0)
            if living_bal < res_amt:
                return None
            prev_res = float(matched_b.reserved_amount or 0)
            prev_res_m = matched_b.reserved_month
            living.current_balance = round(living_bal - res_amt, 0)
            living.updated_at = now
            matched_b.reserved_amount = round(prev_res + res_amt, 0)
            matched_b.reserved_month = f_info.target_cycle_ym
            matched_b.updated_at = now
            tx = JarTransaction(
                jar_id=living.id,
                user_id=uid,
                amount=-res_amt,
                transaction_type="FIXED_BILL_RESERVE",
                category="phi_co_dinh",
                description=f"🔒 Cất giữ phí cố định ({f_info.target_cycle_ym}): {matched_b.title}",
                transaction_time=now,
            )
            db.add(tx)
            db.commit()
            db.refresh(tx)
            invalidate_user_cache(user)
            return {
                "status": "EXECUTED",
                "type": "RESERVE_FIXED_BILL",
                "record_id": tx.id,
                "bill_id": matched_b.id,
                "jar_id": living.id,
                "amount": res_amt,
                "prev_reserved": prev_res,
                "prev_reserved_month": prev_res_m,
                "summary": f"Đã cất giữ riêng {int(res_amt):,}đ cho '{matched_b.title}' kỳ {f_info.target_cycle_ym} (Ví rảnh còn {int(living.current_balance):,}đ)",
            }

        # PAY_FIXED_BILL
        used_res = min(f_info.monthly_amount, f_info.reserved_amount)
        extra_wallet = max(0.0, round(f_info.monthly_amount - used_res, 0))
        prev_paid_m = matched_b.last_paid_month
        prev_res = float(matched_b.reserved_amount or 0)
        prev_res_m = matched_b.reserved_month
        prev_bal = round(float(living.current_balance or 0), 0)
        sync_tx = None
        exp_tx = None

        if extra_wallet > 0:
            raw_after = round(prev_bal - extra_wallet, 0)
            if raw_after < 0:
                sync_tx = JarTransaction(
                    jar_id=living.id,
                    user_id=uid,
                    amount=abs(raw_after),
                    transaction_type="BALANCE_SYNC",
                    category="dong_bo_so_du",
                    description=f"Bù khoản thu có sẵn ngoài sổ để đóng '{matched_b.title}'",
                    transaction_time=now,
                )
                db.add(sync_tx)
                db.flush()
                living.current_balance = 0.0
            else:
                living.current_balance = raw_after
            living.updated_at = now
            exp_tx = JarTransaction(
                jar_id=living.id,
                user_id=uid,
                amount=-extra_wallet,
                transaction_type="EXPENSE",
                category="phi_co_dinh",
                description=f"Thanh toán phí cố định ({f_info.target_cycle_ym}): {matched_b.title}",
                transaction_time=now,
            )
            db.add(exp_tx)
            db.flush()

        matched_b.reserved_amount = max(0.0, round(prev_res - used_res, 0))
        matched_b.last_paid_month = f_info.target_cycle_ym
        matched_b.reserved_month = _next_month_ym(f_info.target_cycle_ym)
        matched_b.updated_at = now
        db.commit()
        invalidate_user_cache(user)
        return {
            "status": "EXECUTED",
            "type": "PAY_FIXED_BILL",
            "record_id": matched_b.id,
            "exp_tx_id": exp_tx.id if exp_tx else None,
            "sync_tx_id": sync_tx.id if sync_tx else None,
            "wallet_shortfall": abs(round(prev_bal - extra_wallet, 0)) if (extra_wallet > 0 and prev_bal < extra_wallet) else 0.0,
            "jar_id": living.id,
            "prev_balance": prev_bal,
            "prev_paid_month": prev_paid_m,
            "prev_reserved": prev_res,
            "prev_reserved_month": prev_res_m,
            "summary": f"✅ Đã thanh toán '{matched_b.title}' kỳ {f_info.target_cycle_ym} ({int(f_info.monthly_amount):,}đ"
            + (f", dùng {int(used_res):,}đ đã cất giữ sẵn" if used_res > 0 else "")
            + ")",
        }

    return None


def undo_executed_ai_actions(
    db: Session,
    user: Optional[User],
    executed_items: List[Dict[str, Any]],
) -> List[str]:
    """Hoàn tác toàn bộ thao tác AI vừa thực thi khi người dùng bấm nút '↩️ Hoàn tác'."""
    uid = user.id if user else None
    undone_summaries: List[str] = []

    for item in executed_items:
        if item.get("status") != "EXECUTED":
            continue
        act_type = item.get("type")
        rec_id = item.get("record_id")
        if not rec_id:
            continue

        if act_type == "ADD_TASK":
            t = db.query(DailyMatrixTask).filter(DailyMatrixTask.id == rec_id, DailyMatrixTask.user_id == uid).first()
            if t:
                undone_summaries.append(f"Đã xóa lại việc '{t.title}'")
                db.delete(t)
        elif act_type == "RESCHEDULE_TASK":
            t = db.query(DailyMatrixTask).filter(DailyMatrixTask.id == rec_id, DailyMatrixTask.user_id == uid).first()
            if t and item.get("prev_date"):
                t.date = _parse_safe_iso_date(item.get("prev_date"), vn_today())
                undone_summaries.append(f"Đã trả '{t.title}' về ngày {t.date.strftime('%d/%m')}")
        elif act_type == "COMPLETE_TASK":
            t = db.query(DailyMatrixTask).filter(DailyMatrixTask.id == rec_id, DailyMatrixTask.user_id == uid).first()
            if t:
                t.is_completed = False
                t.completed_at = None
                undone_summaries.append(f"Đã bỏ đánh dấu xong '{t.title}'")
        elif act_type in ("LOG_EXPENSE", "LOG_INCOME"):
            tx = db.query(JarTransaction).filter(JarTransaction.id == rec_id, JarTransaction.user_id == uid).first()
            sync_id = item.get("sync_tx_id")
            sync_row = (
                db.query(JarTransaction).filter(JarTransaction.id == sync_id, JarTransaction.user_id == uid).first()
                if sync_id
                else None
            )
            if tx:
                jar = db.query(FinancialJar).filter(FinancialJar.id == tx.jar_id).first()
                if jar:
                    delta_back = float(tx.amount or 0) + (float(sync_row.amount or 0) if sync_row else 0.0)
                    jar.current_balance = max(0.0, round(float(jar.current_balance or 0) - delta_back, 0))
                undone_summaries.append(f"Đã hoàn tác giao dịch {int(tx.amount):,}đ ({tx.description})")
                db.delete(tx)
            if sync_row:
                db.delete(sync_row)
        elif act_type == "SET_JAR_BALANCE":
            jar_id = item.get("jar_id")
            jar = db.query(FinancialJar).filter(FinancialJar.id == jar_id, FinancialJar.user_id == uid).first()
            if jar and "prev_balance" in item:
                jar.current_balance = round(float(item["prev_balance"]), 0)
                undone_summaries.append(f"Đã khôi phục số dư {jar.name} về {int(jar.current_balance):,}đ")
            tx = db.query(JarTransaction).filter(JarTransaction.id == rec_id, JarTransaction.user_id == uid).first()
            if tx:
                db.delete(tx)
        elif act_type == "ADD_GIG_SHIFT":
            sp = db.query(GigShiftPlan).filter(GigShiftPlan.id == rec_id, GigShiftPlan.user_id == uid).first()
            if sp:
                undone_summaries.append(f"Đã xóa lại ca chạy '{sp.title}' ({sp.shift_date.strftime('%d/%m')})")
                db.delete(sp)
        elif act_type == "DELETE_TASK":
            snap = item.get("snapshot") or {}
            if snap.get("title"):
                restored = DailyMatrixTask(
                    user_id=uid,
                    title=snap["title"],
                    description=snap.get("description"),
                    date=_parse_safe_iso_date(snap.get("date"), vn_today()),
                    quadrant=int(snap.get("quadrant") or 1),
                    is_completed=bool(snap.get("is_completed", False)),
                    order_index=0,
                )
                db.add(restored)
                undone_summaries.append(f"Đã khôi phục lại việc '{restored.title}'")
        elif act_type == "COMPLETE_GIG_SHIFT":
            sp = db.query(GigShiftPlan).filter(GigShiftPlan.id == rec_id, GigShiftPlan.user_id == uid).first()
            amt = float(item.get("amount") or 0)
            if item.get("sub_goal_id"):
                sg = db.query(FinancialSubGoal).filter(FinancialSubGoal.id == item["sub_goal_id"]).first()
                if sg:
                    sg.saved_amount = float(item.get("prev_sub_saved", 0))
                    sg.is_completed = bool(item.get("prev_sub_done", False))
            elif item.get("jar_id"):
                jar = db.query(FinancialJar).filter(FinancialJar.id == item["jar_id"]).first()
                if jar:
                    jar.current_balance = round(float(jar.current_balance or 0) - amt, 0)
            if item.get("tx_id"):
                tx = db.query(JarTransaction).filter(JarTransaction.id == item["tx_id"]).first()
                if tx:
                    db.delete(tx)
            if sp:
                if item.get("created_new_shift"):
                    undone_summaries.append(f"Đã hoàn tác chốt ca chạy +{int(amt):,}đ ({sp.title})")
                    db.delete(sp)
                else:
                    sp.status = "planned"
                    sp.earned_amount = 0.0
                    sp.completed_at = None
                    undone_summaries.append(f"Đã mở lại ca chạy '{sp.title}' về trạng thái chưa chốt")
        elif act_type == "ALLOCATE_TO_GOAL":
            amt = float(item.get("amount") or 0)
            src_jar = db.query(FinancialJar).filter(FinancialJar.id == item.get("source_jar_id")).first()
            if src_jar:
                src_jar.current_balance = round(float(src_jar.current_balance or 0) + amt, 0)
            if item.get("sub_goal_id"):
                sg = db.query(FinancialSubGoal).filter(FinancialSubGoal.id == item["sub_goal_id"]).first()
                if sg:
                    sg.saved_amount = float(item.get("prev_sub_saved", 0))
                    sg.is_completed = bool(item.get("prev_sub_done", False))
            elif item.get("dest_jar_id"):
                dj = db.query(FinancialJar).filter(FinancialJar.id == item["dest_jar_id"]).first()
                if dj:
                    dj.current_balance = round(float(dj.current_balance or 0) - amt, 0)
            tx = db.query(JarTransaction).filter(JarTransaction.id == rec_id).first()
            if tx:
                db.delete(tx)
            undone_summaries.append(f"Đã hoàn trả {int(amt):,}đ về lại Số Tiền Hiện Có")
        elif act_type == "LOG_STUDY_SESSION":
            sess = db.query(StudySessionLog).filter(StudySessionLog.id == rec_id, StudySessionLog.user_id == uid).first()
            hrs = float(item.get("hours") or 0)
            if item.get("goal_id") and hrs > 0:
                g = db.query(StudyGoal).filter(StudyGoal.id == item["goal_id"]).first()
                if g:
                    from app.routers.focus.common import _propagate_goal_hours
                    g.current_hours = max(0.0, round(float(g.current_hours or 0) - hrs, 2))
                    _propagate_goal_hours(db, g.parent_id, -hrs, datetime.datetime.utcnow())
            if sess:
                db.delete(sess)
                undone_summaries.append(f"Đã hoàn tác phiên học {hrs} giờ")
        elif act_type == "MARK_CLASS_ATTENDANCE":
            att = db.query(SchoolClassAttendance).filter(SchoolClassAttendance.id == rec_id, SchoolClassAttendance.user_id == uid).first()
            if att:
                if item.get("prev_status") is None:
                    db.delete(att)
                else:
                    att.status = item["prev_status"]
                undone_summaries.append("Đã hoàn tác điểm danh buổi học")
        elif act_type == "START_POMODORO":
            tm = db.query(TelegramPomodoroTimer).filter(TelegramPomodoroTimer.id == rec_id).first()
            if tm and tm.status == "running":
                tm.status = "cancelled"
                undone_summaries.append(f"Đã hủy phiên bấm giờ '{tm.topic}'")
        elif act_type == "ADD_REVIEW_CARDS":
            from app.models import StudyReviewCard

            c_ids = item.get("card_ids") or ([rec_id] if rec_id else [])
            if c_ids:
                db.query(StudyReviewCard).filter(
                    StudyReviewCard.id.in_(c_ids),
                    StudyReviewCard.user_id == uid,
                ).update({StudyReviewCard.is_active: False}, synchronize_session=False)
                undone_summaries.append(f"Đã xóa {len(c_ids)} thẻ ôn tập vừa tạo")
        elif act_type == "ADD_FIXED_BILL":
            fb = db.query(MonthlyFixedBill).filter(MonthlyFixedBill.id == rec_id, MonthlyFixedBill.user_id == uid).first()
            if fb:
                undone_summaries.append(f"Đã xóa lại khoản phí cố định '{fb.title}'")
                db.delete(fb)
        elif act_type == "RESERVE_FIXED_BILL":
            fb = db.query(MonthlyFixedBill).filter(MonthlyFixedBill.id == item.get("bill_id"), MonthlyFixedBill.user_id == uid).first()
            jar = db.query(FinancialJar).filter(FinancialJar.id == item.get("jar_id")).first()
            amt = float(item.get("amount") or 0)
            if jar:
                jar.current_balance = round(float(jar.current_balance or 0) + amt, 0)
            if fb:
                fb.reserved_amount = float(item.get("prev_reserved", 0.0))
                fb.reserved_month = item.get("prev_reserved_month")
                undone_summaries.append(f"Đã trả {int(amt):,}đ cất giữ '{fb.title}' về lại Ví")
            tx = db.query(JarTransaction).filter(JarTransaction.id == rec_id).first()
            if tx:
                db.delete(tx)
        elif act_type == "PAY_FIXED_BILL":
            fb = db.query(MonthlyFixedBill).filter(MonthlyFixedBill.id == rec_id, MonthlyFixedBill.user_id == uid).first()
            jar = db.query(FinancialJar).filter(FinancialJar.id == item.get("jar_id")).first()
            if jar and "prev_balance" in item:
                jar.current_balance = float(item["prev_balance"])
            if fb:
                fb.last_paid_month = item.get("prev_paid_month")
                fb.reserved_amount = float(item.get("prev_reserved", 0.0))
                fb.reserved_month = item.get("prev_reserved_month")
                undone_summaries.append(f"Đã hoàn tác thanh toán '{fb.title}'")
            for tid_key in ("exp_tx_id", "sync_tx_id"):
                tid_v = item.get(tid_key)
                if tid_v:
                    t_row = db.query(JarTransaction).filter(JarTransaction.id == tid_v).first()
                    if t_row:
                        db.delete(t_row)

    if undone_summaries:
        db.commit()
        invalidate_user_cache(user)
    return undone_summaries


def build_suggestion_button_label(actions: List[Dict[str, Any]]) -> str:
    """Sinh nhãn nút xác nhận tự nhiên cho 1 hoặc nhiều hành động trong cùng 1 câu tâm sự."""
    if not actions:
        return "✅ Thực hiện giúp tui"
    if len(actions) > 1:
        types = {(a.get("type") or "").upper() for a in actions}
        total_amt = sum(round(abs(float(a.get("amount") or 0)), 0) for a in actions)
        if types == {"LOG_EXPENSE"} and total_amt > 0:
            return f"✅ Ghi cả {len(actions)} khoản chi (-{int(total_amt):,}đ)"
        if types == {"LOG_INCOME"} and total_amt > 0:
            return f"✅ Ghi cả {len(actions)} khoản thu (+{int(total_amt):,}đ)"
        if types.issubset({"ADD_TASK", "RESCHEDULE_TASK"}):
            return f"✅ Chốt lên lịch ({len(actions)} việc)"
        return f"✅ Thực hiện cả {len(actions)} mục"

    action = actions[0]
    act_type = (action.get("type") or "").upper()
    amt = round(abs(float(action.get("amount") or 0)), 0)
    title = (action.get("title") or "").strip()[:22]
    if act_type == "LOG_EXPENSE" and amt > 0:
        return f"✅ Ghi chi {int(amt):,}đ"
    if act_type == "LOG_INCOME" and amt > 0:
        return f"✅ Ghi thu +{int(amt):,}đ"
    if act_type == "SET_JAR_BALANCE":
        signed_amt = round(float(action.get("amount") or 0), 0)
        return f"✅ Cập nhật số dư {int(signed_amt):,}đ"
    if act_type == "ADD_TASK":
        return f"✅ Lên lịch: {title or 'Việc mới'}"
    if act_type == "RESCHEDULE_TASK":
        d_raw = (action.get("date") or "")[-5:].replace("-", "/")
        return f"✅ Dời sang {d_raw}" if d_raw else "✅ Dời lịch giúp tui"
    if act_type == "COMPLETE_TASK":
        return "✅ Đánh dấu xong"
    if act_type == "ADD_GIG_SHIFT":
        return "✅ Lên lịch ca chạy"
    if act_type == "COMPLETE_GIG_SHIFT":
        return f"✅ Chốt ca chạy +{int(amt):,}đ" if amt > 0 else "✅ Chốt ca chạy"
    if act_type == "ALLOCATE_TO_GOAL":
        return f"✅ Trích góp {int(amt):,}đ" if amt > 0 else "✅ Góp vào mục tiêu"
    if act_type == "ADD_REVIEW_CARDS":
        return f"🧠 Lưu thẻ ôn {title or 'mới'}"
    if act_type == "ADD_FIXED_BILL":
        return f"✅ Thêm phí tháng: {title or 'Mới'}"
    if act_type == "RESERVE_FIXED_BILL":
        return f"🔒 Cất giữ {int(amt):,}đ" if amt > 0 else "🔒 Cất giữ phí tháng"
    if act_type == "PAY_FIXED_BILL":
        return f"✅ Đóng phí: {title or 'Tháng này'}"
    if act_type == "DELETE_TASK":
        return "✅ Xóa việc này"
    if act_type == "LOG_STUDY_SESSION":
        hrs = action.get("hours") or action.get("amount") or 0
        return f"✅ Ghi +{hrs}h học"
    if act_type == "START_POMODORO":
        mins = action.get("minutes") or 25
        return f"⏱️ Bấm giờ {mins} phút"
    if act_type == "MARK_CLASS_ATTENDANCE":
        return "✅ Điểm danh lên Web"
    return "✅ Thực hiện giúp tui"


def handle_natural_telegram_conversation(
    db: Session,
    user: Optional[User],
    chat_id: str,
    user_text: str,
    update_id: Optional[int] = None,
    media_part: Optional[Dict[str, Any]] = None,
    media_kind: Optional[str] = None,
    room_role: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Xử lý trọn vẹn 1 lượt trò chuyện AI cá nhân hóa trên Telegram (hỗ trợ cả Text, Voice & Ảnh chụp bill/lịch):
    - Chống xử lý lặp update_id
    - Nạp lịch sử hội thoại + hồ sơ cá nhân hóa thật 100% của đúng user
    - Gọi Gemini 2.5 Flash đa phương thức (hoặc fallback tự nhiên)
    - Lưu ghi nhớ cá nhân mới (nếu có) & thực thi EXECUTE / đề xuất đa mục SUGGEST
    """
    uid = user.id if user else None
    friendly_name = resolve_friendly_first_name(user)

    if update_id is not None:
        dup = (
            db.query(TelegramChatMessage.id)
            .filter(TelegramChatMessage.telegram_update_id == update_id)
            .first()
        )
        if dup:
            return None

    recent_rows = (
        db.query(TelegramChatMessage)
        .filter(
            TelegramChatMessage.chat_id == chat_id,
            TelegramChatMessage.role.in_(("user", "assistant")),
        )
        .order_by(TelegramChatMessage.id.desc())
        .limit(14)
        .all()
    )
    recent_rows.reverse()
    history: List[Dict[str, str]] = []
    for r in recent_rows:
        hist_content = r.content
        if r.role == "assistant" and r.action_meta:
            try:
                am = json.loads(r.action_meta)
                if am.get("mode") == "EXECUTED":
                    done_str = "; ".join(
                        it.get("summary", "") for it in (am.get("items") or []) if it.get("summary")
                    )
                    if done_str:
                        hist_content = (
                            f"{hist_content}\n"
                            f"[HỆ THỐNG ĐÃ GHI SỔ XONG Ở LƯỢT NÀY: {done_str} — CẤM GHI TRÙNG LẠI CÁC KHOẢN NÀY Ở LƯỢT SAU!]"
                        )
            except Exception:
                pass
        history.append({"role": r.role, "content": hist_content})

    effective_prompt = (user_text or "").strip()
    stored_user_content = effective_prompt
    if media_part and media_kind == "voice":
        stored_user_content = f"[🎙️ Tin nhắn thoại] {effective_prompt}".strip()
        if not effective_prompt:
            effective_prompt = (
                f"{friendly_name} vừa gửi một tin nhắn thoại tiếng Việt. "
                f"Hãy nghe nội dung thoại, trả lời thân thiện xưng 'tui - {friendly_name}' và trích xuất đầy đủ các hành động (nếu có)."
            )
    elif media_part and media_kind == "photo":
        stored_user_content = f"[📸 Gửi ảnh] {effective_prompt}".strip()
        if not effective_prompt:
            effective_prompt = (
                f"{friendly_name} vừa gửi một bức ảnh (có thể là biên lai chuyển khoản ngân hàng / MoMo / hóa đơn / lịch học / bài tập). "
                f"Hãy đọc kỹ thông tin trên ảnh, trả lời tự nhiên xưng 'tui - {friendly_name}' và đề xuất/ghi nhận hành động tương ứng."
            )

    user_msg_row = TelegramChatMessage(
        user_id=uid,
        chat_id=chat_id,
        telegram_update_id=update_id,
        role="user",
        content=stored_user_content or "[Tin nhắn đa phương thức]",
    )
    db.add(user_msg_row)
    db.commit()

    setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == uid).first() if uid else None
    live_context = build_user_live_context(db, user, setting=setting)
    if room_role == "taichinh":
        live_context += "\n\n[NGỮ CẢNH PHÒNG CHAT]: Người dùng đang ở phòng riêng **💸 Chi Tiêu & Hũ Tết** — hãy tập trung tối đa vào số liệu Thu–Chi, Phí cố định, Hũ Tết & Dự báo tài chính."
    elif room_role == "tamsu":
        live_context += "\n\n[NGỮ CẢNH PHÒNG CHAT]: Người dùng đang ở phòng riêng **💬 Tâm Sự & Phân Tích Sâu** — hãy ưu tiên đồng cảm sâu sắc, gỡ rối tâm lý, chiến lược học tập & cân bằng cuộc sống (chế độ Deep Coaching)."
    elif room_role == "pomo":
        live_context += "\n\n[NGỮ CẢNH PHÒNG CHAT]: Người dùng đang ở phòng riêng **⏱️ Học Tập & Pomodoro** — hãy tập trung vào bấm giờ học, tiến độ mục tiêu lớn & chống xao nhãng."
    elif room_role == "ontap":
        live_context += "\n\n[NGỮ CẢNH PHÒNG CHAT]: Người dùng đang ở phòng riêng **🧠 Ôn Tập & Ghi Nhớ (SRS SM-2)** — khi họ kể vừa học môn mới, hãy hỏi ngược chi tiết để tạo thẻ `ADD_REVIEW_CARDS`, hoặc chấm câu trả lời ôn tập của họ và khuyến khích ôn sạch thẻ rồi học kiến thức mới tiếp!"
    extra_keys_db = (getattr(setting, "extra_gemini_keys", None) or "").strip() if setting else None
    ctx_tok = _current_extra_keys_var.set(extra_keys_db or None)
    try:
        if media_part is not None:
            ai_result = call_gemini_telegram_agent(
                friendly_name,
                effective_prompt,
                history,
                live_context,
                media_part=media_part,
            )
        else:
            ai_result = call_gemini_telegram_agent(
                friendly_name,
                effective_prompt,
                history,
                live_context,
            )
    finally:
        _current_extra_keys_var.reset(ctx_tok)
    if not ai_result:
        if media_part and not (user_text or "").strip():
            ai_result = {
                "reply": (
                    f"Tui nhận được {'tin nhắn thoại' if media_kind == 'voice' else 'ảnh'} của {friendly_name} rồi nè, "
                    f"nhưng kết nối Gemini AI đang chập chờn vài giây nên tui chưa nghe/đọc được file. "
                    f"{friendly_name} nhắn chữ tóm tắt hoặc gửi lại giúp tui nha!"
                ),
                "actions": [],
            }
        else:
            ai_result = build_fallback_agent_response(friendly_name, effective_prompt, live_context)

    mem_to_save = (ai_result.get("personal_memory_to_save") or "").strip()
    if mem_to_save and uid:
        save_user_personal_memory(db, uid, mem_to_save)

    reply_raw = (ai_result.get("reply") or "").strip()
    if not reply_raw:
        reply_raw = f"Tui nghe rõ rồi nha {friendly_name}! Cứ kể tiếp hoặc bảo tui hỗ trợ nhé."

    raw_actions = ai_result.get("actions") or []

    # Chốt chặn chống AI nói 'đã ghi/cập nhật rồi' nhưng quên sinh mảng actions:
    # tự động cứu hộ bằng bộ trích xuất dự phòng từ tin nhắn hiện tại hoặc tin nhắn ngay trước đó!
    if not raw_actions:
        low_reply = reply_raw.lower()
        claimed_write = any(
            phrase in low_reply
            for phrase in (
                "đã ghi",
                "đã cập nhật",
                "đã thêm",
                "đã chốt",
                "đã cộng",
                "đã trừ",
                "đã đồng bộ",
                "đã bấm giờ",
                "vào hệ thống rồi",
            )
        )
        if claimed_write:
            combined_probe = user_text
            if not _extract_all_money_clauses(user_text) and history:
                last_user_msgs = [h["content"] for h in history if h.get("role") == "user"]
                if last_user_msgs:
                    combined_probe = f"{last_user_msgs[-1]} . {user_text}"
            rescued = build_fallback_agent_response(friendly_name, combined_probe, live_context)
            rescued_actions = rescued.get("actions") or []
            if rescued_actions:
                for ra in rescued_actions:
                    ra["mode"] = "EXECUTE"
                raw_actions = rescued_actions

    executed_records: List[Dict[str, Any]] = []
    suggested_actions: List[Dict[str, Any]] = []

    for act in raw_actions[:5]:
        if not isinstance(act, dict):
            continue
        act_type = (act.get("type") or "NONE").upper()
        if act_type == "NONE":
            continue
        act_mode = (act.get("mode") or "SUGGEST").upper()
        if act_mode == "EXECUTE":
            exec_res = execute_single_ai_action(db, user, act, chat_id=chat_id)
            if exec_res:
                executed_records.append(exec_res)
        else:
            suggested_actions.append(act)

    raw_follow_ups = ai_result.get("follow_up_prompts") if isinstance(ai_result, dict) else None
    follow_ups: List[str] = []
    if isinstance(raw_follow_ups, list):
        for fp in raw_follow_ups:
            if isinstance(fp, str):
                cleaned_fp = fp.strip()
                if 3 <= len(cleaned_fp) <= 44 and cleaned_fp not in follow_ups:
                    follow_ups.append(cleaned_fp)
            if len(follow_ups) >= 2:
                break

    meta_payload: Optional[Dict[str, Any]] = None
    if executed_records:
        meta_payload = {"mode": "EXECUTED", "items": executed_records}
    elif suggested_actions:
        meta_payload = {"mode": "SUGGESTED", "proposals": suggested_actions[:5]}
    if follow_ups:
        if meta_payload is None:
            meta_payload = {"mode": "CHAT"}
        meta_payload["follow_ups"] = follow_ups

    full_reply_md = reply_raw
    total_shortfall = round(
        sum(float(it.get("wallet_shortfall") or 0) for it in executed_records),
        0,
    )
    if executed_records:
        if executed_records:
            invalidate_telegram_context_cache(uid)
        summary_lines = "\n".join(f"⚡ `{it['summary']}`" for it in executed_records)
        full_reply_md = f"{reply_raw}\n\n{summary_lines}"
        if total_shortfall > 0:
            low_rep = reply_raw.lower()
            already_warned = ("quên nhập" in low_rep or "nhầm" in low_rep or "thiếu" in low_rep) and "âm" in low_rep
            if not already_warned:
                full_reply_md += (
                    f"\n\n🤔 **Khoản này đang bị âm `-{int(total_shortfall):,}đ` so với số dư Ví trên sổ đó {friendly_name}!**\n"
                    f"{friendly_name} thử ngẫm xem **có quên nhập khoản tiền nào vừa nhận được** (chạy ship, tiền mặt có sẵn, ai chuyển khoản...) "
                    f"hay **nhập nhầm số tiền chi** không nhé?\n"
                    f"• *Nếu thực tế trong túi/TK vẫn còn dư tiền: bấm nút khai báo lại số dư bên dưới.*\n"
                    f"• *Nếu đã tiêu hết sạch về `0đ`: cứ giữ nguyên (tui đã neo Ví dừng ở `0đ`, không để âm ảo).*\n"
                    f"• *Nếu nhập nhầm số tiền: bấm `↩️ Hoàn tác` bên dưới nha!*"
                )
    elif suggested_actions and uid:
        sug_exp_total = sum(
            round(abs(float(a.get("amount") or 0)), 0)
            for a in suggested_actions
            if (a.get("type") or "").upper() == "LOG_EXPENSE"
        )
        if sug_exp_total > 0:
            try:
                from app.routers.focus.finance_jars import compute_cumulative_finance_summary

                cum_now = compute_cumulative_finance_summary(db, uid, ref_date=vn_today())
                proj_month = int(round(cum_now["month_expense_total"] + sug_exp_total, 0))
                proj_all = int(round(cum_now["all_time_expense_total"] + sug_exp_total, 0))
                proj_grand = int(round(cum_now["tet_jar_earned_total"] + proj_all, 0))
                full_reply_md += (
                    f"\n\n🧾 *Nếu chốt sẽ cộng thêm `+{int(sug_exp_total):,}đ` vào Sổ Chi Tiêu → "
                    f"T{vn_today().month}: `{proj_month:,}đ` | Sổ Chi: `{proj_all:,}đ` + "
                    f"{cum_now['tet_jar_name']}: `{int(cum_now['tet_jar_earned_total']):,}đ` = "
                    f"Tổng cộng: `{proj_grand:,}đ`.*"
                )
            except Exception:
                pass

    assistant_row = TelegramChatMessage(
        user_id=uid,
        chat_id=chat_id,
        role="assistant",
        content=reply_raw,
        action_meta=json.dumps(meta_payload, ensure_ascii=False) if meta_payload else None,
    )
    db.add(assistant_row)
    db.commit()
    db.refresh(assistant_row)

    reply_markup: Optional[Dict[str, Any]] = None
    pomo_exec = next((it for it in executed_records if it.get("type") == "START_POMODORO" and it.get("timer_id")), None)
    if pomo_exec:
        reply_markup = build_pomodoro_control_keyboard(int(pomo_exec["timer_id"]))
    elif executed_records and total_shortfall > 0:
        reply_markup = {
            "inline_keyboard": [
                [{"text": "↩️ Hoàn tác thao tác vừa rồi", "callback_data": f"ai_undo_{assistant_row.id}"}],
                [{"text": "💵 Báo lại tiền thực tế đang còn", "callback_data": "ask_sync_wallet"}],
            ]
        }
    elif executed_records:
        kb_exec: List[List[Dict[str, Any]]] = [
            [{"text": "↩️ Hoàn tác thao tác vừa rồi", "callback_data": f"ai_undo_{assistant_row.id}"}]
        ]
        timed_task_exec = next(
            (it for it in executed_records if it.get("type") == "ADD_TASK" and it.get("scheduled_time")),
            None,
        )
        if timed_task_exec:
            api_base = (
                os.getenv("BACKEND_PUBLIC_URL")
                or os.getenv("RENDER_EXTERNAL_URL")
                or "https://pomodoro-lifequest.onrender.com"
            ).rstrip("/")
            kb_exec.append([
                {
                    "text": f"⏰ Đặt báo thức {timed_task_exec['scheduled_time']} trên iPhone",
                    "url": f"{api_base}/api/notifications/ios-shortcut-trigger?name=SyncLifeQuestAlarm",
                }
            ])
        elif follow_ups:
            kb_exec.append([{"text": f"💬 {follow_ups[0][:34]}", "callback_data": f"ai_ask_{assistant_row.id}_0"}])
        reply_markup = {"inline_keyboard": kb_exec}
    elif suggested_actions:
        btn_label = build_suggestion_button_label(suggested_actions)
        reply_markup = {
            "inline_keyboard": [
                [
                    {"text": btn_label, "callback_data": f"ai_confirm_{assistant_row.id}"},
                    {"text": "❌ Thôi khỏi", "callback_data": f"ai_skip_{assistant_row.id}"},
                ]
            ]
        }
    elif follow_ups:
        reply_markup = {
            "inline_keyboard": [
                [{"text": f"💬 {fp[:34]}", "callback_data": f"ai_ask_{assistant_row.id}_{idx}"}]
                for idx, fp in enumerate(follow_ups[:2])
            ]
        }

    html_formatted = format_ai_text_for_telegram_html(full_reply_md)
    chunks = split_telegram_chunks(html_formatted)
    return {
        "html_chunks": chunks,
        "plain_fallback": full_reply_md,
        "reply_markup": reply_markup,
        "assistant_msg_id": assistant_row.id,
    }
