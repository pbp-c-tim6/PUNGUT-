
from django.urls import path
from apps.accounts.views import register, login_user, logout_user, profile

app_name = "apps.accounts"

urlpatterns = [
    path("register/", register, name="register"),
    path("login/", login_user, name="login"),
    path("logout/", logout_user, name="logout"),
    path("profile/", profile, name="profile"),
]