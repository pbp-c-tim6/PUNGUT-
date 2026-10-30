import warnings
import zlib
from pathlib import Path
from uuid import uuid4

try:
    from PIL import Image
except ImportError:
    Image = None

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


MAX_ACTIVITY_PHOTO_SIZE = 5 * 1024 * 1024
ACTIVITY_PHOTO_EXTENSIONS = {'.jpg', '.jpeg', '.png'}


def activity_photo_upload_path(instance, filename):
    extension = Path(filename).suffix.lower()
    if extension == '.jpeg':
        extension = '.jpg'
    return f'activities/photos/{uuid4().hex}{extension}'


def _validate_png_without_pillow(data):
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        return False

    position = 8
    saw_header = False
    saw_data = False
    compressed_data = bytearray()
    width = height = bit_depth = color_type = None
    ended = False

    while position + 12 <= len(data):
        length = int.from_bytes(data[position:position + 4], 'big')
        chunk_type = data[position + 4:position + 8]
        chunk_end = position + 12 + length
        if chunk_end > len(data):
            return False

        chunk_data = data[position + 8:position + 8 + length]
        expected_crc = int.from_bytes(data[position + 8 + length:chunk_end], 'big')
        if zlib.crc32(chunk_type + chunk_data) & 0xFFFFFFFF != expected_crc:
            return False

        if not saw_header:
            if chunk_type != b'IHDR' or length != 13:
                return False
            width = int.from_bytes(chunk_data[0:4], 'big')
            height = int.from_bytes(chunk_data[4:8], 'big')
            bit_depth = chunk_data[8]
            color_type = chunk_data[9]
            if not width or not height or width * height > 40_000_000:
                return False
            valid_depths = {
                0: {1, 2, 4, 8, 16},
                2: {8, 16},
                3: {1, 2, 4, 8},
                4: {8, 16},
                6: {8, 16},
            }
            if bit_depth not in valid_depths.get(color_type, set()):
                return False
            if chunk_data[10:13] != b'\x00\x00\x00':
                return False
            saw_header = True
        elif chunk_type == b'IDAT':
            if ended:
                return False
            compressed_data.extend(chunk_data)
            saw_data = True
        elif chunk_type == b'IEND':
            if length != 0 or not saw_data or chunk_end != len(data):
                return False
            ended = True
            break
        elif saw_data and chunk_type != b'IDAT':
            ended = True

        position = chunk_end

    if not saw_header or not saw_data or not ended:
        return False

    try:
        decompressor = zlib.decompressobj()
        decoded = decompressor.decompress(bytes(compressed_data), 128 * 1024 * 1024 + 1)
        if len(decoded) > 128 * 1024 * 1024 or decompressor.unconsumed_tail:
            return False
        decompressor.flush()
    except zlib.error:
        return False

    return decompressor.eof and bool(decoded)


def _validate_jpeg_without_pillow(data):
    if (
        len(data) < 12
        or not data.startswith(b'\xff\xd8')
        or not data.endswith(b'\xff\xd9')
    ):
        return False

    position = 2
    saw_frame = False
    frame_markers = {
        0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
        0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
    }
    while position < len(data) - 2:
        if data[position] != 0xFF:
            return False
        while position < len(data) and data[position] == 0xFF:
            position += 1
        if position >= len(data):
            return False
        marker = data[position]
        position += 1

        if marker == 0xDA:
            if position + 2 > len(data):
                return False
            segment_length = int.from_bytes(data[position:position + 2], 'big')
            scan_start = position + segment_length
            return (
                saw_frame
                and segment_length >= 6
                and scan_start < len(data) - 2
                and data.endswith(b'\xff\xd9')
            )

        if marker in {0xD8, 0x01} or 0xD0 <= marker <= 0xD7:
            continue
        if position + 2 > len(data):
            return False
        segment_length = int.from_bytes(data[position:position + 2], 'big')
        segment_end = position + segment_length
        if segment_length < 2 or segment_end > len(data):
            return False
        if marker in frame_markers:
            body = data[position + 2:segment_end]
            if len(body) < 5:
                return False
            height = int.from_bytes(body[1:3], 'big')
            width = int.from_bytes(body[3:5], 'big')
            if not width or not height or width * height > 40_000_000:
                return False
            saw_frame = True
        position = segment_end
    return False


