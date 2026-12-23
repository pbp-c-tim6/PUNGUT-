from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.accounts.models import User, can_view_user_content
from .models import ActivityLog, Comment, Like
from .serializers import (
    ActivityCreateSerializer,
    ActivityLogListSerializer,
    CommentSerializer,
)


@api_view(["GET"])
@permission_classes([AllowAny])
def activity_feed_api(request):
    """GET /api/activity/
    Query params:
        - scope: all | following
        - has_photo: 1
        - min_likes: 1
        - min_waste: float (mis. 5.0)
        - q: kata kunci judul/lokasi
        - sort: created_desc | created_asc | likes_desc | views_desc
    """
    if request.user.is_authenticated:
        visible_users = User.objects.filter(
            Q(user_settings__isnull=True)
            | Q(user_settings__is_private=False)
            | Q(followers_set__follower=request.user)
        ).values("pk")
        public_filter = (
            (Q(user_id__in=visible_users) | Q(user=request.user))
            & (Q(event__isnull=True) | Q(verification_status="verified"))
        )
        own_pending_filter = Q(user=request.user, verification_status="pending")
        activities_filter = public_filter | own_pending_filter
    else:
        visible_users = User.objects.filter(
            Q(user_settings__isnull=True) | Q(user_settings__is_private=False)
        ).values("pk")
        activities_filter = (
            Q(user_id__in=visible_users)
            & (Q(event__isnull=True) | Q(verification_status="verified"))
        )

    qs = (
        ActivityLog.objects.filter(activities_filter)
        .select_related("user", "event")
        .prefetch_related("likes")
        .annotate(
            like_count=Count("likes", distinct=True),
            comment_count=Count("comments", distinct=True),
        )
    )

    scope = request.query_params.get("scope", "all")
    if scope == "following" and request.user.is_authenticated:
        following_ids = request.user.following.values_list("pk", flat=True)
        qs = qs.filter(user_id__in=following_ids)

    if request.query_params.get("has_photo") == "1":
        qs = qs.filter(
            Q(photo_file__isnull=False) & ~Q(photo_file="")
            | Q(photo__isnull=False) & ~Q(photo="")
        )

    if request.query_params.get("min_likes") == "1":
        qs = qs.filter(like_count__gte=1)

    min_waste = request.query_params.get("min_waste", "").strip()
    if min_waste:
        try:
            qs = qs.filter(waste_collected__gte=float(min_waste))
        except ValueError:
            pass

    query = request.query_params.get("q", "").strip()
    if query:
        qs = qs.filter(Q(title__icontains=query) | Q(location__icontains=query))

    sort = request.query_params.get("sort", "created_desc")
    sort_mapping = {
        "created_desc": ("-created_at",),
        "created_asc": ("created_at",),
        "likes_desc": ("-like_count", "-created_at"),
        "views_desc": ("-views_count", "-created_at"),
    }
    qs = qs.order_by(*sort_mapping.get(sort, ("-created_at",)))

    serializer = ActivityLogListSerializer(qs, many=True, context={"request": request})
    return Response(serializer.data)


