from accounts.decorators import role_required
from accounts.views import coming_soon

# Member C replaces these placeholders with the real professor pages.


@role_required("PROFESSOR")
def my_modules(request):
    return coming_soon(request, "My modules", "C")


@role_required("PROFESSOR")
def components(request, pk):
    return coming_soon(request, "Evaluation components", "C")


@role_required("PROFESSOR")
def entry(request, pk):
    return coming_soon(request, "Grade entry", "C")


@role_required("PROFESSOR")
def submit(request, pk):
    return coming_soon(request, "Submit grades", "C")


@role_required("PROFESSOR")
def retake(request, pk):
    return coming_soon(request, "Retake grades", "C")
