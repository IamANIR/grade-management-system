
"""Tests for grade calculations and grade model validation."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from academics.models import (
    Major,
    SchoolClass,
    Semester,
    Professor,
    Student,
    Module,
    ModuleOffering,
)
from .models import GradeComponent, Grade, RetakeGrade
from .services import (
    weights_total,
    module_average,
    final_module_grade,
    semester_average,
    module_result,
)


User = get_user_model()


class GradeServicesTests(TestCase):

    def setUp(self):
        # Create professor
        self.professor_user = User.objects.create_user(
            username="professor",
            password="test12345",
            role="PROFESSOR",
        )
        self.professor = Professor.objects.create(
            user=self.professor_user,
            department="Computer Science",
        )

        # Create student
        self.student_user = User.objects.create_user(
            username="student",
            password="test12345",
            role="STUDENT",
        )

        # Create academic structure
        self.major = Major.objects.create(
            code="CS",
            name="Computer Science",
        )

        self.school_class = SchoolClass.objects.create(
            major=self.major,
            year_level=1,
            academic_year="2026-2027",
        )

        self.semester = Semester.objects.create(
            number=1,
            academic_year="2026-2027",
        )

        self.module = Module.objects.create(
            code="CS101",
            name="Programming",
        )

        self.offering = ModuleOffering.objects.create(
            module=self.module,
            school_class=self.school_class,
            semester=self.semester,
            professor=self.professor,
            submission_deadline=timezone.now() + timedelta(days=2),
        )

        self.student = Student.objects.create(
            user=self.student_user,
            school_class=self.school_class,
            student_number="ST001",
        )

        # Create evaluation components
        self.midterm = GradeComponent.objects.create(
            offering=self.offering,
            name="Midterm",
            kind=GradeComponent.Kind.MIDTERM,
            weight=Decimal("40"),
        )

        self.final = GradeComponent.objects.create(
            offering=self.offering,
            name="Final",
            kind=GradeComponent.Kind.FINAL,
            weight=Decimal("60"),
        )

    def add_grade(self, component, value):
        return Grade.objects.create(
            student=self.student,
            component=component,
            value=Decimal(str(value)),
        )

    def add_second_offering(self, grade=None):
        """Create another module in the same class and semester."""
        module = Module.objects.create(
            code="CS102",
            name="Mathematics",
        )

        offering = ModuleOffering.objects.create(
            module=module,
            school_class=self.school_class,
            semester=self.semester,
            professor=self.professor,
            submission_deadline=timezone.now() + timedelta(days=2),
        )

        component = GradeComponent.objects.create(
            offering=offering,
            name="Final exam",
            kind=GradeComponent.Kind.FINAL,
            weight=Decimal("100"),
        )

        if grade is not None:
            Grade.objects.create(
                student=self.student,
                component=component,
                value=Decimal(str(grade)),
            )

        return offering

    def complete_first_module(self, value):
        self.add_grade(self.midterm, value)
        self.add_grade(self.final, value)

    # 1. Weight calculation

    def test_weights_total_is_100(self):
        self.assertEqual(
            weights_total(self.offering),
            Decimal("100"),
        )

    def test_weights_total_detects_incomplete_weights(self):
        self.final.weight = Decimal("50")
        self.final.save()

        self.assertEqual(
            weights_total(self.offering),
            Decimal("90"),
        )

    # 2. Module average

    def test_module_average_calculates_weighted_average(self):
        self.add_grade(self.midterm, "15")
        self.add_grade(self.final, "10")

        self.assertEqual(
            module_average(self.student, self.offering),
            Decimal("12.00"),
        )

    def test_module_average_returns_none_if_grade_is_missing(self):
        self.add_grade(self.midterm, "15")

        self.assertIsNone(
            module_average(self.student, self.offering)
        )

    def test_module_average_returns_none_if_weights_are_not_100(self):
        self.final.weight = Decimal("50")
        self.final.save()

        self.complete_first_module("12")

        self.assertIsNone(
            module_average(self.student, self.offering)
        )

    # 3. Final module grade and retake

    def test_final_module_grade_without_retake(self):
        self.complete_first_module("12")

        self.assertEqual(
            final_module_grade(self.student, self.offering),
            Decimal("12.00"),
        )

    def test_higher_retake_grade_is_used(self):
        self.complete_first_module("8")

        RetakeGrade.objects.create(
            student=self.student,
            offering=self.offering,
            value=Decimal("13"),
        )

        self.assertEqual(
            final_module_grade(self.student, self.offering),
            Decimal("13.00"),
        )

    def test_lower_retake_grade_does_not_reduce_average(self):
        self.complete_first_module("12")

        RetakeGrade.objects.create(
            student=self.student,
            offering=self.offering,
            value=Decimal("8"),
        )

        self.assertEqual(
            final_module_grade(self.student, self.offering),
            Decimal("12.00"),
        )

    # 4. Semester average

    def test_semester_average_calculates_mean(self):
        self.complete_first_module("12")
        self.add_second_offering("16")

        self.assertEqual(
            semester_average(self.student, self.semester),
            Decimal("14.00"),
        )

    def test_semester_average_returns_none_if_a_module_is_incomplete(self):
        self.complete_first_module("12")
        self.add_second_offering()

        self.assertIsNone(
            semester_average(self.student, self.semester)
        )

    # 5. Module results

    def test_result_validated(self):
        self.complete_first_module("12")

        self.assertEqual(
            module_result(self.student, self.offering),
            "VALIDATED",
        )

    def test_result_failed(self):
        self.complete_first_module("4")

        self.assertEqual(
            module_result(self.student, self.offering),
            "FAILED",
        )

    def test_result_retake(self):
        self.complete_first_module("8")

        self.assertEqual(
            module_result(self.student, self.offering),
            "RETAKE",
        )

    def test_result_compensated(self):
        self.complete_first_module("8")
        self.add_second_offering("12")

        self.assertEqual(
            module_result(self.student, self.offering),
            "COMPENSATED",
        )

    def test_result_pending_when_grade_is_missing(self):
        self.add_grade(self.midterm, "12")

        self.assertEqual(
            module_result(self.student, self.offering),
            "PENDING",
        )

    # 6. Grade validation

    def test_grade_above_20_is_rejected(self):
        grade = Grade(
            student=self.student,
            component=self.midterm,
            value=Decimal("20.01"),
        )

        with self.assertRaises(ValidationError):
            grade.full_clean()

    def test_negative_grade_is_rejected(self):
        grade = Grade(
            student=self.student,
            component=self.midterm,
            value=Decimal("-1"),
        )

        with self.assertRaises(ValidationError):
            grade.full_clean()

    def test_component_weight_above_100_is_rejected(self):
        component = GradeComponent(
            offering=self.offering,
            name="Invalid component",
            kind=GradeComponent.Kind.OTHER,
            weight=Decimal("101"),
        )

        with self.assertRaises(ValidationError):
            component.full_clean()

    # 7. Deadline and submission lock

    def test_offering_is_locked_after_deadline(self):
        self.offering.submission_deadline = (
            timezone.now() - timedelta(days=1)
        )
        self.offering.save()

        self.assertTrue(self.offering.is_locked)

    def test_offering_is_locked_after_submission(self):
        self.offering.is_submitted = True
        self.offering.save()

        self.assertTrue(self.offering.is_locked)
