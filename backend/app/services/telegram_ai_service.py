import datetime
import html
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import requests
from sqlalchemy.orm import Session, joinedload

from app.cache import invalidate_user_cache
from app.models import (
    DailyMatrixTask,
    FinancialJar,
    GigShiftPlan,
    JarTransaction,
    NotificationSetting,
    Player,
    SchoolClassAttendance,
    SchoolClassSchedule,
    StudyGoal,
    StudySessionLog,
    TelegramChatMessage,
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


def save_user_personal_memory(db: Session, user_id: Optional[int], new_fact: str) -> Optional[str]:
    """Lưu thêm một ghi nhớ cá nhân hóa (thói quen, giờ rảnh, mục tiêu, hoàn cảnh riêng) cho đúng user_id."""
    if not user_id or not new_fact or not new_fact.strip():
        return None
    clean_fact = re.sub(r"\s+", " ", new_fact.strip())[:180]
    setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == user_id).first()
    if not setting:
        return None

    existing_raw = (getattr(setting, "ai_persona_memory", None) or "").strip()
    bullets = [line.lstrip("-• ").strip() for line in existing_raw.splitlines() if line.strip()]
    lower_set = {b.lower() for b in bullets}
    if clean_fact.lower() not in lower_set:
        bullets.append(clean_fact)
    # Giữ tối đa 12 ghi nhớ mới nhất để prompt luôn gọn & sắc bén
    bullets = bullets[-12:]
    setting.ai_persona_memory = "\n".join(f"- {b}" for b in bullets)
    db.commit()
    return clean_fact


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

    if setting is None:
        setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == uid).first()

    # 0. Trí nhớ cá nhân hóa đã học từ các cuộc tâm sự trước
    persona_mem = (getattr(setting, "ai_persona_memory", None) or "").strip() if setting else ""
    if persona_mem:
        sections.append(f"\n[GHI NHỚ THÓI QUEN & HOÀN CẢNH CÁ NHÂN CỦA {friendly_name.upper()}]:\n{persona_mem}")

    # 1. Thời khóa biểu trường học thực tế của riêng tài khoản này
    schedules = (
        db.query(SchoolClassSchedule)
        .filter(SchoolClassSchedule.user_id == uid, SchoolClassSchedule.is_active == True)
        .order_by(SchoolClassSchedule.day_of_week.asc(), SchoolClassSchedule.start_time.asc())
        .all()
    )
    if schedules:
        school_names = sorted({(sc.school_name or "Trường học").strip() for sc in schedules if sc.course_name})
        school_label = ", ".join(school_names) if school_names else "Trường học"
        today_cls = _get_classes_for_date(db, uid, today, schedules)
        tomorrow_cls = _get_classes_for_date(db, uid, tomorrow, schedules)
        sections.append(
            f"\n[LỊCH HỌC TẠI {school_label.upper()} - HÔM NAY ({today.isoformat()})]:\n"
            + ("\n".join(today_cls) if today_cls else "- Hôm nay trống lịch học trên trường.")
        )
        sections.append(
            f"\n[LỊCH HỌC NGÀY MAI ({tomorrow.isoformat()})]:\n"
            + ("\n".join(tomorrow_cls) if tomorrow_cls else "- Ngày mai trống lịch học trên trường.")
        )
        week_lines = [
            f"- {DAY_NAMES_VN.get(sc.day_of_week, f'Thứ {sc.day_of_week}')}: {sc.start_time}-{sc.end_time} | {sc.course_name} | Phòng {sc.room or 'Chưa rõ'}"
            for sc in schedules
        ]
        sections.append(f"\n[THỜI KHÓA BIỂU CẢ TUẦN CỦA {friendly_name.upper()}]:\n" + "\n".join(week_lines))
    else:
        sections.append(
            "\n[THỜI KHÓA BIỂU TRƯỜNG HỌC]:\n"
            "- Tài khoản này CHƯA CÓ lịch học trường nào. (CẤM tự bịa môn học hoặc gọi người dùng là sinh viên Phenikaa trừ khi họ tự nói)."
        )

    # 2. Công việc Ma trận 4 Ô hôm nay, Việc tồn đọng gần đây & Mục tiêu lớn riêng
    today_tasks = (
        db.query(DailyMatrixTask)
        .filter(DailyMatrixTask.user_id == uid, DailyMatrixTask.date == today)
        .order_by(DailyMatrixTask.quadrant.asc(), DailyMatrixTask.id.asc())
        .all()
    )
    active_q1 = get_active_deduped_q1_tasks(db, uid, min_date=today - datetime.timedelta(days=3))
    today_ids = {t.id for t in today_tasks}
    carryover_q1 = [t for t in active_q1 if t.id not in today_ids]

    if today_tasks or carryover_q1:
        t_lines = [
            f"- [Hôm nay - Ô {t.quadrant}] {'✅ Đã xong' if t.is_completed else '⏳ Chưa xong'}: {t.title}"
            for t in today_tasks[:12]
        ]
        for ct in carryover_q1[:6]:
            t_lines.append(f"- [Tồn từ {ct.date.strftime('%d/%m')} - Ô 1] ⏳ Chưa xong: {ct.title}")
        sections.append("\n[CÔNG VIỆC CÁ NHÂN HIỆN TẠI]:\n" + "\n".join(t_lines))
    else:
        sections.append("\n[CÔNG VIỆC CÁ NHÂN HIỆN TẠI]:\n- Hiện không có công việc nào đang chờ trong Ma trận hôm nay.")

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
        j_lines = []
        if plan and plan.plan_name:
            skill_focus = f" | Kỹ năng trọng tâm: {plan.primary_skill_focus}" if plan.primary_skill_focus else ""
            j_lines.append(f"- Kế hoạch tài chính: {plan.plan_name}{skill_focus}")
        for j in jars:
            sub_saved = sum(float(sg.saved_amount or 0) for sg in (j.sub_goals or []))
            eff_bal = (
                max(0.0, float(j.current_balance or 0)) + sub_saved
                if j.jar_type != "LIVING"
                else float(j.current_balance or 0)
            )
            j_lines.append(
                f"- {j.icon or '🏺'} {j.name} ({j.jar_type}): hiện có {int(eff_bal):,}đ / mục tiêu {int(j.target_amount or 0):,}đ"
            )
            for sg in (j.sub_goals or [])[:6]:
                st = "✅ Đã xong" if sg.is_completed else "⏳ Đang góp"
                j_lines.append(
                    f"   • Mục tiêu con [{st}] {sg.title}: {int(sg.saved_amount or 0):,}đ / {int(sg.target_amount or 0):,}đ"
                )
        sections.append("\n[TÀI CHÍNH & CÁC HŨ CỦA TÀI KHOẢN]:\n" + "\n".join(j_lines))
    else:
        sections.append("\n[TÀI CHÍNH & CÁC HŨ CỦA TÀI KHOẢN]:\n- Tài khoản chưa khởi tạo hũ tài chính nào.")

    start_today_dt = datetime.datetime.combine(today, datetime.time.min)
    today_txs = (
        db.query(JarTransaction)
        .filter(JarTransaction.user_id == uid, JarTransaction.transaction_time >= start_today_dt)
        .order_by(JarTransaction.transaction_time.desc())
        .limit(8)
        .all()
    )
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
            "\n[LỊCH CA CHẠY / CA LÀM THÊM]:\n- Hiện KHÔNG có ca chạy/ca làm thêm nào được lên lịch. (Chỉ tư vấn lên ca chạy khi người dùng chủ động nhắc tới kiếm tiền/chạy ca)."
        )

    # 5. Nhịp độ tập trung Pomodoro 7 ngày gần nhất & Streak
    week_ago = today - datetime.timedelta(days=6)
    recent_sessions = (
        db.query(StudySessionLog)
        .filter(StudySessionLog.user_id == uid, StudySessionLog.session_date >= week_ago)
        .all()
    )
    today_hours = round(sum(float(s.duration_hours or 0) for s in recent_sessions if s.session_date == today), 2)
    week_hours = round(sum(float(s.duration_hours or 0) for s in recent_sessions), 2)
    player = db.query(Player).filter(Player.user_id == uid).first()
    streak = player.streak if player else 0
    sections.append(
        f"\n[NHỊP ĐỘ TẬP TRUNG POMODORO]: Hôm nay: {today_hours} giờ | 7 ngày qua: {week_hours} giờ | Streak hiện tại: {streak} ngày."
    )

    return "\n".join(sections)


