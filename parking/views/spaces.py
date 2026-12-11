from collections import defaultdict

from django.shortcuts import render
from django.views.decorators.http import require_POST

from parking.decorators import admin_required, ajax_view
from parking.forms import ParkingSpaceForm
from parking.models import ParkingLot, ParkingSpace
from parking.services import log_operation
from utils.response import ajax_err, ajax_ok, form_errors_dict


@admin_required
def space_map_view(request):
    """选做1：车位级管理与可视化车位图"""
    lot = ParkingLot.get_active()
    zone_filter = (request.GET.get("zone") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()

    all_spaces = ParkingSpace.objects.filter(parking_lot=lot)
    zones_all = list(all_spaces.values_list("zone", flat=True).distinct().order_by("zone"))

    qs = all_spaces
    if zone_filter:
        qs = qs.filter(zone=zone_filter)
    if status_filter:
        qs = qs.filter(status=status_filter)

    grouped = defaultdict(list)
    for sp in qs:
        grouped[sp.zone].append(sp)

    summary = {
        "total": all_spaces.count(),
        "free": all_spaces.filter(status=ParkingSpace.STATUS_FREE).count(),
        "occupied": all_spaces.filter(status=ParkingSpace.STATUS_OCCUPIED).count(),
        "maintenance": all_spaces.filter(status=ParkingSpace.STATUS_MAINTENANCE).count(),
    }

    context = {
        "active_nav": "spaces",
        "lot": lot,
        "grouped_spaces": dict(grouped),
        "zones_all": zones_all,
        "zone_filter": zone_filter,
        "status_filter": status_filter,
        "summary": summary,
        "form": ParkingSpaceForm(),
    }
    if request.GET.get("partial") == "1":
        return render(request, "parking/partials/space_grid.html", context)
    return render(request, "parking/space_map.html", context)


@admin_required
@ajax_view
@require_POST
def space_save_api(request):
    """新增/编辑单个车位"""
    lot = ParkingLot.get_active()
    space_id = (request.POST.get("id") or "").strip()
    instance = ParkingSpace.objects.filter(pk=space_id, parking_lot=lot).first() if space_id else None

    form = ParkingSpaceForm(request.POST, instance=instance)
    if not form.is_valid():
        return ajax_err("车位信息校验失败", errors=form_errors_dict(form))

    code = form.cleaned_data["code"].strip().upper()
    dup = ParkingSpace.objects.filter(parking_lot=lot, code=code)
    if instance:
        dup = dup.exclude(pk=instance.pk)
    if dup.exists():
        return ajax_err("车位编号已存在", errors={"code": [f"车位编号 {code} 已存在"]})

    space = form.save(commit=False)
    space.parking_lot = lot
    space.code = code
    if space.status != ParkingSpace.STATUS_OCCUPIED:
        space.current_plate = ""
    space.save()

    log_operation(
        request,
        action="update" if instance else "create",
        target_type="车位",
        target_id=space.code,
        detail=f"{'更新' if instance else '新增'}车位 {space.zone}-{space.code}（{space.get_space_type_display()}）",
    )
    return ajax_ok({"id": space.id}, message="车位保存成功")


@admin_required
@ajax_view
@require_POST
def space_batch_create_api(request):
    """批量生成区域车位（如 A区 A-001 ~ A-020）"""
    lot = ParkingLot.get_active()
    zone = (request.POST.get("zone") or "A区").strip()
    prefix = (request.POST.get("prefix") or "A-").strip().upper()
    space_type = (request.POST.get("space_type") or ParkingSpace.TYPE_STANDARD).strip()
    try:
        start_num = int(request.POST.get("start_num") or 1)
        count = int(request.POST.get("count") or 10)
        if start_num < 1 or count < 1 or count > 200:
            return ajax_err("单次批量生成数量需在 1 ~ 200 之间")
    except ValueError:
        return ajax_err("起始编号和数量必须为整数")

    created = 0
    for n in range(start_num, start_num + count):
        code = f"{prefix}{n:03d}"
        _, was_created = ParkingSpace.objects.get_or_create(
            parking_lot=lot,
            code=code,
            defaults={"zone": zone, "space_type": space_type, "status": ParkingSpace.STATUS_FREE},
        )
        if was_created:
            created += 1

    # 同步车场总车位数（若实际车位数超过配置总车位）
    total_spaces = ParkingSpace.objects.filter(parking_lot=lot).count()
    if total_spaces > lot.total_spaces:
        lot.total_spaces = total_spaces
        lot.save(update_fields=["total_spaces", "updated_at"])

    log_operation(
        request,
        action="create",
        target_type="车位",
        detail=f"批量生成 {zone} 车位 {created} 个（前缀 {prefix}）",
    )
    return ajax_ok({"created": created}, message=f"成功新增 {created} 个车位")


@admin_required
@ajax_view
@require_POST
def space_status_api(request, pk: int):
    """快捷切换车位状态（空闲 / 维护中 / 释放占用）"""
    space = ParkingSpace.objects.filter(pk=pk).first()
    if not space:
        return ajax_err("车位不存在")

    new_status = (request.POST.get("status") or "").strip()
    if new_status not in (
        ParkingSpace.STATUS_FREE,
        ParkingSpace.STATUS_OCCUPIED,
        ParkingSpace.STATUS_MAINTENANCE,
    ):
        return ajax_err("无效的车位状态")

    old_status = space.get_status_display()
    space.status = new_status
    if new_status != ParkingSpace.STATUS_OCCUPIED:
        space.current_plate = ""
    space.save(update_fields=["status", "current_plate", "updated_at"])

    log_operation(
        request,
        action="update",
        target_type="车位",
        target_id=space.code,
        detail=f"切换车位 {space.zone}-{space.code} 状态：{old_status} → {space.get_status_display()}",
    )
    return ajax_ok({"id": space.id, "status": space.status}, message="车位状态已更新")


@admin_required
@ajax_view
@require_POST
def space_delete_api(request, pk: int):
    space = ParkingSpace.objects.filter(pk=pk).first()
    if not space:
        return ajax_err("车位不存在")
    if space.status == ParkingSpace.STATUS_OCCUPIED:
        return ajax_err("该车位当前有车辆停放，请先释放或出场后再删除")
    code = f"{space.zone}-{space.code}"
    space.delete()
    log_operation(
        request,
        action="delete",
        target_type="车位",
        target_id=code,
        detail=f"删除车位 {code}",
    )
    return ajax_ok({"deleted_id": pk}, message=f"已删除车位 {code}")
