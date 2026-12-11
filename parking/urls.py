from django.urls import path

from .views import (
    anomalies,
    auth as auth_views,
    dashboard,
    gate,
    monthly_card,
    records,
    spaces,
    system,
    vehicle,
)

app_name = "parking"

urlpatterns = [
    # 认证与验证码
    path("login/", auth_views.login_view, name="login"),
    path("logout/", auth_views.logout_view, name="logout"),
    path("captcha/", auth_views.captcha_view, name="captcha"),

    # 数据看板与统计 API（含图表联动）
    path("", dashboard.dashboard_view, name="dashboard"),
    path("dashboard/", dashboard.dashboard_view, name="dashboard_alt"),
    path("api/dashboard/stats/", dashboard.dashboard_stats_api, name="dashboard_stats_api"),
    path("api/dashboard/day-detail/", dashboard.dashboard_day_detail_api, name="dashboard_day_detail_api"),

    # 车辆入场 / 出场抓拍识别与计费
    path("gate/entry/", gate.entry_page_view, name="gate_entry"),
    path("api/gate/entry/recognize/", gate.entry_recognize_api, name="gate_entry_recognize"),
    path("api/gate/entry/confirm/", gate.entry_confirm_api, name="gate_entry_confirm"),
    path("gate/exit/", gate.exit_page_view, name="gate_exit"),
    path("api/gate/exit/recognize/", gate.exit_recognize_api, name="gate_exit_recognize"),
    path("api/gate/exit/preview/", gate.exit_preview_api, name="gate_exit_preview"),
    path("api/gate/exit/settle/", gate.exit_settle_api, name="gate_exit_settle"),

    # 车辆档案管理
    path("vehicles/", vehicle.vehicle_list_view, name="vehicle_list"),
    path("api/vehicles/save/", vehicle.vehicle_save_api, name="vehicle_save"),
    path("api/vehicles/<int:pk>/", vehicle.vehicle_detail_api, name="vehicle_detail"),
    path("api/vehicles/<int:pk>/delete/", vehicle.vehicle_delete_api, name="vehicle_delete"),

    # 月卡管理（含续费、批量延期、Excel导入与模板下载）
    path("monthly-cards/", monthly_card.monthly_card_list_view, name="monthly_card_list"),
    path("api/monthly-cards/save/", monthly_card.monthly_card_save_api, name="monthly_card_save"),
    path("api/monthly-cards/<int:pk>/", monthly_card.monthly_card_detail_api, name="monthly_card_detail"),
    path("api/monthly-cards/<int:pk>/delete/", monthly_card.monthly_card_delete_api, name="monthly_card_delete"),
    path("api/monthly-cards/<int:pk>/renew/", monthly_card.monthly_card_renew_api, name="monthly_card_renew"),
    path("api/monthly-cards/batch-extend/", monthly_card.monthly_card_batch_extend_api, name="monthly_card_batch_extend"),
    path("api/monthly-cards/import/", monthly_card.monthly_card_import_api, name="monthly_card_import"),
    path("monthly-cards/template/", monthly_card.monthly_card_template_download, name="monthly_card_template"),

    # 停车记录与台账（含筛选、导出、补录、改价、批量作废）
    path("records/", records.record_list_view, name="record_list"),
    path("records/export/", records.record_export_view, name="record_export"),
    path("api/records/<int:pk>/", records.record_detail_api, name="record_detail"),
    path("api/records/<int:pk>/backfill/", records.record_backfill_api, name="record_backfill"),
    path("api/records/<int:pk>/adjust-price/", records.record_price_adjust_api, name="record_adjust_price"),
    path("api/records/batch-void/", records.record_batch_void_api, name="record_batch_void"),

    # 异常台账
    path("anomalies/", anomalies.anomaly_list_view, name="anomaly_list"),
    path("api/anomalies/<int:pk>/handle/", anomalies.anomaly_handle_api, name="anomaly_handle"),
    path("api/anomalies/scan-overtime/", anomalies.anomaly_scan_overtime_api, name="anomaly_scan_overtime"),

    # 车位级管理与可视化车位图（扩展1）
    path("spaces/", spaces.space_map_view, name="space_map"),
    path("api/spaces/save/", spaces.space_save_api, name="space_save"),
    path("api/spaces/batch-create/", spaces.space_batch_create_api, name="space_batch_create"),
    path("api/spaces/<int:pk>/status/", spaces.space_status_api, name="space_status"),
    path("api/spaces/<int:pk>/delete/", spaces.space_delete_api, name="space_delete"),

    # 系统配置与操作日志（扩展6）
    path("settings/", system.settings_view, name="settings"),
    path("api/settings/lot/", system.lot_save_api, name="lot_save"),
    path("api/settings/billing/", system.billing_rule_save_api, name="billing_rule_save"),
    path("logs/", system.operation_log_list_view, name="operation_log_list"),
]
