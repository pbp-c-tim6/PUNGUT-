from django.shortcuts import redirect, render

from apps.activity.models import ActivityLog
from apps.events.models import Event


def show_home(request):
    context = {
        "events": Event.objects.order_by("-created_at")[:2],
        "activities": ActivityLog.objects.select_related("user").all()[:4],
    }
    return render(request, "index.html", context)