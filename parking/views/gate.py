from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import os
from pathlib import Path
import uuid

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST

from parking.context_processors import is_admin_user
from parking.decorators import ajax_view
from parking.models import (
    Anomaly,
    BillingRule,
    MonthlyCard,
    ParkingLot,
    ParkingRecord,
    ParkingSpace,
    Vehicle,
)
from parking.services import (
    allocate_parking_space,
    log_operation,
    make_capture_content_file,
    release_parking_space,
)
from utils.billing import calculate_parking_fee
from utils.plate import (
    decode_base64_image,
    normalize_plate,
    recognize_plate_from_bytes,
    validate_cn_plate,
)
from utils.response import ajax_err, ajax_ok


def _extract_image_bytes(request) -> bytes:
    """支持摄像头 Base64 抓拍与本地图片上传双模式"""
    if request.FILES.get("image_file"):
        return request.FILES["image_file"].read()
    image_data = request.POST.get("image_data") or ""
    if image_data:
        return decode_base64_image(image_data)
    raise ValueError("请先通过摄像头抓拍或上传车辆照片")


def _save_temp_capture(image_bytes: bytes, sub_dir: str) -> tuple[str, str]:
    """将抓拍图持久化到 media/captures/{sub_dir}/YYYY/MM/ 并返回 (相对路径, URL)"""
    now = timezone.now()
    rel_dir = Path("captures") / sub_dir / now.strftime("%Y") / now.strftime("%m")
    abs_dir = Path(settings.MEDIA_ROOT) / rel_dir
    abs_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{sub_dir}_{now.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}.jpg"
    abs_path = abs_dir / filename
    abs_path.write_bytes(image_bytes)
    rel_path = (rel_dir / filename).as_posix()
    url = f"{settings.MEDIA_URL.rstrip('/')}/{rel_path}"
    return rel_path, url


def _safe_media_rel_path(rel_path: str) -> str:
    """校验传入的 media 相对路径，防止路径穿越"""
    if not rel_path:
        return ""
    cleaned = rel_path.replace("\\", "/").lstrip("/")
    if ".." in cleaned.split("/"):
        return ""
    target = (Path(settings.MEDIA_ROOT) / cleaned).resolve()
    root = Path(settings.MEDIA_ROOT).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return ""
    if not target.exists():
        return ""
    return cleaned


def _serialize_record_brief(rec: ParkingRecord) -> dict:
    return {
        "id": rec.id,
        "record_no": rec.record_no,
        "plate_number": rec.plate_number,
        "owner_name": rec.vehicle.owner_name if rec.vehicle else "临停车辆",
        "vehicle_type": rec.vehicle.get_vehicle_type_display() if rec.vehicle else "未建档",
        "space_code": f"{rec.parking_space.zone}-{rec.parking_space.code}" if rec.parking_space else "未分配",
        "entry_time": rec.entry_time.strftime("%Y-%m-%d %H:%M:%S") if rec.entry_time else "-",
        "exit_time": rec.exit_time.strftime("%Y-%m-%d %H:%M:%S") if rec.exit_time else "-",
        "duration_minutes": rec.duration_minutes,
        "duration_display": rec.duration_display,
        "amount": f"{rec.amount:.2f}",
        "billing_detail": rec.billing_detail,
        "status": rec.status,
        "status_display": rec.get_status_display(),
        "source": rec.source,
        "source_display": rec.get_source_display(),
        "entry_image_url": rec.entry_image.url if rec.entry_image else "",
        "exit_image_url": rec.exit_image.url if rec.exit_image else "",
        "entry_confidence": rec.entry_confidence,
        "exit_confidence": rec.exit_confidence,
        "operator": rec.operator.username if rec.operator else "-",
    }


