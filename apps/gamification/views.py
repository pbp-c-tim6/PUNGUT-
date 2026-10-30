import csv
from datetime import timedelta

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.activity.models import ActivityLog, Comment
from apps.accounts.models import notification_preference_enabled
from apps.events.models import Event, EventComment, LocationReport

from .forms import ContentDeleteForm, EventInviteForm, ReportReviewForm
from .models import Notification
from .services import send_event_reminders, user_waste_totals, verified_reports, verified_waste_leaders


NOTIFICATION_FILTERS = {
    "unread": Q(is_read=False),
    "event": Q(category="event"),
    "report": Q(category="report"),
    "community": Q(category="community"),
}
NOTIFICATION_LIMIT = 100

# metric None = data belum tersedia, badge selalu terkunci
BADGES = [
    {"name": "First pickup", "description": "Selesaikan clean-up pertamamu", "tone": 1, "metric": "contributions", "target": 1, "unit": "clean-up"},
    {"name": "River guardian", "description": "Kumpulkan 25 kg dari sungai atau pantai", "tone": 2, "metric": "waterway_kg", "target": 25, "unit": "kg"},
    {"name": "Team player", "description": "Ikuti 5 event kelompok", "tone": 3, "metric": "joined", "target": 5, "unit": "event"},
    {"name": "Streak starter", "description": "Bersih-bersih 3 minggu berturut-turut", "tone": 4, "metric": "week_streak", "target": 3, "unit": "minggu"},
    {"name": "Century club", "description": "Kumpulkan total 100 kg", "tone": 1, "metric": "total_kg", "target": 100, "unit": "kg"},
    {"name": "Event host", "description": "Selenggarakan 3 event clean-up", "tone": 2, "metric": "hosted", "target": 3, "unit": "event"},
    {"name": "Neighborhood hero", "description": "Raih 500 poin komunitas", "tone": 3, "metric": "points", "target": 500, "unit": "poin"},
    {"name": "Early bird", "description": "Ikuti 10 clean-up pagi", "tone": 4, "metric": None, "target": 10, "unit": "event"},
    {"name": "Eco-warrior", "description": "Kumpulkan total 500 kg", "tone": 1, "metric": "total_kg", "target": 500, "unit": "kg"},
    {"name": "Community champ", "description": "Selenggarakan 10 event clean-up", "tone": 2, "metric": "hosted", "target": 10, "unit": "event"},
    {"name": "Zero waste", "description": "Kumpulkan 100 kg sampah plastik", "tone": 3, "metric": "plastic_kg", "target": 100, "unit": "kg"},
    {"name": "Legend", "description": "Masuk 10 besar leaderboard", "tone": 4, "metric": "top_ten", "target": 1, "unit": None},
]


def _wants_json(request):
    return request.headers.get("x-requested-with") == "XMLHttpRequest"


def _safe_next(request, fallback):
    next_url = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return next_url
    return fallback


def _action_response(request, ok, message, fallback, status=None, **data):
    """JSON for fetch() calls, message + redirect for normal form posts."""
    if _wants_json(request):
        return JsonResponse({"ok": ok, "message": message, **data}, status=status or (200 if ok else 400))
    (messages.success if ok else messages.error)(request, message)
    return redirect(_safe_next(request, fallback))


def _first_form_error(form):
    for errors in form.errors.values():
        return errors[0]
    return "Data yang dikirim tidak valid."


def _initials(name):
    return "".join(part[0] for part in name.split()[:2]).upper()


STREAK_MIN_WEEKS = 3

STREAK_STAGES = [
    (1, "seed", "Biji"),
    (STREAK_MIN_WEEKS, "sprout", "Tunas"),
    (6, "sapling", "Pohon muda"),
    (12, "tree", "Pohon dewasa"),
]

def _streak_stage(weeks):
    reached = [s for s in STREAK_STAGES if weeks >= s[0]]
    upcoming = [s for s in STREAK_STAGES if weeks < s[0]]
    stage = reached[-1] if reached else None
    following = upcoming[0] if upcoming else None
    return {
        "stage": stage[1] if stage else "",
        "stage_label": stage[2] if stage else "",
        "next_label": following[2] if following else "",
        "weeks_to_next": following[0] - weeks if following else 0,
    }
    
