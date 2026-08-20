from decimal import Decimal, InvalidOperation
import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import approval_required, owner_required, role_required
from dashboard.utils import build_selected_filters, export_csv, paginate, parse_date, parse_decimal
from pricing.services import generate_price_suggestion, get_price_intelligence_for_product, get_suggested_price_range

from .forms import ProduceListingForm
from .models import ProduceListing, ProductImage, ProductView, SavedProduct


MAX_IMAGES_PER_PRODUCT = 10


def _parse_int_list(raw_value):
	if not raw_value:
		return []
	try:
		loaded = json.loads(raw_value)
		if isinstance(loaded, list):
			return [int(value) for value in loaded]
	except (json.JSONDecodeError, TypeError, ValueError):
		pass
	parts = [part.strip() for part in str(raw_value).split(",") if part.strip()]
	values = []
	for part in parts:
		try:
			values.append(int(part))
		except ValueError:
			continue
	return values


def _ordered_new_files(uploaded_files, raw_order):
	if not uploaded_files:
		return []
	ordered_indexes = _parse_int_list(raw_order)
	if not ordered_indexes:
		return uploaded_files
	ordered_files = []
	seen = set()
	for idx in ordered_indexes:
		if 0 <= idx < len(uploaded_files) and idx not in seen:
			ordered_files.append(uploaded_files[idx])
			seen.add(idx)
	for idx, item in enumerate(uploaded_files):
		if idx not in seen:
			ordered_files.append(item)
	return ordered_files


def _sync_listing_images(form, listing, request):
	existing_images = list(listing.images.order_by("display_order", "uploaded_at"))
	existing_ids = {image.pk for image in existing_images}

	delete_ids = set(_parse_int_list(form.cleaned_data.get("deleted_images")))
	delete_ids = {pk for pk in delete_ids if pk in existing_ids}

	uploaded_files = _ordered_new_files(
		request.FILES.getlist("gallery_images"),
		form.cleaned_data.get("new_image_order"),
	)
	projected_count = len(existing_images) - len(delete_ids) + len(uploaded_files)
	if projected_count < 1:
		form.add_error(None, "Each product must have at least one image.")
		return False
	if projected_count > MAX_IMAGES_PER_PRODUCT:
		form.add_error(None, f"Each product can have at most {MAX_IMAGES_PER_PRODUCT} images.")
		return False

	if delete_ids:
		listing.images.filter(pk__in=delete_ids).delete()

	remaining_ids = [image.pk for image in existing_images if image.pk not in delete_ids]
	requested_order = [pk for pk in _parse_int_list(form.cleaned_data.get("image_order")) if pk in remaining_ids]
	for image_id in remaining_ids:
		if image_id not in requested_order:
			requested_order.append(image_id)

	for index, image_id in enumerate(requested_order, start=1):
		listing.images.filter(pk=image_id).update(display_order=index)

	current_position = len(requested_order)
	for upload in uploaded_files:
		current_position += 1
		ProductImage.objects.create(listing=listing, image=upload, display_order=current_position)

	cover_image_id = form.cleaned_data.get("cover_image")
	if cover_image_id and listing.images.filter(pk=cover_image_id).exists():
		listing.images.update(is_cover=False)
		listing.images.filter(pk=cover_image_id).update(is_cover=True)
	else:
		first_image = listing.images.order_by("display_order", "uploaded_at").first()
		if first_image:
			listing.images.exclude(pk=first_image.pk).update(is_cover=False)
			if not first_image.is_cover:
				first_image.is_cover = True
				first_image.save(update_fields=["is_cover"])

	return True


