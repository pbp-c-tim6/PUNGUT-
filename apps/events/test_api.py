from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import UserSettings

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

    def test_private_profile_events_require_visibility(self):
        UserSettings.objects.create(user=self.user, is_private=True)

        response = self.client.get(f"{URL}/{self.user.pk}/")
        self.assertEqual(response.status_code, 403)

        self.client.force_authenticate(self.user)
        response = self.client.get(f"{URL}/{self.user.pk}/")
        self.assertEqual(response.status_code, 200)
