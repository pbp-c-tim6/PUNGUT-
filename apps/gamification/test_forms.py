from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Follow
from apps.activity.models import ActivityLog, Comment
from apps.events.models import Event, LocationReport

from .forms import ContentDeleteForm, EventInviteForm, ReportReviewForm
from .models import Notification
from .views import DELETE_REASONS


class ReportReviewFormUnitTests(SimpleTestCase):
    def form(self, data, decision="verify", weight=Decimal("4")):
        return ReportReviewForm(data, decision=decision, report=SimpleNamespace(pk=7, collected_weight_kg=weight))

    def test_verify_uses_existing_weight_when_blank(self):
        form = self.form({})
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["collected_weight_kg"], Decimal("4"))

    def test_verify_corrected_weight(self):
        form = self.form({"collected_weight_kg": "7.25"})
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["collected_weight_kg"], Decimal("7.25"))

    def test_verify_needs_some_weight(self):
        form = self.form({}, weight=None)
        self.assertFalse(form.is_valid())
        self.assertIn("LP-7 belum punya berat sampah", form.errors["__all__"][0])

    def test_rejects_bad_weights(self):
        cases = {
            "abc": "Berat harus berupa angka.",
            "0": "Berat minimal 0.01 kg.",
            "-3": "Berat minimal 0.01 kg.",
            "5000.01": "Berat maksimal 5000 kg per laporan.",
            "1.234": "Berat maksimal 2 angka di belakang koma.",
        }
        for value, message in cases.items():
            form = self.form({"collected_weight_kg": value})
            self.assertFalse(form.is_valid(), value)
            self.assertEqual(form.errors["collected_weight_kg"][0], message, value)

    def test_reject_does_not_need_weight(self):
        self.assertTrue(self.form({}, decision="reject", weight=None).is_valid())


class ContentDeleteFormUnitTests(SimpleTestCase):
    def test_valid_and_invalid_reasons(self):
        self.assertTrue(ContentDeleteForm({"reason": "spam"}, reasons=DELETE_REASONS).is_valid())
        missing = ContentDeleteForm({}, reasons=DELETE_REASONS)
        self.assertEqual(missing.errors["reason"][0], "Pilih alasan penghapusan.")
        bogus = ContentDeleteForm({"reason": "hack"}, reasons=DELETE_REASONS)
        self.assertEqual(bogus.errors["reason"][0], "Pilih alasan penghapusan yang tersedia.")


class EventInviteFormUnitTests(SimpleTestCase):
    def form(self, friends, invited=(), limit=3):
        return EventInviteForm({"friends": friends}, candidates={1, 2, 3, 4, 5}, invited=set(invited), limit=limit)

    def test_valid_selection_drops_already_invited(self):
        form = self.form(["1", "2"], invited={2})
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data["friends"], [1])

    def test_errors(self):
        self.assertEqual(self.form([]).errors["friends"][0], "Pilih minimal satu teman.")
        self.assertIn("tidak bisa diajak", self.form(["1", "99"]).errors["friends"][0])
        self.assertIn("tidak bisa diajak", self.form(["x"]).errors["friends"][0])
        self.assertIn("sudah pernah diajak", self.form(["2"], invited={2}).errors["friends"][0])
        self.assertEqual(self.form(["1", "2", "3", "4"]).errors["friends"][0], "Maksimal 3 teman sekali kirim.")


class FormIntegrationTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user("mod", password="x", is_staff=True)
        self.ana = User.objects.create_user("ana", password="x")
        self.client.login(username="mod", password="x")

    def test_moderation_verify_saves_corrected_weight(self):
        report = LocationReport.objects.create(
            reporter=self.ana, cleanup_status="cleaned",
            collected_weight_kg=Decimal("3"), verification_status="pending",
        )
        url = reverse("apps.gamification:admin_moderation_decide", args=[report.pk, "verify"])
        self.client.post(url, {"collected_weight_kg": "abc"})
        report.refresh_from_db()
        self.assertEqual(report.verification_status, "pending")
        r = self.client.post(url, {"collected_weight_kg": "5.50"}, follow=True)
        report.refresh_from_db()
        self.assertEqual((report.verification_status, report.collected_weight_kg), ("verified", Decimal("5.50")))
        self.assertContains(r, f"LP-{report.pk} diverifikasi")

    def test_moderation_page_prefills_weight(self):
        LocationReport.objects.create(
            reporter=self.ana, cleanup_status="cleaned",
            collected_weight_kg=Decimal("12.5"), verification_status="pending",
        )
        r = self.client.get(reverse("apps.gamification:admin_moderation"))
        self.assertContains(r, 'name="collected_weight_kg"')
        self.assertContains(r, 'value="12.50"')

    def test_content_delete_rejects_bad_reason(self):
        activity = ActivityLog.objects.create(user=self.ana, title="Post", duration_minutes=5)
        comment = Comment.objects.create(user=self.ana, activity=activity, content="hai")
        url = reverse("apps.gamification:admin_content_delete", args=["comment", comment.pk])
        r = self.client.post(url, {"reason": "hack"}, follow=True)
        self.assertTrue(Comment.objects.filter(pk=comment.pk).exists())
        self.assertContains(r, "Pilih alasan penghapusan yang tersedia.")
        self.client.post(url, {})
        self.assertTrue(Comment.objects.filter(pk=comment.pk).exists())

    def test_invite_rejects_stranger_and_over_limit(self):
        User = get_user_model()
        event = Event.objects.create(creator=self.staff, title="E", quota=50, event_date=timezone.now() + timedelta(days=2))
        event.participants.add(self.ana)
        friends = [User.objects.create_user(f"f{i}", password="x") for i in range(21)]
        for friend in friends:
            Follow.objects.create(follower=friend, following=self.ana)
        stranger = User.objects.create_user("stranger", password="x")
        self.client.login(username="ana", password="x")
        url = reverse("apps.gamification:event_invite", args=[event.pk])
        r = self.client.post(url, {"friends": [friends[0].pk, stranger.pk]}, follow=True)
        self.assertContains(r, "Ada teman yang tidak bisa diajak")
        r = self.client.post(url, {"friends": [f.pk for f in friends]}, follow=True)
        self.assertContains(r, "Maksimal 20 teman sekali kirim.")
        self.assertFalse(Notification.objects.filter(title="Ajakan Event").exists())
