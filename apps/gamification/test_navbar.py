from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.activity.models import ActivityLog

from .models import Notification


class NavStreakTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("ana", password="x")
        today = timezone.localdate()
        self.monday = today - timedelta(days=today.weekday())

    def log(self, weeks_ago, day=2):
        when = self.monday - timedelta(weeks=weeks_ago) + timedelta(days=day)
        log = ActivityLog.objects.create(user=self.user, duration_minutes=5)
        ActivityLog.objects.filter(pk=log.pk).update(
            created_at=timezone.make_aware(datetime.combine(when, time(1, 0)))
        )

    def home(self):
        return self.client.get(reverse("core:home"))

    def test_guest_has_no_chip(self):
        self.assertNotContains(self.home(), "nav-streak")

    def test_building_streak_has_no_chip(self):
        self.client.login(username="ana", password="x")
        self.log(1)
        self.log(2)
        self.assertNotContains(self.home(), 'class="nav-streak')

    def test_alive_streak_this_week_shows_chip(self):
        self.client.login(username="ana", password="x")
        self.log(0, day=0)
        self.log(1)
        self.log(2)
        r = self.home()
        self.assertContains(r, 'class="nav-streak"')
        self.assertContains(r, "Streak 3 minggu · Tunas")

    def test_alive_streak_missing_this_week_is_pending(self):
        self.client.login(username="ana", password="x")
        for n in (1, 2, 3, 4, 5, 6):
            self.log(n)
        r = self.home()
        self.assertContains(r, 'class="nav-streak is-pending"')
        self.assertContains(r, "Pohon muda")

    def test_profile_shows_week_streak(self):
        for n in (1, 2, 3):
            self.log(n)
        self.client.login(username="ana", password="x")
        r = self.client.get(reverse("apps.accounts:profile", args=[self.user.id]))
        self.assertContains(r, "<strong>3</strong><span>Week streak</span>", html=False)

    def test_profile_zero_streak(self):
        self.client.login(username="ana", password="x")
        r = self.client.get(reverse("apps.accounts:profile", args=[self.user.id]))
        self.assertContains(r, "<strong>0</strong><span>Week streak</span>", html=False)


class NavBellTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("ana", password="x")

    def notify(self, n, read=False):
        for i in range(n):
            Notification.objects.create(recipient=self.user, category="system", title=f"t{i}", is_read=read)

    def test_guest_bell_links_without_count(self):
        r = self.client.get(reverse("core:home"))
        self.assertContains(r, 'href="%s"' % reverse("apps.gamification:notifications"))
        self.assertNotContains(r, "nav-bell-count")

    def test_unread_count_shown(self):
        self.notify(3)
        self.notify(2, read=True)
        self.client.login(username="ana", password="x")
        r = self.client.get(reverse("core:home"))
        self.assertContains(r, '<span class="nav-bell-count">3</span>', html=False)
        self.assertContains(r, "Notifikasi, 3 belum dibaca")

    def test_many_unread_capped(self):
        self.notify(12)
        self.client.login(username="ana", password="x")
        self.assertContains(self.client.get(reverse("core:home")), '<span class="nav-bell-count">9+</span>', html=False)

    def test_no_unread_no_badge(self):
        self.notify(2, read=True)
        self.client.login(username="ana", password="x")
        self.assertNotContains(self.client.get(reverse("core:home")), "nav-bell-count")

    def test_count_goes_away_after_mark_all(self):
        self.notify(2)
        self.client.login(username="ana", password="x")
        self.client.post(reverse("apps.gamification:notifications_mark_all"))
        self.assertNotContains(self.client.get(reverse("core:home")), "nav-bell-count")