def _execute_entry(
    request,
    plate: str,
    confidence: float | None,
    source: str,
    capture_rel_path: str,
    space_id: int | None = None,
    remark: str = "",
) -> dict:
    """
    核心入场业务判定：
    1. 60 秒内同车牌重复请求 -> 幂等返回已有在场记录，不重复建单
    2. 已有未结束在场记录 -> 记“重复入场”异常
    3. 车位已满 -> 拒绝入场并记“车位已满”异常
    4. 正常入场 -> 建单、关联车辆与车位、保存抓拍图、记录日志
    """
    lot = ParkingLot.get_active()
    now = timezone.now()

    with transaction.atomic():
        existing = (
            ParkingRecord.objects.select_related("vehicle", "parking_space")
            .filter(plate_number=plate, status=ParkingRecord.STATUS_PARKED)
            .order_by("-entry_time")
            .first()
        )
        if existing:
            # 1. 幂等时间窗口判断（默认 60 秒）
            if existing.entry_time and (
                now - existing.entry_time
            ).total_seconds() <= lot.idempotency_seconds:
                return {
                    "action": "idempotent",
                    "message": (
                        f"车牌 {plate} 在 {lot.idempotency_seconds} 秒内已入场（幂等去重，未重复建单）"
                    ),
                    "record": _serialize_record_brief(existing),
                }

            # 2. 已有在场记录再次入场 -> 记“重复入场”异常
            anomaly = Anomaly.objects.create(
                record=existing,
                plate_number=plate,
                anomaly_type=Anomaly.TYPE_DUPLICATE_ENTRY,
                description=(
                    f"车辆 {plate} 已有未结束在场记录（单号 {existing.record_no}，"
                    f"入场时间 {existing.entry_time.strftime('%Y-%m-%d %H:%M:%S') if existing.entry_time else '-'}），"
                    f"再次触发入场识别"
                ),
                capture_image=capture_rel_path or None,
            )
            log_operation(
                request,
                action="entry",
                target_type="异常记录",
                target_id=str(anomaly.id),
                detail=f"车辆 {plate} 触发重复入场异常（原单号 {existing.record_no}）",
            )
            return {
                "action": "duplicate_entry",
                "anomaly_id": anomaly.id,
                "message": f"车辆 {plate} 已在场内（{existing.record_no}），已记录“重复入场”异常",
                "record": _serialize_record_brief(existing),
            }

        # 3. 车位已满检查
        parked_count = ParkingRecord.objects.filter(
            status=ParkingRecord.STATUS_PARKED
        ).count()
        if parked_count >= lot.total_spaces:
            anomaly = Anomaly.objects.create(
                plate_number=plate,
                anomaly_type=Anomaly.TYPE_LOT_FULL,
                description=(
                    f"车辆 {plate} 尝试入场时车位已满（当前在场 {parked_count}/{lot.total_spaces}），系统拒绝入场"
                ),
                capture_image=capture_rel_path or None,
            )
            log_operation(
                request,
                action="entry",
                target_type="异常记录",
                target_id=str(anomaly.id),
                detail=f"车位已满（{parked_count}/{lot.total_spaces}），拒绝车辆 {plate} 入场",
            )
            return {
                "action": "lot_full",
                "anomaly_id": anomaly.id,
                "message": f"车位已满（当前 {parked_count}/{lot.total_spaces}），已拒绝 {plate} 入场并登记异常",
            }

        # 4. 正常入场
        vehicle = Vehicle.objects.filter(plate_number=plate).first()
        space = allocate_parking_space(lot, plate, vehicle=vehicle, space_id=space_id)
        record = ParkingRecord.objects.create(
            plate_number=plate,
            vehicle=vehicle,
            parking_space=space,
            entry_time=now,
            status=ParkingRecord.STATUS_PARKED,
            entry_image=capture_rel_path or None,
            entry_confidence=confidence,
            source=source,
            operator=request.user,
            remark=remark,
        )
        log_operation(
            request,
            action="entry",
            target_type="停车记录",
            target_id=record.record_no,
            detail=(
                f"车辆 {plate} 入场成功（来源：{record.get_source_display()}，"
                f"分配车位：{space.code if space else '无'}）"
            ),
        )
        new_parked_count = parked_count + 1
        return {
            "action": "entered",
            "message": f"车辆 {plate} 入场放行成功",
            "record": _serialize_record_brief(record),
            "is_monthly_card": vehicle.has_active_monthly_card if vehicle else False,
            "parked_count": new_parked_count,
            "free_count": max(0, lot.total_spaces - new_parked_count),
        }


