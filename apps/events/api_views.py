from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.models import User, can_view_user_content

from .models import Event
from .serializers import UserEventSerializer


@api_view(["GET"])
@permission_classes([AllowAny])
def user_events_api(request, user_id):
    profile_user = get_object_or_404(User, pk=user_id)
    if not can_view_user_content(request.user, profile_user):
        return Response(
            {"detail": "This profile is private."},
            status=status.HTTP_403_FORBIDDEN,
        )

    visible_events = Q(status="published", is_archived=False)
    if request.user.is_authenticated:
        visible_events |= Q(
            status="draft",
            is_archived=False,
            creator=request.user,
        ) | (
            Q(is_archived=True)
            & (Q(creator=request.user) | Q(participants=request.user))
        )

    events = (
        Event.objects.filter(Q(creator=profile_user) | Q(participants=profile_user))
        .filter(visible_events)
        .select_related("creator")
        .annotate(participant_count=Count("participants", distinct=True))
        .distinct()
        .order_by("-event_date", "-created_at")
    )
    serializer = UserEventSerializer(
        events, many=True, context={"request": request}
    )
    return Response(serializer.data)
