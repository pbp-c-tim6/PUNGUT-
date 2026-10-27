from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import render
from django.utils import timezone

from apps.activity.models import ActivityLog
from apps.events.models import Event

# metric None = data belum tersedia, lencana selalu terkunci
BADGES = [
    {"name": "First pickup", "description": "Selesaikan clean-up pertamamu", "tone": 1, "metric": "cleanups", "target": 1, "unit": "clean-up"},
    {"name": "River guardian", "description": "Kumpulkan 25 kg di sekitar perairan", "tone": 2, "metric": None, "target": 25, "unit": "kg"},
    {"name": "Team player", "description": "Ikuti 5 event kelompok", "tone": 3, "metric": None, "target": 5, "unit": "event"},
    {"name": "Streak starter", "description": "Bersih-bersih 3 minggu berturut-turut", "tone": 4, "metric": "week_streak", "target": 3, "unit": "minggu"},
    {"name": "Century club", "description": "Kumpulkan total 100 kg", "tone": 1, "metric": None, "target": 100, "unit": "kg"},
    {"name": "Event host", "description": "Selenggarakan 3 event clean-up", "tone": 2, "metric": "hosted", "target": 3, "unit": "event"},
    {"name": "Neighborhood hero", "description": "Raih 500 poin komunitas", "tone": 3, "metric": None, "target": 500, "unit": "poin"},
    {"name": "Early bird", "description": "Ikuti 10 clean-up pagi", "tone": 4, "metric": None, "target": 10, "unit": "event"},
    {"name": "Eco-warrior", "description": "Kumpulkan total 500 kg", "tone": 1, "metric": None, "target": 500, "unit": "kg"},
    {"name": "Community champ", "description": "Selenggarakan 10 event clean-up", "tone": 2, "metric": "hosted", "target": 10, "unit": "event"},
    {"name": "Zero waste", "description": "Pilah 100 kg sampah daur ulang", "tone": 3, "metric": None, "target": 100, "unit": "kg"},
    {"name": "Legend", "description": "Masuk 10 besar leaderboard", "tone": 4, "metric": "top_ten", "target": 1, "unit": None},
]


def _longest_week_streak(user):
    weeks = ActivityLog.objects.filter(user=user).dates("created_at", "week")
    longest = run = 0
    previous = None
    for week in weeks:
        run = run + 1 if previous and week - previous == timedelta(weeks=1) else 1
        longest = max(longest, run)
        previous = week
    return longest


def _in_top_ten(cleanups):
    if not cleanups:
        return 0
    ahead = (
        ActivityLog.objects.values("user")
        .annotate(total=Count("id"))
        .filter(total__gt=cleanups)
        .count()
    )
    return int(ahead < 10)


def badge_progress(user):
    cleanups = ActivityLog.objects.filter(user=user).count()
    stats = {
        "cleanups": cleanups,
        "hosted": Event.objects.filter(creator=user).count(),
        "week_streak": _longest_week_streak(user),
        "top_ten": _in_top_ten(cleanups),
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

    activities = ActivityLog.objects.all()

    if period == "month":
        start = timezone.localdate().replace(day=1)
        activities = activities.filter(created_at__date__gte=start)

    stats = (
        activities.values("user_id", "user__username", "user__display_name")
        .annotate(cleanups=Count("id"))
        .order_by("-cleanups", "user__username")
    )

    rows = []
    for rank, entry in enumerate(stats, start=1):
        name = entry["user__display_name"] or entry["user__username"]
        rows.append({
            "rank": rank,
            "user_id": entry["user_id"],
            "name": name,
            "initials": "".join(part[0] for part in name.split()[:2]).upper(),
            "cleanups": entry["cleanups"],
            "impact_kg": 0,
            "points": 0,
        })

    return render(
        request,
        "leaderboard.html",
        {
            "period": period,
            "rows": rows,
            "top_three": rows[:3],
            "participant_count": len(rows),
        },
    )


@login_required
def badges(request):
    all_badges = badge_progress(request.user)
    earned = [b for b in all_badges if b["earned"]]
    locked = [b for b in all_badges if not b["earned"]]

    status = request.GET.get("status", "all")
    if status == "earned":
        shown = earned
    elif status == "locked":
        shown = locked
    else:
        status = "all"
        shown = all_badges

    candidates = [b for b in locked if b["current"] is not None and b["unit"]]
    next_badge = max(candidates, key=lambda b: b["current"] / b["target"], default=None)

    return render(
        request,
        "badges.html",
        {
            "badges": shown,
            "status": status,
            "earned_count": len(earned),
            "locked_count": len(locked),
            "total_count": len(all_badges),
            "percent": round(len(earned) * 100 / len(all_badges)),
            "next_badge": next_badge,
        },
    )