def week_streak(user, today=None):
    today = today or timezone.localdate()
    activity_weeks = (
        ActivityLog.objects.filter(user=user)
        .exclude(verification_status__in=["pending", "rejected"])
        .dates("created_at", "week")
    )
    report_weeks = verified_reports().filter(reporter=user).dates("created_at", "week")
    weeks = sorted(set(activity_weeks) | set(report_weeks))

    longest = run = 0
    previous = None
    for week in weeks:
        run = run + 1 if previous and week - previous == timedelta(weeks=1) else 1
        longest = max(longest, run)
        previous = week

    this_week = today - timedelta(days=today.weekday())
    alive = previous is not None and this_week - previous <= timedelta(weeks=1)
    run = run if alive else 0
    started = run >= STREAK_MIN_WEEKS
    return {
        "current": run if started else 0,
        "building": 0 if started else run,
        "longest": longest if longest >= STREAK_MIN_WEEKS else 0,
        "min_weeks": STREAK_MIN_WEEKS,
        "active_this_week": previous == this_week,
        **_streak_stage(run),
    }

def badge_progress(user, streak=None):
    streak = streak or week_streak(user)
    totals = user_waste_totals(user)
    in_top_ten = any(
        leader["user_id"] == user.id and leader["rank"] <= 10
        for leader in verified_waste_leaders()
    )
    stats = {
        **totals,
        "points": int(totals["total_kg"]),
        "joined": user.joined_events.count(),
        "hosted": Event.objects.filter(creator=user).count(),
        "week_streak": streak["longest"],
        "top_ten": int(in_top_ten),
    }
    result = []
    for badge in BADGES:
        current = stats.get(badge["metric"])
        earned = current is not None and current >= badge["target"]
        result.append({**badge, "current": current, "earned": earned})
    return result


def leaderboard(request):
    period = request.GET.get("period", "month")
    if period not in ("month", "all", "neighborhood"):
        period = "month"

    since = None
    neighborhood = None
    if period == "month":
        since = timezone.localdate().replace(day=1)
    elif period == "neighborhood":
        neighborhood = getattr(request.user, "neighborhood", "")

    needs_neighborhood = period == "neighborhood" and not neighborhood
    leaders = [] if needs_neighborhood else verified_waste_leaders(since=since, neighborhood=neighborhood)

    rows = [
        {
            "rank": leader["rank"],
            "user_id": leader["user_id"],
            "name": leader["name"],
            "initials": _initials(leader["name"]),
            "profile_picture": leader.get("profile_picture"),
            "avatar_url": leader.get("avatar_url"),
            "cleanups": leader["contribution_count"],
            "impact_kg": leader["total_kg"],
            "points": int(leader["total_kg"]),
        }
        for leader in leaders
    ]

    total_waste_kg = sum(r["impact_kg"] for r in rows)
    total_points = sum(r["points"] for r in rows)

    return render(
        request,
        "leaderboard.html",
        {
            "period": period,
            "rows": rows,
            "top_three": rows[:3],
            "participant_count": len(rows),
            "total_waste_kg": total_waste_kg,
            "total_points": total_points,
            "needs_neighborhood": needs_neighborhood,
        },
    )


@login_required
def badges(request):
    streak = week_streak(request.user)
    all_badges = badge_progress(request.user, streak)
    earned = [b for b in all_badges if b["earned"]]
    locked = [b for b in all_badges if not b["earned"]]
    candidates = [b for b in locked if b["current"] is not None and b["unit"]]
    next_badge = max(candidates, key=lambda b: b["current"] / b["target"], default=None)

    return render(
        request,
        "badges.html",
        {
            "badges": all_badges,
            "earned_count": len(earned),
            "total_count": len(all_badges),
            "percent": round(len(earned) * 100 / len(all_badges)),
            "next_badge": next_badge,
            "streak": streak,
        },
    )


