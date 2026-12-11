"""初始化智慧停车管理系统演示数据（幂等，可重复执行）"""
from datetime import date, datetime, timedelta
from decimal import Decimal
import random

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from parking.models import (
    Anomaly,
    BillingRule,
    MonthlyCard,
    OperationLog,
    ParkingLot,
    ParkingRecord,
    ParkingSpace,
    UserProfile,
    Vehicle,
)
from utils.billing import calculate_parking_fee


class Command(BaseCommand):
    help = "初始化默认管理员/收费员账号、车场、计费规则、车位图与近 7 日运营演示数据"

    def handle(self, *args, **options):
        # 1. 创建管理员与收费员账号
        admin_user, created = User.objects.get_or_create(
            username="admin",
            defaults={
                "first_name": "系统管理员",
                "email": "admin@campus-parking.local",
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if created:
            admin_user.set_password("admin123")
            admin_user.save()
        UserProfile.objects.update_or_create(
            user=admin_user,
            defaults={"role": UserProfile.ROLE_ADMIN, "phone": "13800000001"},
        )

        op_user, created = User.objects.get_or_create(
            username="operator",
            defaults={
                "first_name": "值班收费员",
                "email": "operator@campus-parking.local",
                "is_staff": False,
                "is_superuser": False,
            },
        )
        if created:
            op_user.set_password("operator123")
            op_user.save()
        UserProfile.objects.update_or_create(
            user=op_user,
            defaults={"role": UserProfile.ROLE_OPERATOR, "phone": "13800000002"},
        )

        # 2. 车场与计费规则
        lot = ParkingLot.get_active()
        rule = BillingRule.get_active()

        # 3. 车位初始化（A区 15位、B区 15位、新能源区 10位）
        space_specs = [
            ("A区", "A-", 15, ParkingSpace.TYPE_STANDARD),
            ("B区", "B-", 15, ParkingSpace.TYPE_STANDARD),
            ("新能源区", "EV-", 10, ParkingSpace.TYPE_EV),
        ]
        for zone, prefix, count, stype in space_specs:
            for idx in range(1, count + 1):
                ParkingSpace.objects.get_or_create(
                    parking_lot=lot,
                    code=f"{prefix}{idx:03d}",
                    defaults={"zone": zone, "space_type": stype, "status": ParkingSpace.STATUS_FREE},
                )

        # 4. 示例车辆档案
        sample_vehicles = [
            ("京A88888", "张明远", "13810001001", Vehicle.TYPE_SEDAN),
            ("粤BD12345", "李思琪", "13920002002", Vehicle.TYPE_EV),
            ("沪A66789", "王建国", "13730003003", Vehicle.TYPE_SUV),
            ("浙A52013", "陈晓琳", "13640004004", Vehicle.TYPE_SEDAN),
            ("苏AF09876", "赵志强", "13550005005", Vehicle.TYPE_EV),
            ("川A91234", "周婷婷", "13460006006", Vehicle.TYPE_MPV),
            ("鄂A33456", "刘伟东", "13370007007", Vehicle.TYPE_SUV),
            ("鲁B77890", "孙嘉豪", "13280008008", Vehicle.TYPE_TRUCK),
            ("湘AD66888", "吴雨桐", "13190009009", Vehicle.TYPE_EV),
            ("津C24680", "郑海涛", "13010010010", Vehicle.TYPE_SEDAN),
        ]
        vehicles = []
        for plate, owner, phone, vtype in sample_vehicles:
            v, _ = Vehicle.objects.get_or_create(
                plate_number=plate,
                defaults={"owner_name": owner, "phone": phone, "vehicle_type": vtype},
            )
            vehicles.append(v)

        # 5. 示例月卡（含有效、即将到期、已过期）
        today = date.today()
        if not MonthlyCard.objects.exists():
            MonthlyCard.objects.create(
                vehicle=vehicles[0],
                start_date=today - timedelta(days=15),
                end_date=today + timedelta(days=45),
                amount=Decimal("400.00"),
                status=MonthlyCard.STATUS_ACTIVE,
                remark="教职工双月卡",
                created_by=admin_user,
            )
            MonthlyCard.objects.create(
                vehicle=vehicles[1],
                start_date=today - timedelta(days=26),
                end_date=today + timedelta(days=4),
                amount=Decimal("200.00"),
                status=MonthlyCard.STATUS_ACTIVE,
                remark="即将到期演示月卡",
                created_by=admin_user,
            )
            MonthlyCard.objects.create(
                vehicle=vehicles[4],
                start_date=today - timedelta(days=28),
                end_date=today + timedelta(days=2),
                amount=Decimal("200.00"),
                status=MonthlyCard.STATUS_ACTIVE,
                remark="新能源月卡（即将到期）",
                created_by=admin_user,
            )
            MonthlyCard.objects.create(
                vehicle=vehicles[2],
                start_date=today - timedelta(days=60),
                end_date=today - timedelta(days=10),
                amount=Decimal("200.00"),
                status=MonthlyCard.STATUS_EXPIRED,
                remark="历史过期月卡",
                created_by=admin_user,
            )

        # 6. 若尚无停车记录，生成近 7 日真实分布数据 + 若干在场车 + 异常示例
        if not ParkingRecord.objects.exists():
            now = timezone.now()
            rng = random.Random(42)
            temp_plates = ["京N12345", "冀A54321", "豫A77889", "粤A99001", "陕AD55667"]
            all_plates = [v.plate_number for v in vehicles] + temp_plates
            vehicle_map = {v.plate_number: v for v in vehicles}

            for day_offset in range(6, -1, -1):
                day_date = today - timedelta(days=day_offset)
                trips_today = rng.randint(6, 11)
                for _ in range(trips_today):
                    plate = rng.choice(all_plates)
                    v = vehicle_map.get(plate)
                    hour = rng.choice([7, 8, 8, 9, 10, 11, 13, 14, 15, 17, 18, 19, 20])
                    minute = rng.randint(0, 55)
                    entry_dt = datetime(day_date.year, day_date.month, day_date.day, hour, minute)
                    if entry_dt >= now - timedelta(minutes=20):
                        continue
                    stay_mins = rng.choice([10, 45, 75, 110, 155, 220, 340, 520])
                    exit_dt = min(now - timedelta(minutes=5), entry_dt + timedelta(minutes=stay_mins))
                    is_monthly = v.has_active_monthly_card if v else False
                    res = calculate_parking_fee(entry_dt, exit_dt, rule, is_monthly_card=is_monthly)
                    status_map = {
                        "monthly": ParkingRecord.STATUS_MONTHLY,
                        "free": ParkingRecord.STATUS_FREE,
                        "paid": ParkingRecord.STATUS_PAID,
                    }
                    rec = ParkingRecord.objects.create(
                        plate_number=plate,
                        vehicle=v,
                        entry_time=entry_dt,
                        exit_time=exit_dt,
                        duration_minutes=res.duration_minutes,
                        amount=res.amount,
                        billing_detail=res.detail_text,
                        status=status_map[res.billing_type],
                        entry_confidence=round(rng.uniform(0.86, 0.99), 3),
                        exit_confidence=round(rng.uniform(0.85, 0.99), 3),
                        source=ParkingRecord.SOURCE_AUTO,
                        operator=op_user,
                        exit_operator=op_user,
                    )
                    ParkingRecord.objects.filter(pk=rec.pk).update(created_at=entry_dt)

            # 创建 4 辆当前在场车辆并占用对应车位（其中 1 辆超 26 小时触发超时异常）
            parked_samples = [
                (vehicles[0].plate_number, now - timedelta(hours=2, minutes=15)),
                (vehicles[3].plate_number, now - timedelta(minutes=48)),
                (vehicles[5].plate_number, now - timedelta(hours=3, minutes=30)),
                (vehicles[7].plate_number, now - timedelta(hours=27)),
            ]
            free_spaces = list(ParkingSpace.objects.filter(parking_lot=lot, status=ParkingSpace.STATUS_FREE)[:4])
            for idx, (plate, etime) in enumerate(parked_samples):
                v = vehicle_map.get(plate)
                sp = free_spaces[idx] if idx < len(free_spaces) else None
                rec = ParkingRecord.objects.create(
                    plate_number=plate,
                    vehicle=v,
                    parking_space=sp,
                    entry_time=etime,
                    status=ParkingRecord.STATUS_PARKED,
                    entry_confidence=0.95,
                    source=ParkingRecord.SOURCE_AUTO,
                    operator=op_user,
                )
                if sp:
                    sp.status = ParkingSpace.STATUS_OCCUPIED
                    sp.current_plate = plate
                    sp.save(update_fields=["status", "current_plate", "updated_at"])

            # 2 条示例异常
            Anomaly.objects.create(
                plate_number="京Q99881",
                anomaly_type=Anomaly.TYPE_LOW_CONFIDENCE,
                description="入口识别置信度 64.2%，低于阈值 75%，已转人工核验",
                status=Anomaly.STATUS_PENDING,
            )
            Anomaly.objects.create(
                plate_number="津A11223",
                anomaly_type=Anomaly.TYPE_NO_ENTRY,
                description="车辆到达出口未匹配到入场记录，等待人工补录",
                status=Anomaly.STATUS_PENDING,
            )

            OperationLog.objects.create(
                operator=admin_user,
                operator_name=admin_user.username,
                action="config",
                target_type="系统初始化",
                detail="初始化智慧停车管理系统基础数据与演示台账",
            )

        self.stdout.write(
            self.style.SUCCESS(
                "演示数据初始化完成！默认账号：管理员 admin/admin123，收费员 operator/operator123"
            )
        )
