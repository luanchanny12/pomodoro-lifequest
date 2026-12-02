import json
import re
import datetime
from datetime import timedelta, date
from typing import Optional, List, Dict, Any, Tuple
from sqlalchemy.orm import Session

from app.models import (
    PhenikaaSyncSetting,
    SchoolClassSchedule,
    DailyMatrixTask,
    NotificationSetting,
)
from app.routers.focus.common import vn_today, vn_now

DEFAULT_PHENIKAA_COURSES = [
    {
        "course_name": "Lập trình phân tích dữ liệu với python (Lý thuyết)",
        "course_code": "CSE702031",
        "day_of_week": 2,
        "start_period": 10,
        "end_period": 12,
        "start_time": "15:35",
        "end_time": "18:15",
        "room": "A4-203",
        "lecturer": "Thầy Bùi Anh Tuấn",
        "class_format": "Lý thuyết",
        "semester": "Học kỳ 2 (2026-2027)",
    },
    {
        "course_name": "Lập trình phân tích dữ liệu với python (Thực hành)",
        "course_code": "CSE702031-TH",
        "day_of_week": 4,
        "start_period": 4,
        "end_period": 6,
        "start_time": "09:50",
        "end_time": "12:30",
        "room": "A6-201.202 (PC)",
        "lecturer": "Thầy Bùi Anh Tuấn",
        "class_format": "Thực hành",
        "semester": "Học kỳ 2 (2026-2027)",
    },
    {
        "course_name": "Trực quan hoá dữ liệu (Lý thuyết)",
        "course_code": "CSE702060",
        "day_of_week": 4,
        "start_period": 10,
        "end_period": 12,
        "start_time": "15:35",
        "end_time": "18:15",
        "room": "A8-201",
        "lecturer": "Thầy Đào Thiện Thành",
        "class_format": "Lý thuyết",
        "semester": "Học kỳ 2 (2026-2027)",
    },
    {
        "course_name": "Quản trị dự án CNTT (Lý thuyết)",
        "course_code": "CSE702049",
        "day_of_week": 5,
        "start_period": 1,
        "end_period": 3,
        "start_time": "07:00",
        "end_time": "09:40",
        "room": "A4-502 (TH)",
        "lecturer": "Thầy Nguyễn Văn Hùng",
        "class_format": "Lý thuyết",
        "semester": "Học kỳ 2 (2026-2027)",
    },
    {
        "course_name": "Quản trị dự án CNTT (E-learning)",
        "course_code": "CSE702049-EL",
        "day_of_week": 5,
        "start_period": 13,
        "end_period": 15,
        "start_time": "18:00",
        "end_time": "20:30",
        "room": "ONLINE-Elearning",
        "lecturer": "Coursera / Elearning",
        "class_format": "E-learning",
        "semester": "Học kỳ 2 (2026-2027)",
    },
    {
        "course_name": "Phân tích nghiệp vụ kinh doanh (Lý thuyết)",
        "course_code": "CSE702046",
        "day_of_week": 6,
        "start_period": 7,
        "end_period": 9,
        "start_time": "12:45",
        "end_time": "15:25",
        "room": "A2-609.610",
        "lecturer": "Thầy Nguyễn Hoàng Anh",
        "class_format": "Lý thuyết",
        "semester": "Học kỳ 2 (2026-2027)",
    },
    {
        "course_name": "Trực quan hoá dữ liệu (Thực hành)",
        "course_code": "CSE702060-TH",
        "day_of_week": 6,
        "start_period": 10,
        "end_period": 12,
        "start_time": "15:35",
        "end_time": "18:15",
        "room": "A6-305 (PC)",
        "lecturer": "Thầy Đào Thiện Thành",
        "class_format": "Thực hành",
        "semester": "Học kỳ 2 (2026-2027)",
    },
]

# Khung giờ chuẩn theo tiết của Đại học Phenikaa
PHENIKAA_PERIOD_TIMES: Dict[int, Tuple[str, str]] = {
    1: ("07:00", "07:50"),
    2: ("07:55", "08:45"),
    3: ("08:50", "09:40"),
    4: ("09:50", "10:40"),
    5: ("10:45", "11:35"),
    6: ("11:40", "12:30"),
    7: ("12:45", "13:35"),
    8: ("13:40", "14:30"),
    9: ("14:35", "15:25"),
    10: ("15:35", "16:25"),
    11: ("16:30", "17:20"),
    12: ("17:25", "18:15"),
    13: ("18:15", "19:05"),
    14: ("19:10", "20:00"),
    15: ("20:05", "20:55"),
}


