from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import Follow, UserSettings

from .models import Event

User = get_user_model()
URL = "/api/events/users"


class UserEventsApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user("member", password="password123")
        self.other = User.objects.create_user("other", password="password123")

    def test_lists_public_events_created_or_joined_by_user(self):
        created = Event.objects.create(creator=self.user, title="Created")
        joined = Event.objects.create(creator=self.other, title="Joined")
        joined.participants.add(self.user)
        Event.objects.create(creator=self.user, title="Draft", status="draft")
        Event.objects.create(creator=self.user, title="Archived", is_archived=True)

        response = self.client.get(f"{URL}/{self.user.pk}/")

        self.assertEqual(response.status_code, 200)
        results = response.json()
        self.assertEqual(
            {event["id"] for event in results},
            {created.pk, joined.pk},
        )
        self.assertEqual(
            {event["title"] for event in results},
            {"Created", "Joined"},
        )

    def test_user_without_events_gets_an_empty_list(self):
        response = self.client.get(f"{URL}/{self.user.pk}/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_private_profile_events_follow_accounts_visibility_rules(self):
        UserSettings.objects.create(user=self.user, is_private=True)

        response = self.client.get(f"{URL}/{self.user.pk}/")
        self.assertEqual(response.status_code, 403)

        self.client.force_authenticate(self.other)
        response = self.client.get(f"{URL}/{self.user.pk}/")
        self.assertEqual(response.status_code, 403)

        Follow.objects.create(follower=self.other, following=self.user)
        response = self.client.get(f"{URL}/{self.user.pk}/")
        self.assertEqual(response.status_code, 200)

        self.client.force_authenticate(self.user)
        response = self.client.get(f"{URL}/{self.user.pk}/")
        self.assertEqual(response.status_code, 200)

    def test_unknown_user_returns_not_found(self):
        response = self.client.get(f"{URL}/999999/")

        self.assertEqual(response.status_code, 404)

    def test_response_is_a_mobile_compatible_event_list(self):
        self.user.display_name = "Member Name"
        self.user.save(update_fields=["display_name"])
        event = Event.objects.create(
            creator=self.user,
            title="River Cleanup",
            description="Community cleanup",
            location_name="Ciliwung",
            category="river",
        )

        response = self.client.get(f"{URL}/{self.user.pk}/")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIsInstance(body, list)
        self.assertEqual(len(body), 1)
        item = body[0]
        self.assertTrue({
            "id",
            "title",
            "description",
            "creator_name",
            "location_name",
            "event_date",
            "lifecycle_status",
            "cover_image",
            "cover_image_url",
            "participant_count",
        }.issubset(item))
        self.assertEqual(item["id"], event.pk)
        self.assertEqual(item["creator_name"], "Member Name")
        self.assertEqual(item["location_name"], "Ciliwung")
        self.assertIsNone(item["cover_image"])
