from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Q
from django.db.models.functions import TruncDate
from django.shortcuts import get_object_or_404, render
from dashboard.utils import build_selected_filters, export_csv, paginate, parse_date

from .models import AIInferenceLog, PriceData
from .services import compute_price_summary, get_price_intelligence_for_product


@login_required
def price_intelligence(request):
	query = request.GET.get("q", "").strip()
	category = request.GET.get("category", "").strip()
	market = request.GET.get("market", "").strip()
	date_from = parse_date(request.GET.get("date_from", "").strip())
	date_to = parse_date(request.GET.get("date_to", "").strip())
	sort = request.GET.get("sort", "newest").strip() or "newest"
	recent_data = PriceData.objects.all()
	if query:
		recent_data = recent_data.filter(product_name__icontains=query)
	if category:
		recent_data = recent_data.filter(category__icontains=category)
	if market:
		recent_data = recent_data.filter(market_location__icontains=market)
	if date_from:
		recent_data = recent_data.filter(date_recorded__gte=date_from)
	if date_to:
		recent_data = recent_data.filter(date_recorded__lte=date_to)
	if sort == "oldest":
		recent_data = recent_data.order_by("date_recorded")
	elif sort == "price_high":
		recent_data = recent_data.order_by("-average_price", "-date_recorded")
	else:
		recent_data = recent_data.order_by("-date_recorded")
	if request.GET.get("export") == "csv":
		return export_csv(
			"price_intelligence_export.csv",
			["Product", "Category", "Market", "Date", "Average Price", "Min Price", "Max Price"],
			[
				[
					row.product_name,
					row.category,
					row.market_location,
					row.date_recorded.strftime("%Y-%m-%d"),
					str(row.average_price),
					str(row.minimum_price),
					str(row.maximum_price),
				]
				for row in recent_data
			],
		)
	page_obj = paginate(request, recent_data, per_page=12)
	selected_filters = build_selected_filters(
		[
			("Product", query),
			("Category", category),
			("Market", market),
			("Date From", request.GET.get("date_from", "")),
			("Date To", request.GET.get("date_to", "")),
			("Sort", sort.replace("_", " ").title()),
		]
	)
	return render(
		request,
		"pricing/intelligence.html",
		{
			"summary": compute_price_summary(),
			"recent_data": page_obj,
			"page_obj": page_obj,
			"total_count": recent_data.count(),
			"record_label": "price records",
			"export_kind": "csv",
			"query": query,
			"category": category,
			"market": market,
			"date_from": request.GET.get("date_from", ""),
			"date_to": request.GET.get("date_to", ""),
			"sort": sort,
			"selected_filters": selected_filters,
			"filter_count": len(selected_filters),
		},
	)


@login_required
def ai_evidence(request):
	if not (request.user.is_staff or request.user.is_superuser):
		return render(request, "accounts/access_denied.html", status=403)

	query = request.GET.get("q", "").strip()
	feature = request.GET.get("feature", "").strip()
	date_from = parse_date(request.GET.get("date_from", "").strip())
	date_to = parse_date(request.GET.get("date_to", "").strip())
	sort = request.GET.get("sort", "newest").strip() or "newest"

	logs_qs = AIInferenceLog.objects.select_related("listing", "listing__farmer")
	if query:
		logs_qs = logs_qs.filter(Q(product_name__icontains=query) | Q(category__icontains=query))
	if feature:
		logs_qs = logs_qs.filter(feature_name=feature)
	if date_from:
		logs_qs = logs_qs.filter(generated_at__date__gte=date_from)
	if date_to:
		logs_qs = logs_qs.filter(generated_at__date__lte=date_to)

	if sort == "oldest":
		logs_qs = logs_qs.order_by("generated_at")
	elif sort == "confidence":
		logs_qs = logs_qs.order_by("-confidence_score", "-generated_at")
	else:
		logs_qs = logs_qs.order_by("-generated_at")

	if request.GET.get("export") == "csv":
		return export_csv(
			"ai_evidence_export.csv",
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
			],
			[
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
				for log in logs_qs
			],
		)

	chart_series = list(
		logs_qs.annotate(day=TruncDate("generated_at")).values("day").annotate(total=Count("id")).order_by("day")
	)
	confidence_summary = logs_qs.aggregate(avg_confidence=Avg("confidence_score"), avg_samples=Avg("sample_size"))

	page = paginate(request, logs_qs, per_page=20)
	selected_filters = build_selected_filters(
		[
			("Search", query),
			("Feature", dict(AIInferenceLog.Feature.choices).get(feature, feature)),
			("Date From", request.GET.get("date_from", "")),
			("Date To", request.GET.get("date_to", "")),
			("Sort", sort.replace("_", " ").title()),
		]
	)

	context = {
		"logs": page,
		"page_obj": page,
		"total_count": logs_qs.count(),
		"record_label": "AI logs",
		"export_kind": "csv",
		"query": query,
		"feature": feature,
		"date_from": request.GET.get("date_from", ""),
		"date_to": request.GET.get("date_to", ""),
		"sort": sort,
		"feature_choices": AIInferenceLog.Feature.choices,
		"selected_filters": selected_filters,
		"filter_count": len(selected_filters),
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
