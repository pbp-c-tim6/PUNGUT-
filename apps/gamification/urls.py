from django.urls import path
from .views import leaderboard

app_name = 'apps.gamification'

urlpatterns = [
    path('', leaderboard, name='leaderboard'),
]