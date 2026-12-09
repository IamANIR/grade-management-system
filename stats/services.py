from django.conf import settings
import grades.services as grade_services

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