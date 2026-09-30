from django.urls import path
from .views import activity_feed

app_name = 'apps.activity'

urlpatterns = [
    path('', activity_feed, name='feed'),
]