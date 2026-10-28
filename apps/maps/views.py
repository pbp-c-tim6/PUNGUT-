from django.shortcuts import render

from apps.events.models import Event, LocationReport


def map_home(request):
    events = Event.objects.filter(is_archived=False).exclude(
        latitude__isnull=True,
        longitude__isnull=True,
    )

    reports = LocationReport.objects.exclude(
        latitude__isnull=True,
        longitude__isnull=True,
    )

    context = {
        "events": events,
        "reports": reports,
    }

    return render(request, "maps/map_home.html", context)
