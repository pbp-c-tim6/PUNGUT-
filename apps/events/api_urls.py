"""API (Django REST Framework) untuk Modul 2 - Event Management & Location Report.

Semua path di sini otomatis berawalan /api/events/ (lihat config/api_urls.py).
Taruh serializer di serializers.py dan view/viewset di api_views.py.

Contoh pakai router:
    from rest_framework.routers import DefaultRouter
    from .api_views import ContohViewSet

    router = DefaultRouter()
    router.register("contoh", ContohViewSet, basename="contoh")
    urlpatterns = router.urls
"""

from django.urls import path

from .api_views import user_events_api

urlpatterns = [
    path("users/<int:user_id>/", user_events_api, name="api_user_events"),
]