def entry_page_view(request):
    """车辆入场抓拍识别页"""
    lot = ParkingLot.get_active()
    parked_count = ParkingRecord.objects.filter(
        status=ParkingRecord.STATUS_PARKED
    ).count()
    free_spaces = ParkingSpace.objects.filter(
        parking_lot=lot, status=ParkingSpace.STATUS_FREE
    )[:50]
    recent_entries = (
        ParkingRecord.objects.select_related("vehicle", "parking_space", "operator")
        .exclude(status=ParkingRecord.STATUS_VOID)
        .filter(entry_time__isnull=False)
        .order_by("-entry_time")[:10]
    )
    context = {
        "active_nav": "gate_entry",
        "lot": lot,
        "parked_count": parked_count,
        "free_count": max(0, lot.total_spaces - parked_count),
        "free_spaces": free_spaces,
        "recent_entries": recent_entries,
    }
    if request.GET.get("partial") == "1":
        return render(request, "parking/partials/recent_entries.html", context)
    return render(request, "parking/gate_entry.html", context)


@ajax_view
@require_POST
def entry_recognize_api(request):
    """入场抓拍/上传识别接口：返回车牌号、置信度、车牌框、耗时、抓拍图 URL 及业务判定结果"""
    try:
        image_bytes = _extract_image_bytes(request)
    except ValueError as exc:
        return ajax_err(str(exc))

    lot = ParkingLot.get_active()
    rel_path, capture_url = _save_temp_capture(image_bytes, "entry")
    recog = recognize_plate_from_bytes(
        image_bytes, confidence_threshold=lot.low_confidence_threshold
    )
    recog_data = recog.to_dict()
    recog_data["capture_url"] = capture_url
    recog_data["capture_rel_path"] = rel_path

    # 识别失败或置信度低 -> 提示人工确认车牌
    if not recog.success or recog.is_low_confidence:
        anomaly_id = None
        if recog.success and recog.is_low_confidence:
            anomaly = Anomaly.objects.create(
                plate_number=recog.plate,
                anomaly_type=Anomaly.TYPE_LOW_CONFIDENCE,
                description=(
                    f"入场识别低置信：候选车牌 {recog.plate}，置信度 {recog.confidence:.1%} "
                    f"（阈值 {lot.low_confidence_threshold:.0%}），等待人工确认"
                ),
                capture_image=rel_path,
            )
            anomaly_id = anomaly.id
        return ajax_ok(
            {
                "recognition": recog_data,
                "action": "need_manual_confirm",
                "anomaly_id": anomaly_id,
                "message": recog.error or "识别置信度不足或未检测到车牌，请人工确认车牌号",
            }
        )

    space_id_raw = (request.POST.get("space_id") or "").strip()
    space_id = int(space_id_raw) if space_id_raw.isdigit() else None

    result = _execute_entry(
        request=request,
        plate=recog.plate,
        confidence=recog.confidence,
        source=ParkingRecord.SOURCE_AUTO,
        capture_rel_path=rel_path,
        space_id=space_id,
    )
    result["recognition"] = recog_data

    if result["action"] == "lot_full":
        return ajax_err(result["message"], data=result)
    return ajax_ok(result, message=result["message"])


@ajax_view
@require_POST
def entry_confirm_api(request):
    """入场人工确认车牌（低置信、识别失败或纯人工录入均走此接口，标记 source='manual'）"""
    plate = normalize_plate(request.POST.get("plate_number"))
    if not validate_cn_plate(plate):
        return ajax_err(
            "车牌号格式不合法",
            errors={"plate_number": ["请输入有效的中国车牌号（如 京A88888 或 粤BD12345）"]},
        )

    capture_rel_path = _safe_media_rel_path(request.POST.get("capture_rel_path") or "")
    conf_raw = (request.POST.get("confidence") or "").strip()
    try:
        confidence = float(conf_raw) if conf_raw else None
    except ValueError:
        confidence = None

    space_id_raw = (request.POST.get("space_id") or "").strip()
    space_id = int(space_id_raw) if space_id_raw.isdigit() else None
    remark = (request.POST.get("remark") or "").strip()

    result = _execute_entry(
        request=request,
        plate=plate,
        confidence=confidence,
        source=ParkingRecord.SOURCE_MANUAL,
        capture_rel_path=capture_rel_path,
        space_id=space_id,
        remark=remark or "人工确认车牌入场",
    )
    if result["action"] == "lot_full":
        return ajax_err(result["message"], data=result)
    return ajax_ok(result, message=result["message"])


