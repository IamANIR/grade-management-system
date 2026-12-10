import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal
from io import BytesIO, StringIO

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import User
from grades.models import Grade, GradeComponent, RetakeGrade
from grades.services import module_result, semester_average, weights_total

from .management.commands.seed_demo import DEMO_PASSWORD
from .models import Major, Module, ModuleOffering, Professor, SchoolClass, Semester, Student


def make_user(username, role=User.Role.STUDENT, **extra):
    return User.objects.create_user(
        username=username, password="test-pass-123", role=role, first_name=username.title(), **extra
    )


def make_photo(name="photo.png"):
    buffer = BytesIO()
    Image.new("RGB", (20, 20), "navy").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class AcademicsDataMixin:
    """Small school used by the tests of this app."""

    @classmethod
    def setUpTestData(cls):
        cls.major = Major.objects.create(code="IA", name="Artificial Intelligence")
        cls.school_class = SchoolClass.objects.create(
            major=cls.major, year_level=1, academic_year="2025-2026"
        )
        cls.semester = Semester.objects.create(number=1, academic_year="2025-2026")
        cls.module = Module.objects.create(code="PY101", name="Python")
        cls.professor = Professor.objects.create(
            user=make_user("prof1", User.Role.PROFESSOR), department="Computer Science"
        )
        cls.student = Student.objects.create(
            user=make_user("stud1"), school_class=cls.school_class, student_number="S001"
        )


class SchoolClassValidationTests(AcademicsDataMixin, TestCase):
    def test_second_class_for_same_major_year_and_academic_year_is_refused(self):
        duplicate = SchoolClass(major=self.major, year_level=1, academic_year="2025-2026")
        with self.assertRaises(ValidationError) as error:
            duplicate.full_clean()
        self.assertIn("only one class per year", str(error.exception))

    def test_same_major_and_year_level_in_another_academic_year_is_allowed(self):
        SchoolClass(major=self.major, year_level=1, academic_year="2026-2027").full_clean()

    def test_another_year_level_of_the_same_major_is_allowed(self):
        SchoolClass(major=self.major, year_level=2, academic_year="2025-2026").full_clean()

    def test_editing_an_existing_class_does_not_flag_itself(self):
        self.school_class.full_clean()

    def test_year_level_must_be_between_1_and_3(self):
        with self.assertRaises(ValidationError) as error:
            SchoolClass(major=self.major, year_level=4, academic_year="2025-2026").full_clean()
        self.assertIn("year_level", error.exception.message_dict)


class SemesterValidationTests(AcademicsDataMixin, TestCase):
    def test_semester_number_must_be_1_or_2(self):
        with self.assertRaises(ValidationError) as error:
            Semester(number=3, academic_year="2026-2027").full_clean()
        self.assertIn("number", error.exception.message_dict)

    def test_semesters_1_and_2_are_accepted(self):
        Semester(number=2, academic_year="2025-2026").full_clean()
        Semester(number=1, academic_year="2026-2027").full_clean()

    def test_same_semester_twice_in_one_academic_year_is_refused(self):
        with self.assertRaises(ValidationError):
            Semester(number=1, academic_year="2025-2026").full_clean()


