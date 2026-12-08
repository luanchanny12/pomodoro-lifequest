import datetime
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database import SessionLocal
from app.models import (
    DailyMatrixTask,
    GigShiftPlan,
    NotificationSetting,
    SchoolClassSchedule,
    StudyGoal,
    TetEarningPlan,
)
from app.models_auth import User
from app.routers.auth import create_access_token, hash_password
from app.routers.focus.common import vn_today
from app.routers.notifications import (
    _deduplicate_daily_tasks,
    _is_interval_due,
    _query_user_deadlines,
)

client = TestClient(app)


@pytest.fixture
def clean_urgent_user():
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == "urgent_norepeat_user").first()
        if not user:
            pwd_hash, salt = hash_password("UrgentFix@123")
            user = User(
                username="urgent_norepeat_user",
                display_name="Luân Test Urgent",
                password_hash=pwd_hash,
                salt=salt,
                is_active=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)

        db.query(DailyMatrixTask).filter(DailyMatrixTask.user_id == user.id).delete()
        db.query(StudyGoal).filter(StudyGoal.user_id == user.id).delete()
        db.query(GigShiftPlan).filter(GigShiftPlan.user_id == user.id).delete()
        db.query(TetEarningPlan).filter(TetEarningPlan.user_id == user.id).delete()
        db.query(SchoolClassSchedule).filter(SchoolClassSchedule.user_id == user.id).delete()
        db.commit()

        token = create_access_token(user.id, user.username, user.salt)
        return {"headers": {"Authorization": f"Bearer {token}"}, "user_id": user.id}
    finally:
        db.close()


def test_default_shift_disabled_and_school_or_shift_never_trigger_urgent_banner(clean_urgent_user):
    """
    1. Mặc định shift_enabled = False nên Lịch Tháng chỉ hiện đúng những ngày user tự lên ca chạy.
    2. Dù hôm nay có lịch học trường & ca chạy mục tiêu, summary['today'] và summary['overdue'] vẫn bằng 0
       khi không còn deadline/việc Ô 1 chưa xong (không bật nhầm banner cảnh báo khẩn cấp mỗi ngày).
    """
    headers = clean_urgent_user["headers"]
    today = vn_today()
    dow_vn = today.weekday() + 2

    plan_res = client.get("/api/finance/tet-plan", headers=headers)
    assert plan_res.status_code == 200
    assert plan_res.json()["shift_enabled"] is False

    # Thêm 1 môn học hôm nay và 1 ca chạy mục tiêu hôm nay
    client.post(
        "/api/finance/school-schedule",
        headers=headers,
        json={
            "school_name": "Đại học Phenikaa",
            "course_name": "Phân tích nghiệp vụ kinh doanh",
            "day_of_week": dow_vn,
            "start_time": "07:00",
            "end_time": "09:40",
            "room": "A4-301",
            "start_date": (today - datetime.timedelta(days=5)).isoformat(),
            "end_date": (today + datetime.timedelta(days=30)).isoformat(),
        },
    )
    shift_res = client.post(
        "/api/finance/gig-shifts",
        headers=headers,
        json={
            "shift_date": today.isoformat(),
            "title": "Đóng quỹ đá bóng",
            "start_time": "10:00",
            "end_time": "14:00",
            "target_amount": 400000,
            "purpose_type": "EXPENSE_EVENT",
        },
    )
    assert shift_res.status_code == 201

    dl_res = client.get("/api/focus/deadlines", headers=headers)
    assert dl_res.status_code == 200
    body = dl_res.json()

    # Chỉ có duy nhất 1 ca chạy của ngày tự lên lịch, không có ca lặp tự động ở các ngày khác
    gig_items = [i for i in body["items"] if i["type"] == "gig_shift"]
    assert len(gig_items) == 1
    assert gig_items[0]["id"] == f"gigplan_{shift_res.json()['id']}"

    # Không có việc Ô 1 hay deadline nào -> bộ đếm khẩn cấp (overdue + today) PHẢI bằng 0
    assert body["summary"]["overdue"] == 0
    assert body["summary"]["today"] == 0


