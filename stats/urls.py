from django.urls import path

from . import views

app_name = "stats"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("offering/<int:pk>/", views.offering_detail, name="offering_detail"),
    path("student/<int:pk>/", views.student_progress, name="student_progress"),
    path("offering/<int:pk>/export/", views.export_excel, name="export_excel"),
]
