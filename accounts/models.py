from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Application user. The role decides which pages the user can open."""

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Administrator"
        PROFESSOR = "PROFESSOR", "Professor"
        COORDINATOR = "COORDINATOR", "Coordinator"
        STUDENT = "STUDENT", "Student"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.STUDENT)

    def save(self, *args, **kwargs):
        # Superusers created with "createsuperuser" are always administrators.
        if self.is_superuser:
            self.role = self.Role.ADMIN
        super().save(*args, **kwargs)

    @property
    def is_admin_role(self):
        return self.role == self.Role.ADMIN

    @property
    def is_professor(self):
        return self.role == self.Role.PROFESSOR

    @property
    def is_coordinator(self):
        return self.role == self.Role.COORDINATOR

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT

    def __str__(self):
        return self.get_full_name() or self.username