def exit_page_view(request):
    """车辆出场与计费识别页"""
    rule = BillingRule.get_active()
    lot = ParkingLot.get_active()
    parked_records = (
        ParkingRecord.objects.select_related("vehicle", "parking_space")
        .filter(status=ParkingRecord.STATUS_PARKED)
        .order_by("-entry_time")[:15]
    )
    recent_exits = (
        ParkingRecord.objects.select_related("vehicle", "exit_operator")
        .filter(exit_time__isnull=False)
        .exclude(status=ParkingRecord.STATUS_VOID)
        .order_by("-exit_time")[:10]
    )
    context = {
        "active_nav": "gate_exit",
        "rule": rule,
        "lot": lot,
        "parked_records": parked_records,
        "recent_exits": recent_exits,
        "can_adjust_price": is_admin_user(request.user),
    }
    if request.GET.get("partial") == "1":
        return render(request, "parking/partials/recent_exits.html", context)
    return render(request, "parking/gate_exit.html", context)


def _build_exit_match_payload(
    request,
    plate: str,
    capture_rel_path: str,
    capture_url: str,
    confidence: float | None,
    source: str,
) -> dict:
    """按车牌配对在场记录并试算费用；若无入场记录则自动登记“无入场记录”异常"""
    MonthlyCard.sync_expired_cards()
    rule = BillingRule.get_active()
    now = timezone.now()

    record = (
        ParkingRecord.objects.select_related("vehicle", "parking_space")
        .filter(plate_number=plate, status=ParkingRecord.STATUS_PARKED)
        .order_by("-entry_time")
        .first()
    )
    vehicle = Vehicle.objects.filter(plate_number=plate).first()
    is_monthly = vehicle.has_active_monthly_card if vehicle else False

    if not record:
        anomaly = Anomaly.objects.create(
            plate_number=plate,
            anomaly_type=Anomaly.TYPE_NO_ENTRY,
            description=(
                f"车辆 {plate} 于 {now.strftime('%Y-%m-%d %H:%M:%S')} 到达出口，"
                f"系统未检索到在场入场记录，等待人工补录入场时间后结算"
            ),
            capture_image=capture_rel_path or None,
        )
        log_operation(
            request,
            action="exit",
            target_type="异常记录",
            target_id=str(anomaly.id),
            detail=f"车辆 {plate} 出场无入场记录，已自动登记异常",
        )
        return {
            "action": "no_entry",
            "plate_number": plate,
            "anomaly_id": anomaly.id,
            "is_monthly_card": is_monthly,
            "owner_name": vehicle.owner_name if vehicle else "临停车辆",
            "exit_time": now.strftime("%Y-%m-%d %H:%M:%S"),
            "capture_rel_path": capture_rel_path,
            "capture_url": capture_url,
            "confidence": confidence,
            "source": source,
            "message": f"未找到车牌 {plate} 的入场记录，已记“无入场记录”异常，可补录入场时间结算",
        }

    billing = calculate_parking_fee(
        entry_time=record.entry_time or now,
        exit_time=now,
        rule=rule,
        is_monthly_card=is_monthly,
    )
    return {
        "action": "matched",
        "record_id": record.id,
        "record_no": record.record_no,
        "plate_number": plate,
        "owner_name": vehicle.owner_name if vehicle else "临停车辆",
        "vehicle_type": vehicle.get_vehicle_type_display() if vehicle else "未建档",
        "space_code": f"{record.parking_space.zone}-{record.parking_space.code}" if record.parking_space else "未分配",
        "is_monthly_card": is_monthly,
        "entry_time": record.entry_time.strftime("%Y-%m-%d %H:%M:%S") if record.entry_time else "-",
        "exit_time": now.strftime("%Y-%m-%d %H:%M:%S"),
        "entry_image_url": record.entry_image.url if record.entry_image else "",
        "exit_image_url": capture_url,
        "capture_rel_path": capture_rel_path,
        "confidence": confidence,
        "source": source,
        "billing": billing.to_dict(),
        "message": f"已配对在场记录 {record.record_no}，应收 {billing.amount:.2f} 元",
    }


