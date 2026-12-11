from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from django.views.decorators.http import require_POST

from parking.decorators import admin_required, ajax_view
from parking.forms import BillingRuleForm, ParkingLotForm
from parking.models import BillingRule, OperationLog, ParkingLot
from parking.services import log_operation
from utils.response import ajax_err, ajax_ok, form_errors_dict


@admin_required
def settings_view(request):
    """车场参数与计费规则配置页"""
    lot = ParkingLot.get_active()
    rule = BillingRule.get_active()
    return render(
        request,
        "parking/settings.html",
        {
            "active_nav": "settings",
            "lot": lot,
            "rule": rule,
            "lot_form": ParkingLotForm(instance=lot),
            "rule_form": BillingRuleForm(instance=rule),
        },
    )


@admin_required
@ajax_view
@require_POST
def lot_save_api(request):
    lot = ParkingLot.get_active()
    form = ParkingLotForm(request.POST, instance=lot)
    if not form.is_valid():
        return ajax_err("车场配置校验失败", errors=form_errors_dict(form))
    saved = form.save()
    log_operation(
        request,
        action="config",
        target_type="车场配置",
        target_id=str(saved.id),
        detail=(
            f"更新车场配置：{saved.name}，总车位 {saved.total_spaces}，"
            f"低置信阈值 {saved.low_confidence_threshold}，防重 {saved.idempotency_seconds}秒，"
            f"超时阈值 {saved.overtime_hours}小时"
        ),
    )
    return ajax_ok({"id": saved.id}, message="车场参数已保存并立即生效")


@admin_required
@ajax_view
@require_POST
def billing_rule_save_api(request):
    rule = BillingRule.get_active()
    form = BillingRuleForm(request.POST, instance=rule)
    if not form.is_valid():
        return ajax_err("计费规则校验失败", errors=form_errors_dict(form))
    saved = form.save()
    log_operation(
        request,
        action="config",
        target_type="计费规则",
        target_id=str(saved.id),
        detail=(
            f"更新计费规则：{saved.name}（免费{saved.free_minutes}分 / "
            f"单位{saved.billing_unit_minutes}分 / 首时{saved.first_hour_price}元 / "
            f"后续{saved.subsequent_price}元/时 / 日封顶{saved.daily_cap}元）"
        ),
    )
    return ajax_ok({"id": saved.id}, message="计费规则已更新并立即生效")


@admin_required
def operation_log_list_view(request):
    """选做6：操作日志审计台账"""
    action = (request.GET.get("action") or "").strip()
    q = (request.GET.get("q") or "").strip()
    page_num = request.GET.get("page") or 1

    qs = OperationLog.objects.select_related("operator").all()
    if action:
        qs = qs.filter(action=action)
    if q:
        qs = qs.filter(
            Q(operator_name__icontains=q)
            | Q(target_type__icontains=q)
            | Q(target_id__icontains=q)
            | Q(detail__icontains=q)
        )

    paginator = Paginator(qs, 15)
    page_obj = paginator.get_page(page_num)

    return render(
        request,
        "parking/operation_logs.html",
        {
            "active_nav": "logs",
            "page_obj": page_obj,
            "action": action,
            "q": q,
            "action_choices": OperationLog.ACTION_CHOICES,
        },
    )
