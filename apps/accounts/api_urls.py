"""API (Django REST Framework) untuk Modul 1 - Authentication & User Profile.

Semua path di sini otomatis berawalan /api/accounts/ (lihat config/api_urls.py).
Taruh serializer di serializers.py dan view/viewset di api_views.py.

Contoh pakai router:
    from rest_framework.routers import DefaultRouter
    from .api_views import ContohViewSet

    router = DefaultRouter()
    router.register("contoh", ContohViewSet, basename="contoh")
    urlpatterns = router.urls
"""

from django.urls import path

from .api_views import (
    change_password_api,
    follow_api,
    followers_api,
    following_api,
    profile_api,
    profile_list_api,
    profile_preview_api,
    register_api,
    settings_api,
)

urlpatterns = [
    path("register/", register_api, name="api_register"),
    path("profile/", profile_list_api, name="api_profile_list"),
    path("profile/<int:user_id>/preview/", profile_preview_api, name="api_profile_preview"),
    path("profile/<int:user_id>/", profile_api, name="api_profile"),
    path("profile/<int:user_id>/followers/", followers_api, name="api_followers"),
    path("profile/<int:user_id>/following/", following_api, name="api_following"),
    path("profile/<int:user_id>/follow/", follow_api, name="api_follow"),
    path("settings/", settings_api, name="api_settings"),
    path("settings/password/", change_password_api, name="api_change_password"),
]
