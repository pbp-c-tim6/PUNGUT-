from rest_framework import serializers

from apps.activity.models import ActivityLog
from apps.events.models import Event, LocationReport

from .models import Notification


class LeaderboardRowSerializer(serializers.Serializer):
    rank = serializers.IntegerField()
    user_id = serializers.IntegerField()
    username = serializers.CharField()
    name = serializers.CharField()
    avatar_url = serializers.SerializerMethodField()
    cleanups = serializers.IntegerField(source="contribution_count")
    impact_kg = serializers.SerializerMethodField()
    points = serializers.SerializerMethodField()

    def get_avatar_url(self, row):
        url = row.get("avatar_url")
        request = self.context.get("request")
        if url and request and not url.startswith(("http://", "https://")):
            return request.build_absolute_uri(url)
        return url

    def get_impact_kg(self, row):
        return float(row["total_kg"])

    def get_points(self, row):
        # Sama seperti web: 1 poin per kg sampah terverifikasi.
        return int(row["total_kg"])


class NotificationSerializer(serializers.ModelSerializer):
    category_label = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = Notification
        fields = ["id", "category", "category_label", "title", "message", "url", "is_read", "created_at"]
        read_only_fields = fields


class BadgeSerializer(serializers.Serializer):
    name = serializers.CharField()
    description = serializers.CharField()
    tone = serializers.IntegerField()
    target = serializers.IntegerField()
    current = serializers.FloatField(allow_null=True)
    unit = serializers.CharField(allow_null=True)
    earned = serializers.BooleanField()


class UpcomingEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = ["id", "title", "event_date", "location_name"]
        read_only_fields = fields


class RecentActivitySerializer(serializers.ModelSerializer):
    class Meta:
        model = ActivityLog
        fields = ["id", "title", "created_at", "duration_minutes", "verification_status"]
        read_only_fields = fields


class ModerationReportSerializer(serializers.ModelSerializer):
    category_label = serializers.CharField(source="get_category_display")
    urgency_label = serializers.CharField(source="get_urgency_display")
    reporter = serializers.CharField(source="reporter.username")
    reviewed_by = serializers.CharField(source="reviewed_by.username", default=None)
    collected_weight_kg = serializers.FloatField()
    photo_url = serializers.SerializerMethodField()

    class Meta:
        model = LocationReport
        fields = [
            "id", "title", "location_name", "description", "cleanup_notes", "category_label",
            "urgency", "urgency_label", "reporter", "collected_weight_kg", "photo_url",
            "created_at", "reviewed_by", "reviewed_at",
        ]
        read_only_fields = fields

    def get_photo_url(self, report):
        return report.photo_file.url if report.photo_file else report.photo


class AdminDaySerializer(serializers.Serializer):
    label = serializers.CharField()
    count = serializers.IntegerField()
    is_today = serializers.BooleanField()


class AdminStatusSerializer(serializers.Serializer):
    label = serializers.CharField()
    count = serializers.IntegerField()
    percent = serializers.IntegerField()


class AdminContentSerializer(serializers.Serializer):
    """Satu baris dari content_listing() (halaman Konten admin)."""

    id = serializers.IntegerField(source="pk")
    text = serializers.CharField()
    detail = serializers.CharField(allow_blank=True)
    where = serializers.CharField()
    author_username = serializers.CharField(source="author.username")
    author_name = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField()
    can_delete = serializers.BooleanField()

    def get_author_name(self, row):
        return row["author"].display_name or row["author"].username


class AdminUserSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    display_name = serializers.CharField()
    email = serializers.CharField()
    neighborhood = serializers.CharField()
    is_active = serializers.BooleanField()
    is_staff = serializers.BooleanField()
    date_joined = serializers.DateTimeField()
    report_count = serializers.IntegerField()
    event_count = serializers.IntegerField()
