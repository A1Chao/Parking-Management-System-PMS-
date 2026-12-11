import re

from django import forms

from utils.plate import normalize_plate, validate_cn_plate
from .models import BillingRule, MonthlyCard, ParkingLot, ParkingSpace, Vehicle

PHONE_REGEX = re.compile(r"^1[3-9]\d{9}$")


class VehicleForm(forms.ModelForm):
    """车辆档案 ModelForm：严格校验中国车牌号与手机号"""

    class Meta:
        model = Vehicle
        fields = [
            "plate_number",
            "owner_name",
            "phone",
            "vehicle_type",
            "photo",
            "status",
            "remark",
        ]
        widgets = {
            "plate_number": forms.TextInput(
                attrs={
                    "class": "form-control text-uppercase",
                    "placeholder": "例如：京A88888 或 粤BD12345",
                    "maxlength": 10,
                }
            ),
            "owner_name": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "请输入车主姓名"}
            ),
            "phone": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "11位手机号码",
                    "maxlength": 11,
                }
            ),
            "vehicle_type": forms.Select(attrs={"class": "form-select"}),
            "photo": forms.ClearableFileInput(
                attrs={"class": "form-control", "accept": "image/*"}
            ),
            "status": forms.Select(attrs={"class": "form-select"}),
            "remark": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "选填备注信息"}
            ),
        }

    def clean_plate_number(self):
        raw = self.cleaned_data.get("plate_number", "")
        plate = normalize_plate(raw)
        if not plate:
            raise forms.ValidationError("请输入车牌号")
        if not validate_cn_plate(plate):
            raise forms.ValidationError(
                "车牌号不符合中国车牌格式（如：京A88888 或新能源 粤BD12345）"
            )
        qs = Vehicle.objects.filter(plate_number=plate)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError(f"车牌号 {plate} 已存在，请勿重复添加")
        return plate

    def clean_phone(self):
        phone = (self.cleaned_data.get("phone") or "").strip()
        if not PHONE_REGEX.match(phone):
            raise forms.ValidationError("请输入有效的 11 位中国大陆手机号")
        return phone


class MonthlyCardForm(forms.ModelForm):
    """月卡 ModelForm：日期选择控件 + 到期日期早于生效日期报字段级错误"""

    class Meta:
        model = MonthlyCard
        fields = ["vehicle", "start_date", "end_date", "amount", "status", "remark"]
        widgets = {
            "vehicle": forms.Select(attrs={"class": "form-select"}),
            "start_date": forms.DateInput(
                attrs={"class": "form-control", "type": "date"}
            ),
            "end_date": forms.DateInput(
                attrs={"class": "form-control", "type": "date"}
            ),
            "amount": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.01", "min": "0"}
            ),
            "status": forms.Select(attrs={"class": "form-select"}),
            "remark": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "选填备注"}
            ),
        }

    def clean_amount(self):
        amount = self.cleaned_data.get("amount")
        if amount is None or amount < 0:
            raise forms.ValidationError("月卡金额不能为负数")
        return amount

    def clean(self):
        cleaned = super().clean()
        start_date = cleaned.get("start_date")
        end_date = cleaned.get("end_date")
        if start_date and end_date and end_date < start_date:
            self.add_error("end_date", "到期日期不能早于生效日期")
        return cleaned


class ParkingLotForm(forms.ModelForm):
    class Meta:
        model = ParkingLot
        fields = [
            "name",
            "total_spaces",
            "address",
            "contact_phone",
            "low_confidence_threshold",
            "idempotency_seconds",
            "overtime_hours",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "total_spaces": forms.NumberInput(
                attrs={"class": "form-control", "min": 1}
            ),
            "address": forms.TextInput(attrs={"class": "form-control"}),
            "contact_phone": forms.TextInput(attrs={"class": "form-control"}),
            "low_confidence_threshold": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.01", "min": "0.1", "max": "0.99"}
            ),
            "idempotency_seconds": forms.NumberInput(
                attrs={"class": "form-control", "min": 5, "max": 600}
            ),
            "overtime_hours": forms.NumberInput(
                attrs={"class": "form-control", "min": 1, "max": 720}
            ),
        }

    def clean_low_confidence_threshold(self):
        val = self.cleaned_data.get("low_confidence_threshold")
        if val is None or not (0.1 <= val <= 0.99):
            raise forms.ValidationError("识别低置信阈值必须在 0.10 到 0.99 之间")
        return round(float(val), 2)


class BillingRuleForm(forms.ModelForm):
    class Meta:
        model = BillingRule
        fields = [
            "name",
            "free_minutes",
            "billing_unit_minutes",
            "first_hour_price",
            "subsequent_price",
            "daily_cap",
            "remark",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "free_minutes": forms.NumberInput(
                attrs={"class": "form-control", "min": 0}
            ),
            "billing_unit_minutes": forms.NumberInput(
                attrs={"class": "form-control", "min": 1, "max": 60}
            ),
            "first_hour_price": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.01", "min": "0"}
            ),
            "subsequent_price": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.01", "min": "0"}
            ),
            "daily_cap": forms.NumberInput(
                attrs={"class": "form-control", "step": "0.01", "min": "0"}
            ),
            "remark": forms.TextInput(attrs={"class": "form-control"}),
        }

    def clean_billing_unit_minutes(self):
        val = self.cleaned_data.get("billing_unit_minutes")
        if not val or val <= 0 or val > 60:
            raise forms.ValidationError("计费单位必须在 1 ~ 60 分钟之间")
        return val


class ParkingSpaceForm(forms.ModelForm):
    class Meta:
        model = ParkingSpace
        fields = ["code", "zone", "space_type", "status"]
        widgets = {
            "code": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "如 A-001"}
            ),
            "zone": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "如 A区"}
            ),
            "space_type": forms.Select(attrs={"class": "form-select"}),
            "status": forms.Select(attrs={"class": "form-select"}),
        }