@login_required
def my_dashboard(request):
    user = request.user
    streak = week_streak(user)
    all_badges = badge_progress(user, streak)
    earned = [b for b in all_badges if b["earned"]]

    totals = user_waste_totals(user)
    leaders = verified_waste_leaders()
    rank = next((leader["rank"] for leader in leaders if leader["user_id"] == user.id), None)
    upcoming_events = (
        user.joined_events.filter(status="published", event_date__gte=timezone.now())
        .exclude(lifecycle_status="completed")
        .order_by("event_date")[:3]
    )

    return render(
        request,
        "my_dashboard.html",
        {
            "total_kg": totals["total_kg"],
            "cleanups": totals["contributions"],
            "joined_count": user.joined_events.count(),
            "rank": rank,
            "leader_count": len(leaders),
            "streak": streak,
            "earned_badges": earned[:4],
            "earned_count": len(earned),
            "badge_total": len(all_badges),
            "pending_reports": (
                LocationReport.objects.filter(reporter=user, verification_status="pending").count()
                + user.activities.filter(verification_status="pending").count()
            ),
            "upcoming_events": upcoming_events,
            "recent_activities": user.activities.order_by("-created_at")[:5],
        },
    )
	

def _notification_group(created_at, today):
    day = timezone.localdate(created_at)
    if day == today:
        return "Hari ini"
    if day == today - timedelta(days=1):
        return "Kemarin"
    if day > today - timedelta(days=7):
        return "Minggu ini"
    return "Lebih lama"


@login_required
def notifications(request):
    selected = request.GET.get("filter", "all")
    if selected not in NOTIFICATION_FILTERS:
        selected = "all"

    send_event_reminders(request.user)
    mine = request.user.notifications.all()
    shown = mine.filter(NOTIFICATION_FILTERS[selected]) if selected != "all" else mine

    today = timezone.localdate()
    groups = []
    for notification in shown[:NOTIFICATION_LIMIT]:
        label = _notification_group(notification.created_at, today)
        if not groups or groups[-1]["label"] != label:
            groups.append({"label": label, "items": []})
        groups[-1]["items"].append(notification)

    return render(
        request,
        "notifications.html",
        {
            "groups": groups,
            "selected": selected,
            "unread_count": mine.filter(is_read=False).count(),
        },
    )

@login_required
@require_POST
def notification_open(request, pk):
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=["is_read"])
    if notification.url and url_has_allowed_host_and_scheme(
        notification.url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(notification.url)
    return redirect("apps.gamification:notifications")


@login_required
@require_POST
def notifications_mark_all(request):
    request.user.notifications.filter(is_read=False).update(is_read=True)
    if _wants_json(request):
        return JsonResponse({"ok": True, "message": "Semua notifikasi ditandai dibaca.", "read_all": True, "counts": {"unread": ""}})
    return redirect("apps.gamification:notifications")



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


@staff_member_required
def admin_dashboard(request):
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

    return render(
        request,
        "admin_dashboard.html",
        {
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
        },
    )


def _csv_safe(value):
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@staff_member_required
def admin_export(request):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    filename = f"pungut-laporan-{timezone.localdate():%Y%m%d}.csv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow([
        "ID", "Judul", "Pelapor", "Kategori", "Urgensi", "Status clean-up",
        "Status verifikasi", "Berat (kg)", "Dibuat", "Ditinjau",
    ])
    reports = LocationReport.objects.select_related("reporter").order_by("-created_at")
    for report in reports.iterator():
        writer.writerow([_csv_safe(value) for value in (
            report.pk,
            report.title,
            report.reporter.username,
            report.get_category_display(),
            report.get_urgency_display(),
            report.get_cleanup_status_display(),
            report.get_verification_status_display(),
            report.collected_weight_kg,
            timezone.localtime(report.created_at).strftime("%Y-%m-%d %H:%M"),
            timezone.localtime(report.reviewed_at).strftime("%Y-%m-%d %H:%M") if report.reviewed_at else "",
        )])
    return response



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


