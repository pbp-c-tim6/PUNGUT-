from rest_framework import serializers

from .models import ActivityLog, Comment


class ActivityLogListSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    author_name = serializers.SerializerMethodField()
    author_username = serializers.CharField(source="user.username", read_only=True)
    author_avatar_url = serializers.SerializerMethodField()
    photo_url = serializers.SerializerMethodField()
    like_count = serializers.IntegerField(read_only=True, default=0)
    comment_count = serializers.IntegerField(read_only=True, default=0)
    is_liked = serializers.SerializerMethodField()
    event_title = serializers.CharField(source="event.title", read_only=True, default=None)

    class Meta:
        model = ActivityLog
        fields = [
            "id",
            "user_id",
            "author_name",
            "author_username",
            "author_avatar_url",
            "title",
            "description",
            "location",
            "duration_minutes",
            "waste_collected",
            "volunteers_count",
            "distance_covered",
            "photo_url",
            "views_count",
            "verification_status",
            "event",
            "event_title",
            "like_count",
            "comment_count",
            "is_liked",
            "created_at",
        ]
        read_only_fields = fields

    def get_author_name(self, obj):
        return getattr(obj.user, "display_name", None) or obj.user.get_full_name() or obj.user.username

    def get_author_avatar_url(self, obj):
        avatar = getattr(obj.user, "profile_picture", None)
        if not avatar:
            return None
        request = self.context.get("request")
        url = avatar.url
        if request and not url.startswith(("http://", "https://")):
            return request.build_absolute_uri(url)
        return url

    def get_photo_url(self, obj):
        request = self.context.get("request")
        if obj.photo_file:
            url = obj.photo_file.url
            if request and not url.startswith(("http://", "https://")):
                return request.build_absolute_uri(url)
            return url
        return obj.photo or None

    def get_is_liked(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False
        return obj.likes.filter(user=request.user).exists()


class ActivityCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ActivityLog
        fields = [
            "title",
            "description",
            "location",
            "duration_minutes",
            "waste_collected",
            "volunteers_count",
            "distance_covered",
            "photo_file",
        ]

    def validate_duration_minutes(self, value):
        if value < 1:
            raise serializers.ValidationError("Durasi aktivitas minimal 1 menit.")
        return value

    def create(self, validated_data):
        validated_data["user"] = self.context["request"].user
        return super().create(validated_data)


class CommentSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(source="user.id", read_only=True)
    author_name = serializers.SerializerMethodField()
    author_username = serializers.CharField(source="user.username", read_only=True)
    author_avatar_url = serializers.SerializerMethodField()
    like_count = serializers.SerializerMethodField()
    is_liked = serializers.SerializerMethodField()
    replies = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = [
            "id",
            "activity",
            "parent",
            "user_id",
            "author_name",
            "author_username",
            "author_avatar_url",
            "content",
            "like_count",
            "is_liked",
            "replies",
            "created_at",
        ]
        read_only_fields = ["id", "user_id", "author_name", "author_username", "author_avatar_url", "like_count", "is_liked", "replies", "created_at"]

    def get_author_name(self, obj):
        return getattr(obj.user, "display_name", None) or obj.user.get_full_name() or obj.user.username

    def get_author_avatar_url(self, obj):
        avatar = getattr(obj.user, "profile_picture", None)
        if not avatar:
            return None
        request = self.context.get("request")
        url = avatar.url
        if request and not url.startswith(("http://", "https://")):
            return request.build_absolute_uri(url)
        return url

    def get_like_count(self, obj):
        return obj.likes.count()

    def get_is_liked(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return False
        return obj.likes.filter(pk=request.user.pk).exists()

    def get_replies(self, obj):
        if obj.parent_id is not None:
            return []
        qs = obj.replies.select_related("user").prefetch_related("likes").order_by("created_at")
        return CommentSerializer(qs, many=True, context=self.context).data