def test_completed_task_stops_urgent_notifications_and_never_accumulates(clean_urgent_user):
    """
    Mô phỏng lỗi người dùng phản ánh:
    - Việc Ô 1 tạo từ hôm qua, hôm nay mở app tự động rollover sang hôm nay & xem trước ngày mai.
    - Người dùng bấm hoàn thành từ danh sách Deadline (dời bản cũ về hôm nay + toggle) HOẶC tick trực tiếp.
    - Ngay sau khi xong: không còn bản sao chưa xong nào ở hôm nay hay ngày mai,
      Telegram không nhắc lại và hôm sau không bị cộng dồn.
    """
    headers = clean_urgent_user["headers"]
    uid = clean_urgent_user["user_id"]
    today = vn_today()
    yesterday = today - datetime.timedelta(days=1)
    tomorrow = today + datetime.timedelta(days=1)

    db = SessionLocal()
    try:
        old_q1 = DailyMatrixTask(
            user_id=uid,
            title="Hoàn thành bài tập lớn CSDL",
            date=yesterday,
            quadrant=1,
            is_completed=False,
        )
        old_q4_note = DailyMatrixTask(
            user_id=uid,
            title="Rảnh thì tìm hiểu plugin làm nhạc",
            date=yesterday,
            quadrant=4,
            is_completed=False,
        )
        db.add_all([old_q1, old_q4_note])
        db.commit()
        db.refresh(old_q1)
        old_q1_id = old_q1.id
    finally:
        db.close()

    # Mở Ma trận hôm nay & xem trước ngày mai -> chỉ việc Ô 1 được rollover, ghi chú Ô 4 không bị cộng dồn
    today_list = client.get(f"/api/focus/matrix?date={today.isoformat()}", headers=headers).json()
    assert len(today_list) == 1
    assert today_list[0]["title"] == "Hoàn thành bài tập lớn CSDL"

    tomorrow_list = client.get(f"/api/focus/matrix?date={tomorrow.isoformat()}", headers=headers).json()
    assert len(tomorrow_list) == 1

    # Mô phỏng hành vi bấm 'Xong' từ DeadlineHomeSection trên ID cũ (dời date về today rồi toggle)
    move_res = client.put(
        f"/api/focus/matrix/{old_q1_id}",
        headers=headers,
        json={"date": today.isoformat()},
    )
    assert move_res.status_code == 200
    toggle_res = client.patch(f"/api/focus/matrix/{old_q1_id}/toggle", headers=headers)
    assert toggle_res.status_code == 200
    assert toggle_res.json()["is_completed"] is True

    # 1. Hôm nay chỉ còn 1 bản ghi duy nhất đã hoàn thành (không còn bản sao rollover chưa xong nằm sót)
    today_after = client.get(f"/api/focus/matrix?date={today.isoformat()}", headers=headers).json()
    assert len(today_after) == 1
    assert today_after[0]["is_completed"] is True

    # 2. Bản sao chuyển trước sang ngày mai cũng bị xóa sạch
    tomorrow_after = client.get(f"/api/focus/matrix?date={tomorrow.isoformat()}", headers=headers).json()
    assert len(tomorrow_after) == 0

    # 3. API /deadlines trả về 0 việc khẩn cấp
    dl_after = client.get("/api/focus/deadlines", headers=headers).json()
    assert dl_after["summary"]["overdue"] == 0
    assert dl_after["summary"]["today"] == 0

    # 4. Ngay cả khi hôm nay user có ghi chú Ô 3 / Ô 4 chưa tick, Telegram định kỳ vẫn KHÔNG nhắc làm phiền
    client.post(
        "/api/focus/matrix",
        headers=headers,
        json={"title": "Ghi chú đọc thêm tài liệu phụ", "quadrant": 3, "date": today.isoformat()},
    )
    db = SessionLocal()
    try:
        dl_entries = _query_user_deadlines(db, uid, today)
        assert len(dl_entries) == 0

        raw_today = db.query(DailyMatrixTask).filter(
            DailyMatrixTask.user_id == uid,
            DailyMatrixTask.date == today,
        ).all()
        deduped = _deduplicate_daily_tasks(raw_today)
        priority_uncompleted = [
            t for t in deduped if not t.is_completed and t.quadrant in (1, 2)
        ]
        assert len(priority_uncompleted) == 0

        dummy_setting = NotificationSetting(
            user_id=uid,
            telegram_enabled=True,
            telegram_interval_hours=2,
            morning_reminder_time="08:00",
        )
        noon_vn = datetime.datetime(
            today.year, today.month, today.day, 14, 0,
            tzinfo=datetime.timezone(datetime.timedelta(hours=7)),
        )
        assert _is_interval_due(noon_vn, dummy_setting, len(priority_uncompleted), len(dl_entries)) is False
    finally:
        db.close()


