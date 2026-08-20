from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import approval_required, role_required
from dashboard.utils import build_selected_filters, export_csv, paginate, parse_date
from marketplace.models import ProduceListing

from .forms import InquiryForm
from .models import Inquiry


@login_required
@role_required("buyer")
@approval_required
def create_inquiry(request, listing_id):
	listing = get_object_or_404(ProduceListing, pk=listing_id, is_active=True)
	if request.method == "POST":
		form = InquiryForm(request.POST)
		if form.is_valid():
			inquiry = form.save(commit=False)
			inquiry.buyer = request.user
			inquiry.farmer = listing.farmer
			inquiry.listing = listing
			inquiry.save()
			messages.success(request, "Inquiry sent to farmer.")
			return redirect("marketplace:listing_detail", pk=listing.id)
		messages.error(request, "Please correct the highlighted errors before submitting your inquiry.")
	else:
		form = InquiryForm()
	return render(request, "inquiries/inquiry_form.html", {"form": form, "listing": listing})


@login_required
def my_inquiries(request):
	query_buyer = request.GET.get("buyer", "").strip()
	query_product = request.GET.get("product", "").strip()
	status = request.GET.get("status", "").strip()
	date_from = parse_date(request.GET.get("date_from", "").strip())
	date_to = parse_date(request.GET.get("date_to", "").strip())
	sort = request.GET.get("sort", "newest").strip() or "newest"

	if request.user.is_buyer:
		inquiries = Inquiry.objects.filter(buyer=request.user).select_related("listing", "farmer")
		page_title = "My Inquiries"
		record_label = "inquiries"
		if query_buyer:
			inquiries = inquiries.filter(
				Q(farmer__first_name__icontains=query_buyer)
				| Q(farmer__last_name__icontains=query_buyer)
				| Q(farmer__username__icontains=query_buyer)
			)
	else:
		inquiries = Inquiry.objects.filter(listing__farmer=request.user).select_related("listing", "buyer")
		page_title = "Inquiry Center"
		record_label = "inquiries"
		if query_buyer:
			inquiries = inquiries.filter(
				Q(buyer__first_name__icontains=query_buyer)
				| Q(buyer__last_name__icontains=query_buyer)
				| Q(buyer__username__icontains=query_buyer)
			)

	if query_product:
		inquiries = inquiries.filter(listing__title__icontains=query_product)
	if status:
		inquiries = inquiries.filter(status=status)
	if date_from:
		inquiries = inquiries.filter(created_at__date__gte=date_from)
	if date_to:
		inquiries = inquiries.filter(created_at__date__lte=date_to)

	if sort == "oldest":
		inquiries = inquiries.order_by("created_at")
	elif sort == "status":
		inquiries = inquiries.order_by("status", "-created_at")
	elif sort == "product":
		inquiries = inquiries.order_by("listing__title", "-created_at")
	else:
		inquiries = inquiries.order_by("-created_at")

	if request.GET.get("export") == "csv":
		return export_csv(
			"my_inquiries_export.csv",
			["Buyer", "Farmer", "Product", "Quantity", "Preferred Contact", "Status", "Date"],
			[
				[
					inquiry.buyer.full_name,
					inquiry.farmer.full_name,
					inquiry.listing.title,
					str(inquiry.quantity_interested),
					inquiry.get_preferred_contact_method_display(),
					inquiry.get_status_display(),
					inquiry.created_at.strftime("%Y-%m-%d"),
				]
				for inquiry in inquiries
			],
		)

	page_obj = paginate(request, inquiries, per_page=12)
	selected_filters = build_selected_filters(
		[
			("Buyer" if request.user.is_farmer else "Farmer", query_buyer),
			("Product", query_product),
			("Status", dict(Inquiry.Status.choices).get(status, status)),
			("Date From", request.GET.get("date_from", "")),
			("Date To", request.GET.get("date_to", "")),
			("Sort", sort.replace("_", " ").title()),
		]
	)
	return render(
		request,
		"inquiries/my_inquiries.html",
		{
			"inquiries": page_obj,
			"page_obj": page_obj,
			"page_title": page_title,
			"record_label": record_label,
			"export_kind": "csv",
			"total_count": inquiries.count(),
			"query_buyer": query_buyer,
			"query_product": query_product,
			"status": status,
			"date_from": request.GET.get("date_from", ""),
			"date_to": request.GET.get("date_to", ""),
			"sort": sort,
			"status_choices": Inquiry.Status.choices,
			"selected_filters": selected_filters,
			"filter_count": len(selected_filters),
		},
	)
