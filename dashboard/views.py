from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Sum, Q
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from datetime import datetime
from decimal import Decimal, InvalidOperation
import csv

from accounts.decorators import approval_required, role_required
from accounts.models import User
from inquiries.models import Inquiry
from marketplace.forms import ProductCategoryForm
from marketplace.models import ProduceListing, ProductCategory, ProductView
from pricing.forms import PriceDataForm
from pricing.models import PriceData
from pricing.services import build_admin_price_intelligence_report, compute_price_summary, get_price_intelligence_for_product, get_suggested_price_range


def _parse_date(value):
	if not value:
		return None
	try:
		return datetime.strptime(value, "%Y-%m-%d").date()
	except ValueError:
		return None


def _parse_decimal(value):
	if value in (None, ""):
		return None
	try:
		return Decimal(str(value))
	except (InvalidOperation, ValueError):
		return None


def _paginate(request, queryset, per_page=15):
	paginator = Paginator(queryset, per_page)
	page_number = request.GET.get("page") or 1
	return paginator.get_page(page_number)


def _export_csv(filename, header, rows):
	response = HttpResponse(content_type="text/csv")
	response["Content-Disposition"] = f'attachment; filename="{filename}"'
	writer = csv.writer(response)
	writer.writerow(header)
	for row in rows:
		writer.writerow(row)
	return response


@login_required
def overview(request):
	if request.user.is_staff or request.user.is_superuser:
		return redirect("dashboard:admin_dashboard")
	if request.user.is_farmer:
		return redirect("dashboard:farmer_dashboard")
	if request.user.is_buyer:
		return redirect("dashboard:buyer_dashboard")
	return redirect("accounts:access_denied")


@login_required
@role_required("farmer")
@approval_required
def farmer_dashboard(request):
	farmer_listings = ProduceListing.objects.filter(farmer=request.user)
	recent_products = farmer_listings[:6]
	recent_inquiries = Inquiry.objects.filter(listing__farmer=request.user).select_related("listing", "buyer")[:8]

	category_data = list(
		farmer_listings.values("category")
		.annotate(total=Count("id"))
		.order_by("-total")[:6]
	)

	price_suggestions = []
	for listing in recent_products:
		intelligence = get_price_intelligence_for_product(listing, persist=True)
		price_suggestions.append(
			{
				"listing": listing,
				"suggestion": intelligence if intelligence.get("has_data") else None,
				"intelligence": intelligence,
			}
		)

	context = {
		"total_listings": farmer_listings.count(),
		"active_listings": farmer_listings.filter(is_active=True).count(),
		"total_inquiries": Inquiry.objects.filter(listing__farmer=request.user).count(),
		"average_price": farmer_listings.aggregate(avg=Avg("price_per_unit"))["avg"] or 0,
		"recent_products": recent_products,
		"recent_inquiries": recent_inquiries,
		"category_labels": [item["category"].title() for item in category_data],
		"category_totals": [item["total"] for item in category_data],
		"price_summary": compute_price_summary(),
		"price_suggestions": price_suggestions,
	}
	return render(request, "dashboard/overview.html", context)


@login_required
@role_required("buyer")
@approval_required
def buyer_dashboard(request):
	recent_views = ProductView.objects.filter(buyer=request.user).select_related("listing", "listing__farmer")[:6]
	recent_inquiries = Inquiry.objects.filter(buyer=request.user).select_related("listing", "farmer")[:8]

	viewed_categories = list(ProductView.objects.filter(buyer=request.user).values_list("listing__category", flat=True))
	recommended = ProduceListing.objects.filter(
		is_active=True,
		quantity_available__gt=0,
		status=ProduceListing.ListingStatus.AVAILABLE,
	).select_related("farmer")

	if viewed_categories:
		recommended = recommended.filter(category__in=viewed_categories)

	context = {
		"inquiries_sent": Inquiry.objects.filter(buyer=request.user).count(),
		"recent_views_count": recent_views.count(),
		"recent_views": recent_views,
		"recent_inquiries": recent_inquiries,
		"recommended_listings": recommended[:8],
	}
	return render(request, "dashboard/buyer_overview.html", context)


@login_required
def admin_dashboard(request):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	context = {
		"total_users": User.objects.count(),
		"pending_users": User.objects.filter(verification_status=User.VerificationStatus.PENDING).count(),
		"total_farmers": User.objects.filter(role=User.Roles.FARMER).count(),
		"total_buyers": User.objects.filter(role=User.Roles.BUYER).count(),
		"total_listings": ProduceListing.objects.count(),
		"total_inquiries": Inquiry.objects.count(),
		"total_price_records": PriceData.objects.count(),
		"recent_users": User.objects.order_by("-date_joined")[:8],
		"recent_listings": ProduceListing.objects.select_related("farmer")[:8],
		"recent_inquiries": Inquiry.objects.select_related("listing", "buyer", "farmer")[:8],
		"price_summary": compute_price_summary(),
	}
	return render(request, "dashboard/admin_overview.html", context)


