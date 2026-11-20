from django.urls import path
from . import views


app_name = "maps"

urlpatterns = [
    path("", views.map_home, name="map_home"),
    path("index/", views.index, name="index"),
    path("api/locations/", views.location_list_create, name="location_list_create"),
    path("events/<int:pk>/activities/", views.event_map_activities, name="event_map_activities"),
]