from django.contrib import admin

from .models import Grade, GradeComponent, RetakeGrade

admin.site.register([GradeComponent, Grade, RetakeGrade])
