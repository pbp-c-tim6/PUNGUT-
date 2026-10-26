from django.urls import path

from . import views

app_name = 'apps.activity'

urlpatterns = [
    path('', views.activity_feed, name='feed'),
    path('create/', views.activity_create, name='activity_create'),
    path('<int:pk>/', views.activity_detail, name='activity_detail'),
    path('<int:pk>/like/', views.activity_like, name='activity_like'),
    path('<int:pk>/share/', views.activity_share, name='activity_share'),
    path('comment/<int:pk>/like/', views.comment_like, name='comment_like'),
]