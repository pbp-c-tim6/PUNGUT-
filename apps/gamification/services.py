from datetime import timedelta

from django.db.models import Count, Q, Sum
from django.urls import reverse
from django.utils import timezone

from apps.events.models import Event, LocationReport

REMINDER_WINDOW = timedelta(hours=24)


def verified_reports():
    return LocationReport.objects.filter(
        cleanup_status='cleaned',
        verification_status='verified',
        collected_weight_kg__gt=0,
    )


def verified_waste_leaders(since=None, neighborhood=None):
    """Return individual report contributors ranked by verified collected kilograms.

    Each LocationReport is the sole weight attribution record. Optional event links
    are references only; event totals must not be summed again into this ranking.
    Equal totals share a competition rank (1, 1, 3), with username as display order.
    """
    reports = verified_reports()
    if since is not None:
        reports = reports.filter(created_at__date__gte=since)
    if neighborhood:
        reports = reports.filter(reporter__neighborhood__iexact=neighborhood)

    totals = (
        reports
        .values(
            'reporter_id',
            'reporter__username',
            'reporter__display_name',
            'reporter__first_name',
            'reporter__last_name',
        )
        .annotate(total_kg=Sum('collected_weight_kg'), contribution_count=Count('pk'))
        .order_by('-total_kg', 'reporter__username')
    )

    leaders = []
    previous_total = None
    rank = 0
    for position, row in enumerate(totals, start=1):
        if row['total_kg'] != previous_total:
            rank = position
            previous_total = row['total_kg']
        display_name = (
            row['reporter__display_name']
            or ' '.join(filter(None, [
                row['reporter__first_name'],
                row['reporter__last_name'],
            ]))
            or row['reporter__username']
        )
        leaders.append(
            {
                'user_id': row['reporter_id'],
                'name': display_name,
                'username': row['reporter__username'],
                'total_kg': row['total_kg'],
                'contribution_count': row['contribution_count'],
                'rank': rank,
            }
        )
    return leaders


def send_event_reminders(user):
    """Create a one-time reminder for joined or hosted events starting within 24 hours."""
    from .models import Notification

    now = timezone.now()
    events = (
        Event.objects.filter(Q(participants=user) | Q(creator=user))
        .filter(
            status="published",
            lifecycle_status="not_started",
            event_date__gt=now,
            event_date__lte=now + REMINDER_WINDOW,
        )
        .distinct()
    )
    due = {reverse("events:event_detail", args=[event.pk]): event for event in events}
    if not due:
        return
    sent = set(
        Notification.objects.filter(recipient=user, title="Pengingat Event", url__in=due)
        .values_list("url", flat=True)
    )
    today = timezone.localdate()
    reminders = []
    for url, event in due.items():
        if url in sent:
            continue
        start = timezone.localtime(event.event_date)
        day = "hari ini" if start.date() == today else "besok"
        reminders.append(Notification(
            recipient=user,
            category="event",
            title="Pengingat Event",
            message=f"{event.title} dimulai {day} pukul {start:%H:%M}.",
            url=url,
        ))
    Notification.objects.bulk_create(reminders)
