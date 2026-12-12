from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from accounts.models import User
from academics.models import Major, SchoolClass, Semester, Professor, Student, Module, ModuleOffering
from grades.models import GradeComponent, Grade
from grades.services import module_result
from stats.services import trend, offering_stats, class_semester_trend, student_trends, at_risk_students


class ServicesTest(TestCase):
    """Unit tests of every function in stats/services.py.

    Shared data, rebuilt before each test:
      class IA Y1 2025-2026
      S1: DB  (Databases)  with one FINAL exam worth 100 %
      S2: ALG (Algorithms) with one FINAL exam worth 100 %
    With a single 100 % component, a student's module grade equals the grade we give them.
    """

    def setUp(self):
        major = Major.objects.create(code="IA", name="Artificial Intelligence")
        self.school_class = SchoolClass.objects.create(major=major, year_level=1, academic_year="2025-2026")
        self.semester1 = Semester.objects.create(number=1, academic_year="2025-2026")
        self.semester2 = Semester.objects.create(number=2, academic_year="2025-2026")
        prof_user = User.objects.create_user(username="prof", password="x", role="PROFESSOR")
        self.professor = Professor.objects.create(user=prof_user, department="CS")
        self.offering_s1, self.exam_s1 = self.add_offering("DB", "Databases", self.semester1)
        self.offering_s2, self.exam_s2 = self.add_offering("ALG", "Algorithms", self.semester2)

    # ---------- helpers ----------

    def add_offering(self, code, name, semester):
        """Create a module offering with ONE component worth 100%."""
        module = Module.objects.create(code=code, name=name)
        offering = ModuleOffering.objects.create(
            module=module, school_class=self.school_class, semester=semester,
            professor=self.professor, submission_deadline=timezone.now() + timedelta(days=7),
        )
        exam = GradeComponent.objects.create(offering=offering, name="Exam", kind="FINAL", weight=100)
        return offering, exam

    def add_student(self, number, s1=None, s2=None):
        """Create a student in the class; s1 / s2 are their grades on the S1 and S2 exams (None = no grade)."""
        user = User.objects.create_user(username=f"s{number}", password="x", role="STUDENT")
        student = Student.objects.create(user=user, school_class=self.school_class, student_number=str(number))
        if s1 is not None:
            Grade.objects.create(student=student, component=self.exam_s1, value=Decimal(str(s1)))
        if s2 is not None:
            Grade.objects.create(student=student, component=self.exam_s2, value=Decimal(str(s2)))
        return student

    def add_midterm(self, student, value):
        """Give the student a midterm grade in DB (weight 0: keeps the 100% total valid)."""
        midterm = GradeComponent.objects.create(
            offering=self.offering_s1, name="Midterm", kind="MIDTERM", weight=0,
        )
        Grade.objects.create(student=student, component=midterm, value=Decimal(str(value)))

    def bucket(self, name):
        """Return the distribution label, which follows PASS_MARK for the middle buckets."""
        pm = int(settings.PASS_MARK)
        return {"low": "0-5", "below": f"5-{pm}", "above": f"{pm}-15", "high": "15-20"}[name]

    # ---------- trend ----------

    def test_trend_clear_increase_is_up(self):
        label, percent = trend(10, 12)
        self.assertEqual(label, "UP")
        self.assertAlmostEqual(percent, 20.0)

    def test_trend_clear_decrease_is_down(self):
        label, percent = trend(12, 10)
        self.assertEqual(label, "DOWN")
        self.assertAlmostEqual(percent, -16.67)

    def test_trend_increase_of_exactly_half_point_is_stable(self):
        label, percent = trend(10, 10.5)
        self.assertEqual(label, "STABLE")
        self.assertAlmostEqual(percent, 5.0)

    def test_trend_increase_under_half_point_is_stable(self):
        label, percent = trend(10, 10.3)
        self.assertEqual(label, "STABLE")
        self.assertAlmostEqual(percent, 3.0)

    def test_trend_old_zero_is_up_with_no_percent(self):
        label, percent = trend(0, 10)
        self.assertEqual(label, "UP")
        self.assertIsNone(percent)

    def test_trend_decrease_of_exactly_half_point_is_stable(self):
        label, percent = trend(10, 9.5)
        self.assertEqual(label, "STABLE")
        self.assertAlmostEqual(percent, -5.0)

    # ---------- offering_stats ----------

    def test_class_with_no_students_returns_empty_stats(self):
        stats = offering_stats(self.offering_s1)
        self.assertIsNone(stats["average"])
        self.assertIsNone(stats["pass_rate"])
        self.assertEqual(sum(stats["distribution"].values()), 0)
        self.assertEqual(stats["pending"], 0)

    def test_students_without_grades_are_all_pending(self):
        self.add_student(1)
        self.add_student(2)
        stats = offering_stats(self.offering_s1)
        self.assertIsNone(stats["average"])
        self.assertEqual(stats["pending"], 2)

    def test_missing_grade_is_skipped_in_average_and_counted_as_pending(self):
        self.add_student(1, s1=12)
        self.add_student(2, s1=8)
        self.add_student(3)                       # no grade yet
        stats = offering_stats(self.offering_s1)
        self.assertEqual(stats["average"], Decimal("10.00"))   # (12 + 8) / 2, not / 3
        self.assertEqual(stats["min"], Decimal("8.00"))
        self.assertEqual(stats["max"], Decimal("12.00"))
        self.assertEqual(stats["pending"], 1)

    def test_bucket_edges_10_and_20(self):
        self.add_student(1, s1=10)
        self.add_student(2, s1=20)
        dist = offering_stats(self.offering_s1)["distribution"]
        self.assertEqual(dist[self.bucket("above")], 1)   # 10 goes in 10-15, not 5-10
        self.assertEqual(dist[self.bucket("high")], 1)    # 20 goes in 15-20
        self.assertEqual(dist[self.bucket("below")], 0)

    def test_pass_rate_counts_validated_but_not_retake(self):
        self.add_student(1, s1=12)   # VALIDATED
        self.add_student(2, s1=8)    # only module this semester -> semester average 8 -> RETAKE
        stats = offering_stats(self.offering_s1)
        self.assertEqual(stats["pass_rate"], 50.0)

    def test_pass_rate_counts_compensated_as_passed(self):
        student = self.add_student(1, s1=8)                              # 8 in Databases...
        _, python_exam = self.add_offering("PY", "Python", self.semester1)
        Grade.objects.create(student=student, component=python_exam, value=Decimal("12"))  # ...12 in Python
        # semester average = (8 + 12) / 2 = 10 >= PASS_MARK -> Databases is COMPENSATED
        stats = offering_stats(self.offering_s1)
        self.assertEqual(stats["pass_rate"], 100.0)

    # ---------- class_semester_trend ----------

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

    # ---------- student_trends ----------

    def test_exams_final_better_than_midterm_is_up(self):
        student = self.add_student(1, s1=12)  # 12 on the S1 FINAL exam
        self.add_midterm(student, 10)
        exams = student_trends(student)["exams"]
        self.assertEqual(exams["before"], Decimal("10.00"))
        self.assertEqual(exams["after"], Decimal("12.00"))
        self.assertEqual(exams["label"], "UP")

    def test_exams_final_worse_than_midterm_is_down(self):
        student = self.add_student(1, s1=10)
        self.add_midterm(student, 15)
        exams = student_trends(student)["exams"]
        self.assertEqual(exams["before"], Decimal("15.00"))
        self.assertEqual(exams["after"], Decimal("10.00"))
        self.assertEqual(exams["label"], "DOWN")

    def test_exams_final_same_as_midterm_is_stable(self):
        student = self.add_student(1, s1=13)
        self.add_midterm(student, 13)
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

    # ---------- at_risk_students ----------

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


