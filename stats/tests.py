# Create your tests here.
from django.test import SimpleTestCase

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from academics.models import Major, SchoolClass, Semester, Professor, Student, Module, ModuleOffering
from grades.models import GradeComponent, Grade
from stats.services import trend, offering_stats, class_semester_trend, student_trends, at_risk_students


class TrendTest(SimpleTestCase):
    def test_clear_increase_is_up(self):
        label, percent = trend(10, 12)
        self.assertEqual(label, "UP")
        self.assertAlmostEqual(percent, 20.0)

    def test_clear_decrease_is_down(self):
        label, percent = trend(12, 10)
        self.assertEqual(label, "DOWN")
        self.assertAlmostEqual(percent, -16.67)

    def test_increase_of_exactly_half_point_is_stable(self):
        label, percent = trend(10, 10.5)
        self.assertEqual(label, "STABLE")
        self.assertAlmostEqual(percent, 5.0)

    def test_increase_under_half_point_is_stable(self):
        label, percent = trend(10, 10.3)
        self.assertEqual(label, "STABLE")
        self.assertAlmostEqual(percent, 3.0)

    def test_old_zero_is_up_with_no_percent(self):
        label, percent = trend(0, 10)
        self.assertEqual(label, "UP")
        self.assertIsNone(percent)

    def test_decrease_of_exactly_half_point_is_stable(self):
        label, percent = trend(10, 9.5)
        self.assertEqual(label, "STABLE")
        self.assertAlmostEqual(percent, -5.0)


class OfferingStatsTests(TestCase):

    def setUp(self):
        """Runs automatically before EVERY test: builds one class with one module offering."""
        major = Major.objects.create(code="IA", name="Artificial Intelligence")
        self.school_class = SchoolClass.objects.create(major=major, year_level=1, academic_year="2025-2026")
        self.semester = Semester.objects.create(number=1, academic_year="2025-2026")
        prof_user = User.objects.create_user(username="prof", password="x", role="PROFESSOR")
        self.professor = Professor.objects.create(user=prof_user, department="CS")
        self.offering, self.exam = self.add_offering("DB", "Databases")

    # ---------- helpers (normal methods, called by the tests) ----------

    def add_offering(self, code, name):
        """Create a module offering with ONE component worth 100%,
        so a student's module grade equals the grade we give them."""
        module = Module.objects.create(code=code, name=name)
        offering = ModuleOffering.objects.create(
            module=module, school_class=self.school_class, semester=self.semester,
            professor=self.professor, submission_deadline=timezone.now() + timedelta(days=7),
        )
        exam = GradeComponent.objects.create(offering=offering, name="Exam", kind="FINAL", weight=100)
        return offering, exam

    def add_student(self, number, grade=None):
        """Create a student in the class; give them a grade on the main exam unless grade is None."""
        user = User.objects.create_user(username=f"s{number}", password="x", role="STUDENT")
        student = Student.objects.create(user=user, school_class=self.school_class, student_number=str(number))
        if grade is not None:
            Grade.objects.create(student=student, component=self.exam, value=Decimal(str(grade)))
        return student

    def bucket(self, name):
        """Return the distribution label, which follows PASS_MARK for the middle buckets."""
        pm = int(settings.PASS_MARK)
        return {"low": "0-5", "below": f"5-{pm}", "above": f"{pm}-15", "high": "15-20"}[name]

    # ---------- tests ----------

    def test_class_with_no_students_returns_empty_stats(self):
        stats = offering_stats(self.offering)
        self.assertIsNone(stats["average"])
        self.assertIsNone(stats["pass_rate"])
        self.assertEqual(sum(stats["distribution"].values()), 0)
        self.assertEqual(stats["pending"], 0)

    def test_students_without_grades_are_all_pending(self):
        self.add_student(1)
        self.add_student(2)
        stats = offering_stats(self.offering)
        self.assertIsNone(stats["average"])
        self.assertEqual(stats["pending"], 2)

    def test_missing_grade_is_skipped_in_average_and_counted_as_pending(self):
        self.add_student(1, 12)
        self.add_student(2, 8)
        self.add_student(3)                       # no grade yet
        stats = offering_stats(self.offering)
        self.assertEqual(stats["average"], Decimal("10.00"))   # (12 + 8) / 2, not / 3
        self.assertEqual(stats["min"], Decimal("8.00"))
        self.assertEqual(stats["max"], Decimal("12.00"))
        self.assertEqual(stats["pending"], 1)

    def test_bucket_edges_10_and_20(self):
        self.add_student(1, 10)
        self.add_student(2, 20)
        dist = offering_stats(self.offering)["distribution"]
        self.assertEqual(dist[self.bucket("above")], 1)   # 10 goes in 10-15, not 5-10
        self.assertEqual(dist[self.bucket("high")], 1)    # 20 goes in 15-20
        self.assertEqual(dist[self.bucket("below")], 0)

    def test_pass_rate_counts_validated_but_not_retake(self):
        self.add_student(1, 12)   # VALIDATED
        self.add_student(2, 8)    # only module this semester -> semester average 8 -> RETAKE
        stats = offering_stats(self.offering)
        self.assertEqual(stats["pass_rate"], 50.0)

    def test_pass_rate_counts_compensated_as_passed(self):
        student = self.add_student(1, 8)                  # 8 in Databases...
        other_offering, other_exam = self.add_offering("ALG", "Algorithms")
        Grade.objects.create(student=student, component=other_exam, value=Decimal("12"))  # ...12 in Algorithms
        # semester average = (8 + 12) / 2 = 10 >= PASS_MARK -> Databases is COMPENSATED
        stats = offering_stats(self.offering)
        self.assertEqual(stats["pass_rate"], 100.0)