@login_required
def admin_manage_users(request):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	query = request.GET.get("q", "").strip()
	role = request.GET.get("role", "").strip()
	verification = request.GET.get("verification", "").strip()
	location = request.GET.get("location", "").strip()
	date_from = _parse_date(request.GET.get("date_from", "").strip())
	date_to = _parse_date(request.GET.get("date_to", "").strip())
	sort = request.GET.get("sort", "newest").strip() or "newest"

	users_qs = User.objects.all()
	if query:
		users_qs = users_qs.filter(
			Q(first_name__icontains=query)
			| Q(last_name__icontains=query)
			| Q(username__icontains=query)
			| Q(email__icontains=query)
			| Q(phone_number__icontains=query)
		)
	if role:
		users_qs = users_qs.filter(role=role)
	if verification:
		users_qs = users_qs.filter(verification_status=verification)
	if location:
		users_qs = users_qs.filter(location__icontains=location)
	if date_from:
		users_qs = users_qs.filter(date_joined__date__gte=date_from)
	if date_to:
		users_qs = users_qs.filter(date_joined__date__lte=date_to)

	if sort == "oldest":
		users_qs = users_qs.order_by("date_joined")
	elif sort == "role":
		users_qs = users_qs.order_by("role", "-date_joined")
	elif sort == "status":
		users_qs = users_qs.order_by("verification_status", "-date_joined")
	else:
		users_qs = users_qs.order_by("-date_joined")

	if request.GET.get("export") == "csv":
		return _export_csv(
			"users_export.csv",
			["Full Name", "Username", "Email", "Phone", "Location", "Role", "Verification", "Date Joined"],
			[
				[
					user.full_name,
					user.username,
					user.email,
					user.phone_number,
					user.location,
					user.get_role_display(),
					user.get_verification_status_display(),
					user.date_joined.strftime("%Y-%m-%d"),
				]
				for user in users_qs
			],
		)

	users_page = _paginate(request, users_qs, per_page=12)
	return render(
		request,
		"dashboard/admin_manage_users.html",
		{
			"users": users_page,
			"query": query,
			"role": role,
			"verification": verification,
			"location": location,
			"date_from": request.GET.get("date_from", ""),
			"date_to": request.GET.get("date_to", ""),
			"sort": sort,
			"role_choices": User.Roles.choices,
			"verification_choices": User.VerificationStatus.choices,
		},
	)


@login_required
def admin_pending_verifications(request):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	pending_users = User.objects.filter(verification_status=User.VerificationStatus.PENDING).order_by("date_joined")
	return render(request, "dashboard/admin_pending_verifications.html", {"pending_users": pending_users})


@login_required
def admin_manage_products(request):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	query = request.GET.get("q", "").strip()
	category = request.GET.get("category", "").strip()
	farmer_id = request.GET.get("farmer", "").strip()
	location = request.GET.get("location", "").strip()
	status = request.GET.get("status", "").strip()
	featured = request.GET.get("featured", "").strip()
	date_from = _parse_date(request.GET.get("date_from", "").strip())
	date_to = _parse_date(request.GET.get("date_to", "").strip())
	min_price = _parse_decimal(request.GET.get("min_price", "").strip())
	max_price = _parse_decimal(request.GET.get("max_price", "").strip())
	sort = request.GET.get("sort", "newest").strip() or "newest"

	listings_qs = ProduceListing.objects.select_related("farmer").prefetch_related("images")
	if query:
		listings_qs = listings_qs.filter(Q(title__icontains=query) | Q(description__icontains=query))
	if category:
		listings_qs = listings_qs.filter(category=category)
	if farmer_id.isdigit():
		listings_qs = listings_qs.filter(farmer_id=int(farmer_id))
	if location:
		listings_qs = listings_qs.filter(location__icontains=location)
	if status:
		listings_qs = listings_qs.filter(status=status)
	if featured == "yes":
		listings_qs = listings_qs.filter(is_featured=True)
	elif featured == "no":
		listings_qs = listings_qs.filter(is_featured=False)
	if date_from:
		listings_qs = listings_qs.filter(created_at__date__gte=date_from)
	if date_to:
		listings_qs = listings_qs.filter(created_at__date__lte=date_to)
	if min_price is not None:
		listings_qs = listings_qs.filter(price_per_unit__gte=min_price)
	if max_price is not None:
		listings_qs = listings_qs.filter(price_per_unit__lte=max_price)

	if sort == "oldest":
		listings_qs = listings_qs.order_by("created_at")
	elif sort == "highest_price":
		listings_qs = listings_qs.order_by("-price_per_unit")
	elif sort == "lowest_price":
		listings_qs = listings_qs.order_by("price_per_unit")
	elif sort == "status":
		listings_qs = listings_qs.order_by("status", "-created_at")
	else:
		listings_qs = listings_qs.order_by("-is_featured", "-created_at")

	if request.GET.get("export") == "csv":
		return _export_csv(
			"products_export.csv",
			["Product", "Farmer", "Category", "Location", "Status", "Featured", "Price", "Quantity", "Created"],
			[
				[
					listing.title,
					listing.farmer.full_name,
					listing.get_category_display(),
					listing.location,
					listing.get_status_display(),
					"Yes" if listing.is_featured else "No",
					str(listing.price_per_unit),
					str(listing.quantity_available),
					listing.created_at.strftime("%Y-%m-%d"),
				]
				for listing in listings_qs
			],
		)

	listings_page = _paginate(request, listings_qs, per_page=12)
	return render(
		request,
		"dashboard/admin_manage_products.html",
		{
			"listings": listings_page,
			"query": query,
			"category": category,
			"farmer": farmer_id,
			"location": location,
			"status": status,
			"featured": featured,
			"date_from": request.GET.get("date_from", ""),
			"date_to": request.GET.get("date_to", ""),
			"min_price": request.GET.get("min_price", ""),
			"max_price": request.GET.get("max_price", ""),
			"sort": sort,
			"category_choices": ProduceListing.Category.choices,
			"status_choices": ProduceListing.ListingStatus.choices,
			"farmers": User.objects.filter(role=User.Roles.FARMER).order_by("first_name", "username"),
		},
	)