@ajax_view
@require_POST
def exit_recognize_api(request):
    """出场抓拍/上传识别接口"""
    try:
        image_bytes = _extract_image_bytes(request)
    except ValueError as exc:
        return ajax_err(str(exc))

    lot = ParkingLot.get_active()
    rel_path, capture_url = _save_temp_capture(image_bytes, "exit")
    recog = recognize_plate_from_bytes(
        image_bytes, confidence_threshold=lot.low_confidence_threshold
    )
    recog_data = recog.to_dict()
    recog_data["capture_url"] = capture_url
    recog_data["capture_rel_path"] = rel_path

    if not recog.success or recog.is_low_confidence:
        anomaly_id = None
        if recog.success and recog.is_low_confidence:
            anomaly = Anomaly.objects.create(
                plate_number=recog.plate,
                anomaly_type=Anomaly.TYPE_LOW_CONFIDENCE,
                description=(
                    f"出场识别低置信：候选车牌 {recog.plate}，置信度 {recog.confidence:.1%} "
                    f"（阈值 {lot.low_confidence_threshold:.0%}），等待人工确认"
                ),
                capture_image=rel_path,
            )
            anomaly_id = anomaly.id
        return ajax_ok(
            {
                "recognition": recog_data,
                "action": "need_manual_confirm",
                "anomaly_id": anomaly_id,
                "message": recog.error or "识别置信度不足或未检测到车牌，请人工确认车牌号",
            }
        )

    matched = _build_exit_match_payload(
        request=request,
        plate=recog.plate,
        capture_rel_path=rel_path,
        capture_url=capture_url,
        confidence=recog.confidence,
        source=ParkingRecord.SOURCE_AUTO,
    )
    matched["recognition"] = recog_data
    return ajax_ok(matched, message=matched["message"])


@ajax_view
@require_POST
def exit_preview_api(request):
    """人工输入车牌查询配对，或无入场记录时按补录入场时间实时试算费用"""
    plate = normalize_plate(request.POST.get("plate_number"))
    if not validate_cn_plate(plate):
        return ajax_err(
            "车牌号格式不合法",
            errors={"plate_number": ["请输入有效的中国车牌号（如 京A88888 或 粤BD12345）"]},
        )

    capture_rel_path = _safe_media_rel_path(request.POST.get("capture_rel_path") or "")
    capture_url = (
        f"{settings.MEDIA_URL.rstrip('/')}/{capture_rel_path}" if capture_rel_path else ""
    )
    conf_raw = (request.POST.get("confidence") or "").strip()
    try:
        confidence = float(conf_raw) if conf_raw else None
    except ValueError:
        confidence = None

    # 若携带了补录入场时间，则直接试算费用（不重复创建异常）
    backfill_entry_str = (request.POST.get("backfill_entry_time") or "").strip()
    if backfill_entry_str:
        try:
            entry_dt = datetime.fromisoformat(backfill_entry_str)
        except ValueError:
            return ajax_err(
                "补录入场时间格式错误",
                errors={"backfill_entry_time": ["请选择有效的入场日期和时间"]},
            )
        now = timezone.now()
        if entry_dt > now:
            return ajax_err(
                "入场时间不能晚于当前出场时间",
                errors={"backfill_entry_time": ["入场时间不能晚于当前时间"]},
            )
        MonthlyCard.sync_expired_cards()
        vehicle = Vehicle.objects.filter(plate_number=plate).first()
        is_monthly = vehicle.has_active_monthly_card if vehicle else False
        rule = BillingRule.get_active()
        billing = calculate_parking_fee(entry_dt, now, rule, is_monthly_card=is_monthly)
        return ajax_ok(
            {
                "action": "backfill_preview",
                "plate_number": plate,
                "is_monthly_card": is_monthly,
                "entry_time": entry_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "exit_time": now.strftime("%Y-%m-%d %H:%M:%S"),
                "billing": billing.to_dict(),
            }
        )

    matched = _build_exit_match_payload(
        request=request,
        plate=plate,
        capture_rel_path=capture_rel_path,
        capture_url=capture_url,
        confidence=confidence,
        source=ParkingRecord.SOURCE_MANUAL,
    )
    return ajax_ok(matched, message=matched["message"])


