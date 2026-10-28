from django.urls import path

from . import views

app_name = 'events'

urlpatterns = [
    path('', views.event_list, name='event_list'),
    path('create/', views.event_create, name='event_create'),
    path('<int:pk>/start/', views.event_start, name='event_start'),
    path('<int:pk>/complete/', views.event_complete, name='event_complete'),
    path(
        '<int:pk>/activities/create/',
        views.event_activity_create,
        name='event_activity_create',
    ),
    path(
        '<int:pk>/activities/mine/',
        views.event_my_activities,
        name='event_my_activities',
    ),
    path(
        '<int:pk>/activities/<int:activity_pk>/review/',
        views.event_activity_review,
        name='event_activity_review',
    ),
    path('<int:pk>/join/', views.event_join, name='event_join'),
    path('<int:pk>/cancel-join/', views.event_cancel_join, name='event_cancel_join'),
    path('<int:pk>/comment/', views.event_comment_create, name='event_comment_create'),
    path(
        '<int:pk>/comments/<int:comment_pk>/like/',
        views.event_comment_like,
        name='event_comment_like',
    ),
    path(
        '<int:pk>/comments/<int:comment_pk>/delete/',
        views.event_comment_delete,
        name='event_comment_delete',
    ),
    path('<int:pk>/', views.event_detail, name='event_detail'),
    path('<int:pk>/edit/', views.event_update, name='event_update'),
    path('<int:pk>/delete/', views.event_delete, name='event_delete'),
    path('reports/', views.report_list, name='report_list'),
    path('reports/create/', views.report_create, name='report_create'),
    path('reports/<int:pk>/', views.report_detail, name='report_detail'),
    path('reports/<int:pk>/edit/', views.report_update, name='report_update'),
    path('reports/<int:pk>/delete/', views.report_delete, name='report_delete'),
]