def _moderation_counts():
    return LocationReport.objects.aggregate(
        **{key: Count("pk", filter=condition) for key, condition in MODERATION_TABS.items()}
    )


@staff_member_required
def admin_moderation(request):
    status = request.GET.get("status", "pending")
    if status not in MODERATION_TABS:
        status = "pending"
    sort = "newest" if request.GET.get("sort") == "newest" else "oldest"

    counts = _moderation_counts()
    reports = LocationReport.objects.filter(MODERATION_TABS[status]).select_related("reporter", "reviewed_by")
    if status in ("pending", "high"):
        ordering = [URGENCY_ORDER, "created_at" if sort == "oldest" else "-created_at"]
    else:
        ordering = ["reviewed_at" if sort == "oldest" else "-reviewed_at"]

    now = timezone.now()
    pending_dates = LocationReport.objects.filter(MODERATION_TABS["pending"]).values_list("created_at", flat=True)
    ages = [now - created for created in pending_dates]
    average_age = _format_age(sum(ages, timedelta()) / len(ages)) if ages else "-"

    return render(
        request,
        "admin_moderation.html",
        {
            "reports": reports.order_by(*ordering)[:MODERATION_LIMIT],
            "status": status,
            "sort": sort,
            "counts": counts,
            "average_age": average_age,
            "reviewed_today": LocationReport.objects.filter(reviewed_at__date=timezone.localdate()).count(),
            "is_queue": status in ("pending", "high"),
        },
    )


@staff_member_required
@require_POST
def admin_moderation_decide(request, pk, decision):
    if decision not in ("verify", "reject"):
        raise Http404
    report = get_object_or_404(
        LocationReport, pk=pk, verification_status="pending", cleanup_status="cleaned"
    )
    fallback = reverse("apps.gamification:admin_moderation")
    form = ReportReviewForm(request.POST, decision=decision, report=report)
    if report.reporter_id == request.user.pk:
        return _action_response(request, False, "Kamu tidak dapat memverifikasi laporanmu sendiri.", fallback, status=403)
    if not form.is_valid():
        return _action_response(request, False, _first_form_error(form), fallback)

    fields = ["verification_status", "reviewed_at", "reviewed_by", "updated_at"]
    if decision == "verify":
        report.collected_weight_kg = form.cleaned_data["collected_weight_kg"]
        fields.append("collected_weight_kg")
    report.verification_status = "verified" if decision == "verify" else "rejected"
    report.reviewed_at = timezone.now()
    report.reviewed_by = request.user
    report.save(update_fields=fields)
    label = "diverifikasi" if decision == "verify" else "ditolak"
    return _action_response(
        request, True, f"Laporan LP-{report.pk} {label}.", fallback,
        remove=True, counts=_moderation_counts(),
    )

USER_FILTERS = {
    "active": Q(is_active=True),
    "banned": Q(is_active=False),
}
USERS_PER_PAGE = 25

def _user_counts():
    return get_user_model().objects.aggregate(
        total=Count("pk"),
        active=Count("pk", filter=USER_FILTERS["active"]),
        banned=Count("pk", filter=USER_FILTERS["banned"]),
    )


@staff_member_required
def admin_users(request):
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "all")
    if status not in USER_FILTERS:
        status = "all"

    users = get_user_model().objects.all()
    counts = _user_counts()
    if status != "all":
        users = users.filter(USER_FILTERS[status])
    if query:
        users = users.filter(
            Q(username__icontains=query) | Q(display_name__icontains=query) | Q(email__icontains=query)
        )
    users = users.annotate(
        report_count=Count("location_reports", distinct=True),
        event_count=Count("created_events", distinct=True),
    ).order_by("-date_joined")

    page = Paginator(users, USERS_PER_PAGE).get_page(request.GET.get("page"))
    return render(
        request,
        "admin_users.html",
        {"page": page, "query": query, "status": status, "counts": counts},
    )