class StudentNumberValidationTests(AcademicsDataMixin, TestCase):
    def new_student(self, student_number):
        user = make_user(f"user_{student_number.strip() or 'blank'}")
        return Student(user=user, school_class=self.school_class, student_number=student_number)

    def test_duplicate_student_number_is_refused(self):
        with self.assertRaises(ValidationError) as error:
            self.new_student("S001").full_clean()
        self.assertIn("student_number", error.exception.message_dict)

    def test_duplicate_number_with_different_letter_case_is_refused(self):
        with self.assertRaises(ValidationError) as error:
            self.new_student("s001").full_clean()
        self.assertIn("student_number", error.exception.message_dict)

    def test_blank_student_number_is_refused(self):
        with self.assertRaises(ValidationError) as error:
            self.new_student("   ").full_clean()
        self.assertIn("student_number", error.exception.message_dict)

    def test_surrounding_spaces_are_removed(self):
        student = self.new_student("  S002  ")
        student.full_clean()
        self.assertEqual(student.student_number, "S002")

    def test_unique_number_is_accepted(self):
        self.new_student("S002").full_clean()

    def test_editing_an_existing_student_does_not_flag_their_own_number(self):
        self.student.full_clean()


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class AdminTests(AcademicsDataMixin, TestCase):
    @classmethod
    def tearDownClass(cls):
        from django.conf import settings

        shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.offering = ModuleOffering.objects.create(
            module=cls.module,
            school_class=cls.school_class,
            semester=cls.semester,
            professor=cls.professor,
            submission_deadline=timezone.now() + timedelta(days=7),
        )
        cls.admin_user = User.objects.create_superuser("root", password="test-pass-123")

    def setUp(self):
        self.client.force_login(self.admin_user)

    def test_every_changelist_page_loads(self):
        for model in ("major", "schoolclass", "semester", "professor", "student", "module", "moduleoffering"):
            with self.subTest(model=model):
                response = self.client.get(reverse(f"admin:academics_{model}_changelist"))
                self.assertEqual(response.status_code, 200)

    def test_every_add_page_loads(self):
        for model in ("major", "schoolclass", "semester", "professor", "student", "module", "moduleoffering"):
            with self.subTest(model=model):
                response = self.client.get(reverse(f"admin:academics_{model}_add"))
                self.assertEqual(response.status_code, 200)

    def test_student_list_shows_photo_thumbnail(self):
        self.student.photo = make_photo()
        self.student.save()
        response = self.client.get(reverse("admin:academics_student_changelist"))
        self.assertContains(response, "object-fit:cover")
        self.assertContains(response, self.student.photo.url)

    def test_student_without_photo_shows_a_dash_instead_of_a_broken_image(self):
        response = self.client.get(reverse("admin:academics_student_changelist"))
        self.assertNotContains(response, "object-fit:cover")

    def test_students_can_be_searched_by_number_and_by_name(self):
        url = reverse("admin:academics_student_changelist")
        self.assertContains(self.client.get(url, {"q": "S001"}), "S001")
        self.assertContains(self.client.get(url, {"q": "Stud1"}), "S001")
        self.assertNotContains(self.client.get(url, {"q": "nobody"}), "S001")

    def test_offering_list_shows_professor_deadline_and_status(self):
        response = self.client.get(reverse("admin:academics_moduleoffering_changelist"))
        self.assertContains(response, "Prof1")
        self.assertContains(response, "PY101")
        self.assertContains(response, "Open")

    def test_offering_status_for_submitted_and_late_offerings(self):
        from .admin import ModuleOfferingAdmin

        status = ModuleOfferingAdmin(ModuleOffering, None).status
        self.assertEqual(status(self.offering), "Open")
        self.offering.submission_deadline = timezone.now() - timedelta(days=1)
        self.assertEqual(status(self.offering), "Locked (deadline passed)")
        self.offering.is_submitted = True
        self.assertEqual(status(self.offering), "Submitted")

    def test_professor_page_lists_assigned_offerings(self):
        response = self.client.get(reverse("admin:academics_professor_change", args=[self.professor.pk]))
        self.assertContains(response, "submission_deadline")

    def test_admin_form_shows_a_clear_message_for_a_duplicate_class(self):
        response = self.client.post(
            reverse("admin:academics_schoolclass_add"),
            {"major": self.major.pk, "year_level": 1, "academic_year": "2025-2026"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "only one class per year")
        self.assertEqual(SchoolClass.objects.count(), 1)

    def test_admin_form_refuses_semester_number_3(self):
        response = self.client.post(
            reverse("admin:academics_semester_add"), {"number": 3, "academic_year": "2026-2027"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Semester.objects.count(), 1)

    def test_non_admin_cannot_open_the_admin_pages(self):
        self.client.force_login(self.student.user)
        response = self.client.get(reverse("admin:academics_student_changelist"))
        self.assertNotEqual(response.status_code, 200)


FAST_HASHER = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(), PASSWORD_HASHERS=FAST_HASHER)
class SeedDemoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())

    @classmethod
    def tearDownClass(cls):
        from django.conf import settings

        shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    def counts(self):
        return {
            model.__name__: model.objects.count()
            for model in (User, Major, SchoolClass, Semester, Professor, Student, Module,
                          ModuleOffering, GradeComponent, Grade, RetakeGrade)
        }

    def test_creates_the_school_described_in_the_brief(self):
        counts = self.counts()
        self.assertEqual(counts["Major"], 2)
        self.assertEqual(counts["SchoolClass"], 2)
        self.assertEqual(counts["Semester"], 2)
        self.assertEqual(counts["Professor"], 4)
        self.assertEqual(counts["Student"], 20)
        self.assertEqual(counts["Module"], 6)
        self.assertEqual(counts["ModuleOffering"], 12)
        self.assertEqual(User.objects.filter(role=User.Role.ADMIN).count(), 1)
        self.assertEqual(User.objects.filter(role=User.Role.COORDINATOR).count(), 2)

    def test_running_it_twice_changes_nothing(self):
        before = self.counts()
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(self.counts(), before)

    def test_running_it_twice_does_not_copy_the_photos(self):
        from django.conf import settings
        import os

        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(len(os.listdir(os.path.join(settings.MEDIA_ROOT, "students"))), 20)

    def test_every_student_has_a_photo_file(self):
        for student in Student.objects.all():
            with self.subTest(student=student.student_number):
                self.assertTrue(student.photo)
                self.assertTrue(student.photo.storage.exists(student.photo.name))

    def test_every_module_has_weights_totalling_100(self):
        for offering in ModuleOffering.objects.all():
            with self.subTest(offering=str(offering)):
                self.assertEqual(weights_total(offering), Decimal("100"))

    def test_every_student_has_a_grade_for_every_component(self):
        for student in Student.objects.all():
            expected = sum(o.components.count() for o in student.school_class.offerings.all())
            self.assertEqual(student.grades.count(), expected, student.student_number)

    def test_each_major_has_its_coordinator(self):
        for major in Major.objects.all():
            self.assertEqual(major.coordinator.role, User.Role.COORDINATOR)

    def test_every_demo_account_can_log_in_and_reaches_its_own_home(self):
        homes = {
            "admin": "admin:index",
            "coord1": "stats:dashboard",
            "prof1": "grades:my_modules",
            "student01": "academics:student_grades",
        }
        for username, home in homes.items():
            with self.subTest(username=username):
                self.client.logout()
                self.assertTrue(self.client.login(username=username, password=DEMO_PASSWORD))
                response = self.client.get(reverse("accounts:home"))
                self.assertRedirects(response, reverse(home), fetch_redirect_response=False)

    def test_demo_contains_improving_dropping_and_at_risk_students(self):
        first, second = Semester.objects.get(number=1), Semester.objects.get(number=2)
        improving = dropping = at_risk = 0
        for student in Student.objects.all():
            before, after = semester_average(student, first), semester_average(student, second)
            self.assertIsNotNone(before)
            self.assertIsNotNone(after)
            improving += after - before >= 2
            dropping += before - after > 2
            at_risk += before < 10 or after < 10
        self.assertGreaterEqual(improving, 3)
        self.assertGreaterEqual(dropping, 3)
        self.assertGreaterEqual(at_risk, 3)

    def test_demo_shows_every_kind_of_result(self):
        results = {
            module_result(student, offering)
            for student in Student.objects.all()
            for offering in student.school_class.offerings.all()
        }
        self.assertEqual(results, {"VALIDATED", "COMPENSATED", "RETAKE", "FAILED"})

    def test_semester_1_is_submitted_and_semester_2_is_open_except_one_locked_module(self):
        first = ModuleOffering.objects.filter(semester__number=1)
        second = ModuleOffering.objects.filter(semester__number=2)
        self.assertTrue(all(o.is_submitted for o in first))
        self.assertFalse(any(o.is_submitted for o in second))
        self.assertEqual(sum(o.is_locked for o in second), 1)

    def test_it_does_not_touch_data_that_is_not_demo_data(self):
        Major.objects.create(code="XX", name="Someone else's major")
        call_command("seed_demo", stdout=StringIO())
        self.assertTrue(Major.objects.filter(code="XX").exists())
        self.assertEqual(Major.objects.count(), 3)