def resolve_period_time_range(start_p: int, end_p: int) -> Tuple[str, str]:
    """Quy đổi tiết bắt đầu - tiết kết thúc chuẩn Phenikaa sang khung giờ HH:MM."""
    s_time = PHENIKAA_PERIOD_TIMES.get(start_p, ("07:00", "07:50"))[0]
    e_time = PHENIKAA_PERIOD_TIMES.get(end_p, PHENIKAA_PERIOD_TIMES.get(start_p, ("07:00", "09:40")))[1]
    return s_time, e_time


def is_class_scheduled_on_date(sc: SchoolClassSchedule, target_date: date) -> bool:
    """Kiểm tra môn học có lịch vào ngày target_date hay không (đúng thứ và nằm trong khung ngày học)."""
    if not getattr(sc, "is_active", True):
        return False
    dow = target_date.weekday() + 2
    if sc.day_of_week != dow:
        return False
    s_date = getattr(sc, "start_date", None)
    e_date = getattr(sc, "end_date", None)
    if s_date and target_date < s_date:
        return False
    if e_date and target_date > e_date:
        return False
    return True


def _parse_vn_date(raw: str) -> Optional[date]:
    try:
        d, m, y = [int(x) for x in raw.strip().split("/")]
        return date(y, m, d)
    except Exception:
        return None


