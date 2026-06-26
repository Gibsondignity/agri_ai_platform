from django.contrib import admin

from .models import Inquiry


@admin.register(Inquiry)
class InquiryAdmin(admin.ModelAdmin):
	list_display = ("listing", "buyer", "farmer", "quantity_interested", "preferred_contact_method", "status", "created_at")
	list_filter = ("status", "created_at")
	search_fields = ("listing__title", "buyer__username", "farmer__username", "message")
