from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


def validate_report_photo(upload):
    if upload.size > 5 * 1024 * 1024:
        raise ValidationError('Foto bukti maksimal berukuran 5 MB.')
    extension = Path(upload.name).suffix.lower()
    position = upload.tell() if hasattr(upload, 'tell') else None
    header = upload.read(8)
    if hasattr(upload, 'seek'):
        upload.seek(position or 0)
    valid = (
        extension in {'.jpg', '.jpeg'}
        and header.startswith(b'\xff\xd8\xff')
    ) or (
        extension == '.png'
        and header.startswith(b'\x89PNG\r\n\x1a\n')
    )
    if not valid:
        raise ValidationError('Pilih file gambar JPG atau PNG yang valid.')


class Event(models.Model): #buat nentuin pilihan kategori event
    CATEGORY_CHOICES = [
        ('beach', 'Pantai'),
        ('river', 'Sungai'),
        ('park', 'Taman kota'),
        ('forest', 'Hutan'),
        ('other', 'Lainnya'),
    ]
    STATUS_CHOICES = [ #tentuin apakah event udh diterbitkan atau masih berupa draft
        ('published', 'Published'),
        ('draft', 'Draft'),
    ]
    LIFECYCLE_STATUS_CHOICES = [
        ('not_started', 'Belum Dimulai'),
        ('ongoing', 'Sedang Berlangsung'),
        ('completed', 'Selesai'),
    ]
    title = models.CharField(max_length=200)  #definisiin info ap aja yg dimiliki sebuah event
    description = models.TextField(blank=True)
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='created_events',
    )
    location_name = models.CharField(max_length=200, blank=True)
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        blank=True,
        null=True,
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        blank=True,
        null=True,
    )
    event_date = models.DateTimeField(blank=True, null=True) #waktu mulai event
    event_end = models.DateTimeField(blank=True, null=True) #waktu berakhir event
    quota = models.PositiveIntegerField(default=10) #jumlah maksimal peserta, defaultnya dibuat 10
    category = models.CharField(
        max_length=20,
        choices=CATEGORY_CHOICES,
        default='other',
    )
    cover_image = models.FileField(upload_to='events/covers/', blank=True, null=True)
    organizer_notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=12,
        choices=STATUS_CHOICES,
        default='published',
    )
    lifecycle_status = models.CharField(
        max_length=12,
        choices=LIFECYCLE_STATUS_CHOICES,
        default='not_started',
    )
    is_archived = models.BooleanField(default=False)
    started_at = models.DateTimeField(blank=True, null=True)
    completed_at = models.DateTimeField(blank=True, null=True)
    participants = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name='joined_events',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-event_date', '-created_at']

    def __str__(self):
        return self.title

    def start(self):
        if self.is_archived:
            raise ValidationError('Event yang diarsipkan tidak dapat dimulai.')
        if self.status != 'published':
            raise ValidationError('Hanya event terpublikasi yang dapat dimulai.')
        if self.lifecycle_status != 'not_started':
            raise ValidationError('Event ini sudah dimulai atau selesai.')
        now = timezone.now()
        if self.event_end and self.event_end <= now:
            raise ValidationError('Waktu event sudah berakhir.')

        self.lifecycle_status = 'ongoing'
        self.started_at = now
        self.save(update_fields=['lifecycle_status', 'started_at', 'updated_at'])

    def complete(self):
        if self.is_archived:
            raise ValidationError('Event yang diarsipkan tidak dapat diubah.')
        if self.lifecycle_status != 'ongoing':
            raise ValidationError('Hanya event yang sedang berlangsung yang dapat diselesaikan.')
        self.lifecycle_status = 'completed'
        self.completed_at = timezone.now()
        self.save(update_fields=['lifecycle_status', 'completed_at', 'updated_at'])

    def can_be_deleted(self, now=None):
        if (
            self.is_archived
            or self.lifecycle_status != 'not_started'
        ):
            return False

        if self.status == 'draft':
            return True
        if self.event_date is None:
            return False

        now = now or timezone.now()
        return self.event_date - now >= timedelta(hours=24)

    def archive(self, now=None):
        if not self.can_be_deleted(now=now):
            raise ValidationError(
                'Event hanya dapat dihapus paling lambat 24 jam sebelum jadwal dimulai.',
            )

        self.is_archived = True
        self.save(update_fields=['is_archived', 'updated_at'])

    @property
    def is_within_schedule(self):
        if not self.event_date:
            return False
        now = timezone.now()
        if self.event_date > now:
            return False
        if self.event_end and self.event_end <= now:
            return False
        return True

    @property
    def accepts_activities(self):
        if self.is_archived or self.status != 'published':
            return False
        now = timezone.now()
        if self.event_end and self.event_end <= now:
            return False
        return self.lifecycle_status == 'ongoing' or self.is_within_schedule

    @property
    def can_cancel_participation(self):
        if self.is_archived or self.lifecycle_status == 'completed':
            return False
        if self.event_end and self.event_end <= timezone.now():
            return False
        return True

    def sync_lifecycle_status(self):
        if self.is_archived or self.status != 'published':
            return
        now = timezone.now()
        if self.lifecycle_status == 'not_started' and self.event_date and now >= self.event_date:
            if self.event_end and now >= self.event_end:
                self.lifecycle_status = 'completed'
                self.completed_at = self.event_end
                self.save(update_fields=['lifecycle_status', 'completed_at', 'updated_at'])
            else:
                self.lifecycle_status = 'ongoing'
                self.started_at = self.event_date
                self.save(update_fields=['lifecycle_status', 'started_at', 'updated_at'])
        elif self.lifecycle_status == 'ongoing' and self.event_end and now >= self.event_end:
            self.lifecycle_status = 'completed'
            self.completed_at = self.event_end
            self.save(update_fields=['lifecycle_status', 'completed_at', 'updated_at'])


