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
        # Buat satu activity log terkait event dengan verification_status yang valid
        ActivityLog.objects.create(
            user=self.user,
            event=self.event_with_coords,
            title='Membersihkan pantai',
            duration_minutes=60,
            verification_status='verified',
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

    def test_event_with_null_event_date_does_not_crash(self):
        """Event dengan event_date=None tidak boleh membuat map_home crash."""
        Event.objects.create(
            title='Event Tanpa Tanggal',
            location_name='Monas',
            latitude='-6.175',
            longitude='106.827',
            event_date=None,
            quota=5,
            creator=self.user,
        )
        response = self.client.get(reverse('maps:map_home'))
        self.assertEqual(response.status_code, 200)
        map_points = response.context['map_points']
        null_date_events = [p for p in map_points if p.get('title') == 'Event Tanpa Tanggal']
        self.assertEqual(len(null_date_events), 1)
        self.assertEqual(null_date_events[0]['date'], 'Jadwal belum ditentukan')

    def test_map_points_contain_category_code_and_google_maps_url(self):
        """Map points harus memiliki category_code, cleanup_status_code, dan google_maps_url."""
        response = self.client.get(reverse('maps:map_home'))
        map_points = response.context['map_points']

        report_point = next(p for p in map_points if p['type'] == 'report')
        self.assertEqual(report_point['category_code'], 'plastic')
        self.assertIn('google_maps_url', report_point)
        self.assertIn('google_directions_url', report_point)
        self.assertEqual(report_point['cleanup_status_code'], 'reported')

        event_point = next(p for p in map_points if p['type'] == 'event')
        self.assertIn('google_maps_url', event_point)
        self.assertIn('google_directions_url', event_point)

    def test_drf_location_get_and_post(self):
        """Uji endpoint DRF GET list dan POST create lokasi."""
        # 1. Test POST
        payload = {
            "name": "Taman Mini Indonesia Indah",
            "description": "Taman rekreasi budaya Indonesia.",
            "latitude": -6.302444,
            "longitude": 106.895167,
        }
        self.client.force_login(self.user)
        post_response = self.client.post(
            reverse('maps:location_list_create'),
            data=payload,
            content_type='application/json'
        )
        self.assertEqual(post_response.status_code, 201)
        self.assertEqual(post_response.json()['name'], "Taman Mini Indonesia Indah")

        # 2. Test GET
        get_response = self.client.get(reverse('maps:location_list_create'))
        self.assertEqual(get_response.status_code, 200)
        self.assertGreaterEqual(len(get_response.json()), 1)

    def test_index_view_renders_template(self):
        """Uji view web index merender maps/index.html dengan benar."""
        response = self.client.get(reverse('maps:index'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'maps/index.html')



