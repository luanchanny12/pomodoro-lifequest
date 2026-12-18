"""
Engine Phân Tích Định Lượng & Dự Báo Đa Chiều (Multidimensional Deep Analytics & Forecasting Engine):
Tính toán 100% bằng Python chuẩn xác về mặt toán học trên dữ liệu thật của tài khoản trước khi đưa vào Gemini AI:
- Trục 1: Tài chính, Burn Rate (7d vs 30d), Day-of-Week Leak Detector, 3 Kịch bản về đích Hũ Tết, Áp lực Phí Cố Định 15 ngày.
- Trục 2: Học tập, Dự báo ngày hoàn thành (ETA) cho từng Mục tiêu lớn & Điểm rủi ro quá tải (Burnout Score 0-100) trong 5 ngày tới.
- Trục 3: Tương quan chéo (Trade-off Ngày chạy ship vs Giờ học) & Gợi ý phân bổ buổi trống 5 ngày tới.
"""
import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session, joinedload

from app.models import (
    DailyMatrixTask,
    FinancialJar,
    GigShiftPlan,
    JarTransaction,
    MonthlyFixedBill,
    SchoolClassSchedule,
    StudyGoal,
    StudySessionLog,
    TetEarningPlan,
)
from app.routers.focus.common import get_active_deduped_q1_tasks, vn_today
from app.services.phenikaa_sync import is_class_scheduled_on_date

DAY_NAMES_VN: Dict[int, str] = {
    2: "Thứ 2",
    3: "Thứ 3",
    4: "Thứ 4",
    5: "Thứ 5",
    6: "Thứ 6",
    7: "Thứ 7",
    8: "Chủ Nhật",
}

DEFAULT_GIG_SHIFT_INCOME = 350_000.0


def _tx_date(tx: JarTransaction) -> Optional[datetime.date]:
    dt = tx.transaction_time or tx.created_at
    if isinstance(dt, datetime.datetime):
        return dt.date()
    return dt


