import calendar
import logging
import datetime
from typing import List, Optional, Dict, Any

logger = logging.getLogger(__name__)
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func, desc

from app.database import get_db
from app.models import (
    FinancialJar,
    FinancialSubGoal,
    JarTransaction,
    MonthlyFixedBill,
    TetEarningPlan,
    GigShiftPlan,
    SchoolClassSchedule,
    SchoolClassAttendance,
)
from app.schemas import (
    FinancialJarCreate,
    FinancialJarUpdate,
    FinancialJarResponse,
    FinancialSubGoalCreate,
    FinancialSubGoalUpdate,
    FinancialSubGoalAllocateRequest,
    FinancialSubGoalResponse,
    JarTransferRequest,
    JarTransactionCreate,
    JarTransactionUpdateRequest,
    WalletBalanceSyncRequest,
    CashflowCategoryStat,
    MonthlyFixedBillCreate,
    MonthlyFixedBillUpdate,
    MonthlyFixedBillReserveRequest,
    MonthlyFixedBillResponse,
    DailyIncomeRequest,
    JarTransactionResponse,
    DailyCashflowResponse,
    GigDepositRequest,
    GigDepositResponse,
    GigShiftPlanCreate,
    GigShiftPlanUpdate,
    GigShiftCompleteRequest,
    GigShiftSettleExpenseRequest,
    GigShiftPlanResponse,
    JarTemplateApplyRequest,
    TetEarningPlanUpdate,
    TetEarningPlanResponse,
    SchoolScheduleItemCreate,
    SchoolScheduleItemUpdate,
    SchoolScheduleItemResponse,
    SchoolAttendanceToggleRequest,
    SchoolAttendanceItemResponse,
    SchoolAttendanceSummaryResponse,
    SchoolPasteImportRequest,
    DualCoachAdviceResponse,
    PhenikaaSyncStatusResponse,
    PhenikaaSyncConfigRequest,
    PhenikaaSyncTriggerResponse,
)
from app.models_auth import User
from app.routers.auth import get_current_user_optional
from app.routers.focus.common import (
    _get_real_user,
    _verify_resource_ownership,
    vn_today,
    vn_now,
)

router = APIRouter()

JAR_TEMPLATES = {
    "tet_gig": [
        {
            "name": "Hũ Tiêu Tết",
            "jar_type": "TET",
            "target_amount": 15000000.0,
            "current_balance": 0.0,
            "icon": "🧧",
            "color": "#EF4444",
            "note": "Quỹ mua sắm, mừng tuổi & đón Tết Nguyên Đán sung túc.",
        },
        {
            "name": "Hũ Sinh Hoạt Hàng Ngày",
            "jar_type": "LIVING",
            "target_amount": 5000000.0,
            "current_balance": 0.0,
            "icon": "🍲",
            "color": "#F59E0B",
            "note": "Tiền đổ xăng, ăn trưa, cà phê và chi tiêu sinh hoạt hàng ngày.",
        },
        {
            "name": "Hũ Phát Triển Kỹ Năng",
            "jar_type": "SKILL",
            "target_amount": 3000000.0,
            "current_balance": 0.0,
            "icon": "💻",
            "color": "#8B5CF6",
            "note": "Quỹ học tập, sách chuyên ngành và nâng cao kỹ năng.",
        },
        {
            "name": "Hũ Dự Phòng Khẩn Cấp",
            "jar_type": "EMERGENCY",
            "target_amount": 5000000.0,
            "current_balance": 0.0,
            "icon": "🛡️",
            "color": "#10B981",
            "note": "Quỹ phòng thân an toàn cho xe cộ, sức khỏe và việc đột xuất.",
        },
    ],
    "six_jars": [
        {
            "name": "Chi Tiêu Thiết Yếu (NEC - 55%)",
            "jar_type": "LIVING",
            "target_amount": 5000000.0,
            "current_balance": 0.0,
            "icon": "🏠",
            "color": "#3B82F6",
            "note": "Ăn uống, thuê nhà, điện nước, xăng xe và sinh hoạt cơ bản.",
        },
        {
            "name": "Tiết Kiệm Dài Hạn (LTSS - 10%)",
            "jar_type": "TET",
            "target_amount": 10000000.0,
            "current_balance": 0.0,
            "icon": "💎",
            "color": "#10B981",
            "note": "Mua sắm mục tiêu lớn, xe mới, máy tính, quỹ lớn tương lai.",
        },
        {
            "name": "Giáo Dục & Kỹ Năng (EDU - 10%)",
            "jar_type": "SKILL",
            "target_amount": 3000000.0,
            "current_balance": 0.0,
            "icon": "📚",
            "color": "#8B5CF6",
            "note": "Khóa học, sách vở, chứng chỉ, phát triển bản thân.",
        },
        {
            "name": "Hưởng Thụ Bản Thân (PLAY - 10%)",
            "jar_type": "CUSTOM",
            "target_amount": 2000000.0,
            "current_balance": 0.0,
            "icon": "🎉",
            "color": "#EC4899",
            "note": "Tự thưởng, xem phim, du lịch, trải nghiệm cuộc sống.",
        },
        {
            "name": "Tự Do Tài Chính (FFA - 10%)",
            "jar_type": "EMERGENCY",
            "target_amount": 10000000.0,
            "current_balance": 0.0,
            "icon": "📈",
            "color": "#F59E0B",
            "note": "Đầu tư, sinh lời, tạo dòng tiền thụ động.",
        },
        {
            "name": "Cho Đi & Giúp Đỡ (GIVE - 5%)",
            "jar_type": "CUSTOM",
            "target_amount": 1000000.0,
            "current_balance": 0.0,
            "icon": "❤️",
            "color": "#EF4444",
            "note": "Quà tặng gia đình, người thân, từ thiện và giúp đỡ người khó khăn.",
        },
    ],
    "simple_three": [
        {
            "name": "Hũ Sinh Hoạt Thiết Yếu",
            "jar_type": "LIVING",
            "target_amount": 4000000.0,
            "current_balance": 0.0,
            "icon": "🍲",
            "color": "#F59E0B",
            "note": "Chi tiêu ăn uống, xăng xe, nhà trọ.",
        },
        {
            "name": "Hũ Mục Tiêu Lớn",
            "jar_type": "TET",
            "target_amount": 10000000.0,
            "current_balance": 0.0,
            "icon": "🎯",
            "color": "#3B82F6",
            "note": "Tích lũy mua sắm, đón Tết hoặc mục tiêu riêng.",
        },
        {
            "name": "Hũ Dự Phòng Khẩn Cấp",
            "jar_type": "EMERGENCY",
            "target_amount": 3000000.0,
            "current_balance": 0.0,
            "icon": "🛡️",
            "color": "#10B981",
            "note": "Quỹ phòng ngừa ốm đau, sự cố xe cộ.",
        },
    ],
}

DEFAULT_JARS_SEED = JAR_TEMPLATES["tet_gig"]

DAY_NAME_MAP = {
    2: "Thứ 2",
    3: "Thứ 3",
    4: "Thứ 4",
    5: "Thứ 5",
    6: "Thứ 6",
    7: "Thứ 7",
    8: "Chủ Nhật",
}


def _get_or_create_default_jars(db: Session, user_id: Optional[int]) -> List[FinancialJar]:
    query = db.query(FinancialJar).options(joinedload(FinancialJar.sub_goals))
    if user_id:
        query = query.filter(FinancialJar.user_id == user_id)
    else:
        query = query.filter(FinancialJar.user_id.is_(None))
    jars = query.order_by(FinancialJar.id.asc()).all()

    if not jars:
        created_jars = []
        for seed in DEFAULT_JARS_SEED:
            jar = FinancialJar(
                user_id=user_id,
                name=seed["name"],
                jar_type=seed["jar_type"],
                target_amount=seed["target_amount"],
                current_balance=seed["current_balance"],
                icon=seed["icon"],
                color=seed["color"],
                note=seed["note"],
            )
            db.add(jar)
            created_jars.append(jar)
        db.commit()
        for j in created_jars:
            db.refresh(j)
        return created_jars
    return jars


def _get_or_create_tet_plan(db: Session, user_id: Optional[int]) -> TetEarningPlan:
    query = db.query(TetEarningPlan)
    if user_id:
        query = query.filter(TetEarningPlan.user_id == user_id)
    else:
        query = query.filter(TetEarningPlan.user_id.is_(None))
    plan = query.first()

    if not plan:
        is_luan = (user_id == 10)
        plan = TetEarningPlan(
            user_id=user_id,
            plan_name="Kế Hoạch Đón Tết" if is_luan else "Kế Hoạch Tài Chính",
            tet_target_amount=15000000.0 if is_luan else 10000000.0,
            tet_date=datetime.date(2027, 2, 6),  # Mùng 1 Tết Đinh Mùi
            shift_enabled=False,
            shift_name="Ca chạy xe" if is_luan else "Ca kiếm tiền",
            daily_shift_start="10:00",
            daily_shift_end="14:00",
            home_arrival_time="15:00",
            primary_skill_focus="Lập trình Web Fullstack & Tiếng Anh" if is_luan else None,
            default_tet_split_percent=60.0,
            default_living_split_percent=40.0,
            is_active=True,
            note="Kỷ luật giờ giấc và quản lý tài chính cá nhân.",
        )
        db.add(plan)
        db.commit()
        db.refresh(plan)
    return plan


def _format_sub_goal_response(sg: FinancialSubGoal) -> FinancialSubGoalResponse:
    target = round(float(sg.target_amount or 0), 0)
    saved = round(float(sg.saved_amount or 0), 0)
    if sg.is_completed and target > 0 and saved < target:
        saved = target
    pct = 100.0 if sg.is_completed else (
        round(min(100.0, max(0.0, (saved / target) * 100.0)), 1) if target > 0 else 0.0
    )
    return FinancialSubGoalResponse(
        id=sg.id,
        jar_id=sg.jar_id,
        user_id=sg.user_id,
        title=sg.title,
        target_amount=target,
        saved_amount=saved,
        icon=sg.icon or "🎯",
        note=sg.note,
        is_completed=bool(sg.is_completed),
        completed_at=sg.completed_at,
        order_index=sg.order_index or 0,
        progress_percent=pct,
        created_at=sg.created_at,
        updated_at=sg.updated_at,
    )


def _format_jar_response(jar: FinancialJar) -> FinancialJarResponse:
    raw_subs = list(getattr(jar, "sub_goals", None) or [])
    sub_goals = [_format_sub_goal_response(sg) for sg in raw_subs]
    sub_target_total = round(sum(sg.target_amount for sg in sub_goals), 0)
    sub_completed_total = round(sum(sg.saved_amount for sg in sub_goals), 0)
    cash_balance = round(float(jar.current_balance or 0), 0)
    effective_achieved = round(max(0.0, cash_balance) + sub_completed_total, 0)
    target_val = round(float(jar.target_amount or 0), 0)
    unallocated_target = round(max(0.0, target_val - sub_target_total), 0)

    pct = 0.0
    if target_val > 0:
        pct = round(min(100.0, max(0.0, (effective_achieved / target_val) * 100.0)), 1)
    return FinancialJarResponse(
        id=jar.id,
        user_id=jar.user_id,
        name=jar.name,
        jar_type=jar.jar_type,
        target_amount=target_val,
        current_balance=cash_balance,
        icon=jar.icon,
        color=jar.color,
        note=jar.note,
        progress_percent=pct,
        sub_goals=sub_goals,
        sub_goals_target_total=sub_target_total,
        sub_goals_completed_amount=sub_completed_total,
        unallocated_target_amount=unallocated_target,
        effective_achieved_amount=effective_achieved,
        created_at=jar.created_at,
        updated_at=jar.updated_at,
    )


def _format_plan_response(plan: TetEarningPlan, db: Session, user_id: Optional[int]) -> TetEarningPlanResponse:
    tet_jar = (
        db.query(FinancialJar)
        .options(joinedload(FinancialJar.sub_goals))
        .filter(
            FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None),
            FinancialJar.jar_type == "TET",
        )
        .first()
    )
    current_savings = _format_jar_response(tet_jar).effective_achieved_amount if tet_jar else 0.0

    today = vn_today()
    tet_date = plan.tet_date or datetime.date(2027, 2, 6)
    days_left = max(1, (tet_date - today).days)
    target = float(plan.tet_target_amount or 15000000.0)
    needed = max(0.0, target - current_savings)
    daily_target_needed = round(needed / float(days_left), 0)

    # Tính thu nhập kiếm được hôm nay
    tx_query = db.query(func.coalesce(func.sum(JarTransaction.amount), 0.0)).filter(
        JarTransaction.user_id == user_id if user_id else JarTransaction.user_id.is_(None),
        JarTransaction.transaction_type.in_(["INCOME_GIG", "INCOME"]),
        func.date(JarTransaction.transaction_time) == today,
    )
    today_earned = round(float(tx_query.scalar() or 0.0), 0)
    is_target_met_today = today_earned >= daily_target_needed

    return TetEarningPlanResponse(
        id=plan.id,
        plan_name=getattr(plan, "plan_name", None) or "Kế Hoạch Tài Chính",
        tet_target_amount=round(target, 0),
        current_savings=current_savings,
        tet_date=tet_date.isoformat() if tet_date else None,
        days_remaining=days_left,
        daily_target_needed=daily_target_needed,
        shift_enabled=bool(getattr(plan, "shift_enabled", False)),
        shift_name=getattr(plan, "shift_name", None) or "Ca kiếm tiền",
        daily_shift_start=plan.daily_shift_start or "10:00",
        daily_shift_end=plan.daily_shift_end or "14:00",
        home_arrival_time=plan.home_arrival_time or "15:00",
        primary_skill_focus=getattr(plan, "primary_skill_focus", None),
        today_earned=today_earned,
        is_target_met_today=is_target_met_today,
        is_active=bool(plan.is_active),
        note=plan.note,
    )


# --- 1. JARS CRUD ENDPOINTS ---

