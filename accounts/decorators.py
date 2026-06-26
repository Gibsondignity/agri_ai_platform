from functools import wraps

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect



def role_required(*allowed_roles):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect("accounts:login")
            if request.user.role not in allowed_roles and not request.user.is_superuser:
                messages.error(request, "You are not allowed to access this page.")
                return redirect("accounts:access_denied")
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


def owner_required(model, owner_field="farmer"):
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect("accounts:login")

            pk = kwargs.get("pk") or kwargs.get("user_id")
            instance = get_object_or_404(model, pk=pk)
            owner = getattr(instance, owner_field, None)
            if owner != request.user and not request.user.is_superuser:
                messages.error(request, "You can only manage your own products.")
                return redirect("accounts:access_denied")
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


def approval_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("accounts:login")

        if request.user.is_superuser or request.user.is_staff:
            return view_func(request, *args, **kwargs)

        if request.user.verification_status == request.user.VerificationStatus.PENDING:
            messages.info(request, "Your account is awaiting administrator approval.")
            return redirect("accounts:pending_approval")

        if request.user.verification_status == request.user.VerificationStatus.REJECTED:
            messages.error(request, "Your account access was rejected. Contact administrator.")
            return redirect("accounts:access_denied")

        return view_func(request, *args, **kwargs)

    return _wrapped
