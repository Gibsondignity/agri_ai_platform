from django.db.models import Count
from django.core.paginator import Paginator

from marketplace.models import ProduceListing
from pricing.services import compute_price_summary
from pricing.services import get_suggested_price_range

from django.shortcuts import render


def home(request):
	featured_queryset = (
		ProduceListing.objects.filter(is_active=True, is_featured=True)
		.select_related("farmer")
		.prefetch_related("images")
		.order_by("-featured_at", "-created_at")
	)
	featured_paginator = Paginator(featured_queryset, 8)
	featured_page_number = request.GET.get("featured_page") or 1
	featured_page = featured_paginator.get_page(featured_page_number)

	featured_rows = []
	for listing in featured_page.object_list:
		featured_rows.append(
			{
				"listing": listing,
				"cover_image": listing.cover_image,
				"suggestion": get_suggested_price_range(listing.title),
			}
		)

	recent_listings = ProduceListing.objects.filter(is_active=True).select_related("farmer")[:8]
	category_counts = (
		ProduceListing.objects.filter(is_active=True)
		.values("category")
		.annotate(total=Count("id"))
		.order_by("-total")
	)
	category_map = {item["category"]: item["total"] for item in category_counts}
	category_summary = [
		{"value": value, "label": label, "total": category_map.get(value, 0)}
		for value, label in ProduceListing.Category.choices
	]
	price_summary = compute_price_summary()
	context = {
		"featured_rows": featured_rows,
		"featured_page": featured_page,
		"recent_listings": recent_listings,
		"category_summary": category_summary,
		"price_summary": price_summary,
	}
	return render(request, "core/home.html", context)


def about(request):
	return render(request, "core/about.html")
