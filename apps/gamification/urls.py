from django.urls import path
from .views import (
    admin_content,
    admin_content_delete,
    admin_dashboard,
    admin_export,
    admin_moderation,
    admin_moderation_decide,
    admin_user_toggle,
    admin_users,
    badges,
    event_invite,
    leaderboard,
    my_dashboard,
    notification_open,
    notifications,
    notifications_mark_all,
)

app_name = 'apps.gamification'

urlpatterns = [
    path('', leaderboard, name='leaderboard'),
    path('badges/', badges, name='badges'),
    path('me/', my_dashboard, name='my_dashboard'),
    path('events/<int:pk>/invite/', event_invite, name='event_invite'),
    path('notifications/', notifications, name='notifications'),
    path('notifications/read-all/', notifications_mark_all, name='notifications_mark_all'),
    path('notifications/<int:pk>/open/', notification_open, name='notification_open'),
    path('dashboard/', admin_dashboard, name='admin_dashboard'),
    path('dashboard/export/', admin_export, name='admin_export'),
    path('dashboard/moderation/', admin_moderation, name='admin_moderation'),
    path('dashboard/moderation/<int:pk>/<str:decision>/', admin_moderation_decide, name='admin_moderation_decide'),
    path('dashboard/users/', admin_users, name='admin_users'),
    path('dashboard/users/<int:pk>/toggle-active/', admin_user_toggle, name='admin_user_toggle'),
    path('dashboard/content/', admin_content, name='admin_content'),
    path('dashboard/content/<str:kind>/<int:pk>/delete/', admin_content_delete, name='admin_content_delete'),
]
