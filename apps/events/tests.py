from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Event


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
            event_date='2026-10-05T09:00:00Z',
            quota=20,
        )

    def test_event_model_can_be_created(self):
        self.assertEqual(str(self.event), 'Beach Cleanup')
        self.assertEqual(self.event.creator, self.user)

    def test_event_list_page_returns_200(self):
        response = self.client.get(reverse('events:event_list'))
        self.assertEqual(response.status_code, 200)

    def test_event_detail_page_returns_200(self):
        response = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertEqual(response.status_code, 200)

    def test_event_create_requires_login(self):
        response = self.client.get(reverse('events:event_create'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response.url)
        self.assertIn('next=', response.url)
