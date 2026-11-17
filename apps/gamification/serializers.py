from rest_framework import serializers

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
