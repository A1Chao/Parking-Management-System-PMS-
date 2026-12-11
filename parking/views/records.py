from datetime import datetime, time
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from parking.context_processors import is_admin_user
from parking.decorators import admin_required, ajax_view
from parking.models import BillingRule, MonthlyCard, ParkingRecord
from parking.services import log_operation, release_parking_space
from utils.billing import calculate_parking_fee
from utils.response import ajax_err, ajax_ok


def _filter_records_queryset(request):
    """按车牌、状态、日期区间筛选停车记录（列表与 Excel 导出共用）"""
    plate = (request.GET.get("plate") or "").strip()
    status = (request.GET.get("status") or "").strip()
    start_date = (request.GET.get("start_date") or "").strip()
    end_date = (request.GET.get("end_date") or "").strip()

    qs = ParkingRecord.objects.select_related(
        "vehicle", "parking_space", "operator", "exit_operator"
    ).all()

    if plate:
        qs = qs.filter(plate_number__icontains=plate)
    if status:
        qs = qs.filter(status=status)
    if start_date:
        try:
            sd = datetime.strptime(start_date, "%Y-%m-%d").date()
            start_dt = datetime.combine(sd, time.min)
            qs = qs.filter(
                Q(entry_time__gte=start_dt)
                | Q(entry_time__isnull=True, created_at__gte=start_dt)
            )
        except ValueError:
            pass
    if end_date:
        try:
            ed = datetime.strptime(end_date, "%Y-%m-%d").date()
            end_dt = datetime.combine(ed, time.max)
            qs = qs.filter(
                Q(entry_time__lte=end_dt)
                | Q(entry_time__isnull=True, created_at__lte=end_dt)
            )
        except ValueError:
            pass

    filters = {
        "plate": plate,
        "status": status,
        "start_date": start_date,
        "end_date": end_date,
    }
    return qs, filters


def record_list_view(request):
    """停车记录与台账（筛选、分页保留筛选条件、局部刷新）"""
    qs, filters = _filter_records_queryset(request)
    page_num = request.GET.get("page") or 1
    paginator = Paginator(qs, 12)
    page_obj = paginator.get_page(page_num)

    context = {
        "active_nav": "records",
        "page_obj": page_obj,
        "filters": filters,
        "status_choices": ParkingRecord.STATUS_CHOICES,
        "can_manage": is_admin_user(request.user),
    }
    if request.GET.get("partial") == "1":
        return render(request, "parking/partials/record_table.html", context)
    return render(request, "parking/record_list.html", context)


@ajax_view
@require_GET
def record_detail_api(request, pk: int):
    rec = get_object_or_404(
        ParkingRecord.objects.select_related(
            "vehicle", "parking_space", "operator", "exit_operator"
        ),
        pk=pk,
    )
    return ajax_ok(
        {
            "id": rec.id,
            "record_no": rec.record_no,
            "plate_number": rec.plate_number,
            "owner_name": rec.vehicle.owner_name if rec.vehicle else "临停车辆",
            "phone": rec.vehicle.phone if rec.vehicle else "-",
            "vehicle_type": rec.vehicle.get_vehicle_type_display() if rec.vehicle else "未建档",
            "space_code": f"{rec.parking_space.zone}-{rec.parking_space.code}" if rec.parking_space else "未分配",
            "entry_time": rec.entry_time.strftime("%Y-%m-%d %H:%M:%S") if rec.entry_time else "-",
            "exit_time": rec.exit_time.strftime("%Y-%m-%d %H:%M:%S") if rec.exit_time else "-",
            "duration_minutes": rec.duration_minutes,
            "duration_display": rec.duration_display,
            "amount": f"{rec.amount:.2f}",
            "billing_detail": rec.billing_detail or "尚未结算",
            "status": rec.status,
            "status_display": rec.get_status_display(),
            "source_display": rec.get_source_display(),
            "entry_image_url": rec.entry_image.url if rec.entry_image else "",
            "exit_image_url": rec.exit_image.url if rec.exit_image else "",
            "entry_confidence": f"{rec.entry_confidence:.1%}" if rec.entry_confidence is not None else "-",
            "exit_confidence": f"{rec.exit_confidence:.1%}" if rec.exit_confidence is not None else "-",
            "operator": rec.operator.username if rec.operator else "-",
            "exit_operator": rec.exit_operator.username if rec.exit_operator else "-",
            "remark": rec.remark,
        }
    )


