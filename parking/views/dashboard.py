from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Count, Sum
from django.db.models.functions import ExtractHour, TruncDate
from django.shortcuts import render

from parking.decorators import ajax_view
from parking.models import (
    Anomaly,
    MonthlyCard,
    ParkingLot,
    ParkingRecord,
    Vehicle,
)
from parking.services import scan_overtime_anomalies
from utils.response import ajax_err, ajax_ok


def _build_dashboard_payload() -> dict:
    """从数据库执行真实聚合查询，构建看板指标与三大图表数据"""
    MonthlyCard.sync_expired_cards()
    scan_overtime_anomalies()

    lot = ParkingLot.get_active()
    today = date.today()
    today_start = datetime.combine(today, time.min)
    today_end = datetime.combine(today, time.max)

    valid_records = ParkingRecord.objects.exclude(status=ParkingRecord.STATUS_VOID)

    today_entry_count = valid_records.filter(
        entry_time__range=(today_start, today_end)
    ).count()
    today_exit_count = valid_records.filter(
        exit_time__range=(today_start, today_end)
    ).count()
    parked_count = valid_records.filter(status=ParkingRecord.STATUS_PARKED).count()
    total_spaces = max(1, lot.total_spaces)
    occupancy_rate = round(min(100.0, parked_count / total_spaces * 100.0), 1)

    today_income_val = (
        valid_records.filter(
            exit_time__range=(today_start, today_end),
            status=ParkingRecord.STATUS_PAID,
        ).aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )

    pending_anomalies = Anomaly.objects.filter(
        status=Anomaly.STATUS_PENDING
    ).count()

    warn_days = getattr(settings, "PARKING_CONFIG", {}).get(
        "MONTHLY_CARD_WARN_DAYS", 7
    )
    expiring_cards_qs = MonthlyCard.objects.select_related("vehicle").filter(
        status=MonthlyCard.STATUS_ACTIVE,
        end_date__gte=today,
        end_date__lte=today + timedelta(days=warn_days),
    )

    # 1. 近 7 日收入趋势（折线图）
    seven_days_ago = today - timedelta(days=6)
    seven_start = datetime.combine(seven_days_ago, time.min)
    income_rows = (
        valid_records.filter(
            exit_time__gte=seven_start,
            exit_time__lte=today_end,
            status=ParkingRecord.STATUS_PAID,
        )
        .annotate(day=TruncDate("exit_time"))
        .values("day")
        .annotate(total=Sum("amount"), count=Count("id"))
    )
    income_map = {
        row["day"]: (float(row["total"] or 0), int(row["count"] or 0))
        for row in income_rows
    }
    trend_dates = []
    trend_incomes = []
    trend_counts = []
    for i in range(7):
        d = seven_days_ago + timedelta(days=i)
        amt, cnt = income_map.get(d, (0.0, 0))
        trend_dates.append(d.strftime("%Y-%m-%d"))
        trend_incomes.append(round(amt, 2))
        trend_counts.append(cnt)

    # 2. 车型分布（饼图）
    type_labels = dict(Vehicle.VEHICLE_TYPE_CHOICES)
    vehicle_type_rows = (
        Vehicle.objects.values("vehicle_type")
        .annotate(count=Count("id"))
        .order_by("-count")
    )
    vehicle_type_pie = [
        {
            "name": type_labels.get(r["vehicle_type"], r["vehicle_type"]),
            "value": int(r["count"]),
        }
        for r in vehicle_type_rows
    ]

    # 3. 24 小时进场分布（柱状图，近 30 天真实聚合）
    thirty_days_start = datetime.combine(today - timedelta(days=29), time.min)
    hour_rows = (
        valid_records.filter(
            entry_time__isnull=False,
            entry_time__gte=thirty_days_start,
            entry_time__lte=today_end,
        )
        .annotate(hour=ExtractHour("entry_time"))
        .values("hour")
        .annotate(count=Count("id"))
    )
    hour_map = {int(r["hour"]): int(r["count"]) for r in hour_rows if r["hour"] is not None}
    hourly_labels = [f"{h:02d}:00" for h in range(24)]
    hourly_counts = [hour_map.get(h, 0) for h in range(24)]

    return {
        "kpis": {
            "today_entry": today_entry_count,
            "today_exit": today_exit_count,
            "parked_count": parked_count,
            "total_spaces": lot.total_spaces,
            "free_spaces": max(0, lot.total_spaces - parked_count),
            "occupancy_rate": occupancy_rate,
            "today_income": f"{today_income_val:.2f}",
            "pending_anomalies": pending_anomalies,
            "expiring_cards_count": expiring_cards_qs.count(),
        },
        "income_trend": {
            "dates": trend_dates,
            "amounts": trend_incomes,
            "counts": trend_counts,
        },
        "vehicle_distribution": vehicle_type_pie,
        "hourly_entries": {
            "hours": hourly_labels,
            "counts": hourly_counts,
        },
    }


