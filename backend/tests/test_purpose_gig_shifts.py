import datetime
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database import SessionLocal
from app.models import (
    FinancialJar,
    FinancialSubGoal,
    GigShiftPlan,
    JarTransaction,
    SchoolClassSchedule,
)
from app.routers.focus.common import vn_today
from app.models_auth import User
from app.routers.auth import create_access_token, hash_password

client = TestClient(app)


def _setup_shift_test_user(uid: int, username: str):
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == username).first()
        if not user:
            pwd_hash, salt = hash_password("ShiftTest@123")
            user = User(
                id=uid,
                username=username,
                display_name=username,
                password_hash=pwd_hash,
                salt=salt,
                is_active=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)

        db.query(GigShiftPlan).filter(GigShiftPlan.user_id == user.id).delete()
        db.query(JarTransaction).filter(JarTransaction.user_id == user.id).delete()
        db.query(FinancialSubGoal).filter(FinancialSubGoal.user_id == user.id).delete()
        db.query(FinancialJar).filter(FinancialJar.user_id == user.id).delete()
        db.query(SchoolClassSchedule).filter(SchoolClassSchedule.user_id == user.id).delete()
        db.commit()

        token = create_access_token(user.id, user.username, user.salt)
        return {"headers": {"Authorization": f"Bearer {token}"}, "user_id": user.id}
    finally:
        db.close()


@pytest.fixture
def shift_owner():
    return _setup_shift_test_user(831, "gig_shift_owner_user")


@pytest.fixture
def shift_stranger():
    return _setup_shift_test_user(832, "gig_shift_stranger_user")


