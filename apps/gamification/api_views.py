"""API modul 5 (Gamifikasi & Notifikasi) untuk aplikasi Flutter.

Logika perhitungan memakai fungsi yang sama dengan halaman web,
jadi angka di aplikasi dan di situs selalu sama.
"""

from urllib.parse import urlencode

from django.core import signing
from django.core.paginator import Paginator
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from apps.accounts.models import User, can_view_user_content
from apps.events.models import LocationReport

from .models import Notification
from .serializers import (
    AdminContentSerializer,
    AdminDaySerializer,
    AdminStatusSerializer,
    AdminUserSerializer,
    BadgeSerializer,
    LeaderboardRowSerializer,
    ModerationReportSerializer,
    NotificationSerializer,
    RecentActivitySerializer,
    UpcomingEventSerializer,
)
from .services import (
    admin_summary,
    moderation_queue,
    review_report,
    send_event_reminders,
    toggle_user_active,
    user_counts,
    user_list,
    user_waste_totals,
    verified_waste_leaders,
)
from .views import (
    DELETE_REASONS,
    NOTIFICATION_FILTERS,
    NOTIFICATION_LIMIT,
    USERS_PER_PAGE,
    badge_progress,
    content_counts,
    content_listing,
    delete_content,
    reports_csv_response,
    week_streak,
)

EXPORT_SALT = "pungut.admin-export"
EXPORT_MAX_AGE = 300  # detik

LEADERBOARD_PERIODS = ("month", "all", "neighborhood")


def _badge_response(user):
    streak = week_streak(user)
    all_badges = badge_progress(user, streak)
    earned_count = sum(b["earned"] for b in all_badges)
    candidates = [b for b in all_badges if not b["earned"] and b["current"] is not None and b["unit"]]
    next_badge = max(candidates, key=lambda b: b["current"] / b["target"], default=None)

    return {
        "earned_count": earned_count,
        "total_count": len(all_badges),
        "percent": round(earned_count * 100 / len(all_badges)),
        "next_badge": BadgeSerializer(next_badge).data if next_badge else None,
        "streak": streak,
        "results": BadgeSerializer(all_badges, many=True).data,
    }


