from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import Count, Q, Sum
from django.urls import reverse
from django.utils import timezone

from apps.activity.models import ActivityLog
from apps.events.models import Event, LocationReport

REMINDER_WINDOW = timedelta(hours=24)
WATERWAY_EVENT_CATEGORIES = ("river", "beach")


def verified_reports():
    return LocationReport.objects.filter(
        cleanup_status='cleaned',
        verification_status='verified',
        collected_weight_kg__gt=0,
    )


def verified_activities():
    """Event activities whose weight was approved by the event organizer."""
    return ActivityLog.objects.filter(
        event__isnull=False,
        verification_status='verified',
        waste_collected__gt=0,
    )


def _kg(value):
    return Decimal(str(round(value or 0, 2)))


def user_waste_totals(user):
    """Verified kg for one user: admin-verified reports + organizer-verified event activities."""
    reports = verified_reports().filter(reporter=user).aggregate(
        kg=Sum('collected_weight_kg'),
        count=Count('pk'),
        waterway=Sum('collected_weight_kg', filter=Q(category='waterway')),
        plastic=Sum('collected_weight_kg', filter=Q(category='plastic')),
    )
    activities = verified_activities().filter(user=user).aggregate(
        kg=Sum('waste_collected'),
        count=Count('pk'),
        waterway=Sum('waste_collected', filter=Q(event__category__in=WATERWAY_EVENT_CATEGORIES)),
    )
    return {
        'total_kg': (reports['kg'] or Decimal(0)) + _kg(activities['kg']),
        'contributions': reports['count'] + activities['count'],
        'waterway_kg': (reports['waterway'] or Decimal(0)) + _kg(activities['waterway']),
        'plastic_kg': reports['plastic'] or Decimal(0),
    }


def verified_waste_leaders(since=None, neighborhood=None):
    """Rank users by verified kg from reports (admin) plus event activities (organizer).

    Equal totals share a competition rank (1, 1, 3), with username as display order.
    """
    reports = verified_reports()
    activities = verified_activities()
    if since is not None:
        reports = reports.filter(created_at__date__gte=since)
        activities = activities.filter(created_at__date__gte=since)
    if neighborhood:
        reports = reports.filter(reporter__neighborhood__iexact=neighborhood)
        activities = activities.filter(user__neighborhood__iexact=neighborhood)

    totals = {}
    for row in reports.values('reporter_id').annotate(kg=Sum('collected_weight_kg'), count=Count('pk')):
        totals[row['reporter_id']] = [row['kg'], row['count']]
    for row in activities.values('user_id').annotate(kg=Sum('waste_collected'), count=Count('pk')):
        entry = totals.setdefault(row['user_id'], [Decimal(0), 0])
        entry[0] += _kg(row['kg'])
        entry[1] += row['count']

    user_qs = get_user_model().objects.filter(pk__in=totals)
    user_map = {u.pk: u for u in user_qs}
    user_list = sorted(user_map.values(), key=lambda u: (-totals[u.pk][0], u.username))

    leaders = []
    previous_total = None
    rank = 0
    for position, user in enumerate(user_list, start=1):
        total_kg, count = totals[user.pk]
        if total_kg != previous_total:
            rank = position
            previous_total = total_kg
        display_name = (
            user.display_name
            or ' '.join(filter(None, [user.first_name, user.last_name]))
            or user.username
        )
        avatar_url = None
        if user.profile_picture:
            p_name = str(user.profile_picture.name or '')
            if p_name.startswith(('http://', 'https://')):
                avatar_url = p_name
            else:
                try:
                    avatar_url = user.profile_picture.url
                except Exception:
                    avatar_url = None

        leaders.append(
            {
                'user_id': user.pk,
                'name': display_name,
                'username': user.username,
                'profile_picture': avatar_url,
                'avatar_url': avatar_url,
                'total_kg': total_kg,
                'contribution_count': count,
                'rank': rank,
            }
        )
    return leaders


def send_event_reminders(user):
    """Create a one-time reminder for joined or hosted events starting within 24 hours."""
    from .models import Notification
    from apps.accounts.models import notification_preference_enabled

    if not notification_preference_enabled(user, "notify_event_reminders"):
        return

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