def compute_multidimensional_forecast(
    db: Session,
    user_id: Optional[int],
    ref_date: Optional[datetime.date] = None,
) -> Dict[str, Any]:
    """Tính toàn bộ chỉ số đa chiều & dự báo định lượng từ dữ liệu thật của user_id."""
    today = ref_date or vn_today()
    if not user_id:
        return {"has_data": False, "date": today.isoformat()}

    from app.routers.focus.finance_jars import (
        CASHFLOW_CATEGORY_LABELS,
        compute_cumulative_finance_summary,
        format_monthly_fixed_bill,
    )

    since_30 = today - datetime.timedelta(days=29)
    since_14 = today - datetime.timedelta(days=13)
    since_7 = today - datetime.timedelta(days=6)
    since_30_dt = datetime.datetime.combine(since_30, datetime.time.min)

    # ── TRỤC 1: TÀI CHÍNH, BURN RATE, DAY-OF-WEEK LEAK & 3 KỊCH BẢN HŨ TẾT ──
    txs_30d = (
        db.query(JarTransaction)
        .filter(
            JarTransaction.user_id == user_id,
            JarTransaction.transaction_time >= since_30_dt,
        )
        .order_by(JarTransaction.transaction_time.desc())
        .all()
    )

    exp_30d: List[JarTransaction] = []
    inc_30d: List[JarTransaction] = []
    gig_tx_amounts: List[float] = []
    gig_days: set = set()

    for t in txs_30d:
        amt = float(t.amount or 0)
        ttype = (t.transaction_type or "").upper()
        td = _tx_date(t)
        if amt < 0 and ttype == "EXPENSE":
            exp_30d.append(t)
        elif amt > 0 and ttype in ("INCOME", "INCOME_GIG"):
            inc_30d.append(t)
            if ttype == "INCOME_GIG" or (t.category or "").lower() == "chay_ship":
                gig_tx_amounts.append(amt)
                if td:
                    gig_days.add(td)

    total_exp_30d = round(sum(abs(float(t.amount or 0)) for t in exp_30d), 0)
    total_exp_7d = round(
        sum(abs(float(t.amount or 0)) for t in exp_30d if (_tx_date(t) or since_30) >= since_7),
        0,
    )
    total_inc_30d = round(sum(float(t.amount or 0) for t in inc_30d), 0)
    total_inc_14d = round(
        sum(float(t.amount or 0) for t in inc_30d if (_tx_date(t) or since_30) >= since_14),
        0,
    )

    burn_rate_30d = round(total_exp_30d / 30.0, 0)
    burn_rate_7d = round(total_exp_7d / 7.0, 0)
    burn_accel_pct = (
        round(((burn_rate_7d - burn_rate_30d) / burn_rate_30d) * 100.0, 1)
        if burn_rate_30d > 0
        else 0.0
    )

    # Top category 30d
    cat_totals: Dict[str, float] = {}
    dow_totals: Dict[int, float] = {}
    for t in exp_30d:
        abs_a = abs(float(t.amount or 0))
        ck = (t.category or "khac").strip().lower()
        if ck not in CASHFLOW_CATEGORY_LABELS:
            ck = "khac"
        cat_totals[ck] = cat_totals.get(ck, 0.0) + abs_a
        td = _tx_date(t)
        if td:
            dow_vn = td.weekday() + 2
            dow_totals[dow_vn] = dow_totals.get(dow_vn, 0.0) + abs_a

    top_cat_info: Optional[Dict[str, Any]] = None
    if cat_totals and total_exp_30d > 0:
        ck_top, ck_amt = max(cat_totals.items(), key=lambda kv: kv[1])
        top_cat_info = {
            "category": ck_top,
            "label": CASHFLOW_CATEGORY_LABELS.get(ck_top, "💡 Khác"),
            "amount": round(ck_amt, 0),
            "percent": round((ck_amt / total_exp_30d) * 100.0, 1),
        }

    dow_leak_info: Optional[Dict[str, Any]] = None
    if dow_totals and total_exp_30d > 0:
        dow_top, dow_amt = max(dow_totals.items(), key=lambda kv: kv[1])
        dow_leak_info = {
            "day_of_week": dow_top,
            "day_name": DAY_NAMES_VN.get(dow_top, f"Thứ {dow_top}"),
            "amount": round(dow_amt, 0),
            "percent": round((dow_amt / total_exp_30d) * 100.0, 1),
        }

    # Thu nhập trung bình / ca chạy thực tế (hoặc fallback 350,000đ)
    completed_shifts_30d = (
        db.query(GigShiftPlan)
        .filter(
            GigShiftPlan.user_id == user_id,
            GigShiftPlan.shift_date >= since_30,
            GigShiftPlan.status.in_(("completed", "spent")),
        )
        .all()
    )
    shift_samples = list(gig_tx_amounts)
    for gs in completed_shifts_30d:
        if gs.shift_date:
            gig_days.add(gs.shift_date)
        val = float(gs.actual_amount or gs.target_amount or 0)
        if val > 0:
            shift_samples.append(val)
    avg_shift_income = (
        round(sum(shift_samples) / len(shift_samples), 0)
        if len(shift_samples) >= 2
        else DEFAULT_GIG_SHIFT_INCOME
    )

    # 3 Kịch bản Dự báo Hũ Tết
    cum_fin = compute_cumulative_finance_summary(db, user_id, ref_date=today)
    plan = db.query(TetEarningPlan).filter(TetEarningPlan.user_id == user_id).first()
    tet_date = getattr(plan, "tet_date", None) if plan else None
    tet_earned = float(cum_fin["tet_jar_earned_total"])
    tet_target = float(cum_fin["tet_jar_target_amount"] or (getattr(plan, "tet_target_amount", 0) if plan else 0) or 0)
    tet_gap = max(0.0, round(tet_target - tet_earned, 0))
    days_to_tet = max(0, (tet_date - today).days) if tet_date else None
    weeks_to_tet = max(1.0, days_to_tet / 7.0) if days_to_tet is not None else 4.0

    # Tốc độ thu nhập thực tế theo tuần (lấy max giữa 14 ngày gần nhất và trung bình 30 ngày)
    weekly_inc_current = round(max(total_inc_14d / 2.0, total_inc_30d / 4.28), 0)
    top_cat_monthly_cut_20 = round((top_cat_info["amount"] * 0.20) if top_cat_info else 0.0, 0)
    weekly_savings_boost = round(top_cat_monthly_cut_20 / 4.28, 0)

    proj_a_at_tet = round(tet_earned + weekly_inc_current * weeks_to_tet, 0)
    weekly_b = round(weekly_inc_current + avg_shift_income + weekly_savings_boost, 0)
    proj_b_at_tet = round(tet_earned + weekly_b * weeks_to_tet, 0)
    weekly_c_needed = round(tet_gap / weeks_to_tet, 0) if tet_gap > 0 else 0.0
    shifts_per_week_c = round(weekly_c_needed / max(1.0, avg_shift_income), 1) if weekly_c_needed > 0 else 0.0

    tet_scenarios = {
        "tet_jar_name": cum_fin["tet_jar_name"],
        "tet_date": tet_date.isoformat() if tet_date else None,
        "days_to_tet": days_to_tet,
        "tet_earned": tet_earned,
        "tet_target": tet_target,
        "tet_gap": tet_gap,
        "avg_shift_income": avg_shift_income,
        "weekly_income_current": weekly_inc_current,
        "scenario_a_current": {
            "projected_at_tet": proj_a_at_tet,
            "gap_at_tet": round(tet_target - proj_a_at_tet, 0),
        },
        "scenario_b_balanced": {
            "weekly_rate": weekly_b,
            "projected_at_tet": proj_b_at_tet,
            "extra_cut_monthly": top_cat_monthly_cut_20,
        },
        "scenario_c_sprint": {
            "weekly_needed": weekly_c_needed,
            "shifts_per_week": shifts_per_week_c,
        },
    }

    # Áp lực Phí Cố Định 15 ngày tới
    fixed_bills = (
        db.query(MonthlyFixedBill)
        .filter(MonthlyFixedBill.user_id == user_id, MonthlyFixedBill.is_active == True)
        .all()
    )
    upcoming_fixed_15d: List[Dict[str, Any]] = []
    for fb in fixed_bills:
        info = format_monthly_fixed_bill(fb, ref_date=today)
        if info.days_until_due <= 15 and info.remaining_to_reserve > 0:
            upcoming_fixed_15d.append({
                "title": info.title,
                "next_due_date": info.next_due_date,
                "days_until_due": info.days_until_due,
                "remaining_to_reserve": info.remaining_to_reserve,
            })

    # ── TRỤC 2: HỌC TẬP, GOAL ETA FORECAST & BURNOUT SCORE 5 NGÀY TỚI ──
    sessions_30d = (
        db.query(StudySessionLog)
        .filter(StudySessionLog.user_id == user_id, StudySessionLog.session_date >= since_30)
        .all()
    )
    hours_by_day: Dict[datetime.date, float] = {}
    hours_by_goal_14d: Dict[Optional[int], float] = {}
    total_hours_14d = 0.0
    for s in sessions_30d:
        h = float(s.duration_hours or 0)
        if s.session_date:
            hours_by_day[s.session_date] = hours_by_day.get(s.session_date, 0.0) + h
            if s.session_date >= since_14:
                total_hours_14d += h
                gid = getattr(s, "goal_id", None)
                hours_by_goal_14d[gid] = hours_by_goal_14d.get(gid, 0.0) + h

    overall_daily_study_14d = round(total_hours_14d / 14.0, 2)
    goals = (
        db.query(StudyGoal)
        .filter(StudyGoal.user_id == user_id, StudyGoal.is_completed == False)
        .order_by(StudyGoal.id.asc())
        .all()
    )
    goal_etas: List[Dict[str, Any]] = []
    for g in goals[:8]:
        rem_h = max(0.0, round(float(g.target_hours or 0) - float(g.current_hours or 0), 1))
        if rem_h <= 0:
            continue
        goal_14d_h = hours_by_goal_14d.get(g.id, 0.0)
        vel = round(goal_14d_h / 14.0, 2) if goal_14d_h > 0 else overall_daily_study_14d
        eta_str = None
        days_vs_deadline = None
        if vel > 0:
            proj_days = int(round(rem_h / vel))
            eta_date = today + datetime.timedelta(days=min(proj_days, 3650))
            eta_str = eta_date.isoformat()
            if g.target_date:
                days_vs_deadline = (g.target_date - eta_date).days  # >0: kịp sớm, <0: trễ hạn
        goal_etas.append({
            "title": g.title,
            "remaining_hours": rem_h,
            "daily_velocity": vel,
            "projected_eta": eta_str,
            "target_date": g.target_date.isoformat() if g.target_date else None,
            "days_vs_deadline": days_vs_deadline,
        })

    # Burnout Score 5 ngày tới (0-100) + Buổi trống thực tế
    schedules = (
        db.query(SchoolClassSchedule)
        .filter(SchoolClassSchedule.user_id == user_id, SchoolClassSchedule.is_active == True)
        .all()
    )
    upcoming_shifts = (
        db.query(GigShiftPlan)
        .filter(
            GigShiftPlan.user_id == user_id,
            GigShiftPlan.shift_date >= today,
            GigShiftPlan.shift_date <= today + datetime.timedelta(days=4),
            GigShiftPlan.status != "skipped",
        )
        .all()
    )
    active_q1 = get_active_deduped_q1_tasks(db, user_id, min_date=today - datetime.timedelta(days=3))
    q1_pending_cnt = len(active_q1)

    semester_start = datetime.date(2026, 11, 30)
    burnout_5d: List[Dict[str, Any]] = []
    total_free_slots_5d = 0

    for offset in range(5):
        d = today + datetime.timedelta(days=offset)
        day_classes = [
            sc for sc in schedules
            if is_class_scheduled_on_date(sc, d)
            and (getattr(sc, "start_date", None) is not None or d >= semester_start)
        ]
        day_shifts = [sp for sp in upcoming_shifts if sp.shift_date == d]

        busy_periods = set()
        for sc in day_classes:
            try:
                hr = int((sc.start_time or "08:00").split(":")[0])
            except Exception:
                hr = 8
            busy_periods.add("Sáng" if hr < 12 else ("Chiều" if hr < 18 else "Tối"))
        for sp in day_shifts:
            try:
                hr = int((sp.start_time or "10:00").split(":")[0])
            except Exception:
                hr = 10
            busy_periods.add("Sáng" if hr < 12 else ("Chiều" if hr < 18 else "Tối"))

        free_periods = [p for p in ("Sáng", "Chiều", "Tối") if p not in busy_periods]
        total_free_slots_5d += len(free_periods)
        q1_load = min(30, q1_pending_cnt * 10) if offset == 0 else 0
        score = min(100, len(day_classes) * 20 + len(day_shifts) * 25 + q1_load)
        burnout_5d.append({
            "date": d.isoformat(),
            "day_name": DAY_NAMES_VN.get(d.weekday() + 2, ""),
            "class_count": len(day_classes),
            "shift_count": len(day_shifts),
            "free_periods": free_periods,
            "overload_score": score,
        })

    peak_overload = max(burnout_5d, key=lambda x: x["overload_score"], default=None)
    best_open_day = max(burnout_5d, key=lambda x: (len(x["free_periods"]), -x["overload_score"]), default=None)

    # ── TRỤC 3: TƯƠNG QUAN CHÉO (CHẠY SHIP <-> HỌC TẬP) & PHÂN BỔ BUỔI TRỐNG ──
    gig_day_study_vals = [hours_by_day.get(d, 0.0) for d in gig_days]
    non_gig_days_30 = [
        since_30 + datetime.timedelta(days=i)
        for i in range(30)
        if (since_30 + datetime.timedelta(days=i)) not in gig_days
        and (since_30 + datetime.timedelta(days=i)) in hours_by_day
    ]
    non_gig_study_vals = [hours_by_day.get(d, 0.0) for d in non_gig_days_30]
    avg_study_on_gig = round(sum(gig_day_study_vals) / len(gig_day_study_vals), 2) if gig_day_study_vals else None
    avg_study_no_gig = round(sum(non_gig_study_vals) / len(non_gig_study_vals), 2) if non_gig_study_vals else None

    # Phân bổ buổi trống 5 ngày tới theo áp lực thực tế
    if total_free_slots_5d > 0:
        gig_slots_rec = min(total_free_slots_5d, max(1, int(round(shifts_per_week_c * 5.0 / 7.0)))) if tet_gap > 0 else 0
        rest_slots_rec = 1 if total_free_slots_5d >= 4 else 0
        study_slots_rec = max(0, total_free_slots_5d - gig_slots_rec - rest_slots_rec)
    else:
        gig_slots_rec = study_slots_rec = rest_slots_rec = 0

    return {
        "has_data": True,
        "date": today.isoformat(),
        "finance": {
            "total_exp_30d": total_exp_30d,
            "total_exp_7d": total_exp_7d,
            "burn_rate_30d": burn_rate_30d,
            "burn_rate_7d": burn_rate_7d,
            "burn_accel_pct": burn_accel_pct,
            "top_category_30d": top_cat_info,
            "dow_leak": dow_leak_info,
            "tet_scenarios": tet_scenarios,
            "upcoming_fixed_bills_15d": upcoming_fixed_15d,
        },
        "study": {
            "overall_daily_study_14d": overall_daily_study_14d,
            "goal_etas": goal_etas,
            "burnout_5d": burnout_5d,
            "peak_overload_day": peak_overload,
            "best_open_day": best_open_day,
        },
        "cross_domain": {
            "gig_days_count_30d": len(gig_days),
            "avg_study_on_gig_day": avg_study_on_gig,
            "avg_study_on_non_gig_day": avg_study_no_gig,
            "total_free_slots_5d": total_free_slots_5d,
            "recommended_split_5d": {
                "gig_slots": gig_slots_rec,
                "study_slots": study_slots_rec,
                "rest_slots": rest_slots_rec,
            },
        },
    }


