from decimal import Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from academics.models import SchoolClass, Student
from accounts.decorators import role_required
from grades.models import ModuleOffering
from grades.services import module_result, final_module_grade
from stats.services import trend, offering_stats, class_semester_trend, student_trends, at_risk_students


def _check_same_major(user, school_class):
    """Same-major rule (brief): a coordinator only sees the class of a major they coordinate.

    Administrators see every class. Anyone else gets the 403 page.
    """
    if user.is_admin_role:
        return
    if school_class.major.coordinator_id != user.pk:
        raise PermissionDenied("You do not coordinate this major.")


def _visible_classes(user):
    """The classes this user may open on the dashboard."""
    classes = SchoolClass.objects.select_related("major")
    if user.is_admin_role:
        return classes
    return classes.filter(major__coordinator=user)


RESULT_CODES = ("VALIDATED", "COMPENSATED", "RETAKE", "FAILED", "PENDING")


def _count_results(students, offerings):
    """How many module results of each kind (module_result) these students have in these offerings.

    Returns {"counts": {code: n}, "passed": n, "graded": n, "rate": % or None}, where
      passed = VALIDATED + COMPENSATED  (same rule as offering_stats' pass_rate)
      graded = every result that is not PENDING.
    """
    counts = dict.fromkeys(RESULT_CODES, 0)
    for offering in offerings:
        for student in students:
            counts[module_result(student, offering)] += 1
    passed = counts["VALIDATED"] + counts["COMPENSATED"]
    graded = sum(counts.values()) - counts["PENDING"]
    rate = round(passed / graded * 100, 2) if graded else None
    return {"counts": counts, "passed": passed, "graded": graded, "rate": rate}


def _mean(values):
    """Mean of the values that exist, rounded like the services do; None if there is none."""
    values = [value for value in values if value is not None]
    return round(sum(values) / len(values), 2) if values else None


def _class_exam_trend(students):
    """Class Midterm -> Final: the mean of every student's midterm and final averages
    (from student_trends), compared with the shared trend() rule."""
    exams = [student_trends(student)["exams"] for student in students]
    midterm = _mean(e["before"] for e in exams)
    final = _mean(e["after"] for e in exams)
    if midterm is None or final is None:
        label, percent = "UNKNOWN", None
    else:
        label, percent = trend(midterm, final)
    return {"before": midterm, "after": final, "label": label, "trend": percent}


def _as_float(value):
    """Chart.js needs plain numbers: turn a Decimal into a float, keep None (a gap in the chart)."""
    return None if value is None else float(value)


@role_required("COORDINATOR", "ADMIN")
def dashboard(request):
    classes = _visible_classes(request.user)

    # The class comes from ?class=<pk>; by default the first class the user may see.
    class_pk = request.GET.get("class")
    if class_pk:
        if not class_pk.isdigit():
            raise Http404("Unknown class.")
        school_class = get_object_or_404(SchoolClass.objects.select_related("major"), pk=class_pk)
        _check_same_major(request.user, school_class)
    else:
        school_class = classes.first()

    # Semester filter (?semester=1 or 2) for the Modules section only; anything else = both semesters.
    semester = request.GET.get("semester")
    semester = int(semester) if semester in ("1", "2") else None

    context = {"classes": classes, "school_class": school_class, "semester": semester}
    if school_class is None:  # a coordinator with no major yet: the template shows a message
        return render(request, "stats/dashboard.html", context)

    all_offerings = list(school_class.offerings.select_related("module", "semester", "professor__user"))
    offerings = [o for o in all_offerings if not semester or o.semester.number == semester]
    students = list(school_class.students.select_related("user"))

    class_trend = class_semester_trend(school_class)  # None when no semester has averages yet
    exam_trend = _class_exam_trend(students)
    chart = {
        "labels": [["Semester 1", "Midterm"], ["Semester 2", "Final"]],  # two-line x-axis labels
        "semesters": [_as_float(class_trend["before"]) if class_trend else None,
                      _as_float(class_trend["after"]) if class_trend else None],
        "exams": [_as_float(exam_trend["before"]), _as_float(exam_trend["after"])],
    }

    context.update({
        "class_trend": class_trend,
        "exam_trend": exam_trend,
        "chart": chart,
        "modules": [{"offering": o, "stats": offering_stats(o)} for o in offerings],
        "class_results": _count_results(students, all_offerings),   # KPI card: always every module
        "module_results": _count_results(students, offerings),       # Modules section: follows the filter
        "at_risk": at_risk_students(school_class),
        "students": students,
    })
    return render(request, "stats/dashboard.html", context)