class ClassSemesterTrendTest(TestCase):
    def setUp(self):
        major = Major.objects.create(code="IA", name="Artificial Intelligence")
        self.school_class = SchoolClass.objects.create(major=major, year_level=1, academic_year="2025-2026")
        self.semester1 = Semester.objects.create(number=1, academic_year="2025-2026")
        self.semester2 = Semester.objects.create(number=2, academic_year="2025-2026")
        prof_user = User.objects.create_user(username="prof", password="x", role="PROFESSOR")
        self.professor = Professor.objects.create(user=prof_user, department="CS")
        # one module per semester, each with a single 100% exam
        _, self.exam_s1 = self.add_offering("DB", "Databases", self.semester1)
        _, self.exam_s2 = self.add_offering("ALG", "Algorithms", self.semester2)

    def add_student(self, number, s1=None, s2=None):
        """Create a student in the class; give them a grade on the main exam unless grade is None."""
        user = User.objects.create_user(username=f"s{number}", password="x", role="STUDENT")
        student = Student.objects.create(user=user, school_class=self.school_class, student_number=str(number))
        if s1 is not None:
            Grade.objects.create(student=student, component=self.exam_s1, value=Decimal(str(s1)))
        if s2 is not None:
            Grade.objects.create(student=student, component=self.exam_s2, value=Decimal(str(s2)))
        return student

    def add_offering(self, code, name, semester):
        """Create a module offering with ONE component worth 100%,
        so a student's module grade equals the grade we give them."""
        module = Module.objects.create(code=code, name=name)
        offering = ModuleOffering.objects.create(
            module=module, school_class=self.school_class, semester=semester,
            professor=self.professor, submission_deadline=timezone.now() + timedelta(days=7),
        )
        exam = GradeComponent.objects.create(offering=offering, name="Exam", kind="FINAL", weight=100)
        return offering, exam

    def test_class_improving_is_up(self):
        self.add_student(1, s1=10, s2=12)
        result = class_semester_trend(self.school_class)
        self.assertEqual(result["label"], "UP")
        self.assertEqual(result["trend"], 20.0)
    def test_class_semester_average_is_up(self):
        self.add_student(1, s1=10, s2=12)
        self.add_student(2, s1=11, s2=15)
        result = class_semester_trend(self.school_class)
        self.assertEqual(result["trend"], Decimal("28.57"))
    def test_class_semester_without_s2(self):
        self.add_student(1, s1=10, s2=None)
        self.add_student(2, s1=11, s2=None)
        result = class_semester_trend(self.school_class)
        self.assertIsNone(result["after"])
        self.assertEqual(result["label"], "UNKNOWN")
    def test_class_semester_without_s1_and_s2(self):
        self.add_student(1, s1=None, s2=None)
        self.add_student(2, s1=None, s2=None)
        result = class_semester_trend(self.school_class)
        self.assertIsNone(result)

    def test_student_without_s2_grade_is_skipped_from_s2_average(self):
        self.add_student(1, s1=10, s2=12)
        self.add_student(2, s1=10, s2=None)  # not graded in S2 yet
        result = class_semester_trend(self.school_class)
        # S2 average must be 12 (only student 1), not 6 (12 + 0) / 2
        self.assertEqual(result["after"], Decimal("12.00"))

    def test_exams_final_better_than_midterm_is_up(self):
        student = self.add_student(1, s1=12)  # 12 on the S1 FINAL exam
        midterm = GradeComponent.objects.create(
            offering=self.exam_s1.offering, name="Midterm", kind="MIDTERM", weight=0,
        )  # weight 0: keeps the 100% total valid
        Grade.objects.create(student=student, component=midterm, value=Decimal("10"))
        exams = student_trends(student)["exams"]
        self.assertEqual(exams["before"], Decimal("10.00"))
        self.assertEqual(exams["after"], Decimal("12.00"))
        self.assertEqual(exams["label"], "UP")

    def test_exams_final_worse_than_midterm_is_down(self):
        student = self.add_student(1, s1=10)
        midterm = GradeComponent.objects.create(
            offering=self.exam_s1.offering, name="Midterm", kind="MIDTERM", weight=0,
        )  # weight 0: keeps the 100% total valid
        Grade.objects.create(student=student, component=midterm, value=Decimal("15"))
        exams = student_trends(student)["exams"]
        self.assertEqual(exams["before"], Decimal("15.00"))
        self.assertEqual(exams["after"], Decimal("10.00"))
        self.assertEqual(exams["label"], "DOWN")
    def test_exams_final_same_as_midterm_is_stable(self):
        student = self.add_student(1, s1=13)
        midterm = GradeComponent.objects.create(
            offering=self.exam_s1.offering, name="Midterm", kind="MIDTERM", weight=0,
        )  # weight 0: keeps the 100% total valid
        Grade.objects.create(student=student, component=midterm, value=Decimal("13"))
        exams = student_trends(student)["exams"]
        self.assertEqual(exams["before"], Decimal("13.00"))
        self.assertEqual(exams["after"], Decimal("13.00"))
        self.assertEqual(exams["label"], "STABLE")

    def test_semesters_drop_is_down(self):
        student = self.add_student(1, s1=14, s2=11)
        semesters = student_trends(student)["semesters"]
        self.assertEqual(semesters["before"], Decimal("14.00"))
        self.assertEqual(semesters["after"], Decimal("11.00"))
        self.assertEqual(semesters["label"], "DOWN")

    def test_exams_without_midterm_is_unknown(self):
        student = self.add_student(1, s1=12)
        exams = student_trends(student)["exams"]
        self.assertIsNone(exams["before"])
        self.assertEqual(exams["after"], Decimal("12.00"))
        self.assertEqual(exams["label"], "UNKNOWN")
        self.assertIsNone(exams["trend"])

    def test_exams_final_and_midterm_are_none(self):
        student = self.add_student(1, s1=None)
        student_perf = student_trends(student)
        semesters = student_perf["semesters"]
        exams = student_perf["exams"]
        self.assertIsNone(exams["before"])
        self.assertIsNone(semesters["after"])
        self.assertEqual(exams["label"], "UNKNOWN")

    def test_student_below_pass_mark_is_at_risk(self):
        self.add_student(1, s1=9)  # only S1 graded: latest = 9
        result = at_risk_students(self.school_class)
        self.assertEqual(len(result), 1)
        self.assertIn("average below", result[0][1])

    def test_student_doing_fine_is_not_at_risk(self):
        self.add_student(1, s1=12, s2=11)  # drop of 1, average 11
        self.assertEqual(at_risk_students(self.school_class), [])

    def test_both_reasons_are_joined(self):
        self.add_student(1, s1=12, s2=9)  # below 10 AND dropped 3
        reason = at_risk_students(self.school_class)[0][1]
        self.assertIn("average below", reason)
        self.assertIn("dropped 3.00 points", reason)

    def test_biggest_drop_comes_first(self):
        small = self.add_student(1, s1=15, s2=12)  # dropped 3
        big = self.add_student(2, s1=16, s2=11)  # dropped 5
        result = at_risk_students(self.school_class)
        self.assertEqual([student for student, _ in result], [big, small])