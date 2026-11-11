"""API (Django REST Framework) untuk Modul 4 - Activity Tracking & Community Feed.

Semua path di sini otomatis berawalan /api/activity/ (lihat config/api_urls.py).
Taruh serializer di serializers.py dan view/viewset di api_views.py.

Contoh pakai router:
    from rest_framework.routers import DefaultRouter
    from .api_views import ContohViewSet

    router = DefaultRouter()
    router.register("contoh", ContohViewSet, basename="contoh")
    urlpatterns = router.urls
"""

urlpatterns = []
