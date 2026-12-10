"""Fill the database with demo data: ``python manage.py seed_demo``.

The command can be run as many times as needed. Every demo object is looked up by a fixed
key (username, code, student number...), so nothing is duplicated, and each run puts the demo
data back to its original state (grades, deadlines, passwords, retake grades).
Grades are generated from a fixed seed, so the demo is always the same.
"""

import random
from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.contrib.auth.hashers import make_password
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont

from accounts.models import User
from academics.models import (
    Major,
    Module,
    ModuleOffering,
    Professor,
    SchoolClass,
    Semester,
    Student,
)
from grades.models import Grade, GradeComponent, RetakeGrade
from grades.services import module_result

DEMO_PASSWORD = "demo1234"
ACADEMIC_YEAR = "2025-2026"

MAJORS = [("IA", "Artificial Intelligence"), ("DS", "Data Science")]

# username, first name, last name, major code
COORDINATORS = [
    ("coord1", "Nadia", "Berrada", "IA"),
    ("coord2", "Omar", "Tazi", "DS"),
]

# username, first name, last name, department
PROFESSORS = [
    ("prof1", "Karim", "Bennis", "Computer Science"),
    ("prof2", "Sofia", "Lamrani", "Mathematics"),
    ("prof3", "Driss", "El Fassi", "Computer Science"),
    ("prof4", "Laila", "Benkirane", "Computer Science"),
]

# code, name, semester number, difficulty (points added to every grade of the module)
MODULES = [
    ("PRG1", "Programming in Python", 1, 0.5),
    ("MAT1", "Linear Algebra", 1, -1.0),
    ("DBS1", "Databases", 1, 0.0),
    ("ALG2", "Algorithms and Data Structures", 2, -0.5),
    ("WEB2", "Web Development", 2, 1.0),
    ("STA2", "Probability and Statistics", 2, -1.0),
]

# Every module is taught to both classes: 6 modules x 2 classes = 12 offerings.
TEACHERS = {
    ("PRG1", "IA"): "prof1", ("PRG1", "DS"): "prof1", ("ALG2", "IA"): "prof1",
    ("MAT1", "IA"): "prof2", ("MAT1", "DS"): "prof2", ("STA2", "DS"): "prof2",
    ("DBS1", "IA"): "prof3", ("DBS1", "DS"): "prof3", ("ALG2", "DS"): "prof3",
    ("WEB2", "IA"): "prof4", ("WEB2", "DS"): "prof4", ("STA2", "IA"): "prof4",
}

# Evaluation components of each module: name, kind, weight (each module totals 100).
COMPONENTS = {
    "PRG1": [("Midterm exam", "MIDTERM", 30), ("Practical work", "PRACTICAL", 20), ("Final exam", "FINAL", 50)],
    "MAT1": [("Midterm exam", "MIDTERM", 40), ("Final exam", "FINAL", 60)],
    "DBS1": [("Midterm exam", "MIDTERM", 30), ("Project", "PROJECT", 20), ("Final exam", "FINAL", 50)],
    "ALG2": [("Midterm exam", "MIDTERM", 30), ("Practical work", "PRACTICAL", 20), ("Final exam", "FINAL", 50)],
    "WEB2": [("Project", "PROJECT", 40), ("Participation", "PARTICIPATION", 10), ("Final exam", "FINAL", 50)],
    "STA2": [("Midterm exam", "MIDTERM", 30), ("Final exam", "FINAL", 70)],
}

# Typical grade of each kind of evaluation compared with the exams.
KIND_BONUS = {"PRACTICAL": 0.5, "PROJECT": 0.5, "PARTICIPATION": 1.5}

STUDENT_NAMES = [
    ("Youssef", "Benali"), ("Salma", "El Idrissi"), ("Omar", "Alaoui"), ("Imane", "Tazi"),
    ("Mehdi", "Chraibi"), ("Hajar", "Bennani"), ("Anas", "Lahlou"), ("Nada", "Fassi"),
    ("Rachid", "Berrada"), ("Kenza", "Mansouri"), ("Ilyas", "Zniber"), ("Lina", "Cherkaoui"),
    ("Ayoub", "Skalli"), ("Meryem", "Kettani"), ("Soufiane", "Amrani"), ("Yasmine", "Ouazzani"),
    ("Reda", "Sebti"), ("Ghita", "Naciri"), ("Zakaria", "Benjelloun"), ("Sara", "Lamrani"),
]

