"""
停车计费纯函数引擎（utils/billing.py）
规则来源：传入的规则参数对象/字典（来自数据库 BillingRule），视图层不写死任何费率。
默认规则：免费 15 分钟；首小时 5 元；之后 2 元/小时；按 15 分钟向上取整；单日封顶 30 元；跨天按自然日分别计算。
有效期内月卡车辆免收停车费。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Any


@dataclass(frozen=True)
class BillingRuleSpec:
    free_minutes: int = 15
    billing_unit_minutes: int = 15
    first_hour_price: Decimal = Decimal("5.00")
    subsequent_price: Decimal = Decimal("2.00")
    daily_cap: Decimal = Decimal("30.00")

    @classmethod
    def from_obj(cls, rule: Any) -> "BillingRuleSpec":
        if isinstance(rule, cls):
            return rule
        if isinstance(rule, dict):
            return cls(
                free_minutes=int(rule["free_minutes"]),
                billing_unit_minutes=int(rule["billing_unit_minutes"]),
                first_hour_price=Decimal(str(rule["first_hour_price"])),
                subsequent_price=Decimal(str(rule["subsequent_price"])),
                daily_cap=Decimal(str(rule["daily_cap"])),
            )
        return cls(
            free_minutes=int(rule.free_minutes),
            billing_unit_minutes=int(rule.billing_unit_minutes),
            first_hour_price=Decimal(str(rule.first_hour_price)),
            subsequent_price=Decimal(str(rule.subsequent_price)),
            daily_cap=Decimal(str(rule.daily_cap)),
        )


@dataclass
class DayBreakdown:
    date_str: str
    start_str: str
    end_str: str
    actual_minutes: int
    billed_minutes: int
    raw_fee: Decimal
    final_fee: Decimal
    capped: bool
    note: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date_str,
            "start": self.start_str,
            "end": self.end_str,
            "actual_minutes": self.actual_minutes,
            "billed_minutes": self.billed_minutes,
            "raw_fee": str(self.raw_fee),
            "final_fee": str(self.final_fee),
            "capped": self.capped,
            "note": self.note,
        }


@dataclass
class BillingResult:
    duration_minutes: int
    amount: Decimal
    billing_type: str  # "monthly" | "free" | "paid"
    detail_text: str
    day_breakdowns: list[DayBreakdown] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "duration_minutes": self.duration_minutes,
            "duration_display": format_duration_minutes(self.duration_minutes),
            "amount": f"{self.amount:.2f}",
            "billing_type": self.billing_type,
            "detail_text": self.detail_text,
            "day_breakdowns": [d.to_dict() for d in self.day_breakdowns],
        }


def _money(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_duration_minutes(minutes: int) -> str:
    minutes = max(0, int(minutes))
    hours, rem = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    parts = []
    if days:
        parts.append(f"{days}天")
    if hours:
        parts.append(f"{hours}小时")
    parts.append(f"{rem}分钟")
    return "".join(parts)


def _split_by_natural_day(
    start: datetime, end: datetime
) -> list[tuple[datetime, datetime]]:
    """将时间区间按自然日 00:00:00 切分"""
    segments: list[tuple[datetime, datetime]] = []
    cur = start
    while cur < end:
        next_midnight = datetime.combine(cur.date() + timedelta(days=1), time.min)
        seg_end = min(end, next_midnight)
        if seg_end > cur:
            segments.append((cur, seg_end))
        cur = seg_end
    return segments


def _calculate_single_day_segment(
    seg_start: datetime,
    seg_end: datetime,
    spec: BillingRuleSpec,
) -> DayBreakdown:
    """
    计算单个自然日片段费用：
    - 计费单位向上取整（如每 15 分钟为 1 计费单位）
    - 首小时收 first_hour_price（如 5.00 元）
    - 超出首小时部分按计费单位计收 subsequent_price * (unit / 60)
    - 单日不超过 daily_cap（如 30.00 元）
    """
    seg_seconds = (seg_end - seg_start).total_seconds()
    actual_minutes = math.ceil(seg_seconds / 60.0)
    unit = max(1, spec.billing_unit_minutes)

    # 按计费单位向上取整得到计费分钟数
    billed_units = math.ceil(seg_seconds / (unit * 60.0))
    billed_minutes = billed_units * unit

    if billed_minutes <= 60:
        raw_fee = _money(spec.first_hour_price)
        note = f"首小时{spec.first_hour_price:.2f}元"
    else:
        extra_minutes = billed_minutes - 60
        extra_units = math.ceil(extra_minutes / unit)
        unit_price = spec.subsequent_price * Decimal(unit) / Decimal(60)
        extra_fee = _money(unit_price * Decimal(extra_units))
        raw_fee = _money(spec.first_hour_price + extra_fee)
        note = (
            f"首小时{spec.first_hour_price:.2f}元 + "
            f"续时{extra_minutes}分钟({extra_units}×{unit_price:.2f}元)"
        )

    capped = raw_fee > spec.daily_cap
    final_fee = _money(spec.daily_cap if capped else raw_fee)
    if capped:
        note += f" → 触发日封顶{spec.daily_cap:.2f}元"

    end_display = (
        "24:00"
        if seg_end.time() == time.min and seg_end.date() > seg_start.date()
        else seg_end.strftime("%H:%M")
    )
    return DayBreakdown(
        date_str=seg_start.strftime("%Y-%m-%d"),
        start_str=seg_start.strftime("%H:%M"),
        end_str=end_display,
        actual_minutes=actual_minutes,
        billed_minutes=billed_minutes,
        raw_fee=raw_fee,
        final_fee=final_fee,
        capped=capped,
        note=note,
    )


def calculate_parking_fee(
    entry_time: datetime,
    exit_time: datetime,
    rule: Any,
    is_monthly_card: bool = False,
) -> BillingResult:
    """
    纯函数计费入口：
    :param entry_time: 入场时间
    :param exit_time: 出场时间
    :param rule: BillingRule 模型实例、BillingRuleSpec 或包含费率字段的 dict
    :param is_monthly_card: 是否存在有效期内月卡
    :return: BillingResult（时长、应收金额、计费类型、计费明细文本、按自然日拆分列表）
    """
    spec = BillingRuleSpec.from_obj(rule)

    if exit_time <= entry_time:
        return BillingResult(
            duration_minutes=0,
            amount=Decimal("0.00"),
            billing_type="monthly" if is_monthly_card else "free",
            detail_text="入出场时间相同，停车 0 分钟，应收 0.00 元",
            day_breakdowns=[],
        )

    total_seconds = (exit_time - entry_time).total_seconds()
    duration_minutes = math.ceil(total_seconds / 60.0)
    duration_str = format_duration_minutes(duration_minutes)

    # 1. 有效月卡免收停车费
    if is_monthly_card:
        return BillingResult(
            duration_minutes=duration_minutes,
            amount=Decimal("0.00"),
            billing_type="monthly",
            detail_text=f"有效期内月卡车辆，停车 {duration_str}，免收停车费（0.00元）",
            day_breakdowns=[],
        )

    # 2. 未超过免费时长（精确按秒判断，15分0秒以内免费，15分1秒开始计费）
    if total_seconds <= spec.free_minutes * 60:
        return BillingResult(
            duration_minutes=duration_minutes,
            amount=Decimal("0.00"),
            billing_type="free",
            detail_text=(
                f"停车 {duration_str}，未超过免费时长 {spec.free_minutes} 分钟，免费放行（0.00元）"
            ),
            day_breakdowns=[],
        )

    # 3. 按自然日分别计算并求和
    segments = _split_by_natural_day(entry_time, exit_time)
    breakdowns: list[DayBreakdown] = []
    total_fee = Decimal("0.00")
    parts: list[str] = []

    for seg_start, seg_end in segments:
        day_item = _calculate_single_day_segment(seg_start, seg_end, spec)
        breakdowns.append(day_item)
        total_fee += day_item.final_fee
        parts.append(
            f"{day_item.date_str} ({day_item.start_str}-{day_item.end_str}, "
            f"实际{day_item.actual_minutes}分/计费{day_item.billed_minutes}分): "
            f"{day_item.note} = {day_item.final_fee:.2f}元"
        )

    total_fee = _money(total_fee)
    prefix = (
        f"跨{len(breakdowns)}个自然日计费，总停车{duration_str}。"
        if len(breakdowns) > 1
        else f"总停车{duration_str}。"
    )
    detail_text = f"{prefix} " + "；".join(parts) + f"。合计应收 {total_fee:.2f} 元。"

    return BillingResult(
        duration_minutes=duration_minutes,
        amount=total_fee,
        billing_type="paid",
        detail_text=detail_text,
        day_breakdowns=breakdowns,
    )
