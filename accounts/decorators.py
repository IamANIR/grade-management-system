from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def role_required(*roles):
    """Allow a view only for logged-in users whose role is in ``roles``.

    Anonymous users are sent to the login page; users with another role get a 403 page.

        @role_required("PROFESSOR", "ADMIN")
        def my_view(request): ...
    """

    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapper(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied("Your role does not give access to this page.")
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator
