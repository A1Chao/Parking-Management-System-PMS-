from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET, require_POST
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from parking.decorators import admin_required, ajax_view
from parking.forms import MonthlyCardForm
from parking.models import MonthlyCard, Vehicle
from parking.services import log_operation
from utils.plate import normalize_plate, validate_cn_plate
from utils.response import ajax_err, ajax_ok, form_errors_dict


@admin_required
def monthly_card_list_view(request):
    """月卡管理列表（含到期提醒、状态筛选、分页与局部刷新）"""
    MonthlyCard.sync_expired_cards()
    q = (request.GET.get("q") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()
    page_num = request.GET.get("page") or 1

    today = date.today()
    warn_days = getattr(settings, "PARKING_CONFIG", {}).get(
        "MONTHLY_CARD_WARN_DAYS", 7
    )

    qs = MonthlyCard.objects.select_related("vehicle", "created_by").all()
    if q:
        qs = qs.filter(
            Q(vehicle__plate_number__icontains=q)
            | Q(vehicle__owner_name__icontains=q)
            | Q(vehicle__phone__icontains=q)
        )
    if status_filter == "expiring":
        qs = qs.filter(
            status=MonthlyCard.STATUS_ACTIVE,
            end_date__gte=today,
            end_date__lte=today + timedelta(days=warn_days),
        )
    elif status_filter in (
        MonthlyCard.STATUS_ACTIVE,
        MonthlyCard.STATUS_EXPIRED,
        MonthlyCard.STATUS_REVOKED,
    ):
        qs = qs.filter(status=status_filter)

    expiring_count = MonthlyCard.objects.filter(
        status=MonthlyCard.STATUS_ACTIVE,
        end_date__gte=today,
        end_date__lte=today + timedelta(days=warn_days),
    ).count()

    paginator = Paginator(qs, 10)
    page_obj = paginator.get_page(page_num)

    form = MonthlyCardForm()
    form.fields["vehicle"].queryset = Vehicle.objects.order_by("plate_number")

    context = {
        "active_nav": "monthly_cards",
        "page_obj": page_obj,
        "q": q,
        "status_filter": status_filter,
        "expiring_count": expiring_count,
        "warn_days": warn_days,
        "form": form,
        "vehicles": Vehicle.objects.order_by("plate_number"),
    }

    if request.GET.get("partial") == "1":
        return render(request, "parking/partials/monthly_card_table.html", context)
    return render(request, "parking/monthly_card_list.html", context)


@admin_required
@ajax_view
@require_GET
def monthly_card_detail_api(request, pk: int):
    card = get_object_or_404(MonthlyCard.objects.select_related("vehicle"), pk=pk)
    return ajax_ok(
        {
            "id": card.id,
            "vehicle": card.vehicle_id,
            "plate_number": card.vehicle.plate_number,
            "start_date": card.start_date.strftime("%Y-%m-%d"),
            "end_date": card.end_date.strftime("%Y-%m-%d"),
            "amount": f"{card.amount:.2f}",
            "status": card.status,
            "remark": card.remark,
        }
    )


@admin_required
@ajax_view
@require_POST
def monthly_card_save_api(request):
    """新增/编辑月卡（校验到期日期不得早于生效日期，返回字段级错误）"""
    card_id = (request.POST.get("id") or "").strip()
    instance = None
    is_edit = False
    if card_id:
        instance = MonthlyCard.objects.filter(pk=card_id).first()
        if not instance:
            return ajax_err("月卡记录不存在")
        is_edit = True

    form = MonthlyCardForm(request.POST, instance=instance)
    if not form.is_valid():
        return ajax_err("表单校验失败，请检查输入", errors=form_errors_dict(form))

    card = form.save(commit=False)
    if not is_edit:
        card.created_by = request.user
    # 自动校正状态
    if card.status == MonthlyCard.STATUS_ACTIVE and card.end_date < date.today():
        card.status = MonthlyCard.STATUS_EXPIRED
    card.save()

    log_operation(
        request,
        action="update" if is_edit else "create",
        target_type="月卡",
        target_id=str(card.id),
        detail=(
            f"{'编辑' if is_edit else '办理'}月卡：{card.vehicle.plate_number} "
            f"({card.start_date} ~ {card.end_date}，金额 {card.amount}元)"
        ),
    )
    return ajax_ok({"id": card.id}, message="月卡保存成功")


@admin_required
@ajax_view
@require_POST
def monthly_card_delete_api(request, pk: int):
    card = MonthlyCard.objects.select_related("vehicle").filter(pk=pk).first()
    if not card:
        return ajax_err("月卡记录不存在")
    plate = card.vehicle.plate_number
    period = f"{card.start_date} ~ {card.end_date}"
    card.delete()
    log_operation(
        request,
        action="delete",
        target_type="月卡",
        target_id=str(pk),
        detail=f"删除车辆 {plate} 的月卡（{period}）",
    )
    return ajax_ok({"deleted_id": pk}, message="月卡已删除")


@admin_required
@ajax_view
@require_POST
def monthly_card_renew_api(request, pk: int):
    """选做3：月卡一键续费"""
    card = MonthlyCard.objects.select_related("vehicle").filter(pk=pk).first()
    if not card:
        return ajax_err("月卡记录不存在")

    try:
        extend_days = int(request.POST.get("extend_days") or 30)
        if extend_days <= 0 or extend_days > 3650:
            return ajax_err("续费天数必须在 1 ~ 3650 之间", errors={"extend_days": ["请输入有效天数"]})
    except ValueError:
        return ajax_err("续费天数格式错误", errors={"extend_days": ["请输入整数天数"]})

    try:
        add_amount = Decimal(str(request.POST.get("add_amount") or "200.00"))
        if add_amount < 0:
            return ajax_err("续费金额不能为负数", errors={"add_amount": ["金额不能小于 0"]})
    except InvalidOperation:
        return ajax_err("续费金额格式错误", errors={"add_amount": ["请输入合法金额"]})

    old_end = card.end_date
    base_date = max(card.end_date, date.today())
    card.end_date = base_date + timedelta(days=extend_days)
    card.amount = (card.amount or Decimal("0.00")) + add_amount
    card.status = MonthlyCard.STATUS_ACTIVE
    card.save(update_fields=["end_date", "amount", "status", "updated_at"])

    log_operation(
        request,
        action="renew",
        target_type="月卡",
        target_id=str(card.id),
        detail=(
            f"月卡续费：{card.vehicle.plate_number} 到期日 {old_end} → {card.end_date}"
            f"（+{extend_days}天，续费 {add_amount:.2f}元）"
        ),
    )
    return ajax_ok(
        {"id": card.id, "end_date": card.end_date.strftime("%Y-%m-%d")},
        message=f"续费成功，新到期日：{card.end_date}",
    )


@admin_required
@ajax_view
@require_POST
def monthly_card_batch_extend_api(request):
    """选做4：批量延期月卡"""
    raw_ids = request.POST.getlist("ids[]") or request.POST.getlist("ids")
    if not raw_ids and request.POST.get("ids_csv"):
        raw_ids = [x.strip() for x in request.POST.get("ids_csv", "").split(",") if x.strip()]
    if not raw_ids:
        return ajax_err("请先勾选需要批量延期的月卡")

    try:
        extend_days = int(request.POST.get("extend_days") or 30)
        if extend_days <= 0 or extend_days > 3650:
            return ajax_err("延期天数必须在 1 ~ 3650 天之间")
    except ValueError:
        return ajax_err("延期天数必须是整数")

    cards = list(MonthlyCard.objects.select_related("vehicle").filter(id__in=raw_ids))
    if not cards:
        return ajax_err("未找到选中的月卡记录")

    today = date.today()
    updated_plates = []
    for card in cards:
        if card.status == MonthlyCard.STATUS_REVOKED:
            continue
        base_date = max(card.end_date, today)
        card.end_date = base_date + timedelta(days=extend_days)
        card.status = MonthlyCard.STATUS_ACTIVE
        card.save(update_fields=["end_date", "status", "updated_at"])
        updated_plates.append(card.vehicle.plate_number)

    log_operation(
        request,
        action="batch_extend",
        target_type="月卡",
        target_id=",".join(str(c.id) for c in cards),
        detail=f"批量延期 {len(updated_plates)} 张月卡 +{extend_days} 天：{', '.join(updated_plates[:10])}",
    )
    return ajax_ok(
        {"updated_count": len(updated_plates)},
        message=f"已为 {len(updated_plates)} 张月卡批量延期 {extend_days} 天",
    )


def _parse_excel_date(val) -> date | None:
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    if val is None:
        return None
    text = str(val).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


@admin_required
@ajax_view
@require_POST
def monthly_card_import_api(request):
    """
    Excel 批量导入月卡：
    列顺序：车牌号 | 车主姓名(选填) | 手机号(选填) | 生效日期 | 到期日期 | 金额 | 备注(选填)
    若车牌已存在有效月卡，则跳过并计入跳过统计。
    """
    upload = request.FILES.get("file")
    if not upload:
        return ajax_err("请选择要上传的 Excel (.xlsx) 文件", errors={"file": ["请选择文件"]})
    if not upload.name.lower().endswith(".xlsx"):
        return ajax_err("仅支持 .xlsx 格式的 Excel 文件", errors={"file": ["仅支持 .xlsx 格式"]})

    try:
        wb = openpyxl.load_workbook(upload, data_only=True)
        ws = wb.active
    except Exception as exc:
        return ajax_err(f"Excel 文件读取失败：{exc}")

    MonthlyCard.sync_expired_cards()
    today = date.today()
    imported_count = 0
    skipped_count = 0
    error_rows: list[str] = []
    skipped_plates: list[str] = []

    for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if not row or all(cell is None or str(cell).strip() == "" for cell in row):
            continue

        plate_raw = row[0] if len(row) > 0 else ""
        owner_raw = str(row[1]).strip() if len(row) > 1 and row[1] else ""
        phone_raw = str(row[2]).strip() if len(row) > 2 and row[2] else ""
        start_raw = row[3] if len(row) > 3 else None
        end_raw = row[4] if len(row) > 4 else None
        amount_raw = row[5] if len(row) > 5 else 200
        remark_raw = str(row[6]).strip() if len(row) > 6 and row[6] else ""

        plate = normalize_plate(plate_raw)
        if not validate_cn_plate(plate):
            error_rows.append(f"第 {row_idx} 行：车牌号“{plate_raw}”格式不合法")
            continue

        start_dt = _parse_excel_date(start_raw)
        end_dt = _parse_excel_date(end_raw)
        if not start_dt or not end_dt:
            error_rows.append(f"第 {row_idx} 行（{plate}）：生效/到期日期格式无效")
            continue
        if end_dt < start_dt:
            error_rows.append(f"第 {row_idx} 行（{plate}）：到期日期早于生效日期")
            continue

        try:
            amount_val = Decimal(str(amount_raw if amount_raw is not None else "200.00"))
            if amount_val < 0:
                raise InvalidOperation()
        except InvalidOperation:
            error_rows.append(f"第 {row_idx} 行（{plate}）：金额“{amount_raw}”无效")
            continue

        vehicle = Vehicle.objects.filter(plate_number=plate).first()
        if not vehicle:
            vehicle = Vehicle.objects.create(
                plate_number=plate,
                owner_name=owner_raw or "导入车主",
                phone=phone_raw or "13800000000",
                vehicle_type=Vehicle.TYPE_EV if len(plate) == 8 else Vehicle.TYPE_SEDAN,
            )

        # 规则：车牌已存在有效月卡时跳过并统计
        has_active = MonthlyCard.objects.filter(
            vehicle=vehicle,
            status=MonthlyCard.STATUS_ACTIVE,
            end_date__gte=today,
        ).exists()
        if has_active:
            skipped_count += 1
            skipped_plates.append(plate)
            continue

        MonthlyCard.objects.create(
            vehicle=vehicle,
            start_date=start_dt,
            end_date=end_dt,
            amount=amount_val,
            status=MonthlyCard.STATUS_EXPIRED if end_dt < today else MonthlyCard.STATUS_ACTIVE,
            remark=remark_raw or "Excel 批量导入",
            created_by=request.user,
        )
        imported_count += 1

    log_operation(
        request,
        action="import",
        target_type="月卡",
        detail=(
            f"Excel 批量导入月卡：成功 {imported_count} 条，跳过已有有效月卡 {skipped_count} 条，"
            f"错误 {len(error_rows)} 条"
        ),
    )

    return ajax_ok(
        {
            "imported": imported_count,
            "skipped": skipped_count,
            "skipped_plates": skipped_plates,
            "error_count": len(error_rows),
            "errors": error_rows[:20],
        },
        message=f"导入完成：成功 {imported_count} 条，跳过 {skipped_count} 条，异常 {len(error_rows)} 条",
    )


@admin_required
def monthly_card_template_download(request):
    """下载月卡批量导入 Excel 模板"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "月卡导入模板"

    headers = ["车牌号*", "车主姓名", "手机号", "生效日期*(YYYY-MM-DD)", "到期日期*(YYYY-MM-DD)", "金额*(元)", "备注"]
    ws.append(headers)
    header_fill = PatternFill(start_color="1D4ED8", end_color="1D4ED8", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    today = date.today()
    ws.append([
        "京A88888",
        "张三",
        "13800138000",
        today.strftime("%Y-%m-%d"),
        (today + timedelta(days=30)).strftime("%Y-%m-%d"),
        200.00,
        "教职工月卡",
    ])
    ws.append([
        "粤BD12345",
        "李四",
        "13900139000",
        today.strftime("%Y-%m-%d"),
        (today + timedelta(days=90)).strftime("%Y-%m-%d"),
        540.00,
        "新能源季度卡",
    ])

    col_widths = [16, 14, 16, 22, 22, 14, 24]
    for idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = width

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    response = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="monthly_card_import_template.xlsx"'
    return response