@login_required
def admin_delete_product(request, pk):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	listing = get_object_or_404(ProduceListing, pk=pk)
	if request.method == "POST":
		listing.delete()
		messages.success(request, "Listing removed.")
	return redirect("dashboard:admin_manage_products")


@login_required
def admin_toggle_product(request, pk):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	listing = get_object_or_404(ProduceListing, pk=pk)
	if request.method == "POST":
		listing.is_active = not listing.is_active
		listing.save(update_fields=["is_active", "updated_at"])
		messages.success(request, f"{listing.title} updated.")
	return redirect("dashboard:admin_manage_products")


@login_required
def admin_toggle_featured_product(request, pk):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	listing = get_object_or_404(ProduceListing, pk=pk)
	if request.method == "POST":
		listing.is_featured = not listing.is_featured
		if listing.is_featured:
			listing.featured_at = timezone.now()
			listing.feature_requested = False
		else:
			listing.featured_at = None
		listing.save(update_fields=["is_featured", "feature_requested", "featured_at", "updated_at"])
		state = "featured" if listing.is_featured else "removed from featured"
		messages.success(request, f"{listing.title} {state} successfully.")
	return redirect("dashboard:admin_manage_products")


@login_required
def admin_manage_categories(request):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	categories = ProductCategory.objects.order_by("name")
	form = ProductCategoryForm()
	if request.method == "POST":
		form = ProductCategoryForm(request.POST)
		if form.is_valid():
			form.save()
			messages.success(request, "Category saved.")
			return redirect("dashboard:admin_manage_categories")
	return render(request, "dashboard/admin_manage_categories.html", {"categories": categories, "form": form})


@login_required
def admin_edit_category(request, pk):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	category = get_object_or_404(ProductCategory, pk=pk)
	form = ProductCategoryForm(instance=category)
	if request.method == "POST":
		form = ProductCategoryForm(request.POST, instance=category)
		if form.is_valid():
			form.save()
			messages.success(request, "Category updated.")
			return redirect("dashboard:admin_manage_categories")
	return render(request, "dashboard/admin_category_form.html", {"form": form, "category": category})


@login_required
def admin_delete_category(request, pk):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	category = get_object_or_404(ProductCategory, pk=pk)
	if request.method == "POST":
		category.delete()
		messages.success(request, "Category deleted.")
	return redirect("dashboard:admin_manage_categories")


