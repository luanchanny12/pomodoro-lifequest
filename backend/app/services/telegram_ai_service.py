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
    Player,
    SchoolClassAttendance,
    SchoolClassSchedule,
    StudyGoal,
    StudySessionLog,
    TelegramChatMessage,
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
    VD: 'luân đẹp trai' / 'luanchanny1211' -> 'Luân'; 'Nguyễn Minh Anh' -> 'Minh Anh'.
    """
    if not user:
        return "bạn"

    uname = (user.username or "").strip().lower()
    dname = (user.display_name or "").strip()

    if "luanchanny" in uname or "luân" in dname.lower():
        return "Luân"

    if dname:
        # Bỏ phần trong ngoặc đơn và ký tự đặc biệt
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

    # Chuyển **bold** -> <b>bold</b>
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    # Chuyển đầu dòng markdown "* " sang "• " cho dễ đọc trên điện thoại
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


def build_user_live_context(db: Session, user: Optional[User]) -> str:
    """Tổng hợp dữ liệu sống (lịch học, ma trận 4 ô, deadline, hũ tiền, ca chạy) cho AI."""
    now = vn_now()
    today = now.date()
    tomorrow = today + datetime.timedelta(days=1)
    uid = user.id if user else None
    friendly_name = resolve_friendly_first_name(user)

    dow_today = DAY_NAMES_VN.get(today.weekday() + 2, "Hôm nay")
    dow_tomorrow = DAY_NAMES_VN.get(tomorrow.weekday() + 2, "Ngày mai")

    sections: List[str] = [
        f"- Tên người dùng: {friendly_name}",
        f"- Thời điểm hiện tại (GMT+7): {now.strftime('%H:%M')} {dow_today}, ngày {today.strftime('%Y-%m-%d')} ({today.strftime('%d/%m/%Y')})",
        f"- Ngày mai là: {dow_tomorrow}, ngày {tomorrow.strftime('%Y-%m-%d')}",
    ]

    if not uid:
        return "\n".join(sections)

    # 1. Lịch học trường Phenikaa hôm nay & ngày mai
    schedules = (
        db.query(SchoolClassSchedule)
        .filter(SchoolClassSchedule.user_id == uid, SchoolClassSchedule.is_active == True)
        .order_by(SchoolClassSchedule.start_time.asc())
        .all()
    )
    today_cls = _get_classes_for_date(db, uid, today, schedules)
    tomorrow_cls = _get_classes_for_date(db, uid, tomorrow, schedules)
    sections.append(
        "\n[LỊCH HỌC ĐẠI HỌC PHENIKAA HÔM NAY]:\n"
        + ("\n".join(today_cls) if today_cls else "- Hôm nay không có lịch học trên trường.")
    )
    sections.append(
        "\n[LỊCH HỌC NGÀY MAI]:\n"
        + ("\n".join(tomorrow_cls) if tomorrow_cls else "- Ngày mai không có lịch học trên trường.")
    )
    if schedules:
        week_lines = [
            f"- {DAY_NAMES_VN.get(sc.day_of_week, f'Thứ {sc.day_of_week}')}: {sc.start_time}-{sc.end_time} | {sc.course_name} | Phòng {sc.room or 'Chưa rõ'}"
            for sc in sorted(schedules, key=lambda x: (x.day_of_week, x.start_time))
        ]
        sections.append("\n[THỜI KHÓA BIỂU PHENIKAA CẢ TUẦN]:\n" + "\n".join(week_lines))

    # 2. Công việc Ma trận 4 Ô hôm nay & Deadline sắp tới
    today_tasks = (
        db.query(DailyMatrixTask)
        .filter(DailyMatrixTask.user_id == uid, DailyMatrixTask.date == today)
        .order_by(DailyMatrixTask.quadrant.asc(), DailyMatrixTask.id.asc())
        .all()
    )
    if today_tasks:
        t_lines = [
            f"- [Ô {t.quadrant}] {'✅ Đã xong' if t.is_completed else '⏳ Chưa xong'}: {t.title}"
            for t in today_tasks[:12]
        ]
        sections.append("\n[CÔNG VIỆC HÔM NAY]:\n" + "\n".join(t_lines))
    else:
        sections.append("\n[CÔNG VIỆC HÔM NAY]:\n- Chưa có công việc nào trong Ma trận hôm nay.")

    active_q1 = get_active_deduped_q1_tasks(db, uid, min_date=today - datetime.timedelta(days=3))
    goals = (
        db.query(StudyGoal)
        .filter(StudyGoal.user_id == uid, StudyGoal.is_completed == False)
        .order_by(StudyGoal.id.asc())
        .all()
    )
    if goals or active_q1:
        g_lines = []
        for g in goals[:8]:
            d_part = f" (Hạn: {g.target_date.isoformat()})" if g.target_date else ""
            g_lines.append(f"- Mục tiêu: {g.title} — {round(g.current_hours or 0, 1)}h/{round(g.target_hours or 0, 1)}h{d_part}")
        sections.append("\n[MỤC TIÊU LỚN ĐANG THEO ĐUỔI]:\n" + ("\n".join(g_lines) if g_lines else "- Không có"))

    # 3. Hũ tài chính, Thu/Chi hôm nay & Lịch ca chạy mục tiêu 7 ngày tới
    jars = (
        db.query(FinancialJar)
        .options(joinedload(FinancialJar.sub_goals))
        .filter(FinancialJar.user_id == uid)
        .order_by(FinancialJar.id.asc())
        .all()
    )
    if jars:
        j_lines = []
        for j in jars:
            sub_saved = sum(float(sg.saved_amount or 0) for sg in (j.sub_goals or []))
            eff_bal = max(0.0, float(j.current_balance or 0)) + sub_saved if j.jar_type != "LIVING" else float(j.current_balance or 0)
            j_lines.append(
                f"- {j.icon or '🏺'} {j.name} ({j.jar_type}): hiện có {int(eff_bal):,}đ / mục tiêu {int(j.target_amount or 0):,}đ"
            )
            for sg in (j.sub_goals or [])[:4]:
                st = "✅" if sg.is_completed else "⏳"
                j_lines.append(f"   • Mục tiêu con {st} {sg.title}: {int(sg.saved_amount or 0):,}đ / {int(sg.target_amount or 0):,}đ")
        sections.append("\n[TÀI CHÍNH & CÁC HŨ HIỆN TẠI]:\n" + "\n".join(j_lines))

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
        sections.append("\n[THU CHI TRONG HÔM NAY]:\n" + "\n".join(tx_lines))

    shifts = (
        db.query(GigShiftPlan)
        .filter(
            GigShiftPlan.user_id == uid,
            GigShiftPlan.shift_date >= today,
            GigShiftPlan.shift_date <= today + datetime.timedelta(days=7),
            GigShiftPlan.status != "skipped",
        )
        .order_by(GigShiftPlan.shift_date.asc(), GigShiftPlan.start_time.asc())
        .all()
    )
    if shifts:
        s_lines = [
            f"- {sp.shift_date.isoformat()} ({sp.start_time}-{sp.end_time}): {sp.icon or '🛵'} {sp.title} | Chỉ tiêu: {int(sp.target_amount or 0):,}đ | Trạng thái: {sp.status}"
            for sp in shifts
        ]
        sections.append("\n[LỊCH CA CHẠY MỤC TIÊU 7 NGÀY TỚI]:\n" + "\n".join(s_lines))

    # 4. Giờ học hôm nay & Streak
    today_sessions = (
        db.query(StudySessionLog)
        .filter(StudySessionLog.user_id == uid, StudySessionLog.session_date == today)
        .all()
    )
    today_hours = round(sum(float(s.duration_hours or 0) for s in today_sessions), 2)
    player = db.query(Player).filter(Player.user_id == uid).first()
    streak = player.streak if player else 0
    sections.append(f"\n[TIẾN ĐỘ HỌC HÔM NAY]: Đã tập trung {today_hours} giờ | Chuỗi Streak: {streak} ngày.")

    return "\n".join(sections)


TELEGRAM_AGENT_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "reply": {
            "type": "string",
            "description": "Câu trả lời tiếng Việt tự nhiên, thân thiện, xưng 'tui' và gọi đúng tên người dùng.",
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
                            "COMPLETE_TASK",
                            "LOG_EXPENSE",
                            "LOG_INCOME",
                            "ADD_GIG_SHIFT",
                        ],
                    },
                    "title": {"type": "string"},
                    "amount": {"type": "number"},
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
    """Gọi Gemini 2.5 Flash trả về phản hồi tâm sự tự nhiên + danh sách action (EXECUTE / SUGGEST)."""
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    model_name = (os.getenv("GEMINI_MODEL") or "gemini-2.5-flash").strip()
    if not api_key:
        return None

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"

    system_prompt = (
        f"Bạn là người bạn đồng hành AI thân thiết của {friendly_name} trên Telegram (thuộc hệ thống LifeQuest).\n\n"
        f"=== QUY TẮC XƯNG HÔ & TÍNH CÁCH (BẮT BUỘC) ===\n"
        f"1. Luôn xưng là 'tui' và gọi người dùng là '{friendly_name}' (VD: 'Nghe vất vả thế {friendly_name}', 'Để tui xem lịch cho {friendly_name} nha'). Tuyệt đối KHÔNG xưng 'tôi - bạn' cứng nhắc.\n"
        f"2. Trò chuyện tự nhiên, ấm áp, gần gũi như bạn thân: biết lắng nghe tâm sự, động viên tinh thần, tư vấn lịch học - lịch chạy xe hợp lý, và giải đáp kiến thức/bài tập/code cực dễ hiểu khi {friendly_name} hỏi.\n"
        f"3. Ngắn gọn, súc tích (2-6 câu) dễ đọc trên điện thoại khi tâm sự hoặc báo cáo nhanh; khi {friendly_name} nhờ giảng bài, viết code hoặc lập kế hoạch thì trình bày rõ ràng, đầy đủ.\n"
        f"4. TUYỆT ĐỐI CẤM TỰ BỊA đặt ra môn học, phòng học, khung giờ học (như 19:30-22:30), ca chạy hay số dư tiền không có trong mục DỮ LIỆU THỜI GIAN THỰC bên dưới! Hôm nào dữ liệu ghi không có lịch học hoặc chưa có ca chạy thì phải trả lời đúng sự thật là hôm đó trống lịch.\n\n"
        f"=== QUY TẮC PHÁT HIỆN HÀNH ĐỘNG (EXECUTE vs SUGGEST) ===\n"
        f"- Hầu hết các tin nhắn hỏi đáp, hỏi lịch học, hỏi số dư hũ, hỏi bài tập, tâm sự thông thường: để `actions` là mảng rỗng `[]`.\n"
        f"- Chế độ `SUGGEST` (Tâm sự & Hỏi xác nhận khéo léo): Khi {friendly_name} đang kể chuyện/tâm sự mà nhắc thoáng qua việc vừa tiêu tiền, kiếm được tiền, hoặc định làm gì đó (VD: 'nay đi học mệt quá ghé ăn bát phở 45k', 'chiều nay chắc phải ngồi cày nốt bài python'). "
        f"Hãy tâm sự đồng cảm trước, rồi hỏi khéo ở cuối câu (VD: 'À {friendly_name} vừa chi 45k ăn phở à, có muốn tui ghi khoản này vào Hũ Sinh Hoạt luôn không?') và thêm 1 phần tử vào `actions` với `mode: 'SUGGEST'`.\n"
        f"- Chế độ `EXECUTE` (Thực hiện ngay): Khi {friendly_name} yêu cầu trực tiếp (VD: 'ghi cho tui 45k ăn phở', 'thêm việc tối nay ôn chương 2 vào ô 1', 'chủ nhật này lên ca chạy 10h-14h kiếm 400k đóng bóng đá', 'xong việc ngữ pháp a1 rồi nhé') "
        f"HOẶC khi tin nhắn trước tui vừa hỏi xác nhận (`SUGGEST`) mà tin nhắn này {friendly_name} đáp đồng ý ('ừ', 'ok ghi đi', 'chuẩn rồi', 'chốt luôn'). Khi đó đặt `mode: 'EXECUTE'` và báo trong `reply` là tui đã ghi/thêm xong rồi (nhắc nhẹ có nút Hoàn tác bên dưới nếu cần sửa).\n"
        f"- Định dạng số tiền `amount` là số nguyên VNĐ (VD: 45k -> 45000, 1tr2 -> 1200000, 3tr5 -> 3500000). Định dạng `date` là YYYY-MM-DD dựa theo ngày hiện tại bên dưới.\n\n"
        f"=== DỮ LIỆU THỜI GIAN THỰC CỦA {friendly_name.upper()} ===\n{live_context}"
    )

    contents: List[Dict[str, Any]] = []
    for h in history[-12:]:
        role_gemini = "model" if h.get("role") == "assistant" else "user"
        contents.append({"role": role_gemini, "parts": [{"text": h.get("content", "")}]})
    contents.append({"role": "user", "parts": [{"text": user_message}]})

    payload = {
        "contents": contents,
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "generationConfig": {
            "temperature": 0.7,
            "maxOutputTokens": 2048,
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
        raw_json = parts[0].get("text", "")
        parsed = json.loads(raw_json)
        if isinstance(parsed, dict) and "reply" in parsed:
            if not isinstance(parsed.get("actions"), list):
                parsed["actions"] = []
            return parsed
    except Exception as exc:
        logger.warning(f"Gemini Telegram agent error: {exc}")
    return None


def _parse_money_from_text(text: str) -> Optional[Tuple[float, str]]:
    """Nhận diện số tiền tiếng Việt như 45k, 1tr5, 250.000đ trong câu tâm sự khi fallback."""
    low = text.lower()
    m_tr = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:tr|triệu|trieu)\s*(\d{0,3})", low)
    if m_tr:
        base = float(m_tr.group(1).replace(",", ".")) * 1_000_000
        sub = m_tr.group(2)
        if sub:
            base += int(sub) * (10 ** max(0, 6 - len(sub)))
        return round(base, 0), m_tr.group(0)

    m_k = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:k|nghìn|nghin)\b", low)
    if m_k:
        val = float(m_k.group(1).replace(",", ".")) * 1_000
        return round(val, 0), m_k.group(0)

    return None


def build_fallback_agent_response(
    friendly_name: str,
    user_message: str,
    live_context: str,
) -> Dict[str, Any]:
    """Fallback thông minh xưng 'tui - <Tên>' khi mất kết nối Gemini API hoặc hết quota tạm thời."""
    low = user_message.lower().strip()
    money_hit = _parse_money_from_text(user_message)

    expense_clues = ("ăn", "uống", "phở", "bún", "cơm", "cafe", "cà phê", "trà sữa", "xăng", "mua", "tiêu", "chi", "hết", "tốn", "đóng tiền")
    income_clues = ("chạy được", "kiếm được", "lương", "thưởng", "nhận được", "thu nhập")

    if money_hit and any(w in low for w in expense_clues):
        amt, raw_tok = money_hit
        direct_cmd = low.startswith(("ghi ", "trừ ", "nhập "))
        mode = "EXECUTE" if direct_cmd else "SUGGEST"
        clean_title = user_message.strip()[:80]
        if mode == "SUGGEST":
            reply = (
                f"Nghe hợp lý đó {friendly_name}! À nãy {friendly_name} nhắc khoản chi **{int(amt):,}đ** ({clean_title}) đúng không, "
                f"có muốn tui ghi trừ vào **Hũ Sinh Hoạt** giúp {friendly_name} luôn không nè?"
            )
        else:
            reply = f"Okela {friendly_name}, tui ghi khoản chi **{int(amt):,}đ** vào Hũ Sinh Hoạt ngay cho {friendly_name} đây!"
        return {
            "reply": reply,
            "actions": [
                {
                    "mode": mode,
                    "type": "LOG_EXPENSE",
                    "title": clean_title,
                    "amount": amt,
                }
            ],
        }

    if money_hit and any(w in low for w in income_clues):
        amt, _ = money_hit
        return {
            "reply": (
                f"Quá đỉnh luôn {friendly_name} ơi! {friendly_name} vừa kiếm được **+{int(amt):,}đ** à, "
                f"có muốn tui ghi khoản thu nhập này vào sổ hôm nay luôn không?"
            ),
            "actions": [
                {
                    "mode": "SUGGEST",
                    "type": "LOG_INCOME",
                    "title": user_message.strip()[:80],
                    "amount": amt,
                }
            ],
        }

    if any(k in low for k in ("lịch học", "môn gì", "học gì", "phòng nào", "tkb", "phenikaa")):
        return {
            "reply": (
                f"Đây nha {friendly_name}, để tui điểm nhanh lịch và tình hình hiện tại cho {friendly_name} dễ nắm:\n\n"
                f"{live_context[:1200]}"
            ),
            "actions": [],
        }

    return {
        "reply": (
            f"Tui vẫn đang nghe {friendly_name} đây! Hiện kết nối AI Gemini đang bận nhẹ vài giây nên tui trả lời chế độ nhanh nha. "
            f"{friendly_name} có thể hỏi tui về lịch học Phenikaa, số dư hũ, hoặc nhắn khoản thu/chi để tui ghi sổ liền tay nhé!"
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
    now = vn_now()
    raw_title = (action.get("title") or "").strip()

    if act_type == "ADD_TASK":
        title = raw_title or "Công việc mới từ Telegram"
        t_date = _parse_safe_iso_date(action.get("date"), today)
        quad = int(action.get("quadrant") or 1)
        if quad < 1 or quad > 4:
            quad = 1
        new_task = DailyMatrixTask(
            user_id=uid,
            title=title[:250],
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
            "summary": f"Đã thêm việc Ô {quad} ({t_date.strftime('%d/%m')}): {new_task.title}",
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
        living = _ensure_living_jar(db, uid)
        living.current_balance = round(float(living.current_balance or 0) - amt, 0)
        living.updated_at = now
        desc = (raw_title or "Chi tiêu ghi qua Trợ lý AI Telegram")[:250]
        tx = JarTransaction(
            jar_id=living.id,
            user_id=uid,
            amount=-amt,
            transaction_type="EXPENSE",
            category="an_uong" if any(w in desc.lower() for w in ("ăn", "phở", "bún", "cơm", "cafe", "trà")) else "khac",
            description=desc,
            transaction_time=now,
        )
        db.add(tx)
        db.commit()
        db.refresh(tx)
        return {
            "status": "EXECUTED",
            "type": "LOG_EXPENSE",
            "record_id": tx.id,
            "jar_id": living.id,
            "amount": amt,
            "summary": f"Đã ghi chi -{int(amt):,}đ ({desc}) vào {living.name}",
        }

    if act_type == "LOG_INCOME":
        amt = round(abs(float(action.get("amount") or 0)), 0)
        if amt <= 0 or amt > 500_000_000:
            return None
        living = _ensure_living_jar(db, uid)
        living.current_balance = round(float(living.current_balance or 0) + amt, 0)
        living.updated_at = now
        desc = (raw_title or "Thu nhập ghi qua Trợ lý AI Telegram")[:250]
        tx = JarTransaction(
            jar_id=living.id,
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
        return {
            "status": "EXECUTED",
            "type": "LOG_INCOME",
            "record_id": tx.id,
            "jar_id": living.id,
            "amount": amt,
            "summary": f"Đã ghi thu +{int(amt):,}đ ({desc}) vào {living.name}",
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
    """Hoàn tác các thao tác AI vừa thực thi khi người dùng bấm nút '↩️ Hoàn tác'."""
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
                    # Đảo ngược biến động số dư (tx.amount âm cho chi tiêu, dương cho thu nhập)
                    jar.current_balance = round(float(jar.current_balance or 0) - float(tx.amount or 0), 0)
                undone_summaries.append(f"Đã hoàn tác giao dịch {int(tx.amount):,}đ ({tx.description})")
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


def build_suggestion_button_label(action: Dict[str, Any]) -> str:
    act_type = (action.get("type") or "").upper()
    amt = round(abs(float(action.get("amount") or 0)), 0)
    title = (action.get("title") or "").strip()[:22]
    if act_type == "LOG_EXPENSE" and amt > 0:
        return f"✅ Ghi chi {int(amt):,}đ"
    if act_type == "LOG_INCOME" and amt > 0:
        return f"✅ Ghi thu +{int(amt):,}đ"
    if act_type == "ADD_TASK":
        return f"✅ Thêm việc: {title or 'Mới'}"
    if act_type == "COMPLETE_TASK":
        return f"✅ Đánh dấu xong"
    if act_type == "ADD_GIG_SHIFT":
        return f"✅ Lên lịch ca chạy"
    return "✅ Thực hiện giúp tui"


def handle_natural_telegram_conversation(
    db: Session,
    user: Optional[User],
    chat_id: str,
    user_text: str,
    update_id: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """
    Xử lý toàn bộ 1 lượt nhắn tin tự nhiên trên Telegram:
    - Chống xử lý lặp update_id
    - Nạp lịch sử hội thoại & dữ liệu cá nhân trực tiếp
    - Gọi Gemini (hoặc fallback thông minh)
    - Thực thi EXECUTE hoặc gắn nút xác nhận SUGGEST
    - Trả về { "html_chunks": [...], "reply_markup": {...}, "assistant_msg_id": int }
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

    # Đọc 12 tin nhắn gần nhất của cuộc trò chuyện này trước khi thêm tin mới
    recent_rows = (
        db.query(TelegramChatMessage)
        .filter(TelegramChatMessage.chat_id == chat_id)
        .order_by(TelegramChatMessage.id.desc())
        .limit(12)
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

    live_context = build_user_live_context(db, user)
    ai_result = call_gemini_telegram_agent(friendly_name, user_text, history, live_context)
    if not ai_result:
        ai_result = build_fallback_agent_response(friendly_name, user_text, live_context)

    reply_raw = (ai_result.get("reply") or "").strip()
    if not reply_raw:
        reply_raw = f"Tui nghe rõ rồi nha {friendly_name}! Cần tui hỗ trợ thêm gì cứ nhắn nhé."

    raw_actions = ai_result.get("actions") or []
    executed_records: List[Dict[str, Any]] = []
    suggested_actions: List[Dict[str, Any]] = []

    for act in raw_actions[:3]:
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
        meta_payload = {"mode": "SUGGESTED", "proposals": suggested_actions[:1]}

    # Kèm dòng xác nhận nhỏ dưới câu trả lời nếu có thao tác thực thi trực tiếp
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
        first_sug = suggested_actions[0]
        btn_label = build_suggestion_button_label(first_sug)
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