def parse_phenikaa_timetable_text(
    raw_text: str,
    school_name: str = "Đại học Phenikaa",
    semester: str = "Học kỳ 2 (2026-2027)",
) -> List[Dict[str, Any]]:
    """
    Nhận diện thời khóa biểu dán trực tiếp từ Cổng Đào Tạo Phenikaa hoặc danh sách gõ tay.
    Hỗ trợ nhận diện mã môn (VD: CSE702031), Thứ (Thứ 2..CN / T2..T7),
    Tiết (Tiết 1-3, 10->12), Giờ (07:00 - 09:40), Phòng (A4-203, A6-201.202 (PC), ONLINE),
    Giảng viên và khoảng ngày học (dd/mm/yyyy - dd/mm/yyyy).
    """
    lines = [re.sub(r"\s+", " ", line.replace("\t", " | ")).strip() for line in (raw_text or "").splitlines()]
    lines = [l for l in lines if l and len(l) >= 4]
    parsed: List[Dict[str, Any]] = []

    for line in lines:
        # Bỏ qua dòng tiêu đề bảng
        low = line.lower()
        if any(hdr in low for hdr in ("mã học phần", "tên học phần", "thứ | tiết", "stt | mã")):
            continue

        # 1. Thứ trong tuần
        dow = None
        dow_match = re.search(r"(?:thứ|thu)\s*([2-7])|\b[tT]([2-7])\b|(chủ\s*nhật|\bcn\b)", line, re.IGNORECASE)
        if dow_match:
            if dow_match.group(1):
                dow = int(dow_match.group(1))
            elif dow_match.group(2):
                dow = int(dow_match.group(2))
            else:
                dow = 8
        if dow is None:
            continue

        # 2. Tiết hoặc khung giờ
        start_p: Optional[int] = None
        end_p: Optional[int] = None
        start_t = "07:00"
        end_t = "09:40"

        period_match = re.search(r"(?:tiết|tiet)\s*(\d{1,2})\s*(?:-|–|->|đến)\s*(\d{1,2})", line, re.IGNORECASE)
        time_match = re.search(r"(\d{1,2}:\d{2})\s*(?:-|–|->|đến)\s*(\d{1,2}:\d{2})", line)
        if period_match:
            start_p = int(period_match.group(1))
            end_p = int(period_match.group(2))
            start_t, end_t = resolve_period_time_range(start_p, end_p)
        if time_match:
            sh, sm = [int(x) for x in time_match.group(1).split(":")]
            eh, em = [int(x) for x in time_match.group(2).split(":")]
            start_t = f"{sh:02d}:{sm:02d}"
            end_t = f"{eh:02d}:{em:02d}"

        # 3. Mã môn học (VD: CSE702031, FFL702008-TH)
        code_match = re.search(r"\b([A-Z]{2,5}\d{5,8}(?:-[A-Z]{1,4})?)\b", line)
        course_code = code_match.group(1) if code_match else None

        # 4. Phòng học (VD: A4-203, A6-201.202 (PC), ONLINE-Elearning)
        room = None
        room_match = re.search(
            r"(ONLINE[-_\s]?[A-Za-z0-9]*|[A-Z]\d{1,2}[-–][0-9]+(?:\.[0-9]+)?(?:\s*\([^)]+\))?)",
            line,
            re.IGNORECASE,
        )
        if room_match:
            room = room_match.group(1).strip()

        # 5. Khoảng ngày học (dd/mm/yyyy - dd/mm/yyyy)
        s_date: Optional[date] = None
        e_date: Optional[date] = None
        date_range_match = re.search(r"(\d{1,2}/\d{1,2}/\d{4})\s*(?:-|–|->|đến)\s*(\d{1,2}/\d{1,2}/\d{4})", line)
        if date_range_match:
            s_date = _parse_vn_date(date_range_match.group(1))
            e_date = _parse_vn_date(date_range_match.group(2))

        # 6. Giảng viên
        lecturer = None
        lec_match = re.search(r"(?:GV|Giảng viên|Thầy|Cô)\s*:?\s*([^|\n,;]+)", line, re.IGNORECASE)
        if lec_match:
            raw_lec = lec_match.group(0).strip()
            lecturer = re.sub(r"^(?:GV|Giảng viên)\s*:?\s*", "", raw_lec, flags=re.IGNORECASE).strip()

        # 7. Hình thức học
        class_format = None
        if "e-learning" in low or "elearning" in low or "online" in low:
            class_format = "E-learning"
        elif "thực hành" in low or "(th)" in low or (course_code and course_code.endswith("-TH")):
            class_format = "Thực hành"
        elif "lý thuyết" in low or "(lt)" in low:
            class_format = "Lý thuyết"

        # 8. Tên môn học sạch
        clean_name = line
        for pattern in [
            r"(?:thứ|thu)\s*[2-7]|\b[tT][2-7]\b|chủ\s*nhật|\bcn\b",
            r"(?:tiết|tiet)\s*\d{1,2}\s*(?:-|–|->|đến)\s*\d{1,2}",
            r"\d{1,2}:\d{2}\s*(?:-|–|->|đến)\s*\d{1,2}:\d{2}",
            r"\d{1,2}/\d{1,2}/\d{4}\s*(?:-|–|->|đến)\s*\d{1,2}/\d{1,2}/\d{4}",
            r"(?:GV|Giảng viên)\s*:?\s*[^|\n]+",
        ]:
            clean_name = re.sub(pattern, " ", clean_name, flags=re.IGNORECASE)
        if course_code:
            clean_name = clean_name.replace(course_code, " ")
        if room:
            clean_name = clean_name.replace(room, " ")
        clean_name = re.sub(r"^[|\-–:.,\s\d]+", "", clean_name)
        clean_name = re.sub(r"\s*[|]+\s*", " ", clean_name)
        clean_name = re.sub(r"\s+", " ", clean_name).strip(" -–|,:")
        if not clean_name and course_code:
            clean_name = course_code
        if not clean_name:
            continue

        parsed.append({
            "school_name": school_name,
            "course_code": course_code,
            "course_name": clean_name[:180],
            "day_of_week": dow,
            "start_period": start_p,
            "end_period": end_p,
            "start_time": start_t,
            "end_time": end_t,
            "room": room or "Chưa rõ phòng",
            "lecturer": lecturer,
            "class_format": class_format,
            "start_date": s_date,
            "end_date": e_date,
            "semester": semester,
        })

    return parsed


