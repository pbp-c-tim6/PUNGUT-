from django.db.models import Q
from django.shortcuts import redirect, render

from apps.activity.models import ActivityLog
from apps.events.models import Event


def show_home(request):
    events = list(
        Event.objects.filter(status='published', is_archived=False).order_by('-created_at')[:2]
    )
    user_joined_ids = set()
    if request.user.is_authenticated:
        user_joined_ids = set(request.user.joined_events.values_list('pk', flat=True))
    for event in events:
        event.sync_lifecycle_status()
        event.is_user_joined = event.pk in user_joined_ids

    if request.user.is_authenticated:
        activities_filter = (
            Q(event__isnull=True)
            | Q(verification_status="verified")
            | Q(user=request.user, verification_status="pending")
        )
    else:
        activities_filter = Q(event__isnull=True) | Q(verification_status="verified")

    context = {
        "events": events,
        "activities": ActivityLog.objects.filter(activities_filter).select_related("user", "event")[:4],
    }
    return render(request, "index.html", context)
