from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.activity.models import ActivityLog
from apps.events.models import Event, LocationReport


class AdminDashboardTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user("admin", password="x", is_staff=True)
        self.member = User.objects.create_user("ana", password="x")
        self.url = reverse("apps.gamification:admin_dashboard")

    def report(self, **kwargs):
        defaults = {"reporter": self.member, "title": "Got"}
        defaults.update(kwargs)
        return LocationReport.objects.create(**defaults)

    def test_only_staff_can_open(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.login(username="ana", password="x")
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.login(username="admin", password="x")
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_empty_database_renders(self):
        self.client.login(username="admin", password="x")
        r = self.client.get(self.url)
        self.assertEqual(r.context["resolution_rate"], 0)
        self.assertContains(r, "Tidak ada laporan yang menunggu verifikasi.")

    def test_stats_and_status_breakdown(self):
        self.report(cleanup_status="cleaned", collected_weight_kg=Decimal("2"), verification_status="verified")
        self.report(cleanup_status="cleaned", collected_weight_kg=Decimal("3"))
        self.report()
        self.report(verification_status="rejected")
        Event.objects.create(title="Nanti", creator=self.member, event_date=timezone.now() + timedelta(days=3))
        Event.objects.create(title="Lewat", creator=self.member, event_date=timezone.now() - timedelta(days=3))
        Event.objects.create(title="Draft", creator=self.member, status="draft", event_date=timezone.now() + timedelta(days=3))
        self.client.login(username="admin", password="x")
        ctx = self.client.get(self.url).context
        self.assertEqual(ctx["active_members"], 2)
        self.assertEqual(ctx["open_reports"], 2)
        self.assertEqual(ctx["upcoming_events"], 1)
        self.assertEqual(ctx["resolution_rate"], 25)
        counts = {row["label"]: (row["count"], row["percent"]) for row in ctx["report_status"]}
        self.assertEqual(counts, {"Resolved": (1, 25), "In progress": (1, 25), "Unclaimed": (1, 25), "Flagged": (1, 25)})

    def test_week_chart_counts_last_seven_days(self):
        ActivityLog.objects.create(user=self.member, duration_minutes=5)
        ActivityLog.objects.create(user=self.member, duration_minutes=5)
        old = ActivityLog.objects.create(user=self.member, duration_minutes=5)
        ActivityLog.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=10))
        self.client.login(username="admin", password="x")
        week = self.client.get(self.url).context["week"]
        self.assertEqual(len(week), 7)
        self.assertTrue(week[-1]["is_today"])
        self.assertEqual(week[-1]["count"], 2)
        self.assertEqual(week[-1]["height"], 100)
        self.assertEqual(sum(day["count"] for day in week), 2)

    def test_needs_attention_orders_by_urgency(self):
        self.report(title="Biasa", urgency="low", cleanup_status="cleaned", collected_weight_kg=Decimal("1"))
        self.report(title="Mendesak", urgency="high", cleanup_status="cleaned", collected_weight_kg=Decimal("1"))
        self.report(title="Belum bersih", urgency="high")
        self.client.login(username="admin", password="x")
        titles = [r.title for r in self.client.get(self.url).context["attention"]]
        self.assertEqual(titles, ["Mendesak", "Biasa"])


class AdminExportTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user("admin", password="x", is_staff=True)
        self.member = User.objects.create_user("ana", password="x")
        self.url = reverse("apps.gamification:admin_export")

    def test_only_staff(self):
        self.client.login(username="ana", password="x")
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_csv_contents_and_formula_escaping(self):
        LocationReport.objects.create(reporter=self.member, title="=HYPERLINK(\"x\")")
        LocationReport.objects.create(reporter=self.member, title="Got bersih", cleanup_status="cleaned", collected_weight_kg=Decimal("4.50"))
        self.client.login(username="admin", password="x")
        r = self.client.get(self.url)
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment;", r["Content-Disposition"])
        body = r.content.decode("utf-8-sig")
        lines = body.strip().splitlines()
        self.assertTrue(lines[0].startswith("ID,Judul,Pelapor"))
        self.assertEqual(len(lines), 3)
        self.assertIn("'=HYPERLINK", body)
        self.assertIn("4.50", body)
