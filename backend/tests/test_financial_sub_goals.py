import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import FinancialSubGoal
from app.models_auth import User
from app.routers.auth import hash_password, create_access_token

client = TestClient(app)


def _ensure_test_user(uid: int, username: str):
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == username).first()
        if not user:
            pwd_hash, salt = hash_password("SubGoalTest@123")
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
        # Dọn dẹp sub-goals cũ trong test_isolated.db để test idempotent khi chạy lại nhiều lần
        db.query(FinancialSubGoal).filter(FinancialSubGoal.user_id == user.id).delete()
        db.commit()
        token = create_access_token(user.id, user.username, user.salt)
        return {"headers": {"Authorization": f"Bearer {token}"}, "user_id": user.id}
    finally:
        db.close()


@pytest.fixture
def owner_auth():
    return _ensure_test_user(711, "subgoal_owner_user")


@pytest.fixture
def other_auth():
    return _ensure_test_user(712, "subgoal_other_user")


def test_tet_jar_sub_goals_progress_and_plan_sync(owner_auth):
    """Tách Hũ 15tr thành các mục tiêu con (Máy chiếu 3.5tr, Quần áo Tết 2tr) và đồng bộ tiến độ."""
    headers = owner_auth["headers"]
    jars_res = client.get("/api/finance/jars", headers=headers)
    assert jars_res.status_code == 200
    tet_jar = next(j for j in jars_res.json() if j["jar_type"] == "TET")

    # Tạo 2 mục tiêu con đã hoàn thành từ trước
    r1 = client.post(
        f"/api/finance/jars/{tet_jar['id']}/sub-goals",
        headers=headers,
        json={
            "title": "Mua máy chiếu",
            "target_amount": 3500000,
            "is_completed": True,
            "icon": "📽️",
        },
    )
    assert r1.status_code == 201
    sg1 = r1.json()
    assert sg1["saved_amount"] == 3500000
    assert sg1["is_completed"] is True

    r2 = client.post(
        f"/api/finance/jars/{tet_jar['id']}/sub-goals",
        headers=headers,
        json={
            "title": "Mua quần áo Tết",
            "target_amount": 2000000,
            "is_completed": True,
            "icon": "👕",
        },
    )
    assert r2.status_code == 201

    # Tạo 1 mục tiêu con chưa xong
    r3 = client.post(
        f"/api/finance/jars/{tet_jar['id']}/sub-goals",
        headers=headers,
        json={
            "title": "Lì xì gia đình",
            "target_amount": 3000000,
            "is_completed": False,
            "icon": "🧧",
        },
    )
    assert r3.status_code == 201
    sg3 = r3.json()

    # Kiểm tra tổng hợp trên Hũ Tết 15tr
    updated_jars = client.get("/api/finance/jars", headers=headers).json()
    updated_tet = next(j for j in updated_jars if j["id"] == tet_jar["id"])
    assert updated_tet["sub_goals_completed_amount"] == 5500000
    assert updated_tet["sub_goals_target_total"] == 8500000
    assert updated_tet["unallocated_target_amount"] == 6500000
    assert updated_tet["effective_achieved_amount"] == 5500000
    assert updated_tet["progress_percent"] == 36.7

    # Kiểm tra đồng bộ với TetEarningPlan
    plan = client.get("/api/finance/tet-plan", headers=headers).json()
    assert plan["current_savings"] == 5500000

    # Toggle & Delete sub-goal 3
    rt = client.patch(f"/api/finance/sub-goals/{sg3['id']}/toggle", headers=headers)
    assert rt.status_code == 200 and rt.json()["is_completed"] is True
    rd = client.delete(f"/api/finance/sub-goals/{sg3['id']}", headers=headers)
    assert rd.status_code == 200


def test_allocate_from_jar_and_transfer_between_jars(owner_auth):
    """Phân bổ tiền mặt từ hũ cha vào mục tiêu con và chuyển tiền giữa 2 hũ."""
    headers = owner_auth["headers"]
    jars = client.get("/api/finance/jars", headers=headers).json()
    living_jar = next(j for j in jars if j["jar_type"] == "LIVING")
    skill_jar = next(j for j in jars if j["jar_type"] == "SKILL")

    # Nạp 500k vào LIVING qua update
    u_res = client.put(
        f"/api/finance/jars/{living_jar['id']}",
        headers=headers,
        json={"current_balance": 500000},
    )
    assert u_res.status_code == 200

    # Tạo sub-goal trong LIVING
    sg_res = client.post(
        f"/api/finance/jars/{living_jar['id']}/sub-goals",
        headers=headers,
        json={"title": "Đổi mũ bảo hiểm", "target_amount": 300000, "is_completed": False},
    )
    assert sg_res.status_code == 201
    sg_id = sg_res.json()["id"]

    # Phân bổ vượt quá số dư -> chặn 400
    fail_alloc = client.post(
        f"/api/finance/sub-goals/{sg_id}/allocate",
        headers=headers,
        json={"amount": 600000},
    )
    assert fail_alloc.status_code == 400

    # Phân bổ hợp lệ 300k -> hoàn thành sub-goal và bảo toàn tổng
    ok_alloc = client.post(
        f"/api/finance/sub-goals/{sg_id}/allocate",
        headers=headers,
        json={"amount": 300000},
    )
    assert ok_alloc.status_code == 200
    jar_after = ok_alloc.json()
    assert jar_after["current_balance"] == 200000
    assert jar_after["effective_achieved_amount"] == 500000
    target_sg = next(s for s in jar_after["sub_goals"] if s["id"] == sg_id)
    assert target_sg["is_completed"] is True

    # Chuyển 100k còn lại từ LIVING sang SKILL
    tr_res = client.post(
        "/api/finance/jars/transfer",
        headers=headers,
        json={"from_jar_id": living_jar["id"], "to_jar_id": skill_jar["id"], "amount": 100000},
    )
    assert tr_res.status_code == 200
    assert tr_res.json()["from_jar"]["current_balance"] == 100000
    assert tr_res.json()["to_jar"]["current_balance"] >= 100000


