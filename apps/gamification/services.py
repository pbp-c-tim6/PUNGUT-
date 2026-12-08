from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db.models import Case, Count, IntegerField, Q, Sum, Value, When
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone

from apps.activity.models import ActivityLog
from apps.events.models import Event, LocationReport

from .forms import ReportReviewForm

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


DAY_NAMES = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
URGENCY_ORDER = Case(
    When(urgency="high", then=Value(0)),
    When(urgency="medium", then=Value(1)),
    default=Value(2),
    output_field=IntegerField(),
)


def _percent(part, whole):
    return round(part * 100 / whole) if whole else 0


def _cleanup_week(today):
    start = today - timedelta(days=6)
    counts = dict(
        ActivityLog.objects.filter(created_at__date__gte=start)
        .values_list("created_at__date")
        .annotate(total=Count("pk"))
    )
    days = []
    for offset in range(7):
        day = start + timedelta(days=offset)
        days.append({"label": DAY_NAMES[day.weekday()], "count": counts.get(day, 0), "is_today": day == today})
    peak = max(day["count"] for day in days) or 1
    for index, day in enumerate(days):
        height = round(day["count"] * 100 / peak)
        day["height"] = height
        day["y"] = 100 - height
        day["x"] = index * 40 + 6
        if day["is_today"]:
            day["tone"] = 4
        else:
            day["tone"] = 3 if height >= 66 else 2 if height >= 33 else 1
    return days


def admin_summary():
    """Admin dashboard numbers, shared by the web page and the API."""
    today = timezone.localdate()
    month_start = today.replace(day=1)
    users = get_user_model().objects

    statuses = LocationReport.objects.aggregate(
        resolved=Count("pk", filter=Q(verification_status="verified")),
        in_progress=Count("pk", filter=Q(verification_status="pending", cleanup_status="cleaned")),
        unclaimed=Count("pk", filter=Q(verification_status="pending", cleanup_status="reported")),
        flagged=Count("pk", filter=Q(verification_status="rejected")),
        new_this_month=Count("pk", filter=Q(created_at__date__gte=month_start)),
        total=Count("pk"),
    )
    total_reports = statuses["total"]
    report_status = [
        {"label": "Resolved", "tone": 4, "count": statuses["resolved"]},
        {"label": "In progress", "tone": 3, "count": statuses["in_progress"]},
        {"label": "Unclaimed", "tone": 1, "count": statuses["unclaimed"]},
        {"label": "Flagged", "tone": "warn", "count": statuses["flagged"]},
    ]
    for row in report_status:
        row["percent"] = _percent(row["count"], total_reports)

    upcoming = Event.objects.filter(status="published", event_date__gte=timezone.now())

    attention = (
        LocationReport.objects.filter(verification_status="pending", cleanup_status="cleaned")
        .select_related("reporter")
        .order_by(URGENCY_ORDER, "created_at")[:5]
    )

    return {
        "active_members": users.filter(is_active=True).count(),
        "new_members": users.filter(date_joined__date__gte=month_start).count(),
        "open_reports": statuses["in_progress"] + statuses["unclaimed"],
        "new_reports": statuses["new_this_month"],
        "upcoming_events": upcoming.count(),
        "new_events": upcoming.filter(created_at__date__gte=month_start).count(),
        "resolution_rate": _percent(statuses["resolved"], total_reports),
        "total_reports": total_reports,
        "week": _cleanup_week(today),
        "report_status": report_status,
        "attention": attention,
    }


MODERATION_TABS = {
    "pending": Q(verification_status="pending", cleanup_status="cleaned"),
    "high": Q(verification_status="pending", cleanup_status="cleaned", urgency="high"),
    "rejected": Q(verification_status="rejected"),
    "resolved": Q(verification_status="verified"),
}
MODERATION_LIMIT = 20


def _format_age(delta):
    hours, remainder = divmod(int(delta.total_seconds()), 3600)
    return f"{hours}j {remainder // 60}m"


def moderation_counts():
    return LocationReport.objects.aggregate(
        **{key: Count("pk", filter=condition) for key, condition in MODERATION_TABS.items()}
    )


