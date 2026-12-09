from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.events.models import LocationReport


class ProfileBadgesTabTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.viewer = User.objects.create_user("viewer", password="x")
        self.ana = User.objects.create_user("ana", password="x")
        self.client.login(username="viewer", password="x")
        self.url = reverse("apps.accounts:profile", args=[self.ana.id]) + "?tab=badges"

    def test_no_badges(self):
        r = self.client.get(self.url)
        self.assertContains(r, "<strong>0</strong> dari 12 lencana diperoleh", html=False)
        self.assertContains(r, "Belum ada lencana yang diperoleh.")
        self.assertNotContains(r, "Badges will appear here")

    def test_shows_earned_badges_of_profile_owner(self):
        LocationReport.objects.create(
            reporter=self.ana, cleanup_status="cleaned", category="waterway",
            collected_weight_kg=Decimal("30"), verification_status="verified",
        )
        r = self.client.get(self.url)
        self.assertContains(r, "First pickup")
        self.assertContains(r, "River guardian")
        self.assertNotContains(r, "Century club")
        self.assertContains(r, "dari 12 lencana diperoleh")
        mine = self.client.get(reverse("apps.accounts:profile", args=[self.viewer.id]) + "?tab=badges")
        self.assertContains(mine, "<strong>0</strong> dari 12", html=False)
