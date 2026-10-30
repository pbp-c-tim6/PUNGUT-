import tempfile
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.activity.forms import ActivityLogForm
from apps.activity.models import ActivityLog
from apps.events.models import Event


class EventLifecycleTests(TestCase):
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
            username='event-owner',
            password='safe-password',
        )
        self.participant = user_model.objects.create_user(
            username='event-participant',
            password='safe-password',
        )
        self.outsider = user_model.objects.create_user(
            username='event-outsider',
            password='safe-password',
        )
        now = timezone.now()
        self.event = Event.objects.create(
            title='Riverfront Reset',
            description='Clean the riverbank and document the work.',
            creator=self.owner,
            location_name='North Beach Promenade',
            event_date=now + timedelta(hours=1),
            event_end=now + timedelta(hours=3),
            status='published',
            quota=20,
        )
        self.event.participants.add(self.participant)

    def activity_payload(self, **overrides):
        payload = {
            'title': 'Collect plastic waste',
            'location': 'North Beach Promenade',
            'description': 'Collected plastic near the riverbank.',
            'duration_minutes': '45',
            'waste_collected': '2.50',
            'volunteers_count': '1',
            'distance_covered': '0.4',
        }
        payload.update(overrides)
        return payload

    def test_owner_sees_start_action_before_event_begins(self):
        self.client.force_login(self.owner)

        response = self.client.get(
            reverse('events:event_detail', args=[self.event.pk]),
        )

        self.assertContains(response, 'Start Event')
        self.assertContains(response, 'Event Anda belum dimulai')
        self.assertNotContains(response, '+ Buat Aktivitas')
        self.assertEqual(response.context['event'].lifecycle_status, 'not_started')

    def test_owner_start_persists_and_refresh_keeps_ongoing_status(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse('events:event_start', args=[self.event.pk]),
        )

        self.event.refresh_from_db()
        self.assertRedirects(
            response,
            reverse('events:event_detail', args=[self.event.pk]),
        )
        self.assertEqual(self.event.lifecycle_status, 'ongoing')
        self.assertIsNotNone(self.event.started_at)
        self.assertContains(
            self.client.get(reverse('events:event_detail', args=[self.event.pk])),
            'Sedang Berlangsung',
        )

    def test_owner_can_complete_ongoing_event(self):
        self.event.start()
        self.client.force_login(self.owner)

        response = self.client.post(
            reverse('events:event_complete', args=[self.event.pk]),
        )

        self.event.refresh_from_db()
        self.assertRedirects(
            response,
            reverse('events:event_detail', args=[self.event.pk]),
        )
        self.assertEqual(self.event.lifecycle_status, 'completed')
        self.assertIsNotNone(self.event.completed_at)

    def test_only_owner_can_start_event(self):
        self.client.force_login(self.outsider)

        response = self.client.post(
            reverse('events:event_start', args=[self.event.pk]),
        )

        self.assertEqual(response.status_code, 403)
        self.event.refresh_from_db()
        self.assertEqual(self.event.lifecycle_status, 'not_started')

    def test_joined_participant_waits_and_cannot_create_activity_before_start(self):
        self.client.force_login(self.participant)
        detail = self.client.get(
            reverse('events:event_detail', args=[self.event.pk]),
        )
        response = self.client.get(
            reverse('events:event_activity_create', args=[self.event.pk]),
        )

        self.assertContains(detail, 'Menunggu Event Dimulai')
        self.assertContains(detail, 'Aktivitas event dapat dikirim setelah')
        self.assertRedirects(
            response,
            reverse('events:event_detail', args=[self.event.pk]),
        )
        self.assertFalse(ActivityLog.objects.filter(event=self.event).exists())

    def test_participant_can_open_create_activity_during_event(self):
        self.event.start()
        self.client.force_login(self.participant)

        detail = self.client.get(
            reverse('events:event_detail', args=[self.event.pk]),
        )
        response = self.client.get(
            reverse('events:event_activity_create', args=[self.event.pk]),
        )

        self.assertContains(detail, '+ Buat Aktivitas')
        self.assertContains(detail, 'Lihat Aktivitas Saya')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.event.title)

    def test_event_activity_form_prefills_event_details_only(self):
        self.event.start()
        self.client.force_login(self.participant)

        response = self.client.get(
            reverse('events:event_activity_create', args=[self.event.pk]),
        )

        form = response.context['form']
        self.assertEqual(form['title'].value(), self.event.title)
        self.assertEqual(form['location'].value(), self.event.location_name)
        self.assertEqual(form['description'].value(), self.event.description)
        self.assertEqual(form['duration_minutes'].value(), 120)
        self.assertIsNone(form['photo_file'].value())

    def test_event_activity_prefill_survives_validation_error(self):
        self.event.start()
        self.client.force_login(self.participant)

        response = self.client.post(
            reverse('events:event_activity_create', args=[self.event.pk]),
            {'duration_minutes': 'not-a-number'},
        )

        form = response.context['form']
        self.assertEqual(response.status_code, 200)
        self.assertIn('duration_minutes', form.errors)
        self.assertEqual(form['title'].value(), self.event.title)
        self.assertEqual(form['location'].value(), self.event.location_name)
        self.assertEqual(form['description'].value(), self.event.description)
        self.assertFalse(ActivityLog.objects.filter(event=self.event).exists())

    def test_activity_submission_is_linked_and_pending_owner_review(self):
        self.event.start()
        self.client.force_login(self.participant)

        response = self.client.post(
            reverse('events:event_activity_create', args=[self.event.pk]),
            self.activity_payload(),
        )

        activity = ActivityLog.objects.get(event=self.event)
        self.assertEqual(activity.user, self.participant)
        self.assertEqual(activity.verification_status, 'pending')
        self.assertIsNone(activity.reviewed_at)
        self.assertIsNone(activity.reviewed_by)
        self.assertRedirects(
            response,
            reverse('apps.activity:activity_detail', args=[activity.pk]),
        )
        self.assertContains(
            self.client.get(reverse('apps.activity:activity_detail', args=[activity.pk])),
            'Menunggu Verifikasi',
        )

    def test_event_activity_upload_keeps_event_owner_and_review_state(self):
        self.event.start()
        self.client.force_login(self.participant)
        png = bytes.fromhex(
            '89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489'
            '0000000d49444154789c63f8cfc0f01f00050001ff89993d1d0000000049454e44'
            'ae426082'
        )

        response = self.client.post(
            reverse('events:event_activity_create', args=[self.event.pk]),
            {
                **self.activity_payload(),
                'photo_file': SimpleUploadedFile(
                    'event-cleanup.png',
                    png,
                    content_type='image/png',
                ),
            },
        )

        activity = ActivityLog.objects.get(event=self.event)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(activity.user, self.participant)
        self.assertEqual(activity.verification_status, 'pending')
        self.assertTrue(activity.photo_file.name.startswith('activities/photos/'))
        self.assertTrue(
            Path(self.media_directory.name, activity.photo_file.name).is_file()
        )

    def test_my_activities_are_filtered_to_user_and_event(self):
        other_event = Event.objects.create(
            title='Park Cleanup',
            creator=self.owner,
            event_date=timezone.now() + timedelta(days=1),
        )
        own_activity = ActivityLog.objects.create(
            user=self.participant,
            event=self.event,
            verification_status='pending',
            title='My river cleanup',
            duration_minutes=30,
        )
        ActivityLog.objects.create(
            user=self.participant,
            event=other_event,
            verification_status='pending',
            title='My park cleanup',
            duration_minutes=30,
        )
        ActivityLog.objects.create(
            user=self.outsider,
            event=self.event,
            verification_status='pending',
            title='Someone else cleanup',
            duration_minutes=30,
        )
        self.client.force_login(self.participant)

        response = self.client.get(
            reverse('events:event_my_activities', args=[self.event.pk]),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['activities']), [own_activity])
        self.assertContains(response, 'My river cleanup')
        self.assertNotContains(response, 'My park cleanup')
        self.assertNotContains(response, 'Someone else cleanup')

    def test_owner_can_verify_but_participant_cannot_verify_own_activity(self):
        self.event.start()
        activity = ActivityLog.objects.create(
            user=self.participant,
            event=self.event,
            verification_status='pending',
            title='Pending contribution',
            duration_minutes=30,
        )
        review_url = reverse(
            'events:event_activity_review',
            args=[self.event.pk, activity.pk],
        )

        self.client.force_login(self.participant)
        self.assertEqual(
            self.client.post(review_url, {'decision': 'verified'}).status_code,
            403,
        )
        activity.refresh_from_db()
        self.assertEqual(activity.verification_status, 'pending')

        self.client.force_login(self.owner)
        response = self.client.post(review_url, {'decision': 'verified'})
        activity.refresh_from_db()
        self.assertRedirects(
            response,
            reverse('events:event_detail', args=[self.event.pk]),
        )
        self.assertEqual(activity.verification_status, 'verified')
        self.assertEqual(activity.reviewed_by, self.owner)
        self.assertIsNotNone(activity.reviewed_at)

    def test_nonparticipant_cannot_create_activity_for_an_event(self):
        self.event.start()
        self.client.force_login(self.outsider)

        response = self.client.get(
            reverse('events:event_activity_create', args=[self.event.pk]),
        )

        self.assertEqual(response.status_code, 403)

    def test_owner_cannot_use_participant_activity_action(self):
        self.event.start()
        self.event.participants.add(self.owner)
        self.client.force_login(self.owner)

        response = self.client.get(
            reverse('events:event_activity_create', args=[self.event.pk]),
        )

        self.assertEqual(response.status_code, 403)

    def test_completed_event_rejects_new_activities_but_keeps_history(self):
        self.event.start()
        existing = ActivityLog.objects.create(
            user=self.participant,
            event=self.event,
            verification_status='pending',
            title='Saved history',
            duration_minutes=30,
        )
        self.event.complete()
        self.client.force_login(self.participant)

        response = self.client.get(
            reverse('events:event_activity_create', args=[self.event.pk]),
        )
        history = self.client.get(
            reverse('events:event_my_activities', args=[self.event.pk]),
        )

        self.assertRedirects(
            response,
            reverse('events:event_detail', args=[self.event.pk]),
        )
        self.assertContains(history, 'Saved history')
        self.assertTrue(ActivityLog.objects.filter(pk=existing.pk).exists())

    def test_event_activity_form_blank_optional_metrics_use_model_defaults(self):
        form = ActivityLogForm(
            data=self.activity_payload(
                waste_collected='',
                volunteers_count='',
                distance_covered='',
            ),
        )

        self.assertTrue(form.is_valid(), form.errors)
        activity = form.save(commit=False)
        self.assertEqual(activity.waste_collected, 0.0)
        self.assertEqual(activity.volunteers_count, 1)
        self.assertEqual(activity.distance_covered, 0.0)

    def test_standalone_activity_still_saves_blank_optional_metrics(self):
        self.client.force_login(self.participant)

        response = self.client.post(
            reverse('apps.activity:activity_create'),
            self.activity_payload(
                waste_collected='',
                volunteers_count='',
                distance_covered='',
            ),
        )

        activity = ActivityLog.objects.get(user=self.participant, event__isnull=True)
        self.assertRedirects(
            response,
            reverse('apps.activity:activity_detail', args=[activity.pk]),
        )
        self.assertEqual(activity.verification_status, 'not_required')
        self.assertEqual(activity.waste_collected, 0.0)
        self.assertEqual(activity.volunteers_count, 1)
        self.assertEqual(activity.distance_covered, 0.0)
    def test_auto_sync_lifecycle_transitions_based_on_schedule(self):
        now = timezone.now()
        event_ongoing = Event.objects.create(
            title='Realtime Ongoing Event',
            creator=self.owner,
            location_name='Pantai Ancol',
            event_date=now - timedelta(minutes=10),
            event_end=now + timedelta(minutes=20),
            status='published',
            quota=10,
        )
        self.assertEqual(event_ongoing.lifecycle_status, 'not_started')
        event_ongoing.sync_lifecycle_status()
        self.assertEqual(event_ongoing.lifecycle_status, 'ongoing')
        self.assertEqual(event_ongoing.started_at, event_ongoing.event_date)

        event_completed = Event.objects.create(
            title='Realtime Completed Event',
            creator=self.owner,
            location_name='Pantai Kuta',
            event_date=now - timedelta(hours=2),
            event_end=now - timedelta(minutes=5),
            status='published',
            quota=10,
        )
        self.assertEqual(event_completed.lifecycle_status, 'not_started')
        event_completed.sync_lifecycle_status()
        self.assertEqual(event_completed.lifecycle_status, 'completed')
        self.assertEqual(event_completed.completed_at, event_completed.event_end)

    def test_home_excludes_drafts_and_event_list_shows_own_drafts(self):
        draft = Event.objects.create(
            title='Private Draft Event',
            creator=self.owner,
            location_name='Private Garden',
            status='draft',
            quota=5,
        )
        published = Event.objects.create(
            title='Public Clean Up Action',
            creator=self.owner,
            location_name='Public Park',
            event_date=timezone.now() + timedelta(days=2),
            event_end=timezone.now() + timedelta(days=2, hours=2),
            status='published',
            quota=15,
        )

        self.client.force_login(self.participant)
        home_resp = self.client.get(reverse('core:home'))
        self.assertEqual(home_resp.status_code, 200)
        self.assertNotContains(home_resp, 'Private Draft Event')
        self.assertContains(home_resp, 'Public Clean Up Action')

        list_outsider = self.client.get(reverse('events:event_list'))
        self.assertNotContains(list_outsider, 'Private Draft Event')
        self.assertContains(list_outsider, 'Public Clean Up Action')

        self.client.force_login(self.owner)
        list_owner = self.client.get(reverse('events:event_list'))
        self.assertContains(list_owner, 'Private Draft Event')
        self.assertContains(list_owner, 'Edit Draf')
        self.assertContains(list_owner, 'Public Clean Up Action')

    def test_home_and_list_hide_cancel_join_when_event_completed(self):
        now = timezone.now()
        completed_event = Event.objects.create(
            title='Finished Cleanup Action',
            creator=self.owner,
            location_name='Old Pier',
            event_date=now - timedelta(hours=3),
            event_end=now - timedelta(hours=1),
            status='published',
            lifecycle_status='completed',
            quota=10,
        )
        completed_event.participants.add(self.participant)

        self.client.force_login(self.participant)
        home_resp = self.client.get(reverse('core:home'))
        self.assertNotContains(home_resp, 'cancel-join-dialog-home-{}'.format(completed_event.pk))

        list_resp = self.client.get(reverse('events:event_list'))
        self.assertNotContains(list_resp, 'cancel-join-dialog-{}'.format(completed_event.pk))

