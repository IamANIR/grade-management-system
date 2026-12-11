from decimal import Decimal

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import role_required
from academics.models import ModuleOffering, Professor
from .forms import GradeComponentForm, GradeEntryForm, RetakeEntryForm
from .models import Grade, RetakeGrade
from .services import final_module_grade, module_average, module_result, weights_total


def _professor(request):
    try:
        return request.user.professor_profile
    except Professor.DoesNotExist as exc:
        raise PermissionDenied("This account has no professor profile.") from exc


def _offering(request, pk):
    return get_object_or_404(
        ModuleOffering.objects.select_related(
            "module", "school_class__major", "semester", "professor"
        ),
        pk=pk,
        professor=_professor(request),
    )


def _status(offering):
    if offering.is_submitted:
        return "submitted"
    if timezone.now() > offering.submission_deadline:
        return "locked"
    return "open"


@role_required("PROFESSOR")
def my_modules(request):
    offerings = (
        ModuleOffering.objects.filter(professor=_professor(request))
        .select_related("module", "school_class__major", "semester")
        .prefetch_related("components")
    )
    for item in offerings:
        item.status = _status(item)
        item.weight_total = weights_total(item)
    return render(request, "grades/my_modules.html", {"offerings": offerings})


@role_required("PROFESSOR")
def components(request, pk):
    offering = _offering(request, pk)
    component_list = list(offering.components.all())
    add_form = GradeComponentForm(offering=offering, prefix="new")
    edit_forms = {
        item.pk: GradeComponentForm(
            instance=item, offering=offering, prefix=f"edit_{item.pk}"
        ) for item in component_list
    }

    if request.method == "POST":
        if offering.is_locked:
            messages.error(request, "This offering is locked; components are read-only.")
            return redirect("grades:components", pk=pk)

        action = request.POST.get("action")
        if action == "add":
            add_form = GradeComponentForm(request.POST, offering=offering, prefix="new")
            if add_form.is_valid():
                item = add_form.save(commit=False)
                item.offering = offering
                item.save()
                messages.success(request, "Component added.")
                return redirect("grades:components", pk=pk)

        elif action == "edit":
            try:
                item_id = int(request.POST.get("component_id", ""))
            except (TypeError, ValueError):
                item_id = None
            item = get_object_or_404(offering.components.all(), pk=item_id)
            form = GradeComponentForm(
                request.POST, instance=item, offering=offering,
                prefix=f"edit_{item.pk}"
            )
            if form.is_valid():
                form.save()
                messages.success(request, "Component updated.")
                return redirect("grades:components", pk=pk)
            edit_forms[item.pk] = form

        elif action == "delete":
            try:
                item_id = int(request.POST.get("component_id", ""))
            except (TypeError, ValueError):
                item_id = None
            item = get_object_or_404(offering.components.all(), pk=item_id)
            item.delete()
            messages.success(request, "Component and its associated grades deleted.")
            return redirect("grades:components", pk=pk)

    rows = [{"component": item, "form": edit_forms[item.pk]} for item in component_list]
    return render(request, "grades/components.html", {
        "offering": offering, "component_rows": rows, "add_form": add_form,
        "weight_total": weights_total(offering), "is_locked": offering.is_locked,
    })


@role_required("PROFESSOR")
def entry(request, pk):
    offering = _offering(request, pk)
    students = list(offering.school_class.students.select_related("user").all())
    components_list = list(offering.components.all())
    total = weights_total(offering)
    existing = Grade.objects.filter(
        student__in=students, component__offering=offering
    )
    initial = {(g.student_id, g.component_id): g.value for g in existing}
    form = GradeEntryForm(
        students, components_list, initial,
        data=request.POST if request.method == "POST" else None,
    )

    if request.method == "POST":
        if offering.is_locked:
            messages.error(request, "This offering is locked; grades are read-only.")
            return redirect("grades:entry", pk=pk)
        if total != Decimal("100"):
            messages.error(request, "Component weights must total exactly 100%.")
            return redirect("grades:components", pk=pk)
        if form.is_valid():
            with transaction.atomic():
                for student in students:
                    for component in components_list:
                        value = form.cleaned_data[f"grade_{student.pk}_{component.pk}"]
                        if value is None:
                            Grade.objects.filter(student=student, component=component).delete()
                        else:
                            Grade.objects.update_or_create(
                                student=student, component=component,
                                defaults={"value": value},
                            )
            messages.success(request, "Grades saved.")
            return redirect("grades:entry", pk=pk)

    rows = []
    for student in students:
        cells = [{
            "component": component,
            "field": form[f"grade_{student.pk}_{component.pk}"],
        } for component in components_list]
        average = module_average(student, offering)
        rows.append({
            "student": student, "cells": cells,
            "average_display": str(average) if average is not None else "—",
        })

    return render(request, "grades/entry.html", {
        "offering": offering, "components": components_list, "rows": rows,
        "form": form, "weight_total": total,
        "can_edit": not offering.is_locked and total == Decimal("100"),
        "is_locked": offering.is_locked,
    })


@role_required("PROFESSOR")
def submit(request, pk):
    offering = _offering(request, pk)
    if offering.is_submitted:
        messages.info(request, "This offering has already been submitted.")
        return redirect("grades:entry", pk=pk)
    if timezone.now() > offering.submission_deadline:
        messages.error(request, "The submission deadline has passed.")
        return redirect("grades:my_modules")
    if weights_total(offering) != Decimal("100"):
        messages.error(request, "Component weights must total exactly 100% before submission.")
        return redirect("grades:components", pk=pk)

    if request.method == "POST":
        if request.POST.get("confirm") == "yes":
            offering.is_submitted = True
            offering.save(update_fields=["is_submitted"])
            messages.success(request, "Grades submitted. The grade grid is now read-only.")
            return redirect("grades:my_modules")
        messages.error(request, "Please confirm the submission.")

    return render(request, "grades/submit.html", {"offering": offering})


@role_required("PROFESSOR")
def retake(request, pk):
    offering = _offering(request, pk)
    students = list(offering.school_class.students.select_related("user").all())
    eligible = [
        student for student in students
        if module_result(student, offering) in {"RETAKE", "FAILED"}
    ]
    existing = RetakeGrade.objects.filter(offering=offering, student__in=eligible)
    initial = {item.student_id: item.value for item in existing}
    form = RetakeEntryForm(
        eligible, initial, data=request.POST if request.method == "POST" else None
    )

    if request.method == "POST" and form.is_valid():
        count = 0
        with transaction.atomic():
            for student in eligible:
                value = form.cleaned_data[f"retake_{student.pk}"]
                if value is None:
                    continue
                if module_result(student, offering) not in {"RETAKE", "FAILED"}:
                    continue
                RetakeGrade.objects.update_or_create(
                    student=student, offering=offering, defaults={"value": value}
                )
                count += 1
        messages.success(request, f"{count} retake grade(s) saved.")
        return redirect("grades:retake", pk=pk)

    rows = [{
        "student": student,
        "result": module_result(student, offering),
        "current_grade": final_module_grade(student, offering),
        "field": form[f"retake_{student.pk}"],
    } for student in eligible]

    return render(request, "grades/retake.html", {
        "offering": offering, "rows": rows, "has_eligible_students": bool(eligible),
    })
