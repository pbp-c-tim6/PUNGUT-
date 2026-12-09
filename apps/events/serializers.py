from decimal import Decimal
from uuid import UUID

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import serializers

from .models import Event, EventComment, LocationReport, validate_report_photo


class EventSerializer(serializers.ModelSerializer):
    organizer = serializers.CharField(source='creator.username', read_only=True)
    organizer_display_name = serializers.SerializerMethodField()
    category_label = serializers.CharField(source='get_category_display', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    lifecycle_status_label = serializers.CharField(
        source='get_lifecycle_status_display',
        read_only=True,
    )
    participant_count = serializers.SerializerMethodField()
    is_joined = serializers.SerializerMethodField()
    is_owner = serializers.SerializerMethodField()
    can_join = serializers.SerializerMethodField()
    can_cancel_join = serializers.SerializerMethodField()

    class Meta:
        model = Event
        fields = [
            'id',
            'title',
            'description',
            'location_name',
            'latitude',
            'longitude',
            'event_date',
            'event_end',
            'quota',
            'category',
            'category_label',
            'status',
            'status_label',
            'cover_image',
            'organizer_notes',
            'lifecycle_status',
            'lifecycle_status_label',
            'is_archived',
            'started_at',
            'completed_at',
            'organizer',
            'organizer_display_name',
            'participant_count',
            'is_joined',
            'is_owner',
            'can_join',
            'can_cancel_join',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'category_label',
            'status_label',
            'lifecycle_status',
            'lifecycle_status_label',
            'is_archived',
            'started_at',
            'completed_at',
            'organizer',
            'organizer_display_name',
            'participant_count',
            'is_joined',
            'is_owner',
            'can_join',
            'can_cancel_join',
            'created_at',
            'updated_at',
        ]

    protected_relation_inputs = {
        'creator', 'participants', 'lifecycle_status', 'is_archived',
        'started_at', 'completed_at',
    }

    def to_internal_value(self, data):
        if hasattr(data, 'keys'):
            protected = self.protected_relation_inputs.intersection(data.keys())
            if protected:
                raise serializers.ValidationError({
                    field: 'Relasi ini dikelola oleh server.'
                    for field in sorted(protected)
                })
        return super().to_internal_value(data)

    def get_organizer_display_name(self, event):
        return getattr(event.creator, 'display_name', '') or event.creator.username

    def get_participant_count(self, event):
        return getattr(event, 'participant_count', event.participants.count())

    def get_is_joined(self, event):
        user = self.context['request'].user
        return bool(
            user.is_authenticated
            and event.participants.filter(pk=user.pk).exists()
        )

    def get_is_owner(self, event):
        user = self.context['request'].user
        return bool(user.is_authenticated and event.creator_id == user.pk)

    def get_can_join(self, event):
        user = self.context['request'].user
        joined = bool(
            user.is_authenticated
            and event.participants.filter(pk=user.pk).exists()
        )
        return bool(
            event.status == 'published'
            and not event.is_archived
            and event.lifecycle_status == 'not_started'
            and event.event_date
            and event.event_date > timezone.now()
            and event.participants.count() < event.quota
            and not joined
            and (not user.is_authenticated or event.creator_id != user.pk)
        )

    def get_can_cancel_join(self, event):
        user = self.context['request'].user
        joined = bool(
            user.is_authenticated
            and event.participants.filter(pk=user.pk).exists()
        )
        if not joined or event.creator_id == user.pk or not event.can_cancel_participation:
            return False
        if event.lifecycle_status == 'ongoing':
            from apps.activity.models import ActivityLog

            if ActivityLog.objects.filter(event=event, user=user).exists():
                return False
        return event.lifecycle_status in {'not_started', 'ongoing'}

    def validate_cover_image(self, image):
        if image:
            allowed_types = {'image/jpeg', 'image/png', 'image/webp'}
            if image.content_type not in allowed_types or image.size > 5 * 1024 * 1024:
                raise serializers.ValidationError(
                    'Unggah JPG, PNG, atau WebP dengan ukuran maksimal 5 MB.'
                )
        return image

    def validate(self, attrs):
        instance = self.instance
        if instance and instance.lifecycle_status == 'ongoing':
            disallowed = set(attrs) - {'description', 'organizer_notes'}
            if disallowed:
                raise serializers.ValidationError({
                    field: 'Saat event berlangsung, hanya deskripsi dan catatan yang dapat diubah.'
                    for field in sorted(disallowed)
                })

        if instance and instance.status == 'published' and attrs.get('status') == 'draft':
            raise serializers.ValidationError({
                'status': 'Event yang sudah dipublikasikan tidak dapat dikembalikan menjadi draf.'
            })

        event_date = attrs.get('event_date', instance.event_date if instance else None)
        event_end = attrs.get('event_end', instance.event_end if instance else None)
        location_name = attrs.get(
            'location_name', instance.location_name if instance else '',
        )
        description = attrs.get('description', instance.description if instance else '')
        status = attrs.get('status', instance.status if instance else 'published')
        latitude = attrs.get('latitude', instance.latitude if instance else None)
        longitude = attrs.get('longitude', instance.longitude if instance else None)
        quota = attrs.get('quota', instance.quota if instance else None)

        errors = {}
        if event_end and not event_date:
            errors['event_end'] = 'Waktu selesai memerlukan waktu mulai event.'
        elif event_date and event_end and event_end <= event_date:
            errors['event_end'] = 'Waktu selesai harus setelah waktu mulai.'

        if (latitude is None) != (longitude is None):
            message = 'Latitude dan longitude harus diisi bersama.'
            errors['latitude'] = message
            errors['longitude'] = message
        if latitude is not None and not -90 <= latitude <= 90:
            errors['latitude'] = 'Latitude harus berada di antara -90 dan 90.'
        if longitude is not None and not -180 <= longitude <= 180:
            errors['longitude'] = 'Longitude harus berada di antara -180 dan 180.'

        if instance and quota is not None and quota < instance.participants.count():
            errors['quota'] = 'Kuota tidak boleh lebih kecil daripada jumlah peserta.'

        if status == 'published':
            if not event_date:
                errors['event_date'] = 'Jadwal mulai wajib diisi untuk event terpublikasi.'
            if not location_name:
                errors['location_name'] = 'Lokasi wajib diisi untuk event terpublikasi.'
            if not description:
                errors['description'] = 'Deskripsi wajib diisi untuk event terpublikasi.'

            publishing_draft = bool(
                instance and instance.status == 'draft' and status == 'published'
            )
            start_changed = instance is None or event_date != instance.event_date
            if event_date and (start_changed or publishing_draft) and event_date <= timezone.now():
                errors['event_date'] = 'Tanggal dan jam event harus di masa depan.'

        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class EventListSerializer(EventSerializer):
    """List uses the same factual fields as detail for mobile event cards."""

    class Meta(EventSerializer.Meta):
        fields = [
            'id',
            'title',
            'description',
            'location_name',
            'latitude',
            'longitude',
            'event_date',
            'event_end',
            'quota',
            'category',
            'category_label',
            'cover_image',
            'status',
            'status_label',
            'lifecycle_status',
            'lifecycle_status_label',
            'organizer',
            'organizer_display_name',
            'participant_count',
            'is_joined',
            'is_owner',
            'can_join',
            'can_cancel_join',
        ]
        read_only_fields = fields


class LocationReportSerializer(serializers.ModelSerializer):
    reporter = serializers.CharField(source='reporter.username', read_only=True)
    reporter_display_name = serializers.SerializerMethodField()
    is_owner = serializers.SerializerMethodField()
    category_label = serializers.CharField(source='get_category_display', read_only=True)
    urgency_label = serializers.CharField(source='get_urgency_display', read_only=True)
    cleanup_status_label = serializers.CharField(
        source='get_cleanup_status_display',
        read_only=True,
    )
    verification_status_label = serializers.CharField(
        source='get_verification_status_display',
        read_only=True,
    )
    is_verified_contribution = serializers.BooleanField(read_only=True)
    submission_key = serializers.CharField(max_length=36, required=True)
    collected_weight_kg = serializers.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal('0.01'),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = LocationReport
        fields = [
            'id',
            'reporter',
            'reporter_display_name',
            'is_owner',
            'title',
            'location_name',
            'description',
            'category',
            'category_label',
            'urgency',
            'urgency_label',
            'latitude',
            'longitude',
            'photo',
            'photo_file',
            'cleanup_status',
            'cleanup_status_label',
            'collected_weight_kg',
            'cleanup_notes',
            'verification_status',
            'verification_status_label',
            'reviewed_at',
            'event',
            'submission_key',
            'is_verified_contribution',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'reporter',
            'reporter_display_name',
            'is_owner',
            'category_label',
            'urgency_label',
            'cleanup_status_label',
            'photo',
            'verification_status',
            'verification_status_label',
            'reviewed_at',
            'event',
            'is_verified_contribution',
            'created_at',
            'updated_at',
        ]
        extra_kwargs = {
            'title': {'required': True},
            'location_name': {'required': True},
            'description': {'required': False, 'allow_blank': True},
            'photo_file': {'required': False, 'allow_null': True},
            'collected_weight_kg': {'required': False, 'allow_null': True},
            'cleanup_notes': {'required': False, 'allow_blank': True},
            'latitude': {'required': False, 'allow_null': True},
            'longitude': {'required': False, 'allow_null': True},
        }

    protected_inputs = {'reporter', 'verification_status', 'reviewed_at', 'reviewed_by', 'event'}

    def to_internal_value(self, data):
        if hasattr(data, 'copy'):
            data = data.copy()
            for field in ('latitude', 'longitude', 'collected_weight_kg', 'photo_file'):
                if data.get(field) == '':
                    data[field] = None
        if hasattr(data, 'keys'):
            protected = self.protected_inputs.intersection(data.keys())
            if protected:
                raise serializers.ValidationError({
                    field: 'Field ini dikelola oleh server.'
                    for field in sorted(protected)
                })
        return super().to_internal_value(data)

    def get_reporter_display_name(self, report):
        return getattr(report.reporter, 'display_name', '') or report.reporter.username

    def get_is_owner(self, report):
        user = self.context['request'].user
        return bool(user.is_authenticated and report.reporter_id == user.pk)

    def validate_submission_key(self, value):
        try:
            return str(UUID(value))
        except (TypeError, ValueError, AttributeError) as error:
            raise serializers.ValidationError('Kunci pengiriman harus berupa UUID.') from error

    def validate_photo_file(self, photo):
        if photo:
            try:
                validate_report_photo(photo)
            except DjangoValidationError as error:
                raise serializers.ValidationError(error.messages) from error
        return photo

    def validate(self, attrs):
        instance = self.instance
        latitude = attrs.get('latitude', instance.latitude if instance else None)
        longitude = attrs.get('longitude', instance.longitude if instance else None)
        cleanup_status = attrs.get(
            'cleanup_status', instance.cleanup_status if instance else 'reported',
        )
        weight = attrs.get(
            'collected_weight_kg',
            instance.collected_weight_kg if instance else None,
        )
        submission_key = attrs.get('submission_key')

        errors = {}
        if (latitude is None) != (longitude is None):
            message = 'Latitude dan longitude harus diisi bersama.'
            errors['latitude'] = message
            errors['longitude'] = message
        if cleanup_status == 'reported' and weight is not None:
            errors['collected_weight_kg'] = (
                'Berat hanya dapat dicatat setelah clean-up dilakukan.'
            )
        if instance and submission_key:
            duplicate = LocationReport.objects.filter(
                submission_key=submission_key,
            ).exclude(pk=instance.pk).exists()
            if duplicate:
                errors['submission_key'] = 'Kunci pengiriman ini sudah pernah digunakan.'

        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class EventCommentSerializer(serializers.ModelSerializer):
    user = serializers.CharField(source='user.username', read_only=True)
    author_display_name = serializers.SerializerMethodField()
    like_count = serializers.SerializerMethodField()
    is_liked = serializers.SerializerMethodField()

    class Meta:
        model = EventComment
        fields = [
            'id',
            'user',
            'author_display_name',
            'content',
            'created_at',
            'like_count',
            'is_liked',
        ]
        read_only_fields = [
            'id', 'user', 'author_display_name', 'created_at', 'like_count', 'is_liked',
        ]

    def to_internal_value(self, data):
        if hasattr(data, 'keys') and 'user' in data:
            raise serializers.ValidationError({'user': 'Penulis dikelola oleh server.'})
        return super().to_internal_value(data)

    def validate_content(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError('Komentar tidak boleh kosong.')
        if len(value) > 1000:
            raise serializers.ValidationError('Komentar maksimal 1000 karakter.')
        return value

    def get_author_display_name(self, comment):
        return getattr(comment.user, 'display_name', '') or comment.user.username

    def get_like_count(self, comment):
        return getattr(comment, 'like_count', comment.likes.count())

    def get_is_liked(self, comment):
        user = self.context['request'].user
        return bool(
            user.is_authenticated
            and comment.likes.filter(user=user).exists()
        )


class UserEventSerializer(serializers.ModelSerializer):
    creator_id = serializers.IntegerField(read_only=True)
    creator_username = serializers.CharField(source='creator.username', read_only=True)
    creator_name = serializers.SerializerMethodField()
    cover_image_url = serializers.SerializerMethodField()
    # The historical API field is retained; this alias is read by CleanupEvent.
    cover_image = serializers.SerializerMethodField()
    participant_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Event
        fields = [
            'id',
            'title',
            'description',
            'creator_id',
            'creator_username',
            'creator_name',
            'location_name',
            'latitude',
            'longitude',
            'event_date',
            'event_end',
            'quota',
            'category',
            'cover_image_url',
            'cover_image',
            'organizer_notes',
            'status',
            'lifecycle_status',
            'is_archived',
            'started_at',
            'completed_at',
            'participant_count',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields

    def get_creator_name(self, obj):
        return obj.creator.display_name or obj.creator.get_full_name() or obj.creator.username

    def get_cover_image_url(self, obj):
        if not obj.cover_image:
            return None
        url = obj.cover_image.url
        request = self.context.get('request')
        return (
            request.build_absolute_uri(url)
            if request and not url.startswith(('http://', 'https://'))
            else url
        )

    def get_cover_image(self, obj):
        return self.get_cover_image_url(obj)
