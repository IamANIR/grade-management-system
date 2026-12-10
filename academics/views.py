from django.conf import settings
from django.shortcuts import render

from accounts.decorators import role_required
from grades.models import Grade, RetakeGrade
from grades.services import final_module_grade, module_average, module_result, semester_average

from .models import Student

# Result code -> (label, Bootstrap colour) shown as a badge.
RESULT_BADGES = {
    "VALIDATED": ("Validated", "success"),
    "COMPENSATED": ("Compensated", "info"),
    "RETAKE": ("Retake", "warning"),
    "FAILED": ("Failed", "danger"),
    "PENDING": ("Pending", "secondary"),
}


@role_required("STUDENT")
def student_grades(request):
    """Show the logged-in student's own grades, per semester, module and component.

    Nothing in the URL selects a student: the page always shows the grades of the
    student linked to the logged-in user, so nobody can open another student's grades.
    All calculations come from grades/services.py.
    """
    student = (
        Student.objects.select_related("user", "school_class__major").filter(user=request.user).first()
    )
    if student is None:
        return render(request, "academics/student_grades.html", {"student": None})

    offerings = (
        student.school_class.offerings.select_related("module", "semester", "professor__user")
        .prefetch_related("components")
        .order_by("semester__academic_year", "semester__number", "module__code")
    )
    grade_by_component = {grade.component_id: grade.value for grade in Grade.objects.filter(student=student)}
    retake_by_offering = dict(
        RetakeGrade.objects.filter(student=student).values_list("offering_id", "value")
    )

    semesters = {}
    for offering in offerings:
        block = semesters.setdefault(
            offering.semester_id,
            {"semester": offering.semester, "modules": [], "average": None},
        )
        label, colour = RESULT_BADGES[module_result(student, offering)]
        block["modules"].append(
            {
                "offering": offering,
                "components": [
                    {
                        "name": component.name,
                        "weight": component.weight,
                        "value": grade_by_component.get(component.id),
                    }
                    for component in offering.components.all()
                ],
                "average": module_average(student, offering),
                "retake": retake_by_offering.get(offering.id),
                "final": final_module_grade(student, offering),
                "result_label": label,
                "result_colour": colour,
                "provisional": not offering.is_submitted,
            }
        )
    for block in semesters.values():
        block["average"] = semester_average(student, block["semester"])

    return render(
        request,
        "academics/student_grades.html",
        {"student": student, "semesters": list(semesters.values()), "pass_mark": settings.PASS_MARK},
    )
