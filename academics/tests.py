import shutil
import tempfile
from datetime import timedelta
from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import User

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