def test_weekly_purpose_shifts_surplus_and_auto_goal_creation(shift_owner):
    """
    Kiểm thử đúng kịch bản thực tế 4 ngày chạy xe theo mục tiêu:
    - Chủ nhật: đóng tiền quỹ đá bóng 400k (dư 50k đẩy sang quỹ Mua giày cho bố) + tất toán khoản chi
    - Thứ 2: chạy lấy tiền đi ăn cưới bạn (500k)
    - Thứ 3: chạy tự do lấy tiền đi ăn cưới chị (target_amount = 0)
    - Thứ 7: chạy góp 350k vào quỹ 1tr mua giày cho bố (tự tạo quỹ mới ngay khi lên lịch)
    """
    headers = shift_owner["headers"]
    today = vn_today()

    # Khởi tạo các hũ mặc định
    jars_init = client.get("/api/finance/jars", headers=headers)
    assert jars_init.status_code == 200

    d_sun = today + datetime.timedelta(days=1)
    d_mon = today + datetime.timedelta(days=2)
    d_tue = today + datetime.timedelta(days=3)
    d_sat = today + datetime.timedelta(days=7)

    # 1. Tạo trước hoặc tạo ca Thứ 7 với auto_create_goal_title = "Mua giày cho bố" (1.000.000đ)
    sat_res = client.post(
        "/api/finance/gig-shifts",
        headers=headers,
        json={
            "shift_date": d_sat.isoformat(),
            "title": "Chạy góp quỹ mua giày cho bố",
            "icon": "👟",
            "start_time": "09:00",
            "end_time": "14:00",
            "target_amount": 350000,
            "purpose_type": "SAVINGS_GOAL",
            "auto_create_goal_title": "Mua giày cho bố",
            "auto_create_goal_target": 1000000,
        },
    )
    assert sat_res.status_code == 201, sat_res.text
    sat_shift = sat_res.json()
    dad_shoes_jar_id = sat_shift["linked_jar_id"]
    assert dad_shoes_jar_id is not None
    assert sat_shift["linked_jar_name"] == "Mua giày cho bố"
    assert sat_shift["linked_goal_progress_percent"] == 0.0

    # 2. Tạo ca Chủ Nhật (Quỹ đá bóng 400k), Thứ 2 (Ăn cưới bạn 500k), Thứ 3 (Ăn cưới chị - chạy tự do)
    sun_res = client.post(
        "/api/finance/gig-shifts",
        headers=headers,
        json={
            "shift_date": d_sun.isoformat(),
            "title": "Đóng tiền quỹ đá bóng",
            "icon": "⚽",
            "start_time": "10:00",
            "end_time": "14:00",
            "target_amount": 400000,
            "purpose_type": "EXPENSE_EVENT",
        },
    )
    assert sun_res.status_code == 201
    sun_shift = sun_res.json()

    mon_res = client.post(
        "/api/finance/gig-shifts",
        headers=headers,
        json={
            "shift_date": d_mon.isoformat(),
            "title": "Đi ăn cưới bạn",
            "icon": "💒",
            "start_time": "10:00",
            "end_time": "15:00",
            "target_amount": 500000,
            "purpose_type": "EXPENSE_EVENT",
        },
    )
    assert mon_res.status_code == 201

    tue_res = client.post(
        "/api/finance/gig-shifts",
        headers=headers,
        json={
            "shift_date": d_tue.isoformat(),
            "title": "Đi ăn cưới chị",
            "icon": "💒",
            "start_time": "13:00",
            "end_time": "17:00",
            "target_amount": 0,
            "purpose_type": "EXPENSE_EVENT",
        },
    )
    assert tue_res.status_code == 201
    assert tue_res.json()["progress_percent"] == 0.0

    # 3. Chốt ca Chủ Nhật kiếm được 450.000đ -> 400.000đ giữ chi sự kiện, 50.000đ dư đẩy sang Quỹ mua giày cho bố
    comp_sun = client.post(
        f"/api/finance/gig-shifts/{sun_shift['id']}/complete",
        headers=headers,
        json={
            "earned_amount": 450000,
            "surplus_destination_jar_id": dad_shoes_jar_id,
            "settle_expense_now": False,
        },
    )
    assert comp_sun.status_code == 200, comp_sun.text
    assert comp_sun.json()["shift"]["status"] == "completed"
    assert comp_sun.json()["shift"]["earned_amount"] == 450000

    # Tất toán khoản đóng quỹ đá bóng 400.000đ
    settle_sun = client.post(
        f"/api/finance/gig-shifts/{sun_shift['id']}/settle-expense",
        headers=headers,
        json={"spent_amount": 400000, "note": "Đã chuyển khoản quỹ đội bóng"},
    )
    assert settle_sun.status_code == 200, settle_sun.text
    assert settle_sun.json()["shift"]["is_expense_settled"] is True
    assert settle_sun.json()["shift"]["status"] == "spent"

    # Tất toán lần 2 phải bị chặn 400
    dup_settle = client.post(
        f"/api/finance/gig-shifts/{sun_shift['id']}/settle-expense",
        headers=headers,
        json={},
    )
    assert dup_settle.status_code == 400

    # 4. Chốt ca Thứ 7 kiếm được 350.000đ -> tổng quỹ Mua giày cho bố = 50k (dư CN) + 350k (T7) = 400.000đ (40%)
    comp_sat = client.post(
        f"/api/finance/gig-shifts/{sat_shift['id']}/complete",
        headers=headers,
        json={"earned_amount": 350000},
    )
    assert comp_sat.status_code == 200, comp_sat.text
    sat_done = comp_sat.json()["shift"]
    assert sat_done["linked_jar_name"] == "Mua giày cho bố"
    assert sat_done["linked_goal_progress_percent"] == 40.0

    jars_after = client.get("/api/finance/jars", headers=headers).json()
    dad_jar = next(j for j in jars_after if j["id"] == dad_shoes_jar_id)
    assert dad_jar["current_balance"] == 400000
    assert dad_jar["effective_achieved_amount"] == 400000
    assert dad_jar["progress_percent"] == 40.0


