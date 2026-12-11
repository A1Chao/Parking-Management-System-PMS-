from datetime import date, timedelta

from django.conf import settings

from .models import Anomaly, MonthlyCard, ParkingLot, UserProfile


def get_user_role(user) -> str:
    if not user or not user.is_authenticated:
        return ""
    if user.is_superuser:
        return UserProfile.ROLE_ADMIN
    profile = getattr(user, "profile", None)
    if profile:
        return profile.role
    return UserProfile.ROLE_OPERATOR


def is_admin_user(user) -> bool:
    return get_user_role(user) == UserProfile.ROLE_ADMIN


def parking_globals(request):
    """全局模板上下文：当前用户角色、车场信息、待处理异常数、月卡到期提醒数"""
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {"system_name": "智慧停车管理系统"}

    try:
        lot = ParkingLot.get_active()
        pending_anomalies = Anomaly.objects.filter(
            status=Anomaly.STATUS_PENDING
        ).count()
        warn_days = getattr(settings, "PARKING_CONFIG", {}).get(
            "MONTHLY_CARD_WARN_DAYS", 7
        )
        today = date.today()
        expiring_cards = MonthlyCard.objects.filter(
            status=MonthlyCard.STATUS_ACTIVE,
            end_date__gte=today,
            end_date__lte=today + timedelta(days=warn_days),
        ).count()
    except Exception:
        lot = None
        pending_anomalies = 0
        expiring_cards = 0

    role = get_user_role(request.user)
    return {
        "system_name": "智慧停车管理系统",
        "current_lot": lot,
        "user_role": role,
        "user_role_display": "管理员" if role == UserProfile.ROLE_ADMIN else "收费员",
        "is_admin": role == UserProfile.ROLE_ADMIN,
        "pending_anomaly_count": pending_anomalies,
        "expiring_card_count": expiring_cards,
    }
