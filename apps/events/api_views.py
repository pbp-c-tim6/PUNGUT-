from datetime import timedelta

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import SAFE_METHODS, AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User, can_view_user_content

from .models import Event, EventComment, EventCommentLike, LocationReport
from .serializers import (
    EventCommentSerializer,
    EventListSerializer,
    EventSerializer,
    LocationReportSerializer,
    UserEventSerializer,
)


@api_view(['GET'])
@permission_classes([AllowAny])
def user_events_api(request, user_id):
    profile_user = get_object_or_404(User, pk=user_id)
    if not can_view_user_content(request.user, profile_user):
        return Response(
            {'detail': 'This profile is private.'},
            status=status.HTTP_403_FORBIDDEN,
        )

    visible_events = Q(status='published', is_archived=False)
    if request.user.is_authenticated:
        visible_events |= Q(
            status='draft',
            is_archived=False,
            creator=request.user,
        ) | (
            Q(is_archived=True)
            & (Q(creator=request.user) | Q(participants=request.user))
        )

    events = (
        Event.objects.filter(Q(creator=profile_user) | Q(participants=profile_user))
        .filter(visible_events)
        .select_related('creator')
        .annotate(participant_count=Count('participants', distinct=True))
        .distinct()
        .order_by('-event_date', '-created_at')
    )
    serializer = UserEventSerializer(
        events, many=True, context={'request': request},
    )
    return Response(serializer.data)


class EventApiPermission(BasePermission):
    """Public event information is readable; private event data belongs to its user."""

    def has_permission(self, request, view):
        return request.method in SAFE_METHODS or bool(
            request.user and request.user.is_authenticated
        )

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            if obj.is_archived:
                return obj.creator_id == request.user.pk or (
                    request.user.is_authenticated
                    and obj.participants.filter(pk=request.user.pk).exists()
                )
            if obj.status == 'draft':
                return request.user.is_authenticated and obj.creator_id == request.user.pk
            return obj.status == 'published'

        if not request.user.is_authenticated or obj.creator_id != request.user.pk:
            return False
        if obj.is_archived:
            return False
        if view.action in {'update', 'partial_update'}:
            return obj.lifecycle_status != 'completed'
        return True


class EventViewSet(viewsets.ModelViewSet):
    permission_classes = [EventApiPermission]

    def get_queryset(self):
        queryset = Event.objects.select_related('creator').annotate(
            participant_count=Count('participants', distinct=True),
        )
        if self.action == 'list':
            # Match the website: refresh time-based lifecycle state before filtering.
            candidates = Event.objects.filter(status='published', is_archived=False)
            for event in candidates.only(
                'id', 'status', 'is_archived', 'lifecycle_status', 'event_date',
                'event_end', 'completed_at', 'started_at',
            ).iterator():
                event.sync_lifecycle_status()

            now = timezone.now()
            queryset = queryset.filter(
                status='published',
                is_archived=False,
            ).filter(
                Q(lifecycle_status='ongoing')
                | Q(lifecycle_status='not_started', event_date__gte=now)
            )
            filter_value = self.request.query_params.get('filter')
            if filter_value == 'week':
                queryset = queryset.filter(
                    Q(lifecycle_status='ongoing')
                    | Q(event_date__date__lte=(now + timedelta(days=7)).date())
                )
            elif filter_value == 'beach':
                queryset = queryset.filter(category='beach')

            category = self.request.query_params.get('category')
            if category:
                queryset = queryset.filter(category=category)

            search = (
                self.request.query_params.get('q')
                or self.request.query_params.get('search')
                or ''
            ).strip()
            if search:
                queryset = queryset.filter(
                    Q(title__icontains=search)
                    | Q(location_name__icontains=search)
                    | Q(description__icontains=search)
                )

            if self.request.query_params.get('sort') == 'newest':
                return queryset.order_by('-created_at')
            return queryset.order_by('event_date', '-created_at')

        if self.action in {'update', 'partial_update', 'destroy'}:
            return queryset.filter(creator=self.request.user, is_archived=False)

        visible_events = Q(status='published', is_archived=False)
        if self.request.user.is_authenticated:
            visible_events |= Q(creator=self.request.user)
            visible_events |= Q(is_archived=True, participants=self.request.user)
        return queryset.filter(visible_events).distinct()

    def get_serializer_class(self):
        if self.action == 'list':
            return EventListSerializer
        return EventSerializer

    def perform_create(self, serializer):
        serializer.save(creator=self.request.user)

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        instance.sync_lifecycle_status()
        return Response(self.get_serializer(instance).data)

    def perform_destroy(self, instance):
        try:
            instance.archive(now=timezone.now())
        except DjangoValidationError as error:
            raise serializers.ValidationError({'detail': error.messages}) from error


class EventMineAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        events = Event.objects.filter(
            Q(creator=request.user) | Q(participants=request.user),
        ).distinct().select_related('creator')
        for event in events:
            event.sync_lifecycle_status()

        scope = request.query_params.get('scope')
        if scope == 'created':
            events = events.filter(creator=request.user)
        elif scope == 'joined':
            events = events.filter(participants=request.user).exclude(creator=request.user)
        events = events.annotate(participant_count=Count('participants', distinct=True))
        events = events.order_by('-event_date', '-created_at')
        return Response(EventSerializer(events, many=True, context={'request': request}).data)


class EventJoinAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        with transaction.atomic():
            event = get_object_or_404(
                Event.objects.select_for_update(),
                pk=pk,
                status='published',
                is_archived=False,
            )
            event.sync_lifecycle_status()
            if event.lifecycle_status != 'not_started':
                return Response(
                    {'detail': 'Pendaftaran event sudah ditutup.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if event.event_date is None or event.event_date <= timezone.now():
                return Response(
                    {'detail': 'Waktu event sudah berakhir dan pendaftaran ditutup.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if event.participants.filter(pk=request.user.pk).exists():
                return Response(EventSerializer(event, context={'request': request}).data)
            if event.participants.count() >= event.quota:
                return Response(
                    {'detail': 'Kuota event sudah penuh.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            event.participants.add(request.user)
        event.refresh_from_db()
        event.participant_count = event.participants.count()
        return Response(
            EventSerializer(event, context={'request': request}).data,
            status=status.HTTP_200_OK,
        )


class EventCancelJoinAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        with transaction.atomic():
            event = get_object_or_404(
                Event.objects.select_for_update(),
                pk=pk,
                is_archived=False,
            )
            event.sync_lifecycle_status()
            if event.creator_id == request.user.pk:
                message = 'Penyelenggara tidak dapat membatalkan status pemilik event.'
            elif not event.participants.filter(pk=request.user.pk).exists():
                message = 'Kamu belum bergabung sebagai peserta event ini.'
            elif not event.can_cancel_participation:
                message = 'Keikutsertaan tidak dapat dibatalkan setelah event selesai.'
            elif event.lifecycle_status == 'ongoing' and _has_event_activity(event, request.user):
                message = 'Keikutsertaan tidak dapat dibatalkan setelah aktivitas dikirim.'
            elif event.lifecycle_status not in ('not_started', 'ongoing'):
                message = 'Keikutsertaan event ini tidak dapat dibatalkan.'
            else:
                event.participants.remove(request.user)
                message = None

            if message:
                return Response({'detail': message}, status=status.HTTP_400_BAD_REQUEST)

        event.refresh_from_db()
        event.participant_count = event.participants.count()
        return Response(EventSerializer(event, context={'request': request}).data)


class EventLifecycleAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, action):
        with transaction.atomic():
            event = get_object_or_404(Event.objects.select_for_update(), pk=pk)
            if event.creator_id != request.user.pk:
                return Response(
                    {'detail': 'Hanya penyelenggara yang dapat mengubah status event.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
            try:
                if action == 'start':
                    event.start()
                elif action == 'complete':
                    event.complete()
                else:
                    return Response(status=status.HTTP_404_NOT_FOUND)
            except DjangoValidationError as error:
                return Response(
                    {'detail': error.messages[0]},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        return Response(EventSerializer(event, context={'request': request}).data)


class EventCommentsAPIView(APIView):
    def get_permissions(self):
        permission = IsAuthenticated if self.request.method == 'POST' else AllowAny
        return [permission()]

    def get(self, request, pk):
        event = _get_visible_event(request, pk)
        comments = event.comments.select_related('user').annotate(
            like_count=Count('likes', distinct=True),
        ).order_by('created_at')
        return Response(
            EventCommentSerializer(
                comments,
                many=True,
                context={'request': request},
            ).data
        )

    def post(self, request, pk):
        event = get_object_or_404(
            Event,
            pk=pk,
            status='published',
            is_archived=False,
        )
        serializer = EventCommentSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        comment = serializer.save(event=event, user=request.user)
        comment.like_count = 0
        return Response(
            EventCommentSerializer(comment, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )


class EventCommentLikeAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, comment_pk):
        event = get_object_or_404(
            Event,
            pk=pk,
            status='published',
            is_archived=False,
        )
        comment = get_object_or_404(EventComment, pk=comment_pk, event=event)
        like, created = EventCommentLike.objects.get_or_create(
            comment=comment,
            user=request.user,
        )
        if not created:
            like.delete()
        return Response({
            'liked': created,
            'total_likes': comment.likes.count(),
        })


class LocationReportApiPermission(BasePermission):
    """Reports are public to read; a signed-in reporter owns edits and deletion."""

    def has_permission(self, request, view):
        return request.method in SAFE_METHODS or bool(
            request.user and request.user.is_authenticated
        )


class LocationReportViewSet(viewsets.ModelViewSet):
    serializer_class = LocationReportSerializer
    permission_classes = [LocationReportApiPermission]
    queryset = LocationReport.objects.select_related('reporter', 'reviewed_by', 'event')

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action in {'update', 'partial_update', 'destroy'}:
            return queryset.filter(reporter=self.request.user)
        return queryset

    def create(self, request, *args, **kwargs):
        submission_key = request.data.get('submission_key')
        if submission_key:
            existing = LocationReport.objects.filter(
                reporter=request.user,
                submission_key=submission_key,
            ).first()
            if existing:
                data = self.get_serializer(existing).data
                return Response(data, status=status.HTTP_200_OK)
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        try:
            with transaction.atomic():
                serializer.save(reporter=self.request.user)
        except IntegrityError as error:
            raise serializers.ValidationError({
                'submission_key': 'Kunci pengiriman ini sudah pernah digunakan.'
            }) from error

    def perform_update(self, serializer):
        report = serializer.instance
        if report.verification_status == 'verified':
            serializer.save(
                verification_status='pending',
                reviewed_at=None,
                reviewed_by=None,
            )
        else:
            serializer.save()

    def perform_destroy(self, instance):
        if instance.verification_status == 'verified':
            raise serializers.ValidationError(
                {'detail': 'Laporan yang sudah diverifikasi tidak dapat dihapus.'}
            )
        instance.delete()


class LocationReportStatsAPIView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        reports = LocationReport.objects.all()
        return Response({
            'total_reports': reports.count(),
            'uncleaned_reports': reports.filter(cleanup_status='reported').count(),
            'cleaned_reports': reports.filter(cleanup_status='cleaned').count(),
        })


def _has_event_activity(event, user):
    # Local import avoids coupling module startup to Activity's Event relation.
    from apps.activity.models import ActivityLog

    return ActivityLog.objects.filter(event=event, user=user).exists()


def _get_visible_event(request, pk):
    visible_events = Q(status='published', is_archived=False)
    if request.user.is_authenticated:
        visible_events |= Q(creator=request.user)
        visible_events |= Q(is_archived=True, participants=request.user)
    return get_object_or_404(Event.objects.filter(visible_events).distinct(), pk=pk)
