from datetime import datetime
import csv

from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Q
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.core.paginator import Paginator

from .models import AIInferenceLog, PriceData
from .services import compute_price_summary, get_price_intelligence_for_product


@login_required
def price_intelligence(request):
	recent_data = PriceData.objects.all()[:30]
	return render(
		request,
		"pricing/intelligence.html",
		{
			"summary": compute_price_summary(),
			"recent_data": recent_data,
		},
	)


def _parse_date(value):
	if not value:
		return None
	try:
		return datetime.strptime(value, "%Y-%m-%d").date()
	except ValueError:
		return None


@login_required
def ai_evidence(request):
	if not (request.user.is_staff or request.user.is_superuser):
		return render(request, "accounts/access_denied.html", status=403)

	query = request.GET.get("q", "").strip()
	feature = request.GET.get("feature", "").strip()
	date_from = _parse_date(request.GET.get("date_from", "").strip())
	date_to = _parse_date(request.GET.get("date_to", "").strip())

	logs_qs = AIInferenceLog.objects.select_related("listing", "listing__farmer")
	if query:
		logs_qs = logs_qs.filter(Q(product_name__icontains=query) | Q(category__icontains=query))
	if feature:
		logs_qs = logs_qs.filter(feature_name=feature)
	if date_from:
		logs_qs = logs_qs.filter(generated_at__date__gte=date_from)
	if date_to:
		logs_qs = logs_qs.filter(generated_at__date__lte=date_to)

	logs_qs = logs_qs.order_by("-generated_at")

	if request.GET.get("export") == "csv":
		response = HttpResponse(content_type="text/csv")
		response["Content-Disposition"] = 'attachment; filename="ai_evidence_export.csv"'
		writer = csv.writer(response)
		writer.writerow(
			[
				"Generated At",
				"Feature",
				"Product",
				"Category",
				"Sample Size",
				"Confidence",
				"Suggested Min",
				"Suggested Max",
				"Average Market",
				"Algorithm",
			]
		)
		for log in logs_qs:
			writer.writerow(
				[
					log.generated_at.strftime("%Y-%m-%d %H:%M"),
					log.get_feature_name_display(),
					log.product_name,
					log.category,
					log.sample_size,
					log.confidence_score,
					log.output_snapshot.get("suggested_minimum_price", "-"),
					log.output_snapshot.get("suggested_maximum_price", "-"),
					log.output_snapshot.get("average_market_price", "-"),
					log.algorithm_version,
				]
			)
		return response

	chart_series = list(
		logs_qs.annotate(day=TruncDate("generated_at")).values("day").annotate(total=Count("id")).order_by("day")
	)
	confidence_summary = logs_qs.aggregate(avg_confidence=Avg("confidence_score"), avg_samples=Avg("sample_size"))

	paginator = Paginator(logs_qs, 20)
	page = paginator.get_page(request.GET.get("page") or 1)

	context = {
		"logs": page,
		"query": query,
		"feature": feature,
		"date_from": request.GET.get("date_from", ""),
		"date_to": request.GET.get("date_to", ""),
		"feature_choices": AIInferenceLog.Feature.choices,
		"summary": {
			"total_runs": logs_qs.count(),
			"distinct_products": logs_qs.values("product_name").distinct().count(),
			"avg_confidence": round(float(confidence_summary["avg_confidence"] or 0), 2),
			"avg_samples": round(float(confidence_summary["avg_samples"] or 0), 1),
		},
		"chart_labels": [entry["day"].strftime("%b %d") for entry in chart_series if entry["day"]],
		"chart_values": [entry["total"] for entry in chart_series],
	}
	return render(request, "pricing/ai_evidence.html", context)


@login_required
def ai_insights(request, listing_pk):
	from marketplace.models import ProduceListing

	listing = get_object_or_404(ProduceListing.objects.select_related("farmer"), pk=listing_pk)
	if not (
		request.user.is_staff
		or request.user.is_superuser
		or (request.user.is_authenticated and request.user == listing.farmer)
	):
		return render(request, "accounts/access_denied.html", status=403)

	intelligence = get_price_intelligence_for_product(listing, persist=True)
	return render(
		request,
		"pricing/ai_insights.html",
		{
			"listing": listing,
			"intelligence": intelligence,
			"historical_records": intelligence.get("historical_records", []),
		},
	)