def listings(request):
	query = request.GET.get("q", "").strip()
	category = request.GET.get("category", "").strip()
	location = request.GET.get("location", "").strip()
	min_price_raw = request.GET.get("min_price", "").strip()
	max_price_raw = request.GET.get("max_price", "").strip()
	availability = request.GET.get("availability", "all").strip() or "all"
	sort = request.GET.get("sort", "newest").strip() or "newest"

	queryset = ProduceListing.objects.filter(is_active=True).select_related("farmer").prefetch_related("images")
	if query:
		queryset = queryset.filter(
			Q(title__icontains=query)
			| Q(description__icontains=query)
			| Q(location__icontains=query)
			| Q(farmer__username__icontains=query)
		)
	if category:
		queryset = queryset.filter(category=category)
	if location:
		queryset = queryset.filter(location__icontains=location)

	min_price = parse_decimal(min_price_raw)
	max_price = parse_decimal(max_price_raw)
	if min_price is None and min_price_raw:
		min_price_raw = ""
	if max_price is None and max_price_raw:
		max_price_raw = ""
	if min_price is not None:
		queryset = queryset.filter(price_per_unit__gte=min_price)
	if max_price is not None:
		queryset = queryset.filter(price_per_unit__lte=max_price)

	if availability == "in_stock":
		queryset = queryset.filter(quantity_available__gt=0, status=ProduceListing.ListingStatus.AVAILABLE)
	elif availability == "out_of_stock":
		queryset = queryset.filter(
			Q(quantity_available__lte=0)
			| Q(status=ProduceListing.ListingStatus.SOLD)
			| Q(status=ProduceListing.ListingStatus.UNAVAILABLE)
		)

	if sort == "price_low":
		queryset = queryset.order_by("price_per_unit", "-created_at")
	elif sort == "price_high":
		queryset = queryset.order_by("-price_per_unit", "-created_at")
	elif sort == "name_asc":
		queryset = queryset.order_by("title")
	elif sort == "location":
		queryset = queryset.order_by("location", "title")
	else:
		queryset = queryset.order_by("-is_featured", "-created_at")

	if request.GET.get("export") == "csv":
		return export_csv(
			"marketplace_products_export.csv",
			["Product", "Farmer", "Category", "Location", "Availability", "Price", "Quantity", "Status"],
			[
				[
					item.title,
					item.farmer.full_name,
					item.get_category_display(),
					item.location,
					item.availability_date.strftime("%Y-%m-%d") if item.availability_date else "-",
					str(item.price_per_unit),
					str(item.quantity_available),
					item.get_status_display(),
				]
				for item in queryset
			],
		)

	page_obj = paginate(request, queryset, per_page=12)

	listing_rows = []
	for item in page_obj:
		listing_rows.append(
			{
				"listing": item,
				"suggestion": get_suggested_price_range(item.title),
				"cover_image": item.cover_image,
			}
		)
	selected_filters = build_selected_filters(
		[
			("Search", query),
			("Category", dict(ProduceListing.Category.choices).get(category, category)),
			("Location", location),
			("Availability", dict([("in_stock", "In Stock"), ("out_of_stock", "Out of Stock"), ("all", "All")]).get(availability, availability)),
			("Min Price", min_price_raw),
			("Max Price", max_price_raw),
			("Sort", sort.replace("_", " ").title()),
		]
	)

	context = {
		"listing_rows": listing_rows,
		"page_obj": page_obj,
		"total_count": queryset.count(),
		"record_label": "products",
		"export_kind": "csv",
		"query": query,
		"category": category,
		"location": location,
		"min_price": min_price_raw,
		"max_price": max_price_raw,
		"availability": availability,
		"sort": sort,
		"availability_choices": [
			("in_stock", "In Stock"),
			("out_of_stock", "Out of Stock"),
			("all", "All"),
		],
		"category_choices": ProduceListing.Category.choices,
		"selected_filters": selected_filters,
		"filter_count": len(selected_filters),
	}
	if request.headers.get("HX-Request"):
		return render(request, "marketplace/partials/listings_grid.html", context)
	return render(request, "marketplace/listings.html", context)


def listing_detail(request, pk):
	listing = get_object_or_404(
		ProduceListing.objects.select_related("farmer").prefetch_related("images"),
		pk=pk,
		is_active=True,
	)
	price_intelligence = get_price_intelligence_for_product(listing, persist=True)
	suggested_price = get_suggested_price_range(listing.title)
	price_suggestion = price_intelligence.get("suggestion")
	is_saved = False

	if request.user.is_authenticated and getattr(request.user, "is_buyer", False):
		ProductView.objects.update_or_create(buyer=request.user, listing=listing)
		is_saved = SavedProduct.objects.filter(buyer=request.user, listing=listing).exists()

	return render(
		request,
		"marketplace/listing_detail.html",
		{
			"listing": listing,
			"gallery_images": list(listing.images.order_by("display_order", "uploaded_at")),
			"suggested_price": suggested_price,
			"price_suggestion": price_suggestion,
			"price_intelligence": price_intelligence,
			"is_saved": is_saved,
		},
	)