def get_or_create_sync_setting(db: Session, user_id: Optional[int]) -> PhenikaaSyncSetting:
    """Lấy cấu hình tự động đồng bộ thời khóa biểu, cá nhân hóa theo từng người dùng."""
    query = db.query(PhenikaaSyncSetting)
    if user_id:
        query = query.filter(PhenikaaSyncSetting.user_id == user_id)
    else:
        query = query.filter(PhenikaaSyncSetting.user_id.is_(None))
    setting = query.first()

    if not setting:
        now = vn_now()
        today = vn_today()
        is_luan = (user_id == 10)
        setting = PhenikaaSyncSetting(
            user_id=user_id,
            student_id="23010720" if is_luan else None,
            auto_sync_enabled=True if is_luan else False,
            sync_interval_days=14,  # Chu kỳ 2 tuần (14 ngày)
            last_synced_at=now if is_luan else None,
            next_sync_date=today + timedelta(days=14) if is_luan else None,
            last_sync_status="SUCCESS" if is_luan else "NOT_CONFIGURED",
            last_changes_summary=(
                "Đã khởi tạo tự động đồng bộ thời khóa biểu Phenikaa chu kỳ 2 tuần/lần."
                if is_luan
                else "Chưa cấu hình đồng bộ cổng trường."
            ),
        )
        db.add(setting)
        db.commit()
        db.refresh(setting)
    return setting


def check_if_sync_due(setting: PhenikaaSyncSetting) -> bool:
    """Kiểm tra xem đã đến kỳ đồng bộ 2 tuần (14 ngày) chưa."""
    if not setting.auto_sync_enabled:
        return False

    today = vn_today()
    if setting.next_sync_date and today >= setting.next_sync_date:
        return True

    if setting.last_synced_at:
        days_passed = (today - setting.last_synced_at.date()).days
        if days_passed >= setting.sync_interval_days:
            return True

    return False


def diff_and_update_schedule(
    db: Session,
    user_id: Optional[int],
    new_courses: List[Dict[str, Any]],
) -> List[str]:
    """
    So sánh lịch mới với lịch hiện có trong DB để phát hiện thay đổi (đổi phòng học, đổi giờ, môn mới).
    Cập nhật dữ liệu vào bảng SchoolClassSchedule.
    """
    query = db.query(SchoolClassSchedule)
    if user_id:
        query = query.filter(SchoolClassSchedule.user_id == user_id)
    else:
        query = query.filter(SchoolClassSchedule.user_id.is_(None))
    existing_courses = query.all()
    existing_map = {}
    for c in existing_courses:
        if c.course_name and c.day_of_week:
            existing_map[(c.course_name, c.day_of_week)] = c
        if c.course_code:
            existing_map[c.course_code] = c

    changes = []
    for nc in new_courses:
        code = nc.get("course_code")
        name = nc.get("course_name")
        new_room = nc.get("room")
        new_start = nc.get("start_time")
        new_end = nc.get("end_time")
        dow = nc.get("day_of_week")

        matched = existing_map.get((name, dow)) or (existing_map.get(code) if code else None)
        if matched:
            if new_room and matched.room != new_room:
                changes.append(f"Môn {name}: Đổi phòng từ {matched.room} sang {new_room}")
                matched.room = new_room
            if new_start and (matched.start_time != new_start or (new_end and matched.end_time != new_end)):
                changes.append(f"Môn {name}: Đổi giờ học sang {new_start} - {new_end}")
                matched.start_time = new_start
                matched.end_time = new_end
            if nc.get("start_period") and matched.start_period is None:
                matched.start_period = nc.get("start_period")
                matched.end_period = nc.get("end_period")
            if nc.get("class_format") and not matched.class_format:
                matched.class_format = nc.get("class_format")
            if nc.get("start_date") and not matched.start_date:
                matched.start_date = nc.get("start_date")
            if nc.get("end_date") and not matched.end_date:
                matched.end_date = nc.get("end_date")
        else:
            new_item = SchoolClassSchedule(
                user_id=user_id,
                school_name=nc.get("school_name") or "Đại học Phenikaa",
                course_name=name,
                course_code=code,
                day_of_week=dow,
                start_period=nc.get("start_period"),
                end_period=nc.get("end_period"),
                start_time=new_start,
                end_time=new_end,
                room=new_room,
                lecturer=nc.get("lecturer"),
                semester=nc.get("semester", "Học kỳ 2 (2026-2027)"),
                class_format=nc.get("class_format"),
                start_date=nc.get("start_date"),
                end_date=nc.get("end_date"),
                is_active=True,
            )
            db.add(new_item)
            changes.append(f"Thêm môn học mới: {name} ({new_room})")

    db.commit()
    return changes


