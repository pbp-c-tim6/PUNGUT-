from rest_framework import serializers

from .models import Event


class UserEventSerializer(serializers.ModelSerializer):
    creator_id = serializers.IntegerField(read_only=True)
    creator_username = serializers.CharField(source="creator.username", read_only=True)
    creator_name = serializers.SerializerMethodField()
    cover_image_url = serializers.SerializerMethodField()
    participant_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Event
        fields = [
            "id",
            "title",
            "description",
            "creator_id",
            "creator_username",
            "creator_name",
            "location_name",
            "latitude",
            "longitude",
            "event_date",
            "event_end",
            "quota",
            "category",
            "cover_image_url",
            "organizer_notes",
            "status",
            "lifecycle_status",
            "is_archived",
            "started_at",
            "completed_at",
            "participant_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_creator_name(self, obj):
        return obj.creator.display_name or obj.creator.get_full_name() or obj.creator.username

    def get_cover_image_url(self, obj):
        if not obj.cover_image:
            return None
        url = obj.cover_image.url
        request = self.context.get("request")
        return (
            request.build_absolute_uri(url)
            if request and not url.startswith(("http://", "https://"))
            else url
        )