def test_deleting_rolled_over_task_does_not_resurrect_and_stale_tasks_expire(clean_urgent_user):
    """
    - Xóa một công việc đã rollover ở hôm nay sẽ xóa luôn chuỗi chưa hoàn thành trước đó (không hồi sinh lại).
    - Việc cũ quá 3 ngày không tiếp tục tự nhân bản cộng dồn vô hạn sang các tuần sau.
    """
    headers = clean_urgent_user["headers"]
    uid = clean_urgent_user["user_id"]
    today = vn_today()
    two_days_ago = today - datetime.timedelta(days=2)
    yesterday = today - datetime.timedelta(days=1)

    db = SessionLocal()
    try:
        # Chuỗi rollover 2 ngày của "Ôn tập Tiếng Anh"
        db.add_all([
            DailyMatrixTask(user_id=uid, title="Ôn tập Tiếng Anh", date=two_days_ago, quadrant=1, is_completed=False),
            DailyMatrixTask(
                user_id=uid,
                title="Ôn tập Tiếng Anh",
                date=yesterday,
                quadrant=1,
                is_completed=False,
                reflection_note=f"Tự động chuyển từ {two_days_ago.strftime('%d/%m')}",
            ),
        ])
        # Việc tồn đọng gốc đã quá hạn > 3 ngày (VD: gốc từ 6 ngày trước, bản sao cuối hôm qua)
        six_days_ago = today - datetime.timedelta(days=6)
        db.add(
            DailyMatrixTask(
                user_id=uid,
                title="Việc cũ từ tuần trước không nên cộng dồn mãi",
                date=yesterday,
                quadrant=1,
                is_completed=False,
                reflection_note=f"Tự động chuyển từ {six_days_ago.strftime('%d/%m')}",
            )
        )
        db.commit()
    finally:
        db.close()

    # Gọi GET /matrix hôm nay: chỉ "Ôn tập Tiếng Anh" (gốc 2 ngày <= 3 ngày) được chuyển sang,
    # còn việc gốc 6 ngày trước tự động dừng cộng dồn, và ghi chú giữ nguyên ngày gốc (không xếp chồng)
    today_tasks = client.get(f"/api/focus/matrix?date={today.isoformat()}", headers=headers).json()
    titles = [t["title"] for t in today_tasks]
    assert "Ôn tập Tiếng Anh" in titles
    assert "Việc cũ từ tuần trước không nên cộng dồn mãi" not in titles

    eng_task = next(t for t in today_tasks if t["title"] == "Ôn tập Tiếng Anh")
    assert eng_task["reflection_note"] == f"Tự động chuyển từ {two_days_ago.strftime('%d/%m')}"

    # Xóa "Ôn tập Tiếng Anh" ở hôm nay -> gọi lại GET /matrix hôm nay KHÔNG bị hồi sinh
    del_res = client.delete(f"/api/focus/matrix/{eng_task['id']}", headers=headers)
    assert del_res.status_code == 200

    refetch_today = client.get(f"/api/focus/matrix?date={today.isoformat()}", headers=headers).json()
    assert not any(t["title"] == "Ôn tập Tiếng Anh" for t in refetch_today)
