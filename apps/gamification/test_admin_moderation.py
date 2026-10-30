from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.events.models import LocationReport

from .models import Notification


class ModerationTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user("admin", password="x", is_staff=True)
        self.member = User.objects.create_user("ana", password="x")
        self.url = reverse("apps.gamification:admin_moderation")
        self.client.login(username="admin", password="x")

    def report(self, **kwargs):
        defaults = {
            "reporter": self.member,
            "title": "Got",
            "cleanup_status": "cleaned",
            "collected_weight_kg": Decimal("3.00"),
        }
        defaults.update(kwargs)
        return LocationReport.objects.create(**defaults)

    def decide(self, report, decision, **data):
        return self.client.post(
            reverse("apps.gamification:admin_moderation_decide", args=[report.pk, decision]), data
        )

    def test_non_staff_blocked(self):
        self.client.login(username="ana", password="x")
        self.assertEqual(self.client.get(self.url).status_code, 302)
        r = self.report()
        self.decide(r, "verify")
        r.refresh_from_db()
        self.assertEqual(r.verification_status, "pending")

    def test_tabs_counts_and_urgency_order(self):
        self.report(title="Biasa", urgency="low")
        self.report(title="Mendesak", urgency="high")
        self.report(title="Belum bersih", cleanup_status="reported", collected_weight_kg=None)
        self.report(title="Selesai", verification_status="verified")
        self.report(title="Tolak", verification_status="rejected")
        r = self.client.get(self.url)
        self.assertEqual(r.context["counts"], {"pending": 2, "high": 1, "rejected": 1, "resolved": 1})
        self.assertEqual([x.title for x in r.context["reports"]], ["Mendesak", "Biasa"])
        self.assertContains(r, "Verifikasi")
        r = self.client.get(self.url + "?status=resolved")
        self.assertEqual([x.title for x in r.context["reports"]], ["Selesai"])
        self.assertNotContains(r, ">Verifikasi<")
        self.assertEqual(self.client.get(self.url + "?status=zzz").context["status"], "pending")

    def test_sort_newest(self):
        old = self.report(title="Lama")
        LocationReport.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=2))
        self.report(title="Baru")
        titles = [x.title for x in self.client.get(self.url + "?sort=newest").context["reports"]]
        self.assertEqual(titles, ["Baru", "Lama"])
        titles = [x.title for x in self.client.get(self.url).context["reports"]]
        self.assertEqual(titles, ["Lama", "Baru"])

    def test_verify_sets_review_fields_and_notifies(self):
        r = self.report()
        response = self.decide(r, "verify")
        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        r.refresh_from_db()
        self.assertEqual(r.verification_status, "verified")
        self.assertEqual(r.reviewed_by, self.staff)
        self.assertIsNotNone(r.reviewed_at)
        n = Notification.objects.get(recipient=self.member)
        self.assertEqual(n.title, "Laporan Diverifikasi")
        self.assertEqual(self.client.get(self.url).context["reviewed_today"], 1)

    def test_reject(self):
        r = self.report()
        self.decide(r, "reject")
        r.refresh_from_db()
        self.assertEqual(r.verification_status, "rejected")
        self.assertTrue(Notification.objects.filter(title="Laporan Ditolak").exists())

    def test_cannot_review_own_report(self):
        r = self.report(reporter=self.staff)
        response = self.decide(r, "verify")
        r.refresh_from_db()
        self.assertEqual(r.verification_status, "pending")
        page = self.client.get(response.url)
        self.assertContains(page, "tidak dapat memverifikasi laporanmu sendiri")

    def test_invalid_decision_and_already_reviewed_404(self):
        r = self.report()
        self.assertEqual(self.decide(r, "delete").status_code, 404)
        done = self.report(verification_status="verified")
        self.assertEqual(self.decide(done, "reject").status_code, 404)

    def test_get_not_allowed(self):
        r = self.report()
        url = reverse("apps.gamification:admin_moderation_decide", args=[r.pk, "verify"])
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_next_redirect_is_safe(self):
        r1 = self.report()
        response = self.decide(r1, "verify", next=self.url + "?status=high")
        self.assertRedirects(response, self.url + "?status=high", fetch_redirect_response=False)
        r2 = self.report()
        response = self.decide(r2, "verify", next="https://evil.example/")
        self.assertRedirects(response, self.url, fetch_redirect_response=False)

    def test_dashboard_links_to_moderation(self):
        r = self.report()
        page = self.client.get(reverse("apps.gamification:admin_dashboard"))
        self.assertContains(page, f'{self.url}#lp-{r.pk}')
