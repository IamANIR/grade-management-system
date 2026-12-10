"""Shared grade calculations for the Grade Management System."""

from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings

from .models import Grade, RetakeGrade


ZERO = Decimal("0")
HUNDRED = Decimal("100")
TWO_PLACES = Decimal("0.01")


def _round_grade(value):
    """Round a Decimal to two decimal places."""
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def weights_total(offering):
    """Return the sum of the evaluation component weights."""
    weights = offering.components.values_list("weight", flat=True)
    return sum(weights, ZERO)


def module_average(student, offering):
    """Return the weighted average, or None for incomplete evaluation."""
    components = list(offering.components.values_list("pk", "weight"))
    if not components or sum((weight for _, weight in components), ZERO) != HUNDRED:
        return None

    grades = dict(
        Grade.objects.filter(student=student, component__offering=offering)
        .values_list("component_id", "value")
    )
    total = ZERO
    for component_id, weight in components:
        value = grades.get(component_id)
        if value is None:
            return None
        total += value * weight / HUNDRED

    return _round_grade(total)


def final_module_grade(student, offering):
    """Return the higher of the module average and any retake grade."""
    average = module_average(student, offering)
    if average is None:
        return None

    retake = (
        RetakeGrade.objects.filter(student=student, offering=offering)
        .values_list("value", flat=True)
        .first()
    )
    if retake is None:
        return average
    return _round_grade(max(average, retake))


def semester_average(student, semester):
    """Return the mean of the final module grades for the student's class."""
    offerings = student.school_class.offerings.filter(semester=semester)
    final_grades = []
    for offering in offerings:
        grade = final_module_grade(student, offering)
        if grade is None:
            return None
        final_grades.append(grade)

    if not final_grades:
        return None
    return _round_grade(sum(final_grades, ZERO) / Decimal(len(final_grades)))


def module_result(student, offering):
    """Return the result code using the shared school grading rules."""
    grade = final_module_grade(student, offering)
    if grade is None:
        return "PENDING"

    pass_mark = Decimal(str(settings.PASS_MARK))
    retake_min = Decimal(str(settings.RETAKE_MIN))

    if grade >= pass_mark:
        return "VALIDATED"
    if grade < retake_min:
        return "FAILED"

    average = semester_average(student, offering.semester)
    if average is None:
        return "PENDING"
    if average >= pass_mark:
        return "COMPENSATED"
    return "RETAKE"