TELEGRAM_AGENT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "reply": {
            "type": "string",
            "description": "Câu trả lời trò chuyện tiếng Việt tự nhiên như Gemini/ChatGPT, xưng 'tui' và gọi đúng tên người dùng.",
        },
        "personal_memory_to_save": {
            "type": "string",
            "description": "Chuỗi rỗng '' nếu không có gì mới; hoặc 1 câu ghi chú ngắn nếu người dùng vừa tiết lộ thói quen, sở thích, giờ rảnh, trường/nghề nghiệp hay hoàn cảnh riêng đáng nhớ lâu dài.",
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
                            "LOG_EXPENSE",
                            "LOG_INCOME",
                            "SET_JAR_BALANCE",
                            "ADD_GIG_SHIFT",
                        ],
                    },
                    "title": {"type": "string"},
                    "amount": {"type": "number"},
                    "target_jar": {"type": "string"},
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
) -> Optional[Dict[str, Any]]:
    """Gọi Gemini 2.5 Flash với khả năng tâm sự tự nhiên, gỡ rối cá nhân hóa và bắt đa hành động."""
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    model_name = (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()
    if not api_key:
        return None

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"

    system_prompt = (
        f"Bạn là người bạn tri kỷ AI thông minh, tinh tế và gần gũi của {friendly_name} trên Telegram (giống như đang chat trực tiếp với Gemini / ChatGPT phiên bản hiểu rõ cuộc sống của {friendly_name}).\n\n"
        f"=== 1. PHONG CÁCH TRÒ CHUYỆN TỰ NHIÊN (QUAN TRỌNG NHẤT) ===\n"
        f"- Luôn xưng 'tui' và gọi người dùng là '{friendly_name}'. Nói chuyện mềm mại, tự nhiên, có cảm xúc, đôi khi hóm hỉnh như hai người bạn thân nhắn tin với nhau — TUYỆT ĐỐI KHÔNG trả lời kiểu menu máy móc hay giọng robot khô khan.\n"
        f"- Khi {friendly_name} chào ('hello', 'ê', 'alo') hoặc tám chuyện vu vơ: chào lại thật tự nhiên, hỏi thăm nhẹ nhàng đúng thời điểm trong ngày (VD khuya rồi thì hỏi sao chưa ngủ hay đang cày gì đó), KHÔNG tự dưng xổ ra cả đống số liệu nếu {friendly_name} chưa hỏi.\n"
        f"- Khi {friendly_name} THAN VÃN / TÂM SỰ (mệt mỏi, chán học, áp lực bài vở, kẹt tiền, lười, mất phương hướng):\n"
        f"   1) Đồng cảm và vỗ về cảm xúc thật chân thành trước (liên hệ khéo với dữ liệu thật nếu phù hợp, VD nay vừa học nhiều ca hoặc đang ôm nhiều việc).\n"
        f"   2) Đưa ra CÁCH GIẢI QUYẾT THỰC TẾ, VỪA SỨC dựa đúng trên hồ sơ cá nhân của {friendly_name}: gợi ý nghỉ ngơi hợp lý, chia việc nặng thành bước khởi động siêu nhỏ 15-20 phút, hoặc đề xuất dời bớt việc sang ngày mai/khung giờ trống lịch của {friendly_name}.\n"
        f"   3) Nếu giải pháp có kèm lên lịch mới (`ADD_TASK`), chia nhỏ thành 2-3 việc (`ADD_TASK` nhiều mục) hoặc dời việc đang quá tải sang ngày khác (`RESCHEDULE_TASK`), hãy đặt `mode: 'SUGGEST'` để {friendly_name} chỉ cần bấm 1 nút chốt lịch ngay bên dưới!\n\n"
        f"=== 2. CÁ NHÂN HÓA 100% & CẤM BỊA DỮ LIỆU ===\n"
        f"- Mọi lời khuyên về lịch trình, mục tiêu, học tập, tài chính PHẢI bám sát đúng dữ liệu thật của riêng tài khoản {friendly_name} ở phần HỒ SƠ THỰC TẾ bên dưới.\n"
        f"- TUYỆT ĐỐI CẤM TỰ BỊA môn học, tên trường, phòng học, khung giờ, số dư tiền hay công việc không có trong hồ sơ! Nếu tài khoản chưa có lịch trường hoặc không có ca chạy, tuyệt đối không gán ghép chuyện đi học Phenikaa hay đi chạy xe cho họ.\n"
        f"- Nếu {friendly_name} tiết lộ một thông tin/thói quen cá nhân mới đáng nhớ lâu dài (VD: 'tui chỉ học vào được tầm khuya', 'tui đang làm thêm ở quán cafe', 'tui là sinh viên NEU'), hãy ghi tóm tắt 1 câu ngắn vào `personal_memory_to_save`.\n\n"
        f"=== 3. BẮT HÀNH ĐỘNG ĐƠN & ĐA TÁC VỤ TRONG 1 CÂU (`SUGGEST` vs `EXECUTE`) ===\n"
        f"- Nếu 1 câu có NHIỀU khoản chi/thu hoặc NHIỀU việc (VD: 'nay tôi tiêu 100k uống nước 50k cho hộp cóc'), hãy tách đầy đủ thành NHIỀU phần tử trong `actions` (100000 'Uống nước' và 50000 'Hộp cóc').\n"
        f"- Khi {friendly_name} nói số tiền thực tế ĐANG CÓ / HIỆN CÒN trong người, ví hoặc tài khoản (VD: 'hiện tại trong tài khoản tôi có 660k và tiền mặt 110k', 'số dư hiện có là 770k', 'cập nhật lại hũ sinh hoạt đang có 770k'), hãy dùng `type: 'SET_JAR_BALANCE'` với tổng số tiền thực tế (`amount: 770000`, `title: '660k tài khoản + 110k tiền mặt'`, `target_jar: 'LIVING'` hoặc tên hũ tương ứng).\n"
        f"- Nếu {friendly_name} chỉ định rõ hũ (VD: 'nạp 500k vào Hũ Tết', 'chi 200k từ Hũ Kỹ Năng'), điền `target_jar` là tên hũ hoặc mã hũ (`'TET'`, `'LIVING'`, `'SKILL'`, `'EMERGENCY'`). Mặc định để `'LIVING'`.\n"
        f"- Dùng `mode: 'SUGGEST'` khi {friendly_name} đang kể chuyện/than vãn/chia sẻ tự nhiên ('nay tiêu 100k uống nước 50k hộp cóc', 'hiện tại trong người tui đang có 770k'): hỏi khéo xem {friendly_name} có muốn tui ghi sổ / đồng bộ số dư luôn không.\n"
        f"- Dùng `mode: 'EXECUTE'` khi {friendly_name} ra lệnh trực tiếp ('ghi vào đi...', 'cập nhật luôn cho tui...', 'thêm lịch tối nay...', 'dời bài A sang mai đi') HOẶC khi {friendly_name} vừa nhắn 'ừ / ok / chốt đi / ghi vào đi' xác nhận gợi ý ngay trước.\n"
        f"- QUY TẮC SỐNG CÒN: TUYỆT ĐỐI CẤM nói trong `reply` rằng 'Tui đã ghi / đã cập nhật vào hệ thống rồi' mà lại để `actions: []`! Đã nói là đã ghi/cập nhật thì BẮT BUỘC phải phát sinh phần tử tương ứng trong `actions` để Web đồng bộ 100%!\n"
        f"- Với câu chat/hỏi bài/tâm sự không cần ghi dữ liệu, để `actions: []`.\n"
        f"- Quy đổi tiền chuẩn VNĐ nguyên: 45k -> 45000, 100k -> 100000, 770k -> 770000, 1tr5 -> 1500000. Ngày chuẩn `YYYY-MM-DD`.\n\n"
        f"=== HỒ SƠ THỰC TẾ CỦA RIÊNG TÀI KHOẢN {friendly_name.upper()} ===\n{live_context}"
    )

    contents: List[Dict[str, Any]] = []
    for h in history[-14:]:
        role_gemini = "model" if h.get("role") == "assistant" else "user"
        contents.append({"role": role_gemini, "parts": [{"text": h.get("content", "")}]})
    contents.append({"role": "user", "parts": [{"text": user_message}]})

    payload = {
        "contents": contents,
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "generationConfig": {
            "temperature": 0.75,
            "maxOutputTokens": 2500,
            "responseMimeType": "application/json",
            "responseSchema": TELEGRAM_AGENT_SCHEMA,
        },
    }

    try:
        resp = requests.post(url, json=payload, timeout=35)
        if resp.status_code != 200:
            logger.warning(f"Gemini Telegram chat non-200 ({resp.status_code}): {resp.text[:250]}")
            return None
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return None
        parts = candidates[0].get("content", {}).get("parts") or []
        if not parts:
            return None
        # Bỏ qua phần thought nội bộ của Gemini 2.5 Flash nếu có
        non_thought_texts = [p.get("text", "") for p in parts if not p.get("thought") and p.get("text")]
        raw_json = non_thought_texts[-1] if non_thought_texts else (parts[-1].get("text") or "")
        if not raw_json:
            return None
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict) and "reply" in parsed:
            if not isinstance(parsed.get("actions"), list):
                parsed["actions"] = []
            return parsed
    except Exception as exc:
        logger.warning(f"Gemini Telegram agent error: {exc}")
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
    expense_clues = ("ăn", "uống", "phở", "bún", "cơm", "cafe", "cà phê", "trà", "nước", "cóc", "xăng", "mua", "tiêu", "chi", "hết", "tốn", "đóng")
    income_clues = ("chạy được", "kiếm được", "lương", "thưởng", "nhận được", "thu nhập")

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


