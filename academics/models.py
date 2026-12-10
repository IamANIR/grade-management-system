from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

academic_year_validator = RegexValidator(
    regex=r"^\d{4}-\d{4}$", message='Academic year must look like "2025-2026".'
)


class Major(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=150)
    coordinator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="coordinated_majors",
        limit_choices_to={"role": "COORDINATOR"},
    )

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} - {self.name}"


class SchoolClass(models.Model):
    """The class of a major for one year of study (a major has one class per year)."""

    major = models.ForeignKey(Major, on_delete=models.CASCADE, related_name="classes")
    year_level = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(3)]
    )
    academic_year = models.CharField(max_length=9, validators=[academic_year_validator])

    class Meta:
        verbose_name = "class"
        verbose_name_plural = "classes"
        ordering = ["major__code", "year_level", "academic_year"]
        constraints = [
            models.UniqueConstraint(
                fields=["major", "year_level", "academic_year"], name="unique_class_per_major_year"
            )
        ]

    def clean(self):
        super().clean()
        # Missing values are reported by the field validators, not here.
        if self.major_id is None or self.year_level is None or not self.academic_year:
            return
        already_exists = (
            SchoolClass.objects.filter(
                major_id=self.major_id,
                year_level=self.year_level,
                academic_year=self.academic_year,
            )
            .exclude(pk=self.pk)
            .exists()
        )
        if already_exists:
            raise ValidationError(
                f"The major {self.major.code} already has a class for year {self.year_level} "
                f"in {self.academic_year}. A major has only one class per year."
            )

    def __str__(self):
        return f"{self.major.code} Y{self.year_level} {self.academic_year}"


class Semester(models.Model):
    number = models.PositiveSmallIntegerField(choices=[(1, "Semester 1"), (2, "Semester 2")])
    academic_year = models.CharField(max_length=9, validators=[academic_year_validator])

    class Meta:
        ordering = ["academic_year", "number"]
        constraints = [
            models.UniqueConstraint(fields=["number", "academic_year"], name="unique_semester")
        ]

    def clean(self):
        super().clean()
        if self.number is not None and self.number not in (1, 2):
            raise ValidationError({"number": "The semester number must be 1 or 2."})

    def __str__(self):
        return f"S{self.number} {self.academic_year}"


class Professor(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="professor_profile"
    )
    department = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ["user__last_name", "user__first_name"]

    @property
    def full_name(self):
        return self.user.get_full_name() or self.user.username

    def __str__(self):
        return self.full_name


class Student(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="student_profile"
    )
    school_class = models.ForeignKey(SchoolClass, on_delete=models.PROTECT, related_name="students")
    student_number = models.CharField(max_length=30, unique=True)
    photo = models.ImageField(upload_to="students/", blank=True)

    class Meta:
        ordering = ["user__last_name", "user__first_name"]

    @property
    def full_name(self):
        return self.user.get_full_name() or self.user.username

    def clean(self):
        super().clean()
        if self.student_number is None:
            return
        self.student_number = self.student_number.strip()
        if not self.student_number:
            raise ValidationError({"student_number": "The student number cannot be empty."})
        # An exact duplicate is already refused by the unique field; this catches "a123" vs "A123".
        same_number_other_case = (
            Student.objects.filter(student_number__iexact=self.student_number)
            .exclude(student_number=self.student_number)
            .exclude(pk=self.pk)
            .exists()
        )
        if same_number_other_case:
            raise ValidationError(
                {"student_number": "Another student already has this number (letter case ignored)."}
            )

    def __str__(self):
        return f"{self.full_name} ({self.student_number})"


class Module(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=150)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} - {self.name}"


class ModuleOffering(models.Model):
    """A module taught to one class, in one semester, by one professor."""

    module = models.ForeignKey(Module, on_delete=models.CASCADE, related_name="offerings")
    school_class = models.ForeignKey(SchoolClass, on_delete=models.CASCADE, related_name="offerings")
    semester = models.ForeignKey(Semester, on_delete=models.PROTECT, related_name="offerings")
    professor = models.ForeignKey(Professor, on_delete=models.PROTECT, related_name="offerings")
    submission_deadline = models.DateTimeField()
    is_submitted = models.BooleanField(default=False)

    class Meta:
        ordering = ["semester__academic_year", "semester__number", "module__code"]
        constraints = [
            models.UniqueConstraint(
                fields=["module", "school_class", "semester"], name="unique_offering"
            )
        ]

    @property
    def is_locked(self):
        """Grades can no longer be edited after submission or after the deadline."""
        return self.is_submitted or timezone.now() > self.submission_deadline

    def __str__(self):
        return f"{self.module.code} - {self.school_class} - S{self.semester.number}"
