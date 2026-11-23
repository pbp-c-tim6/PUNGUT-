"""API (Django REST Framework) untuk Modul 5 - Gamifikasi, Notifikasi & Admin.

Semua path di sini otomatis berawalan /api/gamification/ (lihat config/api_urls.py).
"""

from django.urls import path

from . import api_views

urlpatterns = [
    path("leaderboard/", api_views.leaderboard, name="api_leaderboard"),
    path("badges/", api_views.badges, name="api_badges"),
    path("me/", api_views.me, name="api_me"),
    path("notifications/", api_views.notifications, name="api_notifications"),
    path("notifications/read-all/", api_views.notifications_read_all, name="api_notifications_read_all"),
    path("notifications/<int:pk>/read/", api_views.notification_read, name="api_notification_read"),
]
