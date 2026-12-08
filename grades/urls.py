from django.urls import path

from . import views

app_name = "grades"

urlpatterns = [
    path("", views.my_modules, name="my_modules"),
    path("offering/<int:pk>/components/", views.components, name="components"),
    path("offering/<int:pk>/grades/", views.entry, name="entry"),
    path("offering/<int:pk>/submit/", views.submit, name="submit"),
    path("offering/<int:pk>/retake/", views.retake, name="retake"),
]
