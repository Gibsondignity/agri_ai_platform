from __future__ import annotations

import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.core.paginator import Paginator
from django.http import HttpResponse


def parse_date(value):
	if not value:
		return None
	try:
		return datetime.strptime(value, "%Y-%m-%d").date()
	except ValueError:
		return None


def parse_decimal(value):
	if value in (None, ""):
		return None
	try:
		return Decimal(str(value))
	except (InvalidOperation, ValueError):
		return None


def paginate(request, queryset, per_page=15, page_param="page"):
	paginator = Paginator(queryset, per_page)
	page_number = request.GET.get(page_param) or 1
	return paginator.get_page(page_number)


def export_csv(filename, header, rows):
	response = HttpResponse(content_type="text/csv")
	response["Content-Disposition"] = f'attachment; filename="{filename}"'
	writer = csv.writer(response)
	writer.writerow(header)
	for row in rows:
		writer.writerow(row)
	return response


def export_excel(filename, sheet_name, header, rows):
	from openpyxl import Workbook

	workbook = Workbook()
	worksheet = workbook.active
	worksheet.title = sheet_name[:31]
	worksheet.append(header)
	for row in rows:
		worksheet.append(list(row))

	response = HttpResponse(
		content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
	)
	response["Content-Disposition"] = f'attachment; filename="{filename}"'
	workbook.save(response)
	return response


def build_selected_filters(filters):
	selected = []
	for label, value in filters:
		if value not in (None, "", [], (), {}):
			selected.append({"label": label, "value": value})
	return selected