@ajax_view
@require_POST
def exit_settle_api(request):
    """
    出场最终结算接口：
    - mode='normal': 对已匹配的在场记录执行结算放行
    - mode='backfill': 无入场记录时，根据人工补录入场时间创建并结算记录，同时更新对应异常状态
    """
    mode = (request.POST.get("mode") or "normal").strip()
    plate = normalize_plate(request.POST.get("plate_number"))
    if not validate_cn_plate(plate):
        return ajax_err("车牌号格式不合法", errors={"plate_number": ["请输入合法车牌号"]})

    capture_rel_path = _safe_media_rel_path(request.POST.get("capture_rel_path") or "")
    conf_raw = (request.POST.get("confidence") or "").strip()
    try:
        confidence = float(conf_raw) if conf_raw else None
    except ValueError:
        confidence = None

    source = (request.POST.get("source") or ParkingRecord.SOURCE_AUTO).strip()
    if source not in (
        ParkingRecord.SOURCE_AUTO,
        ParkingRecord.SOURCE_MANUAL,
        ParkingRecord.SOURCE_BACKFILL,
    ):
        source = ParkingRecord.SOURCE_MANUAL

    remark = (request.POST.get("remark") or "").strip()
    adjusted_amount_raw = (request.POST.get("adjusted_amount") or "").strip()
    adjusted_amount = None
    if adjusted_amount_raw:
        if not is_admin_user(request.user):
            return ajax_err("仅管理员允许人工改价")
        try:
            adjusted_amount = Decimal(adjusted_amount_raw)
            if adjusted_amount < 0:
                return ajax_err("实收金额不能为负数")
        except InvalidOperation:
            return ajax_err("实收金额格式无效")

    MonthlyCard.sync_expired_cards()
    rule = BillingRule.get_active()
    now = timezone.now()
    vehicle = Vehicle.objects.filter(plate_number=plate).first()
    is_monthly = vehicle.has_active_monthly_card if vehicle else False

    with transaction.atomic():
        if mode == "backfill":
            entry_str = (request.POST.get("backfill_entry_time") or "").strip()
            if not entry_str:
                return ajax_err(
                    "请填写入场时间",
                    errors={"backfill_entry_time": ["请先选择补录的入场时间"]},
                )
            try:
                entry_dt = datetime.fromisoformat(entry_str)
            except ValueError:
                return ajax_err(
                    "入场时间格式错误",
                    errors={"backfill_entry_time": ["时间格式不正确"]},
                )
            if entry_dt > now:
                return ajax_err(
                    "入场时间不能晚于当前时间",
                    errors={"backfill_entry_time": ["入场时间不能晚于出场时间"]},
                )

            billing = calculate_parking_fee(entry_dt, now, rule, is_monthly_card=is_monthly)
            final_amount = adjusted_amount if adjusted_amount is not None else billing.amount
            status_map = {
                "monthly": ParkingRecord.STATUS_MONTHLY,
                "free": ParkingRecord.STATUS_FREE,
                "paid": ParkingRecord.STATUS_PAID,
            }
            rec_status = status_map[billing.billing_type]
            if adjusted_amount is not None and adjusted_amount > 0:
                rec_status = ParkingRecord.STATUS_PAID
            elif adjusted_amount is not None and adjusted_amount == 0 and billing.billing_type == "paid":
                rec_status = ParkingRecord.STATUS_FREE

            detail_text = billing.detail_text
            if adjusted_amount is not None and adjusted_amount != billing.amount:
                detail_text += f" [管理员人工改价：{billing.amount:.2f}元 → {adjusted_amount:.2f}元]"

            record = ParkingRecord.objects.create(
                plate_number=plate,
                vehicle=vehicle,
                entry_time=entry_dt,
                exit_time=now,
                duration_minutes=billing.duration_minutes,
                amount=final_amount,
                billing_detail=detail_text,
                status=rec_status,
                exit_image=capture_rel_path or None,
                exit_confidence=confidence,
                source=ParkingRecord.SOURCE_BACKFILL,
                operator=request.user,
                exit_operator=request.user,
                remark=remark or "无入场记录人工补录结算",
            )

            anomaly_id = (request.POST.get("anomaly_id") or "").strip()
            if anomaly_id.isdigit():
                Anomaly.objects.filter(pk=int(anomaly_id)).update(
                    record=record,
                    status=Anomaly.STATUS_RESOLVED,
                    handler=request.user,
                    handle_note=f"已人工补录入场时间（{entry_dt.strftime('%Y-%m-%d %H:%M')}）并结算 {final_amount:.2f}元",
                    handled_at=now,
                )

            log_operation(
                request,
                action="backfill",
                target_type="停车记录",
                target_id=record.record_no,
                detail=(
                    f"无入场记录补录结算：{plate}，补录入场 {entry_dt.strftime('%Y-%m-%d %H:%M')}，"
                    f"时长 {billing.duration_minutes} 分钟，实收 {final_amount:.2f}元"
                ),
            )
            return ajax_ok(
                {"record": _serialize_record_brief(record)},
                message=f"补录结算完成：{plate}，实收 {final_amount:.2f} 元",
            )

        # mode == 'normal'
        record_id = (request.POST.get("record_id") or "").strip()
        record = None
        if record_id.isdigit():
            record = ParkingRecord.objects.select_related("parking_space", "vehicle").filter(
                pk=int(record_id), status=ParkingRecord.STATUS_PARKED
            ).first()
        if not record:
            record = (
                ParkingRecord.objects.select_related("parking_space", "vehicle")
                .filter(plate_number=plate, status=ParkingRecord.STATUS_PARKED)
                .order_by("-entry_time")
                .first()
            )
        if not record:
            return ajax_err("该车辆暂无未结算的在场记录，请刷新或使用补录结算")

        entry_dt = record.entry_time or now
        billing = calculate_parking_fee(entry_dt, now, rule, is_monthly_card=is_monthly)
        final_amount = adjusted_amount if adjusted_amount is not None else billing.amount
        status_map = {
            "monthly": ParkingRecord.STATUS_MONTHLY,
            "free": ParkingRecord.STATUS_FREE,
            "paid": ParkingRecord.STATUS_PAID,
        }
        rec_status = status_map[billing.billing_type]
        if adjusted_amount is not None and adjusted_amount > 0:
            rec_status = ParkingRecord.STATUS_PAID
        elif adjusted_amount is not None and adjusted_amount == 0 and billing.billing_type == "paid":
            rec_status = ParkingRecord.STATUS_FREE

        detail_text = billing.detail_text
        if adjusted_amount is not None and adjusted_amount != billing.amount:
            detail_text += f" [管理员人工改价：{billing.amount:.2f}元 → {adjusted_amount:.2f}元]"

        record.vehicle = record.vehicle or vehicle
        record.exit_time = now
        record.duration_minutes = billing.duration_minutes
        record.amount = final_amount
        record.billing_detail = detail_text
        record.status = rec_status
        if capture_rel_path:
            record.exit_image = capture_rel_path
        if confidence is not None:
            record.exit_confidence = confidence
        if source == ParkingRecord.SOURCE_MANUAL:
            record.source = ParkingRecord.SOURCE_MANUAL
        record.exit_operator = request.user
        if remark:
            record.remark = remark
        record.save()

        release_parking_space(record)

        action_name = (
            "price_adjust"
            if (adjusted_amount is not None and adjusted_amount != billing.amount)
            else "exit"
        )
        log_operation(
            request,
            action=action_name,
            target_type="停车记录",
            target_id=record.record_no,
            detail=(
                f"车辆 {plate} 出场结算（状态：{record.get_status_display()}，"
                f"时长 {billing.duration_minutes} 分钟，实收 {final_amount:.2f}元）"
            ),
        )
        return ajax_ok(
            {"record": _serialize_record_brief(record)},
            message=f"车辆 {plate} 出场放行成功，实收 {final_amount:.2f} 元",
        )
