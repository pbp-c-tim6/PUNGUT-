from django.urls import path
from core.views import show_home

app_name = "core"

urlpatterns = [
    path("", show_home  , name="show_home"),
]