@role_required("COORDINATOR", "ADMIN")
def offering_detail(request, pk):
    offering = get_object_or_404(
        ModuleOffering.objects.select_related("module", "semester", "professor__user",
                                              "school_class__major"),
        pk=pk,
    )
    _check_same_major(request.user, offering.school_class)

    stats = offering_stats(offering)
    # Result breakdown, so the page shows WHY the pass rate is what it is (compensation counts as passed).
    results = _count_results(offering.school_class.students.all(), [offering])
    chart = {
        "labels": list(stats["distribution"].keys()),
        "counts": list(stats["distribution"].values()),
    }
    return render(request, "stats/offering_detail.html",
                  {"offering": offering, "stats": stats, "results": results, "chart": chart})


@role_required("COORDINATOR", "ADMIN")
def student_progress(request, pk):
    student = get_object_or_404(
        Student.objects.select_related("user", "school_class__major"), pk=pk,
    )
    _check_same_major(request.user, student.school_class)

    trends = student_trends(student)
    semesters = trends["semesters"]
    chart = {
        "labels": ["Semester 1", "Semester 2"],
        "averages": [_as_float(semesters["before"]), _as_float(semesters["after"])],
    }
    # Reuse the dashboard's at-risk rule so both pages always agree.
    risk_reason = next((reason for s, reason in at_risk_students(student.school_class)
                        if s.pk == student.pk), None)

    return render(request, "stats/student_progress.html", {
        "student": student,
        "comparisons": [
            ("Semester 1 → Semester 2", semesters),
            ("Midterm → Final", trends["exams"]),
        ],
        "chart": chart,
        "risk_reason": risk_reason,
    })


# ---------- Excel export styling (same colours as static/css/style.css) ----------
HEADER_FILL = PatternFill("solid", fgColor="1E3A8A")          # --app-primary-dark
HEADER_FONT = Font(bold=True, color="FFFFFF")
STRIPE_FILL = PatternFill("solid", fgColor="F5F7FB")          # --app-bg, every other row
RESULT_FILLS = {                                              # the .result-* badge colours
    "VALIDATED": "16A34A", "COMPENSATED": "0891B2", "RETAKE": "D97706",
    "FAILED": "DC2626", "PENDING": "6B7280",
}
LOW_GRADE_FONT = Font(color="DC2626")                         # grade under the pass mark
THIN = Side(style="thin", color="D1D5DB")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
CENTER = Alignment(horizontal="center", vertical="center")


def _weight_label(weight):
    """40.00 -> "40", 12.50 -> "12.5" (no useless decimals in the header)."""
    text = f"{weight:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _style_sheet(ws):
    """Colours, borders, alignment and column widths of the export sheet."""
    pass_mark = Decimal(str(settings.PASS_MARK))
    last_col = ws.max_column                                  # the Result column
    for cell in ws[1]:                                        # header row
        cell.fill, cell.font, cell.border = HEADER_FILL, HEADER_FONT, BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 22

    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.border = BORDER
            if cell.row % 2 == 1:
                cell.fill = STRIPE_FILL
            if 3 <= cell.column < last_col:                   # grades and average
                cell.number_format = "0.00"
                cell.alignment = CENTER
                if cell.value is not None and cell.value < pass_mark:
                    cell.font = LOW_GRADE_FONT
            if cell.column == last_col - 1:                   # Average: bold, keeps the red if low
                cell.font = Font(bold=True, color=cell.font.color)
        result = row[-1]
        result.fill = PatternFill("solid", fgColor=RESULT_FILLS.get(result.value, "6B7280"))
        result.font = Font(bold=True, color="FFFFFF")
        result.alignment = CENTER

    # Column width = longest text in the column + a margin (Excel has no auto-fit in the file format).
    for col in ws.iter_cols():
        longest = max(len(f"{c.value:.2f}" if isinstance(c.value, Decimal) else str(c.value or ""))
                      for c in col)
        ws.column_dimensions[get_column_letter(col[0].column)].width = max(longest + 3, 10)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions                        # filter buttons on the header


@role_required("COORDINATOR", "ADMIN")
def export_excel(request, pk):
    offering = get_object_or_404(ModuleOffering, pk=pk)
    _check_same_major(request.user, offering.school_class)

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
               [f"{c.name} ({_weight_label(c.weight)}%)" for c in components] +
               ["Average", "Result"])
    ws_students.append(headers)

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
    # Formatting: colours, borders, number format and column widths
    _style_sheet(ws_students)

    # HTTP response
    response = HttpResponse(content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = f"attachment; filename=\"{ws_title}.xlsx\""
    wb_students.save(response)
    return response