from django.conf import settings
from django.db import models


class PriceData(models.Model):
	product_name = models.CharField(max_length=120)
	category = models.CharField(max_length=120)
	market_location = models.CharField(max_length=120)
	minimum_price = models.DecimalField(max_digits=10, decimal_places=2)
	maximum_price = models.DecimalField(max_digits=10, decimal_places=2)
	average_price = models.DecimalField(max_digits=10, decimal_places=2)
	date_recorded = models.DateField()

	class Meta:
		ordering = ["-date_recorded"]
		indexes = [
			models.Index(fields=["product_name", "category"]),
			models.Index(fields=["market_location"]),
		]

	def __str__(self):
		return f"{self.product_name} - {self.market_location} ({self.date_recorded})"


class PriceSuggestion(models.Model):
	product = models.ForeignKey("marketplace.ProduceListing", on_delete=models.CASCADE, related_name="price_suggestions")
	suggested_minimum_price = models.DecimalField(max_digits=10, decimal_places=2)
	suggested_maximum_price = models.DecimalField(max_digits=10, decimal_places=2)
	average_market_price = models.DecimalField(max_digits=10, decimal_places=2)
	generated_date = models.DateTimeField(auto_now_add=True)
	explanation = models.TextField()

	class Meta:
		ordering = ["-generated_date"]
		indexes = [models.Index(fields=["product", "generated_date"])]

	def __str__(self):
		return f"Suggestion for {self.product.title}"


class MarketPriceHistory(models.Model):
	produce_name = models.CharField(max_length=120)
	market_name = models.CharField(max_length=120)
	date = models.DateField()
	average_price = models.DecimalField(max_digits=10, decimal_places=2)
	min_price = models.DecimalField(max_digits=10, decimal_places=2)
	max_price = models.DecimalField(max_digits=10, decimal_places=2)

	class Meta:
		ordering = ["-date"]
		unique_together = ("produce_name", "market_name", "date")

	def __str__(self):
		return f"{self.produce_name} @ {self.market_name} ({self.date})"


class AIInferenceLog(models.Model):
	class Feature(models.TextChoices):
		PRICE_SUGGESTION = "price_suggestion", "Price Suggestion"

	feature_name = models.CharField(max_length=50, choices=Feature.choices)
	listing = models.ForeignKey(
		"marketplace.ProduceListing",
		on_delete=models.SET_NULL,
		null=True,
		blank=True,
		related_name="ai_inference_logs",
	)
	product_name = models.CharField(max_length=160)
	category = models.CharField(max_length=120, blank=True)
	input_snapshot = models.JSONField(default=dict)
	output_snapshot = models.JSONField(default=dict)
	sample_size = models.PositiveIntegerField(default=0)
	confidence_score = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
	algorithm_version = models.CharField(max_length=50, default="v1.0-statistical-band")
	generated_at = models.DateTimeField(auto_now_add=True)

	class Meta:
		ordering = ["-generated_at"]
		indexes = [
			models.Index(fields=["feature_name", "generated_at"]),
			models.Index(fields=["product_name"]),
		]

	def __str__(self):
		return f"{self.get_feature_name_display()} for {self.product_name} ({self.generated_at:%Y-%m-%d %H:%M})"
