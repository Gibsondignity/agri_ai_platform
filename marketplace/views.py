from decimal import Decimal, InvalidOperation
import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import approval_required, owner_required, role_required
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

	min_price = None
	max_price = None
	try:
		if min_price_raw:
			min_price = Decimal(min_price_raw)
			queryset = queryset.filter(price_per_unit__gte=min_price)
	except InvalidOperation:
		min_price_raw = ""

	try:
		if max_price_raw:
			max_price = Decimal(max_price_raw)
			queryset = queryset.filter(price_per_unit__lte=max_price)
	except InvalidOperation:
		max_price_raw = ""

	if availability == "in_stock":
		queryset = queryset.filter(quantity_available__gt=0, status=ProduceListing.ListingStatus.AVAILABLE)
	elif availability == "out_of_stock":
		queryset = queryset.filter(
			Q(quantity_available__lte=0)
			| Q(status=ProduceListing.ListingStatus.SOLD)
			| Q(status=ProduceListing.ListingStatus.UNAVAILABLE)
		)

	listing_rows = []
	for item in queryset:
		listing_rows.append(
			{
				"listing": item,
				"suggestion": get_suggested_price_range(item.title),
				"cover_image": item.cover_image,
			}
		)

	context = {
		"listing_rows": listing_rows,
		"query": query,
		"category": category,
		"location": location,
		"min_price": min_price_raw,
		"max_price": max_price_raw,
		"availability": availability,
		"availability_choices": [
			("in_stock", "In Stock"),
			("out_of_stock", "Out of Stock"),
			("all", "All"),
		],
		"category_choices": ProduceListing.Category.choices,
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
	saved_products = SavedProduct.objects.filter(buyer=request.user).select_related("listing", "listing__farmer")[:20]
	viewed_products = ProductView.objects.filter(buyer=request.user).select_related("listing", "listing__farmer")[:20]

	return render(
		request,
		"marketplace/buyer_saved_viewed.html",
		{
			"saved_products": saved_products,
			"viewed_products": viewed_products,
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
	own_listings = ProduceListing.objects.filter(farmer=request.user).prefetch_related("images")
	rows = []
	for listing in own_listings:
		rows.append(
			{
				"listing": listing,
				"suggestion": get_suggested_price_range(listing.title),
				"cover_image": listing.cover_image,
				"image_count": listing.images.count(),
			}
		)
	return render(
		request,
		"marketplace/farmer_listings.html",
		{"listing_rows": rows},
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
	listings = ProduceListing.objects.filter(farmer=request.user)
	listing_suggestions = []
	status_summary = {
		"below_market": 0,
		"within_market": 0,
		"above_market": 0,
		"no_data": 0,
	}
	for listing in listings[:40]:
		intelligence = get_price_intelligence_for_product(listing, persist=True)
		suggestion = intelligence if intelligence.get("has_data") else None
		status_code = intelligence.get("status", {}).get("code", "no_data")
		if status_code in status_summary:
			status_summary[status_code] += 1
		listing_suggestions.append(
			{
				"listing": listing,
				"suggestion": suggestion,
				"intelligence": intelligence,
			}
		)

	available_suggestions = [entry for entry in listing_suggestions if entry["intelligence"].get("has_data")]
	summary = {
		"total_products": listings.count(),
		"with_suggestions": len(available_suggestions),
		"without_suggestions": max(listings.count() - len(available_suggestions), 0),
		"status_summary": status_summary,
	}

	return render(
		request,
		"marketplace/price_suggestions.html",
		{"listing_suggestions": listing_suggestions, "summary": summary},
	)
