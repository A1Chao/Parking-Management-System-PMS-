from datetime import date, datetime, timedelta
from decimal import Decimal
import uuid

from django.conf import settings
from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class UserProfile(models.Model):
    """用户扩展角色表：区分管理员与收费员权限"""

    ROLE_ADMIN = "admin"
    ROLE_OPERATOR = "operator"
    ROLE_CHOICES = (
        (ROLE_ADMIN, "管理员"),
        (ROLE_OPERATOR, "收费员"),
    )

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="profile", verbose_name="关联账号"
    )
    role = models.CharField(
        max_length=20, choices=ROLE_CHOICES, default=ROLE_OPERATOR, verbose_name="角色"
    )
    phone = models.CharField(max_length=20, blank=True, verbose_name="联系电话")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        db_table = "parking_user_profile"
        verbose_name = "用户角色档案"
        verbose_name_plural = "用户角色档案"

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"

    @property
    def is_admin(self) -> bool:
        return self.role == self.ROLE_ADMIN or self.user.is_superuser


class ParkingLot(models.Model):
    """车场配置表"""

    name = models.CharField(max_length=100, default="智慧校园中心停车场", verbose_name="车场名称")
    total_spaces = models.PositiveIntegerField(default=100, verbose_name="总车位数")
    address = models.CharField(max_length=255, blank=True, verbose_name="车场地址")
    contact_phone = models.CharField(max_length=30, blank=True, verbose_name="联系电话")
    low_confidence_threshold = models.FloatField(
        default=0.75, verbose_name="识别低置信阈值"
    )
    idempotency_seconds = models.PositiveIntegerField(
        default=60, verbose_name="同车牌防重时间(秒)"
    )
    overtime_hours = models.PositiveIntegerField(
        default=24, verbose_name="超时未出场阈值(小时)"
    )
    is_active = models.BooleanField(default=True, verbose_name="是否启用")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        db_table = "parking_lot"
        verbose_name = "车场"
        verbose_name_plural = "车场"

    def __str__(self):
        return f"{self.name} (总车位 {self.total_spaces})"

    @classmethod
    def get_active(cls) -> "ParkingLot":
        lot = cls.objects.filter(is_active=True).first()
        if not lot:
            cfg = getattr(settings, "PARKING_CONFIG", {})
            lot = cls.objects.create(
                name="智慧校园中心停车场",
                total_spaces=60,
                address="校园东门地下及地面综合停车区",
                low_confidence_threshold=cfg.get("LOW_CONFIDENCE_THRESHOLD", 0.75),
                idempotency_seconds=cfg.get("IDEMPOTENCY_SECONDS", 60),
                overtime_hours=cfg.get("OVERTIME_HOURS", 24),
            )
        return lot


class BillingRule(models.Model):
    """计费规则表"""

    name = models.CharField(max_length=100, default="校园标准计费规则", verbose_name="规则名称")
    free_minutes = models.PositiveIntegerField(default=15, verbose_name="免费时长(分钟)")
    billing_unit_minutes = models.PositiveIntegerField(default=15, verbose_name="计费单位(分钟)")
    first_hour_price = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal("5.00"), verbose_name="首小时单价(元)"
    )
    subsequent_price = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal("2.00"), verbose_name="后续每小时单价(元)"
    )
    daily_cap = models.DecimalField(
        max_digits=8, decimal_places=2, default=Decimal("30.00"), verbose_name="单日封顶(元)"
    )
    is_active = models.BooleanField(default=True, verbose_name="是否启用")
    remark = models.CharField(max_length=255, blank=True, verbose_name="规则说明")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        db_table = "parking_billing_rule"
        verbose_name = "计费规则"
        verbose_name_plural = "计费规则"

    def __str__(self):
        return f"{self.name} (免费{self.free_minutes}分/首时{self.first_hour_price}元/封顶{self.daily_cap}元)"

    @classmethod
    def get_active(cls) -> "BillingRule":
        rule = cls.objects.filter(is_active=True).first()
        if not rule:
            defaults = getattr(settings, "PARKING_CONFIG", {}).get("DEFAULT_BILLING", {})
            rule = cls.objects.create(
                name="校园标准计费规则",
                free_minutes=int(defaults.get("free_minutes", 15)),
                billing_unit_minutes=int(defaults.get("billing_unit_minutes", 15)),
                first_hour_price=Decimal(str(defaults.get("first_hour_price", "5.00"))),
                subsequent_price=Decimal(str(defaults.get("subsequent_price", "2.00"))),
                daily_cap=Decimal(str(defaults.get("daily_cap", "30.00"))),
                remark="免费15分钟；首小时5元；之后2元/小时，按15分钟向上取整；单日封顶30元；跨天按自然日分别计算",
            )
        return rule


