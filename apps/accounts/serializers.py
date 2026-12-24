from typing import TypedDict

from django.contrib.auth import password_validation
from rest_framework import serializers

from .models import FollowRequest, User, UserSettings


class PasswordChangeData(TypedDict):
    old_password: str
    new_password: str


class UserProfileSerializer(serializers.ModelSerializer):
    profile_picture_url = serializers.SerializerMethodField()
    profile_picture = serializers.FileField(
        required=False,
        allow_null=True,
        write_only=True,
    )
    banner_url = serializers.SerializerMethodField()
    banner = serializers.FileField(
        required=False,
        allow_null=True,
        write_only=True,
    )
    use_default_banner = serializers.BooleanField(
        required=False,
        write_only=True,
        default=False,
    )
    follower_count = serializers.SerializerMethodField()
    following_count = serializers.SerializerMethodField()
    is_following = serializers.SerializerMethodField()
    is_follow_request_pending = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "first_name",
            "last_name",
            "display_name",
            "bio",
            "neighborhood",
            "website",
            "profile_picture",
            "profile_picture_url",
            "banner",
            "banner_url",
            "use_default_banner",
            "follower_count",
            "following_count",
            "is_following",
            "is_follow_request_pending",
        ]
        read_only_fields = [
            "id",
            "username",
            "banner_url",
            "follower_count",
            "following_count",
            "is_following",
            "is_follow_request_pending",
        ]

    def _file_url(self, value):
        if not value:
            return None
        url = value.url
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url

    def get_profile_picture_url(self, obj):
        return self._file_url(obj.profile_picture)

    def get_banner_url(self, obj):
        return self._file_url(obj.banner)

    def update(self, instance, validated_data):
        use_default_banner = validated_data.pop("use_default_banner", False)
        if use_default_banner:
            validated_data.pop("banner", None)
            instance.banner = None
        return super().update(instance, validated_data)

    def get_is_following(self, obj):
        request = self.context.get("request")
        return bool(
            request
            and request.user.is_authenticated
            and obj.followers_set.filter(follower=request.user).exists()
        )

    def get_follower_count(self, obj):
        return obj.followers_set.count()

    def get_following_count(self, obj):
        return obj.following_set.count()

    def get_is_follow_request_pending(self, obj):
        request = self.context.get("request")
        return bool(
            request
            and request.user.is_authenticated
            and FollowRequest.objects.filter(
                requester=request.user,
                following=obj,
            ).exists()
        )


class UserRegistrationSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    class Meta:
        model = User
        fields = [
            "username",
            "email",
            "first_name",
            "last_name",
            "display_name",
            "bio",
            "password",
        ]

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate_password(self, value):
        password_validation.validate_password(value)
        return value

    def create(self, validated_data):
        password = validated_data.pop("password")
        return User.objects.create_user(password=password, **validated_data)


class UserSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = UserSettings
        fields = [
            "notify_new_followers",
            "notify_comments",
            "notify_event_activity",
            "notify_activity_reviews",
            "notify_report_reviews",
            "notify_event_reminders",
            "is_private",
        ]


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_old_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate_new_password(self, value):
        password_validation.validate_password(value, self.context["request"].user)
        return value
