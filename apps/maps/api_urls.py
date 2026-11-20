from django.urls import path
from . import views

app_name = "maps_api"

urlpatterns = [
    path("locations/", views.location_list_create, name="location_list_create"),
]