def validate_activity_photo(upload):
    if upload.size > MAX_ACTIVITY_PHOTO_SIZE:
        raise ValidationError('Foto kegiatan maksimal berukuran 5 MB.')

    extension = Path(upload.name).suffix.lower()
    if extension not in ACTIVITY_PHOTO_EXTENSIONS:
        raise ValidationError('Pilih foto berformat JPG, JPEG, atau PNG.')

    original_position = upload.tell() if hasattr(upload, 'tell') else 0
    try:
        upload.seek(0)
        if Image is None:
            data = upload.read()
            valid = (
                _validate_jpeg_without_pillow(data)
                if extension in {'.jpg', '.jpeg'}
                else _validate_png_without_pillow(data)
            )
            if not valid:
                raise ValidationError('File rusak atau bukan gambar JPG/PNG yang valid.')
            return

        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(upload) as image:
                allowed_extensions = {
                    'JPEG': {'.jpg', '.jpeg'},
                    'PNG': {'.png'},
                }
                if extension not in allowed_extensions.get(image.format, set()):
                    raise ValidationError('Isi file tidak sesuai dengan format foto.')
                image.verify()
    except ValidationError:
        raise
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        SyntaxError,
        ValueError,
    ) as error:
        raise ValidationError('File rusak atau bukan gambar JPG/PNG yang valid.') from error
    finally:
        if hasattr(upload, 'seek'):
            upload.seek(original_position)



class ActivityLog(models.Model):
    VERIFICATION_STATUS_CHOICES = [
        ('not_required', 'Tidak perlu verifikasi'),
        ('pending', 'Menunggu verifikasi'),
        ('verified', 'Terverifikasi'),
        ('rejected', 'Ditolak'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='activities')
    event = models.ForeignKey(
        'events.Event',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='activity_logs',
        help_text="Event terkait dengan aktivitas ini (opsional)",
    )
    title = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    location = models.CharField(max_length=255, blank=True, default='Greenway Trail')
    duration_minutes = models.PositiveIntegerField(help_text="Durasi dalam menit")
    photo = models.URLField(max_length=500, blank=True, null=True, help_text="URL foto kegiatan clean-up")
    photo_file = models.FileField(
        upload_to=activity_photo_upload_path,
        blank=True,
        validators=[validate_activity_photo],
        help_text='Foto JPG, JPEG, atau PNG dengan ukuran maksimal 5 MB.',
    )
    views_count = models.PositiveIntegerField(default=0, help_text="Jumlah kali aktivitas dilihat")
    waste_collected = models.FloatField(default=0.0, help_text="Sampah terkumpul (kg)")
    volunteers_count = models.PositiveIntegerField(default=1, help_text="Jumlah relawan")
    distance_covered = models.FloatField(default=0.0, help_text="Jangkauan area (km)")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    VERIFICATION_STATUS_CHOICES = [
        ('pending', 'Menunggu Verifikasi'),
        ('verified', 'Terverifikasi'),
        ('rejected', 'Ditolak'),
        ('not_required', 'Tidak Perlu Verifikasi'),
    ]
    verification_status = models.CharField(
        max_length=20,
        choices=VERIFICATION_STATUS_CHOICES,
        default='not_required',
    )
    reviewed_at = models.DateTimeField(blank=True, null=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='reviewed_activities',
    )

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(event__isnull=True, verification_status='not_required')
                    | models.Q(
                        event__isnull=False,
                        verification_status__in=['pending', 'verified', 'rejected'],
                    )
                ),
                name='activity_event_verification_status_valid',
            ),
        ]

    def __str__(self):
        return f"{self.user.username} - {self.duration_minutes} mins ({self.created_at.strftime('%Y-%m-%d')})"

    def can_be_deleted_by(self, user):
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser:
            return True
        if self.user_id == user.pk:
            return self.verification_status != 'verified'
        return False

class Like(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='activity_likes')
    activity = models.ForeignKey(ActivityLog, on_delete=models.CASCADE, related_name='likes')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'activity')

    def __str__(self):
        title_display = self.activity.title if self.activity.title else "Activity"
        return f"{self.user.username} likes {title_display} (id:{self.activity.id})"


class Comment(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='activity_comments')
    activity = models.ForeignKey(ActivityLog, on_delete=models.CASCADE, related_name='comments')
    # Relasi rekursif ke dirinya sendiri untuk balasan/nested reply
    parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='replies')
    # Relasi many-to-many untuk suka pada komentar
    likes = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name='liked_comments', blank=True)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        title_display = self.activity.title if self.activity.title else "Activity"
        return f"Comment by {self.user.username} on {title_display} (id:{self.activity.id})"
