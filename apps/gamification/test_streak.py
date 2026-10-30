from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.activity.models import ActivityLog
from apps.events.models import Event, LocationReport

from .views import _streak_stage, badge_progress, week_streak

MONDAY = date(2026, 10, 26)


def at(day):
    return timezone.make_aware(datetime.combine(day, time(10, 0)))


class WeekStreakTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("ana", password="x")

    def activity(self, day):
        log = ActivityLog.objects.create(user=self.user, duration_minutes=5)
        ActivityLog.objects.filter(pk=log.pk).update(created_at=at(day))

    def weeks(self, *weeks_ago, base=MONDAY):
        for n in weeks_ago:
            self.activity(base - timedelta(weeks=n) + timedelta(days=2))

    def report(self, day, status="verified"):
        r = LocationReport.objects.create(
            reporter=self.user, cleanup_status="cleaned",
            collected_weight_kg=Decimal("1"), verification_status=status,
        )
        LocationReport.objects.filter(pk=r.pk).update(created_at=at(day))

    def check(self, today, **expected):
        result = week_streak(self.user, today)
        for key, value in expected.items():
            self.assertEqual(result[key], value, key)

    def test_no_activity(self):
        self.check(MONDAY, current=0, building=0, longest=0, active_this_week=False)

    def test_one_and_two_weeks_are_building_not_alive(self):
        self.weeks(0)
        self.check(MONDAY + timedelta(days=3), current=0, building=1, longest=0, active_this_week=True)
        self.weeks(1)
        self.check(MONDAY + timedelta(days=3), current=0, building=2, longest=0)

    def test_third_consecutive_week_starts_streak(self):
        self.weeks(0, 1, 2)
        self.activity(MONDAY + timedelta(days=4))
        self.check(MONDAY + timedelta(days=5), current=3, building=0, longest=3, active_this_week=True)

    def test_grace_last_week_keeps_streak_alive(self):
        self.weeks(1, 2, 3)
        self.check(MONDAY + timedelta(days=3), current=3, longest=3, active_this_week=False)

    def test_gap_breaks_current_but_keeps_longest(self):
        self.weeks(5, 6, 7, 8)
        self.weeks(1)
        self.check(MONDAY, current=0, building=1, longest=4)

    def test_short_runs_never_count_as_longest(self):
        self.weeks(1, 2, 4, 5, 7)
        self.check(MONDAY, current=0, building=2, longest=0)

    def test_year_boundary(self):
        self.activity(date(2025, 12, 24))
        self.activity(date(2025, 12, 31))
        self.activity(date(2026, 1, 7))
        self.check(date(2026, 1, 8), current=3)

    def test_verified_reports_count_pending_do_not(self):
        self.weeks(2)
        self.report(MONDAY - timedelta(weeks=1))
        self.report(MONDAY, status="pending")
        self.check(MONDAY, current=0, building=2, active_this_week=False)
        self.report(MONDAY + timedelta(days=1))
        self.check(MONDAY + timedelta(days=2), current=3, active_this_week=True)

    def test_badge_needs_three_weeks(self):
        self.weeks(10, 11)
        earned = {b["name"] for b in badge_progress(self.user) if b["earned"]}
        self.assertNotIn("Streak starter", earned)
        self.weeks(12)
        earned = {b["name"] for b in badge_progress(self.user) if b["earned"]}
        self.assertIn("Streak starter", earned)

    def test_badges_page_building_and_alive(self):
        today = timezone.localdate()
        monday = today - timedelta(days=today.weekday())
        self.client.login(username="ana", password="x")
        self.weeks(0, 1, base=monday)
        r = self.client.get(reverse("apps.gamification:badges"))
        self.assertContains(r, "Membangun 2/3")
        self.assertNotContains(r, "lb-streak-note")
        self.weeks(2, base=monday)
        r = self.client.get(reverse("apps.gamification:badges"))
        self.assertContains(r, "3 minggu")
        self.assertContains(r, "Minggu ini sudah tercatat. Lanjutkan")

    def test_badges_page_warns_when_alive_streak_not_done_this_week(self):
        today = timezone.localdate()
        monday = today - timedelta(days=today.weekday())
        self.weeks(1, 2, 3, base=monday)
        self.client.login(username="ana", password="x")
        r = self.client.get(reverse("apps.gamification:badges"))
        self.assertContains(r, "Belum ada clean-up minggu ini")

    def test_badges_page_empty(self):
        self.client.login(username="ana", password="x")
        r = self.client.get(reverse("apps.gamification:badges"))
        self.assertContains(r, "Belum aktif")
        self.assertNotContains(r, "lb-streak-note")


class StreakStageTests(TestCase):
    def test_stages(self):
        self.assertEqual(_streak_stage(0)["stage"], "")
        self.assertEqual(_streak_stage(2)["stage"], "seed")
        self.assertEqual(_streak_stage(3)["stage"], "sprout")
        self.assertEqual(_streak_stage(5)["weeks_to_next"], 1)
        self.assertEqual(_streak_stage(6)["stage"], "sapling")
        self.assertEqual(_streak_stage(12)["stage"], "tree")
        self.assertEqual(_streak_stage(30)["next_label"], "")

    def test_page_shows_stage(self):
        user = get_user_model().objects.create_user("bo", password="x")
        today = timezone.localdate()
        monday = today - timedelta(days=today.weekday())
        for n in range(4):
            log = ActivityLog.objects.create(user=user, duration_minutes=5)
            ActivityLog.objects.filter(pk=log.pk).update(created_at=at(monday - timedelta(weeks=n) + timedelta(days=min(today.weekday(), 1) if n == 0 else 2)))
        self.client.login(username="bo", password="x")
        r = self.client.get(reverse("apps.gamification:badges"))
        self.assertContains(r, "Tunas · 2 minggu lagi jadi Pohon muda")
        self.assertContains(r, "lb-streak-svg")


class StreakActivityStatusTests(TestCase):
    def test_pending_and_rejected_event_activities_do_not_count(self):
        user = get_user_model().objects.create_user("cy", password="x")
        event = Event.objects.create(creator=user, title="E", event_date=timezone.now())
        for n, status in [(0, "verified"), (1, "not_required"), (2, "pending"), (3, "rejected")]:
            log = ActivityLog.objects.create(
                user=user, duration_minutes=5, verification_status=status,
                event=None if status == "not_required" else event,
            )
            ActivityLog.objects.filter(pk=log.pk).update(created_at=at(MONDAY - timedelta(weeks=n) + timedelta(days=1)))
        result = week_streak(user, MONDAY + timedelta(days=2))
        self.assertEqual(result["building"], 2)
        self.assertEqual(result["current"], 0)