@staff_member_required
@require_POST
def admin_user_toggle(request, pk):
    target = get_object_or_404(
        get_user_model().objects.annotate(
            report_count=Count("location_reports", distinct=True),
            event_count=Count("created_events", distinct=True),
        ),
        pk=pk,
    )
    name = target.display_name or target.username
    fallback = reverse("apps.gamification:admin_users")
    if target.pk == request.user.pk:
        return _action_response(request, False, "Kamu tidak dapat menonaktifkan akunmu sendiri.", fallback, status=403)
    if target.is_superuser or (target.is_staff and not request.user.is_superuser):
        return _action_response(request, False, f"Kamu tidak punya izin untuk mengubah status {name}.", fallback, status=403)

    target.is_active = not target.is_active
    target.save(update_fields=["is_active"])
    if target.is_active:
        message = f"{name} sudah diaktifkan kembali."
    else:
        message = f"{name} diblokir dan tidak bisa login lagi."
    extra = {}
    if _wants_json(request):
        extra = {
            "html": render_to_string(
                "admin_user_row.html",
                {"member": target, "next_url": _safe_next(request, fallback)},
                request=request,
            ),
            "counts": _user_counts(),
        }
    return _action_response(request, True, message, fallback, **extra)


CONTENT_KINDS = {
    "activity": "Aktivitas",
    "comment": "Komentar",
    "event_comment": "Komentar event",
}
CONTENT_PER_PAGE = 20
DELETE_REASONS = {
    "spam": "spam",
    "inappropriate": "konten tidak pantas",
    "false": "informasi palsu",
    "other": "melanggar aturan komunitas",
}


def _content_queryset(kind):
    if kind == "activity":
        return ActivityLog.objects.select_related("user", "event")
    if kind == "comment":
        return Comment.objects.select_related("user", "activity")
    return EventComment.objects.select_related("user", "event")


def _content_search(kind, query):
    by_author = Q(user__username__icontains=query) | Q(user__display_name__icontains=query)
    if kind == "activity":
        return by_author | Q(title__icontains=query) | Q(description__icontains=query)
    return by_author | Q(content__icontains=query)


def _content_row(kind, item):
    if kind == "activity":
        text = item.title or "Aktivitas clean-up"
        detail = item.description
        where = item.event.title if item.event_id else "Postingan pribadi"
        url = reverse("apps.activity:activity_detail", args=[item.pk])
    elif kind == "comment":
        text, detail = item.content, ("Balasan komentar" if item.parent_id else "")
        where = item.activity.title or "Aktivitas clean-up"
        url = reverse("apps.activity:activity_detail", args=[item.activity_id])
    else:
        text, detail = item.content, ""
        where = item.event.title
        url = reverse("events:event_detail", args=[item.event_id])
    return {
        "pk": item.pk,
        "author": item.user,
        "text": text,
        "detail": detail,
        "where": where,
        "url": url,
        "created_at": item.created_at,
    }


def _can_moderate(moderator, owner):
    if owner.pk == moderator.pk:
        return True
    return not owner.is_superuser and (moderator.is_superuser or not owner.is_staff)


@staff_member_required
def admin_content(request):
    kind = request.GET.get("type", "activity")
    if kind not in CONTENT_KINDS:
        kind = "activity"
    query = request.GET.get("q", "").strip()

    items = _content_queryset(kind)
    if query:
        items = items.filter(_content_search(kind, query))
    page = Paginator(items.order_by("-created_at"), CONTENT_PER_PAGE).get_page(request.GET.get("page"))
    rows = [_content_row(kind, item) for item in page.object_list]
    for row in rows:
        row["can_delete"] = _can_moderate(request.user, row["author"])

    return render(
        request,
        "admin_content.html",
        {
            "kind": kind,
            "kinds": [
                {"key": key, "label": label, "count": _content_queryset(key).count()}
                for key, label in CONTENT_KINDS.items()
            ],
            "query": query,
            "page": page,
            "rows": rows,
            "reasons": DELETE_REASONS,
        },
    )


