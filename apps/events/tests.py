from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Event, EventComment


class EventModelAndViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='tester',
            email='tester@example.com',
            password='securepass123',
        )
        self.event = Event.objects.create(
            title='Beach Cleanup',
            description='Community cleaning activity by the shoreline.',
            creator=self.user,
            location_name='Pantai Kuta',
            latitude='-8.712',
            longitude='115.170',
            event_date=timezone.now() + timedelta(days=3),
            quota=20,
        )

    def test_event_model_can_be_created(self):
        self.assertEqual(str(self.event), 'Beach Cleanup')
        self.assertEqual(self.event.creator, self.user)

    def test_event_list_page_returns_200(self):
        response = self.client.get(reverse('events:event_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.event.title)

    def test_event_api_is_public_json_and_requires_auth_for_writes(self):
        api_url = reverse('events_api:event_list')
        Event.objects.create(
            title='Private draft',
            creator=self.user,
            event_date=timezone.now() + timedelta(days=4),
            status='draft',
        )
        Event.objects.create(
            title='Archived event',
            creator=self.user,
            event_date=timezone.now() + timedelta(days=5),
            is_archived=True,
        )

        response = self.client.get(api_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/json')
        payload = response.json()
        self.assertEqual(len(payload), 1)
        self.assertEqual(
            set(payload[0]),
            {
                'id', 'title', 'description', 'location_name', 'latitude',
                'longitude', 'event_date', 'event_end', 'quota', 'category',
                'category_label', 'lifecycle_status', 'lifecycle_status_label',
                'organizer', 'organizer_display_name', 'cover_image', 'status',
                'status_label', 'participant_count', 'is_joined', 'is_owner',
                'can_join', 'can_cancel_join',
            },
        )
        self.assertEqual(payload[0]['id'], self.event.pk)
        self.assertEqual(payload[0]['title'], self.event.title)
        self.assertEqual(payload[0]['organizer'], self.user.username)
        self.assertEqual(payload[0]['category_label'], self.event.get_category_display())

        write_response = self.client.post(api_url, {'title': 'Injected event'})
        self.assertEqual(write_response.status_code, 401)
        self.assertFalse(Event.objects.filter(title='Injected event').exists())

    def test_event_detail_page_returns_200(self):
        response = self.client.get(
            reverse('events:event_detail', args=[self.event.pk]),
        )
        self.assertEqual(response.status_code, 200)

    def test_event_create_requires_login(self):
        response = self.client.get(reverse('events:event_create'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response.url)
        self.assertIn('next=', response.url)

    def test_join_is_post_only_and_unique(self):
        self.event.event_date = timezone.now() + timedelta(days=2)
        self.event.save()
        self.client.force_login(self.user)
        url = reverse('events:event_join', args=[self.event.pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.post(url)
        self.client.post(url)
        self.assertEqual(self.event.participants.count(), 1)

    def test_comment_and_like_are_persisted(self):
        self.client.force_login(self.user)
        self.client.post(
            reverse('events:event_comment_create', args=[self.event.pk]),
            {'content': 'Saya ikut!'},
        )
        comment = EventComment.objects.get(event=self.event)
        self.client.post(
            reverse('events:event_comment_like', args=[self.event.pk, comment.pk]),
        )
        self.assertEqual(comment.likes.count(), 1)

    def test_draft_is_private_to_creator(self):
        draft = Event.objects.create(
            title='Draft event',
            creator=self.user,
            status='draft',
        )
        self.assertEqual(
            self.client.get(
                reverse('events:event_detail', args=[draft.pk]),
            ).status_code,
            404,
        )
        self.client.force_login(self.user)
        self.assertEqual(
            self.client.get(
                reverse('events:event_detail', args=[draft.pk]),
            ).status_code,
            200,
        )

    def test_publish_and_save_draft(self):
        self.client.force_login(self.user)
        base = {
            'title': 'Saturday Shoreline Cleanup',
            'description': 'Clean the public beach together.',
            'event_day': (timezone.localdate() + timedelta(days=3)).isoformat(),
            'start_time': '09:00',
            'end_time': '11:00',
            'location_name': 'Pantai Kuta',
            'quota': '15',
            'category': 'beach',
            'organizer_notes': '',
            'latitude': '',
            'longitude': '',
        }
        response = self.client.post(
            reverse('events:event_create'),
            {**base, 'publish': '1'},
        )
        published = Event.objects.get(title=base['title'])
        self.assertEqual(published.status, 'published')
        self.assertRedirects(
            response,
            reverse('events:event_detail', args=[published.pk]),
        )
        response = self.client.post(reverse('events:event_create'), {'save_draft': '1'})
        draft = Event.objects.get(status='draft', creator=self.user)
        self.assertIsNone(draft.event_date)
        self.assertRedirects(
            response,
            reverse('events:event_detail', args=[draft.pk]),
        )
