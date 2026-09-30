from django.urls import path
from core.views import show_home
from apps.gamification.views import leaderboard

app_name = "core"

urlpatterns = [
    path("", show_home  , name="home"),
    path("gamification/leaderboard/", leaderboard, name="leaderboard"),
]