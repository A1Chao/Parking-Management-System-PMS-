"""业务公共服务：操作日志、抓拍图保存、车位分配/释放、超时异常扫描"""
from __future__ import annotations

from datetime import datetime, timedelta
import uuid

from django.core.files.base import ContentFile
from django.utils import timezone

from .models import (
    Anomaly,
    OperationLog,
    ParkingLot,
    ParkingRecord,
    ParkingSpace,
    Vehicle,
)


def get_client_ip(request) -> str | None:
    if request is None:
        return None
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log_operation(
    request,
    action: str,
    target_type: str,
    detail: str,
    target_id: str = "",
    operator=None,
):
    user = operator or (
        request.user
        if request is not None and getattr(request, "user", None) and request.user.is_authenticated
        else None
    )
    return OperationLog.objects.create(
        operator=user,
        operator_name=user.username if user else "system",
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        detail=detail,
        ip_address=get_client_ip(request),
    )


def make_capture_content_file(image_bytes: bytes, prefix: str = "cap") -> ContentFile:
    filename = f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.jpg"
    return ContentFile(image_bytes, name=filename)


def allocate_parking_space(
    lot: ParkingLot,
    plate_number: str,
    vehicle: Vehicle | None = None,
    space_id: int | None = None,
) -> ParkingSpace | None:
    """为入场车辆分配空闲车位（优先按指定车位，否则新能源车优先新能源位）"""
    if space_id:
        space = ParkingSpace.objects.filter(
            id=space_id, parking_lot=lot, status=ParkingSpace.STATUS_FREE
        ).first()
        if space:
            space.status = ParkingSpace.STATUS_OCCUPIED
            space.current_plate = plate_number
            space.save(update_fields=["status", "current_plate", "updated_at"])
            return space

    free_qs = ParkingSpace.objects.filter(
        parking_lot=lot, status=ParkingSpace.STATUS_FREE
    )
    space = None
    if vehicle and vehicle.vehicle_type == Vehicle.TYPE_EV:
        space = free_qs.filter(space_type=ParkingSpace.TYPE_EV).first()
    if not space:
        space = free_qs.filter(space_type=ParkingSpace.TYPE_STANDARD).first()
    if not space:
        space = free_qs.first()
    if space:
        space.status = ParkingSpace.STATUS_OCCUPIED
        space.current_plate = plate_number
        space.save(update_fields=["status", "current_plate", "updated_at"])
    return space


def release_parking_space(record: ParkingRecord):
    """车辆出场或记录作废时释放关联车位"""
    if record.parking_space_id:
        space = record.parking_space
        if space and space.status == ParkingSpace.STATUS_OCCUPIED:
            space.status = ParkingSpace.STATUS_FREE
            space.current_plate = ""
            space.save(update_fields=["status", "current_plate", "updated_at"])


def scan_overtime_anomalies() -> int:
    """扫描超过 overtime_hours 仍未出场的在场记录，自动生成“超时未出场”异常（不重复创建）"""
    lot = ParkingLot.get_active()
    threshold_time = timezone.now() - timedelta(hours=lot.overtime_hours)
    overtime_records = ParkingRecord.objects.filter(
        status=ParkingRecord.STATUS_PARKED,
        entry_time__isnull=False,
        entry_time__lt=threshold_time,
    )
    created = 0
    for rec in overtime_records:
        exists = Anomaly.objects.filter(
            record=rec,
            anomaly_type=Anomaly.TYPE_OVERTIME,
            status=Anomaly.STATUS_PENDING,
        ).exists()
        if not exists:
            hours_parked = int(
                (timezone.now() - rec.entry_time).total_seconds() // 3600
            )
            Anomaly.objects.create(
                record=rec,
                plate_number=rec.plate_number,
                anomaly_type=Anomaly.TYPE_OVERTIME,
                description=(
                    f"车辆 {rec.plate_number} 于 {rec.entry_time.strftime('%Y-%m-%d %H:%M')} 入场，"
                    f"已连续在场约 {hours_parked} 小时，超过阈值 {lot.overtime_hours} 小时未出场"
                ),
            )
            created += 1
    return created
