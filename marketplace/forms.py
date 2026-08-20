from django import forms
from django.core.exceptions import ValidationError

from .models import ProduceListing, ProductCategory


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    def clean(self, data, initial=None):
        single_file_clean = super().clean
        if isinstance(data, (list, tuple)):
            return [single_file_clean(item, initial) for item in data]
        return single_file_clean(data, initial)


class ProduceListingForm(forms.ModelForm):
    class Meta:
        model = ProduceListing
        fields = (
            "title",
            "category",
            "description",
            "quantity_available",
            "unit",
            "price_per_unit",
            "location",
            "availability_date",
            "feature_requested",
            "status",
            "is_active",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
            "availability_date": forms.DateInput(attrs={"type": "date"}),
        }
        labels = {
            "title": "Product name",
            "quantity_available": "Quantity",
            "price_per_unit": "Price",
            "availability_date": "Harvest date or availability date",
            "feature_requested": "Request to be featured on homepage",
            "is_active": "Visible in public marketplace",
        }

    gallery_images = MultipleImageField(
        required=False,
        widget=MultipleFileInput(attrs={"accept": "image/*"}),
        label="Upload Product Images",
    )
    image_order = forms.CharField(required=False, widget=forms.HiddenInput())
    new_image_order = forms.CharField(required=False, widget=forms.HiddenInput())
    cover_image = forms.IntegerField(required=False, widget=forms.HiddenInput())
    deleted_images = forms.CharField(required=False, widget=forms.HiddenInput())

    def clean(self):
        cleaned_data = super().clean()
        quantity = cleaned_data.get("quantity_available")
        price = cleaned_data.get("price_per_unit")
        uploaded_images = self.files.getlist("gallery_images")

        if quantity is not None and quantity <= 0:
            raise ValidationError("Quantity must be greater than zero.")
        if price is not None and price <= 0:
            raise ValidationError("Price must be greater than zero.")
        if len(uploaded_images) > 10:
            raise ValidationError("You can upload at most 10 images for a product.")
        return cleaned_data

    def clean_gallery_images(self):
        return self.files.getlist("gallery_images")


class ProductCategoryForm(forms.ModelForm):
    class Meta:
        model = ProductCategory
        fields = ("name", "slug", "description", "is_active")

    def clean_name(self):
        name = (self.cleaned_data.get("name") or "").strip()
        if not name:
            raise ValidationError("Category name is required.")
        return name
