from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Follow
from apps.activity.models import ActivityLog
from apps.events.models import Event, EventComment

from .models import Notification
from .services import send_event_reminders


class Base(TestCase):
    def setUp(self):
        User = get_user_model()
        self.host = User.objects.create_user("host", password="x", display_name="Host")
        self.fan = User.objects.create_user("fan", password="x")
        self.other = User.objects.create_user("other", password="x")
        Follow.objects.create(follower=self.fan, following=self.host)
        Notification.objects.all().delete()

    def titles(self, user):
        return list(user.notifications.values_list("title", flat=True))

    def event(self, status="published", hours=72, **extra):
        return Event.objects.create(
            creator=self.host, title="Bersih Kali", status=status,
            event_date=timezone.now() + timedelta(hours=hours), **extra
        )


class NewEventTests(Base):
    def test_followers_notified_on_publish(self):
        self.event()
        self.assertEqual(self.titles(self.fan), ["Event Baru"])
        self.assertEqual(self.titles(self.other), [])
        self.assertEqual(self.titles(self.host), [])
        self.assertIn("Host membuat event baru: Bersih Kali", self.fan.notifications.get().message)

    def test_draft_not_notified_until_published(self):
        e = self.event(status="draft")
        self.assertEqual(self.titles(self.fan), [])
        e.status = "published"
        e.save()
        self.assertEqual(self.titles(self.fan), ["Event Baru"])

    def test_edit_or_start_does_not_renotify(self):
        e = self.event()
        e.title = "Bersih Kali 2"
        e.save()
        e.lifecycle_status = "ongoing"
        e.save(update_fields=["lifecycle_status"])
        self.assertEqual(self.titles(self.fan), ["Event Baru"])


class EventCommentTests(Base):
    def test_host_notified_not_self(self):
        e = self.event()
        Notification.objects.all().delete()
        EventComment.objects.create(event=e, user=self.fan, content="Ikut!")
        EventComment.objects.create(event=e, user=self.host, content="Siap")
        self.assertEqual(self.titles(self.host), ["Komentar Event"])
        self.assertEqual(self.titles(self.fan), [])


class ActivityReviewTests(Base):
    def setUp(self):
        super().setUp()
        self.e = self.event()
        Notification.objects.all().delete()

    def test_pending_submission_notifies_host(self):
        ActivityLog.objects.create(duration_minutes=10, user=self.fan, event=self.e, title="Sapu sungai", verification_status="pending")
        self.assertEqual(self.titles(self.host), ["Aktivitas Menunggu Verifikasi"])

    def test_review_result_notifies_owner_once(self):
        log = ActivityLog.objects.create(duration_minutes=10, user=self.fan, event=self.e, verification_status="pending")
        Notification.objects.all().delete()
        log.verification_status = "verified"
        log.save()
        log.save()
        self.assertEqual(self.titles(self.fan), ["Aktivitas Diverifikasi"])
        log2 = ActivityLog.objects.create(duration_minutes=10, user=self.fan, event=self.e, verification_status="pending")
        log2.verification_status = "rejected"
        log2.save(update_fields=["verification_status"])
        self.assertIn("Aktivitas Ditolak", self.titles(self.fan))

    def test_standalone_activity_no_notification(self):
        ActivityLog.objects.create(duration_minutes=10, user=self.fan, title="Sendiri")
        self.assertEqual(Notification.objects.count(), 0)

    def test_host_own_activity_no_pending_notice(self):
        ActivityLog.objects.create(duration_minutes=10, user=self.host, event=self.e, verification_status="pending")
        self.assertEqual(self.titles(self.host), [])


class ReminderTests(Base):
    def test_reminder_for_participant_and_host_once(self):
        e = self.event(hours=20)
        e.participants.add(self.fan)
        Notification.objects.all().delete()
        send_event_reminders(self.fan)
        send_event_reminders(self.fan)
        send_event_reminders(self.host)
        self.assertEqual(self.titles(self.fan), ["Pengingat Event"])
        self.assertEqual(self.titles(self.host), ["Pengingat Event"])
        self.assertRegex(self.fan.notifications.get().message, r"Bersih Kali dimulai (hari ini|besok) pukul \d\d:\d\d\.")

    def test_no_reminder_outside_window_or_not_eligible(self):
        for kwargs in (dict(hours=30), dict(hours=-2), dict(hours=5, status="draft"), dict(hours=5, lifecycle_status="ongoing")):
            self.event(**kwargs).participants.add(self.fan)
        self.event(hours=5)
        Notification.objects.all().delete()
        send_event_reminders(self.fan)
        self.assertEqual(self.titles(self.fan), [])

    def test_bell_and_page_trigger_reminder(self):
        self.event(hours=3).participants.add(self.fan)
        Notification.objects.all().delete()
        self.client.login(username="fan", password="x")
        r = self.client.get(reverse("core:home"))
        self.assertContains(r, '<span class="nav-bell-count">1</span>', html=False)
        r = self.client.get(reverse("apps.gamification:notifications"))
        self.assertContains(r, "Pengingat Event")
        self.assertEqual(self.titles(self.fan), ["Pengingat Event"])


class NavActiveStateTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("ana", password="x", is_staff=True)
        self.client.login(username="ana", password="x")

    def peringkat_active(self, url):
        html = self.client.get(url).content.decode()
        link = html[html.rindex('class="', 0, html.index('href="%s"' % reverse("apps.gamification:leaderboard"))):]
        return link.startswith('class="active"')

    def test_peringkat_only_on_ranking_pages(self):
        for name in ("leaderboard", "badges"):
            self.assertTrue(self.peringkat_active(reverse(f"apps.gamification:{name}")), name)
        for name in ("notifications", "my_dashboard"):
            self.assertFalse(self.peringkat_active(reverse(f"apps.gamification:{name}")), name)

    def test_bell_active_on_notifications(self):
        r = self.client.get(reverse("apps.gamification:notifications"))
        self.assertContains(r, 'class="nav-bell is-active"')
        self.assertNotContains(self.client.get(reverse("apps.gamification:badges")), "nav-bell is-active")
