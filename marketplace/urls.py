from django.urls import path

from . import views

app_name = "marketplace"

urlpatterns = [
    path("marketplace/", views.listings, name="listings"),
    path("marketplace/<int:pk>/", views.listing_detail, name="listing_detail"),
    path("marketplace/<int:pk>/save-toggle/", views.toggle_saved_product, name="toggle_saved_product"),
    path("dashboard/buyer/saved-viewed/", views.buyer_saved_viewed_products, name="buyer_saved_viewed_products"),
    path("dashboard/listings/", views.farmer_listings, name="farmer_listings"),
    path("dashboard/listings/<int:pk>/", views.farmer_listing_detail, name="farmer_listing_detail"),
    path("dashboard/listings/create/", views.create_listing, name="create_listing"),
    path("dashboard/listings/<int:pk>/edit/", views.edit_listing, name="edit_listing"),
    path("dashboard/listings/<int:pk>/delete/", views.delete_listing, name="delete_listing"),
    path("dashboard/listings/<int:pk>/toggle-active/", views.toggle_listing_active, name="toggle_listing_active"),
    path("dashboard/price-suggestions/", views.farmer_price_suggestions, name="farmer_price_suggestions"),
]