@admin_required
def record_export_view(request):
    """按当前筛选条件导出停车记录 Excel"""
    qs, filters = _filter_records_queryset(request)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "停车记录台账"

    headers = [
        "记录编号",
        "车牌号",
        "车主",
        "车型",
        "车位",
        "入场时间",
        "出场时间",
        "停车时长(分)",
        "实收金额(元)",
        "状态",
        "来源",
        "入场置信度",
        "出场置信度",
        "操作员",
        "计费明细",
        "备注",
    ]
    ws.append(headers)
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    count = 0
    for rec in qs[:5000]:
        count += 1
        ws.append(
            [
                rec.record_no,
                rec.plate_number,
                rec.vehicle.owner_name if rec.vehicle else "临停车辆",
                rec.vehicle.get_vehicle_type_display() if rec.vehicle else "未建档",
                f"{rec.parking_space.zone}-{rec.parking_space.code}" if rec.parking_space else "-",
                rec.entry_time.strftime("%Y-%m-%d %H:%M:%S") if rec.entry_time else "-",
                rec.exit_time.strftime("%Y-%m-%d %H:%M:%S") if rec.exit_time else "-",
                rec.duration_minutes,
                float(rec.amount),
                rec.get_status_display(),
                rec.get_source_display(),
                f"{rec.entry_confidence:.1%}" if rec.entry_confidence is not None else "-",
                f"{rec.exit_confidence:.1%}" if rec.exit_confidence is not None else "-",
                rec.operator.username if rec.operator else "-",
                rec.billing_detail,
                rec.remark,
            ]
        )

    widths = [24, 13, 12, 12, 12, 20, 20, 14, 14, 10, 12, 12, 12, 12, 42, 20]
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = w

    log_operation(
        request,
        action="export",
        target_type="停车记录",
        detail=f"导出停车记录 Excel 共 {count} 条（筛选条件：{filters}）",
    )

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    filename = f"parking_records_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    response = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@ajax_view
@require_POST
def record_backfill_api(request, pk: int):
    """对在场或异常记录执行人工补录出场/入场并重新计费"""
    rec = ParkingRecord.objects.select_related("vehicle", "parking_space").filter(pk=pk).first()
    if not rec:
        return ajax_err("停车记录不存在")
    if rec.status == ParkingRecord.STATUS_VOID:
        return ajax_err("已作废的记录不允许补录结算")

    entry_str = (request.POST.get("entry_time") or "").strip()
    exit_str = (request.POST.get("exit_time") or "").strip()
    remark = (request.POST.get("remark") or "").strip()

    try:
        entry_dt = datetime.fromisoformat(entry_str) if entry_str else rec.entry_time
        exit_dt = datetime.fromisoformat(exit_str) if exit_str else timezone.now()
    except ValueError:
        return ajax_err("时间格式不正确")

    if not entry_dt:
        return ajax_err("请填写入场时间", errors={"entry_time": ["入场时间不能为空"]})
    if exit_dt < entry_dt:
        return ajax_err("出场时间不能早于入场时间", errors={"exit_time": ["出场时间不能早于入场时间"]})

    MonthlyCard.sync_expired_cards()
    rule = BillingRule.get_active()
    is_monthly = rec.vehicle.has_active_monthly_card if rec.vehicle else False
    billing = calculate_parking_fee(entry_dt, exit_dt, rule, is_monthly_card=is_monthly)

    status_map = {
        "monthly": ParkingRecord.STATUS_MONTHLY,
        "free": ParkingRecord.STATUS_FREE,
        "paid": ParkingRecord.STATUS_PAID,
    }
    rec.entry_time = entry_dt
    rec.exit_time = exit_dt
    rec.duration_minutes = billing.duration_minutes
    rec.amount = billing.amount
    rec.billing_detail = billing.detail_text
    rec.status = status_map[billing.billing_type]
    rec.source = ParkingRecord.SOURCE_BACKFILL
    rec.exit_operator = request.user
    if remark:
        rec.remark = remark
    rec.save()
    release_parking_space(rec)

    log_operation(
        request,
        action="backfill",
        target_type="停车记录",
        target_id=rec.record_no,
        detail=(
            f"人工补录结算 {rec.plate_number}：{entry_dt.strftime('%Y-%m-%d %H:%M')} ~ "
            f"{exit_dt.strftime('%Y-%m-%d %H:%M')}，金额 {rec.amount:.2f}元"
        ),
    )
    return ajax_ok({"id": rec.id, "amount": f"{rec.amount:.2f}"}, message="补录结算成功")


