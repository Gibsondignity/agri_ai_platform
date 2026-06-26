from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import approval_required, role_required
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
	if request.user.is_buyer:
		inquiries = Inquiry.objects.filter(buyer=request.user).select_related("listing", "farmer")
	else:
		inquiries = Inquiry.objects.filter(listing__farmer=request.user).select_related("listing", "buyer")
	return render(request, "inquiries/my_inquiries.html", {"inquiries": inquiries})