def moderation_queue(status, sort):
    """Moderation list and summary, shared by the web page and the API."""
    if status not in MODERATION_TABS:
        status = "pending"
    sort = "newest" if sort == "newest" else "oldest"

    counts = moderation_counts()
    reports = LocationReport.objects.filter(MODERATION_TABS[status]).select_related("reporter", "reviewed_by")
    if status in ("pending", "high"):
        ordering = [URGENCY_ORDER, "created_at" if sort == "oldest" else "-created_at"]
    else:
        ordering = ["reviewed_at" if sort == "oldest" else "-reviewed_at"]

    now = timezone.now()
    pending_dates = LocationReport.objects.filter(MODERATION_TABS["pending"]).values_list("created_at", flat=True)
    ages = [now - created for created in pending_dates]
    average_age = _format_age(sum(ages, timedelta()) / len(ages)) if ages else "-"

    return {
        "reports": reports.order_by(*ordering)[:MODERATION_LIMIT],
        "status": status,
        "sort": sort,
        "counts": counts,
        "average_age": average_age,
        "reviewed_today": LocationReport.objects.filter(reviewed_at__date=timezone.localdate()).count(),
        "is_queue": status in ("pending", "high"),
    }


def review_report(pk, decision, reviewer, data):
    """Apply an admin decision (web and API). Returns (ok, message, HTTP status)."""
    if decision not in ("verify", "reject"):
        raise Http404
    report = get_object_or_404(LocationReport.objects.filter(MODERATION_TABS["pending"]), pk=pk)
    if report.reporter_id == reviewer.pk:
        return False, "Kamu tidak dapat memverifikasi laporanmu sendiri.", 403
    form = ReportReviewForm(data, decision=decision, report=report)
    if not form.is_valid():
        return False, next(iter(form.errors.values()))[0], 400

    fields = ["verification_status", "reviewed_at", "reviewed_by", "updated_at"]
    if decision == "verify":
        report.collected_weight_kg = form.cleaned_data["collected_weight_kg"]
        fields.append("collected_weight_kg")
    report.verification_status = "verified" if decision == "verify" else "rejected"
    report.reviewed_at = timezone.now()
    report.reviewed_by = reviewer
    report.save(update_fields=fields)
    label = "diverifikasi" if decision == "verify" else "ditolak"
    return True, f"Laporan LP-{report.pk} {label}.", 200


USER_FILTERS = {
    "active": Q(is_active=True),
    "banned": Q(is_active=False),
}


def user_counts():
    return get_user_model().objects.aggregate(
        total=Count("pk"),
        active=Count("pk", filter=USER_FILTERS["active"]),
        banned=Count("pk", filter=USER_FILTERS["banned"]),
    )


def _with_user_stats(users):
    return users.annotate(
        report_count=Count("location_reports", distinct=True),
        event_count=Count("created_events", distinct=True),
    )


def user_list(query, status):
    """User list for Kelola User (web and API). Returns (users, query, status)."""
    query = (query or "").strip()
    if status not in USER_FILTERS:
        status = "all"
    users = get_user_model().objects.all()
    if status != "all":
        users = users.filter(USER_FILTERS[status])
    if query:
        users = users.filter(
            Q(username__icontains=query) | Q(display_name__icontains=query) | Q(email__icontains=query)
        )
    return _with_user_stats(users).order_by("-date_joined"), query, status


def toggle_user_active(pk, actor):
    """Block or unblock a user (web and API). Returns (target, message, HTTP status)."""
    target = get_object_or_404(_with_user_stats(get_user_model().objects.all()), pk=pk)
    name = target.display_name or target.username
    if target.pk == actor.pk:
        return target, "Kamu tidak dapat menonaktifkan akunmu sendiri.", 403
    if target.is_superuser or (target.is_staff and not actor.is_superuser):
        return target, f"Kamu tidak punya izin untuk mengubah status {name}.", 403

    target.is_active = not target.is_active
    target.save(update_fields=["is_active"])
    if target.is_active:
        return target, f"{name} sudah diaktifkan kembali.", 200
    return target, f"{name} diblokir dan tidak bisa login lagi.", 200
