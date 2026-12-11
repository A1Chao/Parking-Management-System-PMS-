from django.contrib import admin

from .models import (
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

admin.site.register(UserProfile)
admin.site.register(ParkingLot)
admin.site.register(ParkingSpace)
admin.site.register(BillingRule)
admin.site.register(Vehicle)
admin.site.register(MonthlyCard)
admin.site.register(ParkingRecord)
admin.site.register(Anomaly)
admin.site.register(OperationLog)
