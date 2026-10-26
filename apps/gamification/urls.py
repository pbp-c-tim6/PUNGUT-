from django.urls import path
from .views import (
    admin_dashboard,
    admin_export,
    badges,
    leaderboard,
    notification_open,
    notifications,
    notifications_mark_all,
)

app_name = 'apps.gamification'

urlpatterns = [
    path('', leaderboard, name='leaderboard'),
    path('badges/', badges, name='badges'),
    path('notifications/', notifications, name='notifications'),
    path('notifications/read-all/', notifications_mark_all, name='notifications_mark_all'),
    path('notifications/<int:pk>/open/', notification_open, name='notification_open'),
    path('dashboard/', admin_dashboard, name='admin_dashboard'),
    path('dashboard/export/', admin_export, name='admin_export'),
]