@staff_member_required
@require_POST
def admin_content_delete(request, kind, pk):
    if kind not in CONTENT_KINDS:
        raise Http404
    item = get_object_or_404(_content_queryset(kind), pk=pk)
    owner = item.user
    fallback = f"{reverse('apps.gamification:admin_content')}?type={kind}"
    form = ContentDeleteForm(request.POST, reasons=DELETE_REASONS)
    if not _can_moderate(request.user, owner):
        return _action_response(request, False, "Kamu tidak punya izin menghapus konten milik admin lain.", fallback, status=403)
    if not form.is_valid():
        return _action_response(request, False, _first_form_error(form), fallback)

    reason = DELETE_REASONS[form.cleaned_data["reason"]]
    snippet = _content_row(kind, item)["text"]
    if len(snippet) > 60:
        snippet = snippet[:57] + "..."
    item.delete()
    if owner.pk != request.user.pk:
        Notification.objects.create(
            recipient=owner,
            category="system",
            title="Konten Dihapus",
            message=f"{CONTENT_KINDS[kind]} kamu \"{snippet}\" dihapus admin karena {reason}.",
        )
    return _action_response(
        request, True, f"{CONTENT_KINDS[kind]} \"{snippet}\" dihapus.", fallback,
        remove=True, counts={key: _content_queryset(key).count() for key in CONTENT_KINDS},
    )


INVITE_LIMIT = 20
INVITE_TITLE = "Ajakan Event"


@login_required
def event_invite(request, pk):
    user = request.user
    event = get_object_or_404(Event, pk=pk, status="published")
    joined = set(event.participants.values_list("pk", flat=True))
    if user.pk != event.creator_id and user.pk not in joined:
        raise PermissionDenied

    closed = event.lifecycle_status != "not_started" or (
        event.event_date is not None and event.event_date < timezone.now()
    )
    spots_left = max(event.quota - len(joined), 0)
    event_url = reverse("events:event_detail", args=[event.pk])

    following = set(user.following_set.values_list("following_id", flat=True))
    followers = set(user.followers_set.values_list("follower_id", flat=True))
    candidate_ids = (following | followers) - joined - {user.pk, event.creator_id}
    invited = set(
        Notification.objects.filter(recipient_id__in=candidate_ids, title=INVITE_TITLE, url=event_url)
        .values_list("recipient_id", flat=True)
    )

    if request.method == "POST":
        fallback = reverse("apps.gamification:event_invite", args=[event.pk])
        form = EventInviteForm(request.POST, candidates=candidate_ids, invited=invited, limit=INVITE_LIMIT)
        if closed:
            return _action_response(request, False, "Event ini sudah dimulai atau lewat, jadi tidak bisa mengajak teman lagi.", fallback)
        if not spots_left:
            return _action_response(request, False, "Kuota event sudah penuh.", fallback)
        if not form.is_valid():
            return _action_response(request, False, _first_form_error(form), fallback)

        chosen = form.cleaned_data["friends"]
        when = ""
        if event.event_date:
            start = timezone.localtime(event.event_date)
            when = f" pada {start:%d/%m/%Y} pukul {start:%H:%M}"
        message = f"{user.display_name or user.username} mengajakmu ikut event {event.title}{when}."
        Notification.objects.bulk_create([
            Notification(recipient=friend, category="event", title=INVITE_TITLE, message=message, url=event_url)
            for friend in get_user_model().objects.filter(pk__in=chosen)
            if notification_preference_enabled(friend, "notify_event_activity")
        ])
        return _action_response(
            request, True, f"Ajakan terkirim ke {len(chosen)} teman.", fallback, invited=chosen,
        )

    friends = [
        {
            "user": friend,
            "invited": friend.pk in invited,
            "relation": (
                "Saling mengikuti" if friend.pk in following and friend.pk in followers
                else "Kamu ikuti" if friend.pk in following
                else "Mengikutimu"
            ),
        }
        for friend in get_user_model().objects.filter(pk__in=candidate_ids, is_active=True).order_by("username")
    ]
    return render(
        request,
        "event_invite.html",
        {
            "event": event,
            "friends": friends,
            "closed": closed,
            "spots_left": spots_left,
            "invite_limit": INVITE_LIMIT,
        },
    )
