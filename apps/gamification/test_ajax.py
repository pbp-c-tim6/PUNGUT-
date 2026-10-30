from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Follow
from apps.activity.models import ActivityLog, Comment
from apps.events.models import Event, LocationReport

from .models import Notification

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


class AjaxTestCase(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user("mod", password="x", is_staff=True)
        self.ana = User.objects.create_user("ana", password="x", display_name="Ana")
        self.client.login(username="mod", password="x")

    def assertNoFlashMessages(self, response):
        self.assertEqual(list(get_messages(response.wsgi_request)), [])


class NotificationAjaxTests(AjaxTestCase):
    def test_mark_all_read_json(self):
        Notification.objects.create(recipient=self.staff, title="A")
        Notification.objects.create(recipient=self.staff, title="B")
        r = self.client.post(reverse("apps.gamification:notifications_mark_all"), **AJAX)
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertTrue(data["read_all"])
        self.assertEqual(data["counts"], {"unread": ""})
        self.assertFalse(self.staff.notifications.filter(is_read=False).exists())

    def test_page_marks_form_and_counter_for_js(self):
        Notification.objects.create(recipient=self.staff, title="A")
        r = self.client.get(reverse("apps.gamification:notifications"))
        self.assertContains(r, "gamification/js/ajax-actions.js")
        self.assertContains(r, 'data-count="unread">1</span>', html=False)
        self.assertContains(r, "data-ajax>")


class ModerationAjaxTests(AjaxTestCase):
    def report(self, **extra):
        values = dict(reporter=self.ana, cleanup_status="cleaned", collected_weight_kg=Decimal("3"), verification_status="pending")
        values.update(extra)
        return LocationReport.objects.create(**values)

    def url(self, report, decision):
        return reverse("apps.gamification:admin_moderation_decide", args=[report.pk, decision])

    def test_verify_json_removes_card_and_updates_counts(self):
        report = self.report()
        self.report()
        r = self.client.post(self.url(report, "verify"), {"collected_weight_kg": "4.5"}, **AJAX)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertTrue(data["remove"])
        self.assertEqual(data["counts"]["pending"], 1)
        self.assertEqual(data["counts"]["resolved"], 1)
        self.assertIn(f"LP-{report.pk} diverifikasi", data["message"])
        self.assertNoFlashMessages(r)
        report.refresh_from_db()
        self.assertEqual(report.collected_weight_kg, Decimal("4.5"))

    def test_invalid_weight_is_400_json(self):
        report = self.report()
        r = self.client.post(self.url(report, "verify"), {"collected_weight_kg": "-1"}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json(), {"ok": False, "message": "Berat minimal 0.01 kg."})
        self.assertNoFlashMessages(r)

    def test_own_report_is_403_json(self):
        report = self.report(reporter=self.staff)
        r = self.client.post(self.url(report, "reject"), **AJAX)
        self.assertEqual(r.status_code, 403)
        self.assertFalse(r.json()["ok"])

    def test_page_wires_cards_and_counts(self):
        self.report()
        r = self.client.get(reverse("apps.gamification:admin_moderation"))
        self.assertContains(r, "data-ajax-list")
        self.assertContains(r, "data-ajax-item")
        self.assertContains(r, 'data-count="pending">1</span>', html=False)


class UserToggleAjaxTests(AjaxTestCase):
    def test_ban_returns_rendered_row_and_counts(self):
        url = reverse("apps.gamification:admin_user_toggle", args=[self.ana.pk])
        r = self.client.post(url, {"next": "/gamification/dashboard/users/?status=all"}, **AJAX)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertIn("Ana diblokir", data["message"])
        self.assertIn("data-ajax-item", data["html"])
        self.assertIn("Diblokir", data["html"])
        self.assertIn(">Unban<", data["html"])
        self.assertIn('value="/gamification/dashboard/users/?status=all"', data["html"])
        self.assertEqual(data["counts"]["banned"], 1)
        self.ana.refresh_from_db()
        self.assertFalse(self.ana.is_active)

    def test_cannot_ban_self_json(self):
        url = reverse("apps.gamification:admin_user_toggle", args=[self.staff.pk])
        r = self.client.post(url, **AJAX)
        self.assertEqual(r.status_code, 403)
        self.assertIn("akunmu sendiri", r.json()["message"])

    def test_non_ajax_still_redirects_with_message(self):
        url = reverse("apps.gamification:admin_user_toggle", args=[self.ana.pk])
        r = self.client.post(url)
        self.assertRedirects(r, reverse("apps.gamification:admin_users"), fetch_redirect_response=False)
        self.assertIn("diblokir", str(list(get_messages(r.wsgi_request))[0]))


class ContentDeleteAjaxTests(AjaxTestCase):
    def test_delete_json_with_counts(self):
        activity = ActivityLog.objects.create(user=self.ana, title="Post", duration_minutes=5)
        comment = Comment.objects.create(user=self.ana, activity=activity, content="spam!!")
        url = reverse("apps.gamification:admin_content_delete", args=["comment", comment.pk])
        data = self.client.post(url, {"reason": "spam"}, **AJAX).json()
        self.assertTrue(data["ok"])
        self.assertTrue(data["remove"])
        self.assertEqual(data["counts"], {"activity": 1, "comment": 0, "event_comment": 0})
        self.assertFalse(Comment.objects.exists())

    def test_bad_reason_json(self):
        activity = ActivityLog.objects.create(user=self.ana, title="Post", duration_minutes=5)
        url = reverse("apps.gamification:admin_content_delete", args=["activity", activity.pk])
        r = self.client.post(url, {"reason": "nope"}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertTrue(ActivityLog.objects.exists())


class InviteAjaxTests(AjaxTestCase):
    def setUp(self):
        super().setUp()
        self.budi = get_user_model().objects.create_user("budi", password="x")
        Follow.objects.create(follower=self.budi, following=self.ana)
        self.event = Event.objects.create(creator=self.staff, title="E", quota=10, event_date=timezone.now() + timedelta(days=1))
        self.event.participants.add(self.ana)
        self.client.login(username="ana", password="x")
        self.url = reverse("apps.gamification:event_invite", args=[self.event.pk])

    def test_invite_json_returns_invited_ids(self):
        data = self.client.post(self.url, {"friends": [self.budi.pk]}, **AJAX).json()
        self.assertEqual(data, {"ok": True, "message": "Ajakan terkirim ke 1 teman.", "invited": [self.budi.pk]})
        self.assertTrue(self.budi.notifications.filter(title="Ajakan Event").exists())

    def test_invite_errors_json(self):
        r = self.client.post(self.url, {}, **AJAX)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["message"], "Pilih minimal satu teman.")
