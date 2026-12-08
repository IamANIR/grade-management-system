from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from academics.models import ModuleOffering, Student

GRADE_VALIDATORS = [MinValueValidator(0), MaxValueValidator(20)]


class GradeComponent(models.Model):
    """One evaluation of a module (midterm, final, project...) with its weight in %."""

    class Kind(models.TextChoices):
        MIDTERM = "MIDTERM", "Midterm exam"
        FINAL = "FINAL", "Final exam"
        PRACTICAL = "PRACTICAL", "Practical work"
        PROJECT = "PROJECT", "Project"
        PARTICIPATION = "PARTICIPATION", "Participation"
        OTHER = "OTHER", "Other"

    offering = models.ForeignKey(ModuleOffering, on_delete=models.CASCADE, related_name="components")
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=20, choices=Kind.choices, default=Kind.OTHER)
    weight = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Weight in percent. The weights of a module must total 100.",
    )

    class Meta:
        ordering = ["offering", "id"]

    def __str__(self):
        return f"{self.name} ({self.weight}%)"


class Grade(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="grades")
    component = models.ForeignKey(GradeComponent, on_delete=models.CASCADE, related_name="grades")
    value = models.DecimalField(max_digits=4, decimal_places=2, validators=GRADE_VALIDATORS)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["student", "component"], name="unique_grade")
        ]

    def __str__(self):
        return f"{self.student} - {self.component.name}: {self.value}"


class RetakeGrade(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="retake_grades")
    offering = models.ForeignKey(ModuleOffering, on_delete=models.CASCADE, related_name="retake_grades")
    value = models.DecimalField(max_digits=4, decimal_places=2, validators=GRADE_VALIDATORS)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["student", "offering"], name="unique_retake_grade")
        ]

    def __str__(self):
        return f"{self.student} - retake {self.offering.module.code}: {self.value}"
