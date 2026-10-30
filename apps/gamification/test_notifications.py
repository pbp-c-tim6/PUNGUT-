from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Follow
from apps.activity.models import ActivityLog, Comment
from apps.events.models import Event, LocationReport

from .models import Notification


class NotificationTriggerTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.ana = User.objects.create_user("ana", password="x", display_name="Ana")
        self.budi = User.objects.create_user("budi", password="x")

    def test_follow_notifies_followed_user(self):
        Follow.objects.create(follower=self.budi, following=self.ana)
        n = Notification.objects.get()
        self.assertEqual((n.recipient, n.category, n.title), (self.ana, "community", "Pengikut Baru"))
        self.assertIn("budi", n.message)

    def test_comment_and_reply_notify_right_people_not_self(self):
        activity = ActivityLog.objects.create(user=self.ana, title="Taman", duration_minutes=10)
        Comment.objects.create(user=self.ana, activity=activity, content="self")
        self.assertEqual(Notification.objects.count(), 0)
        parent = Comment.objects.create(user=self.budi, activity=activity, content="hai")
        self.assertEqual(Notification.objects.get().title, "Komentar Baru")
        Comment.objects.create(user=self.ana, activity=activity, content="balas", parent=parent)
        reply = Notification.objects.filter(title="Balasan Komentar").get()
        self.assertEqual(reply.recipient, self.budi)
        self.assertEqual(reply.url, reverse("apps.activity:activity_detail", args=[activity.pk]))

    def test_joining_event_notifies_creator(self):
        event = Event.objects.create(title="Pantai", creator=self.ana)
        event.participants.add(self.ana)
        self.assertEqual(Notification.objects.count(), 0)
        event.participants.add(self.budi)
        n = Notification.objects.get()
        self.assertEqual((n.recipient, n.category, n.title), (self.ana, "event", "Peserta Baru"))
        other = Event.objects.create(title="Sungai", creator=self.ana)
        self.budi.joined_events.add(other)
        self.assertEqual(Notification.objects.filter(title="Peserta Baru").count(), 2)

    def test_report_review_notifies_once(self):
        report = LocationReport.objects.create(reporter=self.ana, title="Got", cleanup_status="cleaned", collected_weight_kg=Decimal("4.50"))
        self.assertEqual(Notification.objects.count(), 0)
        report.verification_status = "verified"
        report.save()
        report.cleanup_notes = "edit"
        report.save()
        n = Notification.objects.get()
        self.assertEqual((n.recipient, n.category, n.title), (self.ana, "report", "Laporan Diverifikasi"))
        self.assertIn("4.50 kg", n.message)
        report.verification_status = "rejected"
        report.save()
        self.assertTrue(Notification.objects.filter(title="Laporan Ditolak").exists())


class NotificationPageTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.ana = User.objects.create_user("ana", password="x")
        self.budi = User.objects.create_user("budi", password="x")
        self.client.login(username="ana", password="x")

    def make(self, **kwargs):
        defaults = {"recipient": self.ana, "title": "Halo", "category": "community"}
        defaults.update(kwargs)
        return Notification.objects.create(**defaults)

    def test_requires_login(self):
        self.client.logout()
        r = self.client.get(reverse("apps.gamification:notifications"))
        self.assertEqual(r.status_code, 302)

    def test_lists_only_own_and_groups_by_day(self):
        self.make(title="Baru")
        old = self.make(title="Lama")
        Notification.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=1))
        self.make(recipient=self.budi, title="Rahasia budi")
        r = self.client.get(reverse("apps.gamification:notifications"))
        self.assertContains(r, "Baru")
        self.assertContains(r, "Hari ini")
        self.assertContains(r, "Kemarin")
        self.assertNotContains(r, "Rahasia budi")

    def test_filters(self):
        self.make(title="Ev", category="event")
        self.make(title="Lap", category="report", is_read=True)
        r = self.client.get(reverse("apps.gamification:notifications") + "?filter=event")
        self.assertContains(r, "<strong>Ev</strong>")
        self.assertNotContains(r, "<strong>Lap</strong>")
        r = self.client.get(reverse("apps.gamification:notifications") + "?filter=unread")
        self.assertContains(r, "<strong>Ev</strong>")
        self.assertNotContains(r, "<strong>Lap</strong>")
        r = self.client.get(reverse("apps.gamification:notifications") + "?filter=xyz")
        self.assertEqual(r.context["selected"], "all")

    def test_open_marks_read_and_redirects_safely(self):
        n = self.make(url="/events/")
        r = self.client.post(reverse("apps.gamification:notification_open", args=[n.pk]))
        self.assertRedirects(r, "/events/", fetch_redirect_response=False)
        n.refresh_from_db()
        self.assertTrue(n.is_read)
        evil = self.make(url="https://evil.example/")
        r = self.client.post(reverse("apps.gamification:notification_open", args=[evil.pk]))
        self.assertRedirects(r, reverse("apps.gamification:notifications"))

    def test_cannot_open_other_users_notification_and_get_not_allowed(self):
        theirs = self.make(recipient=self.budi)
        r = self.client.post(reverse("apps.gamification:notification_open", args=[theirs.pk]))
        self.assertEqual(r.status_code, 404)
        mine = self.make()
        r = self.client.get(reverse("apps.gamification:notification_open", args=[mine.pk]))
        self.assertEqual(r.status_code, 405)

    def test_mark_all_read_only_mine(self):
        self.make()
        self.make()
        other = self.make(recipient=self.budi)
        self.client.post(reverse("apps.gamification:notifications_mark_all"))
        self.assertFalse(Notification.objects.filter(recipient=self.ana, is_read=False).exists())
        other.refresh_from_db()
        self.assertFalse(other.is_read)
