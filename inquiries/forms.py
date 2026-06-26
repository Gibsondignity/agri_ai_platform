from django import forms
from django.core.exceptions import ValidationError

from .models import Inquiry


class InquiryForm(forms.ModelForm):
    class Meta:
        model = Inquiry
        fields = ("message", "quantity_interested", "preferred_contact_method")
        widgets = {
            "message": forms.Textarea(attrs={"rows": 4, "placeholder": "State quantity, pickup terms, and timeline."}),
            "quantity_interested": forms.NumberInput(attrs={"step": "0.01", "min": "0.01"}),
        }
        labels = {
            "quantity_interested": "Quantity interested in",
            "preferred_contact_method": "Preferred contact method",
        }

    def clean_quantity_interested(self):
        quantity = self.cleaned_data.get("quantity_interested")
        if quantity is not None and quantity <= 0:
            raise ValidationError("Quantity must be greater than zero.")
        return quantity
