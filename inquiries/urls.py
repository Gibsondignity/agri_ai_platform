from django.urls import path

from . import views

app_name = "inquiries"

urlpatterns = [
    path("inquiries/create/<int:listing_id>/", views.create_inquiry, name="create_inquiry"),
    path("dashboard/inquiries/", views.my_inquiries, name="my_inquiries"),
]
