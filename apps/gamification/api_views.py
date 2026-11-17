"""API modul 5 (Gamifikasi & Notifikasi) untuk aplikasi Flutter.

Logika perhitungan memakai fungsi yang sama dengan halaman web,
jadi angka di aplikasi dan di situs selalu sama.
"""

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .models import Notification
from .serializers import LeaderboardRowSerializer, NotificationSerializer
from .services import send_event_reminders, verified_waste_leaders
from .views import NOTIFICATION_FILTERS, NOTIFICATION_LIMIT

LEADERBOARD_PERIODS = ("month", "all", "neighborhood")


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
