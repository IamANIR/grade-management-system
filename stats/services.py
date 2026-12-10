from decimal import Decimal

from django.conf import settings
import grades.services as grade_services
from academics.models import Semester
from grades.models import Grade

def trend(past_grade, current_grade):
    diff = current_grade - past_grade
    if past_grade == 0:
        percent = None
    else:
        percent = round((current_grade / past_grade - 1) * 100, 2)

    if diff > settings.TREND_STABLE_MARGIN:
        return "UP", percent
    elif diff < -settings.TREND_STABLE_MARGIN:
        return "DOWN", percent
    else:
        return "STABLE", percent

def offering_stats(offering):
    student_class = offering.school_class.students.all()
    grades = [grade_services.final_module_grade(student, offering) for student in student_class]
    states = [grade_services.module_result(student, offering) for student in student_class]
    pending_cnt = sum(1 for grade in grades if grade is None)

    grades = [grade for grade in grades if grade is not None]

    pass_mark = settings.PASS_MARK

    result_placeholder = {
        "average": None, "min": None,
        "max": None, "pass_rate": None,
        "distribution": {"0-5": 0, f"5-{int(pass_mark)}": 0, f"{int(pass_mark)}-15": 0, "15-20": 0},
        "pending": pending_cnt
    }

    if not grades:
        return result_placeholder

    average = round(sum(grades) / len(grades), 2)
    min_grade, max_grade = min(grades), max(grades)

    # Buckets
    first = sum(1 for grade in grades if grade < 5)
    second = sum(1 for grade in grades if 5 <= grade < pass_mark)
    third = sum(1 for grade in grades if pass_mark <= grade < 15)
    fourth = sum(1 for grade in grades if 15 <= grade <= 20)

    not_pending = sum(1 for state in states if state != "PENDING")

    # pass_rate = % of non-pending students whose result is VALIDATED or COMPENSATED.
    passed = sum(1 for state in states if state == "VALIDATED" or state == "COMPENSATED")
    pass_rate = None if not_pending == 0 else round(passed / not_pending * 100, 2)

    result  = {
        "average": average, "min": min_grade,
        "max": max_grade, "pass_rate": pass_rate,
        "distribution": {"0-5": first, f"5-{int(pass_mark)}": second, f"{int(pass_mark)}-15": third, "15-20": fourth},
        "pending": pending_cnt
        }
    return result

def _class_average(school_class, semester):
    students = school_class.students.all()
    students_avg = []
    for student in students:
        students_avg.append(grade_services.semester_average(student, semester))
    students_avg = [student for student in students_avg if student is not None]

    if not students_avg:
        return None

    semester_mean = round(sum(students_avg) / len(students_avg), 2)
    return semester_mean

def class_semester_trend(school_class):
    semester_1, semester_2 = _semester_of(school_class)

    s1_avg = _class_average(school_class, semester_1) if semester_1 is not None else None
    s2_avg = _class_average(school_class, semester_2) if semester_2 is not None else None

    if s1_avg is None and s2_avg is None:
        return None

    return _compare(s1_avg, s2_avg)

def _semester_of(school_class):
    semester_1 = Semester.objects.filter(academic_year=school_class.academic_year, number=1).first()
    semester_2 = Semester.objects.filter(academic_year=school_class.academic_year, number=2).first()

    return semester_1, semester_2

def _compare(before, after):
    if before is not None and after is not None:
        label, percent = trend(before, after)
        return {"before": before, "after": after, "label": label, "trend": percent}
    else:
        label, percent = "UNKNOWN", None
        return {"before": before, "after": after, "label": label, "trend": percent}


def student_trends(student):
    semester_1, semester_2 = _semester_of(student.school_class)

    student_s1_avg = grade_services.semester_average(student, semester_1) if semester_1 is not None else None
    student_s2_avg = grade_services.semester_average(student, semester_2) if semester_2 is not None else None

    midterm_values = list(
        Grade.objects.filter(student=student, component__kind="MIDTERM")
        .values_list("value", flat=True)
    )

    midterm_avg = round(sum(midterm_values) / len(midterm_values), 2) if midterm_values else None

    finals_values = list(
        Grade.objects.filter(student=student, component__kind="FINAL")
        .values_list("value", flat=True)
    )

    finals_avg = round(sum(finals_values) / len(finals_values), 2) if finals_values else None

    return {"semesters": _compare(student_s1_avg, student_s2_avg), "exams": _compare(midterm_avg, finals_avg)}

def at_risk_students(school_class):
    """Return [(student, reason), ...] for the students at risk in a class, biggest drop first.

    At risk (brief, section 2):
      - the latest available semester average (S2, else S1) is below PASS_MARK, or
      - the average dropped by more than AT_RISK_DROP points from S1 to S2.
    A student matching both rules gets one entry with both reasons joined.
    """
    semester_1, semester_2 = _semester_of(school_class)
    pass_mark = Decimal(str(settings.PASS_MARK))
    max_drop = Decimal(str(settings.AT_RISK_DROP))

    flagged = []
    for student in school_class.students.all():
        s1 = grade_services.semester_average(student, semester_1) if semester_1 else None
        s2 = grade_services.semester_average(student, semester_2) if semester_2 else None

        latest = s2 if s2 is not None else s1
        drop = s1 - s2 if s1 is not None and s2 is not None else None

        reasons = []
        if latest is not None and latest < pass_mark:
            reasons.append(f"average below {settings.PASS_MARK}")
        if drop is not None and drop > max_drop:
            reasons.append(f"dropped {drop} points (S1 → S2)")

        if reasons:
            flagged.append((student, "; ".join(reasons), drop))

    # biggest drop first; students with only one graded semester (no drop) come after
    flagged.sort(key=lambda item: item[2] if item[2] is not None else Decimal("-Infinity"), reverse=True)
    return [(student, reason) for student, reason, _ in flagged]