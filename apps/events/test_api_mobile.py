from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Event, EventComment, LocationReport


class MobileEventApiTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(
            username='mobile-event-owner', password='safe-password',
        )
        self.participant = user_model.objects.create_user(
            username='mobile-event-participant', password='safe-password',
        )
        self.other = user_model.objects.create_user(
            username='mobile-event-other', password='safe-password',
        )
        start = timezone.now() + timedelta(days=4)
        self.event = Event.objects.create(
            title='Park Cleanup',
            description='Clean the public park.',
            creator=self.owner,
            location_name='Taman Kota',
            latitude='-6.200000',
            longitude='106.800000',
            event_date=start,
            event_end=start + timedelta(hours=2),
            quota=2,
            category='park',
        )
        self.client = APIClient()
        self.detail_url = reverse('events_api:event_detail', args=[self.event.pk])

    def test_my_events_only_returns_events_created_or_joined_by_user(self):
        self.event.participants.add(self.participant)
        draft = Event.objects.create(
            title='My draft', creator=self.participant, status='draft',
        )
        self.client.force_login(self.participant)

        response = self.client.get(reverse('events_api:event_mine'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual({row['id'] for row in response.json()}, {self.event.pk, draft.pk})
        self.assertTrue(next(row for row in response.json() if row['id'] == self.event.pk)['is_joined'])

    def test_guest_cannot_read_private_draft_detail(self):
        draft = Event.objects.create(
            title='Private draft', creator=self.owner, status='draft',
        )
        url = reverse('events_api:event_detail', args=[draft.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_join_and_cancel_join_persist_and_are_idempotent(self):
        self.client.force_login(self.participant)
        join_url = reverse('events_api:event_join', args=[self.event.pk])
        cancel_url = reverse('events_api:event_cancel_join', args=[self.event.pk])

        joined = self.client.post(join_url)
        repeated_join = self.client.post(join_url)
        self.assertEqual(joined.status_code, 200)
        self.assertEqual(repeated_join.status_code, 200)
        self.assertTrue(self.event.participants.filter(pk=self.participant.pk).exists())
        self.assertEqual(joined.data['participant_count'], 1)
        self.assertTrue(joined.data['is_joined'])

        cancelled = self.client.post(cancel_url)
        self.assertEqual(cancelled.status_code, 200)
        self.assertFalse(self.event.participants.filter(pk=self.participant.pk).exists())
        self.assertFalse(cancelled.data['is_joined'])

    def test_event_capabilities_reflect_join_state(self):
        self.client.force_login(self.other)

        event_row = self.client.get(reverse('events_api:event_list')).data[0]
        self.assertTrue(event_row['can_join'])
        self.assertFalse(event_row['can_cancel_join'])

        joined = self.client.post(
            reverse('events_api:event_join', args=[self.event.pk]),
        )
        self.assertEqual(joined.status_code, 200)
        self.assertFalse(joined.data['can_join'])
        self.assertTrue(joined.data['can_cancel_join'])

    def test_join_rejects_full_event_and_guests(self):
        self.event.quota = 1
        self.event.save(update_fields=['quota'])
        self.event.participants.add(self.participant)
        self.client.force_login(self.other)

        response = self.client.post(reverse('events_api:event_join', args=[self.event.pk]))

        self.assertEqual(response.status_code, 400)
        self.assertIn('penuh', response.data['detail'].lower())
        guest_response = APIClient().post(
            reverse('events_api:event_join', args=[self.event.pk]),
        )
        self.assertEqual(guest_response.status_code, 401)

    def test_join_rejects_closed_event(self):
        self.event.lifecycle_status = 'ongoing'
        self.event.save(update_fields=['lifecycle_status'])
        self.client.force_login(self.participant)

        response = self.client.post(reverse('events_api:event_join', args=[self.event.pk]))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.event.participants.count(), 0)

    def test_owner_can_start_and_complete_lifecycle(self):
        self.client.force_login(self.owner)
        start_url = reverse(
            'events_api:event_lifecycle', args=[self.event.pk, 'start'],
        )
        complete_url = reverse(
            'events_api:event_lifecycle', args=[self.event.pk, 'complete'],
        )

        started = self.client.post(start_url)
        self.assertEqual(started.status_code, 200)
        self.event.refresh_from_db()
        self.assertEqual(self.event.lifecycle_status, 'ongoing')
        completed = self.client.post(complete_url)
        self.assertEqual(completed.status_code, 200)
        self.event.refresh_from_db()
        self.assertEqual(self.event.lifecycle_status, 'completed')

    def test_non_owner_cannot_start_or_archive_event(self):
        self.client.force_login(self.participant)
        start_url = reverse(
            'events_api:event_lifecycle', args=[self.event.pk, 'start'],
        )
        self.assertEqual(self.client.post(start_url).status_code, 403)
        self.assertEqual(self.client.delete(self.detail_url).status_code, 404)
        self.event.refresh_from_db()
        self.assertFalse(self.event.is_archived)

    def test_archive_uses_website_24_hour_rule(self):
        self.event.event_date = timezone.now() + timedelta(hours=12)
        self.event.save(update_fields=['event_date'])
        self.client.force_login(self.owner)

        response = self.client.delete(self.detail_url)

        self.assertEqual(response.status_code, 400)
        self.event.refresh_from_db()
        self.assertFalse(self.event.is_archived)

    def test_comments_can_be_read_created_and_liked_like_the_website(self):
        comments_url = reverse('events_api:event_comments', args=[self.event.pk])
        self.assertEqual(self.client.get(comments_url).status_code, 200)
        self.assertEqual(self.client.post(comments_url, {'content': 'hello'}).status_code, 401)

        self.client.force_login(self.participant)
        created = self.client.post(
            comments_url,
            {'content': '  Aksi yang bagus!  '},
            format='json',
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.data['content'], 'Aksi yang bagus!')
        self.assertEqual(created.data['user'], self.participant.username)
        self.assertEqual(EventComment.objects.filter(event=self.event).count(), 1)

        like_url = reverse(
            'events_api:event_comment_like',
            args=[self.event.pk, created.data['id']],
        )
        liked = self.client.post(like_url)
        unliked = self.client.post(like_url)
        self.assertEqual(liked.data, {'liked': True, 'total_likes': 1})
        self.assertEqual(unliked.data, {'liked': False, 'total_likes': 0})


class MobileLocationReportApiTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.reporter = user_model.objects.create_user(
            username='mobile-report-owner', password='safe-password',
        )
        self.other = user_model.objects.create_user(
            username='mobile-report-other', password='safe-password',
        )
        self.staff = user_model.objects.create_user(
            username='mobile-report-admin', password='safe-password', is_staff=True,
        )
        self.client = APIClient()
        self.list_url = reverse('events_api:report_list')

    def payload(self, **overrides):
        data = {
            'title': 'Sampah di tepi sungai',
            'location_name': 'Tepi Kali',
            'description': 'Sampah plastik menumpuk di dekat jembatan.',
            'category': 'plastic',
            'urgency': 'high',
            'latitude': '-6.200000',
            'longitude': '106.800000',
            'cleanup_status': 'reported',
            'collected_weight_kg': None,
            'cleanup_notes': '',
            'submission_key': str(uuid4()),
        }
        data.update(overrides)
        return data

    def test_guest_can_read_reports_and_report_statistics(self):
        report = LocationReport.objects.create(
            reporter=self.reporter,
            title='Report',
            location_name='Taman',
        )

        response = self.client.get(self.list_url)
        stats = self.client.get(reverse('events_api:report_stats'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]['id'], report.pk)
        self.assertEqual(stats.json(), {
            'total_reports': 1,
            'uncleaned_reports': 1,
            'cleaned_reports': 0,
        })

    def test_guest_cannot_create_report_and_signed_in_user_can(self):
        payload = self.payload()
        self.assertEqual(
            self.client.post(self.list_url, payload, format='json').status_code,
            401,
        )
        self.client.force_login(self.reporter)

        response = self.client.post(self.list_url, payload, format='json')

        self.assertEqual(response.status_code, 201)
        report = LocationReport.objects.get(pk=response.data['id'])
        self.assertEqual(report.reporter, self.reporter)
        self.assertEqual(report.verification_status, 'pending')
        self.assertEqual(response.data['submission_key'], payload['submission_key'])
        self.assertTrue(response.data['is_owner'])

    def test_submission_key_makes_create_retry_idempotent(self):
        self.client.force_login(self.reporter)
        payload = self.payload()
        first = self.client.post(self.list_url, payload, format='json')
        second = self.client.post(self.list_url, payload, format='json')

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data['id'], second.data['id'])
        self.assertEqual(LocationReport.objects.count(), 1)

    def test_invalid_coordinates_and_weight_are_rejected(self):
        self.client.force_login(self.reporter)
        mismatch = self.client.post(
            self.list_url,
            self.payload(longitude=None),
            format='json',
        )
        weight_without_cleanup = self.client.post(
            self.list_url,
            self.payload(collected_weight_kg='1.25'),
            format='json',
        )

        self.assertEqual(mismatch.status_code, 400)
        self.assertIn('latitude', mismatch.data)
        self.assertEqual(weight_without_cleanup.status_code, 400)
        self.assertIn('collected_weight_kg', weight_without_cleanup.data)

    def test_report_owner_can_edit_and_other_user_cannot(self):
        report = LocationReport.objects.create(
            reporter=self.reporter,
            title='Report',
            location_name='Taman',
        )
        url = reverse('events_api:report_detail', args=[report.pk])
        self.client.force_login(self.other)
        forbidden = self.client.patch(url, {'title': 'Wrong owner'}, format='json')
        self.assertEqual(forbidden.status_code, 404)

        self.client.force_login(self.reporter)
        changed = self.client.patch(url, {'title': 'Judul baru'}, format='json')
        report.refresh_from_db()
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(report.title, 'Judul baru')

    def test_editing_verified_report_resets_review_and_verified_report_cannot_be_deleted(self):
        report = LocationReport.objects.create(
            reporter=self.reporter,
            title='Verified report',
            location_name='Taman',
            cleanup_status='cleaned',
            collected_weight_kg='2.50',
            verification_status='verified',
            reviewed_by=self.staff,
            reviewed_at=timezone.now(),
        )
        url = reverse('events_api:report_detail', args=[report.pk])
        self.client.force_login(self.reporter)

        changed = self.client.patch(url, {'cleanup_notes': 'Revisi'}, format='json')
        report.refresh_from_db()

        self.assertEqual(changed.status_code, 200)
        self.assertEqual(report.verification_status, 'pending')
        self.assertIsNone(report.reviewed_by)
        self.assertIsNone(report.reviewed_at)
        report.verification_status = 'verified'
        report.save(update_fields=['verification_status'])
        deleted = self.client.delete(url)
        self.assertEqual(deleted.status_code, 400)
        self.assertTrue(LocationReport.objects.filter(pk=report.pk).exists())

    def test_reporter_can_delete_unverified_report(self):
        report = LocationReport.objects.create(
            reporter=self.reporter,
            title='Pending report',
            location_name='Taman',
        )
        self.client.force_login(self.reporter)

        response = self.client.delete(
            reverse('events_api:report_detail', args=[report.pk]),
        )

        self.assertEqual(response.status_code, 204)
        self.assertFalse(LocationReport.objects.filter(pk=report.pk).exists())

    def test_api_rejects_client_supplied_verification_fields(self):
        self.client.force_login(self.reporter)

        response = self.client.post(
            self.list_url,
            self.payload(verification_status='verified'),
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('verification_status', response.data)
        self.assertEqual(LocationReport.objects.count(), 0)
