from datetime import date, datetime, timedelta
from decimal import Decimal
from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone
import openpyxl

from parking.models import (
    Anomaly,
    BillingRule,
    MonthlyCard,
    ParkingLot,
    ParkingRecord,
    ParkingSpace,
    UserProfile,
    Vehicle,
)
from utils.billing import BillingRuleSpec, calculate_parking_fee
from utils.plate import normalize_plate, validate_cn_plate


class BillingPureFunctionTests(TestCase):
    """验证 utils/billing.py 纯函数计费规则"""

    def setUp(self):
        self.rule = BillingRuleSpec(
            free_minutes=15,
            billing_unit_minutes=15,
            first_hour_price=Decimal("5.00"),
            subsequent_price=Decimal("2.00"),
            daily_cap=Decimal("30.00"),
        )

    def test_free_within_15_minutes(self):
        t0 = datetime(2026, 12, 7, 10, 0, 0)
        res = calculate_parking_fee(t0, t0 + timedelta(minutes=15), self.rule)
        self.assertEqual(res.amount, Decimal("0.00"))
        self.assertEqual(res.billing_type, "free")

    def test_first_hour_price(self):
        t0 = datetime(2026, 12, 7, 10, 0, 0)
        res16 = calculate_parking_fee(t0, t0 + timedelta(minutes=16), self.rule)
        res60 = calculate_parking_fee(t0, t0 + timedelta(minutes=60), self.rule)
        self.assertEqual(res16.amount, Decimal("5.00"))
        self.assertEqual(res60.amount, Decimal("5.00"))

    def test_subsequent_15min_rounding_up(self):
        t0 = datetime(2026, 12, 7, 10, 0, 0)
        # 61 分钟 -> 计费 75 分钟 -> 首小时 5.00 + 1*0.50 = 5.50
        res61 = calculate_parking_fee(t0, t0 + timedelta(minutes=61), self.rule)
        self.assertEqual(res61.amount, Decimal("5.50"))
        # 120 分钟 -> 首小时 5.00 + 4*0.50 = 7.00
        res120 = calculate_parking_fee(t0, t0 + timedelta(minutes=120), self.rule)
        self.assertEqual(res120.amount, Decimal("7.00"))

    def test_daily_cap(self):
        t0 = datetime(2026, 12, 7, 8, 0, 0)
        # 15 小时：5 + 14*2 = 33 -> 封顶 30.00
        res = calculate_parking_fee(t0, t0 + timedelta(hours=15), self.rule)
        self.assertEqual(res.amount, Decimal("30.00"))
        self.assertTrue(res.day_breakdowns[0].capped)

    def test_cross_natural_day_billing(self):
        # 12-06 23:00 ~ 12-07 02:00: Day1(60m)=5.00 + Day2(120m)=7.00 = 12.00
        t0 = datetime(2026, 12, 6, 23, 0, 0)
        t1 = datetime(2026, 12, 7, 2, 0, 0)
        res = calculate_parking_fee(t0, t1, self.rule)
        self.assertEqual(len(res.day_breakdowns), 2)
        self.assertEqual(res.amount, Decimal("12.00"))

    def test_monthly_card_is_free(self):
        t0 = datetime(2026, 12, 6, 8, 0, 0)
        t1 = datetime(2026, 12, 7, 18, 0, 0)
        res = calculate_parking_fee(t0, t1, self.rule, is_monthly_card=True)
        self.assertEqual(res.amount, Decimal("0.00"))
        self.assertEqual(res.billing_type, "monthly")


class PlateValidationTests(TestCase):
    def test_valid_and_invalid_cn_plates(self):
        self.assertTrue(validate_cn_plate("京A88888"))
        self.assertTrue(validate_cn_plate("粤BD12345"))
        self.assertTrue(validate_cn_plate("苏AF09876"))
        self.assertTrue(validate_cn_plate("沪A·1234学"))
        self.assertEqual(normalize_plate("京a 88888"), "京A88888")
        self.assertFalse(validate_cn_plate("ABC1234"))
        self.assertFalse(validate_cn_plate("京I12345"))  # 禁用字母 I
        self.assertFalse(validate_cn_plate("京A123"))


class ParkingWorkflowIntegrationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin_t", "a@t.com", "pass1234")
        UserProfile.objects.create(user=self.admin, role=UserProfile.ROLE_ADMIN)
        self.operator = User.objects.create_user("op_t", "o@t.com", "pass1234")
        UserProfile.objects.create(user=self.operator, role=UserProfile.ROLE_OPERATOR)
        self.lot = ParkingLot.objects.create(
            name="测试车场", total_spaces=2, idempotency_seconds=60, low_confidence_threshold=0.75
        )
        self.rule = BillingRule.get_active()
        self.client = Client()

    def test_auth_whitelist_and_captcha_login(self):
        # 未登录访问首页跳转登录页
        resp = self.client.get(reverse("parking:dashboard"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login/", resp["Location"])

        # 白名单可访问验证码
        cap_resp = self.client.get(reverse("parking:captcha"))
        self.assertEqual(cap_resp.status_code, 200)
        code = self.client.session["login_captcha"]

        # 使用正确验证码登录
        login_resp = self.client.post(
            reverse("parking:login"),
            {"username": "admin_t", "password": "pass1234", "captcha": code},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(login_resp.status_code, 200)
        self.assertTrue(login_resp.json()["status"])

    def test_vehicle_and_monthly_card_validation_and_import(self):
        self.client.force_login(self.admin)

        # 非法车牌报字段级错误
        bad_v = self.client.post(
            reverse("parking:vehicle_save"),
            {"plate_number": "BAD123", "owner_name": "张三", "phone": "13800138000", "vehicle_type": "sedan", "status": "active"},
        )
        self.assertEqual(bad_v.status_code, 200)
        body = bad_v.json()
        self.assertFalse(body["status"])
        self.assertIn("plate_number", body["errors"])

        # 合法新增车辆
        ok_v = self.client.post(
            reverse("parking:vehicle_save"),
            {"plate_number": "京A88888", "owner_name": "张三", "phone": "13800138000", "vehicle_type": "sedan", "status": "active"},
        )
        self.assertTrue(ok_v.json()["status"])
        vid = ok_v.json()["data"]["id"]

        # 月卡到期早于生效报字段级错误
        today = date.today()
        bad_mc = self.client.post(
            reverse("parking:monthly_card_save"),
            {
                "vehicle": vid,
                "start_date": today.strftime("%Y-%m-%d"),
                "end_date": (today - timedelta(days=1)).strftime("%Y-%m-%d"),
                "amount": "200.00",
                "status": "active",
            },
        )
        self.assertFalse(bad_mc.json()["status"])
        self.assertIn("end_date", bad_mc.json()["errors"])

        # 正常办卡
        ok_mc = self.client.post(
            reverse("parking:monthly_card_save"),
            {
                "vehicle": vid,
                "start_date": today.strftime("%Y-%m-%d"),
                "end_date": (today + timedelta(days=30)).strftime("%Y-%m-%d"),
                "amount": "200.00",
                "status": "active",
            },
        )
        self.assertTrue(ok_mc.json()["status"])

        # Excel 批量导入：京A88888 已有有效月卡应跳过，粤BD12345 应导入
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["车牌号", "车主", "手机", "生效日期", "到期日期", "金额", "备注"])
        ws.append(["京A88888", "张三", "13800138000", today.strftime("%Y-%m-%d"), (today + timedelta(days=30)).strftime("%Y-%m-%d"), 200, ""])
        ws.append(["粤BD12345", "李四", "13900139000", today.strftime("%Y-%m-%d"), (today + timedelta(days=30)).strftime("%Y-%m-%d"), 200, "新能源"])
        buf = BytesIO()
        wb.save(buf)
        upload = SimpleUploadedFile(
            "cards.xlsx",
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        imp = self.client.post(reverse("parking:monthly_card_import"), {"file": upload})
        imp_json = imp.json()
        self.assertTrue(imp_json["status"])
        self.assertEqual(imp_json["data"]["imported"], 1)
        self.assertEqual(imp_json["data"]["skipped"], 1)

    def test_entry_idempotency_duplicate_and_lot_full(self):
        self.client.force_login(self.operator)

        # 1. 第 1 辆车入场
        r1 = self.client.post(reverse("parking:gate_entry_confirm"), {"plate_number": "沪A11111"})
        self.assertTrue(r1.json()["status"])
        self.assertEqual(r1.json()["data"]["action"], "entered")

        # 2. 60 秒内同车牌重复请求 -> 幂等
        r2 = self.client.post(reverse("parking:gate_entry_confirm"), {"plate_number": "沪A11111"})
        self.assertTrue(r2.json()["status"])
        self.assertEqual(r2.json()["data"]["action"], "idempotent")
        self.assertEqual(ParkingRecord.objects.filter(plate_number="沪A11111").count(), 1)

        # 3. 超过 60 秒再次入场 -> 记重复入场异常
        ParkingRecord.objects.filter(plate_number="沪A11111").update(
            entry_time=timezone.now() - timedelta(minutes=10)
        )
        r3 = self.client.post(reverse("parking:gate_entry_confirm"), {"plate_number": "沪A11111"})
        self.assertEqual(r3.json()["data"]["action"], "duplicate_entry")
        self.assertTrue(Anomaly.objects.filter(anomaly_type=Anomaly.TYPE_DUPLICATE_ENTRY).exists())

        # 4. 第 2 辆车入场后车位满（total_spaces=2），第 3 辆被拒绝并记车位已满异常
        self.client.post(reverse("parking:gate_entry_confirm"), {"plate_number": "沪A22222"})
        r_full = self.client.post(reverse("parking:gate_entry_confirm"), {"plate_number": "沪A33333"})
        self.assertFalse(r_full.json()["status"])
        self.assertTrue(Anomaly.objects.filter(anomaly_type=Anomaly.TYPE_LOT_FULL).exists())

    def test_exit_no_entry_and_backfill_and_dashboard_drilldown(self):
        self.client.force_login(self.admin)

        # 无入场记录直接出场 -> 记异常
        r_no = self.client.post(reverse("parking:gate_exit_preview"), {"plate_number": "浙A99999"})
        self.assertEqual(r_no.json()["data"]["action"], "no_entry")
        anomaly_id = r_no.json()["data"]["anomaly_id"]

        # 人工补录 2 小时前入场结算 -> 收费 7.00 元，并闭环异常
        entry_iso = (timezone.now() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
        r_bf = self.client.post(
            reverse("parking:gate_exit_settle"),
            {
                "mode": "backfill",
                "plate_number": "浙A99999",
                "anomaly_id": anomaly_id,
                "backfill_entry_time": entry_iso,
            },
        )
        self.assertTrue(r_bf.json()["status"])
        self.assertEqual(Anomaly.objects.get(pk=anomaly_id).status, Anomaly.STATUS_RESOLVED)

        # 图表联动查询当日流水
        today_str = date.today().strftime("%Y-%m-%d")
        dd = self.client.get(reverse("parking:dashboard_day_detail_api") + f"?date={today_str}")
        self.assertTrue(dd.json()["status"])
        self.assertGreaterEqual(dd.json()["data"]["count"], 1)
