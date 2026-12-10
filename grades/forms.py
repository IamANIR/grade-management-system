from decimal import Decimal
from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Sum
from .models import GradeComponent


class GradeComponentForm(forms.ModelForm):
    def __init__(self, *args, offering=None, **kwargs):
        self.offering = offering
        super().__init__(*args, **kwargs)
        if self.offering is None and self.instance and self.instance.pk:
            self.offering = self.instance.offering

    class Meta:
        model = GradeComponent
        fields = ["name", "kind", "weight"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "kind": forms.Select(attrs={"class": "form-select"}),
            "weight": forms.NumberInput(attrs={
                "class": "form-control", "min": "0", "max": "100", "step": "0.01"
            }),
        }

    def clean_weight(self):
        weight = self.cleaned_data["weight"]
        if self.offering:
            total = self.offering.components.exclude(
                pk=self.instance.pk
            ).aggregate(total=Sum("weight"))["total"] or Decimal("0")
            if total + weight > Decimal("100"):
                raise ValidationError("Component weights cannot exceed 100% in total.")
        return weight


class GradeEntryForm(forms.Form):
    def __init__(self, students, components, initial_grades=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        initial_grades = initial_grades or {}
        for student in students:
            for component in components:
                key = f"grade_{student.pk}_{component.pk}"
                self.fields[key] = forms.DecimalField(
                    label="", required=False, min_value=Decimal("0"),
                    max_value=Decimal("20"), max_digits=4, decimal_places=2,
                    initial=initial_grades.get((student.pk, component.pk)),
                    widget=forms.NumberInput(attrs={
                        "class": "form-control form-control-sm grade-input",
                        "min": "0", "max": "20", "step": "0.01",
                        "placeholder": "—", "data-grade-input": "true",
                        "data-weight": str(component.weight),
                    }),
                )


class RetakeEntryForm(forms.Form):
    def __init__(self, students, initial_grades=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        initial_grades = initial_grades or {}
        for student in students:
            key = f"retake_{student.pk}"
            self.fields[key] = forms.DecimalField(
                label="", required=False, min_value=Decimal("0"),
                max_value=Decimal("20"), max_digits=4, decimal_places=2,
                initial=initial_grades.get(student.pk),
                widget=forms.NumberInput(attrs={
                    "class": "form-control", "min": "0", "max": "20",
                    "step": "0.01", "placeholder": "Retake grade",
                }),
            )
