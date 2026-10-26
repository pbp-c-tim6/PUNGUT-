from decimal import Decimal
import uuid
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.gamification.services import verified_waste_leaders

from .admin import LocationReportAdmin
from .models import LocationReport


class LocationReportAndWeightTests(TestCase):
    def setUp(self):
        self.media_tempdir = TemporaryDirectory()
        self.addCleanup(self.media_tempdir.cleanup)
        media_override = override_settings(MEDIA_ROOT=self.media_tempdir.name)
        media_override.enable()
        self.addCleanup(media_override.disable)
        self.user = get_user_model().objects.create_user(
            username='waste-tester',
            password='securepass123',
        )
        self.client.force_login(self.user)
        self.url = reverse('events:report_create')

    def payload(self, **overrides):
        data = {
            'submission_key': str(uuid.uuid4()),
            'title': 'Sampah di tepi pantai',
            'location_name': 'Pantai Utara, Jakarta Timur',
            'description': 'Banyak sampah plastik di tepi pantai.',
            'category': 'plastic',
            'urgency': 'medium',
            'latitude': '-6.100000',
            'longitude': '106.800000',
            'cleanup_status': 'reported',
            'collected_weight_kg': '',
            'cleanup_notes': '',
        }
        data.update(overrides)
        return data

    def test_create_page_renders_redesigned_report_form(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Buat Laporan Lokasi')
        self.assertContains(response, 'Jenis Sampah')
        self.assertContains(response, 'report-map')
        self.assertContains(response, 'Berat Sampah Terkumpul (kg)')

    def test_report_detail_shows_pending_weight_without_calling_it_verified(self):
        report = LocationReport.objects.create(
            reporter=self.user,
            title='Sampah pinggir sungai',
            location_name='Ciliwung',
            description='Sampah sudah diangkat dan sedang menunggu pemeriksaan.',
            category='waterway',
            urgency='high',
            cleanup_status='cleaned',
            collected_weight_kg=Decimal('2.50'),
            verification_status='pending',
            latitude=Decimal('0'),
            longitude=Decimal('0'),
        )
        response = self.client.get(reverse('events:report_detail', args=[report.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Sampah pinggir sungai')
        self.assertContains(response, '2.50')
        self.assertContains(response, 'Berat yang dilaporkan')
        self.assertContains(response, 'belum masuk peringkat')
        self.assertContains(response, 'report-detail-map')
        self.assertContains(response, 'data-lat="0.000000"')
        self.assertNotContains(response, 'Berat terverifikasi')

    def test_report_detail_has_truthful_empty_states_and_owner_actions(self):
        report = LocationReport.objects.create(
            reporter=self.user,
            title='Titik sampah baru',
            location_name='Taman Kota',
            cleanup_status='reported',
            collected_weight_kg=None,
            latitude=None,
            longitude=None,
        )
        response = self.client.get(reverse('events:report_detail', args=[report.pk]))
        self.assertContains(response, 'Belum ada hasil pengumpulan yang dicatat')
        self.assertContains(response, 'Belum ada foto bukti')
        self.assertContains(response, 'Pin lokasi belum tersedia')
        self.assertContains(response, 'Edit Laporan')
        self.assertContains(response, 'Hapus')
        self.assertContains(response, 'report-detail.css')

    def test_report_delete_confirmation_remains_owner_only_and_post_based(self):
        report = LocationReport.objects.create(
            reporter=self.user,
            title='Delete me',
            location_name='Lokasi',
        )
        url = reverse('events:report_delete', args=[report.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Hapus Laporan')
        self.assertTrue(LocationReport.objects.filter(pk=report.pk).exists())

        other = get_user_model().objects.create_user(
            username='different-user',
            password='securepass123',
        )
        self.client.force_login(other)
        response = self.client.post(url)
        self.assertRedirects(
            response,
            reverse('events:report_detail', args=[report.pk]),
        )
        self.assertTrue(LocationReport.objects.filter(pk=report.pk).exists())

    def test_uncollected_report_saves_without_weight(self):
        response = self.client.post(self.url, self.payload())
        report = LocationReport.objects.get()
        self.assertRedirects(
            response,
            reverse('events:report_detail', args=[report.pk]),
        )
        self.assertIsNone(report.collected_weight_kg)
        self.assertEqual(report.verification_status, 'pending')

    def test_negative_weight_is_rejected_and_decimal_waits_for_verification(self):
        bad = self.client.post(
            self.url,
            self.payload(cleanup_status='cleaned', collected_weight_kg='-1.25'),
        )
        self.assertEqual(bad.status_code, 200)
        self.assertFalse(LocationReport.objects.exists())

        response = self.client.post(
            self.url,
            self.payload(cleanup_status='cleaned', collected_weight_kg='2.50'),
        )
        report = LocationReport.objects.get()
        self.assertRedirects(
            response,
            reverse('events:report_detail', args=[report.pk]),
        )
        self.assertEqual(str(report.collected_weight_kg), '2.50')
        self.assertEqual(verified_waste_leaders(), [])

    def test_only_verified_reports_are_aggregated_once_per_reporter(self):
        LocationReport.objects.create(
            reporter=self.user,
            title='Satu',
            location_name='Lokasi A',
            cleanup_status='cleaned',
            collected_weight_kg='5.00',
            verification_status='verified',
        )
        LocationReport.objects.create(
            reporter=self.user,
            title='Empat',
            location_name='Lokasi D',
            cleanup_status='cleaned',
            collected_weight_kg='2.50',
            verification_status='verified',
        )
        LocationReport.objects.create(
            reporter=self.user,
            title='Dua',
            location_name='Lokasi B',
            cleanup_status='cleaned',
            collected_weight_kg='8.25',
            verification_status='pending',
        )
        rejected = LocationReport.objects.create(
            reporter=self.user,
            title='Tiga',
            location_name='Lokasi C',
            cleanup_status='cleaned',
            collected_weight_kg='4.00',
            verification_status='rejected',
        )
        leaderboard = verified_waste_leaders()
        self.assertEqual(len(leaderboard), 1)
        self.assertEqual(leaderboard[0]['total_kg'], Decimal('7.50'))
        self.assertEqual(leaderboard[0]['contribution_count'], 2)
        self.assertEqual(rejected.verification_status, 'rejected')

    def test_photo_upload_and_duplicate_submission_key(self):
        photo = SimpleUploadedFile(
            'proof.png',
            b'\x89PNG\r\n\x1a\n',
            content_type='image/png',
        )
        data = self.payload(cleanup_status='cleaned', collected_weight_kg='1.5')
        key = data['submission_key']
        response = self.client.post(self.url, {**data, 'photo_file': photo})
        first = LocationReport.objects.get()
        self.assertTrue(first.photo_file.name.endswith('.png'))
        self.assertRedirects(response, reverse('events:report_detail', args=[first.pk]))

        self.client.post(self.url, self.payload(submission_key=key))
        self.assertEqual(LocationReport.objects.count(), 1)

    def test_client_cannot_set_verification_status(self):
        report = LocationReport.objects.create(
            reporter=self.user,
            title='Laporan',
            location_name='Lokasi',
            cleanup_status='cleaned',
            collected_weight_kg='3.25',
            verification_status='pending',
        )
        payload = self.payload(
            cleanup_status='cleaned',
            collected_weight_kg='3.25',
            verification_status='verified',
        )
        self.client.post(reverse('events:report_update', args=[report.pk]), payload)
        report.refresh_from_db()
        self.assertEqual(report.verification_status, 'pending')

    def test_admin_cannot_verify_own_contribution(self):
        report = LocationReport.objects.create(
            reporter=self.user,
            title='My cleanup',
            cleanup_status='cleaned',
            collected_weight_kg=Decimal('3.00'),
            verification_status='pending',
        )
        report.verification_status = 'verified'
        request = type('Request', (), {'user': self.user})()
        report_admin = LocationReportAdmin(LocationReport, admin.site)
        with patch.object(report_admin, 'message_user'):
            report_admin.save_model(request, report, form=None, change=True)
        report.refresh_from_db()
        self.assertEqual(report.verification_status, 'pending')

    def test_editing_a_verified_contribution_resets_review(self):
        report = LocationReport.objects.create(
            reporter=self.user,
            title='Sudah dibersihkan',
            cleanup_status='cleaned',
            collected_weight_kg=Decimal('3.00'),
            verification_status='verified',
        )
        payload = self.payload(cleanup_status='reported', collected_weight_kg='')
        response = self.client.post(
            reverse('events:report_update', args=[report.pk]),
            payload,
        )
        self.assertRedirects(
            response,
            reverse('events:report_detail', args=[report.pk]),
        )
        report.refresh_from_db()
        self.assertEqual(report.cleanup_status, 'reported')
        self.assertIsNone(report.collected_weight_kg)
        self.assertEqual(report.verification_status, 'pending')
