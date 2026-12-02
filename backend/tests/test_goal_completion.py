from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app.models_auth import User
from app.routers.auth import hash_password, create_access_token

client = TestClient(app)


def test_manual_goal_completion_without_full_hours():
    """Cho phép bấm hoàn thành mục tiêu lớn (VD: thi tiếng anh 3) kể cả khi current_hours < target_hours."""
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == "goal_toggle_user").first()
        if not user:
            pwd_hash, salt = hash_password("GoalToggle@123")
            user = User(
                username="goal_toggle_user",
                display_name="Goal Toggle User",
                password_hash=pwd_hash,
                salt=salt,
                is_active=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        token = create_access_token(user.id, user.username, user.salt)
        headers = {"Authorization": f"Bearer {token}"}
    finally:
        db.close()

    # Tạo mục tiêu 100h, hiện 0h
    r_create = client.post(
        "/api/focus/goals",
        headers=headers,
        json={"title": "thi tiếng anh 3", "target_hours": 100, "current_hours": 0},
    )
    assert r_create.status_code in (200, 201)
    gid = r_create.json()["id"]
    assert r_create.json()["is_completed"] is False

    # Bấm hoàn thành mục tiêu
    r_done = client.put(
        f"/api/focus/goals/{gid}",
        headers=headers,
        json={"is_completed": True},
    )
    assert r_done.status_code == 200
    data_done = r_done.json()
    assert data_done["is_completed"] is True
    assert data_done["completed_at"] is not None

    # Lấy lại danh sách (kể cả qua _reconcile_parent_goals) vẫn giữ nguyên is_completed = True
    r_list = client.get("/api/focus/goals", headers=headers)
    assert r_list.status_code == 200
    found = next(g for g in r_list.json() if g["id"] == gid)
    assert found["is_completed"] is True

    # Bấm mở lại mục tiêu
    r_reopen = client.put(
        f"/api/focus/goals/{gid}",
        headers=headers,
        json={"is_completed": False},
    )
    assert r_reopen.status_code == 200
    assert r_reopen.json()["is_completed"] is False
    assert r_reopen.json()["completed_at"] is None

    # Clean up
    client.delete(f"/api/focus/goals/{gid}", headers=headers)
