from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET, require_POST

from parking.decorators import admin_required, ajax_view
from parking.forms import VehicleForm
from parking.models import MonthlyCard, Vehicle
from parking.services import log_operation
from utils.response import ajax_err, ajax_ok, form_errors_dict


@admin_required
def vehicle_list_view(request):
    """车辆档案列表（支持车牌/车主/手机号搜索、分页保留条件、局部刷新）"""
    MonthlyCard.sync_expired_cards()
    q = (request.GET.get("q") or "").strip()
    vehicle_type = (request.GET.get("vehicle_type") or "").strip()
    page_num = request.GET.get("page") or 1

    qs = Vehicle.objects.prefetch_related("monthly_cards").all()
    if q:
        qs = qs.filter(
            Q(plate_number__icontains=q)
            | Q(owner_name__icontains=q)
            | Q(phone__icontains=q)
        )
    if vehicle_type:
        qs = qs.filter(vehicle_type=vehicle_type)

    paginator = Paginator(qs, 10)
    page_obj = paginator.get_page(page_num)

    context = {
        "active_nav": "vehicles",
        "page_obj": page_obj,
        "q": q,
        "vehicle_type": vehicle_type,
        "vehicle_type_choices": Vehicle.VEHICLE_TYPE_CHOICES,
        "form": VehicleForm(),
    }

    if request.GET.get("partial") == "1":
        return render(request, "parking/partials/vehicle_table.html", context)
    return render(request, "parking/vehicle_list.html", context)


@admin_required
@ajax_view
@require_GET
def vehicle_detail_api(request, pk: int):
    v = get_object_or_404(Vehicle, pk=pk)
    return ajax_ok(
        {
            "id": v.id,
            "plate_number": v.plate_number,
            "owner_name": v.owner_name,
            "phone": v.phone,
            "vehicle_type": v.vehicle_type,
            "status": v.status,
            "remark": v.remark,
            "photo_url": v.photo.url if v.photo else "",
        }
    )


@admin_required
@ajax_view
@require_POST
def vehicle_save_api(request):
    """新增/编辑共用弹窗提交接口（ModelForm 校验，失败返回字段级错误）"""
    vehicle_id = (request.POST.get("id") or "").strip()
    instance = None
    is_edit = False
    if vehicle_id:
        instance = Vehicle.objects.filter(pk=vehicle_id).first()
        if not instance:
            return ajax_err("待编辑的车辆档案不存在")
        is_edit = True

    form = VehicleForm(request.POST, request.FILES, instance=instance)
    if not form.is_valid():
        return ajax_err("表单校验未通过，请修正标红字段", errors=form_errors_dict(form))

    vehicle = form.save()
    log_operation(
        request,
        action="update" if is_edit else "create",
        target_type="车辆档案",
        target_id=vehicle.plate_number,
        detail=f"{'编辑' if is_edit else '新增'}车辆 {vehicle.plate_number}（车主：{vehicle.owner_name}，手机：{vehicle.phone}）",
    )
    return ajax_ok(
        {"id": vehicle.id, "plate_number": vehicle.plate_number},
        message="车辆档案保存成功",
    )


@admin_required
@ajax_view
@require_POST
def vehicle_delete_api(request, pk: int):
    vehicle = Vehicle.objects.filter(pk=pk).first()
    if not vehicle:
        return ajax_err("车辆档案不存在或已删除")
    plate = vehicle.plate_number
    owner = vehicle.owner_name
    vehicle.delete()
    log_operation(
        request,
        action="delete",
        target_type="车辆档案",
        target_id=plate,
        detail=f"删除车辆档案 {plate}（车主：{owner}）",
    )
    return ajax_ok({"deleted_id": pk}, message=f"已删除车辆 {plate}")
