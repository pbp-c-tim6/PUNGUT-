import tempfile
from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.activity.models import ActivityLog

from .models import Event, EventComment, EventCommentLike


class EventManagementTests(TestCase):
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
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(
            username='management-owner',
            password='safe-password',
        )
        self.participant = user_model.objects.create_user(
            username='management-participant',
            password='safe-password',
        )
        self.outsider = user_model.objects.create_user(
            username='management-outsider',
            password='safe-password',
        )
        start = timezone.now() + timedelta(days=3)
        self.event = Event.objects.create(
            title='Riverfront Reset',
            description='Members clean up the river path.',
            creator=self.owner,
            location_name='North Beach Promenade',
            latitude='-6.120000',
            longitude='106.820000',
            event_date=start,
            event_end=start + timedelta(hours=2),
            quota=3,
            category='river',
            organizer_notes='Meet at the north entrance.',
            status='published',
        )

    def event_url(self, action):
        return reverse(f'events:event_{action}', args=[self.event.pk])

    def edit_payload(self, **overrides):
        payload = {
            'title': 'Updated Riverfront Reset',
            'description': 'Updated cleanup plan for the river path.',
            'event_day': (timezone.localdate() + timedelta(days=7)).isoformat(),
            'start_time': '10:30',
            'end_time': '12:00',
            'location_name': 'North River Gate',
            'latitude': '-6.200000',
            'longitude': '106.900000',
            'quota': '5',
            'category': 'park',
            'organizer_notes': 'Bring gloves and water.',
        }
        payload.update(overrides)
        return payload

    def test_participant_can_cancel_join_and_slot_count_updates(self):
        self.event.participants.add(self.participant)
        self.client.force_login(self.participant)

        response = self.client.post(self.event_url('cancel_join'))

        self.assertRedirects(response, reverse('events:event_detail', args=[self.event.pk]))
        self.assertFalse(self.event.participants.filter(pk=self.participant.pk).exists())
        detail = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertEqual(detail.context['event'].participant_count, 0)
        self.assertEqual(detail.context['available_slots'], 3)

    def test_participant_can_rejoin_while_registration_is_open(self):
        self.event.participants.add(self.participant)
        self.client.force_login(self.participant)

        self.client.post(self.event_url('cancel_join'))
        self.client.post(self.event_url('join'))

        self.assertTrue(self.event.participants.filter(pk=self.participant.pk).exists())

    def test_cancel_join_is_post_only_and_idempotent(self):
        self.event.participants.add(self.participant)
        self.client.force_login(self.participant)
        url = self.event_url('cancel_join')

        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url)
        second_response = self.client.post(url)

        self.assertRedirects(second_response, reverse('events:event_detail', args=[self.event.pk]))
        self.assertFalse(self.event.participants.filter(pk=self.participant.pk).exists())

    def test_cancel_join_requires_csrf_token(self):
        self.event.participants.add(self.participant)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.participant)

        response = csrf_client.post(self.event_url('cancel_join'))

        self.assertEqual(response.status_code, 403)
        self.assertTrue(self.event.participants.filter(pk=self.participant.pk).exists())

    def test_owner_and_nonparticipants_cannot_cancel_a_join(self):
        self.event.participants.add(self.owner, self.participant)

        self.client.force_login(self.owner)
        self.client.post(self.event_url('cancel_join'))
        self.assertTrue(self.event.participants.filter(pk=self.owner.pk).exists())

        self.client.force_login(self.outsider)
        self.client.post(self.event_url('cancel_join'))
        self.assertTrue(self.event.participants.filter(pk=self.participant.pk).exists())

    def test_ongoing_participant_with_activity_cannot_cancel_or_lose_history(self):
        self.event.participants.add(self.participant)
        self.event.start()
        activity = ActivityLog.objects.create(
            user=self.participant,
            event=self.event,
            verification_status='pending',
            title='River cleanup activity',
            duration_minutes=30,
        )
        self.client.force_login(self.participant)

        self.client.post(self.event_url('cancel_join'))

        self.assertTrue(self.event.participants.filter(pk=self.participant.pk).exists())
        self.assertTrue(ActivityLog.objects.filter(pk=activity.pk, event=self.event).exists())

    def test_ongoing_participant_without_activity_can_cancel(self):
        self.event.participants.add(self.participant)
        self.event.start()
        self.client.force_login(self.participant)

        self.client.post(self.event_url('cancel_join'))

        self.assertFalse(self.event.participants.filter(pk=self.participant.pk).exists())

    def test_completed_event_does_not_allow_cancel(self):
        self.event.participants.add(self.participant)
        self.event.start()
        self.event.complete()
        self.client.force_login(self.participant)

        response = self.client.post(self.event_url('cancel_join'))

        self.assertRedirects(response, reverse('events:event_detail', args=[self.event.pk]))
        self.assertTrue(self.event.participants.filter(pk=self.participant.pk).exists())

    def test_detail_shows_owner_and_participant_actions_by_role(self):
        self.event.participants.add(self.participant)

        self.client.force_login(self.owner)
        owner_detail = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertContains(owner_detail, 'Edit Event')
        self.assertContains(owner_detail, 'Hapus Event')
        self.assertNotContains(owner_detail, 'Batalkan Keikutsertaan')

        self.client.force_login(self.participant)
        participant_detail = self.client.get(
            reverse('events:event_detail', args=[self.event.pk]),
        )
        self.assertContains(participant_detail, 'Batalkan Keikutsertaan')
        self.assertNotContains(participant_detail, 'Edit Event')

    def test_draft_owner_can_open_delete_confirmation_when_schedule_is_eligible(self):
        draft = Event.objects.create(
            title='Scheduled draft',
            creator=self.owner,
            status='draft',
            event_date=timezone.now() + timedelta(days=3),
        )
        self.client.force_login(self.owner)

        response = self.client.get(reverse('events:event_detail', args=[draft.pk]))

        self.assertContains(response, 'Edit Draf Event')
        self.assertContains(response, 'Hapus Draf')
        self.assertNotContains(response, 'Start Event')

    def test_draft_owner_can_delete_draft_within_twenty_four_hours(self):
        draft = Event.objects.create(
            title='Immediate draft',
            creator=self.owner,
            status='draft',
            event_date=timezone.now() + timedelta(minutes=10),
        )
        self.client.force_login(self.owner)

        self.assertTrue(draft.can_be_deleted())
        response = self.client.post(
            reverse('events:event_delete', args=[draft.pk]),
        )
        self.assertRedirects(response, reverse('events:event_list'))
        draft.refresh_from_db()
        self.assertTrue(draft.is_archived)

    def test_owner_can_archive_unscheduled_draft(self):
        draft = Event.objects.create(
            title='Unscheduled draft',
            creator=self.owner,
            status='draft',
        )
        self.client.force_login(self.owner)

        confirmation = self.client.get(
            reverse('events:event_delete', args=[draft.pk]),
        )
        response = self.client.post(
            reverse('events:event_delete', args=[draft.pk]),
        )

        self.assertTrue(confirmation.context['can_delete_event'])
        self.assertRedirects(response, reverse('events:event_list'))
        draft.refresh_from_db()
        self.assertTrue(draft.is_archived)
        self.assertTrue(Event.objects.filter(pk=draft.pk).exists())

    def test_owner_gets_prefilled_edit_form(self):
        self.client.force_login(self.owner)

        response = self.client.get(self.event_url('update'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['form']['title'].value(), self.event.title)
        self.assertEqual(
            response.context['form']['event_day'].value(),
            timezone.localtime(self.event.event_date).date(),
        )
        self.assertEqual(
            str(response.context['form']['latitude'].value()),
            str(self.event.latitude),
        )
        self.assertTrue(
            response.context['form'].fields['latitude'].widget.is_hidden
        )
        self.assertContains(response, 'data-map-role="picker"')
        self.assertContains(response, 'data-latitude="-6.120000"')
        self.assertContains(response, 'Edit Event Clean-Up')

    def test_draft_edit_form_offers_publish_and_save_draft_actions(self):
        draft = Event.objects.create(
            title='Working draft',
            creator=self.owner,
            status='draft',
        )
        self.client.force_login(self.owner)

        response = self.client.get(reverse('events:event_update', args=[draft.pk]))

        self.assertContains(response, 'name="publish"')
        self.assertContains(response, 'name="save_draft"')

    def test_owner_can_publish_draft_from_edit_form(self):
        draft = Event.objects.create(
            title='Working draft',
            creator=self.owner,
            status='draft',
        )
        self.client.force_login(self.owner)
        payload = self.edit_payload()

        response = self.client.post(
            reverse('events:event_update', args=[draft.pk]),
            {**payload, 'publish': '1'},
        )

        draft.refresh_from_db()
        self.assertRedirects(response, reverse('events:event_detail', args=[draft.pk]))
        self.assertEqual(draft.status, 'published')
        self.assertEqual(draft.title, payload['title'])
        self.assertEqual(draft.description, payload['description'])
        self.assertEqual(draft.location_name, payload['location_name'])
        self.assertEqual(draft.quota, 5)
        self.assertEqual(draft.category, 'park')
        self.assertIsNotNone(draft.event_date)

    def test_draft_publish_rejects_invalid_schedule_and_keeps_draft_private(self):
        draft = Event.objects.create(
            title='Working draft',
            creator=self.owner,
            status='draft',
        )
        self.client.force_login(self.owner)
        past_day = (timezone.localdate() - timedelta(days=1)).isoformat()

        response = self.client.post(
            reverse('events:event_update', args=[draft.pk]),
            {**self.edit_payload(event_day=past_day), 'publish': '1'},
        )

        draft.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertIn('event_day', response.context['form'].errors)
        self.assertEqual(draft.status, 'draft')
        self.assertIsNone(draft.event_date)

    def test_nonowner_cannot_publish_draft_from_edit_form(self):
        draft = Event.objects.create(
            title='Working draft',
            creator=self.owner,
            status='draft',
        )
        self.client.force_login(self.outsider)

        response = self.client.post(
            reverse('events:event_update', args=[draft.pk]),
            {**self.edit_payload(), 'publish': '1'},
        )

        self.assertEqual(response.status_code, 403)
        draft.refresh_from_db()
        self.assertEqual(draft.status, 'draft')

    def test_create_form_has_interactive_map_and_optional_empty_coordinates(self):
        self.client.force_login(self.owner)

        response = self.client.get(reverse('events:event_create'))

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].fields['latitude'].widget.is_hidden)
        self.assertTrue(response.context['form'].fields['longitude'].widget.is_hidden)
        self.assertContains(response, 'Tentukan Titik Lokasi Event')
        self.assertContains(response, 'data-map-role="picker"')
        self.assertContains(response, 'Belum ada titik lokasi yang dipilih.')
        self.assertNotContains(response, 'Koordinat (opsional)')

    def test_event_detail_map_uses_saved_coordinates_and_google_maps_link(self):
        response = self.client.get(reverse('events:event_detail', args=[self.event.pk]))

        self.assertContains(response, 'data-map-role="display"')
        self.assertContains(response, 'data-latitude="-6.120000"')
        self.assertContains(response, 'data-longitude="106.820000"')
        self.assertContains(
            response,
            'https://www.google.com/maps?q=-6.120000,106.820000',
        )

    def test_zero_is_a_valid_coordinate_and_still_displays_a_marker(self):
        self.event.latitude = '0'
        self.event.longitude = '0'
        self.event.save(update_fields=['latitude', 'longitude'])

        response = self.client.get(reverse('events:event_detail', args=[self.event.pk]))

        self.assertContains(response, 'data-map-role="display"')
        self.assertContains(response, 'data-latitude="0.000000"')
        self.assertContains(response, 'data-longitude="0.000000"')

    def test_event_without_coordinates_has_empty_state_instead_of_a_fake_map(self):
        event = Event.objects.create(
            title='Location not selected',
            creator=self.owner,
            event_date=timezone.now() + timedelta(days=3),
            latitude=None,
            longitude=None,
            status='published',
        )

        response = self.client.get(reverse('events:event_detail', args=[event.pk]))

        self.assertContains(response, 'Koordinat lokasi belum tersedia')
        self.assertNotContains(response, 'data-map-role="display"')

    def test_create_event_without_pin_keeps_coordinates_empty(self):
        self.client.force_login(self.owner)

        response = self.client.post(
            reverse('events:event_create'),
            self.edit_payload(latitude='', longitude=''),
        )

        self.assertEqual(response.status_code, 302)
        created_event = Event.objects.get(title='Updated Riverfront Reset')
        self.assertIsNone(created_event.latitude)
        self.assertIsNone(created_event.longitude)

    def test_event_form_rejects_incomplete_or_out_of_range_coordinates(self):
        self.client.force_login(self.owner)
        invalid_payloads = (
            {'latitude': '-6.200000', 'longitude': ''},
            {'latitude': '90.000001', 'longitude': '106.900000'},
            {'latitude': '-6.200000', 'longitude': '180.000001'},
        )

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response = self.client.post(
                    self.event_url('update'),
                    self.edit_payload(**payload),
                )

                self.assertEqual(response.status_code, 200)
                self.assertTrue(
                    'latitude' in response.context['form'].errors
                    or 'longitude' in response.context['form'].errors
                )
                self.event.refresh_from_db()
                self.assertEqual(str(self.event.latitude), '-6.120000')
                self.assertEqual(str(self.event.longitude), '106.820000')

    def test_event_form_accepts_coordinate_range_boundaries(self):
        self.client.force_login(self.owner)

        response = self.client.post(
            self.event_url('update'),
            self.edit_payload(latitude='90', longitude='-180'),
        )

        self.assertRedirects(response, reverse('events:event_detail', args=[self.event.pk]))
        self.event.refresh_from_db()
        self.assertEqual(str(self.event.latitude), '90.000000')
        self.assertEqual(str(self.event.longitude), '-180.000000')

    def test_owner_can_edit_event_fields_without_resetting_state_or_participants(self):
        self.event.participants.add(self.participant)
        self.client.force_login(self.owner)
        cover_image = SimpleUploadedFile(
            'river-cover.png',
            b'\x89PNG\r\n\x1a\nimage data',
            content_type='image/png',
        )
        payload = self.edit_payload()
        response = self.client.post(
            self.event_url('update'),
            {**payload, 'cover_image': cover_image},
        )

        self.assertRedirects(response, reverse('events:event_detail', args=[self.event.pk]))
        self.event.refresh_from_db()
        self.assertEqual(self.event.title, payload['title'])
        self.assertEqual(self.event.description, payload['description'])
        self.assertEqual(self.event.location_name, payload['location_name'])
        self.assertEqual(str(self.event.latitude), payload['latitude'])
        self.assertEqual(str(self.event.longitude), payload['longitude'])
        self.assertEqual(self.event.quota, 5)
        self.assertEqual(self.event.category, 'park')
        self.assertEqual(self.event.organizer_notes, payload['organizer_notes'])
        expected_start = timezone.make_aware(
            datetime.combine(date.fromisoformat(payload['event_day']), time(10, 30)),
            timezone.get_current_timezone(),
        )
        expected_end = timezone.make_aware(
            datetime.combine(date.fromisoformat(payload['event_day']), time(12, 0)),
            timezone.get_current_timezone(),
        )
        self.assertEqual(self.event.event_date, expected_start)
        self.assertEqual(self.event.event_end, expected_end)
        self.assertTrue(self.event.cover_image.name.startswith('events/covers/river-cover'))
        self.assertTrue(self.event.cover_image.name.endswith('.png'))
        self.assertEqual(self.event.status, 'published')
        self.assertEqual(self.event.lifecycle_status, 'not_started')
        self.assertTrue(self.event.participants.filter(pk=self.participant.pk).exists())

    def test_nonowner_cannot_open_or_post_event_edit(self):
        self.client.force_login(self.outsider)

        self.assertEqual(self.client.get(self.event_url('update')).status_code, 403)
        self.assertEqual(
            self.client.post(self.event_url('update'), self.edit_payload()).status_code,
            403,
        )

    def test_edit_rejects_quota_below_active_participant_count(self):
        self.event.participants.add(self.participant, self.outsider)
        self.client.force_login(self.owner)

        response = self.client.post(
            self.event_url('update'),
            self.edit_payload(quota='1'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('quota', response.context['form'].errors)
        self.event.refresh_from_db()
        self.assertEqual(self.event.quota, 3)

    def test_edit_rejects_past_start_time_and_end_before_start(self):
        self.client.force_login(self.owner)
        past_day = (timezone.localdate() - timedelta(days=1)).isoformat()

        past_response = self.client.post(
            self.event_url('update'),
            self.edit_payload(event_day=past_day),
        )
        self.assertEqual(past_response.status_code, 200)
        self.assertIn('event_day', past_response.context['form'].errors)

        invalid_end_response = self.client.post(
            self.event_url('update'),
            self.edit_payload(start_time='10:30', end_time='09:00'),
        )
        self.assertEqual(invalid_end_response.status_code, 200)
        self.assertIn('end_time', invalid_end_response.context['form'].errors)

    def test_ongoing_edit_only_changes_description_and_notes(self):
        self.event.start()
        original_start = self.event.event_date
        original_title = self.event.title
        original_quota = self.event.quota
        self.client.force_login(self.owner)

        response = self.client.post(
            self.event_url('update'),
            {
                'title': 'Must not replace title',
                'description': 'Safe updated instructions.',
                'organizer_notes': 'Use the south entrance.',
                'quota': '1',
                'event_day': (timezone.localdate() + timedelta(days=1)).isoformat(),
                'start_time': '09:00',
                'end_time': '11:00',
            },
        )

        self.assertRedirects(response, reverse('events:event_detail', args=[self.event.pk]))
        self.event.refresh_from_db()
        self.assertEqual(self.event.description, 'Safe updated instructions.')
        self.assertEqual(self.event.organizer_notes, 'Use the south entrance.')
        self.assertEqual(self.event.title, original_title)
        self.assertEqual(self.event.quota, original_quota)
        self.assertEqual(self.event.event_date, original_start)
        self.assertEqual(self.event.lifecycle_status, 'ongoing')

    def test_completed_event_cannot_be_edited(self):
        self.event.start()
        self.event.complete()
        self.client.force_login(self.owner)

        self.assertEqual(self.client.get(self.event_url('update')).status_code, 403)
        self.assertEqual(
            self.client.post(self.event_url('update'), self.edit_payload()).status_code,
            403,
        )

    def test_delete_confirmation_is_get_only_and_does_not_archive(self):
        self.client.force_login(self.owner)

        response = self.client.get(self.event_url('delete'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Hapus Event?')
        self.assertFalse(Event.objects.get(pk=self.event.pk).is_archived)

    def post_delete_at(self, now):
        self.client.force_login(self.owner)
        with patch('apps.events.views.timezone.now', return_value=now):
            return self.client.post(self.event_url('delete'))

    def test_owner_can_archive_more_than_24_hours_before_start(self):
        now = timezone.now()
        self.event.event_date = now + timedelta(hours=25)
        self.event.save(update_fields=['event_date'])

        response = self.post_delete_at(now)

        self.assertRedirects(response, reverse('events:event_list'))
        self.event.refresh_from_db()
        self.assertTrue(self.event.is_archived)
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())

    def test_owner_can_archive_exactly_24_hours_before_start(self):
        now = timezone.now()
        self.event.event_date = now + timedelta(hours=24)
        self.event.save(update_fields=['event_date'])

        response = self.post_delete_at(now)

        self.assertRedirects(response, reverse('events:event_list'))
        self.event.refresh_from_db()
        self.assertTrue(self.event.is_archived)

    def test_owner_cannot_archive_less_than_24_hours_before_start(self):
        now = timezone.now()
        self.event.event_date = now + timedelta(hours=23, minutes=59)
        self.event.save(update_fields=['event_date'])

        response = self.post_delete_at(now)

        self.assertRedirects(response, reverse('events:event_detail', args=[self.event.pk]))
        self.event.refresh_from_db()
        self.assertFalse(self.event.is_archived)

    def test_ongoing_or_completed_event_cannot_be_archived(self):
        now = timezone.now()
        self.event.start()
        ongoing_response = self.post_delete_at(now)
        self.event.refresh_from_db()
        self.assertFalse(self.event.is_archived)
        self.assertRedirects(
            ongoing_response,
            reverse('events:event_detail', args=[self.event.pk]),
        )

        self.event.complete()
        completed_response = self.post_delete_at(now)
        self.event.refresh_from_db()
        self.assertFalse(self.event.is_archived)
        self.assertRedirects(
            completed_response,
            reverse('events:event_detail', args=[self.event.pk]),
        )

    def test_nonowner_cannot_archive_event(self):
        self.client.force_login(self.outsider)

        self.assertEqual(self.client.get(self.event_url('delete')).status_code, 403)
        self.assertEqual(self.client.post(self.event_url('delete')).status_code, 403)
        self.assertFalse(Event.objects.get(pk=self.event.pk).is_archived)

    def test_archive_preserves_participants_comments_likes_and_activities(self):
        self.event.event_date = timezone.now() + timedelta(hours=30)
        self.event.save(update_fields=['event_date'])
        self.event.participants.add(self.participant)
        comment = EventComment.objects.create(
            event=self.event,
            user=self.participant,
            content='I will join this cleanup.',
        )
        like = EventCommentLike.objects.create(
            comment=comment,
            user=self.owner,
        )
        activity = ActivityLog.objects.create(
            user=self.participant,
            event=self.event,
            verification_status='pending',
            title='Existing contribution',
            duration_minutes=20,
        )

        response = self.post_delete_at(timezone.now())

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('events:event_list'))
        self.assertTrue(self.event.participants.filter(pk=self.participant.pk).exists())
        self.assertTrue(EventComment.objects.filter(pk=comment.pk).exists())
        self.assertTrue(EventCommentLike.objects.filter(pk=like.pk).exists())
        self.assertTrue(ActivityLog.objects.filter(pk=activity.pk, event=self.event).exists())
        event_list = self.client.get(reverse('events:event_list'))
        self.assertFalse(
            event_list.context['events'].filter(pk=self.event.pk).exists(),
        )
        self.assertContains(event_list, 'Event berhasil dihapus dari daftar publik.')

    def test_archived_event_is_read_only_and_rejects_new_actions(self):
        now = timezone.now()
        self.event.event_date = now + timedelta(hours=30)
        self.event.save(update_fields=['event_date'])
        self.event.participants.add(self.participant)
        self.event.archive(now=now)

        self.client.force_login(self.participant)
        detail = self.client.get(reverse('events:event_detail', args=[self.event.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, 'Event telah dihapus dari daftar publik')
        self.assertNotContains(detail, 'Batalkan Keikutsertaan')
        self.assertEqual(
            self.client.post(self.event_url('join')).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse('events:event_activity_create', args=[self.event.pk]),
            ).status_code,
            404,
        )

        self.client.force_login(self.outsider)
        self.assertEqual(
            self.client.get(reverse('events:event_detail', args=[self.event.pk])).status_code,
            404,
        )
