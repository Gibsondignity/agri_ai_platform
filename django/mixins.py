"""
Reusable mixins for dashboard table functionality.
Provides filter, sort, pagination, and export capabilities.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import csv
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse


def parse_date(value):
    """Parse date from string, returns None if invalid."""
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def parse_decimal(value):
    """Parse decimal from string, returns None if invalid."""
    if value in (None, "", "None"):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def paginate_queryset(request, queryset, per_page=15):
    """Paginate a queryset and return the page object."""
    paginator = Paginator(queryset, per_page)
    page_number = request.GET.get("page") or 1
    return paginator.get_page(page_number)


def build_filter_url(request, **kwargs):
    """
    Build a URL with current GET parameters plus additional ones.
    Used to preserve filters when changing pages or sorting.
    """
    params = dict(request.GET)
    # Convert all values to strings
    for key, value in params.items():
        if isinstance(value, list) and len(value) == 1:
            params[key] = value[0]
    params.update({k: str(v) for k, v in kwargs.items() if v})
    # Remove empty values
    params = {k: v for k, v in params.items() if v and v != ""}
    return params


def export_to_csv(filename, header, rows):
    """Generate CSV export response."""
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)
    writer.writerow(header)
    for row in rows:
        writer.writerow(row)
    return response


def get_status_badge_class(status):
    """Return Tailwind CSS classes for status badges."""
    badges = {
        "pending": "bg-yellow-100 text-yellow-800",
        "approved": "bg-emerald-100 text-emerald-800",
        "rejected": "bg-red-100 text-red-800",
        "available": "bg-emerald-100 text-emerald-800",
        "sold": "bg-blue-100 text-blue-800",
        "unavailable": "bg-slate-100 text-slate-700",
        "active": "bg-emerald-100 text-emerald-800",
        "inactive": "bg-slate-100 text-slate-600",
        "featured": "bg-amber-100 text-amber-800",
        "sent": "bg-blue-100 text-blue-800",
        "responded": "bg-purple-100 text-purple-800",
        "closed": "bg-slate-100 text-slate-600",
        "below_market": "bg-amber-100 text-amber-800",
        "within_market": "bg-emerald-100 text-emerald-800",
        "above_market": "bg-rose-100 text-rose-800",
        "no_data": "bg-slate-100 text-slate-600",
        "farmer": "bg-green-100 text-green-800",
        "buyer": "bg-blue-100 text-blue-800",
        "administrator": "bg-purple-100 text-purple-800",
    }
    return badges.get(status.lower(), "bg-slate-100 text-slate-700")


def get_sort_options():
    """Return common sort options for tables."""
    return [
        ("newest", "Newest First"),
        ("oldest", "Oldest First"),
        ("name_asc", "Name A-Z"),
        ("name_desc", "Name Z-A"),
        ("price_high", "Highest Price"),
        ("price_low", "Lowest Price"),
        ("status", "Status"),
    ]


def apply_sort_sorting(queryset, sort_param):
    """Apply sorting to a queryset based on sort parameter."""
    sort_mapping = {
        "newest": "-created_at",
        "oldest": "created_at",
        "name_asc": "title",
        "name_desc": "-title",
        "price_high": "-price_per_unit",
        "price_low": "price_per_unit",
        "status": "status",
    }
    return queryset.order_by(sort_mapping.get(sort_param, "-created_at"))


def apply_user_sorting(queryset, sort_param):
    """Apply sorting to a user queryset."""
    sort_mapping = {
        "newest": "-date_joined",
        "oldest": "date_joined",
        "name_asc": "first_name",
        "name_desc": "-first_name",
        "role": "role",
        "status": "verification_status",
    }
    return queryset.order_by(sort_mapping.get(sort_param, "-date_joined"))
