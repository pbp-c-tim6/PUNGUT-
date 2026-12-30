"""API (Django REST Framework) untuk Modul 5 - Gamifikasi, Notifikasi & Admin.

Semua path di sini otomatis berawalan /api/gamification/ (lihat config/api_urls.py).
"""

from django.urls import path

from . import api_views

urlpatterns = [
    path("leaderboard/", api_views.leaderboard, name="api_leaderboard"),
    path("badges/", api_views.badges, name="api_badges"),
    path("users/<int:user_id>/badges/", api_views.user_badges_api, name="api_user_badges"),
    path("me/", api_views.me, name="api_me"),
    path("notifications/", api_views.notifications, name="api_notifications"),
    path("notifications/read-all/", api_views.notifications_read_all, name="api_notifications_read_all"),
    path("notifications/<int:pk>/read/", api_views.notification_read, name="api_notification_read"),
    path("admin/summary/", api_views.admin_summary_api, name="api_admin_summary"),
    path("admin/moderation/", api_views.admin_moderation_api, name="api_admin_moderation"),
    path(
        "admin/moderation/<int:pk>/<str:decision>/",
        api_views.admin_moderation_decide_api,
        name="api_admin_moderation_decide",
    ),
    path("admin/users/", api_views.admin_users_api, name="api_admin_users"),
    path("admin/users/<int:pk>/toggle-active/", api_views.admin_user_toggle_api, name="api_admin_user_toggle"),
    path("admin/content/", api_views.admin_content_api, name="api_admin_content"),
    path(
        "admin/content/<str:kind>/<int:pk>/delete/",
        api_views.admin_content_delete_api,
        name="api_admin_content_delete",
    ),
    path("admin/export-link/", api_views.admin_export_link_api, name="api_admin_export_link"),
    path("admin/export/", api_views.admin_export_api, name="api_admin_export"),
]