class ViewTest(TestCase):
    """Tests of the coordinator pages in stats/views.py (views + templates): TC-D28, TC-D29, TC-D30.

    Data: class IA Y1 2025-2026, coordinated by "coord".
      S1: DB  (Midterm 40 % + Final 60 %), PY (Exam 100 %)
      S2: ALG (Exam 100 %)
    "other" coordinates another major (GL) and must never see IA.
    """

    def setUp(self):
        self.coordinator = User.objects.create_user(username="coord", password="x", role="COORDINATOR")
        self.other_coordinator = User.objects.create_user(username="other", password="x", role="COORDINATOR")
        self.admin = User.objects.create_user(username="admin", password="x", role="ADMIN")

        major = Major.objects.create(code="IA", name="Artificial Intelligence", coordinator=self.coordinator)
        Major.objects.create(code="GL", name="Software Engineering", coordinator=self.other_coordinator)
        self.school_class = SchoolClass.objects.create(major=major, year_level=1, academic_year="2025-2026")
        self.semester1 = Semester.objects.create(number=1, academic_year="2025-2026")
        self.semester2 = Semester.objects.create(number=2, academic_year="2025-2026")
        prof_user = User.objects.create_user(username="prof", password="x", role="PROFESSOR")
        self.professor = Professor.objects.create(user=prof_user, department="CS")

        self.db = self.add_offering("DB", "Databases", self.semester1)
        self.db_mid = GradeComponent.objects.create(offering=self.db, name="Midterm", kind="MIDTERM", weight=40)
        self.db_final = GradeComponent.objects.create(offering=self.db, name="Final", kind="FINAL", weight=60)
        self.py = self.add_offering("PY", "Python", self.semester1)
        self.py_exam = GradeComponent.objects.create(offering=self.py, name="Exam", kind="FINAL", weight=100)
        self.alg = self.add_offering("ALG", "Algorithms", self.semester2)
        self.alg_exam = GradeComponent.objects.create(offering=self.alg, name="Exam", kind="FINAL", weight=100)

        self.alice = self.add_student("2025-001", "Alice", "Amrani")
        self.bob = self.add_student("2025-002", "Bob", "Bennani")
        self.carl = self.add_student("2025-003", "Carl", "Chraibi")

    # ---------- helpers ----------

    def add_offering(self, code, name, semester):
        module = Module.objects.create(code=code, name=name)
        return ModuleOffering.objects.create(
            module=module, school_class=self.school_class, semester=semester,
            professor=self.professor, submission_deadline=timezone.now() + timedelta(days=7),
        )

    def add_student(self, number, first_name, last_name):
        user = User.objects.create_user(username=number, password="x", role="STUDENT",
                                        first_name=first_name, last_name=last_name)
        return Student.objects.create(user=user, school_class=self.school_class, student_number=number)

    def grade(self, student, component, value):
        Grade.objects.create(student=student, component=component, value=Decimal(str(value)))

    def enter_all_grades(self):
        """Grades as a professor would enter them.
        (Done with the model: the professor's grade entry page is still a placeholder, package C.)"""
        #             DB mid  DB final  -> DB     PY   S1 avg    ALG = S2 avg
        # Alice        14      16          15.20  14   14.60     15
        # Bob           8       8           8.00  14   11.00     12
        # Carl          4       4           4.00   8    6.00      9
        for student, mid, final, py, alg in [
            (self.alice, 14, 16, 14, 15),
            (self.bob, 8, 8, 14, 12),
            (self.carl, 4, 4, 8, 9),
        ]:
            self.grade(student, self.db_mid, mid)
            self.grade(student, self.db_final, final)
            self.grade(student, self.py_exam, py)
            self.grade(student, self.alg_exam, alg)

    # ---------- TC-D28: Excel export ----------

    def test_tc_d28_export_returns_valid_xlsx(self):
        self.enter_all_grades()
        self.client.force_login(self.coordinator)
        response = self.client.get(reverse("stats:export_excel", args=[self.db.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"],
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertIn('filename="DB Grades.xlsx"', response["Content-Disposition"])

        # load_workbook fails on anything that is not a real .xlsx file
        ws = load_workbook(BytesIO(response.content)).active
        number_of_students = self.school_class.students.count()
        self.assertEqual(ws.max_row, 1 + number_of_students)          # header + one row per student
        self.assertEqual([c.value for c in ws[1]],
                         ["Student number", "Full Name", "Midterm (40%)", "Final (60%)", "Average", "Result"])

        # key = student number; str() because openpyxl types a cell value as a union that includes unhashable types
        rows = {str(row[0]): row for row in ws.iter_rows(min_row=2, values_only=True)}
        self.assertEqual(rows["2025-001"][1:], ("Alice Amrani", 14, 16, 15.2, "VALIDATED"))
        self.assertEqual(rows["2025-003"][-1], "FAILED")

        # formatting: coloured header, result cell in the badge colour, low grade in red, readable widths
        carl_row = next(r for r in ws.iter_rows(min_row=2) if r[0].value == "2025-003")
        self.assertTrue(ws["A1"].fill.fgColor.rgb.endswith("1E3A8A"))
        self.assertTrue(carl_row[-1].fill.fgColor.rgb.endswith("DC2626"))      # FAILED = red
        self.assertTrue(carl_row[2].font.color.rgb.endswith("DC2626"))         # 4.00 < pass mark
        for column, cell in zip("ABCDEF", ws[1]):
            self.assertGreaterEqual(ws.column_dimensions[column].width, len(cell.value))

    # ---------- TC-D29: coordinator of another major gets 403 ----------

    def test_tc_d29_coordinator_of_another_major_gets_403(self):
        self.client.force_login(self.other_coordinator)
        urls = [
            reverse("stats:export_excel", args=[self.db.pk]),
            reverse("stats:offering_detail", args=[self.db.pk]),
            reverse("stats:student_progress", args=[self.alice.pk]),
            reverse("stats:dashboard") + f"?class={self.school_class.pk}",
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_own_coordinator_and_admin_can_open_every_page(self):
        urls = [
            reverse("stats:dashboard"),
            reverse("stats:dashboard") + f"?class={self.school_class.pk}",
            reverse("stats:offering_detail", args=[self.db.pk]),
            reverse("stats:student_progress", args=[self.alice.pk]),
            reverse("stats:export_excel", args=[self.db.pk]),
        ]
        for user in (self.coordinator, self.admin):
            self.client.force_login(user)
            for url in urls:
                with self.subTest(user=user.username, url=url):
                    self.assertEqual(self.client.get(url).status_code, 200)

    def test_student_role_gets_403_on_dashboard(self):
        self.client.force_login(self.alice.user)
        self.assertEqual(self.client.get(reverse("stats:dashboard")).status_code, 403)

    def test_other_coordinator_dashboard_does_not_list_foreign_class(self):
        self.client.force_login(self.other_coordinator)
        response = self.client.get(reverse("stats:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["school_class"])          # GL has no class yet
        self.assertNotIn(self.school_class, response.context["classes"])

    def test_pages_work_before_any_grade_is_entered(self):
        self.client.force_login(self.coordinator)
        response = self.client.get(reverse("stats:dashboard"))
        self.assertIsNone(response.context["class_trend"])
        self.assertIsNone(response.context["class_results"]["rate"])
        self.assertEqual(response.context["exam_trend"]["label"], "UNKNOWN")
        self.assertEqual(response.context["chart"]["semesters"], [None, None])
        self.assertContains(response, "No student at risk")
        response = self.client.get(reverse("stats:student_progress", args=[self.alice.pk]))
        self.assertEqual(response.context["chart"]["averages"], [None, None])

    def test_semester_picker_only_filters_the_modules_section(self):
        self.enter_all_grades()
        self.client.force_login(self.coordinator)
        url = reverse("stats:dashboard")

        def codes(response):
            return {row["offering"].module.code for row in response.context["modules"]}

        s1 = self.client.get(url, {"semester": "1"})
        self.assertEqual(codes(s1), {"DB", "PY"})
        self.assertEqual(s1.context["module_results"]["passed"], 4)   # DB V/C/F + PY V/V/R -> 4 of 6
        self.assertEqual(s1.context["module_results"]["graded"], 6)
        self.assertEqual(s1.context["class_results"]["graded"], 9)    # KPI card still counts every module
        self.assertEqual(codes(self.client.get(url, {"semester": "2"})), {"ALG"})
        self.assertEqual(codes(self.client.get(url, {"semester": "x"})), {"DB", "PY", "ALG"})  # invalid = all
        # the cards and chart above the Modules section do not depend on the filter
        self.assertEqual(s1.context["class_trend"]["after"], Decimal("12.00"))

    # ---------- TC-D30: grades -> results -> dashboard statistics ----------

    def test_tc_d30_grades_then_results_then_dashboard(self):
        # 1. Enter grades
        self.enter_all_grades()

        # 2. Results follow the grading rules
        self.assertEqual(module_result(self.alice, self.db), "VALIDATED")    # 15.20
        self.assertEqual(module_result(self.bob, self.db), "COMPENSATED")    # 8.00, S1 average 11.00
        self.assertEqual(module_result(self.carl, self.db), "FAILED")        # 4.00
        self.assertEqual(module_result(self.carl, self.py), "RETAKE")        # 8.00, S1 average 6.00

        # 3. The dashboard shows the statistics of those results
        self.client.force_login(self.coordinator)
        response = self.client.get(reverse("stats:dashboard"))
        self.assertEqual(response.status_code, 200)

        trend = response.context["class_trend"]
        self.assertEqual(trend["before"], Decimal("10.53"))    # (14.60 + 11.00 + 6.00) / 3
        self.assertEqual(trend["after"], Decimal("12.00"))     # (15 + 12 + 9) / 3
        self.assertEqual(trend["label"], "UP")
        self.assertAlmostEqual(float(trend["trend"]), 13.96)
        # module results passed: DB V/C/F, PY V/V/R, ALG V/V/R -> 6 passed out of 9 results
        results = response.context["class_results"]
        self.assertEqual((results["passed"], results["graded"], results["rate"]), (6, 9, 66.67))
        self.assertContains(response, "6 of 9 module results")

        # class Midterm -> Final: midterms 14, 8, 4 -> 8.67 ; finals per student 15.00, 11.33, 7.00 -> 11.11
        exam_trend = response.context["exam_trend"]
        self.assertEqual((exam_trend["before"], exam_trend["after"]), (Decimal("8.67"), Decimal("11.11")))
        self.assertEqual(exam_trend["label"], "UP")
        self.assertAlmostEqual(float(exam_trend["trend"]), 28.14)
        self.assertEqual(response.context["chart"]["semesters"], [10.53, 12.0])
        self.assertEqual(response.context["chart"]["exams"], [8.67, 11.11])

        modules = {row["offering"].module.code: row["stats"] for row in response.context["modules"]}
        self.assertEqual(modules["DB"]["average"], Decimal("9.07"))   # (15.20 + 8.00 + 4.00) / 3
        self.assertEqual(modules["DB"]["pass_rate"], 66.67)           # Alice + Bob (compensated) out of 3
        self.assertEqual(modules["PY"]["average"], Decimal("12.00"))

        at_risk = response.context["at_risk"]
        self.assertEqual([student for student, _ in at_risk], [self.carl])   # S2 average 9 < 10

        # links to the module pages and to every student's progress page
        self.assertContains(response, reverse("stats:offering_detail", args=[self.db.pk]))
        for student in (self.alice, self.bob, self.carl):
            self.assertContains(response, reverse("stats:student_progress", args=[student.pk]))

        # module page: min / max / chart data
        response = self.client.get(reverse("stats:offering_detail", args=[self.db.pk]))
        self.assertEqual(response.context["stats"]["min"], Decimal("4.00"))
        self.assertEqual(response.context["stats"]["max"], Decimal("15.20"))
        self.assertEqual(response.context["chart"]["counts"], [1, 1, 0, 1])   # 4 / 8 / - / 15.20
        # only Alice is >= 10, yet the pass rate is 66.67 %: the breakdown shows Bob passed by compensation
        self.assertEqual(response.context["results"]["counts"],
                         {"VALIDATED": 1, "COMPENSATED": 1, "RETAKE": 0, "FAILED": 1, "PENDING": 0})
        self.assertEqual(response.context["stats"]["pass_rate"], response.context["results"]["rate"])
        self.assertContains(response, "2 of 3 graded students")

        # student page: S1 vs S2 and Midterm vs Final
        response = self.client.get(reverse("stats:student_progress", args=[self.carl.pk]))
        self.assertEqual(response.context["chart"]["averages"], [6.0, 9.0])
        self.assertContains(response, "average below")                # at-risk banner
        semesters, exams = (t for _, t in response.context["comparisons"])
        self.assertEqual(semesters["label"], "UP")
        # midterms: DB 4 -> 4.00 ; finals (every FINAL-kind grade): DB 4, PY 8, ALG 9 -> 7.00
        self.assertEqual((exams["before"], exams["after"]), (Decimal("4.00"), Decimal("7.00")))
        self.assertEqual(exams["label"], "UP")
