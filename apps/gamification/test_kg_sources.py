from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.activity.models import ActivityLog
from apps.events.models import Event, LocationReport

from .models import Notification
from .services import user_waste_totals, verified_waste_leaders
from .views import badge_progress


class KgSourcesTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.host = User.objects.create_user("host", password="x")
        self.ana = User.objects.create_user("ana", password="x", neighborhood="Depok")
        self.budi = User.objects.create_user("budi", password="x")
        self.river = Event.objects.create(creator=self.host, title="Sungai", category="river", event_date=timezone.now())
        self.park = Event.objects.create(creator=self.host, title="Taman", category="park", event_date=timezone.now())

    def activity(self, user, kg, status="pending", event=None):
        log = ActivityLog.objects.create(
            user=user, event=event or self.park, duration_minutes=30,
            waste_collected=kg, verification_status=status,
        )
        return log

    def report(self, user, kg, category="mixed"):
        LocationReport.objects.create(
            reporter=user, cleanup_status="cleaned", category=category,
            collected_weight_kg=Decimal(kg), verification_status="verified",
        )

    def test_verify_activity_adds_kg(self):
        log = self.activity(self.ana, 7.5)
        self.assertEqual(user_waste_totals(self.ana)["total_kg"], 0)
        log.verification_status = "verified"
        log.save()
        totals = user_waste_totals(self.ana)
        self.assertEqual(totals["total_kg"], Decimal("7.5"))
        self.assertEqual(totals["contributions"], 1)

    def test_reports_and_activities_summed(self):
        self.report(self.ana, "10.25")
        self.activity(self.ana, 4.75, "verified")
        self.activity(self.ana, 100, "rejected")
        self.activity(self.ana, 100, "pending")
        ActivityLog.objects.create(user=self.ana, duration_minutes=5, waste_collected=50)
        totals = user_waste_totals(self.ana)
        self.assertEqual(totals["total_kg"], Decimal("15.00"))
        self.assertEqual(totals["contributions"], 2)

    def test_waterway_from_river_or_beach_event(self):
        self.activity(self.ana, 20, "verified", event=self.river)
        self.activity(self.ana, 9, "verified", event=self.park)
        self.report(self.ana, "6", category="waterway")
        self.report(self.ana, "3", category="plastic")
        totals = user_waste_totals(self.ana)
        self.assertEqual(totals["waterway_kg"], Decimal("26"))
        self.assertEqual(totals["plastic_kg"], Decimal("3"))
        earned = {b["name"] for b in badge_progress(self.ana) if b["earned"]}
        self.assertIn("River guardian", earned)

    def test_leaderboard_ranks_combined(self):
        self.report(self.budi, "12")
        self.activity(self.ana, 8, "verified")
        self.report(self.ana, "4")
        leaders = verified_waste_leaders()
        self.assertEqual([(l["username"], l["rank"], l["total_kg"]) for l in leaders],
                         [("ana", 1, Decimal("12")), ("budi", 1, Decimal("12"))])
        self.assertEqual(leaders[0]["contribution_count"], 2)

    def test_leaderboard_filters_apply_to_activities(self):
        old = self.activity(self.budi, 30, "verified")
        ActivityLog.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=60))
        self.activity(self.ana, 5, "verified")
        month = verified_waste_leaders(since=timezone.localdate().replace(day=1))
        self.assertEqual([l["username"] for l in month], ["ana"])
        depok = verified_waste_leaders(neighborhood="depok")
        self.assertEqual([l["username"] for l in depok], ["ana"])

    def test_pages_show_activity_kg(self):
        self.activity(self.ana, 7.5, "verified")
        self.client.login(username="ana", password="x")
        self.assertContains(self.client.get(reverse("apps.gamification:my_dashboard")), "7.50 kg")
        self.assertContains(self.client.get(reverse("apps.gamification:leaderboard") + "?period=all"), "7.50 kg")

    def test_dashboard_pending_counts_activities(self):
        self.activity(self.ana, 3)
        self.client.login(username="ana", password="x")
        self.assertContains(self.client.get(reverse("apps.gamification:my_dashboard")), "1 menunggu verifikasi")

    def test_verified_notification_mentions_kg(self):
        log = self.activity(self.ana, 7.5)
        Notification.objects.all().delete()
        log.verification_status = "verified"
        log.save()
        self.assertIn("7.5 kg tercatat di leaderboard", self.ana.notifications.get().message)
