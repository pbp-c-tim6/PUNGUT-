from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.events.models import Event


class Command(BaseCommand):
    help = 'Add clearly labeled sample events when the event table is empty.'

    def handle(self, *args, **options):
        if Event.objects.exists():
            raise CommandError(
                'Event sudah ada. Seed dibatalkan agar data existing tetap utuh.'
            )

        User = get_user_model()
        organizer, created = User.objects.get_or_create(
            username='pungut_demo_organizer',
            defaults={
                'display_name': 'PUNGUT Demo Community',
                'email': 'demo@pungut.local',
            },
        )
        if created:
            organizer.set_unusable_password()
            organizer.save(update_fields=['password'])

        today = timezone.localdate()
        samples = [
            (
                'Demo: Bersih Pantai Bersama',
                'Contoh event untuk melihat tampilan kartu dan detail. '
                'Ganti dengan event komunitas sungguhan.',
                'Pantai Ancol, Jakarta',
                'beach',
                10,
                9,
            ),
            (
                'Demo: Aksi Bersih Tepi Sungai',
                'Data contoh PUNGUT. Relawan berkumpul untuk membersihkan '
                'jalur tepi sungai.',
                'Tepi Ciliwung, Jakarta Timur',
                'river',
                14,
                8,
            ),
            (
                'Demo: Bersih Taman Kota',
                'Data contoh PUNGUT. Bawa sarung tangan dan botol minum sendiri.',
                'Taman Kota, Bandung',
                'park',
                18,
                12,
            ),
        ]
        for title, description, location, category, days, hour in samples:
            Event.objects.create(
                title=title,
                description=description,
                creator=organizer,
                location_name=location,
                category=category,
                event_date=timezone.make_aware(
                    datetime.combine(
                        today + timedelta(days=days),
                        time(hour=hour),
                    ),
                ),
                event_end=timezone.make_aware(
                    datetime.combine(
                        today + timedelta(days=days),
                        time(hour=hour + 2),
                    ),
                ),
                quota=30,
                status='published',
            )
        self.stdout.write(
            self.style.SUCCESS(
                '3 demo events ditambahkan. Hapus manual setelah pengujian '
                'bila diperlukan.'
            ),
        )