def execute_single_ai_action(
    db: Session,
    user: Optional[User],
    action: Dict[str, Any],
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
        time_hint = ""
        if action.get("start_time"):
            time_hint = f"Khung giờ dự kiến: {action.get('start_time')}" + (
                f" - {action.get('end_time')}" if action.get("end_time") else ""
            )
        new_task = DailyMatrixTask(
            user_id=uid,
            title=title[:250],
            description=time_hint or None,
            date=t_date,
            quadrant=quad,
            is_completed=False,
            order_index=0,
        )
        db.add(new_task)
        db.commit()
        db.refresh(new_task)
        invalidate_user_cache(user)
        return {
            "status": "EXECUTED",
            "type": "ADD_TASK",
            "record_id": new_task.id,
            "summary": f"Đã lên lịch việc Ô {quad} ({t_date.strftime('%d/%m')}): {new_task.title}",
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

    if act_type == "LOG_EXPENSE":
        amt = round(abs(float(action.get("amount") or 0)), 0)
        if amt <= 0 or amt > 500_000_000:
            return None
        target_jar = _resolve_target_jar(db, uid, action.get("target_jar"))
        target_jar.current_balance = round(float(target_jar.current_balance or 0) - amt, 0)
        target_jar.updated_at = now
        desc = (raw_title or "Chi tiêu ghi qua Trợ lý AI Telegram")[:250]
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
        return {
            "status": "EXECUTED",
            "type": "LOG_EXPENSE",
            "record_id": tx.id,
            "jar_id": target_jar.id,
            "amount": amt,
            "summary": f"Đã ghi chi -{int(amt):,}đ ({desc}) từ {target_jar.name} (còn {int(target_jar.current_balance):,}đ)",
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
            if tx:
                jar = db.query(FinancialJar).filter(FinancialJar.id == tx.jar_id).first()
                if jar:
                    jar.current_balance = round(float(jar.current_balance or 0) - float(tx.amount or 0), 0)
                undone_summaries.append(f"Đã hoàn tác giao dịch {int(tx.amount):,}đ ({tx.description})")
                db.delete(tx)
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
    return "✅ Thực hiện giúp tui"


def handle_natural_telegram_conversation(
    db: Session,
    user: Optional[User],
    chat_id: str,
    user_text: str,
    update_id: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """
    Xử lý trọn vẹn 1 lượt trò chuyện AI cá nhân hóa trên Telegram:
    - Chống xử lý lặp update_id
    - Nạp lịch sử hội thoại + hồ sơ cá nhân hóa thật 100% của đúng user
    - Gọi Gemini 2.5 Flash (hoặc fallback tự nhiên)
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
        .filter(TelegramChatMessage.chat_id == chat_id)
        .order_by(TelegramChatMessage.id.desc())
        .limit(14)
        .all()
    )
    recent_rows.reverse()
    history = [{"role": r.role, "content": r.content} for r in recent_rows]

    user_msg_row = TelegramChatMessage(
        user_id=uid,
        chat_id=chat_id,
        telegram_update_id=update_id,
        role="user",
        content=user_text,
    )
    db.add(user_msg_row)
    db.commit()

    setting = db.query(NotificationSetting).filter(NotificationSetting.user_id == uid).first() if uid else None
    live_context = build_user_live_context(db, user, setting=setting)
    ai_result = call_gemini_telegram_agent(friendly_name, user_text, history, live_context)
    if not ai_result:
        ai_result = build_fallback_agent_response(friendly_name, user_text, live_context)

    mem_to_save = (ai_result.get("personal_memory_to_save") or "").strip()
    if mem_to_save and uid:
        save_user_personal_memory(db, uid, mem_to_save)

    reply_raw = (ai_result.get("reply") or "").strip()
    if not reply_raw:
        reply_raw = f"Tui nghe rõ rồi nha {friendly_name}! Cứ kể tiếp hoặc bảo tui hỗ trợ nhé."

    raw_actions = ai_result.get("actions") or []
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
            exec_res = execute_single_ai_action(db, user, act)
            if exec_res:
                executed_records.append(exec_res)
        else:
            suggested_actions.append(act)

    meta_payload: Optional[Dict[str, Any]] = None
    if executed_records:
        meta_payload = {"mode": "EXECUTED", "items": executed_records}
    elif suggested_actions:
        meta_payload = {"mode": "SUGGESTED", "proposals": suggested_actions[:5]}

    full_reply_md = reply_raw
    if executed_records:
        summary_lines = "\n".join(f"⚡ `{it['summary']}`" for it in executed_records)
        full_reply_md = f"{reply_raw}\n\n{summary_lines}"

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
    if executed_records:
        reply_markup = {
            "inline_keyboard": [
                [{"text": "↩️ Hoàn tác thao tác vừa rồi", "callback_data": f"ai_undo_{assistant_row.id}"}]
            ]
        }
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

    html_formatted = format_ai_text_for_telegram_html(full_reply_md)
    chunks = split_telegram_chunks(html_formatted)
    return {
        "html_chunks": chunks,
        "plain_fallback": full_reply_md,
        "reply_markup": reply_markup,
        "assistant_msg_id": assistant_row.id,
    }
