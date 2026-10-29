from django.urls import path

from . import views

app_name = 'apps.activity'

urlpatterns = [
    path('', views.activity_feed, name='feed'),
    path('create/', views.activity_create, name='activity_create'),
    path('<int:pk>/', views.activity_detail, name='activity_detail'),
    path('<int:pk>/comments/', views.comments_thread, name='comments_thread'),
    path('<int:pk>/like/', views.activity_like, name='activity_like'),
    path('<int:pk>/share/', views.activity_share, name='activity_share'),
    path('<int:pk>/delete/', views.activity_delete, name='activity_delete'),
    path('comment/<int:pk>/like/', views.comment_like, name='comment_like'),
    path('comment/<int:pk>/delete/', views.comment_delete, name='comment_delete'),
]
