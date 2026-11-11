"""API (Django REST Framework) untuk Modul 3 - Maps & Interactive Location.

Semua path di sini otomatis berawalan /api/maps/ (lihat config/api_urls.py).
Taruh serializer di serializers.py dan view/viewset di api_views.py.

Contoh pakai router:
    from rest_framework.routers import DefaultRouter
    from .api_views import ContohViewSet

    router = DefaultRouter()
    router.register("contoh", ContohViewSet, basename="contoh")
    urlpatterns = router.urls
"""

urlpatterns = []
