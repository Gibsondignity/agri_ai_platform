from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from dashboard.utils import build_selected_filters, export_csv, paginate, parse_date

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
	role = request.GET.get("role", "").strip()
	verification = request.GET.get("verification", "").strip()
	location = request.GET.get("location", "").strip()
	date_from = request.GET.get("date_from", "").strip()
	date_to = request.GET.get("date_to", "").strip()
	sort = request.GET.get("sort", "newest").strip() or "newest"
	date_from_parsed = parse_date(date_from)
	date_to_parsed = parse_date(date_to)

	users_qs = User.objects.all()
	if search:
		users_qs = users_qs.filter(
			Q(username__icontains=search)
			| Q(first_name__icontains=search)
			| Q(last_name__icontains=search)
			| Q(email__icontains=search)
			| Q(phone_number__icontains=search)
			| Q(location__icontains=search)
		)
	if role:
		users_qs = users_qs.filter(role=role)
	if verification:
		users_qs = users_qs.filter(verification_status=verification)
	if location:
		users_qs = users_qs.filter(location__icontains=location)
	if date_from_parsed:
		users_qs = users_qs.filter(date_joined__date__gte=date_from_parsed)
	if date_to_parsed:
		users_qs = users_qs.filter(date_joined__date__lte=date_to_parsed)
	if not any([search, role, verification, location, date_from_parsed, date_to_parsed]):
		users_qs = users_qs.filter(verification_status=User.VerificationStatus.PENDING)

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

	if request.GET.get("export") == "csv":
		return export_csv(
			"verification_queue_export.csv",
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

	users_page = paginate(request, users_qs, per_page=15)
	selected_filters = build_selected_filters(
		[
			("Search", search),
			("Role", dict(User.Roles.choices).get(role, role)),
			("Status", dict(User.VerificationStatus.choices).get(verification, verification)),
			("Location", location),
			("Registered From", date_from),
			("Registered To", date_to),
			("Sort", sort.replace("_", " ").title()),
		]
	)

	context = {
		"users": users_page,
		"page_obj": users_page,
		"record_label": "verification records",
		"export_kind": "csv",
		"total_count": users_qs.count(),
		"search": search,
		"role": role,
		"verification": verification,
		"location": location,
		"date_from": date_from,
		"date_to": date_to,
		"sort": sort,
		"role_choices": User.Roles.choices,
		"verification_choices": User.VerificationStatus.choices,
		"pending_count": users_qs.filter(verification_status=User.VerificationStatus.PENDING).count(),
		"approved_count": users_qs.filter(verification_status=User.VerificationStatus.APPROVED).count(),
		"rejected_count": users_qs.filter(verification_status=User.VerificationStatus.REJECTED).count(),
		"selected_filters": selected_filters,
		"filter_count": len(selected_filters),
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
