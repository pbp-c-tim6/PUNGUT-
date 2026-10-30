import base64
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import User
from .models import ActivityLog, Comment
from apps.events.models import Event


TEST_PNG = bytes.fromhex(
    '89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489'
    '0000000d49444154789c63f8cfc0f01f00050001ff89993d1d0000000049454e44'
    'ae426082'
)


class ActivityPagesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='kevin', password='test-password')
        self.activity = ActivityLog.objects.create(
            user=self.user,
            title='Bersih-bersih taman',
            description='Mengumpulkan sampah di taman.',
            duration_minutes=45,
            photo='https://example.com/cleanup.jpg',
        )

    def test_feed_shows_activity_and_links_to_detail(self):
        response = self.client.get(reverse('apps.activity:feed'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Bersih-bersih taman')
        self.assertContains(
            response,
            reverse('apps.activity:activity_detail', args=[self.activity.pk]),
        )

    def test_event_activity_verification_gate_and_tag(self):
        event = Event.objects.create(
            creator=self.user,
            title='Clean Up Sungai Ciliwung',
            location_name='Bantaran Kali Ciliwung',
            status='published',
        )
        pending_act = ActivityLog.objects.create(
            user=self.user,
            event=event,
            title='Aksi Pending Event',
            description='Sedang menunggu verifikasi.',
            duration_minutes=60,
            verification_status='pending',
        )
        verified_act = ActivityLog.objects.create(
            user=self.user,
            event=event,
            title='Aksi Terverifikasi Event',
            description='Sudah diverifikasi pengelola.',
            duration_minutes=90,
            verification_status='verified',
        )

        feed_resp = self.client.get(reverse('apps.activity:feed'))
        self.assertEqual(feed_resp.status_code, 200)
        self.assertNotContains(feed_resp, 'Aksi Pending Event')
        self.assertContains(feed_resp, 'Aksi Terverifikasi Event')
        self.assertContains(feed_resp, 'Bagian dari:')
        self.assertContains(feed_resp, 'Clean Up Sungai Ciliwung')

        home_resp = self.client.get(reverse('core:home'))
        self.assertEqual(home_resp.status_code, 200)
        self.assertNotContains(home_resp, 'Aksi Pending Event')
        self.assertContains(home_resp, 'Aksi Terverifikasi Event')
        self.assertContains(home_resp, 'Bagian dari:')
        self.assertContains(home_resp, 'Clean Up Sungai Ciliwung')

        detail_resp = self.client.get(reverse('apps.activity:activity_detail', args=[verified_act.pk]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, 'Bagian dari:')
        self.assertContains(detail_resp, 'Clean Up Sungai Ciliwung')

        self.client.login(username='kevin', password='test-password')
        auth_feed = self.client.get(reverse('apps.activity:feed'))
        self.assertContains(auth_feed, 'Aksi Pending Event')
        self.assertContains(auth_feed, 'Menunggu Verifikasi')

        auth_home = self.client.get(reverse('core:home'))
        self.assertContains(auth_home, 'Aksi Pending Event')
        self.assertContains(auth_home, 'Menunggu Verifikasi')

        budi = User.objects.create_user(username='budi_feed', password='test-password')
        self.client.login(username='budi_feed', password='test-password')
        other_feed = self.client.get(reverse('apps.activity:feed'))
        self.assertNotContains(other_feed, 'Aksi Pending Event')
        self.assertContains(other_feed, 'Aksi Terverifikasi Event')

    def test_activity_creation_requires_login(self):
        response = self.client.get(reverse('apps.activity:activity_create'))

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response.url)

    def test_authenticated_user_can_create_activity(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('apps.activity:activity_create'),
            {
                'title': 'Aksi bersih pantai',
                'description': 'Membersihkan area pantai.',
                'duration_minutes': 60,
            },
        )

        activity = ActivityLog.objects.get(title='Aksi bersih pantai')
        self.assertEqual(activity.user, self.user)
        self.assertRedirects(
            response,
            reverse('apps.activity:activity_detail', args=[activity.pk]),
        )

    def test_detail_shows_activity_attributes_and_comment_link(self):
        response = self.client.get(
            reverse('apps.activity:activity_detail', args=[self.activity.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Mengumpulkan sampah di taman.')
        self.assertContains(response, '45')
        self.assertContains(response, 'https://example.com/cleanup.jpg')
        self.assertContains(
            response,
            reverse('apps.activity:comments_thread', args=[self.activity.pk]),
        )

    def test_comments_are_public_and_authenticated_users_can_comment(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse('apps.activity:comments_thread', args=[self.activity.pk]),
            {'content': 'Terima kasih sudah menjaga taman!'},
        )

        comment = Comment.objects.get(activity=self.activity)
        self.assertEqual(comment.user, self.user)
        self.assertRedirects(
            response,
            reverse('apps.activity:comments_thread', args=[self.activity.pk]),
        )

        response = self.client.get(
            reverse('apps.activity:comments_thread', args=[self.activity.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Terima kasih sudah menjaga taman!')

    def test_guest_comment_submission_redirects_to_login(self):
        response = self.client.post(
            reverse('apps.activity:comments_thread', args=[self.activity.pk]),
            {'content': 'Komentar tamu'},
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response.url)
        self.assertFalse(Comment.objects.exists())


class ActivityPhotoUploadTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.media_directory = tempfile.TemporaryDirectory()
        cls.media_settings = override_settings(MEDIA_ROOT=cls.media_directory.name)
        cls.media_settings.enable()

    @classmethod
    def tearDownClass(cls):
        cls.media_settings.disable()
        cls.media_directory.cleanup()
        super().tearDownClass()

    def setUp(self):
        self.user = User.objects.create_user(
            username='photo-uploader',
            password='test-password',
        )
        self.client.force_login(self.user)
        self.create_url = reverse('apps.activity:activity_create')

    def activity_payload(self, title='Photo cleanup'):
        return {
            'title': title,
            'location': 'Taman Kota',
            'description': 'Aksi bersih bersama warga.',
            'duration_minutes': '30',
            'waste_collected': '0',
            'volunteers_count': '1',
            'distance_covered': '0',
        }

    def test_activity_form_offers_direct_file_upload(self):
        response = self.client.get(self.create_url)

        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'Foto Kegiatan')
        self.assertContains(response, 'Unggah Foto Kegiatan')
        self.assertContains(response, 'Pilih Foto')
        self.assertContains(response, 'JPG, JPEG, PNG, maks. 5 MB')
        self.assertNotContains(response, 'URL Foto')

    def test_upload_accepts_jpeg_and_png_and_displays_saved_file(self):
        jpeg = base64.b64decode(
            '/9j/4AAQSkZJRgABAQAASABIAAD/4QBMRXhpZgAATU0AKgAAAAgAAYdpAAQAAAABAAAAGgAA'
            'AAAAA6ABAAMAAAABAAEAAKACAAQAAAABAAAAAaADAAQAAAABAAAAAQAAAAD/7QA4UGhvdG9z'
            'aG9wIDMuMAA4QklNBAQAAAAAAAA4QklNBCUAAAAAABDUHYzZjwCyBOmACZjs+EJ+/8AAEQgA'
            'AQABAwEiAAIRAQMRAf/EAB8AAAEFAQEBAQEBAAAAAAAAAAABAgMEBQYHCAkKC//EALUQAAIB'
            'AwMCBAMFBQQEAAABfQECAwAEEQUSITFBBhNRYQcicRQygZGhCCNCscEVUtHwJDNicoIJChYX'
            'GBkaJSYnKCkqNDU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6g4SFhoeI'
            'iYqSk5SVlpeYmZqio6Slpqeoqaqys7S1tre4ubrCw8TFxsfIycrS09TV1tfY2drh4uPk5ebn'
            '6Onq8fLz9PX29/j5+v/EAB8BAAMBAQEBAQEBAQEAAAAAAAABAgMEBQYHCAkKC//EALURAAIB'
            'AgQEAwQHBQQEAAECdwABAgMRBAUhMQYSQVEHYXETIjKBCBRCkaGxwQkjM1LwFWJy0QoWJDTh'
            'JfEXGBkaJicoKSo1Njc4OTpDREVGR0hJSlNUVVZXWFlaY2RlZmdoaWpzdHV2d3h5eoKDhIWG'
            'h4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uLj5OXm'
            '5+jp6vLz9PX29/j5+v/bAEMAAgICAgICAwICAwUDAwMFBgUFBQUGCAYGBgYGCAoICAgICAgK'
            'CgoKCgoKCgwMDAwMDA4ODg4ODw8PDw8PDw8PD//bAEMBAgICBAQEBwQEBxALCQsQEBAQEBAQ'
            'EBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEP/dAAQAAf/aAAwD'
            'AQACEQMRAD8A+L6KKK/lM/38P//Z'
        )
        for index, (name, image, content_type) in enumerate(
            (
                ('cleanup.jpg', jpeg, 'image/jpeg'),
                ('cleanup.png', TEST_PNG, 'image/png'),
            ),
            start=1,
        ):
            with self.subTest(filename=name):
                response = self.client.post(
                    self.create_url,
                    {
                        **self.activity_payload(title=f'Photo cleanup {index}'),
                        'photo_file': SimpleUploadedFile(
                            name,
                            image,
                            content_type=content_type,
                        ),
                    },
                )
                activity = ActivityLog.objects.get(title=f'Photo cleanup {index}')

                self.assertEqual(response.status_code, 302)
                self.assertEqual(activity.user, self.user)
                self.assertTrue(activity.photo_file.name.startswith('activities/photos/'))
                self.assertNotIn(name, activity.photo_file.name)
                self.assertTrue(
                    Path(self.media_directory.name, activity.photo_file.name).is_file()
                )
                detail = self.client.get(
                    reverse('apps.activity:activity_detail', args=[activity.pk]),
                )
                self.assertContains(detail, activity.photo_file.url)

    def test_upload_rejects_corrupt_image_and_file_over_five_megabytes(self):
        invalid_uploads = (
            (
                'fake.png',
                b'not an image',
                'File rusak atau bukan gambar JPG/PNG yang valid.',
            ),
            (
                'truncated.png',
                TEST_PNG[:-5],
                'File rusak atau bukan gambar JPG/PNG yang valid.',
            ),
            (
                'large.png',
                b'x' * (5 * 1024 * 1024 + 1),
                'Foto kegiatan maksimal berukuran 5 MB.',
            ),
        )

        for index, (name, content, error_message) in enumerate(invalid_uploads, start=1):
            with self.subTest(filename=name):
                response = self.client.post(
                    self.create_url,
                    {
                        **self.activity_payload(title=f'Invalid upload {index}'),
                        'photo_file': SimpleUploadedFile(
                            name,
                            content,
                            content_type='image/png',
                        ),
                    },
                )

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, error_message)
                self.assertFalse(
                    ActivityLog.objects.filter(title=f'Invalid upload {index}').exists()
                )
    def test_user_cannot_delete_verified_activity(self):
        event = Event.objects.create(
            creator=self.user,
            title='Clean Up Danau',
            location_name='Danau Kota',
            status='published',
        )
        verified_act = ActivityLog.objects.create(
            user=self.user,
            event=event,
            title='Bersih Danau',
            duration_minutes=60,
            waste_collected=15.0,
            verification_status='verified',
        )
        self.assertFalse(verified_act.can_be_deleted_by(self.user))
        self.client.login(username='kevin', password='test-password')
        response = self.client.post(
            reverse('apps.activity:activity_delete', args=[verified_act.pk]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(ActivityLog.objects.filter(pk=verified_act.pk).exists())

    def test_user_can_delete_unverified_activity(self):
        act = ActivityLog.objects.create(
            user=self.user,
            title='Aktivitas Mandiri',
            duration_minutes=30,
            verification_status='not_required',
        )
        self.assertTrue(act.can_be_deleted_by(self.user))
        self.client.login(username='kevin', password='test-password')
        response = self.client.post(
            reverse('apps.activity:activity_delete', args=[act.pk]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(ActivityLog.objects.filter(pk=act.pk).exists())

    def test_superuser_can_delete_verified_activity(self):
        admin = User.objects.create_superuser(
            username='adminuser',
            password='admin-password',
            email='admin@example.com',
        )
        event = Event.objects.create(
            creator=self.user,
            title='Clean Up Sungai',
            location_name='Sungai',
            status='published',
        )
        verified_act = ActivityLog.objects.create(
            user=self.user,
            event=event,
            title='Bersih Sungai',
            duration_minutes=45,
            waste_collected=10.0,
            verification_status='verified',
        )
        self.assertTrue(verified_act.can_be_deleted_by(admin))
        self.client.login(username='adminuser', password='admin-password')
        response = self.client.post(
            reverse('apps.activity:activity_delete', args=[verified_act.pk]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(ActivityLog.objects.filter(pk=verified_act.pk).exists())

    def test_non_owner_cannot_delete_activity(self):
        other_user = User.objects.create_user(
            username='budi',
            password='test-password',
        )
        act = ActivityLog.objects.create(
            user=self.user,
            title='Aktivitas Mandiri Kevin',
            duration_minutes=30,
            verification_status='not_required',
        )
        self.assertFalse(act.can_be_deleted_by(other_user))
        self.client.login(username='budi', password='test-password')
        response = self.client.post(
            reverse('apps.activity:activity_delete', args=[act.pk]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 403)
        self.assertTrue(ActivityLog.objects.filter(pk=act.pk).exists())

    def test_detail_page_delete_button_visibility(self):
        event = Event.objects.create(
            creator=self.user,
            title='Clean Up Pantai',
            location_name='Pantai',
            status='published',
        )
        verified_act = ActivityLog.objects.create(
            user=self.user,
            event=event,
            title='Bersih Pantai',
            duration_minutes=60,
            waste_collected=5.0,
            verification_status='verified',
        )
        self.client.login(username='kevin', password='test-password')
        response = self.client.get(
            reverse('apps.activity:activity_detail', args=[verified_act.pk])
        )
        self.assertContains(response, 'is-locked')
        self.assertNotContains(
            response,
            f'data-url="/activity/{verified_act.pk}/delete/"'
        )

        unverified_act = ActivityLog.objects.create(
            user=self.user,
            title='Aktivitas Bebas',
            duration_minutes=20,
            verification_status='not_required',
        )
        response_unverified = self.client.get(
            reverse('apps.activity:activity_detail', args=[unverified_act.pk])
        )
        self.assertContains(
            response_unverified,
            f'data-url="/activity/{unverified_act.pk}/delete/"'
        )

