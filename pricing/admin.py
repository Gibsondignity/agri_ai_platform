from django.contrib import admin

from .models import AIInferenceLog, MarketPriceHistory, PriceData, PriceSuggestion


@admin.register(PriceData)
class PriceDataAdmin(admin.ModelAdmin):
	list_display = ("product_name", "category", "market_location", "minimum_price", "maximum_price", "average_price", "date_recorded")
	list_filter = ("category", "market_location", "date_recorded")
	search_fields = ("product_name", "category", "market_location")


@admin.register(PriceSuggestion)
class PriceSuggestionAdmin(admin.ModelAdmin):
	list_display = ("product", "suggested_minimum_price", "suggested_maximum_price", "average_market_price", "generated_date")
	search_fields = ("product__title", "explanation")


@admin.register(MarketPriceHistory)
class MarketPriceHistoryAdmin(admin.ModelAdmin):
	list_display = ("produce_name", "market_name", "date", "average_price", "min_price", "max_price")
	list_filter = ("market_name", "produce_name", "date")
	search_fields = ("produce_name", "market_name")


@admin.register(AIInferenceLog)
class AIInferenceLogAdmin(admin.ModelAdmin):
	list_display = ("generated_at", "feature_name", "product_name", "sample_size", "confidence_score", "algorithm_version")
	list_filter = ("feature_name", "algorithm_version", "generated_at")
	search_fields = ("product_name", "category")
