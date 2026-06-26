from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
	list_display = ("username", "email", "role", "verification_status", "is_staff")
	list_filter = ("role", "verification_status", "is_staff", "is_active")
	search_fields = ("username", "email", "first_name", "last_name", "phone_number", "location")
	fieldsets = UserAdmin.fieldsets + (
		(
			"Marketplace Profile",
			{"fields": ("role", "verification_status", "phone_number", "location")},
		),
	)

# Register your models here.
