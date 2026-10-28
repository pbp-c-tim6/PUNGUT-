import json

from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from apps.activity.models import ActivityLog
from apps.events.models import Event, LocationReport

# Definisi poin statis per aksi (estimasi, bukan reward aktual)
POINT_ESTIMATES = {
    "join_event": 50,
    "log_activity": 30,
    "submit_report": 20,
}


def map_home(request):
    events = Event.objects.filter(is_archived=False).exclude(
        latitude__isnull=True,
        longitude__isnull=True,
    ).select_related("creator")

    reports = LocationReport.objects.exclude(
        latitude__isnull=True,
        longitude__isnull=True,
    ).select_related("reporter")

    map_points = []

    for report in reports:
        map_points.append({
            "id": report.pk,
            "type": "report",
            "latitude": float(report.latitude),
            "longitude": float(report.longitude),
            "category": report.get_category_display(),
            "urgency": report.get_urgency_display(),
            "description": report.description,
            "detail_url": reverse("events:report_detail", args=[report.pk]),
            "create_event_url": (
                f"{reverse('events:event_create')}"
                f"?latitude={report.latitude}"
                f"&longitude={report.longitude}"
                f"&location_name={report.description[:30]}"
            ),
            "search": f"{report.get_category_display()} {report.description}",
        })

    for event in events:
        activity_count = event.activity_logs.count()
        map_points.append({
            "id": event.pk,
            "type": "event",
            "latitude": float(event.latitude),
            "longitude": float(event.longitude),
            "title": event.title,
            "location": event.location_name,
            "date": event.event_date.strftime("%d %b %Y, %H:%M"),
            "quota": event.quota,
            "creator": event.creator.username,
            "description": event.description,
            "activity_count": activity_count,
            "point_join": POINT_ESTIMATES["join_event"],
            "point_log": POINT_ESTIMATES["log_activity"],
            "detail_url": reverse("events:event_detail", args=[event.pk]),
            "log_activity_url": reverse("apps.activity:feed"),
            "search": f"{event.title} {event.location_name}",
        })

    selected_event_id = request.GET.get("event_id", "")

    context = {
        "map_points": map_points,
        "selected_event_id": selected_event_id,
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
            }
            for a in activities
        ],
    }
    return JsonResponse(data)
