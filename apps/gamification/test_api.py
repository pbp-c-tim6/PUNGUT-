import time
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from apps.accounts.models import UserSettings
from apps.activity.models import ActivityLog, Comment
from apps.events.models import Event, LocationReport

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

    def test_badges_are_returned_for_requested_user(self):
        for index in range(3):
            Event.objects.create(creator=self.budi, title=f"Event {index}")
        self.client.force_authenticate(self.ana)

        response = self.client.get(f"{URL}/users/{self.budi.pk}/badges/")

        self.assertEqual(response.status_code, 200)
        badges = {badge["name"]: badge for badge in response.json()["results"]}
        self.assertEqual(badges["Event host"]["current"], 3)
        self.assertTrue(badges["Event host"]["earned"])

    def test_badges_respect_private_profile_visibility(self):
        UserSettings.objects.create(user=self.budi, is_private=True)

        response = self.client.get(f"{URL}/users/{self.budi.pk}/badges/")
        self.assertEqual(response.status_code, 403)

        self.client.force_authenticate(self.budi)
        response = self.client.get(f"{URL}/users/{self.budi.pk}/badges/")
        self.assertEqual(response.status_code, 200)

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


class AdminApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user("admin", password="x", is_staff=True)
        self.ana = User.objects.create_user("ana", password="x")
        self.report = report(self.ana, "3.00", status="pending")
        self.client.force_authenticate(self.staff)

    def decide(self, target, decision, data=None):
        return self.client.post(f"{URL}/admin/moderation/{target.pk}/{decision}/", data, format="json")

    def test_only_staff_can_use_admin_endpoints(self):
        for user, status in ((None, 401), (self.ana, 403)):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(f"{URL}/admin/summary/").status_code, status)
            self.assertEqual(self.client.get(f"{URL}/admin/moderation/").status_code, status)
            self.assertEqual(self.decide(self.report, "verify").status_code, status)
        self.report.refresh_from_db()
        self.assertEqual(self.report.verification_status, "pending")

    def test_summary(self):
        report(self.ana, "5.00")
        body = self.client.get(f"{URL}/admin/summary/").json()
        self.assertEqual(
            (body["active_members"], body["open_reports"], body["total_reports"], body["resolution_rate"]),
            (2, 1, 2, 50),
        )
        self.assertEqual(len(body["week"]), 7)
        self.assertEqual(body["report_status"][0], {"label": "Resolved", "count": 1, "percent": 50})
        self.assertEqual([r["id"] for r in body["attention"]], [self.report.pk])

    def test_moderation_filter_order_and_fallback(self):
        urgent = report(self.ana, "2.00", status="pending")
        LocationReport.objects.filter(pk=urgent.pk).update(urgency="high", photo="/media/bukti.jpg")
        body = self.client.get(f"{URL}/admin/moderation/?status=xyz").json()
        self.assertEqual(body["status"], "pending")
        self.assertEqual(body["counts"], {"pending": 2, "high": 1, "rejected": 0, "resolved": 0})
        self.assertEqual([r["id"] for r in body["results"]], [urgent.pk, self.report.pk])
        first = body["results"][0]
        self.assertEqual(
            (first["reporter"], first["collected_weight_kg"], first["photo_url"], first["reviewed_by"]),
            ("ana", 2.0, "/media/bukti.jpg", None),
        )
        high = self.client.get(f"{URL}/admin/moderation/?status=high").json()
        self.assertEqual([r["id"] for r in high["results"]], [urgent.pk])

    def test_verify_can_correct_weight_and_notifies_once(self):
        res = self.decide(self.report, "verify", {"collected_weight_kg": "4.25"})
        self.assertEqual(res.status_code, 200)
        self.report.refresh_from_db()
        self.assertEqual(
            (self.report.verification_status, str(self.report.collected_weight_kg), self.report.reviewed_by),
            ("verified", "4.25", self.staff),
        )
        self.assertIsNotNone(self.report.reviewed_at)
        self.assertEqual(self.decide(self.report, "reject").status_code, 404)
        self.assertEqual(Notification.objects.filter(recipient=self.ana).count(), 1)

    def test_reject_keeps_weight(self):
        self.assertEqual(self.decide(self.report, "reject").status_code, 200)
        self.report.refresh_from_db()
        self.assertEqual((self.report.verification_status, self.report.collected_weight_kg), ("rejected", 3))

    def test_invalid_decisions_change_nothing(self):
        own = report(self.staff, "3.00", status="pending")
        res = self.decide(own, "verify")
        self.assertEqual(res.status_code, 403)
        self.assertIn("laporanmu sendiri", res.json()["detail"])
        for data in ({"collected_weight_kg": "0"}, {"collected_weight_kg": "5001"}, {"collected_weight_kg": "abc"}, [1]):
            res = self.decide(self.report, "verify", data)
            self.assertEqual(res.status_code, 400, data)
            self.assertIn("detail", res.json())
        self.assertEqual(self.decide(self.report, "delete").status_code, 404)
        self.assertEqual(self.client.get(f"{URL}/admin/moderation/{self.report.pk}/verify/").status_code, 405)
        self.assertFalse(LocationReport.objects.exclude(verification_status="pending").exists())


class AdminUsersApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user("admin", password="x", is_staff=True)
        self.ana = User.objects.create_user("ana", password="x", display_name="Ana Putri", email="ana@x.id")
        self.budi = User.objects.create_user("budi", password="x", is_active=False)
        report(self.ana, "3.00")
        self.client.force_authenticate(self.staff)

    def toggle(self, target):
        return self.client.post(f"{URL}/admin/users/{target.pk}/toggle-active/")

    def test_only_staff(self):
        for user, status in ((None, 401), (self.ana, 403)):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(f"{URL}/admin/users/").status_code, status)
            self.assertEqual(self.toggle(self.budi).status_code, status)
        self.budi.refresh_from_db()
        self.assertFalse(self.budi.is_active)

    def test_list_filter_and_search(self):
        body = self.client.get(f"{URL}/admin/users/?status=xyz").json()
        self.assertEqual(body["status"], "all")
        self.assertEqual(body["counts"], {"total": 3, "active": 2, "banned": 1})
        self.assertEqual((body["page"], body["num_pages"]), (1, 1))
        banned = self.client.get(f"{URL}/admin/users/?status=banned").json()["results"]
        self.assertEqual([u["username"] for u in banned], ["budi"])
        found = self.client.get(f"{URL}/admin/users/?q=putri").json()["results"]
        self.assertEqual(len(found), 1)
        self.assertEqual(
            (found[0]["username"], found[0]["email"], found[0]["report_count"], found[0]["is_active"]),
            ("ana", "ana@x.id", 1, True),
        )

    def test_toggle_blocks_and_unblocks(self):
        res = self.toggle(self.ana)
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json()["user"]["is_active"])
        self.assertEqual(res.json()["counts"]["banned"], 2)
        self.assertTrue(self.toggle(self.ana).json()["user"]["is_active"])

    def test_cannot_toggle_self_or_other_admin(self):
        other = get_user_model().objects.create_user("admin2", password="x", is_staff=True)
        for target in (self.staff, other):
            res = self.toggle(target)
            self.assertEqual(res.status_code, 403)
            self.assertIn("detail", res.json())
            target.refresh_from_db()
            self.assertTrue(target.is_active)
        self.assertEqual(self.client.post(f"{URL}/admin/users/99999/toggle-active/").status_code, 404)
        self.assertEqual(self.client.get(f"{URL}/admin/users/{self.ana.pk}/toggle-active/").status_code, 405)


class AdminContentApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.staff = User.objects.create_user("admin", password="x", is_staff=True)
        self.other_staff = User.objects.create_user("admin2", password="x", is_staff=True)
        self.ana = User.objects.create_user("ana", password="x", display_name="Ana Putri")
        self.activity = ActivityLog.objects.create(user=self.ana, title="Sapu Kali", description="Bersih", duration_minutes=30)
        self.comment = Comment.objects.create(user=self.ana, activity=self.activity, content="Iklan judi online!!")
        self.staff_post = ActivityLog.objects.create(user=self.other_staff, title="Post admin lain", duration_minutes=5)
        Notification.objects.all().delete()
        self.client.force_authenticate(self.staff)

    def delete(self, kind, pk, data=None):
        return self.client.post(f"{URL}/admin/content/{kind}/{pk}/delete/", data, format="json")

    def test_only_staff(self):
        for user, status in ((None, 401), (self.ana, 403)):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(f"{URL}/admin/content/").status_code, status)
            self.assertEqual(self.delete("comment", self.comment.pk, {"reason": "spam"}).status_code, status)
            self.assertEqual(self.client.post(f"{URL}/admin/export-link/").status_code, status)
        self.assertTrue(Comment.objects.filter(pk=self.comment.pk).exists())

    def test_list_kinds_search_and_permission_flag(self):
        body = self.client.get(f"{URL}/admin/content/?type=xyz").json()
        self.assertEqual(body["type"], "activity")
        self.assertEqual({k["key"]: k["count"] for k in body["kinds"]}, {"activity": 2, "comment": 1, "event_comment": 0})
        self.assertEqual(body["reasons"]["spam"], "spam")
        rows = {r["text"]: r for r in body["results"]}
        self.assertEqual(
            (rows["Sapu Kali"]["author_name"], rows["Sapu Kali"]["where"], rows["Sapu Kali"]["can_delete"]),
            ("Ana Putri", "Postingan pribadi", True),
        )
        self.assertFalse(rows["Post admin lain"]["can_delete"])
        found = self.client.get(f"{URL}/admin/content/?type=comment&q=judi").json()
        self.assertEqual([r["id"] for r in found["results"]], [self.comment.pk])

    def test_delete_notifies_owner_and_validates(self):
        self.assertEqual(self.delete("comment", self.comment.pk).status_code, 400)
        self.assertEqual(self.delete("comment", self.comment.pk, {"reason": "xyz"}).status_code, 400)
        self.assertEqual(self.delete("activity", self.staff_post.pk, {"reason": "spam"}).status_code, 403)
        self.assertEqual(self.delete("bogus", self.comment.pk, {"reason": "spam"}).status_code, 404)
        res = self.delete("comment", self.comment.pk, {"reason": "spam"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["counts"]["comment"], 0)
        note = Notification.objects.get(recipient=self.ana)
        self.assertIn("karena spam", note.message)

    def test_export_link_opens_csv_without_login(self):
        url = self.client.post(f"{URL}/admin/export-link/").json()["url"]
        report(self.ana, "3.00")
        self.client.force_authenticate(None)
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertIn("text/csv", res["Content-Type"])
        self.assertIn("Pelapor", res.content.decode("utf-8-sig"))

    def test_export_rejects_bad_expired_or_demoted_token(self):
        self.assertEqual(self.client.get(f"{URL}/admin/export/?token=palsu").status_code, 403)
        self.assertEqual(self.client.get(f"{URL}/admin/export/").status_code, 403)
        url = self.client.post(f"{URL}/admin/export-link/").json()["url"]
        get_user_model().objects.filter(pk=self.staff.pk).update(is_staff=False)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.staff.is_staff = True
        self.staff.save()
        url = self.client.post(f"{URL}/admin/export-link/").json()["url"]
        later = time.time() + 301
        with mock.patch("django.core.signing.time.time", return_value=later):
            self.assertEqual(self.client.get(url).status_code, 403)
