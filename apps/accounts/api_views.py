from typing import cast

from django.contrib.auth import update_session_auth_hash
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .models import Follow, FollowRequest, User, UserSettings, can_view_user_content
from .views import toggle_follow_relationship
from .serializers import (
    PasswordChangeData,
    PasswordChangeSerializer,
    UserProfileSerializer,
    UserRegistrationSerializer,
    UserSettingsSerializer,
)


def _profile_response(user, request):
    return UserProfileSerializer(user, context={"request": request}).data


@api_view(["POST"])
@permission_classes([AllowAny])
def register_api(request):
    serializer = UserRegistrationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    user = serializer.save()
    return Response(_profile_response(user, request), status=status.HTTP_201_CREATED)


@api_view(["GET"])
@permission_classes([AllowAny])
def profile_list_api(request):
    users = User.objects.all().order_by("username")
    query = request.query_params.get("q", "").strip()
    if query:
        users = users.filter(
            Q(username__icontains=query)
            | Q(display_name__icontains=query)
        )
    serializer = UserProfileSerializer(
        users, many=True, context={"request": request}
    )
    return Response(serializer.data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def profile_preview_api(request, user_id):
    profile_user = get_object_or_404(User, pk=user_id)
    is_private = UserSettings.objects.filter(
        user_id=profile_user.pk,
    ).values_list("is_private", flat=True).first()
    display_name = (
        profile_user.display_name
        or profile_user.get_full_name()
        or profile_user.username
    )
    return Response({
        "id": profile_user.pk,
        "username": profile_user.username,
        "display_name": display_name,
        "is_private": bool(is_private),
        "is_following": Follow.objects.filter(
            follower=request.user,
            following=profile_user,
        ).exists(),
        "is_follow_request_pending": FollowRequest.objects.filter(
            requester=request.user,
            following=profile_user,
        ).exists(),
    })


@api_view(["GET", "POST", "PATCH", "PUT"])
@permission_classes([AllowAny])
def profile_api(request, user_id):
    profile_user = get_object_or_404(User, pk=user_id)

    if request.method == "GET":
        if not can_view_user_content(request.user, profile_user):
            return Response(
                {"detail": "This profile is private."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(_profile_response(profile_user, request))

    if not request.user.is_authenticated:
        return Response(
            {"detail": "Authentication credentials were not provided."},
            status=status.HTTP_401_UNAUTHORIZED,
        )
    if request.user.pk != profile_user.pk:
        return Response(
            {"detail": "You can only edit your own profile."},
            status=status.HTTP_403_FORBIDDEN,
        )

    serializer = UserProfileSerializer(
        profile_user,
        data=request.data,
        partial=request.method in {"PATCH", "POST"},
        context={"request": request},
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(["GET"])
@permission_classes([AllowAny])
def followers_api(request, user_id):
    profile_user = get_object_or_404(User, pk=user_id)
    if not can_view_user_content(request.user, profile_user):
        return Response(
            {"detail": "This profile is private."},
            status=status.HTTP_403_FORBIDDEN,
        )

    users = profile_user.followers.all().order_by("username")
    serializer = UserProfileSerializer(
        users, many=True, context={"request": request}
    )
    return Response(serializer.data)


@api_view(["GET"])
@permission_classes([AllowAny])
def following_api(request, user_id):
    profile_user = get_object_or_404(User, pk=user_id)
    if not can_view_user_content(request.user, profile_user):
        return Response(
            {"detail": "This profile is private."},
            status=status.HTTP_403_FORBIDDEN,
        )

    users = profile_user.following.all().order_by("username")
    serializer = UserProfileSerializer(
        users, many=True, context={"request": request}
    )
    return Response(serializer.data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def follow_api(request, user_id):
    profile_user = get_object_or_404(User, pk=user_id)
    if request.user.pk == profile_user.pk:
        return Response(
            {"detail": "You cannot follow yourself."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    is_following, request_pending = toggle_follow_relationship(
        request.user,
        profile_user,
    )

    return Response({
        "is_following": is_following,
        "request_pending": request_pending,
        "follower_count": profile_user.followers_set.count(),
    })


@api_view(["GET", "PUT", "PATCH"])
@permission_classes([IsAuthenticated])
def settings_api(request):
    user_settings, _ = UserSettings.objects.get_or_create(user=request.user)
    if request.method == "GET":
        return Response(UserSettingsSerializer(user_settings).data)

    serializer = UserSettingsSerializer(
        user_settings,
        data=request.data,
        partial=request.method == "PATCH",
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def change_password_api(request):
    serializer = PasswordChangeSerializer(
        data=request.data,
        context={"request": request},
    )
    serializer.is_valid(raise_exception=True)
    password_data = cast(PasswordChangeData, serializer.validated_data)
    request.user.set_password(password_data["new_password"])
    request.user.save(update_fields=["password"])
    update_session_auth_hash(request, request.user)
    return Response({"detail": "Password changed successfully."})
