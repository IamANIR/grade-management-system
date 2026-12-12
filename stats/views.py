from academics.models import Student, Major
from accounts.models import User
from grades.models import ModuleOffering
from accounts.decorators import role_required
from accounts.views import coming_soon

# Member D replaces these placeholders with the real coordinator pages.
from django.shortcuts import get_object_or_404
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse, request

from openpyxl import Workbook
from openpyxl.styles import Font

from grades.services import module_average, module_result, final_module_grade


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
    offering = get_object_or_404(ModuleOffering, pk=pk)
    if offering.school_class.major.coordinator != request.user and not request.user.is_admin_role():
        raise PermissionDenied

    # Initializing the excel workbook
    wb_students = Workbook()
    ws_students = wb_students.active
    ws_title = f"{offering.module.code} Grades"
    ws_students.title = ws_title

    # Fetching the necessary data
    components = offering.components.order_by("id")  # GradeComponent of the offering we are accessing
    students = offering.school_class.students.select_related("user")

    # Headers
    headers = (["Student number", "Full Name"] +
               [f"{c.name} ({c.weight}%)" for c in components] +
               ["Average", "Result"])
    ws_students.append(headers)
    for cell in ws_students[1]:
        cell.font = Font(bold=True)
    ws_students.freeze_panes = "A2"
    ws_students.column_dimensions["B"].width = 25

    # Adding rows
    for student in students:
        row = [student.student_number, student.full_name]
        for component in components:
            grade_obj = component.grades.filter(student=student).first()
            grade = grade_obj.value if grade_obj else None
            row.append(grade)
        average = final_module_grade(student, offering)
        result = module_result(student, offering)
        row.append(average)
        row.append(result)
        ws_students.append(row)
    # Formatting rows
    for row in ws_students.iter_rows(min_row=2, min_col=3, max_col=ws_students.max_column - 1):
        for cell in row:
            cell.number_format = "0.00"

    # HTTP response
    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f"attachment; filename=\"{ws_title}.xlsx\""
    wb_students.save(response)
    return response