@login_required
@role_required("buyer")
def buyer_saved_viewed_products(request):
	search = request.GET.get("q", "").strip()
	category = request.GET.get("category", "").strip()
	list_type = request.GET.get("list_type", "all").strip() or "all"
	sort = request.GET.get("sort", "recent").strip() or "recent"

	saved_products = SavedProduct.objects.filter(buyer=request.user).select_related("listing", "listing__farmer")
	viewed_products = ProductView.objects.filter(buyer=request.user).select_related("listing", "listing__farmer")
	if search:
		saved_products = saved_products.filter(Q(listing__title__icontains=search) | Q(listing__location__icontains=search))
		viewed_products = viewed_products.filter(Q(listing__title__icontains=search) | Q(listing__location__icontains=search))
	if category:
		saved_products = saved_products.filter(listing__category=category)
		viewed_products = viewed_products.filter(listing__category=category)
	if sort == "name":
		saved_products = saved_products.order_by("listing__title")
		viewed_products = viewed_products.order_by("listing__title")
	elif sort == "price_high":
		saved_products = saved_products.order_by("-listing__price_per_unit")
		viewed_products = viewed_products.order_by("-listing__price_per_unit")
	else:
		saved_products = saved_products.order_by("-created_at")
		viewed_products = viewed_products.order_by("-last_viewed_at")

	combined = []
	if list_type in ("all", "saved"):
		combined.extend([{"entry_type": "saved", "timestamp": item.created_at, "item": item, "listing": item.listing} for item in saved_products])
	if list_type in ("all", "viewed"):
		combined.extend([{"entry_type": "viewed", "timestamp": item.last_viewed_at, "item": item, "listing": item.listing} for item in viewed_products])
	combined.sort(key=lambda row: row["timestamp"], reverse=sort != "name")

	if request.GET.get("export") == "csv":
		return export_csv(
			"saved_viewed_products_export.csv",
			["Type", "Product", "Farmer", "Category", "Location", "Price", "Timestamp"],
			[
				[
					row["entry_type"].title(),
					row["listing"].title,
					row["listing"].farmer.full_name,
					row["listing"].get_category_display(),
					row["listing"].location,
					str(row["listing"].price_per_unit),
					row["timestamp"].strftime("%Y-%m-%d %H:%M"),
				]
				for row in combined
			],
		)

	from django.core.paginator import Paginator
	paginator = Paginator(combined, 12)
	page_obj = paginator.get_page(request.GET.get("page") or 1)
	selected_filters = build_selected_filters(
		[
			("Search", search),
			("Category", dict(ProduceListing.Category.choices).get(category, category)),
			("View", list_type.title() if list_type != "all" else ""),
			("Sort", sort.replace("_", " ").title()),
		]
	)

	return render(
		request,
		"marketplace/buyer_saved_viewed.html",
		{
			"entries": page_obj,
			"page_obj": page_obj,
			"total_count": len(combined),
			"record_label": "saved and viewed items",
			"export_kind": "csv",
			"search": search,
			"category": category,
			"list_type": list_type,
			"sort": sort,
			"category_choices": ProduceListing.Category.choices,
			"selected_filters": selected_filters,
			"filter_count": len(selected_filters),
		},
	)


@login_required
@role_required("buyer")
def toggle_saved_product(request, pk):
	if request.method != "POST":
		return HttpResponseForbidden("Not allowed")

	listing = get_object_or_404(ProduceListing, pk=pk, is_active=True)
	saved, created = SavedProduct.objects.get_or_create(buyer=request.user, listing=listing)
	if created:
		messages.success(request, f"{listing.title} added to saved products.")
	else:
		saved.delete()
		messages.info(request, f"{listing.title} removed from saved products.")

	next_url = request.POST.get("next")
	if next_url:
		return redirect(next_url)
	return redirect("marketplace:listing_detail", pk=pk)


