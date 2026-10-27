from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.activity.models import ActivityLog
from apps.events.models import Event, LocationReport


class MapsIntegrationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username='mapuser',
            password='password123'
        )
        self.event_with_coords = Event.objects.create(
            title='Pantai Ancol Bersih',
            location_name='Pantai Ancol',
            latitude='-6.12',
            longitude='106.83',
            event_date=timezone.now(),
            quota=15,
            creator=self.user,
        )
        self.event_without_coords = Event.objects.create(
            title='Taman Kota Bersih',
            location_name='Taman Suropati',
            latitude=None,
            longitude=None,
            event_date=timezone.now(),
            quota=10,
            creator=self.user,
        )
        self.report = LocationReport.objects.create(
            reporter=self.user,
            description='Sampah plastik di selokan',
            category='plastic',
            urgency='high',
            latitude='-6.20',
            longitude='106.81',
        )

    def test_map_home_status_and_template(self):
        response = self.client.get(reverse('maps:map_home'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'maps/map_home.html')

    def test_map_points_contain_event_and_report(self):
        response = self.client.get(reverse('maps:map_home'))
        map_points = response.context['map_points']

        event_ids = [p['id'] for p in map_points if p['type'] == 'event']
        self.assertIn(self.event_with_coords.pk, event_ids)
        self.assertNotIn(self.event_without_coords.pk, event_ids)

        report_ids = [p['id'] for p in map_points if p['type'] == 'report']
        self.assertIn(self.report.pk, report_ids)

    def test_map_home_with_selected_event_id(self):
        url = f"{reverse('maps:map_home')}?event_id={self.event_with_coords.pk}"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['selected_event_id'], str(self.event_with_coords.pk))

    def test_map_points_include_point_estimates(self):
        """Setiap event point harus mengandung estimasi poin & activity_count."""
        response = self.client.get(reverse('maps:map_home'))
        map_points = response.context['map_points']
        event_points = [p for p in map_points if p['type'] == 'event']
        self.assertTrue(len(event_points) > 0)
        for ep in event_points:
            self.assertIn('point_join', ep)
            self.assertIn('point_log', ep)
            self.assertIn('activity_count', ep)
            self.assertGreater(ep['point_join'], 0)

    def test_event_map_activities_json_endpoint(self):
        """Endpoint JSON harus mengembalikan daftar aktivitas untuk sebuah event."""
        # Buat satu activity log terkait event
        ActivityLog.objects.create(
            user=self.user,
            event=self.event_with_coords,
            title='Membersihkan pantai',
            duration_minutes=60,
        )

        url = reverse('maps:event_map_activities', args=[self.event_with_coords.pk])
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['event_id'], self.event_with_coords.pk)
        self.assertEqual(data['activity_count'], 1)
        self.assertEqual(len(data['activities']), 1)
        self.assertEqual(data['activities'][0]['user'], 'mapuser')
        self.assertEqual(data['activities'][0]['duration_minutes'], 60)

    def test_event_map_activities_empty(self):
        """Event tanpa aktivitas harus mengembalikan list kosong."""
        url = reverse('maps:event_map_activities', args=[self.event_with_coords.pk])
        response = self.client.get(url)
        data = response.json()
        self.assertEqual(data['activity_count'], 0)
        self.assertEqual(data['activities'], [])

    def test_event_map_activities_404_for_nonexistent_event(self):
        """Event yang tidak ada harus mengembalikan 404."""
        url = reverse('maps:event_map_activities', args=[99999])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)