def test_sub_goal_linked_shift_does_not_double_count_parent_jar(shift_owner):
    """Khi ca chạy góp vào Mục tiêu con (SubGoal) trong Hũ Tết, effective_achieved_amount không bị tính gấp đôi."""
    headers = shift_owner["headers"]
    today = vn_today()

    jars = client.get("/api/finance/jars", headers=headers).json()
    tet_jar = next(j for j in jars if j["jar_type"] == "TET")

    create_res = client.post(
        "/api/finance/gig-shifts",
        headers=headers,
        json={
            "shift_date": today.isoformat(),
            "title": "Chạy góp tiền mua quà biếu ông bà",
            "icon": "🎁",
            "start_time": "10:00",
            "end_time": "14:00",
            "target_amount": 300000,
            "purpose_type": "SAVINGS_GOAL",
            "auto_create_goal_title": "Quà biếu ông bà",
            "auto_create_goal_target": 1500000,
            "auto_create_parent_jar_id": tet_jar["id"],
        },
    )
    assert create_res.status_code == 201
    shift = create_res.json()
    assert shift["linked_sub_goal_id"] is not None

    comp_res = client.post(
        f"/api/finance/gig-shifts/{shift['id']}/complete",
        headers=headers,
        json={"earned_amount": 300000},
    )
    assert comp_res.status_code == 200

    jars_after = client.get("/api/finance/jars", headers=headers).json()
    tet_after = next(j for j in jars_after if j["id"] == tet_jar["id"])
    sub_goal = next(sg for sg in tet_after["sub_goals"] if sg["id"] == shift["linked_sub_goal_id"])
    assert sub_goal["saved_amount"] == 300000
    assert tet_after["current_balance"] == 0
    assert tet_after["effective_achieved_amount"] == 300000


def test_school_conflict_detection_deadlines_projection_and_idor(shift_owner, shift_stranger):
    """Kiểm tra cảnh báo trùng lịch học Phenikaa, hiển thị trên /api/focus/deadlines và bảo mật IDOR."""
    headers = shift_owner["headers"]
    stranger_headers = shift_stranger["headers"]

    target_day = vn_today() + datetime.timedelta(days=2)
    dow_vn = target_day.weekday() + 2  # Thứ 2 = 2 ... Chủ nhật = 8

    # Thêm một môn học trùng khung giờ 09:30 - 11:30 vào ngày target_day
    sched_res = client.post(
        "/api/finance/school-schedule",
        headers=headers,
        json={
            "school_name": "Đại học Phenikaa",
            "course_name": "Thương mại điện tử",
            "day_of_week": dow_vn,
            "start_time": "09:30",
            "end_time": "11:30",
            "room": "A4-201",
            "start_date": (target_day - datetime.timedelta(days=7)).isoformat(),
            "end_date": (target_day + datetime.timedelta(days=30)).isoformat(),
        },
    )
    assert sched_res.status_code in (200, 201)

    shift_res = client.post(
        "/api/finance/gig-shifts",
        headers=headers,
        json={
            "shift_date": target_day.isoformat(),
            "title": "Ca trưa trùng lịch học",
            "start_time": "10:00",
            "end_time": "14:00",
            "target_amount": 250000,
            "purpose_type": "EXPENSE_EVENT",
        },
    )
    assert shift_res.status_code == 201
    shift_data = shift_res.json()
    assert len(shift_data["school_conflicts"]) >= 1
    assert "Thương mại điện tử" in shift_data["school_conflicts"][0]

    # Kiểm tra /api/focus/deadlines có chứa gigplan_<id> và không nhân đôi ca mặc định cùng ngày
    dl_res = client.get("/api/focus/deadlines", headers=headers)
    assert dl_res.status_code == 200
    day_gig_items = [
        it
        for it in dl_res.json()["items"]
        if it["type"] == "gig_shift" and str(it["date"]).startswith(target_day.isoformat())
    ]
    assert len(day_gig_items) == 1
    assert day_gig_items[0]["id"] == f"gigplan_{shift_data['id']}"

    # Kiểm tra chặn truy cập trái phép từ user khác (IDOR -> 403)
    idor_put = client.put(
        f"/api/finance/gig-shifts/{shift_data['id']}",
        headers=stranger_headers,
        json={"title": "Hack ca chạy"},
    )
    assert idor_put.status_code == 403

    idor_complete = client.post(
        f"/api/finance/gig-shifts/{shift_data['id']}/complete",
        headers=stranger_headers,
        json={"earned_amount": 500000},
    )
    assert idor_complete.status_code == 403

    idor_del = client.delete(
        f"/api/finance/gig-shifts/{shift_data['id']}",
        headers=stranger_headers,
    )
    assert idor_del.status_code == 403
