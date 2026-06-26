from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("dashboard/", views.overview, name="overview"),
    path("dashboard/farmer/", views.farmer_dashboard, name="farmer_dashboard"),
    path("dashboard/buyer/", views.buyer_dashboard, name="buyer_dashboard"),
    path("dashboard/admin/", views.admin_dashboard, name="admin_dashboard"),
    path("dashboard/admin/users/", views.admin_manage_users, name="admin_manage_users"),
    path("dashboard/admin/pending-verifications/", views.admin_pending_verifications, name="admin_pending_verifications"),
    path("dashboard/admin/products/", views.admin_manage_products, name="admin_manage_products"),
    path("dashboard/admin/products/<int:pk>/toggle/", views.admin_toggle_product, name="admin_toggle_product"),
    path("dashboard/admin/products/<int:pk>/toggle-featured/", views.admin_toggle_featured_product, name="admin_toggle_featured_product"),
    path("dashboard/admin/products/<int:pk>/delete/", views.admin_delete_product, name="admin_delete_product"),
    path("dashboard/admin/categories/", views.admin_manage_categories, name="admin_manage_categories"),
    path("dashboard/admin/categories/<int:pk>/edit/", views.admin_edit_category, name="admin_edit_category"),
    path("dashboard/admin/categories/<int:pk>/delete/", views.admin_delete_category, name="admin_delete_category"),
    path("dashboard/admin/price-data/", views.admin_manage_price_data, name="admin_manage_price_data"),
    path("dashboard/admin/price-data/<int:pk>/edit/", views.admin_edit_price_data, name="admin_edit_price_data"),
    path("dashboard/admin/price-data/<int:pk>/delete/", views.admin_delete_price_data, name="admin_delete_price_data"),
    path("dashboard/admin/inquiries/", views.admin_manage_inquiries, name="admin_manage_inquiries"),
    path("dashboard/admin/reports/", views.admin_reports, name="admin_reports"),
]
