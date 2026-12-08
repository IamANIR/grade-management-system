from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .models import User

# Home page of each role (URL names from the project brief, section 5.5).
ROLE_HOME = {
    User.Role.ADMIN: "admin:index",
    User.Role.PROFESSOR: "grades:my_modules",
    User.Role.COORDINATOR: "stats:dashboard",
    User.Role.STUDENT: "academics:student_grades",
}


@login_required
def home(request):
    """Send each user to the home page of their role."""
    return redirect(ROLE_HOME.get(request.user.role, "accounts:login"))


def coming_soon(request, page_title, owner, **kwargs):
    """Temporary page shown until the owner of the feature replaces this view."""
    return render(request, "coming_soon.html", {"page_title": page_title, "owner": owner})