class Vehicle(models.Model):
    """车辆档案表"""

    TYPE_SEDAN = "sedan"
    TYPE_SUV = "suv"
    TYPE_MPV = "mpv"
    TYPE_EV = "ev"
    TYPE_TRUCK = "truck"
    TYPE_OTHER = "other"
    VEHICLE_TYPE_CHOICES = (
        (TYPE_SEDAN, "小型轿车"),
        (TYPE_SUV, "SUV"),
        (TYPE_MPV, "MPV商务车"),
        (TYPE_EV, "新能源车"),
        (TYPE_TRUCK, "小型货车"),
        (TYPE_OTHER, "其他车型"),
    )

    STATUS_ACTIVE = "active"
    STATUS_BLACKLIST = "blacklisted"
    STATUS_DISABLED = "disabled"
    STATUS_CHOICES = (
        (STATUS_ACTIVE, "正常"),
        (STATUS_BLACKLIST, "黑名单"),
        (STATUS_DISABLED, "停用"),
    )

    plate_number = models.CharField(
        max_length=16, unique=True, db_index=True, verbose_name="车牌号"
    )
    owner_name = models.CharField(max_length=50, verbose_name="车主姓名")
    phone = models.CharField(max_length=20, db_index=True, verbose_name="手机号")
    vehicle_type = models.CharField(
        max_length=20, choices=VEHICLE_TYPE_CHOICES, default=TYPE_SEDAN, verbose_name="车型"
    )
    photo = models.ImageField(
        upload_to="vehicles/%Y/%m/", null=True, blank=True, verbose_name="车辆照片"
    )
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE, verbose_name="状态"
    )
    remark = models.CharField(max_length=255, blank=True, verbose_name="备注")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        db_table = "parking_vehicle"
        ordering = ["-created_at"]
        verbose_name = "车辆档案"
        verbose_name_plural = "车辆档案"

    def __str__(self):
        return f"{self.plate_number} - {self.owner_name}"

    def get_active_monthly_card(self, on_date: date | None = None):
        check_date = on_date or date.today()
        return (
            self.monthly_cards.filter(
                status=MonthlyCard.STATUS_ACTIVE,
                start_date__lte=check_date,
                end_date__gte=check_date,
            )
            .order_by("-end_date")
            .first()
        )

    @property
    def has_active_monthly_card(self) -> bool:
        return self.get_active_monthly_card() is not None


class MonthlyCard(models.Model):
    """月卡管理表"""

    STATUS_ACTIVE = "active"
    STATUS_EXPIRED = "expired"
    STATUS_REVOKED = "revoked"
    STATUS_CHOICES = (
        (STATUS_ACTIVE, "有效"),
        (STATUS_EXPIRED, "已过期"),
        (STATUS_REVOKED, "已作废"),
    )

    vehicle = models.ForeignKey(
        Vehicle,
        on_delete=models.CASCADE,
        related_name="monthly_cards",
        verbose_name="关联车辆",
    )
    start_date = models.DateField(verbose_name="生效日期")
    end_date = models.DateField(verbose_name="到期日期")
    amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("200.00"), verbose_name="月卡金额(元)"
    )
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE, verbose_name="状态"
    )
    remark = models.CharField(max_length=255, blank=True, verbose_name="备注")
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_monthly_cards",
        verbose_name="办理人",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        db_table = "parking_monthly_card"
        ordering = ["-created_at"]
        verbose_name = "月卡"
        verbose_name_plural = "月卡"

    def __str__(self):
        return f"{self.vehicle.plate_number} ({self.start_date} ~ {self.end_date})"

    @property
    def days_remaining(self) -> int:
        return (self.end_date - date.today()).days

    @property
    def effective_status(self) -> str:
        if self.status == self.STATUS_REVOKED:
            return self.STATUS_REVOKED
        if self.end_date < date.today():
            return self.STATUS_EXPIRED
        return self.STATUS_ACTIVE

    @property
    def effective_status_display(self) -> str:
        mapping = dict(self.STATUS_CHOICES)
        return mapping.get(self.effective_status, self.get_status_display())

    @property
    def is_expiring_soon(self) -> bool:
        warn_days = getattr(settings, "PARKING_CONFIG", {}).get(
            "MONTHLY_CARD_WARN_DAYS", 7
        )
        return (
            self.effective_status == self.STATUS_ACTIVE
            and 0 <= self.days_remaining <= warn_days
        )

    @classmethod
    def sync_expired_cards(cls):
        """将已过期但状态仍为有效的月卡同步为已过期"""
        cls.objects.filter(
            status=cls.STATUS_ACTIVE, end_date__lt=date.today()
        ).update(status=cls.STATUS_EXPIRED)