# Story of each student: (average level in S1, level in S2, bonus on the final exam).
PROFILES = [
    (16.5, 17.0, 0.0),   # excellent
    (15.0, 14.5, 0.0),   # solid
    (10.5, 14.5, 1.0),   # improving
    (8.5, 13.0, 1.0),    # improving a lot
    (15.0, 10.5, -1.0),  # dropping a lot (flagged at risk)
    (13.0, 11.5, -0.5),  # dropping slightly
    (8.5, 8.0, -0.5),    # at risk both semesters
    (7.5, 9.5, 0.5),     # at risk, slowly recovering
    (12.0, 12.5, 0.0),   # average
    (11.0, 11.5, 0.0),   # average, but fails one module in semester 1
]
FAILING_PROFILE = 9
FAILED_MODULE = "DBS1"
FAILED_LEVEL = 3.5

AVATAR_COLORS = ["#2563eb", "#7c3aed", "#db2777", "#ea580c", "#16a34a", "#0891b2", "#4f46e5", "#b45309"]


def clamp_grade(value):
    """Keep a grade between 0 and 20 with two decimals."""
    return Decimal(str(round(max(0.0, min(20.0, value)), 2))).quantize(Decimal("0.01"))


def make_avatar(student_number, first_name, last_name):
    """Return the PNG bytes of a placeholder photo showing the student's initials."""
    size = 300
    color = AVATAR_COLORS[sum(map(ord, student_number)) % len(AVATAR_COLORS)]
    image = Image.new("RGB", (size, size), color)
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.load_default(size=120)
    except TypeError:  # very old Pillow without scalable default font
        font = ImageFont.load_default()
    initials = f"{first_name[0]}{last_name[0]}".upper()
    left, top, right, bottom = draw.textbbox((0, 0), initials, font=font)
    position = ((size - (right - left)) / 2 - left, (size - (bottom - top)) / 2 - top)
    draw.text(position, initials, fill="white", font=font)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class Command(BaseCommand):
    help = "Create (or reset) the demo data: users, school structure, students with photos and grades."

    @transaction.atomic
    def handle(self, *args, **options):
        self.password_hash = make_password(DEMO_PASSWORD)  # hashed once, shared by all demo users
        self.now = timezone.now()

        self.create_admin()
        majors = self.create_majors_and_coordinators()
        professors = self.create_professors()
        classes = {code: self.create_class(major) for code, major in majors.items()}
        semesters = {number: self.create_semester(number) for number in (1, 2)}
        modules = {code: self.create_module(code, name) for code, name, _, _ in MODULES}
        offerings = self.create_offerings(classes, semesters, modules, professors)
        students = self.create_students(classes)
        self.create_components(offerings)
        self.create_grades(students, offerings)
        retakes = self.create_retake_grades(students, offerings)

        self.stdout.write(self.style.SUCCESS("Demo data is ready."))
        self.stdout.write(
            f"  {len(majors)} majors, {len(classes)} classes, {len(semesters)} semesters, "
            f"{len(modules)} modules, {len(offerings)} module offerings, "
            f"{len(professors)} professors, {len(students)} students, {retakes} retake grades"
        )
        self.stdout.write(f"  Password of every demo account: {DEMO_PASSWORD}")
        self.stdout.write("  Accounts: admin | coord1, coord2 | prof1..prof4 | student01..student20")

    # ---- users ---------------------------------------------------------------------------

    def save_user(self, username, role, first_name, last_name, **extra):
        user, _ = User.objects.get_or_create(username=username)
        user.first_name, user.last_name = first_name, last_name
        user.email = f"{username}@demo.local"
        user.role = role
        user.password = self.password_hash
        user.is_active = True
        for field, value in extra.items():
            setattr(user, field, value)
        user.save()
        return user

    def create_admin(self):
        return self.save_user(
            "admin", User.Role.ADMIN, "System", "Administrator", is_staff=True, is_superuser=True
        )

    def create_majors_and_coordinators(self):
        majors = {}
        coordinators = {code: (username, first, last) for username, first, last, code in COORDINATORS}
        for code, name in MAJORS:
            username, first, last = coordinators[code]
            coordinator = self.save_user(username, User.Role.COORDINATOR, first, last)
            major, _ = Major.objects.update_or_create(
                code=code, defaults={"name": name, "coordinator": coordinator}
            )
            majors[code] = major
        return majors

    def create_professors(self):
        professors = {}
        for username, first, last, department in PROFESSORS:
            user = self.save_user(username, User.Role.PROFESSOR, first, last)
            professor, _ = Professor.objects.update_or_create(
                user=user, defaults={"department": department}
            )
            professors[username] = professor
        return professors

    # ---- school structure ----------------------------------------------------------------

    def create_class(self, major):
        school_class, _ = SchoolClass.objects.get_or_create(
            major=major, year_level=1, academic_year=ACADEMIC_YEAR
        )
        return school_class

    def create_semester(self, number):
        semester, _ = Semester.objects.get_or_create(number=number, academic_year=ACADEMIC_YEAR)
        return semester

    def create_module(self, code, name):
        module, _ = Module.objects.update_or_create(code=code, defaults={"name": name})
        return module

    def create_offerings(self, classes, semesters, modules, professors):
        """Semester 1: submitted, deadline passed. Semester 2: open, except one locked module."""
        offerings = []
        for module_code, _, semester_number, _ in MODULES:
            for major_code, school_class in classes.items():
                if semester_number == 1:
                    deadline, submitted = self.now - timedelta(days=60), True
                elif (module_code, major_code) == ("WEB2", "IA"):
                    deadline, submitted = self.now - timedelta(days=2), False  # locked by the deadline
                else:
                    deadline, submitted = self.now + timedelta(days=14), False
                offering, _ = ModuleOffering.objects.update_or_create(
                    module=modules[module_code],
                    school_class=school_class,
                    semester=semesters[semester_number],
                    defaults={
                        "professor": professors[TEACHERS[(module_code, major_code)]],
                        "submission_deadline": deadline,
                        "is_submitted": submitted,
                    },
                )
                offerings.append(offering)
        return offerings

    def create_components(self, offerings):
        for offering in offerings:
            for name, kind, weight in COMPONENTS[offering.module.code]:
                GradeComponent.objects.update_or_create(
                    offering=offering, name=name, defaults={"kind": kind, "weight": Decimal(weight)}
                )

    # ---- students ------------------------------------------------------------------------

    def create_students(self, classes):
        students = []
        for index, (first, last) in enumerate(STUDENT_NAMES):
            major_code = "IA" if index < 10 else "DS"
            position = index % 10
            student_number = f"{major_code}25{position + 1:03d}"
            user = self.save_user(f"student{index + 1:02d}", User.Role.STUDENT, first, last)
            student, _ = Student.objects.update_or_create(
                user=user,
                defaults={"school_class": classes[major_code], "student_number": student_number},
            )
            # Data Science students get the same stories as IA students, shifted by 3 places.
            student.profile = PROFILES[(position + (3 if major_code == "DS" else 0)) % len(PROFILES)]
            student.is_failing_student = (position + (3 if major_code == "DS" else 0)) % 10 == FAILING_PROFILE
            self.save_photo(student, first, last)
            students.append(student)
        return students

    def save_photo(self, student, first_name, last_name):
        if student.photo and student.photo.storage.exists(student.photo.name):
            return  # keep the existing file, do not create a copy on every run
        data = make_avatar(student.student_number, first_name, last_name)
        student.photo.save(f"{student.student_number}.png", ContentFile(data), save=True)

    # ---- grades --------------------------------------------------------------------------

    def create_grades(self, students, offerings):
        module_info = {code: (semester, difficulty) for code, _, semester, difficulty in MODULES}
        for offering in offerings:
            semester_number = offering.semester.number
            difficulty = module_info[offering.module.code][1]
            components = list(offering.components.all())
            for student in students:
                if student.school_class_id != offering.school_class_id:
                    continue
                level_s1, level_s2, final_bonus = student.profile
                level = level_s1 if semester_number == 1 else level_s2
                if (
                    student.is_failing_student
                    and semester_number == 1
                    and offering.module.code == FAILED_MODULE
                ):
                    level, difficulty_used = FAILED_LEVEL, 0.0
                else:
                    difficulty_used = difficulty
                for component in components:
                    rng = random.Random(f"{student.student_number}|{offering.module.code}|{component.name}")
                    value = level + difficulty_used + rng.gauss(0, 1.2)
                    value += KIND_BONUS.get(component.kind, 0.0)
                    if component.kind == "FINAL":
                        value += final_bonus
                    Grade.objects.update_or_create(
                        student=student, component=component, defaults={"value": clamp_grade(value)}
                    )

    def create_retake_grades(self, students, offerings):
        """Some semester 1 students who must retake a module already have a retake grade."""
        semester_one = [o for o in offerings if o.semester.number == 1]
        RetakeGrade.objects.filter(offering__in=semester_one).delete()
        candidates = []
        for offering in semester_one:
            for student in students:
                if student.school_class_id == offering.school_class_id and module_result(
                    student, offering
                ) in ("RETAKE", "FAILED"):
                    candidates.append((student, offering))
        created = 0
        for student, offering in candidates:
            rng = random.Random(f"retake|{student.student_number}|{offering.module.code}")
            if rng.random() < 0.5:
                RetakeGrade.objects.create(
                    student=student, offering=offering, value=clamp_grade(rng.uniform(7.0, 13.0))
                )
                created += 1
        return created
