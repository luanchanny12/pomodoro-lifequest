import logging
from typing import List, Optional, Any
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from datetime import date, datetime, timedelta

logger = logging.getLogger(__name__)

from app.database import get_db
from app.models import StudyGoal, SchoolClassSchedule, SchoolClassAttendance, TetEarningPlan, GigShiftPlan
from app.models_auth import User
from app.routers.auth import get_current_user_optional
from app.routers.focus.common import _get_real_user, vn_today, get_active_deduped_q1_tasks
from app.services.phenikaa_sync import is_class_scheduled_on_date

router = APIRouter()


def _get_urgency(days_left: int) -> str:
    if days_left < 0:
        return "overdue"
    if days_left == 0:
        return "today"
    if days_left <= 3:
        return "urgent"
    if days_left <= 7:
        return "soon"
    return "future"


@router.get("/deadlines")
def get_deadlines(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    # 1. Query Goals with target_date
    goals_query = db.query(StudyGoal).filter(
        StudyGoal.target_date.isnot(None),
        StudyGoal.is_completed == False,
    )
    if real_user:
        goals_query = goals_query.filter(StudyGoal.user_id == real_user.id)
    else:
        goals_query = goals_query.filter(StudyGoal.user_id.is_(None))
    goals = goals_query.all()

    today = vn_today()

    # 2. Query active deduplicated Matrix Tasks with date (Ô 1 ONLY: Khẩn cấp & Quan trọng)
    tasks = get_active_deduped_q1_tasks(
        db,
        user_id,
        min_date=today - timedelta(days=3),
    )

    # 3. Query School Class Schedules (Thời khóa biểu trường của người dùng)
    school_classes = []
    try:
        query = db.query(SchoolClassSchedule).filter(SchoolClassSchedule.is_active == True)
        if real_user:
            query = query.filter(SchoolClassSchedule.user_id == real_user.id)
        else:
            query = query.filter(SchoolClassSchedule.user_id.is_(None))
        school_classes = query.all()
        if not school_classes and real_user:
            from app.services.phenikaa_sync import get_or_create_sync_setting, trigger_phenikaa_sync
            sync_st = get_or_create_sync_setting(db, real_user.id)
            if sync_st and sync_st.auto_sync_enabled:
                trigger_phenikaa_sync(db, user_id=real_user.id, force=True)
                school_classes = query.all()
    except Exception as e:
        logger.warning(f"Could not load school classes for deadlines: {e}")

    # 4. Query Tet Earning Plan (Mục tiêu tài chính & Ca kiếm tiền cá nhân)
    tet_plan = None
    if real_user:
        tet_plan = db.query(TetEarningPlan).filter(
            TetEarningPlan.is_active == True,
            TetEarningPlan.user_id == real_user.id
        ).first()

    deadlines = []

    # Process Goals
    for g in goals:
        if not g.target_date:
            continue
        title_lower = (g.title or "").lower()
        if "học máy" in title_lower or "cse702035" in title_lower:
            continue
        days_left = (g.target_date - today).days
        progress_pct = round((g.current_hours / g.target_hours * 100), 1) if (g.target_hours and g.target_hours > 0) else 0.0
        progress_pct = min(100.0, max(0.0, progress_pct))
        deadlines.append({
            "type": "goal",
            "id": g.id,
            "title": g.title,
            "date": g.target_date.isoformat(),
            "days_left": days_left,
            "urgency": _get_urgency(days_left),
            "current_hours": round(float(g.current_hours or 0), 1),
            "target_hours": round(float(g.target_hours or 0), 1),
            "progress_percent": progress_pct,
            "category": g.category or "Học tập",
            "color": g.color or "#E24A4A",
            "planet_type": g.planet_type or "earth",
            "notes": g.notes,
            "quadrant": None,
        })

    # Process Tasks (Ô 1: Làm ngay) - Lọc bỏ mock test lỗi nếu có
    for t in tasks:
        if not t.date:
            continue
        title_lower = (t.title or "").lower()
        if "học máy" in title_lower or "cse702035" in title_lower:
            continue
        days_left = (t.date - today).days
        if days_left < -30:
            continue
        deadlines.append({
            "type": "task",
            "id": t.id,
            "title": t.title,
            "date": t.date.isoformat(),
            "days_left": days_left,
            "urgency": _get_urgency(days_left),
            "current_hours": 0.0,
            "target_hours": 0.0,
            "progress_percent": 0.0,
            "category": "Ma trận Ô 1 (Làm ngay)",
            "color": "#F59E0B",
            "planet_type": "task",
            "notes": t.description,
            "quadrant": 1,
        })

    # Khung thời gian chiếu lên lịch: từ 7 ngày trước đến 45 ngày tới
    date_window_start = today - timedelta(days=7)
    date_window_end = today + timedelta(days=45)

    # 5. Chiếu Lịch học trường lên các ngày trong tháng (kèm trạng thái điểm danh / đổi phòng theo ngày)
    attendance_map: dict = {}
    if school_classes:
        att_query = db.query(SchoolClassAttendance).filter(
            SchoolClassAttendance.class_date >= date_window_start,
            SchoolClassAttendance.class_date <= date_window_end,
        )
        if real_user:
            att_query = att_query.filter(SchoolClassAttendance.user_id == real_user.id)
        else:
            att_query = att_query.filter(SchoolClassAttendance.user_id.is_(None))
        for att in att_query.all():
            attendance_map[(att.schedule_id, att.class_date)] = att

    semester_start_date = date(2026, 11, 30)
    if school_classes:
        curr_d = date_window_start
        while curr_d <= date_window_end:
            days_left = (curr_d - today).days
            for sc in school_classes:
                if getattr(sc, "start_date", None) is None and curr_d < semester_start_date:
                    continue
                if not is_class_scheduled_on_date(sc, curr_d):
                    continue
                s_name = getattr(sc, "school_name", None) or "Trường"
                att = attendance_map.get((sc.id, curr_d))
                eff_room = (att.override_room if att and att.override_room else sc.room)
                eff_time = (att.override_time if att and att.override_time else f"{sc.start_time} - {sc.end_time}")
                att_status = att.status if att else "pending"
                deadlines.append({
                    "type": "school_class",
                    "id": f"school_{sc.id}_{curr_d.isoformat()}",
                    "schedule_id": sc.id,
                    "title": f"📚 {sc.course_name}",
                    "date": curr_d.isoformat(),
                    "days_left": days_left,
                    "urgency": "today" if days_left == 0 else ("past" if days_left < 0 else "soon" if days_left <= 7 else "future"),
                    "current_hours": 0.0,
                    "target_hours": 2.5,
                    "progress_percent": 100.0 if att_status == "attended" or days_left < 0 else 0.0,
                    "category": f"Lịch Học - {s_name}",
                    "color": "#10B981" if att_status == "attended" else "#3B82F6",
                    "planet_type": "school",
                    "notes": f"Phòng: {eff_room or 'N/A'} | Giờ học: {eff_time} | GV: {sc.lecturer or 'Chưa rõ'}",
                    "quadrant": None,
                    "time_range": eff_time,
                    "room": eff_room,
                    "attendance_status": att_status,
                    "checked_in_at": att.checked_in_at.isoformat() if att and att.checked_in_at else None,
                })
            curr_d += timedelta(days=1)

    # 6. Chiếu Ca chạy theo mục tiêu từng ngày (GigShiftPlan) & Ca lặp mặc định (TetEarningPlan)
    planned_shifts_q = db.query(GigShiftPlan).filter(
        GigShiftPlan.shift_date >= date_window_start,
        GigShiftPlan.shift_date <= date_window_end,
        GigShiftPlan.status != "skipped",
    )
    if real_user:
        planned_shifts_q = planned_shifts_q.filter(GigShiftPlan.user_id == real_user.id)
    else:
        planned_shifts_q = planned_shifts_q.filter(GigShiftPlan.user_id.is_(None))
    planned_shifts = planned_shifts_q.order_by(GigShiftPlan.shift_date.asc(), GigShiftPlan.start_time.asc()).all()
    planned_shift_dates = {sp.shift_date for sp in planned_shifts}

    for sp in planned_shifts:
        days_left = (sp.shift_date - today).days
        target_txt = f" — Chỉ tiêu {int(sp.target_amount):,.0f}đ".replace(",", ".") if (sp.target_amount and sp.target_amount > 0) else ""
        is_done = sp.status in ("completed", "spent")
        status_note = f"Đã chốt +{int(sp.earned_amount):,.0f}đ".replace(",", ".") if is_done else "Chưa chốt ca"
        deadlines.append({
            "type": "gig_shift",
            "id": f"gigplan_{sp.id}",
            "gig_shift_id": sp.id,
            "title": f"{sp.icon or '🛵'} {sp.title}{target_txt}",
            "date": sp.shift_date.isoformat(),
            "days_left": days_left,
            "urgency": "past" if (is_done or days_left < 0) else ("today" if days_left == 0 else ("soon" if days_left <= 7 else "future")),
            "current_hours": 0.0,
            "target_hours": 4.0,
            "progress_percent": 100.0 if is_done else (round(min(100.0, (sp.earned_amount / sp.target_amount) * 100.0), 1) if (sp.target_amount and sp.target_amount > 0) else 0.0),
            "category": "Ca chạy mục tiêu",
            "color": "#10B981",
            "planet_type": "gig",
            "notes": f"Giờ chạy: {sp.start_time} - {sp.end_time} | {status_note}" + (f" | {sp.note}" if sp.note else ""),
            "quadrant": None,
            "time_range": f"{sp.start_time} - {sp.end_time}",
        })

    if tet_plan and tet_plan.is_active and getattr(tet_plan, "shift_enabled", False):
        limit_date = tet_plan.tet_date or date(2027, 2, 6)
        shift_title = getattr(tet_plan, "shift_name", None) or "Ca kiếm tiền"
        start_t = getattr(tet_plan, "daily_shift_start", "10:00") or "10:00"
        end_t = getattr(tet_plan, "daily_shift_end", "14:00") or "14:00"
        home_t = getattr(tet_plan, "home_arrival_time", "15:00") or "15:00"
        curr_d = max(today - timedelta(days=3), date_window_start)
        while curr_d <= min(date_window_end, limit_date):
            if curr_d in planned_shift_dates:
                curr_d += timedelta(days=1)
                continue
            days_left = (curr_d - today).days
            deadlines.append({
                "type": "gig_shift",
                "id": f"gig_{curr_d.isoformat()}",
                "title": f"🛵 {shift_title} ({start_t} - {end_t})",
                "date": curr_d.isoformat(),
                "days_left": days_left,
                "urgency": "today" if days_left == 0 else ("past" if days_left < 0 else "soon" if days_left <= 7 else "future"),
                "current_hours": 0.0,
                "target_hours": 4.0,
                "progress_percent": 100.0 if days_left < 0 else 0.0,
                "category": f"{shift_title}",
                "color": "#10B981",
                "planet_type": "gig",
                "notes": f"{shift_title} ({start_t} - {end_t}), đúng {home_t} về nhà nghỉ ngơi và tập trung học tập!",
                "quadrant": None,
                "time_range": f"{start_t} - {end_t}",
            })
            curr_d += timedelta(days=1)

    # Sắp xếp deadlines
    deadlines.sort(key=lambda x: (x["days_left"], str(x.get("type", ""))))

    core_tasks = [d for d in deadlines if d["type"] in ["goal", "task"]]
    summary = {
        "overdue": len([d for d in core_tasks if d["days_left"] < 0]),
        "today": len([d for d in core_tasks if d["days_left"] == 0]),
        "urgent": len([d for d in core_tasks if 0 <= d["days_left"] <= 3]),
        "soon": len([d for d in deadlines if 3 < d["days_left"] <= 7]),
        "future": len([d for d in deadlines if d["days_left"] > 7]),
        "school_count": len(school_classes),
        "total_active": len(deadlines),
    }

    return {"items": deadlines, "summary": summary}
