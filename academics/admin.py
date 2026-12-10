from django.contrib import admin
from django.db.models import Count
from django.utils.html import format_html

from .models import Major, Module, ModuleOffering, Professor, SchoolClass, Semester, Student


def photo_html(student, size):
    """Small round photo of a student, or a dash when there is no photo."""
    if not student.photo:
        return "-"
    return format_html(
        '<img src="{}" alt="{}" style="width:{}px;height:{}px;object-fit:cover;border-radius:50%;">',
        student.photo.url,
        student.full_name,
        size,
        size,
    )


@admin.register(Major)
class MajorAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "coordinator", "class_count")
    list_select_related = ("coordinator",)
    list_filter = ("coordinator",)
    search_fields = ("code", "name", "coordinator__first_name", "coordinator__last_name")

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_class_count=Count("classes"))

    @admin.display(description="Classes", ordering="_class_count")
    def class_count(self, obj):
        return obj._class_count


@admin.register(SchoolClass)
class SchoolClassAdmin(admin.ModelAdmin):
    list_display = ("__str__", "major", "year_level", "academic_year", "student_count")
    list_select_related = ("major",)
    list_filter = ("major", "year_level", "academic_year")
    search_fields = ("major__code", "major__name", "academic_year")

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_student_count=Count("students"))

    @admin.display(description="Students", ordering="_student_count")
    def student_count(self, obj):
        return obj._student_count


@admin.register(Semester)
class SemesterAdmin(admin.ModelAdmin):
    list_display = ("__str__", "number", "academic_year")
    list_filter = ("number", "academic_year")
    search_fields = ("academic_year",)


class ModuleOfferingInline(admin.TabularInline):
    """Lets the administrator assign modules (and deadlines) from the professor's page."""

    model = ModuleOffering
    extra = 0
    fields = ("module", "school_class", "semester", "submission_deadline", "is_submitted")
    show_change_link = True


@admin.register(Professor)
class ProfessorAdmin(admin.ModelAdmin):
    list_display = ("full_name", "username", "department", "offering_count")
    list_select_related = ("user",)
    list_filter = ("department",)
    search_fields = ("user__username", "user__first_name", "user__last_name", "department")
    inlines = [ModuleOfferingInline]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_offering_count=Count("offerings"))

    @admin.display(description="Name", ordering="user__last_name")
    def full_name(self, obj):
        return obj.full_name

    @admin.display(description="Username", ordering="user__username")
    def username(self, obj):
        return obj.user.username

    @admin.display(description="Assigned modules", ordering="_offering_count")
    def offering_count(self, obj):
        return obj._offering_count


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ("photo_thumbnail", "student_number", "full_name", "school_class")
    list_display_links = ("student_number", "full_name")
    list_select_related = ("user", "school_class", "school_class__major")
    list_filter = ("school_class__major", "school_class__year_level", "school_class")
    search_fields = ("student_number", "user__username", "user__first_name", "user__last_name")
    readonly_fields = ("photo_preview",)
    fields = ("user", "school_class", "student_number", "photo", "photo_preview")

    @admin.display(description="Photo")
    def photo_thumbnail(self, obj):
        return photo_html(obj, 40)

    @admin.display(description="Current photo")
    def photo_preview(self, obj):
        return photo_html(obj, 120)

    @admin.display(description="Full name", ordering="user__last_name")
    def full_name(self, obj):
        return obj.full_name


@admin.register(Module)
class ModuleAdmin(admin.ModelAdmin):
    list_display = ("code", "name")
    search_fields = ("code", "name")


@admin.register(ModuleOffering)
class ModuleOfferingAdmin(admin.ModelAdmin):
    list_display = (
        "module",
        "school_class",
        "semester",
        "professor",
        "submission_deadline",
        "status",
    )
    list_select_related = (
        "module",
        "school_class",
        "school_class__major",
        "semester",
        "professor",
        "professor__user",
    )
    list_filter = (
        "semester",
        "school_class__major",
        "school_class",
        "professor",
        "is_submitted",
    )
    search_fields = (
        "module__code",
        "module__name",
        "professor__user__first_name",
        "professor__user__last_name",
        "school_class__major__code",
    )
    date_hierarchy = "submission_deadline"
    ordering = ("-submission_deadline",)

    @admin.display(description="Status")
    def status(self, obj):
        if obj.is_submitted:
            return "Submitted"
        return "Locked (deadline passed)" if obj.is_locked else "Open"