class LocationReport(models.Model):
    CATEGORY_CHOICES = [
        ('mixed', 'Sampah Umum'),
        ('plastic', 'Sampah Plastik'),
        ('hazardous', 'Berbahaya'),
        ('waterway', 'Sungai / Pantai'),
        ('organic', 'Organik'),
        ('other', 'Lainnya'),
    ]

    URGENCY_CHOICES = [
        ('low', 'Biasa'),
        ('medium', 'Segera'),
        ('high', 'Mendesak'),
    ]

    CLEANUP_STATUS_CHOICES = [
        ('reported', 'Belum dibersihkan'),
        ('cleaned', 'Sudah dilakukan clean-up'),
    ]
    VERIFICATION_STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('verified', 'Verified'),
        ('rejected', 'Rejected'),
    ]

    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='location_reports',
    )
    title = models.CharField(max_length=200, blank=True)
    location_name = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    category = models.CharField(
        max_length=20,
        choices=CATEGORY_CHOICES,
        default='mixed',
    )
    urgency = models.CharField(max_length=10, choices=URGENCY_CHOICES, default='medium')
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        blank=True,
        null=True,
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        blank=True,
        null=True,
    )
    photo = models.CharField(
        max_length=500,
        blank=True,
        null=True,
        help_text='Optional photo URL or file path.',
    )
    photo_file = models.FileField(
        upload_to='reports/evidence/',
        blank=True,
        null=True,
        validators=[validate_report_photo],
    )
    cleanup_status = models.CharField(
        max_length=12,
        choices=CLEANUP_STATUS_CHOICES,
        default='reported',
    )
    collected_weight_kg = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        blank=True,
        null=True,
        validators=[MinValueValidator(0.01)],
    )
    cleanup_notes = models.TextField(blank=True)
    verification_status = models.CharField(
        max_length=10,
        choices=VERIFICATION_STATUS_CHOICES,
        default='pending',
    )
    reviewed_at = models.DateTimeField(blank=True, null=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='reviewed_location_reports',
    )
    event = models.ForeignKey(
        Event,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name='cleanup_reports',
        help_text=(
            'Referensi event; kontribusi tetap dihitung satu kali melalui laporan ini.'
        ),
    )
    submission_key = models.CharField(
        max_length=36,
        unique=True,
        blank=True,
        null=True,
        editable=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(collected_weight_kg__isnull=True)
                    | Q(collected_weight_kg__gt=0)
                ),
                name='report_weight_gt_zero',
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(cleanup_status='reported')
                    | Q(collected_weight_kg__isnull=True)
                ),
                name='reported_no_weight',
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(verification_status='verified')
                    | (
                        Q(cleanup_status='cleaned')
                        & Q(collected_weight_kg__gt=0)
                    )
                ),
                name='verified_has_weight',
            ),
        ]

    def clean(self):
        super().clean()
        if self.cleanup_status == 'reported' and self.collected_weight_kg is not None:
            raise ValidationError({
                'collected_weight_kg': (
                    'Berat hanya dapat dicatat setelah clean-up dilakukan.'
                ),
            })
        if self.verification_status == 'verified' and (
            self.cleanup_status != 'cleaned' or not self.collected_weight_kg
        ):
            raise ValidationError({
                'verification_status': (
                    'Kontribusi hanya dapat diverifikasi setelah clean-up '
                    'dan pencatatan berat.'
                ),
            })

    @property
    def is_verified_contribution(self):
        return (
            self.cleanup_status == 'cleaned'
            and self.verification_status == 'verified'
            and self.collected_weight_kg is not None
        )

    def __str__(self):
        return f'{self.category.title()} report by {self.reporter.username}'


class EventComment(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='comments')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='event_comments',
    )
    content = models.TextField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']


class EventCommentLike(models.Model):
    comment = models.ForeignKey(
        EventComment,
        on_delete=models.CASCADE,
        related_name='likes',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='event_comment_likes',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['comment', 'user'],
                name='unique_event_comment_like',
            ),
        ]
