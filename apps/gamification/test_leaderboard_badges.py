from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.events.models import Event, LocationReport

from .views import badge_progress


def report(user, kg, category="mixed", status="verified"):
    return LocationReport.objects.create(
        reporter=user,
        cleanup_status="cleaned",
        collected_weight_kg=Decimal(kg),
        verification_status=status,
        category=category,
    )


class LeaderboardTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.ana = User.objects.create_user("ana", password="x", display_name="Ana Putri", neighborhood="Depok")
        self.budi = User.objects.create_user("budi", password="x", neighborhood="Bekasi")
        self.cici = User.objects.create_user("cici", password="x", neighborhood="")

    def test_month_excludes_old_reports_all_includes(self):
        old = report(self.budi, "40.00")
        LocationReport.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=70))
        report(self.ana, "10.00")
        month = self.client.get(reverse("apps.gamification:leaderboard"))
        self.assertNotContains(month, "budi")
        self.assertContains(month, "10.00 kg")
        everything = self.client.get(reverse("apps.gamification:leaderboard") + "?period=all")
        self.assertContains(everything, "budi")
        self.assertContains(everything, "40.00 kg")

    def test_neighborhood_filters_and_requires_profile_field(self):
        report(self.ana, "3.00")
        report(self.budi, "9.00")
        self.client.login(username="ana", password="x")
        r = self.client.get(reverse("apps.gamification:leaderboard") + "?period=neighborhood")
        self.assertContains(r, "Ana Putri")
        self.assertNotContains(r, "budi")
        self.client.login(username="cici", password="x")
        r = self.client.get(reverse("apps.gamification:leaderboard") + "?period=neighborhood")
        self.assertContains(r, "Isi lingkungan kamu")
        self.client.logout()
        r = self.client.get(reverse("apps.gamification:leaderboard") + "?period=neighborhood")
        self.assertContains(r, "untuk melihat peringkat di lingkunganmu")

    def test_ties_use_distinct_podium_slots(self):
        report(self.ana, "5.00")
        report(self.budi, "5.00")
        r = self.client.get(reverse("apps.gamification:leaderboard"))
        html = r.content.decode()
        self.assertIn("lb-place-1", html)
        self.assertIn("lb-place-2", html)

    def test_table_rows_after_top_three(self):
        User = get_user_model()
        for i, kg in enumerate(["50.00", "40.00", "30.00", "12.50", "7.25"]):
            report(User.objects.create_user(f"u{i}", password="x"), kg)
        html = self.client.get(reverse("apps.gamification:leaderboard")).content.decode()
        self.assertIn('<td class="lb-rank">4</td>', html)
        self.assertIn('<td class="lb-rank">5</td>', html)
        self.assertIn("<td>12.50 kg</td>", html)
        self.assertIn("<td>7.25 kg</td>", html)
        self.assertIn("<td>12 pts</td>", html)
        self.assertNotIn('<td class="lb-rank">3</td>', html)

    def test_unknown_period_falls_back(self):
        r = self.client.get(reverse("apps.gamification:leaderboard") + "?period=abc")
        self.assertEqual(r.context["period"], "month")

    def test_badges_from_verified_kg_and_participation(self):
        report(self.ana, "30.00", category="waterway")
        report(self.ana, "80.00", category="plastic")
        report(self.ana, "500.00", status="pending")
        for i in range(5):
            e = Event.objects.create(title=f"e{i}", creator=self.budi)
            e.participants.add(self.ana)
        earned = {b["name"] for b in badge_progress(self.ana) if b["earned"]}
        self.assertEqual(
            earned,
            {"First pickup", "River guardian", "Team player", "Century club", "Legend"},
        )
        nothing = {b["name"] for b in badge_progress(self.cici) if b["earned"]}
        self.assertEqual(nothing, set())

    def test_badges_page_renders_next_badge(self):
        report(self.ana, "30.00", category="waterway")
        self.client.login(username="ana", password="x")
        r = self.client.get(reverse("apps.gamification:badges"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Berikutnya:")
