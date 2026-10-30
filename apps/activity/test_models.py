from io import BytesIO
from unittest.mock import patch
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image

from apps.accounts.models import User
from apps.events.models import Event
from .models import (
    ActivityLog,
    Comment,
    Like,
    activity_photo_upload_path,
    validate_activity_photo,
    _validate_png_without_pillow,
    _validate_jpeg_without_pillow,
)


class ActivityModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='testmodeluser', password='password123')
        self.other_user = User.objects.create_user(username='otheruser', password='password123')
        self.superuser = User.objects.create_superuser(username='adminmodel', password='password123')

    def test_activity_photo_upload_path_extensions(self):
        path_jpg = activity_photo_upload_path(None, 'sample.jpg')
        path_jpeg = activity_photo_upload_path(None, 'sample.jpeg')
        path_png = activity_photo_upload_path(None, 'sample.png')
        self.assertTrue(path_jpg.startswith('activities/photos/'))
        self.assertTrue(path_jpg.endswith('.jpg'))
        self.assertTrue(path_jpeg.endswith('.jpg'))
        self.assertTrue(path_png.endswith('.png'))

    def test_str_representations(self):
        activity = ActivityLog.objects.create(
            user=self.user,
            title='Bersih Pantai',
            duration_minutes=45,
            verification_status='not_required',
        )
        self.assertIn('testmodeluser - 45 mins', str(activity))

        like = Like.objects.create(user=self.user, activity=activity)
        self.assertIn('testmodeluser likes Bersih Pantai', str(like))

        comment = Comment.objects.create(user=self.user, activity=activity, content='Mantap')
        self.assertIn('Comment by testmodeluser on Bersih Pantai', str(comment))

        empty_title_act = ActivityLog.objects.create(
            user=self.user,
            title='',
            duration_minutes=30,
            verification_status='not_required',
        )
        empty_like = Like.objects.create(user=self.other_user, activity=empty_title_act)
        self.assertIn('likes Activity', str(empty_like))

        empty_comment = Comment.objects.create(user=self.other_user, activity=empty_title_act, content='Keren')
        self.assertIn('on Activity', str(empty_comment))

    def test_can_be_deleted_by(self):
        from apps.events.models import Event
        from django.utils import timezone
        event = Event.objects.create(
            creator=self.user,
            title='Event Bersih',
            quota=10,
            event_date=timezone.now() + timezone.timedelta(days=2),
        )
        act_standalone = ActivityLog.objects.create(
            user=self.user,
            duration_minutes=30,
            verification_status='not_required',
        )
        act_pending = ActivityLog.objects.create(
            user=self.user,
            event=event,
            duration_minutes=30,
            verification_status='pending',
        )
        act_verified = ActivityLog.objects.create(
            user=self.user,
            event=event,
            duration_minutes=30,
            verification_status='verified',
        )

        self.assertFalse(act_standalone.can_be_deleted_by(None))
        anonymous = type('Anon', (), {'is_authenticated': False})()
        self.assertFalse(act_standalone.can_be_deleted_by(anonymous))

        self.assertTrue(act_standalone.can_be_deleted_by(self.superuser))
        self.assertTrue(act_verified.can_be_deleted_by(self.superuser))

        self.assertTrue(act_standalone.can_be_deleted_by(self.user))
        self.assertTrue(act_pending.can_be_deleted_by(self.user))
        self.assertFalse(act_verified.can_be_deleted_by(self.user))

        self.assertFalse(act_standalone.can_be_deleted_by(self.other_user))
        self.assertFalse(act_pending.can_be_deleted_by(self.other_user))

    def test_validate_photo_size_and_extension(self):
        oversized = SimpleUploadedFile(
            'big.jpg',
            b'x' * (6 * 1024 * 1024),
            content_type='image/jpeg',
        )
        with self.assertRaises(ValidationError) as ctx:
            validate_activity_photo(oversized)
        self.assertIn('maksimal berukuran 5 MB', str(ctx.exception))

        invalid_ext = SimpleUploadedFile(
            'doc.pdf',
            b'%PDF-1.4',
            content_type='application/pdf',
        )
        with self.assertRaises(ValidationError) as ctx:
            validate_activity_photo(invalid_ext)
        self.assertIn('Pilih foto berformat JPG, JPEG, atau PNG', str(ctx.exception))

    def test_validate_photo_corrupted_or_mismatched(self):
        corrupted_jpg = SimpleUploadedFile(
            'fake.jpg',
            b'not a real jpg content',
            content_type='image/jpeg',
        )
        with self.assertRaises(ValidationError) as ctx:
            validate_activity_photo(corrupted_jpg)
        self.assertIn('File rusak atau bukan gambar JPG/PNG', str(ctx.exception))

        img_io = BytesIO()
        Image.new('RGB', (10, 10)).save(img_io, format='PNG')
        mismatched = SimpleUploadedFile(
            'fake.jpg',
            img_io.getvalue(),
            content_type='image/jpeg',
        )
        with self.assertRaises(ValidationError) as ctx:
            validate_activity_photo(mismatched)
        self.assertIn('Isi file tidak sesuai dengan format foto', str(ctx.exception))

    def test_validate_photo_without_pillow_fallback(self):
        img_png = BytesIO()
        Image.new('RGBA', (20, 20), (255, 0, 0, 128)).save(img_png, format='PNG')
        png_data = img_png.getvalue()
        self.assertTrue(_validate_png_without_pillow(png_data))
        self.assertFalse(_validate_png_without_pillow(b'corrupted_png_bytes'))

        img_jpg = BytesIO()
        Image.new('RGB', (20, 20), (0, 255, 0)).save(img_jpg, format='JPEG')
        jpg_data = img_jpg.getvalue()
        self.assertTrue(_validate_jpeg_without_pillow(jpg_data))
        self.assertFalse(_validate_jpeg_without_pillow(b'corrupted_jpg_bytes'))

        with patch('apps.activity.models.Image', None):
            valid_file = SimpleUploadedFile('test.png', png_data, content_type='image/png')
            validate_activity_photo(valid_file)

            invalid_file = SimpleUploadedFile('bad.png', b'\x89PNG\r\n\x1a\nbad', content_type='image/png')
            with self.assertRaises(ValidationError):
                validate_activity_photo(invalid_file)
