from django.urls import path
from . import views

urlpatterns = [
    # Giữ nguyên route upload cũ của bạn, ví dụ:
    # path("api/sensors/upload/", views.api_upload_data, name="api_upload_data"),
    path("api/sensors/recent/", views.api_recent_sensors, name="api_recent_sensors"),
    path("api/sensors/export.csv/", views.export_sensors_csv, name="export_sensors_csv"),
]