class ParkingSpace(models.Model):
    """车位级管理表（选做扩展1）"""

    TYPE_STANDARD = "standard"
    TYPE_EV = "ev"
    TYPE_ACCESSIBLE = "accessible"
    SPACE_TYPE_CHOICES = (
        (TYPE_STANDARD, "标准车位"),
        (TYPE_EV, "新能源充电车位"),
        (TYPE_ACCESSIBLE, "无障碍车位"),
    )

    STATUS_FREE = "free"
    STATUS_OCCUPIED = "occupied"
    STATUS_MAINTENANCE = "maintenance"
    STATUS_CHOICES = (
        (STATUS_FREE, "空闲"),
        (STATUS_OCCUPIED, "占用"),
        (STATUS_MAINTENANCE, "维护中"),
    )

    parking_lot = models.ForeignKey(
        ParkingLot,
        on_delete=models.CASCADE,
        related_name="spaces",
        verbose_name="所属车场",
    )
    code = models.CharField(max_length=20, verbose_name="车位编号")
    zone = models.CharField(max_length=30, default="A区", verbose_name="区域")
    space_type = models.CharField(
        max_length=20,
        choices=SPACE_TYPE_CHOICES,
        default=TYPE_STANDARD,
        verbose_name="车位类型",
    )
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default=STATUS_FREE, verbose_name="占用状态"
    )
    current_plate = models.CharField(max_length=16, blank=True, verbose_name="当前停放车牌")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        db_table = "parking_space"
        unique_together = (("parking_lot", "code"),)
        ordering = ["zone", "code"]
        verbose_name = "车位"
        verbose_name_plural = "车位"

    def __str__(self):
        return f"{self.zone}-{self.code} ({self.get_status_display()})"


def generate_record_no() -> str:
    return f"PK{datetime.now().strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:4].upper()}"


