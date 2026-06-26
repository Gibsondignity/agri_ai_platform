from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", auth_views.LoginView.as_view(template_name="accounts/login.html"), name="login"),
    path("logout/", views.logout_user, name="logout"),
    path("signup/", views.signup, name="signup"),
    path("redirect/", views.post_login_redirect, name="post_login_redirect"),
    path("profile/", views.profile, name="profile"),
    path("pending-approval/", views.pending_approval, name="pending_approval"),
    path("access-denied/", views.access_denied, name="access_denied"),
    path("verification/", views.verification_queue, name="verification_queue"),
    path("verification/<int:user_id>/<str:decision>/", views.update_verification_status, name="update_verification_status"),
]