def test_sub_goal_idor_protection(owner_auth, other_auth):
    """Chặn người dùng khác sửa/xóa mục tiêu con của tài khoản khác."""
    jars = client.get("/api/finance/jars", headers=owner_auth["headers"]).json()
    jar_id = jars[0]["id"]
    sg = client.post(
        f"/api/finance/jars/{jar_id}/sub-goals",
        headers=owner_auth["headers"],
        json={"title": "Mục tiêu riêng", "target_amount": 500000},
    ).json()

    r_get = client.get(f"/api/finance/jars/{jar_id}/sub-goals", headers=other_auth["headers"])
    assert r_get.status_code == 403

    r_toggle = client.patch(f"/api/finance/sub-goals/{sg['id']}/toggle", headers=other_auth["headers"])
    assert r_toggle.status_code == 403

    r_del = client.delete(f"/api/finance/sub-goals/{sg['id']}", headers=other_auth["headers"])
    assert r_del.status_code == 403


def test_custom_big_goal_sub_goal_move_and_daily_cashflow(owner_auth, other_auth):
    """Tạo mục tiêu lớn (Piano), tách & chuyển mục tiêu con giữa các hũ, và kiểm tra Thu-Chi hằng ngày."""
    headers = owner_auth["headers"]
    jars_res = client.get("/api/finance/jars", headers=headers)
    assert jars_res.status_code == 200
    tet_jar = next(j for j in jars_res.json() if j["jar_type"] == "TET")

    # 1. Tạo mục tiêu lớn mới: Góp tiền mua Piano 10tr
    piano_res = client.post(
        "/api/finance/jars",
        headers=headers,
        json={
            "name": "Góp tiền mua Piano",
            "jar_type": "CUSTOM",
            "target_amount": 10000000,
            "current_balance": 0,
            "icon": "🎹",
        },
    )
    assert piano_res.status_code == 200
    piano_jar = piano_res.json()

    # 2. Tách mục tiêu con vào hũ Piano rồi thử chuyển sang hũ TET bằng PUT jar_id
    sg_res = client.post(
        f"/api/finance/jars/{piano_jar['id']}/sub-goals",
        headers=headers,
        json={"title": "Tiết kiệm đợt 1 mua đàn", "target_amount": 3500000, "icon": "🎹"},
    )
    assert sg_res.status_code == 201
    sg_id = sg_res.json()["id"]

    move_res = client.put(
        f"/api/finance/sub-goals/{sg_id}",
        headers=headers,
        json={"jar_id": tet_jar["id"]},
    )
    assert move_res.status_code == 200
    assert move_res.json()["jar_id"] == tet_jar["id"]

    # Chặn chuyển sub-goal sang hũ của người dùng khác (403)
    other_jars = client.get("/api/finance/jars", headers=other_auth["headers"]).json()
    cross_move = client.put(
        f"/api/finance/sub-goals/{sg_id}",
        headers=headers,
        json={"jar_id": other_jars[0]["id"]},
    )
    assert cross_move.status_code == 403

    # 3. Ghi Thu Nhập (300k) & Chi Tiêu hằng ngày (allow_negative=True dù hũ LIVING <= 0)
    living_jar = next(j for j in jars_res.json() if j["jar_type"] == "LIVING")
    client.put(
        f"/api/finance/jars/{living_jar['id']}",
        headers=headers,
        json={"current_balance": 0},
    )

    # Chi tiêu allow_negative=True trên hũ LIVING đang 0đ -> thành công
    exp_res = client.post(
        "/api/finance/expense",
        headers=headers,
        json={
            "jar_id": living_jar["id"],
            "amount": 55000,
            "category": "an_uong",
            "description": "Cơm trưa + trà đá",
            "allow_negative": True,
        },
    )
    assert exp_res.status_code == 200
    assert exp_res.json()["jar"]["current_balance"] == -55000

    # Ghi Thu Nhập 300k qua /api/finance/income
    inc_res = client.post(
        "/api/finance/income",
        headers=headers,
        json={
            "jar_id": living_jar["id"],
            "amount": 300000,
            "category": "thu_nhap",
            "description": "Chạy xe buổi trưa",
        },
    )
    assert inc_res.status_code == 200
    assert inc_res.json()["jar"]["current_balance"] == 245000

    # Kiểm tra tổng hợp GET /api/finance/daily-cashflow
    cf_res = client.get("/api/finance/daily-cashflow", headers=headers)
    assert cf_res.status_code == 200
    cf = cf_res.json()
    assert cf["today_income"] >= 300000
    assert cf["today_expense"] >= 55000
    assert cf["today_net"] == cf["today_income"] - cf["today_expense"]
    descs = [t["description"] for t in cf["transactions"]]
    assert "Chạy xe buổi trưa" in descs
    assert "Cơm trưa + trà đá" in descs
