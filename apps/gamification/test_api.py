from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from apps.events.models import LocationReport

from .models import Notification
from .test_leaderboard_badges import report

URL = "/api/gamification"


class LeaderboardApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.ana = User.objects.create_user("ana", password="x", display_name="Ana Putri", neighborhood="Depok")
        self.budi = User.objects.create_user("budi", password="x", neighborhood="Bekasi")
        self.cici = User.objects.create_user("cici", password="x", neighborhood="")

    def test_guest_sees_month_ranking_as_json(self):
        report(self.ana, "10.50")
        report(self.budi, "4.00")
        report(self.budi, "99.00", status="pending")  # belum diverifikasi: tidak dihitung
        res = self.client.get(f"{URL}/leaderboard/")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["period"], "month")
        self.assertEqual(body["participant_count"], 2)
        self.assertEqual(body["total_waste_kg"], 14.5)
        self.assertEqual(body["total_points"], 14)
        first = body["results"][0]
        self.assertEqual(
            (first["rank"], first["name"], first["username"], first["impact_kg"], first["points"], first["cleanups"]),
            (1, "Ana Putri", "ana", 10.5, 10, 1),
        )

    def test_period_all_includes_old_reports(self):
        old = report(self.budi, "40.00")
        LocationReport.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=70))
        self.assertEqual(self.client.get(f"{URL}/leaderboard/").json()["results"], [])
        everything = self.client.get(f"{URL}/leaderboard/?period=all").json()
        self.assertEqual(everything["results"][0]["username"], "budi")

    def test_ties_share_rank(self):
        report(self.ana, "5.00")
        report(self.budi, "5.00")
        ranks = [r["rank"] for r in self.client.get(f"{URL}/leaderboard/").json()["results"]]
        self.assertEqual(ranks, [1, 1])

    def test_neighborhood_needs_login_and_profile_field(self):
        report(self.ana, "3.00")
        report(self.budi, "9.00")
        guest = self.client.get(f"{URL}/leaderboard/?period=neighborhood").json()
        self.assertTrue(guest["needs_neighborhood"])
        self.assertEqual(guest["results"], [])

        self.client.force_authenticate(self.ana)
        mine = self.client.get(f"{URL}/leaderboard/?period=neighborhood").json()
        self.assertFalse(mine["needs_neighborhood"])
        self.assertEqual([r["username"] for r in mine["results"]], ["ana"])

        self.client.force_authenticate(self.cici)
        self.assertTrue(self.client.get(f"{URL}/leaderboard/?period=neighborhood").json()["needs_neighborhood"])

    def test_unknown_period_falls_back_to_month(self):
        self.assertEqual(self.client.get(f"{URL}/leaderboard/?period=xyz").json()["period"], "month")


class NotificationApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.ana = User.objects.create_user("ana", password="x")
        self.budi = User.objects.create_user("budi", password="x")
        self.event_note = Notification.objects.create(recipient=self.ana, category="event", title="Event baru")
        self.read_note = Notification.objects.create(
            recipient=self.ana, category="community", title="Komentar", is_read=True
        )
        self.other = Notification.objects.create(recipient=self.budi, title="Punya Budi")
        token = Token.objects.create(user=self.ana)
        self.auth = {"HTTP_AUTHORIZATION": f"Token {token.key}"}

    def test_requires_login(self):
        self.assertEqual(self.client.get(f"{URL}/notifications/").status_code, 401)

    def test_lists_only_own_notifications(self):
        body = self.client.get(f"{URL}/notifications/", **self.auth).json()
        self.assertEqual(body["unread_count"], 1)
        self.assertEqual({n["title"] for n in body["results"]}, {"Event baru", "Komentar"})
        self.assertEqual(body["results"][0]["category_label"], "Komunitas")

    def test_filter_unread(self):
        body = self.client.get(f"{URL}/notifications/?filter=unread", **self.auth).json()
        self.assertEqual([n["title"] for n in body["results"]], ["Event baru"])

    def test_mark_one_read(self):
        res = self.client.post(f"{URL}/notifications/{self.event_note.pk}/read/", **self.auth)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["is_read"])
        self.event_note.refresh_from_db()
        self.assertTrue(self.event_note.is_read)

    def test_cannot_read_other_users_notification(self):
        res = self.client.post(f"{URL}/notifications/{self.other.pk}/read/", **self.auth)
        self.assertEqual(res.status_code, 404)
        self.other.refresh_from_db()
        self.assertFalse(self.other.is_read)

    def test_mark_all_read_only_touches_own(self):
        res = self.client.post(f"{URL}/notifications/read-all/", **self.auth)
        self.assertEqual(res.json()["updated"], 1)
        self.assertFalse(Notification.objects.filter(recipient=self.ana, is_read=False).exists())
        self.other.refresh_from_db()
        self.assertFalse(self.other.is_read)


class ProgressApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.ana = User.objects.create_user("ana", password="x")
        self.budi = User.objects.create_user("budi", password="x")

    def test_progress_endpoints_need_login(self):
        for path in ("badges", "me"):
            self.assertEqual(self.client.get(f"{URL}/{path}/").status_code, 401)

    def test_badges_show_progress(self):
        report(self.ana, "30.00", category="waterway")
        self.client.force_authenticate(self.ana)
        body = self.client.get(f"{URL}/badges/").json()
        by_name = {b["name"]: b for b in body["results"]}
        self.assertEqual((body["earned_count"], body["total_count"]), (3, 12))
        self.assertTrue(by_name["River guardian"]["earned"])
        self.assertEqual((by_name["Century club"]["current"], by_name["Century club"]["earned"]), (30.0, False))
        self.assertIsNone(by_name["Early bird"]["current"])
        self.assertEqual(body["streak"]["building"], 1)

    def test_me_counts_only_own_verified_data(self):
        report(self.budi, "50.00")
        report(self.ana, "10.00")
        report(self.ana, "5.00", status="pending")
        self.client.force_authenticate(self.ana)
        body = self.client.get(f"{URL}/me/").json()
        self.assertEqual(
            (body["total_kg"], body["cleanups"], body["pending_reports"], body["rank"], body["leader_count"]),
            (10.0, 1, 1, 2, 2),
        )
