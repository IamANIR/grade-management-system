from accounts.decorators import role_required
from accounts.views import coming_soon

# Member D replaces these placeholders with the real coordinator pages.


@role_required("COORDINATOR", "ADMIN")
def dashboard(request):
    return coming_soon(request, "Coordinator dashboard", "D")


@role_required("COORDINATOR", "ADMIN")
def offering_detail(request, pk):
    return coming_soon(request, "Module statistics", "D")


@role_required("COORDINATOR", "ADMIN")
def student_progress(request, pk):
    return coming_soon(request, "Student progress", "D")


@role_required("COORDINATOR", "ADMIN")
def export_excel(request, pk):
    return coming_soon(request, "Excel export", "D")