class StudentPortalTests(AcademicsDataMixin, TestCase):
    """The portal of student ``S001`` (module PY101: midterm 40%, final 60%)."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.offering = ModuleOffering.objects.create(
            module=cls.module,
            school_class=cls.school_class,
            semester=cls.semester,
            professor=cls.professor,
            submission_deadline=timezone.now() + timedelta(days=7),
        )
        cls.midterm = GradeComponent.objects.create(
            offering=cls.offering, name="Midterm", kind="MIDTERM", weight=Decimal("40")
        )
        cls.final = GradeComponent.objects.create(
            offering=cls.offering, name="Final", kind="FINAL", weight=Decimal("60")
        )
        cls.url = reverse("academics:student_grades")

    def give_grades(self, student, midterm, final):
        Grade.objects.create(student=student, component=self.midterm, value=Decimal(midterm))
        Grade.objects.create(student=student, component=self.final, value=Decimal(final))

    def other_student(self, username, number):
        return Student.objects.create(
            user=make_user(username), school_class=self.school_class, student_number=number
        )

    def test_anonymous_user_is_sent_to_the_login_page(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_other_roles_get_a_403_page(self):
        self.client.force_login(self.professor.user)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_student_sees_components_module_average_final_grade_and_result(self):
        self.give_grades(self.student, "14.00", "11.00")  # 0.4 * 14 + 0.6 * 11 = 12.20
        self.client.force_login(self.student.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        for text in ("Python", "PY101", "Midterm", "Final", "14.00", "11.00", "12.20", "Validated"):
            self.assertContains(response, text)

    def test_student_sees_the_semester_average(self):
        self.give_grades(self.student, "14.00", "11.00")
        self.client.force_login(self.student.user)
        response = self.client.get(self.url)
        self.assertContains(response, "Semester average")
        self.assertContains(response, "12.20 / 20")

    def test_student_never_sees_the_grades_of_another_student(self):
        self.give_grades(self.student, "14.00", "11.00")
        neighbour = self.other_student("stud2", "S002")
        self.give_grades(neighbour, "17.35", "8.15")
        self.client.force_login(self.student.user)
        response = self.client.get(self.url)
        self.assertNotContains(response, "17.35")
        self.assertNotContains(response, "8.15")
        self.assertNotContains(response, "Stud2")

    def test_result_badges_follow_the_grading_rules(self):
        cases = {"3.00": "Failed", "7.00": "Retake", "15.00": "Validated"}
        for index, (grade, label) in enumerate(cases.items()):
            with self.subTest(grade=grade):
                student = self.other_student(f"case{index}", f"C{index}")
                self.give_grades(student, grade, grade)
                self.client.force_login(student.user)
                self.assertContains(self.client.get(self.url), label)

    def test_a_retake_grade_replaces_a_lower_module_average(self):
        self.give_grades(self.student, "7.00", "7.00")
        RetakeGrade.objects.create(student=self.student, offering=self.offering, value=Decimal("12.00"))
        self.client.force_login(self.student.user)
        response = self.client.get(self.url)
        self.assertContains(response, "12.00")
        self.assertContains(response, "Validated")

    def test_missing_grades_show_a_pending_result_and_no_semester_average(self):
        Grade.objects.create(student=self.student, component=self.midterm, value=Decimal("14.00"))
        self.client.force_login(self.student.user)
        response = self.client.get(self.url)
        self.assertContains(response, "Pending")
        self.assertContains(response, "not available yet")

    def test_grades_not_yet_submitted_are_marked_as_provisional(self):
        self.give_grades(self.student, "14.00", "11.00")
        self.client.force_login(self.student.user)
        self.assertContains(self.client.get(self.url), "Provisional")
        self.offering.is_submitted = True
        self.offering.save()
        self.assertNotContains(self.client.get(self.url), "Provisional")

    def test_user_with_student_role_but_no_student_profile_gets_a_friendly_message(self):
        lonely = make_user("lonely")
        self.client.force_login(lonely)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not set up yet")

    def test_student_without_any_module_gets_a_friendly_message(self):
        empty_class = SchoolClass.objects.create(major=self.major, year_level=2, academic_year="2025-2026")
        newcomer = Student.objects.create(user=make_user("newbie"), school_class=empty_class, student_number="N1")
        self.client.force_login(newcomer.user)
        self.assertContains(self.client.get(self.url), "No modules have been assigned")

    def test_page_shows_the_photo_when_there_is_one(self):
        with override_settings(MEDIA_ROOT=tempfile.mkdtemp()) as _:
            from django.conf import settings

            self.student.photo = make_photo()
            self.student.save()
            self.client.force_login(self.student.user)
            self.assertContains(self.client.get(self.url), self.student.photo.url)
            shutil.rmtree(settings.MEDIA_ROOT, ignore_errors=True)
