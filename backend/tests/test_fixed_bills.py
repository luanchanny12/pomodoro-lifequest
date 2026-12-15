import datetime

from fastapi.testclient import TestClient

from app.main import app
from app.routers.focus.common import vn_today
from tests.test_telegram_ai_chat import tg_ai_user  # noqa: F401  (reuse fixture)

client = TestClient(app)


def test_monthly_fixed_bills_reserve_pay_and_next_cycle(tg_ai_user):
    headers = tg_ai_user["headers"]
    today = vn_today()
    cur_ym = today.strftime("%Y-%m")

    jars = client.get("/api/finance/jars", headers=headers).json()
    living_id = next(j["id"] for j in jars if j["jar_type"] == "LIVING")
    client.put(f"/api/finance/jars/{living_id}", headers=headers, json={"current_balance": 0})
    client.post("/api/finance/income", headers=headers, json={"amount": 300000, "jar_id": living_id, "description": "nap"})

    # Goi AI han ngay 1, thang nay da dong -> ky tiep theo la thang sau
    r = client.post(
        "/api/finance/fixed-bills",
        headers=headers,
        json={"title": "Gói AI", "monthly_amount": 135000, "due_day": 1, "is_paid_this_month": True},
    )
    assert r.status_code == 201
    bill = r.json()
    assert bill["is_paid_this_month"] is True
    assert bill["target_cycle_ym"] != cur_ym
    assert bill["next_due_date"].endswith("-01")
    bid = bill["id"]

    # Cat giu truoc cho ky sau -> tru Vi, cong ngan giu
    rr = client.post(f"/api/finance/fixed-bills/{bid}/reserve", headers=headers, json={})
    assert rr.status_code == 200
    assert rr.json()["reserved_amount"] == 135000
    cf = client.get("/api/finance/daily-cashflow", headers=headers).json()
    assert cf["living_jar_balance"] == 165000
    assert cf["fixed_bills_reserved_total"] == 135000

    # Dong ky sau: dung tien da cat, KHONG tru them tu Vi
    pay = client.post(f"/api/finance/fixed-bills/{bid}/pay", headers=headers)
    assert pay.status_code == 200
    assert pay.json()["deducted_from_wallet"] == 0
    cf2 = client.get("/api/finance/daily-cashflow", headers=headers).json()
    assert cf2["living_jar_balance"] == 165000

    # Bill chua cat, Vi thieu -> bao SHORTFALL, cho phep tu bu
    r2 = client.post(
        "/api/finance/fixed-bills",
        headers=headers,
        json={"title": "4G", "monthly_amount": 500000, "due_day": 15},
    )
    b2 = r2.json()["id"]
    bad = client.post(f"/api/finance/fixed-bills/{b2}/pay", headers=headers)
    assert bad.status_code == 400
    assert bad.json()["detail"].startswith("SHORTFALL:")
    ok = client.post(f"/api/finance/fixed-bills/{b2}/pay?allow_shortfall_sync=true", headers=headers)
    assert ok.status_code == 200
    cf3 = client.get("/api/finance/daily-cashflow", headers=headers).json()
    assert cf3["living_jar_balance"] == 0
