from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.events.models import Event, LocationReport


class AdminUsersTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.boss = User.objects.create_superuser("boss", password="x")
        self.mod = User.objects.create_user("mod", password="x", is_staff=True)
        self.ana = User.objects.create_user("ana", password="x", display_name="Ana Putri", email="ana@mail.id")
        self.budi = User.objects.create_user("budi", password="x", is_active=False)
        self.url = reverse("apps.gamification:admin_users")

    def toggle(self, user, **data):
        return self.client.post(reverse("apps.gamification:admin_user_toggle", args=[user.pk]), data)

    def test_only_staff(self):
        self.client.login(username="ana", password="x")
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.toggle(self.budi)
        self.budi.refresh_from_db()
        self.assertFalse(self.budi.is_active)

    def test_list_filters_search_and_counts(self):
        LocationReport.objects.create(reporter=self.ana, title="a")
        LocationReport.objects.create(reporter=self.ana, title="b")
        Event.objects.create(title="e", creator=self.ana)
        self.client.login(username="mod", password="x")
        r = self.client.get(self.url)
        self.assertEqual(r.context["counts"], {"total": 4, "active": 3, "banned": 1})
        ana = next(u for u in r.context["page"].object_list if u.username == "ana")
        self.assertEqual((ana.report_count, ana.event_count), (2, 1))
        names = [u.username for u in self.client.get(self.url + "?status=banned").context["page"].object_list]
        self.assertEqual(names, ["budi"])
        for q in ("putri", "ANA@MAIL", "an"):
            names = [u.username for u in self.client.get(self.url, {"q": q}).context["page"].object_list]
            self.assertIn("ana", names)
        names = [u.username for u in self.client.get(self.url, {"q": "zzz"}).context["page"].object_list]
        self.assertEqual(names, [])
        self.assertEqual(self.client.get(self.url + "?status=xx").context["status"], "all")

    def test_ban_blocks_login_and_kills_session_then_unban(self):
        member = self.client_class()
        member.login(username="ana", password="x")
        self.assertEqual(member.get(reverse("apps.gamification:badges")).status_code, 200)

        self.client.login(username="mod", password="x")
        r = self.toggle(self.ana)
        self.assertRedirects(r, self.url, fetch_redirect_response=False)
        self.ana.refresh_from_db()
        self.assertFalse(self.ana.is_active)
        self.assertContains(self.client.get(self.url), "diblokir dan tidak bisa login lagi")

        self.assertEqual(member.get(reverse("apps.gamification:badges")).status_code, 302)
        self.assertFalse(self.client_class().login(username="ana", password="x"))

        self.toggle(self.ana)
        self.ana.refresh_from_db()
        self.assertTrue(self.ana.is_active)
        self.assertTrue(self.client_class().login(username="ana", password="x"))

    def test_cannot_ban_self_superuser_or_staff_without_superuser(self):
        self.client.login(username="mod", password="x")
        self.toggle(self.mod)
        self.toggle(self.boss)
        other_mod = get_user_model().objects.create_user("mod2", password="x", is_staff=True)
        self.toggle(other_mod)
        for u in (self.mod, self.boss, other_mod):
            u.refresh_from_db()
            self.assertTrue(u.is_active)
        page = self.client.get(self.url)
        self.assertContains(page, "tidak punya izin")

    def test_superuser_can_ban_staff(self):
        self.client.login(username="boss", password="x")
        self.toggle(self.mod)
        self.mod.refresh_from_db()
        self.assertFalse(self.mod.is_active)

    def test_buttons_hidden_where_not_allowed(self):
        self.client.login(username="mod", password="x")
        html = self.client.get(self.url).content.decode()
        self.assertNotIn(reverse("apps.gamification:admin_user_toggle", args=[self.mod.pk]), html)
        self.assertNotIn(reverse("apps.gamification:admin_user_toggle", args=[self.boss.pk]), html)
        self.assertIn(reverse("apps.gamification:admin_user_toggle", args=[self.ana.pk]), html)
        self.assertIn(">Unban<", html)

    def test_get_not_allowed_and_safe_next(self):
        self.client.login(username="mod", password="x")
        url = reverse("apps.gamification:admin_user_toggle", args=[self.ana.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        r = self.toggle(self.ana, next="https://evil.example/")
        self.assertRedirects(r, self.url, fetch_redirect_response=False)
        r = self.toggle(self.ana, next=self.url + "?status=banned")
        self.assertRedirects(r, self.url + "?status=banned", fetch_redirect_response=False)

    def test_pagination(self):
        User = get_user_model()
        for i in range(30):
            User.objects.create_user(f"u{i:02d}", password="x")
        self.client.login(username="mod", password="x")
        first = self.client.get(self.url)
        self.assertEqual(len(first.context["page"].object_list), 25)
        self.assertContains(first, "Halaman 1 dari 2")
        second = self.client.get(self.url + "?page=2")
        self.assertEqual(len(second.context["page"].object_list), 9)
