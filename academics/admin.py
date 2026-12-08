from django.contrib import admin

from .models import Major, Module, ModuleOffering, Professor, SchoolClass, Semester, Student

# Basic registration. Member B adds list columns, search, filters and photo previews.
admin.site.register([Major, SchoolClass, Semester, Professor, Student, Module, ModuleOffering])