def dashboard_view(request):
    """独立数据统计看板页"""
    payload = _build_dashboard_payload()
    today = date.today()
    warn_days = getattr(settings, "PARKING_CONFIG", {}).get(
        "MONTHLY_CARD_WARN_DAYS", 7
    )
    recent_anomalies = Anomaly.objects.select_related("record").filter(
        status=Anomaly.STATUS_PENDING
    )[:5]
    expiring_cards = (
        MonthlyCard.objects.select_related("vehicle")
        .filter(
            status=MonthlyCard.STATUS_ACTIVE,
            end_date__gte=today,
            end_date__lte=today + timedelta(days=warn_days),
        )
        .order_by("end_date")[:5]
    )
    return render(
        request,
        "parking/dashboard.html",
        {
            "active_nav": "dashboard",
            "kpis": payload["kpis"],
            "recent_anomalies": recent_anomalies,
            "expiring_cards": expiring_cards,
            "warn_days": warn_days,
        },
    )


@ajax_view
def dashboard_stats_api(request):
    """看板实时聚合 JSON 接口"""
    return ajax_ok(_build_dashboard_payload())


@ajax_view
def dashboard_day_detail_api(request):
    """选做5：图表联动——点击近 7 日收入折线图某一天，返回该日收费流水明细"""
    date_str = (request.GET.get("date") or "").strip()
    try:
        target_day = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return ajax_err("日期格式不正确，应为 YYYY-MM-DD")

    day_start = datetime.combine(target_day, time.min)
    day_end = datetime.combine(target_day, time.max)
    qs = (
        ParkingRecord.objects.select_related("vehicle", "operator", "exit_operator")
        .filter(
            exit_time__range=(day_start, day_end),
            status__in=[
                ParkingRecord.STATUS_PAID,
                ParkingRecord.STATUS_FREE,
                ParkingRecord.STATUS_MONTHLY,
            ],
        )
        .order_by("-exit_time")
    )

    items = []
    total_income = Decimal("0.00")
    for rec in qs:
        if rec.status == ParkingRecord.STATUS_PAID:
            total_income += rec.amount
        items.append(
            {
                "id": rec.id,
                "record_no": rec.record_no,
                "plate_number": rec.plate_number,
                "owner_name": rec.vehicle.owner_name if rec.vehicle else "临停车辆",
                "entry_time": rec.entry_time.strftime("%Y-%m-%d %H:%M") if rec.entry_time else "-",
                "exit_time": rec.exit_time.strftime("%Y-%m-%d %H:%M") if rec.exit_time else "-",
                "duration_display": rec.duration_display,
                "amount": f"{rec.amount:.2f}",
                "status": rec.status,
                "status_display": rec.get_status_display(),
                "billing_detail": rec.billing_detail,
                "operator": (
                    rec.exit_operator.username
                    if rec.exit_operator
                    else (rec.operator.username if rec.operator else "-")
                ),
            }
        )

    return ajax_ok(
        {
            "date": date_str,
            "count": len(items),
            "paid_count": sum(1 for i in items if i["status"] == ParkingRecord.STATUS_PAID),
            "total_income": f"{total_income:.2f}",
            "items": items,
        }
    )