@login_required
def admin_manage_price_data(request):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	query = request.GET.get("q", "").strip()
	category = request.GET.get("category", "").strip()
	market_location = request.GET.get("market_location", "").strip()
	date_from = _parse_date(request.GET.get("date_from", "").strip())
	date_to = _parse_date(request.GET.get("date_to", "").strip())
	min_price = _parse_decimal(request.GET.get("min_price", "").strip())
	max_price = _parse_decimal(request.GET.get("max_price", "").strip())
	avg_min = _parse_decimal(request.GET.get("avg_min", "").strip())
	avg_max = _parse_decimal(request.GET.get("avg_max", "").strip())
	sort = request.GET.get("sort", "newest").strip() or "newest"

	records_qs = PriceData.objects.all()
	if query:
		records_qs = records_qs.filter(product_name__icontains=query)
	if category:
		records_qs = records_qs.filter(category__icontains=category)
	if market_location:
		records_qs = records_qs.filter(market_location__icontains=market_location)
	if date_from:
		records_qs = records_qs.filter(date_recorded__gte=date_from)
	if date_to:
		records_qs = records_qs.filter(date_recorded__lte=date_to)
	if min_price is not None:
		records_qs = records_qs.filter(minimum_price__gte=min_price)
	if max_price is not None:
		records_qs = records_qs.filter(maximum_price__lte=max_price)
	if avg_min is not None:
		records_qs = records_qs.filter(average_price__gte=avg_min)
	if avg_max is not None:
		records_qs = records_qs.filter(average_price__lte=avg_max)

	if sort == "oldest":
		records_qs = records_qs.order_by("date_recorded")
	elif sort == "highest_price":
		records_qs = records_qs.order_by("-average_price", "-date_recorded")
	elif sort == "lowest_price":
		records_qs = records_qs.order_by("average_price", "-date_recorded")
	else:
		records_qs = records_qs.order_by("-date_recorded")

	if request.GET.get("export") == "csv":
		return _export_csv(
			"price_data_export.csv",
			["Product", "Category", "Market", "Date", "Average", "Minimum", "Maximum"],
			[
				[
					record.product_name,
					record.category,
					record.market_location,
					record.date_recorded.strftime("%Y-%m-%d"),
					str(record.average_price),
					str(record.minimum_price),
					str(record.maximum_price),
				]
				for record in records_qs
			],
		)

	records = _paginate(request, records_qs, per_page=12)
	form = PriceDataForm()
	if request.method == "POST":
		form = PriceDataForm(request.POST)
		if form.is_valid():
			form.save()
			messages.success(request, "Price data saved.")
			return redirect("dashboard:admin_manage_price_data")
	return render(
		request,
		"dashboard/admin_manage_price_data.html",
		{
			"records": records,
			"form": form,
			"query": query,
			"category": category,
			"market_location": market_location,
			"date_from": request.GET.get("date_from", ""),
			"date_to": request.GET.get("date_to", ""),
			"min_price": request.GET.get("min_price", ""),
			"max_price": request.GET.get("max_price", ""),
			"avg_min": request.GET.get("avg_min", ""),
			"avg_max": request.GET.get("avg_max", ""),
			"sort": sort,
		},
	)


@login_required
def admin_edit_price_data(request, pk):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	record = get_object_or_404(PriceData, pk=pk)
	form = PriceDataForm(instance=record)
	if request.method == "POST":
		form = PriceDataForm(request.POST, instance=record)
		if form.is_valid():
			form.save()
			messages.success(request, "Price data updated.")
			return redirect("dashboard:admin_manage_price_data")
	return render(
		request,
		"dashboard/admin_manage_price_data.html",
		{"records": _paginate(request, PriceData.objects.order_by("-date_recorded"), per_page=12), "form": form, "editing_record": record},
	)


@login_required
def admin_delete_price_data(request, pk):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	record = get_object_or_404(PriceData, pk=pk)
	if request.method == "POST":
		record.delete()
		messages.success(request, "Price data deleted.")
	return redirect("dashboard:admin_manage_price_data")


@login_required
def admin_manage_inquiries(request):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	inquiries = Inquiry.objects.select_related("listing", "buyer", "farmer").order_by("-created_at")
	return render(request, "dashboard/admin_manage_inquiries.html", {"inquiries": inquiries})


@login_required
def admin_reports(request):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	intelligence_report = build_admin_price_intelligence_report()
	listings = ProduceListing.objects.count()
	users = User.objects.count()
	price_records = PriceData.objects.count()
	inquiries = Inquiry.objects.count()
	active_listings = ProduceListing.objects.filter(is_active=True).count()
	revenue_proxy = ProduceListing.objects.aggregate(total=Sum("price_per_unit"))["total"] or 0
	return render(
		request,
		"dashboard/admin_reports.html",
		{
			"listings": listings,
			"users": users,
			"price_records": price_records,
			"inquiries": inquiries,
			"active_listings": active_listings,
			"revenue_proxy": revenue_proxy,
			"status_counts": intelligence_report["status_counts"],
			"category_average_suggestions": intelligence_report["category_average_suggestions"],
			"trend_series": intelligence_report["trend_series"],
			"location_high": intelligence_report["location_high"],
			"location_low": intelligence_report["location_low"],
			"products_no_data": intelligence_report["products_no_data"],
		},
	)
