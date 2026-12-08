"""Root URL configuration of the Grade Management System."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("accounts.urls")),
    path("student/", include("academics.urls")),
    path("professor/", include("grades.urls")),
    path("coordinator/", include("stats.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

admin.site.site_header = "Grade Management System - Administration"
admin.site.site_title = "Grade Management System"
