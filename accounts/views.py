from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .forms import ProfileUpdateForm, SignUpForm
from .models import User


def signup(request):
	if request.user.is_authenticated:
		return redirect("accounts:post_login_redirect")

	if request.method == "POST":
		form = SignUpForm(request.POST)
		if form.is_valid():
			user = form.save(commit=False)
			user.is_active = True
			user.verification_status = User.VerificationStatus.PENDING
			user.save()
			auth_login(request, user, backend=settings.AUTHENTICATION_BACKENDS[0])
			messages.success(request, "Account created successfully. You are now signed in.")
			return redirect("accounts:post_login_redirect")
	else:
		form = SignUpForm()

	return render(request, "accounts/signup.html", {"form": form})



@require_http_methods(["GET", "POST"])
def logout_user(request):
	auth_logout(request)
	messages.success(request, "You have been logged out.")
	return redirect("core:home")


@login_required
def post_login_redirect(request):
	if request.user.is_superuser or request.user.is_staff:
		return redirect("dashboard:admin_dashboard")

	if request.user.verification_status == User.VerificationStatus.PENDING:
		return redirect("accounts:pending_approval")

	if request.user.verification_status == User.VerificationStatus.REJECTED:
		return redirect("accounts:access_denied")

	if request.user.is_farmer:
		return redirect("dashboard:farmer_dashboard")
	if request.user.is_buyer:
		return redirect("dashboard:buyer_dashboard")
	return redirect("accounts:access_denied")


@login_required
def profile(request):
	if request.method == "POST":
		form = ProfileUpdateForm(request.POST, instance=request.user)
		if form.is_valid():
			form.save()
			messages.success(request, "Profile updated successfully.")
			return redirect("accounts:profile")
	else:
		form = ProfileUpdateForm(instance=request.user)

	return render(request, "accounts/profile.html", {"form": form})


@login_required
def pending_approval(request):
	if request.user.verification_status == User.VerificationStatus.APPROVED:
		return redirect("accounts:post_login_redirect")
	return render(request, "accounts/pending_approval.html")


@login_required
def access_denied(request):
	return render(request, "accounts/access_denied.html")


@login_required
def verification_queue(request):
	if not request.user.is_staff and not request.user.is_superuser:
		return redirect("accounts:access_denied")

	search = request.GET.get("q", "").strip()
	pending_users = User.objects.filter(verification_status=User.VerificationStatus.PENDING).order_by("date_joined")
	reviewed_users = User.objects.filter(
		Q(verification_status=User.VerificationStatus.APPROVED)
		| Q(verification_status=User.VerificationStatus.REJECTED)
	).order_by("-date_joined")[:20]

	if search:
		pending_users = pending_users.filter(
			Q(username__icontains=search)
			| Q(first_name__icontains=search)
			| Q(last_name__icontains=search)
			| Q(email__icontains=search)
			| Q(phone_number__icontains=search)
			| Q(location__icontains=search)
		)

	context = {
		"pending_users": pending_users,
		"reviewed_users": reviewed_users,
		"search": search,
	}
	return render(request, "accounts/verification_queue.html", context)


@login_required
def update_verification_status(request, user_id, decision):
	if not request.user.is_staff and not request.user.is_superuser:
		return redirect("accounts:access_denied")

	target_user = get_object_or_404(User, pk=user_id)

	if target_user.is_superuser:
		messages.error(request, "Superuser account cannot be modified here.")
		return redirect("accounts:verification_queue")

	if decision == "approve":
		target_user.verification_status = User.VerificationStatus.APPROVED
		target_user.is_active = True
		target_user.save(update_fields=["verification_status", "is_active"])
		messages.success(request, f"{target_user.username} approved successfully.")
	elif decision == "reject":
		target_user.verification_status = User.VerificationStatus.REJECTED
		target_user.is_active = True
		target_user.save(update_fields=["verification_status", "is_active"])
		messages.success(request, f"{target_user.username} marked as rejected.")
	else:
		messages.error(request, "Invalid verification action.")

	return redirect("accounts:verification_queue")
