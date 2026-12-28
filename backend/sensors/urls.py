from django.urls import path
from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("api/sensors/upload/", views.api_upload_data, name="api_upload_data"),
    path("api/sensors/data/", views.get_sensor_data_api, name="get_sensor_data_api"),
    path("api/sensors/recent/", views.api_recent_sensors, name="api_recent_sensors"),
    path("api/sensors/export.csv/", views.export_sensors_csv, name="export_sensors_csv"),
]