class ParkingRecord(models.Model):
    """停车记录与台账表"""

    STATUS_PARKED = "parked"
    STATUS_PAID = "paid"
    STATUS_FREE = "free"
    STATUS_MONTHLY = "monthly"
    STATUS_ANOMALY = "anomaly"
    STATUS_VOID = "void"
    STATUS_CHOICES = (
        (STATUS_PARKED, "在场"),
        (STATUS_PAID, "已收费"),
        (STATUS_FREE, "免费"),
        (STATUS_MONTHLY, "月卡"),
        (STATUS_ANOMALY, "异常"),
        (STATUS_VOID, "已作废"),
    )

    SOURCE_AUTO = "auto"
    SOURCE_MANUAL = "manual"
    SOURCE_BACKFILL = "backfill"
    SOURCE_CHOICES = (
        (SOURCE_AUTO, "自动识别"),
        (SOURCE_MANUAL, "人工录入"),
        (SOURCE_BACKFILL, "异常补录"),
    )

    record_no = models.CharField(
        max_length=32, unique=True, default=generate_record_no, verbose_name="记录编号"
    )
    plate_number = models.CharField(max_length=16, db_index=True, verbose_name="车牌号")
    vehicle = models.ForeignKey(
        Vehicle,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="parking_records",
        verbose_name="关联车辆档案",
    )
    parking_space = models.ForeignKey(
        ParkingSpace,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="parking_records",
        verbose_name="停放车位",
    )
    entry_time = models.DateTimeField(null=True, blank=True, db_index=True, verbose_name="入场时间")
    exit_time = models.DateTimeField(null=True, blank=True, db_index=True, verbose_name="出场时间")
    duration_minutes = models.PositiveIntegerField(default=0, verbose_name="停车时长(分钟)")
    amount = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0.00"), verbose_name="实收金额(元)"
    )
    billing_detail = models.TextField(blank=True, verbose_name="计费明细")
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PARKED,
        db_index=True,
        verbose_name="状态",
    )
    entry_image = models.ImageField(
        upload_to="captures/entry/%Y/%m/", null=True, blank=True, verbose_name="入口抓拍图"
    )
    exit_image = models.ImageField(
        upload_to="captures/exit/%Y/%m/", null=True, blank=True, verbose_name="出口抓拍图"
    )
    entry_confidence = models.FloatField(null=True, blank=True, verbose_name="入场识别置信度")
    exit_confidence = models.FloatField(null=True, blank=True, verbose_name="出场识别置信度")
    source = models.CharField(
        max_length=20, choices=SOURCE_CHOICES, default=SOURCE_AUTO, verbose_name="数据来源"
    )
    operator = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="operated_parking_records",
        verbose_name="操作员",
    )
    exit_operator = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="exit_parking_records",
        verbose_name="出场操作员",
    )
    remark = models.CharField(max_length=255, blank=True, verbose_name="备注")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    class Meta:
        db_table = "parking_record"
        ordering = ["-created_at"]
        verbose_name = "停车记录"
        verbose_name_plural = "停车记录"

    def __str__(self):
        return f"{self.record_no} | {self.plate_number} ({self.get_status_display()})"

    @property
    def duration_display(self) -> str:
        mins = self.duration_minutes
        if self.status == self.STATUS_PARKED and self.entry_time:
            delta = timezone.now() - self.entry_time
            mins = max(0, int(delta.total_seconds() // 60))
        hours, rem = divmod(mins, 60)
        days, hours = divmod(hours, 24)
        parts = []
        if days:
            parts.append(f"{days}天")
        if hours:
            parts.append(f"{hours}小时")
        parts.append(f"{rem}分钟")
        return "".join(parts)


class Anomaly(models.Model):
    """异常台账表"""

    TYPE_NO_ENTRY = "no_entry"
    TYPE_DUPLICATE_ENTRY = "duplicate_entry"
    TYPE_OVERTIME = "overtime"
    TYPE_LOW_CONFIDENCE = "low_confidence"
    TYPE_LOT_FULL = "lot_full"
    TYPE_CHOICES = (
        (TYPE_NO_ENTRY, "无入场记录"),
        (TYPE_DUPLICATE_ENTRY, "重复入场"),
        (TYPE_OVERTIME, "超时未出场"),
        (TYPE_LOW_CONFIDENCE, "识别低置信"),
        (TYPE_LOT_FULL, "车位已满"),
    )

    STATUS_PENDING = "pending"
    STATUS_RESOLVED = "resolved"
    STATUS_IGNORED = "ignored"
    STATUS_CHOICES = (
        (STATUS_PENDING, "待处理"),
        (STATUS_RESOLVED, "已处理"),
        (STATUS_IGNORED, "已忽略"),
    )

    record = models.ForeignKey(
        ParkingRecord,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="anomalies",
        verbose_name="关联停车记录",
    )
    plate_number = models.CharField(max_length=16, blank=True, db_index=True, verbose_name="车牌号")
    anomaly_type = models.CharField(
        max_length=30, choices=TYPE_CHOICES, db_index=True, verbose_name="异常类型"
    )
    description = models.TextField(verbose_name="异常说明")
    capture_image = models.ImageField(
        upload_to="captures/anomaly/%Y/%m/", null=True, blank=True, verbose_name="异常抓拍图"
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
        verbose_name="处理状态",
    )
    handler = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="handled_anomalies",
        verbose_name="处理人",
    )
    handle_note = models.TextField(blank=True, verbose_name="处理说明")
    handled_at = models.DateTimeField(null=True, blank=True, verbose_name="处理时间")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="发生时间")

    class Meta:
        db_table = "parking_anomaly"
        ordering = ["-created_at"]
        verbose_name = "异常记录"
        verbose_name_plural = "异常记录"

    def __str__(self):
        return f"[{self.get_anomaly_type_display()}] {self.plate_number or '未识别'}"


class OperationLog(models.Model):
    """操作日志表"""

    ACTION_CHOICES = (
        ("login", "用户登录"),
        ("logout", "用户注销"),
        ("create", "新增"),
        ("update", "修改"),
        ("delete", "删除"),
        ("entry", "车辆入场"),
        ("exit", "车辆出场"),
        ("backfill", "补录入场结算"),
        ("price_adjust", "人工改价"),
        ("void", "作废记录"),
        ("batch_void", "批量作废"),
        ("import", "Excel导入"),
        ("export", "Excel导出"),
        ("renew", "月卡续费"),
        ("batch_extend", "月卡批量延期"),
        ("handle_anomaly", "异常处理"),
        ("config", "系统配置"),
    )

    operator = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="operation_logs",
        verbose_name="操作人",
    )
    operator_name = models.CharField(max_length=50, blank=True, verbose_name="操作人账号")
    action = models.CharField(
        max_length=30, choices=ACTION_CHOICES, db_index=True, verbose_name="动作"
    )
    target_type = models.CharField(max_length=50, verbose_name="操作对象")
    target_id = models.CharField(max_length=64, blank=True, verbose_name="对象标识")
    detail = models.TextField(verbose_name="操作明细")
    ip_address = models.GenericIPAddressField(null=True, blank=True, verbose_name="来源IP")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="操作时间")

    class Meta:
        db_table = "parking_operation_log"
        ordering = ["-created_at"]
        verbose_name = "操作日志"
        verbose_name_plural = "操作日志"

    def __str__(self):
        return f"{self.operator_name} {self.get_action_display()} {self.target_type}"