@login_required
@role_required("farmer")
@approval_required
def farmer_listings(request):
	query = request.GET.get("q", "").strip()
	category = request.GET.get("category", "").strip()
	status = request.GET.get("status", "").strip()
	visibility = request.GET.get("visibility", "").strip()
	date_from = parse_date(request.GET.get("date_from", "").strip())
	date_to = parse_date(request.GET.get("date_to", "").strip())
	sort = request.GET.get("sort", "newest").strip() or "newest"
	own_listings = ProduceListing.objects.filter(farmer=request.user).prefetch_related("images")
	if query:
		own_listings = own_listings.filter(Q(title__icontains=query) | Q(description__icontains=query))
	if category:
		own_listings = own_listings.filter(category=category)
	if status:
		own_listings = own_listings.filter(status=status)
	if visibility == "active":
		own_listings = own_listings.filter(is_active=True)
	elif visibility == "inactive":
		own_listings = own_listings.filter(is_active=False)
	if date_from:
		own_listings = own_listings.filter(created_at__date__gte=date_from)
	if date_to:
		own_listings = own_listings.filter(created_at__date__lte=date_to)
	if sort == "oldest":
		own_listings = own_listings.order_by("created_at")
	elif sort == "price_high":
		own_listings = own_listings.order_by("-price_per_unit")
	elif sort == "price_low":
		own_listings = own_listings.order_by("price_per_unit")
	elif sort == "name_asc":
		own_listings = own_listings.order_by("title")
	else:
		own_listings = own_listings.order_by("-created_at")
	if request.GET.get("export") == "csv":
		return export_csv(
			"farmer_listings_export.csv",
			["Product", "Category", "Status", "Visibility", "Price", "Quantity", "Availability Date", "Created"],
			[
				[
					listing.title,
					listing.get_category_display(),
					listing.get_status_display(),
					"Active" if listing.is_active else "Inactive",
					str(listing.price_per_unit),
					str(listing.quantity_available),
					listing.availability_date.strftime("%Y-%m-%d") if listing.availability_date else "-",
					listing.created_at.strftime("%Y-%m-%d"),
				]
				for listing in own_listings
			],
		)
	page_obj = paginate(request, own_listings, per_page=12)
	rows = []
	for listing in page_obj:
		rows.append(
			{
				"listing": listing,
				"suggestion": get_suggested_price_range(listing.title),
				"cover_image": listing.cover_image,
				"image_count": listing.images.count(),
			}
		)
	selected_filters = build_selected_filters(
		[
			("Search", query),
			("Category", dict(ProduceListing.Category.choices).get(category, category)),
			("Status", dict(ProduceListing.ListingStatus.choices).get(status, status)),
			("Visibility", visibility.title() if visibility else ""),
			("Listed From", request.GET.get("date_from", "")),
			("Listed To", request.GET.get("date_to", "")),
			("Sort", sort.replace("_", " ").title()),
		]
	)
	return render(
		request,
		"marketplace/farmer_listings.html",
		{
			"listing_rows": rows,
			"page_obj": page_obj,
			"total_count": own_listings.count(),
			"record_label": "listings",
			"export_kind": "csv",
			"query": query,
			"category": category,
			"status": status,
			"visibility": visibility,
			"date_from": request.GET.get("date_from", ""),
			"date_to": request.GET.get("date_to", ""),
			"sort": sort,
			"category_choices": ProduceListing.Category.choices,
			"status_choices": ProduceListing.ListingStatus.choices,
			"selected_filters": selected_filters,
			"filter_count": len(selected_filters),
		},
	)


@login_required
@role_required("farmer")
@approval_required
def create_listing(request):
	if request.method == "POST":
		form = ProduceListingForm(request.POST, request.FILES)
		if form.is_valid():
			with transaction.atomic():
				listing = form.save(commit=False)
				listing.farmer = request.user
				listing.save()
				if not _sync_listing_images(form, listing, request):
					transaction.set_rollback(True)
					listing = None
				else:
					generate_price_suggestion(listing)
					messages.success(request, "Produce listing created.")
					return redirect("marketplace:farmer_listings")
		messages.error(request, "Please correct the highlighted errors and try again.")
	else:
		form = ProduceListingForm()
	return render(
		request,
		"marketplace/listing_form.html",
		{
			"form": form,
			"page_title": "Create Listing",
			"existing_images": [],
		},
	)


@login_required
@role_required("farmer")
@approval_required
@owner_required(ProduceListing)
def edit_listing(request, pk):
	listing = get_object_or_404(ProduceListing.objects.prefetch_related("images"), pk=pk)

	if request.method == "POST":
		form = ProduceListingForm(request.POST, request.FILES, instance=listing)
		if form.is_valid():
			with transaction.atomic():
				listing = form.save()
				if not _sync_listing_images(form, listing, request):
					transaction.set_rollback(True)
				else:
					generate_price_suggestion(listing)
					messages.success(request, "Listing updated.")
					return redirect("marketplace:farmer_listings")
		messages.error(request, "Please correct the highlighted errors and try again.")
	else:
		form = ProduceListingForm(instance=listing)
	return render(
		request,
		"marketplace/listing_form.html",
		{
			"form": form,
			"page_title": "Edit Listing",
			"listing": listing,
			"existing_images": list(listing.images.order_by("display_order", "uploaded_at")),
		},
	)


@login_required
@role_required("farmer")
@approval_required
@owner_required(ProduceListing)
def delete_listing(request, pk):
	listing = get_object_or_404(ProduceListing, pk=pk)

	if request.method == "POST":
		listing.delete()
		messages.success(request, "Listing deleted.")
		return redirect("marketplace:farmer_listings")
	return render(request, "marketplace/listing_confirm_delete.html", {"listing": listing})


