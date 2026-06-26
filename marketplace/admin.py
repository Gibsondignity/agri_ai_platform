from django.contrib import admin

from .models import ProduceListing, ProductCategory, ProductImage, ProductView, SavedProduct


class ProductImageInline(admin.TabularInline):
	model = ProductImage
	extra = 0
	fields = ("image", "thumbnail", "caption", "display_order", "is_cover", "uploaded_at")
	readonly_fields = ("uploaded_at",)


@admin.register(ProductCategory)
class ProductCategoryAdmin(admin.ModelAdmin):
	list_display = ("name", "slug", "is_active", "created_at")
	list_filter = ("is_active",)
	search_fields = ("name", "slug", "description")


@admin.register(ProduceListing)
class ProduceListingAdmin(admin.ModelAdmin):
	list_display = (
		"title",
		"category",
		"status",
		"farmer",
		"feature_requested",
		"is_featured",
		"price_per_unit",
		"quantity_available",
		"availability_date",
		"is_active",
		"created_at",
	)
	list_filter = ("category", "status", "is_active", "feature_requested", "is_featured", "created_at", "availability_date")
	search_fields = ("title", "location", "farmer__username")
	inlines = (ProductImageInline,)


@admin.register(ProductImage)
class ProductImageAdmin(admin.ModelAdmin):
	list_display = ("listing", "display_order", "is_cover", "uploaded_at")
	list_filter = ("is_cover", "uploaded_at")
	search_fields = ("listing__title", "caption")


@admin.register(ProductView)
class ProductViewAdmin(admin.ModelAdmin):
	list_display = ("buyer", "listing", "last_viewed_at")
	list_filter = ("last_viewed_at",)
	search_fields = ("buyer__username", "listing__title")


@admin.register(SavedProduct)
class SavedProductAdmin(admin.ModelAdmin):
	list_display = ("buyer", "listing", "created_at")
	list_filter = ("created_at",)
	search_fields = ("buyer__username", "listing__title")
