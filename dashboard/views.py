from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import models
from django.db.models import Avg, Count, Sum, Q, F, Value
from django.db.models.functions import TruncDate, Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import approval_required, role_required
from accounts.models import User
from dashboard.utils import build_selected_filters, export_csv, export_excel, paginate, parse_date, parse_decimal
from inquiries.models import Inquiry
from marketplace.forms import ProductCategoryForm
from marketplace.models import ProduceListing, ProductCategory, ProductView
from pricing.forms import PriceDataForm
from pricing.models import AIInferenceLog, PriceData
from pricing.services import compute_price_summary, get_price_intelligence_for_product, get_suggested_price_range


def _choice_label(choices, value):
	return dict(choices).get(value, value)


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
	
	# Get filter parameters
	query = request.GET.get("q", "").strip()
	role = request.GET.get("role", "").strip()
	verification = request.GET.get("verification", "").strip()
	location = request.GET.get("location", "").strip()
	date_from = parse_date(request.GET.get("date_from", "").strip())
	date_to = parse_date(request.GET.get("date_to", "").strip())
	sort = request.GET.get("sort", "newest").strip() or "newest"

	# Build queryset with filters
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

	# Apply sorting
	if sort == "oldest":
		users_qs = users_qs.order_by("date_joined")
	elif sort == "name_asc":
		users_qs = users_qs.order_by("first_name", "last_name")
	elif sort == "name_desc":
		users_qs = users_qs.order_by("-first_name", "-last_name")
	elif sort == "role":
		users_qs = users_qs.order_by("role", "-date_joined")
	elif sort == "status":
		users_qs = users_qs.order_by("verification_status", "-date_joined")
	else:
		users_qs = users_qs.order_by("-date_joined")

	# Export functionality
	if request.GET.get("export") == "csv":
		# Respect current filters in export
		return export_csv(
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

	# Pagination
	users_page = paginate(request, users_qs, per_page=15)
	total_count = users_qs.count()
	selected_filters = build_selected_filters(
		[
			("Search", query),
			("Role", _choice_label(User.Roles.choices, role) if role else ""),
			("Verification", _choice_label(User.VerificationStatus.choices, verification) if verification else ""),
			("Location", location),
			("From", request.GET.get("date_from", "")),
			("To", request.GET.get("date_to", "")),
			("Sort", sort.replace("_", " ").title() if sort else ""),
		]
	)
	
	return render(
		request,
		"dashboard/admin_manage_users.html",
		{
			"users": users_page,
			"total_count": total_count,
			"query": query,
			"role": role,
			"verification": verification,
			"location": location,
			"date_from": request.GET.get("date_from", ""),
			"date_to": request.GET.get("date_to", ""),
			"sort": sort,
			"selected_filters": selected_filters,
			"filter_count": len(selected_filters),
			"role_choices": User.Roles.choices,
			"verification_choices": User.VerificationStatus.choices,
		},
	)


@login_required
def admin_pending_verifications(request):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")

	# Get filter parameters
	name_query = request.GET.get("name", "").strip()
	email_query = request.GET.get("email", "").strip()
	phone_query = request.GET.get("phone", "").strip()
	role = request.GET.get("role", "").strip()
	verification = request.GET.get("verification", "").strip()
	location = request.GET.get("location", "").strip()
	date_from = parse_date(request.GET.get("date_from", "").strip())
	date_to = parse_date(request.GET.get("date_to", "").strip())
	sort = request.GET.get("sort", "newest").strip() or "newest"

	# Build queryset with filters - show all users not just pending
	users_qs = User.objects.all()

	if name_query:
		users_qs = users_qs.filter(
			Q(first_name__icontains=name_query)
			| Q(last_name__icontains=name_query)
			| Q(username__icontains=name_query)
		)
	if email_query:
		users_qs = users_qs.filter(email__icontains=email_query)
	if phone_query:
		users_qs = users_qs.filter(phone_number__icontains=phone_query)
	if role:
		users_qs = users_qs.filter(role=role)
	if verification:
		users_qs = users_qs.filter(verification_status=verification)
	elif not verification and not name_query and not email_query and not phone_query and not role and not location and not date_from and not date_to:
		# Default: show pending only if no filters applied
		users_qs = users_qs.filter(verification_status=User.VerificationStatus.PENDING)
	if location:
		users_qs = users_qs.filter(location__icontains=location)
	if date_from:
		users_qs = users_qs.filter(date_joined__date__gte=date_from)
	if date_to:
		users_qs = users_qs.filter(date_joined__date__lte=date_to)

	# Apply sorting
	if sort == "oldest":
		users_qs = users_qs.order_by("date_joined")
	elif sort == "name_asc":
		users_qs = users_qs.order_by("first_name", "last_name")
	elif sort == "name_desc":
		users_qs = users_qs.order_by("-first_name", "-last_name")
	elif sort == "role":
		users_qs = users_qs.order_by("role", "-date_joined")
	elif sort == "status":
		users_qs = users_qs.order_by("verification_status", "-date_joined")
	else:
		users_qs = users_qs.order_by("-date_joined")

	# Export functionality
	if request.GET.get("export") == "csv":
		return export_csv(
			"pending_verifications_export.csv",
			["Full Name", "Email", "Phone", "Role", "Location", "Verification Status", "Date Joined"],
			[
				[
					user.full_name,
					user.email,
					user.phone_number,
					user.get_role_display(),
					user.location or "-",
					user.get_verification_status_display(),
					user.date_joined.strftime("%Y-%m-%d"),
				]
				for user in users_qs
			],
		)

	# Pagination
	users_page = paginate(request, users_qs, per_page=15)
	total_count = users_qs.count()
	selected_filters = build_selected_filters(
		[
			("Name", name_query),
			("Email", email_query),
			("Phone", phone_query),
			("Role", _choice_label(User.Roles.choices, role) if role else ""),
			("Verification", _choice_label(User.VerificationStatus.choices, verification) if verification else ""),
			("Location", location),
			("Registered From", request.GET.get("date_from", "")),
			("Registered To", request.GET.get("date_to", "")),
			("Sort", sort.replace("_", " ").title()),
		]
	)

	return render(
		request,
		"dashboard/admin_pending_verifications.html",
		{
			"users": users_page,
			"total_count": total_count,
			"name_query": name_query,
			"email_query": email_query,
			"phone_query": phone_query,
			"role": role,
			"verification": verification,
			"location": location,
			"date_from": request.GET.get("date_from", ""),
			"date_to": request.GET.get("date_to", ""),
			"sort": sort,
			"selected_filters": selected_filters,
			"filter_count": len(selected_filters),
			"role_choices": User.Roles.choices,
			"verification_choices": User.VerificationStatus.choices,
		},
	)


@login_required
def admin_manage_products(request):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")
	
	# Get filter parameters
	query = request.GET.get("q", "").strip()
	category = request.GET.get("category", "").strip()
	farmer_id = request.GET.get("farmer", "").strip()
	location = request.GET.get("location", "").strip()
	status = request.GET.get("status", "").strip()
	featured = request.GET.get("featured", "").strip()
	date_from = parse_date(request.GET.get("date_from", "").strip())
	date_to = parse_date(request.GET.get("date_to", "").strip())
	min_price = parse_decimal(request.GET.get("min_price", "").strip())
	max_price = parse_decimal(request.GET.get("max_price", "").strip())
	sort = request.GET.get("sort", "newest").strip() or "newest"

	# Build queryset with filters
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

	# Apply sorting
	if sort == "oldest":
		listings_qs = listings_qs.order_by("created_at")
	elif sort == "name_asc":
		listings_qs = listings_qs.order_by("title")
	elif sort == "name_desc":
		listings_qs = listings_qs.order_by("-title")
	elif sort == "highest_price":
		listings_qs = listings_qs.order_by("-price_per_unit")
	elif sort == "lowest_price":
		listings_qs = listings_qs.order_by("price_per_unit")
	elif sort == "status":
		listings_qs = listings_qs.order_by("status", "-created_at")
	else:
		listings_qs = listings_qs.order_by("-is_featured", "-created_at")

	# Export functionality - respects current filters
	if request.GET.get("export") == "csv":
		return export_csv(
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

	# Pagination
	listings_page = paginate(request, listings_qs, per_page=15)
	total_count = listings_qs.count()
	listing_rows = []
	for listing in listings_page.object_list:
		listing_rows.append(
			{
				"listing": listing,
				"cover_image": listing.cover_image,
				"suggestion": get_suggested_price_range(listing.title),
			}
		)
	selected_filters = build_selected_filters(
		[
			("Search", query),
			("Farmer", User.objects.filter(pk=farmer_id).values_list("username", flat=True).first() if farmer_id.isdigit() else ""),
			("Category", _choice_label(ProduceListing.Category.choices, category) if category else ""),
			("Status", _choice_label(ProduceListing.ListingStatus.choices, status) if status else ""),
			("Featured", featured.title() if featured else ""),
			("Location", location),
			("Listed From", request.GET.get("date_from", "")),
			("Listed To", request.GET.get("date_to", "")),
			("Min Price", request.GET.get("min_price", "")),
			("Max Price", request.GET.get("max_price", "")),
			("Sort", sort.replace("_", " ").title()),
		]
	)
	
	return render(
		request,
		"dashboard/admin_manage_products.html",
		{
			"listings": listings_page,
			"listing_rows": listing_rows,
			"total_count": total_count,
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
			"selected_filters": selected_filters,
			"filter_count": len(selected_filters),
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

	# Get filter parameters
	query = request.GET.get("q", "").strip()
	date_from = parse_date(request.GET.get("date_from", "").strip())
	date_to = parse_date(request.GET.get("date_to", "").strip())
	sort = request.GET.get("sort", "newest").strip() or "newest"

	# Build queryset with filters
	categories_qs = ProductCategory.objects.all()
	
	if query:
		categories_qs = categories_qs.filter(Q(name__icontains=query) | Q(slug__icontains=query))
	if date_from:
		categories_qs = categories_qs.filter(created_at__date__gte=date_from)
	if date_to:
		categories_qs = categories_qs.filter(created_at__date__lte=date_to)

	# Apply sorting
	if sort == "oldest":
		categories_qs = categories_qs.order_by("created_at")
	elif sort == "name_asc":
		categories_qs = categories_qs.order_by("name")
	elif sort == "name_desc":
		categories_qs = categories_qs.order_by("-name")
	else:
		categories_qs = categories_qs.order_by("-created_at")

	# Export functionality
	if request.GET.get("export") == "csv":
		return export_csv(
			"categories_export.csv",
			["Name", "Slug", "Active", "Products", "Created"],
			[
				[
					cat.name,
					cat.slug,
					"Yes" if cat.is_active else "No",
					str(cat.product_count),
					cat.created_at.strftime("%Y-%m-%d"),
				]
				for cat in categories_qs
			],
		)

	# Pagination
	categories_page = paginate(request, categories_qs, per_page=15)
	total_count = categories_qs.count()
	selected_filters = build_selected_filters(
		[
			("Search", query),
			("Created From", request.GET.get("date_from", "")),
			("Created To", request.GET.get("date_to", "")),
			("Sort", sort.replace("_", " ").title()),
		]
	)

	form = ProductCategoryForm()
	if request.method == "POST":
		form = ProductCategoryForm(request.POST)
		if form.is_valid():
			form.save()
			messages.success(request, "Category saved.")
			return redirect("dashboard:admin_manage_categories")

	return render(
		request,
		"dashboard/admin_manage_categories.html",
		{
			"categories": categories_page,
			"total_count": total_count,
			"query": query,
			"date_from": request.GET.get("date_from", ""),
			"date_to": request.GET.get("date_to", ""),
			"sort": sort,
			"selected_filters": selected_filters,
			"filter_count": len(selected_filters),
			"form": form,
		},
	)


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
	date_from = parse_date(request.GET.get("date_from", "").strip())
	date_to = parse_date(request.GET.get("date_to", "").strip())
	min_price = parse_decimal(request.GET.get("min_price", "").strip())
	max_price = parse_decimal(request.GET.get("max_price", "").strip())
	avg_min = parse_decimal(request.GET.get("avg_min", "").strip())
	avg_max = parse_decimal(request.GET.get("avg_max", "").strip())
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
		return export_csv(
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

	records = paginate(request, records_qs, per_page=12)
	total_count = records_qs.count()
	selected_filters = build_selected_filters(
		[
			("Product", query),
			("Category", category),
			("Market", market_location),
			("Recorded From", request.GET.get("date_from", "")),
			("Recorded To", request.GET.get("date_to", "")),
			("Min Price", request.GET.get("min_price", "")),
			("Max Price", request.GET.get("max_price", "")),
			("Avg Min", request.GET.get("avg_min", "")),
			("Avg Max", request.GET.get("avg_max", "")),
			("Sort", sort.replace("_", " ").title()),
		]
	)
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
			"total_count": total_count,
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
			"selected_filters": selected_filters,
			"filter_count": len(selected_filters),
			"category_choices": PriceData.objects.values_list("category", flat=True).distinct().order_by("category"),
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
		{"records": paginate(request, PriceData.objects.order_by("-date_recorded"), per_page=12), "form": form, "editing_record": record},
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

	# Get filter parameters
	query = request.GET.get("q", "").strip()
	farmer_id = request.GET.get("farmer", "").strip()
	buyer_id = request.GET.get("buyer", "").strip()
	product_id = request.GET.get("product", "").strip()
	status = request.GET.get("status", "").strip()
	date_from = parse_date(request.GET.get("date_from", "").strip())
	date_to = parse_date(request.GET.get("date_to", "").strip())
	sort = request.GET.get("sort", "newest").strip() or "newest"

	# Build queryset with filters
	inquiries_qs = Inquiry.objects.select_related("listing", "buyer", "farmer", "listing__farmer")

	if query:
		inquiries_qs = inquiries_qs.filter(
			Q(farmer__first_name__icontains=query)
			| Q(farmer__last_name__icontains=query)
			| Q(buyer__first_name__icontains=query)
			| Q(buyer__last_name__icontains=query)
			| Q(listing__title__icontains=query)
			| Q(message__icontains=query)
		)
	if farmer_id.isdigit():
		inquiries_qs = inquiries_qs.filter(farmer_id=int(farmer_id))
	if buyer_id.isdigit():
		inquiries_qs = inquiries_qs.filter(buyer_id=int(buyer_id))
	if product_id.isdigit():
		inquiries_qs = inquiries_qs.filter(listing_id=int(product_id))
	if status:
		inquiries_qs = inquiries_qs.filter(status=status)
	if date_from:
		inquiries_qs = inquiries_qs.filter(created_at__date__gte=date_from)
	if date_to:
		inquiries_qs = inquiries_qs.filter(created_at__date__lte=date_to)

	# Apply sorting
	if sort == "oldest":
		inquiries_qs = inquiries_qs.order_by("created_at")
	elif sort == "status":
		inquiries_qs = inquiries_qs.order_by("status", "-created_at")
	elif sort == "product":
		inquiries_qs = inquiries_qs.order_by("listing__title", "-created_at")
	else:
		inquiries_qs = inquiries_qs.order_by("-created_at")

	# Export functionality
	if request.GET.get("export") == "csv":
		return export_csv(
			"inquiries_export.csv",
			["Product", "Buyer", "Farmer", "Quantity", "Status", "Date"],
			[
				[
					inquiry.listing.title,
					inquiry.buyer.full_name,
					inquiry.farmer.full_name,
					str(inquiry.quantity_interested),
					inquiry.get_status_display(),
					inquiry.created_at.strftime("%Y-%m-%d"),
				]
				for inquiry in inquiries_qs
			],
		)

	# Pagination
	inquiries_page = paginate(request, inquiries_qs, per_page=15)
	total_count = inquiries_qs.count()
	selected_filters = build_selected_filters(
		[
			("Search", query),
			("Buyer", User.objects.filter(pk=buyer_id).values_list("username", flat=True).first() if buyer_id.isdigit() else ""),
			("Farmer", User.objects.filter(pk=farmer_id).values_list("username", flat=True).first() if farmer_id.isdigit() else ""),
			("Product", ProduceListing.objects.filter(pk=product_id).values_list("title", flat=True).first() if product_id.isdigit() else ""),
			("Status", _choice_label(Inquiry.Status.choices, status) if status else ""),
			("Date From", request.GET.get("date_from", "")),
			("Date To", request.GET.get("date_to", "")),
			("Sort", sort.replace("_", " ").title()),
		]
	)

	return render(
		request,
		"dashboard/admin_manage_inquiries.html",
		{
			"inquiries": inquiries_page,
			"total_count": total_count,
			"query": query,
			"farmer": farmer_id,
			"buyer": buyer_id,
			"product": product_id,
			"status": status,
			"date_from": request.GET.get("date_from", ""),
			"date_to": request.GET.get("date_to", ""),
			"sort": sort,
			"selected_filters": selected_filters,
			"filter_count": len(selected_filters),
			"status_choices": Inquiry.Status.choices,
			"farmers": User.objects.filter(role=User.Roles.FARMER).order_by("first_name", "username"),
			"buyers": User.objects.filter(role=User.Roles.BUYER).order_by("first_name", "username"),
			"products": ProduceListing.objects.order_by("title"),
		},
	)


@login_required
def admin_reports(request):
	if not (request.user.is_staff or request.user.is_superuser):
		return redirect("accounts:access_denied")

	# Get filter parameters
	date_from = parse_date(request.GET.get("date_from", "").strip())
	date_to = parse_date(request.GET.get("date_to", "").strip())
	category_filter = request.GET.get("category", "").strip()
	location_filter = request.GET.get("location", "").strip()
	product_status = request.GET.get("product_status", "").strip()
	verification_status = request.GET.get("verification_status", "").strip()
	inquiry_status = request.GET.get("inquiry_status", "").strip()
	farmer_id = request.GET.get("farmer", "").strip()
	buyer_id = request.GET.get("buyer", "").strip()
	product_id = request.GET.get("product", "").strip()

	# Base querysets
	users_qs = User.objects.all()
	listings_qs = ProduceListing.objects.select_related("farmer")
	inquiries_qs = Inquiry.objects.select_related("listing", "buyer", "farmer")
	price_qs = PriceData.objects.all()
	ai_logs_qs = AIInferenceLog.objects.select_related("listing", "listing__farmer")
	views_qs = ProductView.objects.select_related("listing")
	selected_product = None

	if date_from:
		users_qs = users_qs.filter(date_joined__date__gte=date_from)
		listings_qs = listings_qs.filter(created_at__date__gte=date_from)
		inquiries_qs = inquiries_qs.filter(created_at__date__gte=date_from)
		price_qs = price_qs.filter(date_recorded__gte=date_from)
		ai_logs_qs = ai_logs_qs.filter(generated_at__date__gte=date_from)
		views_qs = views_qs.filter(last_viewed_at__date__gte=date_from)
	if date_to:
		users_qs = users_qs.filter(date_joined__date__lte=date_to)
		listings_qs = listings_qs.filter(created_at__date__lte=date_to)
		inquiries_qs = inquiries_qs.filter(created_at__date__lte=date_to)
		price_qs = price_qs.filter(date_recorded__lte=date_to)
		ai_logs_qs = ai_logs_qs.filter(generated_at__date__lte=date_to)
		views_qs = views_qs.filter(last_viewed_at__date__lte=date_to)

	# Apply user filters
	if verification_status:
		users_qs = users_qs.filter(verification_status=verification_status)
	if farmer_id.isdigit():
		listings_qs = listings_qs.filter(farmer_id=int(farmer_id))
		inquiries_qs = inquiries_qs.filter(farmer_id=int(farmer_id))
		ai_logs_qs = ai_logs_qs.filter(listing__farmer_id=int(farmer_id))
	if buyer_id.isdigit():
		inquiries_qs = inquiries_qs.filter(buyer_id=int(buyer_id))
	if product_id.isdigit():
		selected_product = ProduceListing.objects.filter(pk=int(product_id)).first()
		listings_qs = listings_qs.filter(pk=int(product_id))
		inquiries_qs = inquiries_qs.filter(listing_id=int(product_id))
		ai_logs_qs = ai_logs_qs.filter(listing_id=int(product_id))
		views_qs = views_qs.filter(listing_id=int(product_id))
		if selected_product:
			price_qs = price_qs.filter(product_name__icontains=selected_product.title)

	# Apply listing filters
	if category_filter:
		listings_qs = listings_qs.filter(category=category_filter)
		inquiries_qs = inquiries_qs.filter(listing__category=category_filter)
		price_qs = price_qs.filter(category__icontains=_choice_label(ProduceListing.Category.choices, category_filter))
	if location_filter:
		users_qs = users_qs.filter(location__icontains=location_filter)
		listings_qs = listings_qs.filter(location__icontains=location_filter)
		inquiries_qs = inquiries_qs.filter(listing__location__icontains=location_filter)
		price_qs = price_qs.filter(market_location__icontains=location_filter)
	if product_status:
		listings_qs = listings_qs.filter(status=product_status)
		inquiries_qs = inquiries_qs.filter(listing__status=product_status)

	# Apply inquiry filters
	if inquiry_status:
		inquiries_qs = inquiries_qs.filter(status=inquiry_status)

	# Summary cards
	total_users = users_qs.count()
	farmers = users_qs.filter(role=User.Roles.FARMER).count()
	buyers = users_qs.filter(role=User.Roles.BUYER).count()
	approved_users = users_qs.filter(verification_status=User.VerificationStatus.APPROVED).count()
	pending_users = users_qs.filter(verification_status=User.VerificationStatus.PENDING).count()

	total_products = listings_qs.count()
	featured_products = listings_qs.filter(is_featured=True).count()
	total_categories = listings_qs.values("category").distinct().count()

	total_inquiries = inquiries_qs.count()
	ai_suggestions_generated = ai_logs_qs.count()

	revenue_proxy = listings_qs.aggregate(total=Sum("price_per_unit"))["total"] or 0

	# Users by role breakdown
	role_counts = list(users_qs.values("role").annotate(total=Count("id")).order_by("role"))

	# Verification status breakdown
	verification_counts = list(
		users_qs.values("verification_status").annotate(total=Count("id")).order_by("verification_status")
	)

	# Products by category
	category_counts = list(
		listings_qs.values("category")
		.annotate(total=Count("id"))
		.order_by("-total")[:10]
	)

	# Products by location
	location_counts = list(
		listings_qs.filter(location__isnull=False)
		.values("location")
		.annotate(total=Count("id"))
		.order_by("-total")[:10]
	)

	# Inquiries over time
	inquiry_trend = list(
		inquiries_qs.annotate(day=TruncDate("created_at"))
		.values("day")
		.annotate(total=Count("id"))
		.order_by("day")[:12]
	)

	# Listings over time
	listing_trend = list(
		listings_qs.annotate(day=TruncDate("created_at"))
		.values("day")
		.annotate(total=Count("id"))
		.order_by("day")[:12]
	)

	ai_trend = list(
		ai_logs_qs.annotate(day=TruncDate("generated_at"))
		.values("day")
		.annotate(total=Count("id"))
		.order_by("day")[:12]
	)

	average_prices_by_category = list(
		price_qs.values("category")
		.annotate(average_price=Avg("average_price"))
		.order_by("-average_price")[:10]
	)

	price_status_counts = {"below_market": 0, "within_market": 0, "above_market": 0, "no_data": 0}
	for listing in listings_qs[:100]:
		intelligence = get_price_intelligence_for_product(listing, persist=True)
		status_code = intelligence.get("status", {}).get("code", "no_data")
		if status_code in price_status_counts:
			price_status_counts[status_code] += 1

	most_active_farmers = list(
		inquiries_qs.values("farmer__username", "farmer__first_name", "farmer__last_name")
		.annotate(total=Count("id"))
		.order_by("-total")[:8]
	)
	most_active_buyers = list(
		inquiries_qs.values("buyer__username", "buyer__first_name", "buyer__last_name")
		.annotate(total=Count("id"))
		.order_by("-total")[:8]
	)
	most_viewed_products = list(
		views_qs.values("listing__title")
		.annotate(total=Count("id"))
		.order_by("-total")[:8]
	)
	most_inquired_products = list(
		inquiries_qs.values("listing__title")
		.annotate(total=Count("id"))
		.order_by("-total")[:8]
	)
	selected_filters = build_selected_filters(
		[
			("Date From", request.GET.get("date_from", "")),
			("Date To", request.GET.get("date_to", "")),
			("Farmer", User.objects.filter(pk=farmer_id).values_list("username", flat=True).first() if farmer_id.isdigit() else ""),
			("Buyer", User.objects.filter(pk=buyer_id).values_list("username", flat=True).first() if buyer_id.isdigit() else ""),
			("Product", selected_product.title if selected_product else ""),
			("Category", _choice_label(ProduceListing.Category.choices, category_filter) if category_filter else ""),
			("Location", location_filter),
			("Verification", _choice_label(User.VerificationStatus.choices, verification_status) if verification_status else ""),
			("Inquiry Status", _choice_label(Inquiry.Status.choices, inquiry_status) if inquiry_status else ""),
			("Product Status", _choice_label(ProduceListing.ListingStatus.choices, product_status) if product_status else ""),
		]
	)

	# Export functionality
	if request.GET.get("export") == "csv":
		return export_csv(
			"reports_export.csv",
			["Metric", "Value"],
			[
				["Total Users", str(total_users)],
				["Farmers", str(farmers)],
				["Buyers", str(buyers)],
				["Approved Users", str(approved_users)],
				["Pending Users", str(pending_users)],
				["Total Products", str(total_products)],
				["Categories", str(total_categories)],
				["Featured Products", str(featured_products)],
				["Total Inquiries", str(total_inquiries)],
				["AI Suggestions Generated", str(ai_suggestions_generated)],
			],
		)
	if request.GET.get("export") == "excel":
		return export_excel(
			"reports_export.xlsx",
			"Reports",
			["Metric", "Value"],
			[
				["Total Users", total_users],
				["Farmers", farmers],
				["Buyers", buyers],
				["Products", total_products],
				["Categories", total_categories],
				["Inquiries", total_inquiries],
				["Pending Verifications", pending_users],
				["Approved Users", approved_users],
				["Featured Products", featured_products],
				["AI Suggestions Generated", ai_suggestions_generated],
			],
		)

	return render(
		request,
		"dashboard/admin_reports.html",
		{
			# Summary cards
			"total_users": total_users,
			"farmers_total": farmers,
			"buyers_total": buyers,
			"approved_users": approved_users,
			"pending_users": pending_users,
			"total_products": total_products,
			"total_categories": total_categories,
			"featured_products": featured_products,
			"total_inquiries": total_inquiries,
			"total_price_records": price_qs.count(),
			"ai_suggestions_generated": ai_suggestions_generated,
			"revenue_proxy": revenue_proxy,
			# Analytics
			"role_counts": role_counts,
			"verification_counts": verification_counts,
			"category_counts": category_counts,
			"location_counts": location_counts,
			"inquiry_trend": inquiry_trend,
			"listing_trend": listing_trend,
			"ai_trend": ai_trend,
			"average_prices_by_category": average_prices_by_category,
			"price_status_counts": price_status_counts,
			"most_active_farmers": most_active_farmers,
			"most_active_buyers": most_active_buyers,
			"most_viewed_products": most_viewed_products,
			"most_inquired_products": most_inquired_products,
			# Filter values
			"date_from": request.GET.get("date_from", ""),
			"date_to": request.GET.get("date_to", ""),
			"category_filter": category_filter,
			"location_filter": location_filter,
			"product_status": product_status,
			"verification_status": verification_status,
			"inquiry_status": inquiry_status,
			"farmer": farmer_id,
			"buyer": buyer_id,
			"product": product_id,
			"selected_filters": selected_filters,
			"filter_count": len(selected_filters),
			# Choices
			"category_choices": ProduceListing.Category.choices,
			"status_choices": ProduceListing.ListingStatus.choices,
			"verification_choices": User.VerificationStatus.choices,
			"inquiry_status_choices": Inquiry.Status.choices,
			"farmers": User.objects.filter(role=User.Roles.FARMER).order_by("first_name", "username"),
			"buyers": User.objects.filter(role=User.Roles.BUYER).order_by("first_name", "username"),
			"products": ProduceListing.objects.order_by("title"),
		},
	)
