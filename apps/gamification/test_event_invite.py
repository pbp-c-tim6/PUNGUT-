from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Follow
from apps.events.models import Event

from .models import Notification


class EventInviteTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.host = User.objects.create_user("host", password="x")
        self.ana = User.objects.create_user("ana", password="x", display_name="Ana")
        self.budi = User.objects.create_user("budi", password="x")
        self.cici = User.objects.create_user("cici", password="x")
        self.dodi = User.objects.create_user("dodi", password="x")
        self.stranger = User.objects.create_user("stranger", password="x")
        Follow.objects.create(follower=self.ana, following=self.budi)
        Follow.objects.create(follower=self.cici, following=self.ana)
        Follow.objects.create(follower=self.ana, following=self.dodi)
        Follow.objects.create(follower=self.dodi, following=self.ana)
        Follow.objects.create(follower=self.ana, following=self.host)
        self.event = Event.objects.create(
            creator=self.host, title="Bersih Kali", status="published", quota=10,
            event_date=timezone.now() + timedelta(days=3), location_name="Depok",
        )
        self.event.participants.add(self.ana)
        Notification.objects.all().delete()
        self.url = reverse("apps.gamification:event_invite", args=[self.event.pk])

    def invites(self):
        return Notification.objects.filter(title="Ajakan Event")

    def test_requires_login_and_participation(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.login(username="stranger", password="x")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.client.login(username="host", password="x")
        self.assertEqual(self.client.get(self.url).status_code, 200)

    def test_lists_followers_and_following_except_host_and_participants(self):
        self.event.participants.add(self.budi)
        self.client.login(username="ana", password="x")
        r = self.client.get(self.url)
        self.assertContains(r, "@cici · Mengikutimu")
        self.assertContains(r, "@dodi · Saling mengikuti")
        self.assertNotContains(r, "@budi")
        self.assertNotContains(r, "@host")
        self.assertNotContains(r, "@stranger")
        self.assertContains(r, "Sisa 8 tempat")

    def test_send_invites_once(self):
        self.client.login(username="ana", password="x")
        r = self.client.post(self.url, {"friends": [self.budi.pk, self.cici.pk, self.stranger.pk, "x"]})
        self.assertRedirects(r, self.url, fetch_redirect_response=False)
        self.assertEqual(sorted(self.invites().values_list("recipient__username", flat=True)), ["budi", "cici"])
        note = self.budi.notifications.get()
        self.assertEqual(note.category, "event")
        self.assertEqual(note.url, reverse("events:event_detail", args=[self.event.pk]))
        self.assertRegex(note.message, r"^Ana mengajakmu ikut event Bersih Kali pada \d\d/\d\d/\d{4} pukul \d\d:\d\d\.$")
        self.client.post(self.url, {"friends": [self.budi.pk]})
        self.assertEqual(self.invites().count(), 2)
        self.assertContains(self.client.get(self.url), "Sudah diajak")

    def test_nothing_selected(self):
        self.client.login(username="ana", password="x")
        r = self.client.post(self.url, {}, follow=True)
        self.assertContains(r, "Pilih minimal satu teman")
        self.assertEqual(self.invites().count(), 0)

    def test_closed_or_full_event_blocks_invites(self):
        self.client.login(username="ana", password="x")
        self.event.lifecycle_status = "ongoing"
        self.event.save()
        r = self.client.post(self.url, {"friends": [self.budi.pk]}, follow=True)
        self.assertContains(r, "sudah dimulai")
        self.event.lifecycle_status = "not_started"
        self.event.quota = 1
        self.event.save()
        r = self.client.post(self.url, {"friends": [self.budi.pk]}, follow=True)
        self.assertContains(r, "Kuota event sudah penuh")
        self.assertEqual(self.invites().count(), 0)

    def test_draft_event_404(self):
        self.event.status = "draft"
        self.event.save()
        self.client.login(username="ana", password="x")
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_dashboard_has_invite_link(self):
        self.client.login(username="ana", password="x")
        r = self.client.get(reverse("apps.gamification:my_dashboard"))
        self.assertContains(r, f'href="{self.url}"')
        self.assertContains(r, "Ajak teman")

    def test_empty_state(self):
        self.client.login(username="host", password="x")
        self.event.participants.add(self.budi)
        r = self.client.get(self.url)
        self.assertContains(r, "Belum ada teman yang bisa diajak")
