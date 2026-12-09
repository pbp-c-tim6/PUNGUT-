"""API (Django REST Framework) untuk Modul 4 - Activity Tracking & Community Feed.

Semua path di sini otomatis berawalan /api/activity/ (lihat config/api_urls.py).
"""

from django.urls import path

from . import api_views

app_name = "activity_api"

urlpatterns = [
    path("", api_views.activity_feed_api, name="feed"),
    path("users/<int:user_id>/", api_views.user_activities_api, name="user_activities"),
    path("create/", api_views.activity_create_api, name="create"),
    path("<int:pk>/", api_views.activity_detail_api, name="detail"),
    path("<int:pk>/like/", api_views.activity_like_api, name="like"),
    path("<int:pk>/comments/", api_views.comments_api, name="comments"),
    path("comments/<int:comment_pk>/like/", api_views.comment_like_api, name="comment_like"),
]
