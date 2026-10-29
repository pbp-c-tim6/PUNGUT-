
from django.urls import path
from apps.accounts.views import (
    edit_profile,
    follow_profile,
    login_user,
    logout_user,
    profile,
    register,
    settings,
    change_password,
)

app_name = "apps.accounts"

urlpatterns = [
    path("register/", register, name="register"),
    path("login/", login_user, name="login"),
    path("logout/", logout_user, name="logout"),
    path("profile/<int:user_id>/", profile, name="profile"),
    path("profile/<int:user_id>/follow/", follow_profile, name="follow_profile"),
    path("profile/edit/", edit_profile, name="edit_profile"),
    path("settings/", settings, name="settings"),
    path("settings/password/", change_password, name="change_password"),
]