@api_view(["GET"])
@permission_classes([AllowAny])
def leaderboard(request):
    """GET /api/gamification/leaderboard/?period=month|all|neighborhood"""
    period = request.query_params.get("period", "month")
    if period not in LEADERBOARD_PERIODS:
        period = "month"

    since = timezone.localdate().replace(day=1) if period == "month" else None
    neighborhood = None
    if period == "neighborhood" and request.user.is_authenticated:
        neighborhood = getattr(request.user, "neighborhood", "") or None

    # Filter "lingkungan" butuh user login yang sudah mengisi lingkungannya.
    needs_neighborhood = period == "neighborhood" and not neighborhood
    leaders = [] if needs_neighborhood else verified_waste_leaders(since=since, neighborhood=neighborhood)
    rows = LeaderboardRowSerializer(leaders, many=True, context={"request": request}).data

    return Response({
        "period": period,
        "needs_neighborhood": needs_neighborhood,
        "participant_count": len(rows),
        "total_waste_kg": round(sum(r["impact_kg"] for r in rows), 2),
        "total_points": sum(r["points"] for r in rows),
        "results": rows,
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def badges(request):
    """GET /api/gamification/badges/"""
    return Response(_badge_response(request.user))


@api_view(["GET"])
@permission_classes([AllowAny])
def user_badges_api(request, user_id):
    user = get_object_or_404(User, pk=user_id)
    if not can_view_user_content(request.user, user):
        return Response(
            {"detail": "This profile is private."},
            status=403,
        )
    return Response(_badge_response(user))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def me(request):
    """GET /api/gamification/me/"""
    user = request.user
    streak = week_streak(user)
    all_badges = badge_progress(user, streak)
    earned = [b for b in all_badges if b["earned"]]
    totals = user_waste_totals(user)
    leaders = verified_waste_leaders()
    upcoming = (
        user.joined_events.filter(status="published", event_date__gte=timezone.now())
        .exclude(lifecycle_status="completed")
        .order_by("event_date")[:3]
    )

    return Response({
        "total_kg": float(totals["total_kg"]),
        "cleanups": totals["contributions"],
        "pending_reports": (
            LocationReport.objects.filter(reporter=user, verification_status="pending").count()
            + user.activities.filter(verification_status="pending").count()
        ),
        "joined_count": user.joined_events.count(),
        "rank": next((l["rank"] for l in leaders if l["user_id"] == user.id), None),
        "leader_count": len(leaders),
        "streak": streak,
        "earned_count": len(earned),
        "badge_total": len(all_badges),
        "earned_badges": BadgeSerializer(earned[:4], many=True).data,
        "upcoming_events": UpcomingEventSerializer(upcoming, many=True).data,
        "recent_activities": RecentActivitySerializer(user.activities.order_by("-created_at")[:5], many=True).data,
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def notifications(request):
    """GET /api/gamification/notifications/?filter=all|unread|event|report|community"""
    selected = request.query_params.get("filter", "all")
    if selected not in NOTIFICATION_FILTERS:
        selected = "all"

    send_event_reminders(request.user)
    mine = request.user.notifications.all()
    shown = mine.filter(NOTIFICATION_FILTERS[selected]) if selected != "all" else mine

    return Response({
        "filter": selected,
        "unread_count": mine.filter(is_read=False).count(),
        "results": NotificationSerializer(shown[:NOTIFICATION_LIMIT], many=True).data,
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def notification_read(request, pk):
    """POST /api/gamification/notifications/<id>/read/"""
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=["is_read"])
    return Response(NotificationSerializer(notification).data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def notifications_read_all(request):
    """POST /api/gamification/notifications/read-all/"""
    updated = request.user.notifications.filter(is_read=False).update(is_read=True)
    return Response({"updated": updated, "unread_count": 0})


@api_view(["GET"])
@permission_classes([IsAdminUser])
def admin_summary_api(request):
    """GET /api/gamification/admin/summary/"""
    summary = admin_summary()
    return Response({
        **summary,
        "week": AdminDaySerializer(summary["week"], many=True).data,
        "report_status": AdminStatusSerializer(summary["report_status"], many=True).data,
        "attention": ModerationReportSerializer(summary["attention"], many=True).data,
    })


@api_view(["GET"])
@permission_classes([IsAdminUser])
def admin_moderation_api(request):
    """GET /api/gamification/admin/moderation/?status=pending|high|rejected|resolved&sort=oldest|newest"""
    queue = moderation_queue(request.query_params.get("status"), request.query_params.get("sort"))
    reports = queue.pop("reports")
    return Response({**queue, "results": ModerationReportSerializer(reports, many=True).data})


@api_view(["POST"])
@permission_classes([IsAdminUser])
def admin_moderation_decide_api(request, pk, decision):
    """POST /api/gamification/admin/moderation/<id>/verify|reject/  body: {collected_weight_kg}"""
    if not isinstance(request.data, dict):
        return Response({"detail": "Data yang dikirim tidak valid."}, status=400)
    _, message, status = review_report(pk, decision, request.user, request.data)
    return Response({"detail": message}, status=status)


@api_view(["GET"])
@permission_classes([IsAdminUser])
def admin_users_api(request):
    """GET /api/gamification/admin/users/?q=&status=all|active|banned&page="""
    users, query, status = user_list(request.query_params.get("q"), request.query_params.get("status"))
    page = Paginator(users, USERS_PER_PAGE).get_page(request.query_params.get("page"))
    return Response({
        "query": query,
        "status": status,
        "counts": user_counts(),
        "page": page.number,
        "num_pages": page.paginator.num_pages,
        "results": AdminUserSerializer(page.object_list, many=True).data,
    })


@api_view(["POST"])
@permission_classes([IsAdminUser])
def admin_user_toggle_api(request, pk):
    """POST /api/gamification/admin/users/<id>/toggle-active/"""
    target, message, status = toggle_user_active(pk, request.user)
    if status != 200:
        return Response({"detail": message}, status=status)
    return Response({"detail": message, "user": AdminUserSerializer(target).data, "counts": user_counts()})


@api_view(["GET"])
@permission_classes([IsAdminUser])
def admin_content_api(request):
    """GET /api/gamification/admin/content/?type=activity|comment|event_comment&q=&page="""
    listing = content_listing(
        request.user,
        request.query_params.get("type", "activity"),
        request.query_params.get("q"),
        request.query_params.get("page"),
    )
    page = listing["page"]
    return Response({
        "type": listing["kind"],
        "query": listing["query"],
        "kinds": listing["kinds"],
        "reasons": DELETE_REASONS,
        "page": page.number,
        "num_pages": page.paginator.num_pages,
        "results": AdminContentSerializer(listing["rows"], many=True).data,
    })


@api_view(["POST"])
@permission_classes([IsAdminUser])
def admin_content_delete_api(request, kind, pk):
    """POST /api/gamification/admin/content/<type>/<id>/delete/  body: {reason}"""
    if not isinstance(request.data, dict):
        return Response({"detail": "Data yang dikirim tidak valid."}, status=400)
    ok, message, status = delete_content(request.user, kind, pk, request.data)
    if not ok:
        return Response({"detail": message}, status=status)
    return Response({"detail": message, "counts": content_counts()})


@api_view(["POST"])
@permission_classes([IsAdminUser])
def admin_export_link_api(request):
    """POST /api/gamification/admin/export-link/ -> tautan CSV untuk dibuka di browser (berlaku 5 menit)."""
    token = signing.dumps(request.user.pk, salt=EXPORT_SALT)
    url = f"{reverse('api_admin_export')}?{urlencode({'token': token})}"
    return Response({"url": url, "expires_in": EXPORT_MAX_AGE})


@require_GET
def admin_export_api(request):
    """GET /api/gamification/admin/export/?token=

    Dibuka di browser HP, yang tidak membawa token login aplikasi,
    jadi aksesnya lewat token bertanda tangan dari admin_export_link_api.
    """
    try:
        user_id = signing.loads(request.GET.get("token", ""), salt=EXPORT_SALT, max_age=EXPORT_MAX_AGE)
    except signing.BadSignature:
        return HttpResponseForbidden("Tautan export tidak valid atau sudah kedaluwarsa.")
    if not User.objects.filter(pk=user_id, is_active=True, is_staff=True).exists():
        return HttpResponseForbidden("Tautan export tidak valid atau sudah kedaluwarsa.")
    return reports_csv_response()
