from django.core.paginator import Paginator
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST

from parking.decorators import admin_required, ajax_view
from parking.models import Anomaly
from parking.services import log_operation, scan_overtime_anomalies
from utils.response import ajax_err, ajax_ok


@admin_required
def anomaly_list_view(request):
    """异常台账列表（支持按异常类型、状态、车牌筛选，自动触发超时扫描）"""
    scan_overtime_anomalies()

    anomaly_type = (request.GET.get("anomaly_type") or "").strip()
    status = (request.GET.get("status") or "").strip()
    plate = (request.GET.get("plate") or "").strip()
    page_num = request.GET.get("page") or 1

    qs = Anomaly.objects.select_related("record", "handler").all()
    if anomaly_type:
        qs = qs.filter(anomaly_type=anomaly_type)
    if status:
        qs = qs.filter(status=status)
    if plate:
        qs = qs.filter(plate_number__icontains=plate)

    paginator = Paginator(qs, 12)
    page_obj = paginator.get_page(page_num)

    context = {
        "active_nav": "anomalies",
        "page_obj": page_obj,
        "anomaly_type": anomaly_type,
        "status": status,
        "plate": plate,
        "type_choices": Anomaly.TYPE_CHOICES,
        "status_choices": Anomaly.STATUS_CHOICES,
        "pending_count": Anomaly.objects.filter(status=Anomaly.STATUS_PENDING).count(),
    }
    if request.GET.get("partial") == "1":
        return render(request, "parking/partials/anomaly_table.html", context)
    return render(request, "parking/anomaly_list.html", context)


@admin_required
@ajax_view
@require_POST
def anomaly_handle_api(request, pk: int):
    """标记处理或忽略异常，记录处理人与处理时间"""
    anomaly = Anomaly.objects.filter(pk=pk).first()
    if not anomaly:
        return ajax_err("异常记录不存在")

    new_status = (request.POST.get("status") or Anomaly.STATUS_RESOLVED).strip()
    if new_status not in (Anomaly.STATUS_RESOLVED, Anomaly.STATUS_IGNORED):
        return ajax_err("无效的处理状态")

    handle_note = (request.POST.get("handle_note") or "").strip()
    if not handle_note:
        return ajax_err("请填写处理说明", errors={"handle_note": ["请填写处理结果说明"]})

    anomaly.status = new_status
    anomaly.handler = request.user
    anomaly.handle_note = handle_note
    anomaly.handled_at = timezone.now()
    anomaly.save(update_fields=["status", "handler", "handle_note", "handled_at"])

    log_operation(
        request,
        action="handle_anomaly",
        target_type="异常台账",
        target_id=str(anomaly.id),
        detail=(
            f"处理异常 #{anomaly.id}（{anomaly.get_anomaly_type_display()} / {anomaly.plate_number or '未识别'}）"
            f"→ {anomaly.get_status_display()}，说明：{handle_note}"
        ),
    )
    return ajax_ok({"id": anomaly.id}, message="异常已标记处理")


@admin_required
@ajax_view
@require_POST
def anomaly_scan_overtime_api(request):
    """手动触发扫描超时未出场异常"""
    created = scan_overtime_anomalies()
    return ajax_ok(
        {"created": created},
        message=f"超时扫描完成，新增 {created} 条“超时未出场”异常" if created else "扫描完成，暂无新的超时未出场车辆",
    )