@login_required
@role_required("farmer")
@approval_required
def farmer_listing_detail(request, pk):
	listing = get_object_or_404(ProduceListing.objects.prefetch_related("images"), pk=pk, farmer=request.user)
	price_intelligence = get_price_intelligence_for_product(listing, persist=True)
	suggested_price = get_suggested_price_range(listing.title)
	price_suggestion = price_intelligence.get("suggestion")
	recent_inquiries = listing.inquiries.select_related("buyer")[:8]
	return render(
		request,
		"marketplace/farmer_listing_detail.html",
		{
			"listing": listing,
			"gallery_images": list(listing.images.order_by("display_order", "uploaded_at")),
			"suggested_price": suggested_price,
			"price_suggestion": price_suggestion,
			"price_intelligence": price_intelligence,
			"recent_inquiries": recent_inquiries,
		},
	)


@login_required
@role_required("farmer")
@approval_required
@owner_required(ProduceListing)
def toggle_listing_active(request, pk):
	listing = get_object_or_404(ProduceListing, pk=pk, farmer=request.user)
	if request.method != "POST":
		return HttpResponseForbidden("Not allowed")

	listing.is_active = not listing.is_active
	listing.save(update_fields=["is_active", "updated_at"])
	state = "activated" if listing.is_active else "deactivated"
	messages.success(request, f"{listing.title} {state} successfully.")
	return redirect("marketplace:farmer_listings")


@login_required
@role_required("farmer")
@approval_required
def farmer_price_suggestions(request):
	query = request.GET.get("q", "").strip()
	category = request.GET.get("category", "").strip()
	status = request.GET.get("status", "").strip()
	sort = request.GET.get("sort", "newest").strip() or "newest"
	listings = ProduceListing.objects.filter(farmer=request.user)
	if query:
		listings = listings.filter(title__icontains=query)
	if category:
		listings = listings.filter(category=category)
	if sort == "price_high":
		listings = listings.order_by("-price_per_unit")
	elif sort == "price_low":
		listings = listings.order_by("price_per_unit")
	elif sort == "name_asc":
		listings = listings.order_by("title")
	else:
		listings = listings.order_by("-created_at")
	listing_suggestions = []
	status_summary = {
		"below_market": 0,
		"within_market": 0,
		"above_market": 0,
		"no_data": 0,
	}
	for listing in listings[:80]:
		intelligence = get_price_intelligence_for_product(listing, persist=True)
		suggestion = intelligence if intelligence.get("has_data") else None
		status_code = intelligence.get("status", {}).get("code", "no_data")
		if status_code in status_summary:
			status_summary[status_code] += 1
		if status and status_code != status:
			continue
		listing_suggestions.append(
			{
				"listing": listing,
				"suggestion": suggestion,
				"intelligence": intelligence,
			}
		)
	if request.GET.get("export") == "csv":
		return export_csv(
			"price_suggestions_export.csv",
			["Product", "Category", "Current Price", "Suggested Range", "Average Market", "Samples", "Status"],
			[
				[
					entry["listing"].title,
					entry["listing"].get_category_display(),
					str(entry["listing"].price_per_unit),
					(
						f"GHS {entry['suggestion']['min_price']} - GHS {entry['suggestion']['max_price']}"
						if entry["suggestion"] else "No data"
					),
					entry["suggestion"].get("historical_average_price", "-") if entry["suggestion"] else "-",
					entry["suggestion"].get("records_used", "-") if entry["suggestion"] else "-",
					entry["intelligence"].get("status", {}).get("label", "No data"),
				]
				for entry in listing_suggestions
			],
		)
	from django.core.paginator import Paginator
	paginator = Paginator(listing_suggestions, 12)
	page_obj = paginator.get_page(request.GET.get("page") or 1)

	available_suggestions = [entry for entry in listing_suggestions if entry["intelligence"].get("has_data")]
	summary = {
		"total_products": listings.count(),
		"with_suggestions": len(available_suggestions),
		"without_suggestions": max(listings.count() - len(available_suggestions), 0),
		"status_summary": status_summary,
	}
	selected_filters = build_selected_filters(
		[
			("Search", query),
			("Category", dict(ProduceListing.Category.choices).get(category, category)),
			("AI Status", status.replace("_", " ").title() if status else ""),
			("Sort", sort.replace("_", " ").title()),
		]
	)

	return render(
		request,
		"marketplace/price_suggestions.html",
		{
			"listing_suggestions": page_obj,
			"page_obj": page_obj,
			"total_count": len(listing_suggestions),
			"record_label": "price suggestions",
			"export_kind": "csv",
			"summary": summary,
			"query": query,
			"category": category,
			"status": status,
			"sort": sort,
			"category_choices": ProduceListing.Category.choices,
			"selected_filters": selected_filters,
			"filter_count": len(selected_filters),
		},
	)