def format_multidimensional_context(report: Dict[str, Any]) -> str:
    """Đóng gói báo cáo đa chiều & dự báo 3 kịch bản thành khối dữ liệu chuẩn đưa thẳng vào não Gemini."""
    if not report or not report.get("has_data"):
        return ""

    fin = report["finance"]
    st = report["study"]
    cd = report["cross_domain"]
    ts = fin["tet_scenarios"]

    lines: List[str] = ["\n[ENGINE PHÂN TÍCH ĐA CHIỀU & DỰ BÁO ĐỊNH LƯỢNG (TÍNH TOÁN 100% TỪ DB)]:"]

    # Trục 1
    accel = fin["burn_accel_pct"]
    accel_txt = f"tăng tốc +{accel}%" if accel > 0 else (f"giảm {accel}%" if accel < 0 else "ổn định")
    lines.append(
        f"- 🔥 Tốc độ chi (Burn Rate): 7 ngày qua TB {int(fin['burn_rate_7d']):,}đ/ngày vs 30 ngày TB {int(fin['burn_rate_30d']):,}đ/ngày ({accel_txt})."
    )
    if fin["dow_leak"]:
        dl = fin["dow_leak"]
        lines.append(f"- 📅 Điểm rò rỉ theo thứ: Hay chi mạnh nhất vào {dl['day_name']} ({int(dl['amount']):,}đ — chiếm {dl['percent']}% tổng chi 30 ngày).")
    if ts["tet_target"] > 0:
        d_txt = f"còn {ts['days_to_tet']} ngày ({ts['tet_date']})" if ts["days_to_tet"] is not None else "chưa đặt ngày hạn"
        lines.append(
            f"- 🔮 Dự báo 3 Kịch bản {ts['tet_jar_name']} ({d_txt}, mốc TB {int(ts['avg_shift_income']):,}đ/ca):\n"
            f"   • Kịch bản A (Giữ nhịp thu {int(ts['weekly_income_current']):,}đ/tuần): dự kiến đạt {int(ts['scenario_a_current']['projected_at_tet']):,}đ / {int(ts['tet_target']):,}đ.\n"
            f"   • Kịch bản B (Cắt 20% nhóm chi lớn nhất + thêm 1 ca/tuần): dự kiến đạt {int(ts['scenario_b_balanced']['projected_at_tet']):,}đ.\n"
            f"   • Kịch bản C (Nước rút chạm đúng 100% đích): cần ~{int(ts['scenario_c_sprint']['weekly_needed']):,}đ/tuần (~{ts['scenario_c_sprint']['shifts_per_week']} ca/tuần)."
        )
    if fin["upcoming_fixed_bills_15d"]:
        fb_str = "; ".join(
            f"{b['title']} (hạn {b['next_due_date']}, còn {b['days_until_due']} ngày, thiếu {int(b['remaining_to_reserve']):,}đ)"
            for b in fin["upcoming_fixed_bills_15d"]
        )
        lines.append(f"- 📌 Áp lực Phí cố định 15 ngày tới: {fb_str}")

    # Trục 2
    if st["goal_etas"]:
        for ge in st["goal_etas"][:4]:
            if ge["projected_eta"]:
                delta_s = ""
                if ge["days_vs_deadline"] is not None:
                    dv = ge["days_vs_deadline"]
                    delta_s = f" (kịp sớm {dv} ngày)" if dv >= 0 else f" (dự báo TRỄ {abs(dv)} ngày so với hạn {ge['target_date']})"
                lines.append(
                    f"- 🎯 Dự báo ETA '{ge['title']}': còn {ge['remaining_hours']}h, tốc độ {ge['daily_velocity']}h/ngày -> dự kiến xong {ge['projected_eta']}{delta_s}."
                )
            else:
                lines.append(
                    f"- 🎯 Mục tiêu '{ge['title']}': còn {ge['remaining_hours']}h (chưa có dữ liệu tốc độ 14 ngày gần đây)."
                )
    peak = st.get("peak_overload_day")
    best_open = st.get("best_open_day")
    if peak:
        lines.append(
            f"- ⚡ Dự báo Quá tải 5 ngày tới: Căng nhất là {peak['day_name']} ({peak['date']}) — Điểm tải {peak['overload_score']}/100 ({peak['class_count']} tiết trường, {peak['shift_count']} ca chạy)."
        )
    if best_open:
        fp_str = "/".join(best_open["free_periods"]) if best_open["free_periods"] else "không còn buổi trống"
        lines.append(
            f"- 🌿 Ngày thoáng nhất 5 ngày tới: {best_open['day_name']} ({best_open['date']}) — Trống: {fp_str}."
        )

    # Trục 3
    if cd["avg_study_on_gig_day"] is not None and cd["avg_study_on_non_gig_day"] is not None:
        lines.append(
            f"- 🔀 Tương quan chéo Chạy ship ↔ Học tập (30 ngày): Ngày CÓ chạy ship học TB {cd['avg_study_on_gig_day']}h/ngày vs ngày KHÔNG chạy học TB {cd['avg_study_on_non_gig_day']}h/ngày."
        )
    sp = cd["recommended_split_5d"]
    lines.append(
        f"- 🧩 Gợi ý phân bổ {cd['total_free_slots_5d']} buổi trống 5 ngày tới: "
        f"{sp['gig_slots']} buổi Kiếm tiền Tết • {sp['study_slots']} buổi Học mục tiêu • {sp['rest_slots']} buổi Nghỉ hồi sức."
    )

    return "\n".join(lines)
