"""Routes for Event and Location Report under the shared ``/api/`` prefix."""

from django.urls import path

from .api_views import (
    EventCancelJoinAPIView,
    EventCommentLikeAPIView,
    EventCommentsAPIView,
    EventJoinAPIView,
    EventLifecycleAPIView,
    EventMineAPIView,
    EventViewSet,
    LocationReportStatsAPIView,
    LocationReportViewSet,
)

app_name = 'events_api'

urlpatterns = [
    path('mine/', EventMineAPIView.as_view(), name='event_mine'),
    path(
        'reports/stats/',
        LocationReportStatsAPIView.as_view(),
        name='report_stats',
    ),
    path(
        'reports/',
        LocationReportViewSet.as_view({'get': 'list', 'post': 'create'}),
        name='report_list',
    ),
    path(
        'reports/<int:pk>/',
        LocationReportViewSet.as_view({
            'get': 'retrieve',
            'put': 'update',
            'patch': 'partial_update',
            'delete': 'destroy',
        }),
        name='report_detail',
    ),
    path('<int:pk>/join/', EventJoinAPIView.as_view(), name='event_join'),
    path(
        '<int:pk>/cancel-join/',
        EventCancelJoinAPIView.as_view(),
        name='event_cancel_join',
    ),
    path(
        '<int:pk>/comments/',
        EventCommentsAPIView.as_view(),
        name='event_comments',
    ),
    path(
        '<int:pk>/comments/<int:comment_pk>/like/',
        EventCommentLikeAPIView.as_view(),
        name='event_comment_like',
    ),
    path(
        '<int:pk>/<str:action>/',
        EventLifecycleAPIView.as_view(),
        name='event_lifecycle',
    ),
    path(
        '',
        EventViewSet.as_view({'get': 'list', 'post': 'create'}),
        name='event_list',
    ),
    path(
        '<int:pk>/',
        EventViewSet.as_view({
            'get': 'retrieve',
            'put': 'update',
            'patch': 'partial_update',
            'delete': 'destroy',
        }),
        name='event_detail',
    ),
from django.urls import path

from .api_views import user_events_api

urlpatterns = [
    path("users/<int:user_id>/", user_events_api, name="api_user_events"),
]
