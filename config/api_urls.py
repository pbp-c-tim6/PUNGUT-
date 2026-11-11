"""Semua URL API ada di bawah /api/.

Tiap modul menulis endpoint-nya sendiri di apps/<app>/api_urls.py,
jadi file ini tidak perlu diubah lagi oleh anggota.
"""

from django.urls import include, path

from core import api

urlpatterns = [
    path("", api.api_root, name="api_root"),
    path("auth/token/", api.login_token, name="api_login"),
    path("auth/logout/", api.logout_token, name="api_logout"),
    path("auth/me/", api.me, name="api_me"),
    path("accounts/", include("apps.accounts.api_urls")),
    path("events/", include("apps.events.api_urls")),
    path("maps/", include("apps.maps.api_urls")),
    path("activity/", include("apps.activity.api_urls")),
    path("gamification/", include("apps.gamification.api_urls")),
]
