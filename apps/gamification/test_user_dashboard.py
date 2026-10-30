from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.activity.models import ActivityLog
from apps.events.models import Event, LocationReport


class MyDashboardTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user("ana", password="x", display_name="Ana")
        self.other = User.objects.create_user("budi", password="x")
        self.url = reverse("apps.gamification:my_dashboard")

    def report(self, user, kg, status="verified"):
        LocationReport.objects.create(
            reporter=user, cleanup_status="cleaned",
            collected_weight_kg=Decimal(kg), verification_status=status,
        )

    def test_requires_login(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("apps.accounts:login"), r["Location"])

    def test_empty_state(self):
        self.client.login(username="ana", password="x")
        r = self.client.get(self.url)
        self.assertContains(r, "Belum masuk leaderboard")
        self.assertContains(r, "Belum ada badge")
        self.assertContains(r, "Belum ada event yang kamu ikuti")
        self.assertContains(r, "Belum ada aktivitas yang dicatat")
        self.assertContains(r, "Belum aktif")

    def test_stats_level_rank_and_pending(self):
        self.report(self.user, "12.50")
        self.report(self.user, "3", status="pending")
        self.report(self.other, "40")
        self.client.login(username="ana", password="x")
        r = self.client.get(self.url)
        self.assertContains(r, "12.50 kg")
        self.assertContains(r, "#2")
        self.assertContains(r, "dari 2 peserta")
        self.assertContains(r, "1 menunggu verifikasi")
        self.assertContains(r, "First pickup")

    def test_upcoming_events_only_future_published_not_completed(self):
        now = timezone.now()
        def event(title, days, **extra):
            e = Event.objects.create(creator=self.other, title=title, event_date=now + timedelta(days=days), **extra)
            e.participants.add(self.user)
            return e
        event("Besok Bersih", 1, status="published")
        event("Sudah Lewat", -2, status="published")
        event("Masih Draft", 3, status="draft")
        event("Sudah Selesai", 4, status="published", lifecycle_status="completed")
        self.client.login(username="ana", password="x")
        r = self.client.get(self.url)
        self.assertContains(r, "Besok Bersih")
        for title in ("Sudah Lewat", "Masih Draft", "Sudah Selesai"):
            self.assertNotContains(r, title)
        self.assertContains(r, "<strong>4</strong>", html=False)

    def test_recent_activities_show_status_and_only_mine(self):
        event = Event.objects.create(creator=self.other, title="E", event_date=timezone.now())
        ActivityLog.objects.create(user=self.user, event=event, title="Sungai Pagi", duration_minutes=30, verification_status="pending")
        ActivityLog.objects.create(user=self.user, event=event, title="Taman Sore", duration_minutes=20, verification_status="rejected")
        ActivityLog.objects.create(user=self.other, title="Punya Budi", duration_minutes=10)
        self.client.login(username="ana", password="x")
        r = self.client.get(self.url)
        self.assertContains(r, "Sungai Pagi")
        self.assertContains(r, "Menunggu verifikasi")
        self.assertContains(r, "Ditolak")
        self.assertNotContains(r, "Punya Budi")


class DashboardNavigationTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user("ana", password="x")
        self.staff = User.objects.create_user("admin1", password="x", is_staff=True)

    def test_dashboard_not_in_ranking_tabs(self):
        self.client.login(username="ana", password="x")
        for name in ("leaderboard", "badges", "my_dashboard"):
            r = self.client.get(reverse(f"apps.gamification:{name}"))
            self.assertNotContains(r, '>Dashboard Saya</a>')
        r = self.client.get(reverse("apps.gamification:my_dashboard"))
        self.assertNotContains(r, 'class="lb-tabs"')

    def test_profile_menu_links(self):
        self.client.login(username="ana", password="x")
        r = self.client.get(reverse("core:home"))
        self.assertContains(r, reverse("apps.gamification:my_dashboard"))
        self.assertNotContains(r, reverse("apps.gamification:admin_dashboard"))
        self.client.login(username="admin1", password="x")
        self.assertContains(self.client.get(reverse("core:home")), reverse("apps.gamification:admin_dashboard"))

    def test_no_level_anywhere(self):
        self.client.login(username="ana", password="x")
        for name in ("leaderboard", "my_dashboard"):
            self.assertNotContains(self.client.get(reverse(f"apps.gamification:{name}")), "Lv ")


class BadgesPageTests(TestCase):
    def test_single_list_with_lock_and_unlock(self):
        user = get_user_model().objects.create_user("ana", password="x")
        LocationReport.objects.create(
            reporter=user, cleanup_status="cleaned",
            collected_weight_kg=Decimal("2"), verification_status="verified",
        )
        self.client.login(username="ana", password="x")
        r = self.client.get(reverse("apps.gamification:badges"))
        self.assertNotContains(r, "Semua Badges")
        self.assertNotContains(r, "?status=")
        self.assertEqual(r.content.decode().count('<li class="lb-badge'), 12)
        self.assertContains(r, "Diperoleh</span>")
        self.assertContains(r, "Terkunci</span>")
        self.assertContains(r, "2 dari 12 diperoleh")
