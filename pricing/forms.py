from django import forms

from .models import MarketPriceHistory, PriceData


class MarketPriceHistoryForm(forms.ModelForm):
    class Meta:
        model = MarketPriceHistory
        fields = ("produce_name", "market_name", "date", "average_price", "min_price", "max_price")
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}),
        }


class PriceDataForm(forms.ModelForm):
    class Meta:
        model = PriceData
        fields = (
            "product_name",
            "category",
            "market_location",
            "minimum_price",
            "maximum_price",
            "average_price",
            "date_recorded",
        )
        widgets = {
            "date_recorded": forms.DateInput(attrs={"type": "date"}),
        }
