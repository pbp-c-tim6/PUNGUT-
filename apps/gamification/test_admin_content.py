from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.activity.models import ActivityLog, Comment
from apps.events.models import Event, EventComment

from .models import Notification


class ContentModerationTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user("mod", password="x", is_staff=True)
        self.other_staff = User.objects.create_user("mod2", password="x", is_staff=True)
        self.root = User.objects.create_superuser("root", "r@x.id", "x")
        self.ana = User.objects.create_user("ana", password="x", display_name="Ana")
        self.activity = ActivityLog.objects.create(user=self.ana, title="Sapu Kali Ciliwung", description="Bersih bersih", duration_minutes=30)
        self.comment = Comment.objects.create(user=self.ana, activity=self.activity, content="Iklan judi online!!")
        self.event = Event.objects.create(creator=self.staff, title="Aksi Pantai", event_date=timezone.now())
        self.event_comment = EventComment.objects.create(user=self.ana, event=self.event, content="Spam link")
        Notification.objects.all().delete()
        self.url = reverse("apps.gamification:admin_content")

    def delete_url(self, kind, pk):
        return reverse("apps.gamification:admin_content_delete", args=[kind, pk])

    def test_requires_staff(self):
        self.client.login(username="ana", password="x")
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.post(self.delete_url("comment", self.comment.pk))
        self.assertTrue(Comment.objects.filter(pk=self.comment.pk).exists())

    def test_lists_each_kind_with_counts_and_search(self):
        self.client.login(username="mod", password="x")
        r = self.client.get(self.url)
        self.assertContains(r, "Sapu Kali Ciliwung")
        self.assertContains(r, 'Aktivitas <span data-count="activity">1</span>', html=False)
        self.assertContains(r, 'Komentar <span data-count="comment">1</span>', html=False)
        self.assertContains(r, 'Komentar event <span data-count="event_comment">1</span>', html=False)
        self.assertContains(self.client.get(self.url + "?type=comment"), "Iklan judi online")
        self.assertContains(self.client.get(self.url + "?type=event_comment"), "Aksi Pantai")
        self.assertNotContains(self.client.get(self.url + "?q=tidakada"), "Sapu Kali")
        self.assertContains(self.client.get(self.url + "?q=ana"), "Sapu Kali")
        self.assertContains(self.client.get(self.url + "?type=bogus"), "Sapu Kali")

    def test_delete_with_reason_notifies_owner(self):
        self.client.login(username="mod", password="x")
        r = self.client.post(self.delete_url("comment", self.comment.pk), {"reason": "spam", "next": self.url + "?type=comment"})
        self.assertRedirects(r, self.url + "?type=comment", fetch_redirect_response=False)
        self.assertFalse(Comment.objects.filter(pk=self.comment.pk).exists())
        note = self.ana.notifications.get()
        self.assertEqual(note.title, "Konten Dihapus")
        self.assertIn('Komentar kamu "Iklan judi online!!" dihapus admin karena spam.', note.message)

    def test_delete_event_comment_and_activity(self):
        self.client.login(username="mod", password="x")
        self.client.post(self.delete_url("event_comment", self.event_comment.pk), {"reason": "inappropriate"})
        self.assertFalse(EventComment.objects.exists())
        self.client.post(self.delete_url("activity", self.activity.pk), {"reason": "other"})
        self.assertFalse(ActivityLog.objects.exists())
        self.assertIn("melanggar aturan komunitas", self.ana.notifications.order_by("-pk").first().message)

    def test_unsafe_next_and_bad_kind(self):
        self.client.login(username="mod", password="x")
        r = self.client.post(self.delete_url("comment", self.comment.pk), {"reason": "spam", "next": "https://evil.example/"})
        self.assertEqual(r["Location"], self.url + "?type=comment")
        self.assertEqual(self.client.post(self.delete_url("user", self.ana.pk)).status_code, 404)
        self.assertEqual(self.client.get(self.delete_url("activity", self.activity.pk)).status_code, 405)

    def test_staff_cannot_delete_other_staff_or_superuser_content(self):
        staff_post = ActivityLog.objects.create(user=self.other_staff, title="Staff post", duration_minutes=5)
        root_post = ActivityLog.objects.create(user=self.root, title="Root post", duration_minutes=5)
        self.client.login(username="mod", password="x")
        r = self.client.get(self.url)
        self.assertEqual(r.content.decode().count("ad-btn-danger"), 1)
        self.client.post(self.delete_url("activity", staff_post.pk), {"reason": "spam"})
        self.client.post(self.delete_url("activity", root_post.pk), {"reason": "spam"})
        self.assertEqual(ActivityLog.objects.filter(pk__in=[staff_post.pk, root_post.pk]).count(), 2)
        self.client.login(username="root", password="x")
        self.client.post(self.delete_url("activity", staff_post.pk), {"reason": "spam"})
        self.assertFalse(ActivityLog.objects.filter(pk=staff_post.pk).exists())

    def test_own_content_deleted_without_notification(self):
        own = EventComment.objects.create(user=self.staff, event=self.event, content="Salah ketik")
        self.client.login(username="mod", password="x")
        self.client.post(self.delete_url("event_comment", own.pk), {"reason": "other"})
        self.assertFalse(EventComment.objects.filter(pk=own.pk).exists())
        self.assertFalse(self.staff.notifications.filter(title="Konten Dihapus").exists())

    def test_sidebar_link(self):
        self.client.login(username="mod", password="x")
        self.assertContains(self.client.get(reverse("apps.gamification:admin_dashboard")), f'href="{self.url}"')


class AdminSidebarTests(TestCase):
    def test_sidebar_has_only_module_pages(self):
        get_user_model().objects.create_user("mod", password="x", is_staff=True)
        self.client.login(username="mod", password="x")
        r = self.client.get(reverse("apps.gamification:admin_dashboard"))
        for label in ("Ringkasan", "Pengguna", "Moderasi", "Konten"):
            self.assertContains(r, f">{label}</a>")
        self.assertNotContains(r, "/admin/events/")
