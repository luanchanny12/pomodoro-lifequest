import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.database import SessionLocal
from app.models import FinancialJar, FinancialSubGoal, JarTransaction
from app.models_auth import User
from app.routers.auth import create_access_token, hash_password

client = TestClient(app)


@pytest.fixture
def wallet_test_users():
    db = SessionLocal()
    try:
        u1 = db.query(User).filter(User.username == "wallet_ledger_u1").first()
        if not u1:
            ph, salt = hash_password("Wallet@123")
            u1 = User(
                username="wallet_ledger_u1",
                display_name="Luân Ví Test",
                password_hash=ph,
                salt=salt,
                is_active=True,
            )
            db.add(u1)
            db.commit()
            db.refresh(u1)

        u2 = db.query(User).filter(User.username == "wallet_ledger_u2").first()
        if not u2:
            ph2, salt2 = hash_password("Wallet@123")
            u2 = User(
                username="wallet_ledger_u2",
                display_name="Người Lạ Test",
                password_hash=ph2,
                salt=salt2,
                is_active=True,
            )
            db.add(u2)
            db.commit()
            db.refresh(u2)

        db.query(JarTransaction).filter(JarTransaction.user_id.in_([u1.id, u2.id])).delete(synchronize_session=False)
        db.query(FinancialSubGoal).filter(FinancialSubGoal.user_id.in_([u1.id, u2.id])).delete(synchronize_session=False)
        db.query(FinancialJar).filter(FinancialJar.user_id.in_([u1.id, u2.id])).delete(synchronize_session=False)
        db.commit()

        h1 = {"Authorization": f"Bearer {create_access_token(u1.id, u1.username, u1.salt)}"}
        h2 = {"Authorization": f"Bearer {create_access_token(u2.id, u2.username, u2.salt)}"}
        return {"u1_headers": h1, "u2_headers": h2}
    finally:
        db.close()


def test_wallet_running_balance_equation_categories_and_edit_delete_tx(wallet_test_users):
    """
    Xác minh trọn vẹn Sổ Ví Dòng Tiền kiểu Ngân Hàng:
    1. Khớp số dư đầu ngày 920,000đ -> Chi 100k Uống nước (Ví còn 820k) -> Chi 50k Hộp cóc (Ví còn 770k).
    2. Phương trình dòng tiền: opening_balance + income - expense - allocated + balance_adjustment == closing_balance.
    3. Sửa khoản chi 50k thành 30k -> Ví tự cộng bù +20k lên 790,000đ.
    4. Xóa khoản chi 100k ghi nhầm -> Ví tự hoàn lại +100k lên 890,000đ; người khác (IDOR) bị chặn 403.
    """
    h1 = wallet_test_users["u1_headers"]
    h2 = wallet_test_users["u2_headers"]

    # 1. Đặt số tiền hiện có ban đầu = 920,000đ
    sync_res = client.post(
        "/api/finance/wallet/sync-balance",
        headers=h1,
        json={"actual_balance": 920000, "note": "Tiền mặt + TK đầu ngày"},
    )
    assert sync_res.status_code == 200
    assert sync_res.json()["living_jar_balance"] == 920000

    # 2. Chi 100k ăn uống & 50k xăng xe
    exp1 = client.post(
        "/api/finance/expense",
        headers=h1,
        json={"amount": 100000, "category": "an_uong", "description": "Uống nước", "allow_negative": True},
    )
    assert exp1.status_code == 200
    tx1_id = exp1.json()["transaction"]["id"]

    exp2 = client.post(
        "/api/finance/expense",
        headers=h1,
        json={"amount": 50000, "category": "xang_xe", "description": "Đổ xăng", "allow_negative": True},
    )
    assert exp2.status_code == 200
    tx2_id = exp2.json()["transaction"]["id"]

    # 3. Kiểm tra sao kê Sổ Ví (mới nhất ở đầu: tx2 Ví còn 770k, tx1 Ví còn 820k)
    cf = client.get("/api/finance/daily-cashflow?period=day", headers=h1).json()
    assert cf["living_jar_balance"] == 770000
    assert cf["today_expense"] == 150000
    assert len(cf["category_breakdown"]) == 2
    assert cf["category_breakdown"][0]["category"] == "an_uong"
    assert cf["category_breakdown"][0]["amount"] == 100000

    tx2_row = next(t for t in cf["transactions"] if t["id"] == tx2_id)
    tx1_row = next(t for t in cf["transactions"] if t["id"] == tx1_id)
    assert tx2_row["balance_after"] == 770000
    assert tx1_row["balance_after"] == 820000

    # Kiểm tra phương trình cân bằng sổ cái 100%
    lhs = (
        cf["opening_balance"]
        + cf["today_income"]
        - cf["today_expense"]
        - cf["allocated_to_savings"]
        + cf["balance_adjustment"]
    )
    assert lhs == cf["closing_balance"] == 770000

    # 4. Chặn người dùng khác xóa hoặc sửa giao dịch (IDOR 403)
    forbidden_del = client.delete(f"/api/finance/transactions/{tx1_id}", headers=h2)
    assert forbidden_del.status_code == 403

    # 5. Sửa khoản đổ xăng 50k thành 30k -> Ví tăng từ 770k lên 790k
    upd_res = client.put(
        f"/api/finance/transactions/{tx2_id}",
        headers=h1,
        json={"amount": 30000, "description": "Đổ xăng RON95"},
    )
    assert upd_res.status_code == 200
    cf_after_edit = client.get("/api/finance/daily-cashflow?period=week", headers=h1).json()
    assert cf_after_edit["living_jar_balance"] == 790000

    # 6. Xóa khoản 100k ghi nhầm -> Ví hoàn lại +100k thành 890k
    del_res = client.delete(f"/api/finance/transactions/{tx1_id}", headers=h1)
    assert del_res.status_code == 200
    assert del_res.json()["restored_jar_balance"] == 890000