@admin_required
@ajax_view
@require_POST
def record_price_adjust_api(request, pk: int):
    """管理员人工改价并记录操作日志"""
    rec = ParkingRecord.objects.filter(pk=pk).first()
    if not rec:
        return ajax_err("停车记录不存在")
    if rec.status in (ParkingRecord.STATUS_PARKED, ParkingRecord.STATUS_VOID):
        return ajax_err("仅支持对已结算记录进行人工改价")

    try:
        new_amount = Decimal(str(request.POST.get("amount") or ""))
        if new_amount < 0:
            return ajax_err("金额不能为负数", errors={"amount": ["金额必须大于等于 0"]})
    except InvalidOperation:
        return ajax_err("请输入合法金额", errors={"amount": ["金额格式无效"]})

    reason = (request.POST.get("reason") or "").strip()
    if not reason:
        return ajax_err("请填写改价原因", errors={"reason": ["改价原因必填"]})

    old_amount = rec.amount
    rec.amount = new_amount
    rec.status = ParkingRecord.STATUS_PAID if new_amount > 0 else ParkingRecord.STATUS_FREE
    rec.billing_detail = (
        f"{rec.billing_detail}\n[人工改价 {timezone.now().strftime('%Y-%m-%d %H:%M')}] "
        f"{old_amount:.2f}元 → {new_amount:.2f}元，原因：{reason}（操作人：{request.user.username}）"
    ).strip()
    rec.save(update_fields=["amount", "status", "billing_detail", "updated_at"])

    log_operation(
        request,
        action="price_adjust",
        target_type="停车记录",
        target_id=rec.record_no,
        detail=f"修改 {rec.plate_number} 停车费：{old_amount:.2f}元 → {new_amount:.2f}元，原因：{reason}",
    )
    return ajax_ok({"id": rec.id, "amount": f"{rec.amount:.2f}"}, message="改价成功")


@admin_required
@ajax_view
@require_POST
def record_batch_void_api(request):
    """选做4：批量作废停车记录（同步释放占用的车位并记入操作日志）"""
    raw_ids = request.POST.getlist("ids[]") or request.POST.getlist("ids")
    if not raw_ids and request.POST.get("ids_csv"):
        raw_ids = [x.strip() for x in request.POST.get("ids_csv", "").split(",") if x.strip()]
    if not raw_ids:
        return ajax_err("请先勾选需要作废的记录")

    reason = (request.POST.get("reason") or "管理员批量作废").strip()
    records = list(
        ParkingRecord.objects.select_related("parking_space")
        .filter(id__in=raw_ids)
        .exclude(status=ParkingRecord.STATUS_VOID)
    )
    if not records:
        return ajax_err("所选记录均已作废或不存在")

    voided_nos = []
    for rec in records:
        release_parking_space(rec)
        rec.status = ParkingRecord.STATUS_VOID
        rec.remark = f"{rec.remark} [作废：{reason}]".strip()
        rec.save(update_fields=["status", "remark", "updated_at"])
        voided_nos.append(rec.record_no)

    log_operation(
        request,
        action="batch_void",
        target_type="停车记录",
        target_id=",".join(str(r.id) for r in records),
        detail=f"批量作废 {len(voided_nos)} 条记录（原因：{reason}）：{', '.join(voided_nos[:10])}",
    )
    return ajax_ok(
        {"voided_count": len(voided_nos)},
        message=f"已作废 {len(voided_nos)} 条停车记录",
    )