@router.get("/jars", response_model=List[FinancialJarResponse])
def get_user_jars(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Lấy danh sách các hũ tài chính của người dùng. Nếu chưa có, trả về danh sách rỗng để chọn mẫu."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None
    jars = _get_or_create_default_jars(db, user_id)
    return [_format_jar_response(j) for j in jars]


@router.post("/jars/apply-template", response_model=List[FinancialJarResponse])
def apply_jar_template(
    payload: JarTemplateApplyRequest,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Áp dụng bộ mẫu hũ tài chính (tet_gig, six_jars, simple_three, empty)."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None
    template_key = payload.template_type or "simple_three"

    if template_key not in JAR_TEMPLATES and template_key != "empty":
        template_key = "simple_three"

    # Xóa các hũ hiện có của người dùng
    existing_jars = db.query(FinancialJar).filter(
        FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None)
    ).all()
    for ej in existing_jars:
        db.delete(ej)
    db.commit()

    created_jars = []
    if template_key in JAR_TEMPLATES:
        for seed in JAR_TEMPLATES[template_key]:
            j = FinancialJar(
                user_id=user_id,
                name=seed["name"],
                jar_type=seed["jar_type"],
                target_amount=seed["target_amount"],
                current_balance=0.0,
                icon=seed["icon"],
                color=seed["color"],
                note=seed["note"],
            )
            db.add(j)
            created_jars.append(j)
        db.commit()
        for cj in created_jars:
            db.refresh(cj)

    # Nếu chọn mẫu tet_gig, tự động bật ca kiếm tiền
    if template_key == "tet_gig":
        plan = _get_or_create_tet_plan(db, user_id)
        plan.shift_enabled = True
        plan.shift_name = "Ca chạy xe"
        db.commit()

    return [_format_jar_response(j) for j in created_jars]


@router.post("/jars", response_model=FinancialJarResponse)
def create_custom_jar(
    payload: FinancialJarCreate,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Tạo thêm một hũ tài chính tùy chỉnh mới."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    jar = FinancialJar(
        user_id=user_id,
        name=payload.name.strip(),
        jar_type=payload.jar_type or "CUSTOM",
        target_amount=max(0.0, payload.target_amount or 0.0),
        current_balance=max(0.0, payload.current_balance or 0.0),
        icon=payload.icon or "🏺",
        color=payload.color or "#3B82F6",
        note=payload.note,
    )
    db.add(jar)
    db.commit()
    db.refresh(jar)

    # Nếu có số dư khởi tạo > 0, tạo một giao dịch INITIAL
    if jar.current_balance > 0:
        tx = JarTransaction(
            jar_id=jar.id,
            user_id=user_id,
            amount=jar.current_balance,
            transaction_type="INITIAL",
            category="khoi_tao",
            description=f"Số dư ban đầu khi mở {jar.name}",
            transaction_time=vn_now(),
        )
        db.add(tx)
        db.commit()

    return _format_jar_response(jar)


@router.put("/jars/{jar_id}", response_model=FinancialJarResponse)
def update_jar(
    jar_id: int,
    payload: FinancialJarUpdate,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Cập nhật thông tin hũ tài chính (mục tiêu, số dư, tên, biểu tượng)."""
    jar = db.query(FinancialJar).filter(FinancialJar.id == jar_id).first()
    if not jar:
        raise HTTPException(status_code=404, detail="Không tìm thấy hũ tài chính!")
    _verify_resource_ownership(jar, user)

    if payload.name is not None:
        clean_name = payload.name.strip()
        if not clean_name:
            raise HTTPException(status_code=400, detail="Tên hũ tài chính không được để trống!")
        if len(clean_name) > 100:
            raise HTTPException(status_code=400, detail="Tên hũ tài chính không được vượt quá 100 ký tự!")
        jar.name = clean_name
    if payload.target_amount is not None:
        if payload.target_amount < 0:
            raise HTTPException(status_code=400, detail="Mục tiêu tích lũy không được là số âm!")
        jar.target_amount = float(payload.target_amount)
    if payload.current_balance is not None:
        if payload.current_balance < 0:
            raise HTTPException(status_code=400, detail="Số dư hũ không được là số âm!")
        jar.current_balance = float(payload.current_balance)
    if payload.icon is not None:
        jar.icon = payload.icon
    if payload.color is not None:
        jar.color = payload.color
    if payload.note is not None:
        jar.note = payload.note
    jar.updated_at = vn_now()

    db.commit()
    db.refresh(jar)
    return _format_jar_response(jar)


@router.delete("/jars/{jar_id}")
def delete_jar(
    jar_id: int,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Xóa hũ tài chính tùy chỉnh (không cho phép xóa hũ Tết hoặc hũ Sinh Hoạt chính)."""
    jar = db.query(FinancialJar).filter(FinancialJar.id == jar_id).first()
    if not jar:
        raise HTTPException(status_code=404, detail="Không tìm thấy hũ tài chính!")
    _verify_resource_ownership(jar, user)

    if jar.jar_type in ["TET", "LIVING"]:
        raise HTTPException(
            status_code=400,
            detail="Không thể xóa Hũ Tiêu Tết hoặc Hũ Sinh Hoạt chính vì đây là hũ trụ cột của hệ thống!"
        )

    db.delete(jar)
    db.commit()
    return {"status": "success", "message": f"Đã xóa hũ {jar.name} thành công."}


# --- 1B. SUB-GOALS (MỤC TIÊU CON TRONG HŨ) & JAR TRANSFER ---

def _validate_positive_money(amount: float, label: str = "Số tiền") -> float:
    val = round(float(amount or 0), 0)
    if val <= 0:
        raise HTTPException(status_code=400, detail=f"{label} phải lớn hơn 0đ!")
    if val > 500_000_000:
        raise HTTPException(status_code=400, detail=f"{label} một lần không được vượt quá 500.000.000đ!")
    return val


@router.get("/jars/{jar_id}/sub-goals", response_model=List[FinancialSubGoalResponse])
def list_jar_sub_goals(
    jar_id: int,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Lấy danh sách mục tiêu con của một hũ tài chính."""
    jar = db.query(FinancialJar).options(joinedload(FinancialJar.sub_goals)).filter(FinancialJar.id == jar_id).first()
    if not jar:
        raise HTTPException(status_code=404, detail="Không tìm thấy hũ tài chính!")
    _verify_resource_ownership(jar, user)
    return [_format_sub_goal_response(sg) for sg in (jar.sub_goals or [])]


@router.post("/jars/{jar_id}/sub-goals", response_model=FinancialSubGoalResponse, status_code=201)
def create_jar_sub_goal(
    jar_id: int,
    payload: FinancialSubGoalCreate,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Tạo một mục tiêu con mới (VD: Mua máy chiếu 3.5tr, Quần áo Tết 2tr) bên trong hũ cha."""
    jar = db.query(FinancialJar).filter(FinancialJar.id == jar_id).first()
    if not jar:
        raise HTTPException(status_code=404, detail="Không tìm thấy hũ tài chính!")
    _verify_resource_ownership(jar, user)

    clean_title = (payload.title or "").strip()
    if not clean_title:
        raise HTTPException(status_code=400, detail="Tên mục tiêu con không được để trống!")
    if len(clean_title) > 120:
        raise HTTPException(status_code=400, detail="Tên mục tiêu con không được vượt quá 120 ký tự!")

    target = _validate_positive_money(payload.target_amount, "Số tiền mục tiêu con")
    saved = max(0.0, round(float(payload.saved_amount or 0), 0))
    is_done = bool(payload.is_completed)
    now = vn_now()

    if is_done and saved < target:
        saved = target
    elif not is_done and target > 0 and saved >= target:
        is_done = True

    max_order = (
        db.query(func.coalesce(func.max(FinancialSubGoal.order_index), -1))
        .filter(FinancialSubGoal.jar_id == jar.id)
        .scalar()
    )

    sg = FinancialSubGoal(
        jar_id=jar.id,
        user_id=jar.user_id,
        title=clean_title,
        target_amount=target,
        saved_amount=saved,
        icon=(payload.icon or "🎯").strip() or "🎯",
        note=payload.note.strip() if payload.note else None,
        is_completed=is_done,
        completed_at=now if is_done else None,
        order_index=int(max_order) + 1,
        created_at=now,
        updated_at=now,
    )
    db.add(sg)
    db.commit()
    db.refresh(sg)
    return _format_sub_goal_response(sg)


@router.put("/sub-goals/{sub_goal_id}", response_model=FinancialSubGoalResponse)
def update_sub_goal(
    sub_goal_id: int,
    payload: FinancialSubGoalUpdate,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Cập nhật thông tin mục tiêu con."""
    sg = db.query(FinancialSubGoal).filter(FinancialSubGoal.id == sub_goal_id).first()
    if not sg:
        raise HTTPException(status_code=404, detail="Không tìm thấy mục tiêu con!")
    _verify_resource_ownership(sg, user)

    if payload.jar_id is not None and payload.jar_id != sg.jar_id:
        target_jar = db.query(FinancialJar).filter(FinancialJar.id == payload.jar_id).first()
        if not target_jar:
            raise HTTPException(status_code=404, detail="Không tìm thấy mục tiêu lớn đích!")
        _verify_resource_ownership(target_jar, user)
        sg.jar_id = target_jar.id

    if payload.title is not None:
        clean_title = payload.title.strip()
        if not clean_title:
            raise HTTPException(status_code=400, detail="Tên mục tiêu con không được để trống!")
        sg.title = clean_title
    if payload.target_amount is not None:
        sg.target_amount = _validate_positive_money(payload.target_amount, "Số tiền mục tiêu con")
    if payload.saved_amount is not None:
        if payload.saved_amount < 0:
            raise HTTPException(status_code=400, detail="Số tiền đã tích không được là số âm!")
        sg.saved_amount = round(float(payload.saved_amount), 0)
    if payload.icon is not None:
        sg.icon = payload.icon.strip() or "🎯"
    if payload.note is not None:
        sg.note = payload.note.strip() if payload.note else None
    if payload.order_index is not None:
        sg.order_index = int(payload.order_index)
    if payload.is_completed is not None:
        sg.is_completed = bool(payload.is_completed)
        if sg.is_completed:
            sg.completed_at = sg.completed_at or vn_now()
            if sg.saved_amount < sg.target_amount:
                sg.saved_amount = sg.target_amount
        else:
            sg.completed_at = None
            if payload.saved_amount is None and sg.saved_amount == sg.target_amount:
                sg.saved_amount = 0.0

    sg.updated_at = vn_now()
    db.commit()
    db.refresh(sg)
    return _format_sub_goal_response(sg)


@router.patch("/sub-goals/{sub_goal_id}/toggle", response_model=FinancialSubGoalResponse)
def toggle_sub_goal(
    sub_goal_id: int,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Đánh dấu nhanh Hoàn thành / Chưa hoàn thành mục tiêu con."""
    sg = db.query(FinancialSubGoal).filter(FinancialSubGoal.id == sub_goal_id).first()
    if not sg:
        raise HTTPException(status_code=404, detail="Không tìm thấy mục tiêu con!")
    _verify_resource_ownership(sg, user)

    now = vn_now()
    sg.is_completed = not bool(sg.is_completed)
    if sg.is_completed:
        sg.completed_at = now
        if sg.saved_amount < sg.target_amount:
            sg.saved_amount = sg.target_amount
    else:
        sg.completed_at = None
        if sg.saved_amount >= sg.target_amount:
            sg.saved_amount = 0.0
    sg.updated_at = now

    db.commit()
    db.refresh(sg)
    return _format_sub_goal_response(sg)


@router.post("/sub-goals/{sub_goal_id}/allocate", response_model=FinancialJarResponse)
def allocate_to_sub_goal(
    sub_goal_id: int,
    payload: FinancialSubGoalAllocateRequest,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Phân bổ một khoản tiền từ số dư tiền mặt của hũ cha sang mục tiêu con."""
    sg = db.query(FinancialSubGoal).filter(FinancialSubGoal.id == sub_goal_id).first()
    if not sg:
        raise HTTPException(status_code=404, detail="Không tìm thấy mục tiêu con!")
    _verify_resource_ownership(sg, user)

    jar = db.query(FinancialJar).options(joinedload(FinancialJar.sub_goals)).filter(FinancialJar.id == sg.jar_id).first()
    if not jar:
        raise HTTPException(status_code=404, detail="Không tìm thấy hũ tài chính cha!")
    _verify_resource_ownership(jar, user)

    alloc_amount = _validate_positive_money(payload.amount, "Số tiền phân bổ")
    current_bal = round(float(jar.current_balance or 0), 0)
    if current_bal <= 0:
        raise HTTPException(
            status_code=400,
            detail=f"Hũ '{jar.name}' hiện đang có 0đ, chưa có tiền mặt khả dụng để phân bổ vào '{sg.title}'!",
        )
    if current_bal < alloc_amount:
        raise HTTPException(
            status_code=400,
            detail=f"Số dư trong '{jar.name}' chỉ còn {current_bal:,.0f}đ, không đủ phân bổ {alloc_amount:,.0f}đ!",
        )

    now = vn_now()
    jar.current_balance = round(current_bal - alloc_amount, 0)
    jar.updated_at = now
    sg.saved_amount = round(float(sg.saved_amount or 0) + alloc_amount, 0)
    if sg.target_amount > 0 and sg.saved_amount >= sg.target_amount:
        sg.is_completed = True
        sg.completed_at = sg.completed_at or now
    sg.updated_at = now

    desc_note = payload.note.strip() if payload.note else f"Phân bổ vào mục tiêu con: {sg.title}"
    tx = JarTransaction(
        jar_id=jar.id,
        user_id=jar.user_id,
        amount=-alloc_amount,
        transaction_type="SUBGOAL_ALLOCATE",
        category="muc_tieu_con",
        description=desc_note,
        transaction_time=now,
    )
    db.add(tx)
    db.commit()
    db.refresh(jar)
    return _format_jar_response(jar)


@router.delete("/sub-goals/{sub_goal_id}")
def delete_sub_goal(
    sub_goal_id: int,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Xóa một mục tiêu con khỏi hũ."""
    sg = db.query(FinancialSubGoal).filter(FinancialSubGoal.id == sub_goal_id).first()
    if not sg:
        raise HTTPException(status_code=404, detail="Không tìm thấy mục tiêu con!")
    _verify_resource_ownership(sg, user)

    title = sg.title
    db.delete(sg)
    db.commit()
    return {"status": "success", "message": f"Đã xóa mục tiêu con '{title}' thành công."}


@router.post("/jars/transfer")
def transfer_between_jars(
    payload: JarTransferRequest,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Chuyển tiền giữa hai hũ tài chính thuộc cùng người dùng."""
    if payload.from_jar_id == payload.to_jar_id:
        raise HTTPException(status_code=400, detail="Hũ nguồn và hũ đích phải khác nhau!")

    from_jar = db.query(FinancialJar).options(joinedload(FinancialJar.sub_goals)).filter(FinancialJar.id == payload.from_jar_id).first()
    to_jar = db.query(FinancialJar).options(joinedload(FinancialJar.sub_goals)).filter(FinancialJar.id == payload.to_jar_id).first()
    if not from_jar or not to_jar:
        raise HTTPException(status_code=404, detail="Không tìm thấy hũ nguồn hoặc hũ đích!")
    _verify_resource_ownership(from_jar, user)
    _verify_resource_ownership(to_jar, user)

    amount = _validate_positive_money(payload.amount, "Số tiền chuyển")
    from_bal = round(float(from_jar.current_balance or 0), 0)
    if from_bal <= 0 or from_bal < amount:
        raise HTTPException(
            status_code=400,
            detail=f"Số dư hũ '{from_jar.name}' ({from_bal:,.0f}đ) không đủ để chuyển {amount:,.0f}đ!",
        )

    now = vn_now()
    note_suffix = f" ({payload.note.strip()})" if payload.note and payload.note.strip() else ""
    from_jar.current_balance = round(from_bal - amount, 0)
    from_jar.updated_at = now
    to_jar.current_balance = round(float(to_jar.current_balance or 0) + amount, 0)
    to_jar.updated_at = now

    db.add(JarTransaction(
        jar_id=from_jar.id,
        user_id=from_jar.user_id,
        amount=-amount,
        transaction_type="TRANSFER",
        category="chuyen_hu",
        description=f"Chuyển sang {to_jar.name}{note_suffix}",
        transaction_time=now,
    ))
    db.add(JarTransaction(
        jar_id=to_jar.id,
        user_id=to_jar.user_id,
        amount=amount,
        transaction_type="TRANSFER",
        category="chuyen_hu",
        description=f"Nhận từ {from_jar.name}{note_suffix}",
        transaction_time=now,
    ))
    db.commit()
    db.refresh(from_jar)
    db.refresh(to_jar)
    return {
        "status": "success",
        "message": f"Đã chuyển {amount:,.0f}đ từ {from_jar.name} sang {to_jar.name}!",
        "from_jar": _format_jar_response(from_jar),
        "to_jar": _format_jar_response(to_jar),
    }


# --- 2. TRANSACTIONS & FAST EXPENSE / GIG DEPOSIT ---

CASHFLOW_CATEGORY_LABELS: Dict[str, str] = {
    "an_uong": "🍜 Ăn uống",
    "xang_xe": "⛽ Xăng xe & Di chuyển",
    "mua_sam": "🛒 Mua sắm",
    "hoc_tap": "📚 Học tập",
    "khac": "💡 Chi tiêu khác",
}


def _format_tx_list(
    db: Session,
    txs: List[JarTransaction],
    balance_after_map: Optional[Dict[int, float]] = None,
) -> List[JarTransactionResponse]:
    jar_ids = {t.jar_id for t in txs if t.jar_id}
    jars_map = {j.id: j.name for j in db.query(FinancialJar).filter(FinancialJar.id.in_(jar_ids)).all()} if jar_ids else {}
    b_map = balance_after_map or {}
    return [
        JarTransactionResponse(
            id=t.id,
            jar_id=t.jar_id,
            jar_name=jars_map.get(t.jar_id, "Hũ chung"),
            amount=round(float(t.amount), 0),
            transaction_type=t.transaction_type,
            category=t.category,
            description=t.description,
            balance_after=b_map.get(t.id),
            transaction_time=t.transaction_time,
            created_at=t.created_at,
        )
        for t in txs
    ]


@router.get("/transactions", response_model=List[JarTransactionResponse])
def get_transactions(
    jar_id: Optional[int] = None,
    category: Optional[str] = None,
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    transaction_type: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Lấy danh sách các giao dịch thu/chi gần nhất."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    query = db.query(JarTransaction)
    if user_id:
        query = query.filter(JarTransaction.user_id == user_id)
    else:
        query = query.filter(JarTransaction.user_id.is_(None))

    if jar_id:
        query = query.filter(JarTransaction.jar_id == jar_id)
    if category:
        query = query.filter(JarTransaction.category == category)
    if start_date:
        query = query.filter(func.date(JarTransaction.transaction_time) >= start_date)
    if end_date:
        query = query.filter(func.date(JarTransaction.transaction_time) <= end_date)
    if transaction_type:
        query = query.filter(JarTransaction.transaction_type == transaction_type)

    txs = query.order_by(desc(JarTransaction.transaction_time), desc(JarTransaction.id)).limit(limit).all()
    return _format_tx_list(db, txs)


def compute_cumulative_finance_summary(
    db: Session,
    user_id: Optional[int],
    ref_date: Optional[datetime.date] = None,
) -> Dict[str, Any]:
    """
    Tính 2 đồng hồ cộng dồn (không bao giờ âm) gắn cạnh Hũ Tết:
    - Tổng đã kiếm (Hũ Tết + các hũ) tăng lên khi có thu nhập.
    - Tổng đã chi (Tháng này & Toàn bộ) cộng dồn tăng lên khi tiêu tiền.
    - Đối chiếu Còn lại = Hũ Tết đã kiếm - Tổng đã chi toàn bộ.
    """
    ref = ref_date or vn_today()
    month_start = ref.replace(day=1)
    if month_start.month == 12:
        next_month_start = datetime.date(month_start.year + 1, 1, 1)
    else:
        next_month_start = datetime.date(month_start.year, month_start.month + 1, 1)

    jars = (
        db.query(FinancialJar)
        .options(joinedload(FinancialJar.sub_goals))
        .filter(FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None))
        .all()
    )
    if not jars:
        jars = _get_or_create_default_jars(db, user_id)

    tet_jar = (
        next((j for j in jars if (j.jar_type or "").upper() == "TET"), None)
        or next((j for j in jars if (j.jar_type or "").upper() != "LIVING"), None)
        or (jars[0] if jars else None)
    )

    def _jar_achieved(j: Optional[FinancialJar]) -> float:
        if not j:
            return 0.0
        sub_sum = sum(float(sg.saved_amount or 0) for sg in (getattr(j, "sub_goals", None) or []))
        return round(max(0.0, float(j.current_balance or 0)) + sub_sum, 0)

    tet_jar_name = tet_jar.name if tet_jar else "Hũ Tiêu Tết"
    tet_jar_earned = _jar_achieved(tet_jar)
    tet_jar_target = round(float(tet_jar.target_amount or 0), 0) if tet_jar else 0.0
    all_jars_earned = round(sum(_jar_achieved(j) for j in jars), 0)

    user_filter = (
        JarTransaction.user_id == user_id if user_id else JarTransaction.user_id.is_(None)
    )
    all_txs = db.query(JarTransaction).filter(user_filter).all()

    month_expense = 0.0
    all_time_expense = 0.0
    month_income = 0.0
    all_time_income_txs = 0.0

    for t in all_txs:
        amt = float(t.amount or 0)
        ttype = (t.transaction_type or "").upper()
        tx_dt = t.transaction_time or t.created_at
        tx_date = tx_dt.date() if isinstance(tx_dt, datetime.datetime) else tx_dt
        in_month = bool(tx_date and month_start <= tx_date < next_month_start)

        if amt < 0 and ttype == "EXPENSE":
            abs_amt = abs(amt)
            all_time_expense += abs_amt
            if in_month:
                month_expense += abs_amt
        elif amt > 0 and ttype in ("INCOME", "INCOME_GIG", "INITIAL"):
            all_time_income_txs += amt
            if in_month:
                month_income += amt

    month_expense = round(month_expense, 0)
    all_time_expense = round(all_time_expense, 0)
    month_income = round(month_income, 0)
    total_earned_all_time = round(max(all_jars_earned, all_time_income_txs), 0)
    grand_total_combined = round(tet_jar_earned + all_time_expense, 0)
    net_remaining_vs_tet = round(tet_jar_earned - all_time_expense, 0)

    return {
        "tet_jar_name": tet_jar_name,
        "tet_jar_earned_total": tet_jar_earned,
        "tet_jar_target_amount": tet_jar_target,
        "total_earned_all_time": total_earned_all_time,
        "month_income_total": month_income,
        "month_expense_total": month_expense,
        "all_time_expense_total": all_time_expense,
        "grand_total_combined": grand_total_combined,
        "net_remaining_vs_tet": net_remaining_vs_tet,
    }


@router.get("/daily-cashflow", response_model=DailyCashflowResponse)
def get_daily_cashflow(
    target_date: Optional[datetime.date] = None,
    period: str = Query("day", description="Kỳ xem dòng tiền: day | week | month"),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """
    Sổ Ví & Dòng Tiền Minh Bạch (kiểu sao kê Ngân hàng / MoMo):
    - Tính chính xác Số dư đầu kỳ -> +Kiếm được -> -Đã tiêu -> -Cất vào Hũ = Số dư cuối kỳ.
    - Gắn `balance_after` (Ví còn lại sau từng giao dịch) và phân tích tỷ trọng danh mục chi tiêu.
    """
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None
    ref_date = target_date or vn_today()
    norm_period = (period or "day").strip().lower()
    if norm_period not in ("day", "week", "month"):
        norm_period = "day"

    if norm_period == "week":
        start_d = ref_date - datetime.timedelta(days=6)
    elif norm_period == "month":
        start_d = ref_date.replace(day=1)
    else:
        start_d = ref_date
    end_d = ref_date

    jars = _get_or_create_default_jars(db, user_id)
    living_jar = next((j for j in jars if j.jar_type == "LIVING"), jars[0] if jars else None)
    living_now = round(float(living_jar.current_balance or 0), 0) if living_jar else 0.0

    user_filter = (
        JarTransaction.user_id == user_id if user_id else JarTransaction.user_id.is_(None)
    )
    txs = (
        db.query(JarTransaction)
        .filter(
            user_filter,
            func.date(JarTransaction.transaction_time) >= start_d,
            func.date(JarTransaction.transaction_time) <= end_d,
        )
        .order_by(desc(JarTransaction.transaction_time), desc(JarTransaction.id))
        .all()
    )

    # Tính số dư Ví tại thời điểm kết thúc end_d bằng cách trừ ngược các giao dịch phát sinh sau end_d
    future_delta = 0.0
    if living_jar:
        future_sum = (
            db.query(func.coalesce(func.sum(JarTransaction.amount), 0.0))
            .filter(
                user_filter,
                JarTransaction.jar_id == living_jar.id,
                func.date(JarTransaction.transaction_time) > end_d,
            )
            .scalar()
        )
        future_delta = round(float(future_sum or 0.0), 0)

    closing_bal = round(living_now - future_delta, 0)
    running_bal = closing_bal
    balance_after_map: Dict[int, float] = {}

    for t in txs:
        if living_jar and t.jar_id == living_jar.id:
            balance_after_map[t.id] = running_bal
            running_bal = round(running_bal - float(t.amount or 0), 0)

    opening_bal = running_bal

    today_income = round(
        sum(
            float(t.amount)
            for t in txs
            if float(t.amount or 0) > 0 and t.transaction_type in ("INCOME", "INCOME_GIG", "INITIAL")
        ),
        0,
    )
    gig_income = round(
        sum(
            float(t.amount)
            for t in txs
            if float(t.amount or 0) > 0 and t.transaction_type == "INCOME_GIG"
        ),
        0,
    )
    today_expense = round(
        sum(
            abs(float(t.amount))
            for t in txs
            if float(t.amount or 0) < 0 and t.transaction_type == "EXPENSE"
        ),
        0,
    )
    allocated_to_savings = round(
        sum(
            abs(float(t.amount))
            for t in txs
            if living_jar
            and t.jar_id == living_jar.id
            and float(t.amount or 0) < 0
            and t.transaction_type in ("SUBGOAL_ALLOCATE", "TRANSFER", "FIXED_BILL_RESERVE")
        ),
        0,
    )
    balance_adjustment = round(
        sum(
            float(t.amount)
            for t in txs
            if living_jar and t.jar_id == living_jar.id and t.transaction_type == "BALANCE_SYNC"
        ),
        0,
    )
    today_net = round(today_income - today_expense, 0)

    # Phân tích tỷ trọng chi tiêu theo danh mục
    cat_totals: Dict[str, Dict[str, Any]] = {}
    for t in txs:
        if float(t.amount or 0) < 0 and t.transaction_type == "EXPENSE":
            ck = (t.category or "khac").strip().lower()
            if ck not in CASHFLOW_CATEGORY_LABELS:
                ck = "khac"
            entry = cat_totals.setdefault(ck, {"amount": 0.0, "count": 0})
            entry["amount"] += abs(float(t.amount))
            entry["count"] += 1

    breakdown: List[CashflowCategoryStat] = []
    for ck, info in sorted(cat_totals.items(), key=lambda kv: kv[1]["amount"], reverse=True):
        amt_val = round(info["amount"], 0)
        pct_val = round((amt_val / today_expense) * 100.0, 1) if today_expense > 0 else 0.0
        breakdown.append(
            CashflowCategoryStat(
                category=ck,
                label=CASHFLOW_CATEGORY_LABELS.get(ck, "💡 Khác"),
                amount=amt_val,
                percent=pct_val,
                count=info["count"],
            )
        )

    fixed_bill_rows = (
        db.query(MonthlyFixedBill)
        .filter(
            MonthlyFixedBill.user_id == user_id if user_id else MonthlyFixedBill.user_id.is_(None),
            MonthlyFixedBill.is_active == True,
        )
        .order_by(MonthlyFixedBill.due_day.asc(), MonthlyFixedBill.id.asc())
        .all()
    )
    formatted_fixed_bills = [format_monthly_fixed_bill(b, ref_date=vn_today()) for b in fixed_bill_rows]
    fixed_reserved_sum = round(sum(fb.reserved_amount for fb in formatted_fixed_bills), 0)
    fixed_unpaid_this_month_sum = round(
        sum(fb.remaining_to_reserve for fb in formatted_fixed_bills if not fb.is_paid_this_month),
        0,
    )
    fixed_upcoming_needed_sum = round(
        sum(
            fb.remaining_to_reserve
            for fb in formatted_fixed_bills
            if (not fb.is_paid_this_month) or (fb.days_until_due <= 20)
        ),
        0,
    )
    # Tiền rảnh thực sự được phép tiêu = Ví hiện có trừ đi các khoản phí cố định tháng này chưa cất đủ
    free_spendable = max(0.0, round(living_now - fixed_unpaid_this_month_sum, 0))
    cum_summary = compute_cumulative_finance_summary(db, user_id, ref_date=ref_date)

    return DailyCashflowResponse(
        date=ref_date.isoformat(),
        period=norm_period,
        start_date=start_d.isoformat(),
        end_date=end_d.isoformat(),
        opening_balance=opening_bal,
        closing_balance=closing_bal,
        today_income=today_income,
        gig_income=gig_income,
        today_expense=today_expense,
        allocated_to_savings=allocated_to_savings,
        balance_adjustment=balance_adjustment,
        today_net=today_net,
        living_jar_id=living_jar.id if living_jar else None,
        living_jar_balance=living_now,
        fixed_bills=formatted_fixed_bills,
        fixed_bills_reserved_total=fixed_reserved_sum,
        fixed_bills_unpaid_this_month_total=fixed_unpaid_this_month_sum,
        fixed_bills_upcoming_needed_total=fixed_upcoming_needed_sum,
        free_spendable_balance=free_spendable,
        tet_jar_name=cum_summary["tet_jar_name"],
        tet_jar_earned_total=cum_summary["tet_jar_earned_total"],
        tet_jar_target_amount=cum_summary["tet_jar_target_amount"],
        total_earned_all_time=cum_summary["total_earned_all_time"],
        month_income_total=cum_summary["month_income_total"],
        month_expense_total=cum_summary["month_expense_total"],
        all_time_expense_total=cum_summary["all_time_expense_total"],
        grand_total_combined=cum_summary["grand_total_combined"],
        net_remaining_vs_tet=cum_summary["net_remaining_vs_tet"],
        category_breakdown=breakdown,
        transactions=_format_tx_list(db, txs, balance_after_map=balance_after_map),
    )


@router.post("/wallet/sync-balance")
def sync_wallet_actual_balance(
    payload: WalletBalanceSyncRequest,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Đặt lại Số Tiền Hiện Có thực tế trong ví (tạo bản ghi BALANCE_SYNC chuẩn sổ cái)."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None
    new_bal = round(float(payload.actual_balance or 0), 0)
    if abs(new_bal) > 5_000_000_000:
        raise HTTPException(status_code=400, detail="Số dư không được vượt quá 5 tỷ đồng!")

    jars = _get_or_create_default_jars(db, user_id)
    living_jar = next((j for j in jars if j.jar_type == "LIVING"), jars[0] if jars else None)
    if not living_jar:
        raise HTTPException(status_code=400, detail="Không tìm thấy Ví Sinh Hoạt!")

    now = vn_now()
    prev_bal = round(float(living_jar.current_balance or 0), 0)
    delta = round(new_bal - prev_bal, 0)
    living_jar.current_balance = new_bal
    living_jar.updated_at = now

    note_suffix = f" ({payload.note.strip()})" if payload.note and payload.note.strip() else ""
    tx = JarTransaction(
        jar_id=living_jar.id,
        user_id=user_id,
        amount=delta,
        transaction_type="BALANCE_SYNC",
        category="dong_bo_so_du",
        description=f"Khớp lại Số Tiền Hiện Có{note_suffix}: {int(new_bal):,}đ",
        transaction_time=now,
    )
    db.add(tx)
    db.commit()
    db.refresh(living_jar)
    db.refresh(tx)
    return {
        "status": "success",
        "prev_balance": prev_bal,
        "living_jar_balance": new_bal,
        "delta": delta,
        "message": f"Đã cập nhật Số Tiền Hiện Có thành {int(new_bal):,}đ!",
    }


def _next_month_ym(ym: str) -> str:
    try:
        y_str, m_str = ym.split("-")[:2]
        yr, mo = int(y_str), int(m_str)
    except Exception:
        td = vn_today()
        yr, mo = td.year, td.month
    if mo >= 12:
        return f"{yr + 1:04d}-01"
    return f"{yr:04d}-{mo + 1:02d}"


def _due_date_for_ym(ym: str, due_day: Optional[int]) -> datetime.date:
    try:
        y_str, m_str = ym.split("-")[:2]
        yr, mo = int(y_str), int(m_str)
    except Exception:
        td = vn_today()
        yr, mo = td.year, td.month
    d = max(1, min(31, int(due_day or 1)))
    last_day = calendar.monthrange(yr, mo)[1]
    return datetime.date(yr, mo, min(d, last_day))


def format_monthly_fixed_bill(
    bill: MonthlyFixedBill,
    ref_date: Optional[datetime.date] = None,
) -> MonthlyFixedBillResponse:
    today = ref_date or vn_today()
    current_ym = today.strftime("%Y-%m")
    is_paid_curr = (bill.last_paid_month == current_ym)
    target_ym = _next_month_ym(current_ym) if is_paid_curr else current_ym

    amt = round(max(0.0, float(bill.monthly_amount or 0)), 0)
    res_amt = round(max(0.0, float(bill.reserved_amount or 0)), 0)
    rem_amt = max(0.0, round(amt - res_amt, 0))

    due_d = max(1, min(31, int(bill.due_day or 1)))
    next_due = _due_date_for_ym(target_ym, due_d)
    days_left = (next_due - today).days

    return MonthlyFixedBillResponse(
        id=bill.id,
        title=bill.title,
        icon=bill.icon or "📌",
        monthly_amount=amt,
        due_day=due_d,
        is_paid_this_month=is_paid_curr,
        target_cycle_ym=target_ym,
        reserved_amount=res_amt,
        remaining_to_reserve=rem_amt,
        next_due_date=next_due.isoformat(),
        days_until_due=days_left,
        last_paid_month=bill.last_paid_month,
        auto_remind=bool(True if bill.auto_remind is None else bill.auto_remind),
        note=bill.note,
    )


@router.get("/fixed-bills", response_model=List[MonthlyFixedBillResponse])
def list_monthly_fixed_bills(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Lấy danh sách các khoản phí cố định hằng tháng (VD: 135k AI, 120k 4G...)."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None
    rows = (
        db.query(MonthlyFixedBill)
        .filter(
            MonthlyFixedBill.user_id == user_id if user_id else MonthlyFixedBill.user_id.is_(None),
            MonthlyFixedBill.is_active == True,
        )
        .order_by(MonthlyFixedBill.due_day.asc(), MonthlyFixedBill.id.asc())
        .all()
    )
    today = vn_today()
    return [format_monthly_fixed_bill(b, ref_date=today) for b in rows]


@router.post("/fixed-bills", response_model=MonthlyFixedBillResponse, status_code=201)
def create_monthly_fixed_bill(
    payload: MonthlyFixedBillCreate,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Thêm khoản phí cố định hằng tháng mới."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None
    clean_title = (payload.title or "").strip()
    if not clean_title:
        raise HTTPException(status_code=400, detail="Tên khoản phí cố định không được để trống!")
    if len(clean_title) > 120:
        raise HTTPException(status_code=400, detail="Tên khoản phí không quá 120 ký tự!")

    amt = _validate_positive_money(payload.monthly_amount, "Số tiền cố định hằng tháng")
    due_d = max(1, min(31, int(payload.due_day or 1)))
    today = vn_today()
    curr_ym = today.strftime("%Y-%m")
    now = vn_now()

    bill = MonthlyFixedBill(
        user_id=user_id,
        title=clean_title,
        icon=(payload.icon or "📌").strip() or "📌",
        monthly_amount=amt,
        due_day=due_d,
        reserved_amount=0.0,
        reserved_month=_next_month_ym(curr_ym) if payload.is_paid_this_month else curr_ym,
        last_paid_month=curr_ym if payload.is_paid_this_month else None,
        auto_remind=True,
        is_active=True,
        note=(payload.note or "").strip() or None,
        created_at=now,
        updated_at=now,
    )
    db.add(bill)
    db.commit()
    db.refresh(bill)
    return format_monthly_fixed_bill(bill, ref_date=today)


@router.put("/fixed-bills/{bill_id}", response_model=MonthlyFixedBillResponse)
def update_monthly_fixed_bill(
    bill_id: int,
    payload: MonthlyFixedBillUpdate,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    bill = db.query(MonthlyFixedBill).filter(MonthlyFixedBill.id == bill_id, MonthlyFixedBill.is_active == True).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Không tìm thấy khoản phí cố định!")
    _verify_resource_ownership(bill, user)

    today = vn_today()
    curr_ym = today.strftime("%Y-%m")
    if payload.title is not None and payload.title.strip():
        bill.title = payload.title.strip()[:120]
    if payload.icon is not None and payload.icon.strip():
        bill.icon = payload.icon.strip()[:10]
    if payload.monthly_amount is not None:
        bill.monthly_amount = _validate_positive_money(payload.monthly_amount, "Số tiền cố định hằng tháng")
    if payload.due_day is not None:
        bill.due_day = max(1, min(31, int(payload.due_day)))
    if payload.is_paid_this_month is not None:
        if payload.is_paid_this_month:
            bill.last_paid_month = curr_ym
        elif bill.last_paid_month == curr_ym:
            bill.last_paid_month = None
    if payload.auto_remind is not None:
        bill.auto_remind = bool(payload.auto_remind)
    if payload.note is not None:
        bill.note = payload.note.strip() or None
    bill.updated_at = vn_now()
    db.commit()
    db.refresh(bill)
    return format_monthly_fixed_bill(bill, ref_date=today)


@router.delete("/fixed-bills/{bill_id}")
def delete_monthly_fixed_bill(
    bill_id: int,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Xóa khoản phí cố định hằng tháng; nếu đang giữ tiền chưa đóng thì hoàn trả lại về Ví."""
    bill = db.query(MonthlyFixedBill).filter(MonthlyFixedBill.id == bill_id).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Không tìm thấy khoản phí cố định!")
    _verify_resource_ownership(bill, user)

    now = vn_now()
    refunded = round(max(0.0, float(bill.reserved_amount or 0)), 0)
    if refunded > 0:
        jars = _get_or_create_default_jars(db, bill.user_id)
        living_jar = next((j for j in jars if j.jar_type == "LIVING"), jars[0] if jars else None)
        if living_jar:
            living_jar.current_balance = round(float(living_jar.current_balance or 0) + refunded, 0)
            living_jar.updated_at = now
            db.add(JarTransaction(
                jar_id=living_jar.id,
                user_id=bill.user_id,
                amount=refunded,
                transaction_type="FIXED_BILL_REFUND",
                category="phi_co_dinh",
                description=f"Hoàn tiền đang giữ của khoản '{bill.title}' về Ví",
                transaction_time=now,
            ))
    title_copy = bill.title
    db.delete(bill)
    db.commit()
    return {
        "status": "success",
        "refunded_to_wallet": refunded,
        "message": f"Đã xóa khoản cố định '{title_copy}'" + (f" và hoàn +{int(refunded):,}đ về Ví!" if refunded > 0 else "!"),
    }


@router.post("/fixed-bills/{bill_id}/reserve", response_model=MonthlyFixedBillResponse)
def reserve_money_for_fixed_bill(
    bill_id: int,
    payload: Optional[MonthlyFixedBillReserveRequest] = None,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """
    🔒 Trích tiền từ Số Tiền Hiện Có (Ví) cất giữ riêng cho khoản Phí cố định hằng tháng
    (hỗ trợ cất giữ trước cả cho kỳ đầu tháng sau như 01/01!).
    """
    bill = db.query(MonthlyFixedBill).filter(MonthlyFixedBill.id == bill_id, MonthlyFixedBill.is_active == True).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Không tìm thấy khoản phí cố định!")
    _verify_resource_ownership(bill, user)

    today = vn_today()
    info = format_monthly_fixed_bill(bill, ref_date=today)
    if info.remaining_to_reserve <= 0:
        raise HTTPException(
            status_code=400,
            detail=f"Khoản '{bill.title}' đã được cất giữ đủ {int(bill.monthly_amount):,}đ cho kỳ {info.target_cycle_ym} rồi!",
        )

    req_amt = round(float(payload.amount), 0) if (payload and payload.amount) else info.remaining_to_reserve
    if req_amt <= 0:
        raise HTTPException(status_code=400, detail="Số tiền cất giữ phải lớn hơn 0đ!")
    reserve_amt = min(req_amt, info.remaining_to_reserve)

    jars = _get_or_create_default_jars(db, bill.user_id)
    living_jar = next((j for j in jars if j.jar_type == "LIVING"), jars[0] if jars else None)
    if not living_jar:
        raise HTTPException(status_code=400, detail="Chưa có Ví thực tế để trích tiền giữ chỗ!")

    living_bal = round(float(living_jar.current_balance or 0), 0)
    if living_bal < reserve_amt:
        raise HTTPException(
            status_code=400,
            detail=f"Số Tiền Hiện Có trong Ví ({int(living_bal):,}đ) chưa đủ để cất giữ {int(reserve_amt):,}đ cho '{bill.title}'. Hãy nhập khoản thu/ca chạy trước hoặc trích một phần nhỏ hơn nhé!",
        )

    now = vn_now()
    living_jar.current_balance = round(living_bal - reserve_amt, 0)
    living_jar.updated_at = now
    bill.reserved_amount = round(float(bill.reserved_amount or 0) + reserve_amt, 0)
    bill.reserved_month = info.target_cycle_ym
    bill.updated_at = now

    db.add(JarTransaction(
        jar_id=living_jar.id,
        user_id=bill.user_id,
        amount=-reserve_amt,
        transaction_type="FIXED_BILL_RESERVE",
        category="phi_co_dinh",
        description=f"🔒 Cất giữ phí cố định ({info.target_cycle_ym}): {bill.title}",
        transaction_time=now,
    ))
    db.commit()
    db.refresh(bill)
    return format_monthly_fixed_bill(bill, ref_date=today)


@router.post("/fixed-bills/{bill_id}/pay")
def pay_monthly_fixed_bill(
    bill_id: int,
    allow_shortfall_sync: bool = Query(False, description="Tự bù phần tiền có sẵn ngoài sổ nếu Ví hiện tại không đủ"),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """
    ✅ Thanh toán khoản phí cố định cho kỳ hiện tại (hoặc kỳ sắp tới nếu tháng này đã đóng):
    - Ưu tiên dùng tiền đã cất giữ riêng (`reserved_amount`) để KHÔNG trừ lẹm vào Ví lần 2!
    - Chỉ phần còn thiếu mới trừ từ Số Tiền Hiện Có.
    """
    bill = db.query(MonthlyFixedBill).filter(MonthlyFixedBill.id == bill_id, MonthlyFixedBill.is_active == True).first()
    if not bill:
        raise HTTPException(status_code=404, detail="Không tìm thấy khoản phí cố định!")
    _verify_resource_ownership(bill, user)

    today = vn_today()
    info = format_monthly_fixed_bill(bill, ref_date=today)
    amt = info.monthly_amount
    used_reserved = min(amt, info.reserved_amount)
    extra_from_wallet = max(0.0, round(amt - used_reserved, 0))

    jars = _get_or_create_default_jars(db, bill.user_id)
    living_jar = next((j for j in jars if j.jar_type == "LIVING"), jars[0] if jars else None)
    living_bal = round(float(living_jar.current_balance or 0), 0) if living_jar else 0.0

    if extra_from_wallet > 0 and living_bal < extra_from_wallet and not allow_shortfall_sync:
        shortfall = round(extra_from_wallet - max(0.0, living_bal), 0)
        raise HTTPException(
            status_code=400,
            detail=(
                f"SHORTFALL:{int(shortfall)}|Khoản '{bill.title}' cần trừ thêm {int(extra_from_wallet):,}đ nhưng Ví trên sổ chỉ còn {int(living_bal):,}đ "
                f"(bị âm -{int(shortfall):,}đ so với Ví). Bạn có quên nhập khoản tiền mới nhận được không?"
            ),
        )

    now = vn_now()
    if extra_from_wallet > 0 and living_jar:
        if living_bal < extra_from_wallet:
            shortfall = round(extra_from_wallet - max(0.0, living_bal), 0)
            db.add(JarTransaction(
                jar_id=living_jar.id,
                user_id=bill.user_id,
                amount=shortfall,
                transaction_type="BALANCE_SYNC",
                category="dong_bo_so_du",
                description=f"Bù khoản thu có sẵn ngoài sổ để đóng '{bill.title}'",
                transaction_time=now,
            ))
            living_jar.current_balance = 0.0
        else:
            living_jar.current_balance = round(living_bal - extra_from_wallet, 0)
        living_jar.updated_at = now
        db.add(JarTransaction(
            jar_id=living_jar.id,
            user_id=bill.user_id,
            amount=-extra_from_wallet,
            transaction_type="EXPENSE",
            category="phi_co_dinh",
            description=f"Thanh toán phí cố định ({info.target_cycle_ym}): {bill.title}"
            + (f" (Đã dùng {int(used_reserved):,}đ cất sẵn)" if used_reserved > 0 else ""),
            transaction_time=now,
        ))

    bill.reserved_amount = max(0.0, round(info.reserved_amount - used_reserved, 0))
    bill.last_paid_month = info.target_cycle_ym
    bill.reserved_month = _next_month_ym(info.target_cycle_ym)
    bill.updated_at = now
    db.commit()
    db.refresh(bill)

    return {
        "status": "success",
        "paid_cycle": info.target_cycle_ym,
        "used_reserved": used_reserved,
        "deducted_from_wallet": extra_from_wallet,
        "wallet_balance": round(float(living_jar.current_balance or 0), 0) if living_jar else 0.0,
        "bill": format_monthly_fixed_bill(bill, ref_date=today),
        "message": (
            f"✅ Đã thanh toán '{bill.title}' kỳ {info.target_cycle_ym} ({int(amt):,}đ"
            + (f", trích từ ngăn giữ sẵn {int(used_reserved):,}đ" if used_reserved > 0 else "")
            + ")!"
        ),
    }


@router.put("/transactions/{tx_id}", response_model=JarTransactionResponse)
def update_jar_transaction(
    tx_id: int,
    payload: JarTransactionUpdateRequest,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Sửa số tiền, danh mục hoặc nội dung của một giao dịch và tự động bù trừ số dư Ví/Hũ."""
    tx = db.query(JarTransaction).filter(JarTransaction.id == tx_id).first()
    if not tx:
        raise HTTPException(status_code=404, detail="Không tìm thấy giao dịch!")
    _verify_resource_ownership(tx, user)

    jar = db.query(FinancialJar).filter(FinancialJar.id == tx.jar_id).first() if tx.jar_id else None
    old_amount = round(float(tx.amount or 0), 0)

    if payload.amount is not None:
        mag = round(abs(float(payload.amount)), 0)
        if mag <= 0 or mag > 500_000_000:
            raise HTTPException(status_code=400, detail="Số tiền giao dịch phải lớn hơn 0đ và không quá 500 triệu!")
        is_negative = (tx.transaction_type in ("EXPENSE", "SUBGOAL_ALLOCATE")) or (old_amount < 0 and tx.transaction_type != "BALANCE_SYNC")
        new_signed = -mag if is_negative else mag
        delta = round(new_signed - old_amount, 0)
        tx.amount = new_signed
        if jar:
            jar.current_balance = round(float(jar.current_balance or 0) + delta, 0)
            jar.updated_at = vn_now()

    if payload.category is not None and payload.category.strip():
        tx.category = payload.category.strip()
    if payload.description is not None:
        clean_desc = payload.description.strip()
        if len(clean_desc) > 255:
            raise HTTPException(status_code=400, detail="Mô tả không quá 255 ký tự!")
        tx.description = clean_desc or tx.description

    db.commit()
    db.refresh(tx)
    return _format_tx_list(db, [tx])[0]


@router.delete("/transactions/{tx_id}")
def delete_jar_transaction(
    tx_id: int,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Xóa giao dịch ghi nhầm/trùng và tự động hoàn trả lại đúng số dư vào Ví/Hũ liên quan."""
    tx = db.query(JarTransaction).filter(JarTransaction.id == tx_id).first()
    if not tx:
        raise HTTPException(status_code=404, detail="Không tìm thấy giao dịch!")
    _verify_resource_ownership(tx, user)

    now = vn_now()
    amt = round(float(tx.amount or 0), 0)
    jar = db.query(FinancialJar).filter(FinancialJar.id == tx.jar_id).first() if tx.jar_id else None
    if jar:
        jar.current_balance = round(float(jar.current_balance or 0) - amt, 0)
        jar.updated_at = now

    # Nếu xóa giao dịch phân bổ vào mục tiêu con, giảm trừ tương ứng ở mục tiêu con đó
    if tx.transaction_type == "SUBGOAL_ALLOCATE" and amt < 0:
        sgs = db.query(FinancialSubGoal).filter(
            FinancialSubGoal.user_id == tx.user_id if tx.user_id else FinancialSubGoal.user_id.is_(None)
        ).all()
        desc_low = (tx.description or "").lower()
        for sg in sgs:
            if sg.title and sg.title.lower() in desc_low:
                sg.saved_amount = max(0.0, round(float(sg.saved_amount or 0) - abs(amt), 0))
                if sg.target_amount and sg.saved_amount < sg.target_amount:
                    sg.is_completed = False
                    sg.completed_at = None
                sg.updated_at = now
                break

    desc_copy = tx.description or tx.category
    db.delete(tx)
    db.commit()
    return {
        "status": "success",
        "restored_jar_balance": round(float(jar.current_balance or 0), 0) if jar else 0.0,
        "message": f"Đã xóa giao dịch '{desc_copy}' và hoàn trả số dư!",
    }


@router.post("/income")
def log_daily_income(
    payload: DailyIncomeRequest,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Ghi nhận một khoản thu nhập hằng ngày (lương, chạy xe, freelance...) vào hũ chỉ định hoặc Hũ Sinh Hoạt."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    income_amount = _validate_positive_money(payload.amount, "Số tiền thu nhập")
    if payload.description and len(payload.description.strip()) > 255:
        raise HTTPException(status_code=400, detail="Nội dung thu nhập không được vượt quá 255 ký tự!")

    target_jar = None
    if payload.jar_id:
        target_jar = db.query(FinancialJar).options(joinedload(FinancialJar.sub_goals)).filter(FinancialJar.id == payload.jar_id).first()
        if not target_jar:
            raise HTTPException(status_code=404, detail="Không tìm thấy hũ tài chính đã chọn!")
        _verify_resource_ownership(target_jar, user)
    else:
        jars = _get_or_create_default_jars(db, user_id)
        target_jar = next((j for j in jars if j.jar_type == "LIVING"), jars[0] if jars else None)

    if not target_jar:
        raise HTTPException(status_code=400, detail="Chưa có hũ tài chính nào để ghi nhận thu nhập!")

    now = payload.transaction_time or vn_now()
    if getattr(now, "tzinfo", None) is not None:
        now = now.astimezone(datetime.timezone(datetime.timedelta(hours=7))).replace(tzinfo=None)
    target_jar.current_balance = round(float(target_jar.current_balance or 0) + income_amount, 0)
    target_jar.updated_at = now

    desc_text = (payload.description or "").strip() or f"Thu nhập vào {target_jar.name}"
    tx = JarTransaction(
        jar_id=target_jar.id,
        user_id=user_id,
        amount=income_amount,
        transaction_type="INCOME",
        category=payload.category or "thu_nhap",
        description=desc_text,
        transaction_time=now,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)
    db.refresh(target_jar)

    return {
        "status": "success",
        "transaction": {
            "id": tx.id,
            "amount": tx.amount,
            "category": tx.category,
            "description": tx.description,
            "time": tx.transaction_time.isoformat() if tx.transaction_time else vn_now().isoformat(),
        },
        "jar": _format_jar_response(target_jar),
        "advice": f"Đã ghi nhận +{income_amount:,.0f}đ ({desc_text}) vào {target_jar.name}!",
    }


@router.post("/expense")
def log_fast_expense(
    payload: JarTransactionCreate,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """
    Ghi nhận một khoản chi tiêu (tiêu tiền).
    Mặc định trừ vào Hũ Sinh Hoạt Hàng Ngày nếu không chỉ định jar_id.
    """
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    expense_amount = abs(float(payload.amount or 0))
    if expense_amount <= 0:
        raise HTTPException(status_code=400, detail="Số tiền chi tiêu phải lớn hơn 0đ!")
    if expense_amount > 500_000_000:
        raise HTTPException(status_code=400, detail="Số tiền chi tiêu một lần không được vượt quá 500.000.000đ!")

    if payload.description and len(payload.description.strip()) > 255:
        raise HTTPException(status_code=400, detail="Nội dung chi tiêu không được vượt quá 255 ký tự!")

    target_jar = None
    if payload.jar_id:
        target_jar = db.query(FinancialJar).options(joinedload(FinancialJar.sub_goals)).filter(FinancialJar.id == payload.jar_id).first()
        if target_jar:
            _verify_resource_ownership(target_jar, user)
        else:
            raise HTTPException(status_code=404, detail="Không tìm thấy hũ tài chính đã chọn!")

    if not target_jar:
        target_jar = db.query(FinancialJar).options(joinedload(FinancialJar.sub_goals)).filter(
            FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None),
            FinancialJar.jar_type == "LIVING"
        ).first()

    if not target_jar:
        target_jar = db.query(FinancialJar).options(joinedload(FinancialJar.sub_goals)).filter(
            FinancialJar.user_id == user_id if user_id else FinancialJar.user_id.is_(None)
        ).first()

    if not target_jar:
        jars = _get_or_create_default_jars(db, user_id)
        target_jar = next((j for j in jars if j.jar_type == "LIVING"), jars[0] if jars else None)

    if not target_jar:
        raise HTTPException(status_code=400, detail="Chưa có hũ tài chính nào để trừ chi tiêu. Vui lòng tạo hũ trước!")

    current_bal = round(float(target_jar.current_balance or 0), 0)
    is_cumulative_only = bool(getattr(payload, "cumulative_only", False))
    if not is_cumulative_only and not payload.allow_negative:
        if current_bal <= 0:
            raise HTTPException(
                status_code=400,
                detail=f"Hũ '{target_jar.name}' hiện đang có 0đ (hết tiền), bạn không thể ghi nhận chi tiêu từ hũ này! Vui lòng nạp thêm tiền hoặc chọn hũ khác có số dư khả dụng."
            )
        if current_bal < expense_amount:
            raise HTTPException(
                status_code=400,
                detail=f"Số dư trong hũ '{target_jar.name}' chỉ còn {current_bal:,.0f}đ, không đủ để chi khoản {expense_amount:,.0f}đ! Bạn chỉ có thể chi tối đa {current_bal:,.0f}đ."
            )

    if is_cumulative_only:
        # Chế độ cộng dồn chi tiêu không bao giờ âm: giữ số dư >= 0đ và cộng dồn vào Tổng đã chi
        target_jar.current_balance = max(0.0, round(current_bal - expense_amount, 0))
    else:
        target_jar.current_balance = round(current_bal - expense_amount, 0)
    target_jar.updated_at = vn_now()

    tx_time = payload.transaction_time or vn_now()
    if getattr(tx_time, "tzinfo", None) is not None:
        tx_time = tx_time.astimezone(datetime.timezone(datetime.timedelta(hours=7))).replace(tzinfo=None)
    tx = JarTransaction(
        jar_id=target_jar.id,
        user_id=user_id,
        amount=-expense_amount,  # Tiêu tiền là số âm
        transaction_type="EXPENSE",
        category=payload.category or "khac",
        description=payload.description or f"Chi tiêu từ {target_jar.name}",
        transaction_time=tx_time,
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)
    db.refresh(target_jar)

    cum_summary = compute_cumulative_finance_summary(db, user_id, ref_date=vn_today())

    # Đưa ra lời khuyên ngắn gọn
    if is_cumulative_only:
        advice = (
            f"🧾 Đã cộng +{expense_amount:,.0f}đ ({tx.description}) vào Sổ Chi Tiêu! "
            f"Tháng này: {cum_summary['month_expense_total']:,.0f}đ • "
            f"Sổ Chi: {cum_summary['all_time_expense_total']:,.0f}đ + "
            f"{cum_summary['tet_jar_name']}: {cum_summary['tet_jar_earned_total']:,.0f}đ = "
            f"Tổng cộng: {cum_summary['grand_total_combined']:,.0f}đ."
        )
    else:
        advice = (
            f"Đã ghi nhận chi {expense_amount:,.0f}đ cho '{tx.description}'. "
            f"Số dư còn lại trong {target_jar.name}: {target_jar.current_balance:,.0f}đ. "
            f"Hãy giữ chi tiêu trong định mức để bảo toàn tiền cho mục tiêu nhé!"
        )

    return {
        "status": "success",
        "transaction": {
            "id": tx.id,
            "amount": tx.amount,
            "category": tx.category,
            "description": tx.description,
            "time": tx.transaction_time.isoformat() if tx.transaction_time else vn_now().isoformat(),
        },
        "jar": _format_jar_response(target_jar),
        "advice": advice,
        "cumulative_summary": cum_summary,
    }


@router.post("/gig-deposit", response_model=GigDepositResponse)
def deposit_gig_earnings(
    payload: GigDepositRequest,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """
    Nạp thu nhập từ ca chạy 10h-14h.
    Tự động phân bổ vào Hũ Tết (mặc định 60%) và Hũ Sinh Hoạt (mặc định 40%).
    """
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    amount = float(payload.amount or 0)
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Số tiền thu nhập nạp vào hũ phải lớn hơn 0đ!")
    if amount > 500_000_000:
        raise HTTPException(status_code=400, detail="Số tiền nạp một lần không được vượt quá 500.000.000đ!")

    tet_pct = payload.tet_percent if payload.tet_percent is not None else 60.0
    living_pct = 100.0 - tet_pct if payload.living_percent is None else payload.living_percent

    if tet_pct < 0 or tet_pct > 100 or living_pct < 0 or living_pct > 100:
        raise HTTPException(status_code=400, detail="Tỷ lệ phân bổ phải nằm trong khoảng từ 0% đến 100%!")

    if round(tet_pct + living_pct, 1) != 100.0:
        raise HTTPException(
            status_code=400,
            detail=f"Tổng tỷ lệ phân bổ của Hũ Tết ({tet_pct:.1f}%) và Hũ Sinh Hoạt ({living_pct:.1f}%) phải bằng đúng 100%!"
        )

    jars = _get_or_create_default_jars(db, user_id)
    tet_jar = next((j for j in jars if j.jar_type == "TET"), None)
    living_jar = next((j for j in jars if j.jar_type == "LIVING"), None)

    tet_amount = round(amount * (tet_pct / 100.0), 0)
    living_amount = amount - tet_amount

    now = vn_now()

    # Nạp Hũ Tết
    if tet_jar:
        tet_jar.current_balance = round(float(tet_jar.current_balance or 0) + tet_amount, 0)
        tet_jar.updated_at = now
        tx_tet = JarTransaction(
            jar_id=tet_jar.id,
            user_id=user_id,
            amount=tet_amount,
            transaction_type="INCOME_GIG",
            category="chay_xe_tet",
            description=f"{payload.description} (Tích lũy Tết {tet_pct:.0f}%)",
            transaction_time=now,
        )
        db.add(tx_tet)

    # Nạp Hũ Sinh Hoạt
    if living_jar:
        living_jar.current_balance = round(float(living_jar.current_balance or 0) + living_amount, 0)
        living_jar.updated_at = now
        tx_living = JarTransaction(
            jar_id=living_jar.id,
            user_id=user_id,
            amount=living_amount,
            transaction_type="INCOME_GIG",
            category="chay_xe_living",
            description=f"{payload.description} (Sinh hoạt hàng ngày {living_pct:.0f}%)",
            transaction_time=now,
        )
        db.add(tx_living)

    db.commit()

    # Lấy kế hoạch Tết để kiểm tra chỉ tiêu
    plan = _get_or_create_tet_plan(db, user_id)
    plan_info = _format_plan_response(plan, db, user_id)

    msg = (
        f"Xuất sắc! Đã nạp thành công {amount:,.0f}đ từ ca chạy 10h-14h. "
        f"Đã chuyển {tet_amount:,.0f}đ vào Hũ Tết và {living_amount:,.0f}đ vào Hũ Sinh Hoạt. "
    )
    if plan_info.is_target_met_today:
        msg += "🎯 Bạn đã đạt và vượt chỉ tiêu kiếm tiền ngày hôm nay! Bây giờ hãy nghỉ ngơi và tập trung học nhé!"
    else:
        con_thieu = max(0.0, plan_info.daily_target_needed - plan_info.today_earned)
        msg += f"Hôm nay bạn đã kiếm được {plan_info.today_earned:,.0f}đ (còn thiếu {con_thieu:,.0f}đ để đạt chỉ tiêu ngày)."

    return GigDepositResponse(
        total_amount=amount,
        tet_deposited=tet_amount,
        living_deposited=living_amount,
        message=msg,
        daily_target=plan_info.daily_target_needed,
        daily_achieved=plan_info.today_earned,
        is_target_met=plan_info.is_target_met_today,
    )


# --- 3. TET EARNING PLAN ENDPOINTS ---

@router.get("/tet-plan", response_model=TetEarningPlanResponse)
def get_tet_plan(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Lấy kế hoạch kiếm tiền Tết, chỉ tiêu mỗi ngày và tiến độ hôm nay."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None
    plan = _get_or_create_tet_plan(db, user_id)
    return _format_plan_response(plan, db, user_id)


@router.put("/tet-plan", response_model=TetEarningPlanResponse)
def update_tet_plan(
    payload: TetEarningPlanUpdate,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Cập nhật kế hoạch kiếm tiền Tết (mục tiêu tổng, giờ ca chạy, tỷ lệ phân bổ)."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None
    plan = _get_or_create_tet_plan(db, user_id)

    if payload.plan_name is not None:
        clean_name = payload.plan_name.strip()
        if not clean_name:
            raise HTTPException(status_code=400, detail="Tên kế hoạch không được để trống!")
        plan.plan_name = clean_name

    if payload.tet_target_amount is not None:
        target = float(payload.tet_target_amount)
        if target <= 0:
            raise HTTPException(status_code=400, detail="Mục tiêu tích lũy Tết phải lớn hơn 0đ!")
        if target > 1_000_000_000:
            raise HTTPException(status_code=400, detail="Mục tiêu tích lũy không được vượt quá 1 tỷ đồng!")
        plan.tet_target_amount = target

    if payload.tet_date is not None:
        try:
            plan.tet_date = datetime.date.fromisoformat(payload.tet_date)
        except Exception:
            pass

    if payload.shift_enabled is not None:
        plan.shift_enabled = bool(payload.shift_enabled)

    if payload.shift_name is not None:
        plan.shift_name = payload.shift_name.strip()

    start_t = payload.daily_shift_start.strip() if payload.daily_shift_start else plan.daily_shift_start
    end_t = payload.daily_shift_end.strip() if payload.daily_shift_end else plan.daily_shift_end
    if payload.daily_shift_start is not None or payload.daily_shift_end is not None:
        if start_t and end_t and start_t >= end_t:
            raise HTTPException(status_code=400, detail="Giờ bắt đầu ca chạy phải sớm hơn giờ kết thúc ca (ví dụ: 10:00 đến 14:00)!")
        plan.daily_shift_start = start_t
        plan.daily_shift_end = end_t

    if payload.home_arrival_time is not None:
        plan.home_arrival_time = payload.home_arrival_time.strip()

    if payload.primary_skill_focus is not None:
        plan.primary_skill_focus = payload.primary_skill_focus.strip()

    tet_pct = payload.default_tet_split_percent if payload.default_tet_split_percent is not None else plan.default_tet_split_percent
    living_pct = payload.default_living_split_percent if payload.default_living_split_percent is not None else plan.default_living_split_percent
    if payload.default_tet_split_percent is not None or payload.default_living_split_percent is not None:
        if tet_pct < 0 or tet_pct > 100 or living_pct < 0 or living_pct > 100:
            raise HTTPException(status_code=400, detail="Tỷ lệ phân bổ phải từ 0% đến 100%!")
        if round(tet_pct + living_pct, 1) != 100.0:
            raise HTTPException(
                status_code=400,
                detail=f"Tổng tỷ lệ phân bổ của Hũ Tết ({tet_pct:.1f}%) và Hũ Sinh Hoạt ({living_pct:.1f}%) phải bằng đúng 100%!"
            )
        plan.default_tet_split_percent = tet_pct
        plan.default_living_split_percent = living_pct
    if payload.is_active is not None:
        plan.is_active = payload.is_active
    if payload.note is not None:
        plan.note = payload.note

    plan.updated_at = vn_now()
    db.commit()
    db.refresh(plan)
    return _format_plan_response(plan, db, user_id)


# --- 3B. PURPOSE-DRIVEN DAILY GIG SHIFTS (CA CHẠY THEO MỤC TIÊU TỪNG NGÀY) ---

def _detect_school_conflicts_for_shift(
    db: Session,
    user_id: Optional[int],
    shift_date: datetime.date,
    start_time: str,
    end_time: str,
) -> List[str]:
    from app.services.phenikaa_sync import is_class_scheduled_on_date

    q = db.query(SchoolClassSchedule).filter(SchoolClassSchedule.is_active == True)
    if user_id:
        q = q.filter(SchoolClassSchedule.user_id == user_id)
    else:
        q = q.filter(SchoolClassSchedule.user_id.is_(None))

    semester_start_date = datetime.date(2026, 11, 30)
    conflicts: List[str] = []
    s_start = (start_time or "10:00").strip()
    s_end = (end_time or "14:00").strip()
    for sc in q.all():
        if getattr(sc, "start_date", None) is None and shift_date < semester_start_date:
            continue
        if not is_class_scheduled_on_date(sc, shift_date):
            continue
        c_start = (sc.start_time or "07:00").strip()
        c_end = (sc.end_time or "09:40").strip()
        if s_start < c_end and s_end > c_start:
            room_txt = f", Phòng {sc.room}" if sc.room else ""
            conflicts.append(f"Trùng lịch học: {sc.course_name} ({c_start} - {c_end}{room_txt})")
    return conflicts


def _format_gig_shift_response(
    db: Session,
    sp: GigShiftPlan,
    jars_map: Optional[Dict[int, FinancialJar]] = None,
    subs_map: Optional[Dict[int, FinancialSubGoal]] = None,
) -> GigShiftPlanResponse:
    dow = sp.shift_date.weekday() + 2
    day_name = DAY_NAME_MAP.get(dow, f"Thứ {dow}")
    target = round(float(sp.target_amount or 0), 0)
    earned = round(float(sp.earned_amount or 0), 0)
    if sp.status in ("completed", "spent") and target <= 0:
        pct = 100.0
    elif target > 0:
        pct = round(min(100.0, max(0.0, (earned / target) * 100.0)), 1)
    else:
        pct = 0.0

    linked_jar = (
        jars_map.get(sp.linked_jar_id)
        if jars_map is not None and sp.linked_jar_id
        else (db.query(FinancialJar).options(joinedload(FinancialJar.sub_goals)).filter(FinancialJar.id == sp.linked_jar_id).first() if sp.linked_jar_id else None)
    )
    linked_sub = (
        subs_map.get(sp.linked_sub_goal_id)
        if subs_map is not None and sp.linked_sub_goal_id
        else (db.query(FinancialSubGoal).filter(FinancialSubGoal.id == sp.linked_sub_goal_id).first() if sp.linked_sub_goal_id else None)
    )

    linked_goal_pct: Optional[float] = None
    if linked_sub:
        linked_goal_pct = _format_sub_goal_response(linked_sub).progress_percent
    elif linked_jar:
        linked_goal_pct = _format_jar_response(linked_jar).progress_percent

    conflicts = _detect_school_conflicts_for_shift(
        db, sp.user_id, sp.shift_date, sp.start_time, sp.end_time
    )

    return GigShiftPlanResponse(
        id=sp.id,
        user_id=sp.user_id,
        shift_date=sp.shift_date,
        day_name=day_name,
        title=sp.title,
        icon=sp.icon or "🛵",
        start_time=sp.start_time or "10:00",
        end_time=sp.end_time or "14:00",
        target_amount=target,
        earned_amount=earned,
        progress_percent=pct,
        purpose_type=sp.purpose_type or "EXPENSE_EVENT",
        linked_jar_id=sp.linked_jar_id,
        linked_jar_name=linked_jar.name if linked_jar else None,
        linked_sub_goal_id=sp.linked_sub_goal_id,
        linked_sub_goal_title=linked_sub.title if linked_sub else None,
        linked_goal_progress_percent=linked_goal_pct,
        status=sp.status or "planned",
        is_expense_settled=bool(sp.is_expense_settled),
        note=sp.note,
        school_conflicts=conflicts,
        completed_at=sp.completed_at,
        created_at=sp.created_at,
        updated_at=sp.updated_at,
    )


def complete_gig_shift_record(
    db: Session,
    sp: GigShiftPlan,
    earned_amount: float,
    surplus_destination_jar_id: Optional[int] = None,
    settle_expense_now: bool = False,
    note: Optional[str] = None,
    user: Optional[User] = None,
) -> Dict[str, Any]:
    """Chốt ca chạy theo ngày và tự động hạch toán tiền vào đúng mục đích."""
    if sp.status in ("completed", "spent"):
        raise HTTPException(status_code=400, detail="Ca chạy này đã được chốt trước đó rồi!")

    earned = _validate_positive_money(earned_amount, "Số tiền thực tế kiếm được")
    now = vn_now()
    user_id = sp.user_id

    jars = _get_or_create_default_jars(db, user_id)
    living_jar = next((j for j in jars if j.jar_type == "LIVING"), jars[0] if jars else None)
    tet_jar = next((j for j in jars if j.jar_type == "TET"), None)

    summary_msg = ""
    if sp.purpose_type == "SAVINGS_GOAL":
        sg = db.query(FinancialSubGoal).filter(FinancialSubGoal.id == sp.linked_sub_goal_id).first() if sp.linked_sub_goal_id else None
        dest_jar = None
        if sg:
            dest_jar = db.query(FinancialJar).options(joinedload(FinancialJar.sub_goals)).filter(FinancialJar.id == sg.jar_id).first()
            sg.saved_amount = round(float(sg.saved_amount or 0) + earned, 0)
            if sg.target_amount and sg.target_amount > 0 and sg.saved_amount >= sg.target_amount:
                sg.is_completed = True
                sg.completed_at = sg.completed_at or now
            sg.updated_at = now
            if dest_jar:
                dest_jar.updated_at = now
                db.add(JarTransaction(
                    jar_id=dest_jar.id,
                    user_id=user_id,
                    amount=earned,
                    transaction_type="INCOME_GIG",
                    category="ca_chay_muc_tieu",
                    description=f"Ca chạy ({sp.title}) -> Góp vào mục tiêu con: {sg.title}",
                    transaction_time=now,
                ))
            summary_msg = f"Đã chốt ca +{earned:,.0f}đ và cộng thẳng vào mục tiêu '{sg.title}' ({int(sg.saved_amount):,.0f}đ / {int(sg.target_amount):,.0f}đ)!"
        else:
            if sp.linked_jar_id:
                dest_jar = db.query(FinancialJar).options(joinedload(FinancialJar.sub_goals)).filter(FinancialJar.id == sp.linked_jar_id).first()
            if not dest_jar:
                dest_jar = tet_jar or living_jar
            if dest_jar:
                dest_jar.current_balance = round(float(dest_jar.current_balance or 0) + earned, 0)
                dest_jar.updated_at = now
                db.add(JarTransaction(
                    jar_id=dest_jar.id,
                    user_id=user_id,
                    amount=earned,
                    transaction_type="INCOME_GIG",
                    category="ca_chay_muc_tieu",
                    description=f"Ca chạy ({sp.title}) -> Nạp vào {dest_jar.name}",
                    transaction_time=now,
                ))
                summary_msg = f"Đã chốt ca +{earned:,.0f}đ và cộng thẳng vào '{dest_jar.name}'!"
    else:
        # EXPENSE_EVENT (VD: Đóng quỹ đá bóng 400k, Đi ăn cưới bạn/chị)
        target_val = round(float(sp.target_amount or 0), 0)
        surplus = max(0.0, earned - target_val) if target_val > 0 else 0.0
        surplus_jar = None
        if surplus > 0 and surplus_destination_jar_id:
            surplus_jar = db.query(FinancialJar).filter(FinancialJar.id == surplus_destination_jar_id).first()
            if surplus_jar and user is not None:
                _verify_resource_ownership(surplus_jar, user)

        living_credit = earned - surplus if (surplus > 0 and surplus_jar) else earned
        if living_jar and living_credit > 0:
            living_jar.current_balance = round(float(living_jar.current_balance or 0) + living_credit, 0)
            living_jar.updated_at = now
            db.add(JarTransaction(
                jar_id=living_jar.id,
                user_id=user_id,
                amount=living_credit,
                transaction_type="INCOME_GIG",
                category="ca_chay_su_kien",
                description=f"Thu nhập ca chạy cho: {sp.title}",
                transaction_time=now,
            ))

        if surplus > 0 and surplus_jar:
            surplus_jar.current_balance = round(float(surplus_jar.current_balance or 0) + surplus, 0)
            surplus_jar.updated_at = now
            db.add(JarTransaction(
                jar_id=surplus_jar.id,
                user_id=user_id,
                amount=surplus,
                transaction_type="INCOME_GIG",
                category="ca_chay_du",
                description=f"Tiền dư vượt chỉ tiêu từ ca: {sp.title}",
                transaction_time=now,
            ))

        if settle_expense_now and living_jar:
            spend_amt = target_val if (target_val > 0 and target_val <= earned) else living_credit
            living_jar.current_balance = round(float(living_jar.current_balance or 0) - spend_amt, 0)
            db.add(JarTransaction(
                jar_id=living_jar.id,
                user_id=user_id,
                amount=-spend_amt,
                transaction_type="EXPENSE",
                category="su_kien",
                description=f"Chi hoàn tất mục tiêu ca chạy: {sp.title}",
                transaction_time=now,
            ))
            sp.is_expense_settled = True

        summary_msg = f"Đã chốt ca +{earned:,.0f}đ cho '{sp.title}'!"
        if surplus > 0 and surplus_jar:
            summary_msg += f" Phần vượt chỉ tiêu +{surplus:,.0f}đ đã nạp sang '{surplus_jar.name}'."
        if sp.is_expense_settled:
            summary_msg += " Đã ghi nhận tất toán khoản chi luôn!"

    sp.earned_amount = earned
    sp.status = "spent" if sp.is_expense_settled else "completed"
    sp.completed_at = now
    if note:
        sp.note = note.strip()
    sp.updated_at = now

    db.commit()
    db.refresh(sp)
    return {
        "status": "success",
        "message": summary_msg,
        "shift": _format_gig_shift_response(db, sp),
    }


@router.get("/gig-shifts", response_model=List[GigShiftPlanResponse])
def list_gig_shifts(
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Lấy danh sách các ca chạy theo ngày của người dùng."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    today = vn_today()
    s_date = start_date or (today - datetime.timedelta(days=3))
    e_date = end_date or (today + datetime.timedelta(days=30))

    q = db.query(GigShiftPlan).filter(
        GigShiftPlan.shift_date >= s_date,
        GigShiftPlan.shift_date <= e_date,
    )
    if user_id:
        q = q.filter(GigShiftPlan.user_id == user_id)
    else:
        q = q.filter(GigShiftPlan.user_id.is_(None))

    shifts = q.order_by(GigShiftPlan.shift_date.asc(), GigShiftPlan.start_time.asc(), GigShiftPlan.id.asc()).all()
    jar_ids = {s.linked_jar_id for s in shifts if s.linked_jar_id}
    sub_ids = {s.linked_sub_goal_id for s in shifts if s.linked_sub_goal_id}
    jars_map = {
        j.id: j
        for j in db.query(FinancialJar).options(joinedload(FinancialJar.sub_goals)).filter(FinancialJar.id.in_(jar_ids)).all()
    } if jar_ids else {}
    subs_map = {
        sg.id: sg
        for sg in db.query(FinancialSubGoal).filter(FinancialSubGoal.id.in_(sub_ids)).all()
    } if sub_ids else {}

    return [_format_gig_shift_response(db, s, jars_map=jars_map, subs_map=subs_map) for s in shifts]


@router.post("/gig-shifts", response_model=GigShiftPlanResponse, status_code=201)
def create_gig_shift(
    payload: GigShiftPlanCreate,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Lên lịch một ca chạy theo ngày (chi sự kiện hoặc góp vào quỹ tiết kiệm)."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    clean_title = (payload.title or "").strip()
    if not clean_title:
        raise HTTPException(status_code=400, detail="Tên mục đích ca chạy không được để trống!")
    if len(clean_title) > 150:
        raise HTTPException(status_code=400, detail="Tên ca chạy không được vượt quá 150 ký tự!")

    s_time = (payload.start_time or "10:00").strip()
    e_time = (payload.end_time or "14:00").strip()
    if s_time >= e_time:
        raise HTTPException(status_code=400, detail="Giờ bắt đầu ca chạy phải sớm hơn giờ kết thúc!")

    target_amt = round(float(payload.target_amount or 0), 0)
    if target_amt < 0 or target_amt > 500_000_000:
        raise HTTPException(status_code=400, detail="Chỉ tiêu ca chạy không hợp lệ!")

    purpose = payload.purpose_type if payload.purpose_type in ("EXPENSE_EVENT", "SAVINGS_GOAL") else "EXPENSE_EVENT"
    linked_jar_id = payload.linked_jar_id
    linked_sub_id = payload.linked_sub_goal_id
    now = vn_now()

    # Hỗ trợ tạo nhanh Quỹ / Mục tiêu tiết kiệm mới ngay lúc lên lịch ca chạy (VD: Mua giày cho bố 1tr)
    if purpose == "SAVINGS_GOAL" and payload.auto_create_goal_title and payload.auto_create_goal_title.strip():
        goal_title = payload.auto_create_goal_title.strip()
        goal_target = _validate_positive_money(payload.auto_create_goal_target or target_amt or 1000000, "Số tiền quỹ mới")
        if payload.auto_create_parent_jar_id:
            parent_jar = db.query(FinancialJar).filter(FinancialJar.id == payload.auto_create_parent_jar_id).first()
            if not parent_jar:
                raise HTTPException(status_code=404, detail="Không tìm thấy hũ cha để tạo mục tiêu con!")
            _verify_resource_ownership(parent_jar, user)
            new_sg = FinancialSubGoal(
                jar_id=parent_jar.id,
                user_id=user_id,
                title=goal_title,
                target_amount=goal_target,
                saved_amount=0.0,
                icon=(payload.icon or "🎯").strip() or "🎯",
                is_completed=False,
                created_at=now,
                updated_at=now,
            )
            db.add(new_sg)
            db.flush()
            linked_jar_id = parent_jar.id
            linked_sub_id = new_sg.id
        else:
            new_jar = FinancialJar(
                user_id=user_id,
                name=goal_title,
                jar_type="CUSTOM",
                target_amount=goal_target,
                current_balance=0.0,
                icon=(payload.icon or "🎯").strip() or "🎯",
                color="#10B981",
                note=f"Tạo từ lịch ca chạy ({payload.shift_date.isoformat()})",
                created_at=now,
                updated_at=now,
            )
            db.add(new_jar)
            db.flush()
            linked_jar_id = new_jar.id
            linked_sub_id = None
    else:
        if linked_sub_id:
            sg = db.query(FinancialSubGoal).filter(FinancialSubGoal.id == linked_sub_id).first()
            if not sg:
                raise HTTPException(status_code=404, detail="Không tìm thấy mục tiêu con đã chọn!")
            _verify_resource_ownership(sg, user)
            linked_jar_id = sg.jar_id
        elif linked_jar_id:
            j = db.query(FinancialJar).filter(FinancialJar.id == linked_jar_id).first()
            if not j:
                raise HTTPException(status_code=404, detail="Không tìm thấy hũ mục tiêu đã chọn!")
            _verify_resource_ownership(j, user)

    sp = GigShiftPlan(
        user_id=user_id,
        shift_date=payload.shift_date,
        title=clean_title,
        icon=(payload.icon or "🛵").strip() or "🛵",
        start_time=s_time,
        end_time=e_time,
        target_amount=target_amt,
        earned_amount=0.0,
        purpose_type=purpose,
        linked_jar_id=linked_jar_id,
        linked_sub_goal_id=linked_sub_id,
        status="planned",
        is_expense_settled=False,
        note=payload.note.strip() if payload.note else None,
        created_at=now,
        updated_at=now,
    )
    db.add(sp)
    db.commit()
    db.refresh(sp)
    return _format_gig_shift_response(db, sp)


@router.put("/gig-shifts/{shift_id}", response_model=GigShiftPlanResponse)
def update_gig_shift(
    shift_id: int,
    payload: GigShiftPlanUpdate,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Chỉnh sửa thông tin ca chạy theo ngày."""
    sp = db.query(GigShiftPlan).filter(GigShiftPlan.id == shift_id).first()
    if not sp:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca chạy!")
    _verify_resource_ownership(sp, user)

    if payload.shift_date is not None:
        sp.shift_date = payload.shift_date
    if payload.title is not None:
        clean_t = payload.title.strip()
        if not clean_t:
            raise HTTPException(status_code=400, detail="Tên ca chạy không được để trống!")
        sp.title = clean_t
    if payload.icon is not None:
        sp.icon = payload.icon.strip() or "🛵"
    new_s = payload.start_time.strip() if payload.start_time is not None else sp.start_time
    new_e = payload.end_time.strip() if payload.end_time is not None else sp.end_time
    if new_s >= new_e:
        raise HTTPException(status_code=400, detail="Giờ bắt đầu phải sớm hơn giờ kết thúc!")
    sp.start_time = new_s
    sp.end_time = new_e
    if payload.target_amount is not None:
        if payload.target_amount < 0:
            raise HTTPException(status_code=400, detail="Chỉ tiêu không được âm!")
        sp.target_amount = round(float(payload.target_amount), 0)
    if payload.purpose_type in ("EXPENSE_EVENT", "SAVINGS_GOAL"):
        sp.purpose_type = payload.purpose_type
    if payload.linked_sub_goal_id is not None:
        if payload.linked_sub_goal_id == 0:
            sp.linked_sub_goal_id = None
        else:
            sg = db.query(FinancialSubGoal).filter(FinancialSubGoal.id == payload.linked_sub_goal_id).first()
            if not sg:
                raise HTTPException(status_code=404, detail="Không tìm thấy mục tiêu con!")
            _verify_resource_ownership(sg, user)
            sp.linked_sub_goal_id = sg.id
            sp.linked_jar_id = sg.jar_id
    elif payload.linked_jar_id is not None:
        if payload.linked_jar_id == 0:
            sp.linked_jar_id = None
        else:
            j = db.query(FinancialJar).filter(FinancialJar.id == payload.linked_jar_id).first()
            if not j:
                raise HTTPException(status_code=404, detail="Không tìm thấy hũ mục tiêu!")
            _verify_resource_ownership(j, user)
            sp.linked_jar_id = j.id
    if payload.status in ("planned", "completed", "spent", "skipped"):
        sp.status = payload.status
    if payload.note is not None:
        sp.note = payload.note.strip() or None

    sp.updated_at = vn_now()
    db.commit()
    db.refresh(sp)
    return _format_gig_shift_response(db, sp)


@router.delete("/gig-shifts/{shift_id}")
def delete_gig_shift(
    shift_id: int,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Xóa một ca chạy theo ngày khỏi lịch."""
    sp = db.query(GigShiftPlan).filter(GigShiftPlan.id == shift_id).first()
    if not sp:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca chạy!")
    _verify_resource_ownership(sp, user)
    title = sp.title
    db.delete(sp)
    db.commit()
    return {"status": "success", "message": f"Đã xóa ca chạy '{title}'."}


@router.post("/gig-shifts/{shift_id}/complete")
def complete_gig_shift(
    shift_id: int,
    payload: GigShiftCompleteRequest,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Chốt ca chạy theo ngày và hạch toán tiền về đúng mục đích / quỹ liên kết."""
    sp = db.query(GigShiftPlan).filter(GigShiftPlan.id == shift_id).first()
    if not sp:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca chạy!")
    _verify_resource_ownership(sp, user)
    return complete_gig_shift_record(
        db=db,
        sp=sp,
        earned_amount=payload.earned_amount,
        surplus_destination_jar_id=payload.surplus_destination_jar_id,
        settle_expense_now=payload.settle_expense_now,
        note=payload.note,
        user=user,
    )


@router.post("/gig-shifts/{shift_id}/settle-expense")
def settle_gig_shift_expense(
    shift_id: int,
    payload: GigShiftSettleExpenseRequest,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Đánh dấu đã đem tiền ca chạy đi đóng quỹ / đi ăn cưới (ghi nhận khoản chi đối ứng)."""
    sp = db.query(GigShiftPlan).filter(GigShiftPlan.id == shift_id).first()
    if not sp:
        raise HTTPException(status_code=404, detail="Không tìm thấy ca chạy!")
    _verify_resource_ownership(sp, user)
    if sp.is_expense_settled:
        raise HTTPException(status_code=400, detail="Khoản chi của ca chạy này đã được tất toán rồi!")

    default_spend = sp.target_amount if (sp.target_amount and sp.target_amount > 0) else sp.earned_amount
    spend_amt = _validate_positive_money(payload.spent_amount or default_spend, "Số tiền thực chi")

    jars = _get_or_create_default_jars(db, sp.user_id)
    living_jar = next((j for j in jars if j.jar_type == "LIVING"), jars[0] if jars else None)
    if not living_jar:
        raise HTTPException(status_code=400, detail="Không tìm thấy Quỹ Sinh Hoạt để ghi nhận chi!")

    now = vn_now()
    living_jar.current_balance = round(float(living_jar.current_balance or 0) - spend_amt, 0)
    living_jar.updated_at = now
    desc_txt = (payload.note or "").strip() or f"Chi cho mục tiêu ca chạy: {sp.title}"
    db.add(JarTransaction(
        jar_id=living_jar.id,
        user_id=sp.user_id,
        amount=-spend_amt,
        transaction_type="EXPENSE",
        category="su_kien",
        description=desc_txt,
        transaction_time=now,
    ))
    sp.is_expense_settled = True
    sp.status = "spent"
    sp.updated_at = now
    db.commit()
    db.refresh(sp)
    return {
        "status": "success",
        "message": f"Đã tất toán khoản chi -{spend_amt:,.0f}đ cho '{sp.title}'!",
        "shift": _format_gig_shift_response(db, sp),
    }


# --- 4. DUAL COACH ADVICE ENGINE ---

@router.get("/dual-coach-advice", response_model=DualCoachAdviceResponse)
def get_dual_coach_advice(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """
    Trợ lý AI Dual-Coach:
    - Vừa phân tích chỉ tiêu kiếm tiền ca chạy 10h-14h và tiến độ tích lũy Hũ Tết.
    - Vừa đôn đốc giữ đúng kỷ luật thời gian, trở về lúc 15h để tập trung học trường & Fullstack / Tiếng Anh.
    """
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None
    today = vn_today()
    current_time_str = vn_now().strftime("%H:%M")

    plan = _get_or_create_tet_plan(db, user_id)
    plan_info = _format_plan_response(plan, db, user_id)

    # Lấy lịch học hôm nay của người dùng
    weekday_vn = today.weekday() + 2  # Thứ 2 = 2, Thứ 7 = 7, CN = 8
    today_classes = []
    if user_id:
        today_classes = db.query(SchoolClassSchedule).filter(
            SchoolClassSchedule.user_id == user_id,
            SchoolClassSchedule.day_of_week == weekday_vn,
            SchoolClassSchedule.is_active == True,
        ).order_by(SchoolClassSchedule.start_time.asc()).all()

    school_label = (
        today_classes[0].school_name
        if today_classes and getattr(today_classes[0], "school_name", None)
        else "Trường học"
    )

    # Xây dựng bảng thời gian biểu mẫu trong ngày
    schedule_blocks = []

    # 1. Lớp học buổi sáng (nếu có)
    for c in today_classes:
        if c.start_time < "12:00":
            schedule_blocks.append({
                "time": f"{c.start_time} - {c.end_time}",
                "title": f"Lớp học: {c.course_name}",
                "tag": c.school_name or "Giảng đường",
                "room": c.room or "Giảng đường",
                "color": "#3B82F6",
            })

    # 2. Ca kiếm tiền / Ca làm việc (chỉ hiển thị nếu user BẬT shift_enabled)
    if plan.shift_enabled:
        s_name = plan.shift_name or "Ca kiếm tiền"
        schedule_blocks.append({
            "time": f"{plan.daily_shift_start} - {plan.daily_shift_end}",
            "title": f"🛵 {s_name} ({plan.daily_shift_start} - {plan.daily_shift_end})",
            "tag": "Kiếm tiền",
            "room": "Nơi làm việc",
            "color": "#10B981",
        })
        schedule_blocks.append({
            "time": f"{plan.daily_shift_end} - {plan.home_arrival_time}",
            "title": "🏠 Về nhà, ăn uống & nghỉ ngơi hồi phục",
            "tag": "Nghỉ ngơi",
            "room": "Tại nhà",
            "color": "#F59E0B",
        })
    else:
        morning_class = next((c for c in today_classes if c.start_time < "12:00"), None)
        if not morning_class:
            schedule_blocks.append({
                "time": "08:30 - 11:30",
                "title": "🎯 Khung tập trung buổi sáng: Hoàn thành việc quan trọng (Deep Work)",
                "tag": "Tập trung",
                "room": "Bàn làm việc",
                "color": "#10B981",
            })
        schedule_blocks.append({
            "time": "11:30 - 13:30",
            "title": "🥗 Ăn trưa, thư giãn & nghỉ ngơi hồi phục năng lượng",
            "tag": "Nghỉ ngơi",
            "room": "Tại nhà",
            "color": "#F59E0B",
        })

    # 3. Lớp học buổi chiều (nếu có)
    afternoon_class = next((c for c in today_classes if c.start_time >= "12:00"), None)
    if afternoon_class:
        schedule_blocks.append({
            "time": f"{afternoon_class.start_time} - {afternoon_class.end_time}",
            "title": f"Lớp học: {afternoon_class.course_name}",
            "tag": afternoon_class.school_name or "Giảng đường",
            "room": afternoon_class.room or "Giảng đường",
            "color": "#3B82F6",
        })

    # 4. Kỹ năng trọng tâm / Khung tự học
    skill_title = getattr(plan, "primary_skill_focus", None)
    if not skill_title and user_id:
        from app.models import StudyGoal
        g = db.query(StudyGoal).filter(StudyGoal.user_id == user_id, StudyGoal.is_completed == False).first()
        if g:
            skill_title = g.title
    if not skill_title:
        skill_title = "Phát triển kỹ năng & Tự học tập trung"

    schedule_blocks.append({
        "time": "15:00 - 18:00" if plan.shift_enabled else "14:00 - 17:30",
        "title": f"💻 Khung học tập trung: {skill_title}",
        "tag": "Phát triển bản thân",
        "room": "Góc học tập",
        "color": "#8B5CF6",
    })

    # 5. Buổi tối ôn bài & làm bài tập
    schedule_blocks.append({
        "time": "19:30 - 22:30",
        "title": "📚 Ôn tập kiến thức, làm bài tập & Pomodoro hoàn thành Deadline",
        "tag": "Học tập",
        "room": "Bàn học",
        "color": "#6366F1",
    })

    # Lời khuyên tài chính
    target_k = plan_info.daily_target_needed / 1000.0
    earned_k = plan_info.today_earned / 1000.0
    days_left = plan_info.days_remaining
    plan_title = plan_info.plan_name or "Mục tiêu tài chính"

    if plan.shift_enabled:
        s_title = plan.shift_name or "ca làm việc"
        if plan_info.is_target_met_today:
            fin_advice = (
                f"🎉 Hôm nay bạn đã kiếm được {earned_k:,.0f}k, hoàn thành xuất sắc chỉ tiêu ngày ({target_k:,.0f}k)! "
                f"Hãy nghỉ ngơi đúng giờ ({plan.daily_shift_end}), không làm quá sức để giữ gìn sức khỏe nhé!"
            )
        elif earned_k > 0:
            fin_advice = (
                f"Hôm nay bạn đã kiếm được {earned_k:,.0f}k / {target_k:,.0f}k chỉ tiêu cho {plan_title}. "
                f"Chỉ cần duy trì đều đặn mỗi ngày là bạn sẽ sớm đạt mục tiêu {plan_info.tet_target_amount:,.0f}đ!"
            )
        else:
            fin_advice = (
                f"Chỉ tiêu hôm nay cho {plan_title}: {s_title} ({plan.daily_shift_start} - {plan.daily_shift_end}) cần tích lũy khoảng {target_k:,.0f}k. "
                f"Hãy chuẩn bị sẵn sàng và giữ an toàn trên đường nhé!"
            )
    else:
        fin_advice = (
            f"Kế hoạch '{plan_title}': Mục tiêu tích lũy {plan_info.tet_target_amount:,.0f}đ (còn {days_left} ngày). "
            f"Chỉ tiêu phân bổ mỗi ngày khoảng {target_k:,.0f}k. Hãy duy trì chi tiêu trong hạn mức các Hũ sinh hoạt để đảm bảo số tiền tiết kiệm!"
        )

    # Lời khuyên học tập & phát triển kỹ năng
    class_note = (
        f" Hôm nay bạn có {len(today_classes)} tiết học tại {school_label}."
        if today_classes
        else " Hôm nay không có lịch học trường, rất thích hợp để tập trung cao độ vào các dự án cá nhân."
    )
    if plan.shift_enabled:
        study_advice = (
            f"Kỷ luật vàng: Kết thúc {plan.shift_name} lúc {plan.daily_shift_end} và có mặt tại nhà lúc {plan.home_arrival_time}.{class_note} "
            f"Dành trọn vẹn buổi chiều tối để rèn luyện: {skill_title}!"
        )
    else:
        study_advice = (
            f"Kỷ luật bản thân:{class_note} Dành các phiên Pomodoro chất lượng để tập trung phát triển: {skill_title}. "
            f"Kiên trì mỗi ngày là chìa khóa tạo nên sự bứt phá dài hạn!"
        )

    quotes = [
        "Kiếm tiền nuôi hiện tại, mài giũa kiến thức làm chủ tương lai.",
        "Chỉ tiêu hôm nay bạn làm chủ, tương lai ngày mai bạn kiến tạo!",
        "Kỷ luật là cây cầu nối giữa mục tiêu và thành tựu.",
        "Mỗi giờ tập trung hôm nay đều tích lũy thành tự do của ngày mai.",
    ]
    selected_quote = quotes[today.timetuple().tm_yday % len(quotes)]
    # Lựa chọn quote theo ngày trong năm
    selected_quote = quotes[today.timetuple().tm_yday % len(quotes)]

    return DualCoachAdviceResponse(
        financial_advice=fin_advice,
        study_skill_advice=study_advice,
        daily_schedule_summary=schedule_blocks,
        motivation_quote=selected_quote,
    )


# --- 5. SCHOOL SCHEDULE CRUD, BATCH IMPORT & ATTENDANCE ---

def _format_school_schedule_response(c: SchoolClassSchedule) -> SchoolScheduleItemResponse:
    return SchoolScheduleItemResponse(
        id=c.id,
        school_name=getattr(c, "school_name", None) or "Đại học Phenikaa",
        course_code=c.course_code,
        course_name=c.course_name,
        day_of_week=c.day_of_week,
        day_name=DAY_NAME_MAP.get(c.day_of_week, f"Thứ {c.day_of_week}"),
        start_period=getattr(c, "start_period", None),
        end_period=getattr(c, "end_period", None),
        start_time=c.start_time,
        end_time=c.end_time,
        room=c.room,
        lecturer=c.lecturer,
        semester=c.semester,
        class_format=getattr(c, "class_format", None),
        start_date=getattr(c, "start_date", None),
        end_date=getattr(c, "end_date", None),
        is_active=bool(c.is_active),
    )


@router.get("/school-schedule", response_model=List[SchoolScheduleItemResponse])
def get_school_schedules(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Lấy danh sách thời khóa biểu các môn học tại trường của người dùng."""
    from app.services.phenikaa_sync import DEFAULT_PHENIKAA_COURSES, trigger_phenikaa_sync

    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    try:
        query = db.query(SchoolClassSchedule).filter(SchoolClassSchedule.is_active == True)
        if user_id:
            query = query.filter(SchoolClassSchedule.user_id == user_id)
        else:
            query = query.filter(SchoolClassSchedule.user_id.is_(None))

        classes = query.order_by(
            SchoolClassSchedule.day_of_week.asc(),
            SchoolClassSchedule.start_time.asc()
        ).all()

        # Chỉ tự động đồng bộ thời khóa biểu Phenikaa cho tài khoản đã bật auto_sync_enabled (tránh áp đặt sang tài khoản khác)
        if not classes and user_id:
            from app.services.phenikaa_sync import get_or_create_sync_setting
            sync_st = get_or_create_sync_setting(db, user_id)
            if sync_st and sync_st.auto_sync_enabled:
                trigger_phenikaa_sync(db, user_id=user_id, force=True)
                classes = query.order_by(
                    SchoolClassSchedule.day_of_week.asc(),
                    SchoolClassSchedule.start_time.asc()
                ).all()

        return [_format_school_schedule_response(c) for c in classes]
    except Exception as e:
        logger.warning(f"Error querying school schedule: {e}")
        return []


@router.post("/school-schedule", response_model=SchoolScheduleItemResponse)
def add_school_schedule_item(
    payload: SchoolScheduleItemCreate,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Thêm một môn học vào thời khóa biểu."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    clean_course_name = payload.course_name.strip() if payload.course_name else ""
    if not clean_course_name:
        raise HTTPException(status_code=400, detail="Tên môn học không được để trống!")
    if len(clean_course_name) > 200:
        raise HTTPException(status_code=400, detail="Tên môn học không được vượt quá 200 ký tự!")

    if payload.day_of_week < 2 or payload.day_of_week > 8:
        raise HTTPException(status_code=400, detail="Thứ trong tuần phải từ Thứ 2 (2) đến Chủ Nhật (8)!")

    if payload.start_time and payload.end_time and payload.start_time >= payload.end_time:
        raise HTTPException(status_code=400, detail="Giờ bắt đầu học phải sớm hơn giờ kết thúc học (ví dụ: 07:00 đến 09:40)!")

    c = SchoolClassSchedule(
        user_id=user_id,
        school_name=payload.school_name or "Đại học Phenikaa",
        course_code=payload.course_code,
        course_name=clean_course_name,
        day_of_week=payload.day_of_week,
        start_period=payload.start_period,
        end_period=payload.end_period,
        start_time=payload.start_time,
        end_time=payload.end_time,
        room=payload.room,
        lecturer=payload.lecturer,
        semester=payload.semester,
        class_format=payload.class_format,
        start_date=payload.start_date,
        end_date=payload.end_date,
        is_active=True,
    )
    db.add(c)
    db.commit()
    db.refresh(c)

    return _format_school_schedule_response(c)


@router.put("/school-schedule/{item_id}", response_model=SchoolScheduleItemResponse)
def update_school_schedule_item(
    item_id: int,
    payload: SchoolScheduleItemUpdate,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Cập nhật thông tin một môn học (giờ, phòng, giảng viên, khung ngày học)."""
    item = db.query(SchoolClassSchedule).filter(SchoolClassSchedule.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Không tìm thấy môn học!")
    _verify_resource_ownership(item, user)

    updates = payload.model_dump(exclude_unset=True)
    if "course_name" in updates and updates["course_name"] is not None:
        clean_name = updates["course_name"].strip()
        if not clean_name:
            raise HTTPException(status_code=400, detail="Tên môn học không được để trống!")
        updates["course_name"] = clean_name
    if "day_of_week" in updates and updates["day_of_week"] is not None:
        if updates["day_of_week"] < 2 or updates["day_of_week"] > 8:
            raise HTTPException(status_code=400, detail="Thứ trong tuần phải từ 2 đến 8!")

    new_start = updates.get("start_time", item.start_time)
    new_end = updates.get("end_time", item.end_time)
    if new_start and new_end and new_start >= new_end:
        raise HTTPException(status_code=400, detail="Giờ bắt đầu học phải sớm hơn giờ kết thúc!")

    for field, val in updates.items():
        setattr(item, field, val)

    db.commit()
    db.refresh(item)
    return _format_school_schedule_response(item)


@router.delete("/school-schedule/{item_id}")
def delete_school_schedule_item(
    item_id: int,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Xóa một môn học khỏi thời khóa biểu."""
    item = db.query(SchoolClassSchedule).filter(SchoolClassSchedule.id == item_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Không tìm thấy môn học!")
    _verify_resource_ownership(item, user)

    db.delete(item)
    db.commit()
    return {"status": "success", "message": f"Đã xóa môn {item.course_name} khỏi thời khóa biểu."}


@router.post("/school-schedule/batch-import")
def batch_import_school_schedule(
    items: List[SchoolScheduleItemCreate],
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Import hàng loạt môn học từ thời khóa biểu."""
    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    created_count = 0
    for it in items:
        c = SchoolClassSchedule(
            user_id=user_id,
            school_name=it.school_name or "Đại học Phenikaa",
            course_code=it.course_code,
            course_name=it.course_name.strip(),
            day_of_week=it.day_of_week,
            start_period=it.start_period,
            end_period=it.end_period,
            start_time=it.start_time,
            end_time=it.end_time,
            room=it.room,
            lecturer=it.lecturer,
            semester=it.semester,
            class_format=it.class_format,
            start_date=it.start_date,
            end_date=it.end_date,
            is_active=True,
        )
        db.add(c)
        created_count += 1

    db.commit()
    return {"status": "success", "imported_count": created_count, "message": f"Đã import thành công {created_count} môn học."}


@router.post("/school-schedule/import-phenikaa-text")
def import_phenikaa_timetable_from_text(
    payload: SchoolPasteImportRequest,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Phân tích & đồng bộ thời khóa biểu dán trực tiếp từ Cổng Đào Tạo Phenikaa."""
    from app.services.phenikaa_sync import parse_phenikaa_timetable_text, diff_and_update_schedule

    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    parsed = parse_phenikaa_timetable_text(
        payload.raw_text,
        school_name=payload.school_name or "Đại học Phenikaa",
        semester=payload.semester or "Học kỳ 2 (2026-2027)",
    )
    if not parsed:
        raise HTTPException(
            status_code=400,
            detail="Không nhận diện được dòng lịch học nào! Hãy dán kèm Thứ (VD: Thứ 2, T4) và khung tiết/giờ (VD: Tiết 1-3 hoặc 07:00 - 09:40).",
        )

    if payload.replace_existing:
        del_q = db.query(SchoolClassSchedule)
        if user_id:
            del_q = del_q.filter(SchoolClassSchedule.user_id == user_id)
        else:
            del_q = del_q.filter(SchoolClassSchedule.user_id.is_(None))
        del_q.delete(synchronize_session=False)
        db.commit()

    changes = diff_and_update_schedule(db, user_id, parsed)
    return {
        "status": "success",
        "parsed_count": len(parsed),
        "changes": changes,
        "message": f"Đã nhận diện và đồng bộ {len(parsed)} môn học từ dữ liệu Phenikaa!",
    }


@router.get("/school-attendance", response_model=SchoolAttendanceSummaryResponse)
def get_school_attendance(
    start_date: Optional[datetime.date] = None,
    end_date: Optional[datetime.date] = None,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Lấy trạng thái điểm danh và thống kê chuyên cần trong khoảng ngày."""
    from app.services.phenikaa_sync import is_class_scheduled_on_date

    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    today = vn_today()
    monday = today - datetime.timedelta(days=today.weekday())
    s_date = start_date or monday
    e_date = end_date or (monday + datetime.timedelta(days=6))

    att_q = db.query(SchoolClassAttendance).filter(
        SchoolClassAttendance.class_date >= s_date,
        SchoolClassAttendance.class_date <= e_date,
    )
    sched_q = db.query(SchoolClassSchedule).filter(SchoolClassSchedule.is_active == True)
    if user_id:
        att_q = att_q.filter(SchoolClassAttendance.user_id == user_id)
        sched_q = sched_q.filter(SchoolClassSchedule.user_id == user_id)
    else:
        att_q = att_q.filter(SchoolClassAttendance.user_id.is_(None))
        sched_q = sched_q.filter(SchoolClassSchedule.user_id.is_(None))

    records = att_q.order_by(SchoolClassAttendance.class_date.asc()).all()
    schedules = sched_q.all()
    record_map = {(r.schedule_id, r.class_date): r for r in records}

    semester_start_date = datetime.date(2026, 11, 30)
    total_scheduled = 0
    attended_count = 0
    absent_count = 0
    cancelled_count = 0

    curr_d = s_date
    while curr_d <= e_date:
        for sc in schedules:
            if getattr(sc, "start_date", None) is None and curr_d < semester_start_date:
                continue
            if not is_class_scheduled_on_date(sc, curr_d):
                continue
            rec = record_map.get((sc.id, curr_d))
            st = rec.status if rec else "pending"
            if st == "cancelled":
                cancelled_count += 1
                continue
            total_scheduled += 1
            if st == "attended":
                attended_count += 1
            elif st == "absent":
                absent_count += 1
        curr_d += datetime.timedelta(days=1)

    rate = round((attended_count / total_scheduled) * 100, 1) if total_scheduled > 0 else 0.0
    return SchoolAttendanceSummaryResponse(
        start_date=s_date,
        end_date=e_date,
        items=[
            SchoolAttendanceItemResponse(
                id=r.id,
                schedule_id=r.schedule_id,
                class_date=r.class_date,
                status=r.status or "pending",
                checked_in_at=r.checked_in_at,
                override_room=r.override_room,
                override_time=r.override_time,
                note=r.note,
            )
            for r in records
        ],
        attended_count=attended_count,
        absent_count=absent_count,
        cancelled_count=cancelled_count,
        total_scheduled=total_scheduled,
        attendance_rate=rate,
    )


@router.post("/school-attendance/toggle", response_model=SchoolAttendanceItemResponse)
def toggle_school_attendance(
    payload: SchoolAttendanceToggleRequest,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Tick / cập nhật trạng thái điểm danh hoặc đổi phòng, nghỉ học cho 1 buổi cụ thể."""
    sched = db.query(SchoolClassSchedule).filter(SchoolClassSchedule.id == payload.schedule_id).first()
    if not sched:
        raise HTTPException(status_code=404, detail="Không tìm thấy môn học trong thời khóa biểu!")
    _verify_resource_ownership(sched, user)

    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    att_q = db.query(SchoolClassAttendance).filter(
        SchoolClassAttendance.schedule_id == payload.schedule_id,
        SchoolClassAttendance.class_date == payload.class_date,
    )
    if user_id:
        att_q = att_q.filter(SchoolClassAttendance.user_id == user_id)
    else:
        att_q = att_q.filter(SchoolClassAttendance.user_id.is_(None))
    record = att_q.first()

    valid_statuses = {"pending", "attended", "absent", "cancelled"}
    if payload.status is not None and payload.status not in valid_statuses:
        raise HTTPException(status_code=400, detail="Trạng thái điểm danh không hợp lệ!")

    if not record:
        new_status = payload.status or "attended"
        record = SchoolClassAttendance(
            user_id=user_id,
            schedule_id=payload.schedule_id,
            class_date=payload.class_date,
            status=new_status,
            checked_in_at=vn_now() if new_status == "attended" else None,
            override_room=payload.override_room,
            override_time=payload.override_time,
            note=payload.note,
        )
        db.add(record)
    else:
        if payload.status is None:
            new_status = "pending" if record.status == "attended" else "attended"
        else:
            new_status = payload.status
        record.status = new_status
        record.checked_in_at = vn_now() if new_status == "attended" else None
        if payload.override_room is not None:
            record.override_room = payload.override_room.strip() or None
        if payload.override_time is not None:
            record.override_time = payload.override_time.strip() or None
        if payload.note is not None:
            record.note = payload.note.strip() or None

    db.commit()
    db.refresh(record)
    return SchoolAttendanceItemResponse(
        id=record.id,
        schedule_id=record.schedule_id,
        class_date=record.class_date,
        status=record.status,
        checked_in_at=record.checked_in_at,
        override_room=record.override_room,
        override_time=record.override_time,
        note=record.note,
    )


# --- 6. PHENIKAA 2-WEEK AUTO SYNC ENDPOINTS ---

@router.get("/phenikaa/sync-status", response_model=PhenikaaSyncStatusResponse)
def get_phenikaa_sync_status(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Lấy trạng thái và tiến độ đếm ngược chu kỳ đồng bộ thời khóa biểu 2 tuần/lần."""
    from app.services.phenikaa_sync import get_or_create_sync_setting, check_if_sync_due

    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None
    setting = get_or_create_sync_setting(db, user_id)

    today = vn_today()
    next_date = setting.next_sync_date or (today + datetime.timedelta(days=setting.sync_interval_days))
    days_left = max(0, (next_date - today).days)
    is_due = check_if_sync_due(setting)

    return PhenikaaSyncStatusResponse(
        auto_sync_enabled=bool(setting.auto_sync_enabled),
        sync_interval_days=setting.sync_interval_days or 14,
        last_synced_at=setting.last_synced_at,
        next_sync_date=next_date,
        days_until_next_sync=days_left,
        is_due=is_due,
        last_sync_status=setting.last_sync_status or "SUCCESS",
        last_changes_summary=setting.last_changes_summary,
        student_id=setting.student_id or "23010720",
    )


@router.post("/phenikaa/trigger-sync", response_model=PhenikaaSyncTriggerResponse)
def trigger_manual_phenikaa_sync(
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Kích hoạt đồng bộ thời khóa biểu Phenikaa ngay lập tức (ép cập nhật)."""
    from app.services.phenikaa_sync import trigger_phenikaa_sync

    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None

    result = trigger_phenikaa_sync(db, user_id, force=True)
    return PhenikaaSyncTriggerResponse(
        success=result["success"],
        message=result["message"],
        synced_count=result["synced_count"],
        changes_detected=result["changes_detected"],
        next_sync_date=result["next_sync_date"],
    )


@router.put("/phenikaa/configure-sync")
def configure_phenikaa_sync(
    payload: PhenikaaSyncConfigRequest,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_current_user_optional),
):
    """Cấu hình chu kỳ tự động đồng bộ thời khóa biểu (bật/tắt, số ngày chu kỳ)."""
    from app.services.phenikaa_sync import get_or_create_sync_setting

    real_user = _get_real_user(user)
    user_id = real_user.id if real_user else None
    setting = get_or_create_sync_setting(db, user_id)

    if payload.auto_sync_enabled is not None:
        setting.auto_sync_enabled = payload.auto_sync_enabled
    if payload.sync_interval_days is not None:
        setting.sync_interval_days = max(1, min(60, payload.sync_interval_days))
        setting.next_sync_date = vn_today() + datetime.timedelta(days=setting.sync_interval_days)
    if payload.student_id is not None:
        setting.student_id = payload.student_id.strip()

    setting.updated_at = vn_now()
    db.commit()
    db.refresh(setting)

    return {
        "status": "success",
        "message": f"Đã cập nhật cấu hình tự động đồng bộ (Chu kỳ: {setting.sync_interval_days} ngày).",
        "auto_sync_enabled": setting.auto_sync_enabled,
        "sync_interval_days": setting.sync_interval_days,
        "next_sync_date": setting.next_sync_date.isoformat() if setting.next_sync_date else None,
    }

