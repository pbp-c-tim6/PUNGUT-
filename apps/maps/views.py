import json

from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from apps.activity.models import ActivityLog
from apps.events.models import Event, LocationReport
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import Location
from .serializers import LocationSerializer

# Definisi poin statis per aksi (estimasi, bukan reward aktual)
POINT_ESTIMATES = {
    "join_event": 50,
    "log_activity": 30,
    "submit_report": 20,
}


def map_home(request):
    events = (
        Event.objects.filter(is_archived=False)
        .filter(
            latitude__isnull=False,
            longitude__isnull=False,
        )
        .select_related("creator")
        .annotate(activity_count=Count("activity_logs"))
    )

    reports = (
        LocationReport.objects.filter(
            latitude__isnull=False,
            longitude__isnull=False,
        )
        .select_related("reporter")
    )

    map_points = []

    for report in reports:
        photo_url = ""
        if report.photo_file:
            photo_url = report.photo_file.url
        elif report.photo:
            photo_url = report.photo

        lat = float(report.latitude)
        lng = float(report.longitude)

        map_points.append({
            "id": report.pk,
            "type": "report",
            "latitude": lat,
            "longitude": lng,
            "category_code": report.category,
            "category": report.get_category_display(),
            "urgency_code": report.urgency,
            "urgency": report.get_urgency_display(),
            "cleanup_status_code": report.cleanup_status,
            "cleanup_status": report.get_cleanup_status_display(),
            "description": report.description,
            "location_name": report.location_name or "Titik Laporan Sampah",
            "photo_url": photo_url,
            "detail_url": reverse("events:report_detail", args=[report.pk]),
            "create_event_url": (
                f"{reverse('events:event_create')}"
                f"?latitude={report.latitude}"
                f"&longitude={report.longitude}"
                f"&location_name={report.description[:30]}"
            ),
            "google_maps_url": f"https://www.google.com/maps/search/?api=1&query={lat},{lng}",
            "google_directions_url": f"https://www.google.com/maps/dir/?api=1&destination={lat},{lng}",
            "search": f"{report.get_category_display()} {report.description} {report.location_name or ''}",
        })

    for event in events:
        lat = float(event.latitude)
        lng = float(event.longitude)
        formatted_date = (
            event.event_date.strftime("%d %b %Y, %H:%M")
            if event.event_date
            else "Jadwal belum ditentukan"
        )
        cover_url = event.cover_image.url if event.cover_image else ""

        map_points.append({
            "id": event.pk,
            "type": "event",
            "latitude": lat,
            "longitude": lng,
            "title": event.title,
            "location": event.location_name or "Lokasi Event",
            "category_code": event.category,
            "category": event.get_category_display(),
            "date": formatted_date,
            "quota": event.quota,
            "creator": event.creator.username,
            "description": event.description,
            "cover_url": cover_url,
            "lifecycle_status_code": event.lifecycle_status,
            "lifecycle_status": event.get_lifecycle_status_display(),
            "activity_count": event.activity_count,
            "point_join": POINT_ESTIMATES["join_event"],
            "point_log": POINT_ESTIMATES["log_activity"],
            "detail_url": reverse("events:event_detail", args=[event.pk]),
            "log_activity_url": reverse("apps.activity:feed"),
            "google_maps_url": f"https://www.google.com/maps/search/?api=1&query={lat},{lng}",
            "google_directions_url": f"https://www.google.com/maps/dir/?api=1&destination={lat},{lng}",
            "search": f"{event.title} {event.location_name or ''} {event.get_category_display()}",
        })

    selected_event_id = request.GET.get("event_id", "")

    event_count = sum(1 for p in map_points if p["type"] == "event")
    report_count = sum(1 for p in map_points if p["type"] == "report")
    cleaned_count = sum(1 for p in map_points if p.get("cleanup_status_code") == "cleaned")

    context = {
        "map_points": map_points,
        "selected_event_id": selected_event_id,
        "event_count": event_count,
        "report_count": report_count,
        "cleaned_count": cleaned_count,
    }

    return render(request, "maps/map_home.html", context)


def event_map_activities(request, pk):
    """
    JSON endpoint — mengembalikan daftar aktivitas terbaru untuk sebuah event.
    Dipanggil via fetch() dari sidebar panel di map_home.
    """
    event = get_object_or_404(Event, pk=pk)
    activities = (
        ActivityLog.objects
        .filter(event=event)
        .select_related("user")
        .order_by("-created_at")[:10]
    )

    data = {
        "event_id": pk,
        "event_title": event.title,
        "activity_count": activities.count(),
        "activities": [
            {
                "id": a.pk,
                "user": a.user.username,
                "title": a.title or f"{a.duration_minutes} min activity",
                "duration_minutes": a.duration_minutes,
                "description": a.description,
                "date": a.created_at.strftime("%d %b %Y"),
                "verification_status": a.get_verification_status_display(),
            }
            for a in activities
        ],
    }
    return JsonResponse(data)


def index(request):
    """
    View web biasa yang merender template index.html dengan Leaflet.js
    """
    return render(request, "maps/index.html")


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def location_list_create(request):
    """
    Endpoint DRF:
    - GET: Mengambil daftar semua lokasi
    - POST: Menambah lokasi baru via JSON
    """
    if request.method == "GET":
        locations = Location.objects.all()
        serializer = LocationSerializer(locations, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    elif request.method == "POST":
        serializer = LocationSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

