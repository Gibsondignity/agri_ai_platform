from django.urls import path

from . import views

app_name = "pricing"

urlpatterns = [
    path("dashboard/pricing/", views.price_intelligence, name="price_intelligence"),
    path("dashboard/pricing/ai-evidence/", views.ai_evidence, name="ai_evidence"),
    path("dashboard/pricing/ai-insights/<int:listing_pk>/", views.ai_insights, name="ai_insights"),
]
