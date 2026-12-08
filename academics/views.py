from accounts.decorators import role_required
from accounts.views import coming_soon


# Member B replaces this placeholder with the real student portal.
@role_required("STUDENT")
def student_grades(request):
    return coming_soon(request, "My grades", "B")