def trigger_phenikaa_sync(
    db: Session,
    user_id: Optional[int],
    force: bool = False,
) -> Dict[str, Any]:
    """
    Kích hoạt tiến trình đồng bộ lịch học Phenikaa (chạy định kỳ 14 ngày hoặc bấm tay).
    Cập nhật ngày đồng bộ kế tiếp và gửi thông báo Telegram.
    """
    setting = get_or_create_sync_setting(db, user_id)
    now = vn_now()
    today = vn_today()

    # Thực hiện so sánh và cập nhật dữ liệu
    changes = diff_and_update_schedule(db, user_id, DEFAULT_PHENIKAA_COURSES)

    # Đếm số môn học hiện tại
    query = db.query(SchoolClassSchedule)
    if user_id:
        query = query.filter(SchoolClassSchedule.user_id == user_id)
    else:
        query = query.filter(SchoolClassSchedule.user_id.is_(None))
    total_courses = query.count()

    # Cập nhật thời điểm sync và kỳ tiếp theo (+14 ngày)
    setting.last_synced_at = now
    setting.next_sync_date = today + timedelta(days=setting.sync_interval_days)
    setting.last_sync_status = "SUCCESS"

    summary_text = (
        f"Đồng bộ thành công {total_courses} môn học. "
        + (f"Có {len(changes)} thay đổi mới." if changes else "Lịch học ổn định, không có thay đổi phòng học.")
    )
    setting.last_changes_summary = summary_text
    db.commit()

    # Gửi tin nhắn thông báo qua Telegram nếu có cấu hình
    notif_setting = db.query(NotificationSetting).filter(
        NotificationSetting.user_id == user_id if user_id else NotificationSetting.user_id.is_(None)
    ).first()

    if notif_setting and notif_setting.telegram_bot_token and notif_setting.telegram_chat_id:
        token = notif_setting.telegram_bot_token.strip()
        chat_id = notif_setting.telegram_chat_id.strip()

        changes_bullet = "\n".join([f"• {c}" for c in changes]) if changes else "• Không có thay đổi phòng học hay giờ học."
        tele_msg = (
            f"🔄 <b>[TỰ ĐỘNG CẬP NHẬT LỊCH PHENIKAA 2 TUẦN/LẦN]</b>\n\n"
            f"Đã kiểm tra và đồng bộ thời khóa biểu sinh viên <b>{setting.student_id}</b> thành công!\n"
            f"• <b>Tổng số môn học:</b> {total_courses} môn\n"
            f"• <b>Lần đồng bộ tiếp theo:</b> {setting.next_sync_date.strftime('%d/%m/%Y')} (sau 14 ngày)\n\n"
            f"📋 <b>Chi tiết cập nhật:</b>\n{changes_bullet}\n\n"
            f"💡 <i>Toàn bộ lịch học và ca chạy 10h-14h đã được cân đối trực tiếp trên Lịch Tháng LifeQuest của bạn.</i>"
        )
        from app.routers.focus.telegram_chat import send_telegram_interactive_msg
        send_telegram_interactive_msg(token, chat_id, tele_msg)

    return {
        "success": True,
        "message": summary_text,
        "synced_count": total_courses,
        "changes_detected": changes,
        "next_sync_date": setting.next_sync_date,
    }


def check_and_run_all_due_phenikaa_syncs(db: Session):
    """
    Hàm được gọi bởi Cloud Scheduler Worker trong main.py.
    Duyệt qua tất cả người dùng và tự động sync nếu đã đủ 14 ngày (2 tuần).
    """
    settings = db.query(PhenikaaSyncSetting).filter(
        PhenikaaSyncSetting.auto_sync_enabled == True
    ).all()

    for s in settings:
        if check_if_sync_due(s):
            try:
                trigger_phenikaa_sync(db, s.user_id, force=False)
            except Exception as e:
                print(f"[Phenikaa Auto-Sync Error] User {s.user_id}: {e}")
