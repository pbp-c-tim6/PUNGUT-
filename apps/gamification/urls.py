from django.urls import path
from .views import badges, leaderboard

app_name = 'apps.gamification'

urlpatterns = [
    path('', leaderboard, name='leaderboard'),
    path('badges/', badges, name='badges'),
]