@api_view(["GET"])
@permission_classes([AllowAny])
def user_activities_api(request, user_id):
    profile_user = get_object_or_404(User, pk=user_id)
    if not can_view_user_content(request.user, profile_user):
        return Response(
            {"detail": "This profile is private."},
            status=status.HTTP_403_FORBIDDEN,
        )

    visible_activities = Q(event__isnull=True) | Q(verification_status="verified")
    if request.user.is_authenticated and request.user.pk == profile_user.pk:
        visible_activities |= Q(verification_status="pending")

    activities = (
        ActivityLog.objects.filter(user=profile_user)
        .filter(visible_activities)
        .select_related("user", "event")
        .prefetch_related("likes")
        .annotate(
            like_count=Count("likes", distinct=True),
            comment_count=Count("comments", distinct=True),
        )
        .order_by("-created_at")
    )
    serializer = ActivityLogListSerializer(
        activities, many=True, context={"request": request}
    )
    return Response(serializer.data)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def activity_create_api(request):
    """POST /api/activity/create/"""
    serializer = ActivityCreateSerializer(data=request.data, context={"request": request})
    if serializer.is_valid():
        activity = serializer.save()
        detail_serializer = ActivityLogListSerializer(activity, context={"request": request})
        return Response(detail_serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(["GET", "DELETE"])
@permission_classes([AllowAny])
def activity_detail_api(request, pk):
    """GET /api/activity/<pk>/ -> detail
    DELETE /api/activity/<pk>/ -> delete activity (requires auth & ownership)
    """
    activity = get_object_or_404(
        ActivityLog.objects.select_related("user", "event").annotate(
            like_count=Count("likes", distinct=True),
            comment_count=Count("comments", distinct=True),
        ),
        pk=pk,
    )

    if request.method == "GET":
        if not can_view_user_content(request.user, activity.user):
            return Response({"detail": "Profil ini private."}, status=status.HTTP_403_FORBIDDEN)
        # Sama dengan feed: aktivitas event yang belum diverifikasi hanya untuk pemilik dan penyelenggara.
        is_owner = request.user.is_authenticated and activity.user_id == request.user.pk
        is_host = request.user.is_authenticated and activity.event_id and activity.event.creator_id == request.user.pk
        if activity.event_id and activity.verification_status != "verified" and not (is_owner or is_host):
            return Response({"detail": "Aktivitas tidak ditemukan."}, status=status.HTTP_404_NOT_FOUND)
        ActivityLog.objects.filter(pk=activity.pk).update(
            views_count=F("views_count") + 1
        )
        activity.views_count += 1
        serializer = ActivityLogListSerializer(activity, context={"request": request})
        return Response(serializer.data)

    if not request.user.is_authenticated:
        return Response({"detail": "Autentikasi diperlukan."}, status=status.HTTP_401_UNAUTHORIZED)

    if not activity.can_be_deleted_by(request.user):
        if activity.user_id == request.user.pk and activity.verification_status == "verified":
            error_msg = "Aktivitas yang telah diverifikasi tidak dapat dihapus."
        else:
            error_msg = "Tidak memiliki izin untuk menghapus aktivitas ini."
        return Response({"detail": error_msg}, status=status.HTTP_403_FORBIDDEN)

    activity.delete()
    return Response({"status": "deleted"}, status=status.HTTP_200_OK)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def activity_like_api(request, pk):
    """POST /api/activity/<pk>/like/"""
    activity = get_object_or_404(ActivityLog, pk=pk)
    like_obj = Like.objects.filter(user=request.user, activity=activity).first()
    if like_obj:
        like_obj.delete()
        liked = False
    else:
        Like.objects.create(user=request.user, activity=activity)
        liked = True

    return Response({
        "liked": liked,
        "total_likes": activity.likes.count(),
    })


@api_view(["GET", "POST"])
def comments_api(request, pk):
    """GET /api/activity/<pk>/comments/  -> list comments
    POST /api/activity/<pk>/comments/ -> create comment (requires auth)
    """
    activity = get_object_or_404(ActivityLog, pk=pk)

    if request.method == "GET":
        comments = (
            activity.comments.filter(parent=None)
            .select_related("user")
            .prefetch_related("replies__user", "likes")
            .order_by("created_at")
        )
        serializer = CommentSerializer(comments, many=True, context={"request": request})
        return Response(serializer.data)

    if not request.user.is_authenticated:
        return Response({"detail": "Autentikasi diperlukan."}, status=status.HTTP_401_UNAUTHORIZED)

    content = request.data.get("content", "").strip()
    if not content:
        return Response({"content": ["Komentar tidak boleh kosong."]}, status=status.HTTP_400_BAD_REQUEST)

    parent_id = request.data.get("parent")
    parent_comment = None
    if parent_id:
        parent_comment = activity.comments.filter(pk=parent_id).first()
        if parent_comment and parent_comment.parent_id is not None:
            parent_comment = parent_comment.parent

    comment = Comment.objects.create(
        user=request.user,
        activity=activity,
        content=content,
        parent=parent_comment,
    )
    serializer = CommentSerializer(comment, context={"request": request})
    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def comment_like_api(request, comment_pk):
    """POST /api/activity/comments/<comment_pk>/like/"""
    comment = get_object_or_404(Comment, pk=comment_pk)
    if comment.likes.filter(pk=request.user.pk).exists():
        comment.likes.remove(request.user)
        liked = False
    else:
        comment.likes.add(request.user)
        liked = True
    return Response({
        "liked": liked,
        "total_likes": comment.likes.count(),
    })
