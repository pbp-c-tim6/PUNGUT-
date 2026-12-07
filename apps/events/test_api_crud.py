from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Event


class EventApiCrudTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(
            username='api-event-owner',
            password='safe-password',
        )
        self.outsider = user_model.objects.create_user(
            username='api-event-outsider',
            password='safe-password',
        )
        start = timezone.now() + timedelta(days=4)
        self.event = Event.objects.create(
            title='River Cleanup',
            description='Collect litter along the river.',
            creator=self.owner,
            location_name='North River Gate',
            latitude='-6.200000',
            longitude='106.900000',
            event_date=start,
            event_end=start + timedelta(hours=2),
            quota=12,
            category='river',
        )
        self.client = APIClient()
        self.list_url = reverse('events_api:event_list')
        self.detail_url = reverse('events_api:event_detail', args=[self.event.pk])

    def event_payload(self, **overrides):
        start = timezone.now() + timedelta(days=6)
        payload = {
            'title': 'Park Cleanup',
            'description': 'Collect litter from the public park.',
            'location_name': 'Central Park',
            'latitude': '-6.180000',
            'longitude': '106.830000',
            'event_date': start.isoformat(),
            'event_end': (start + timedelta(hours=2)).isoformat(),
            'quota': 15,
            'category': 'park',
            'status': 'published',
            'organizer_notes': 'Meet by the north entrance.',
        }
        payload.update(overrides)
        return payload

    def test_public_event_list_returns_json(self):
        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/json')
        self.assertEqual(response.json()[0]['id'], self.event.pk)

    def test_event_detail_and_missing_event(self):
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['id'], self.event.pk)
        self.assertEqual(response.json()['organizer'], self.owner.username)

        missing_url = reverse('events_api:event_detail', args=[self.event.pk + 999])
        self.assertEqual(self.client.get(missing_url).status_code, 404)

    def test_authenticated_owner_can_create_event(self):
        self.client.force_login(self.owner)

        response = self.client.post(self.list_url, self.event_payload(), format='json')

        self.assertEqual(response.status_code, 201)
        event = Event.objects.get(pk=response.data['id'])
        self.assertEqual(event.creator, self.owner)
        self.assertEqual(response.data['organizer'], self.owner.username)

    def test_guest_cannot_create_event(self):
        response = self.client.post(self.list_url, self.event_payload(), format='json')

        self.assertEqual(response.status_code, 401)
        self.assertEqual(Event.objects.count(), 1)

    def test_invalid_create_returns_json_validation_errors(self):
        self.client.force_login(self.owner)

        response = self.client.post(
            self.list_url,
            self.event_payload(category='not-a-category'),
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('category', response.data)
        self.assertEqual(Event.objects.count(), 1)

    def test_owner_can_replace_event_with_put(self):
        self.client.force_login(self.owner)

        response = self.client.put(
            self.detail_url,
            self.event_payload(title='Revised Cleanup'),
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.event.refresh_from_db()
        self.assertEqual(self.event.title, 'Revised Cleanup')
        self.assertEqual(self.event.creator, self.owner)

    def test_owner_can_update_part_of_event_with_patch(self):
        self.client.force_login(self.owner)

        response = self.client.patch(
            self.detail_url,
            {'description': 'Updated cleanup details.'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.event.refresh_from_db()
        self.assertEqual(self.event.description, 'Updated cleanup details.')
        self.assertEqual(self.event.title, 'River Cleanup')

    def test_only_owner_can_update_event(self):
        self.client.force_login(self.outsider)

        response = self.client.patch(
            self.detail_url,
            {'description': 'Unauthorized change.'},
            format='json',
        )

        self.assertEqual(response.status_code, 404)
        self.event.refresh_from_db()
        self.assertEqual(self.event.description, 'Collect litter along the river.')

    def test_delete_archives_event_using_website_rules(self):
        self.client.force_login(self.owner)

        response = self.client.delete(self.detail_url)

        self.assertEqual(response.status_code, 204)
        self.event.refresh_from_db()
        self.assertTrue(self.event.is_archived)

    def test_guest_cannot_delete_event(self):
        response = self.client.delete(self.detail_url)

        self.assertEqual(response.status_code, 401)
        self.event.refresh_from_db()
        self.assertFalse(self.event.is_archived)
