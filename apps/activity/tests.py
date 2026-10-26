from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from .models import ActivityLog, Comment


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
                'photo': 'https://example.com/beach.jpg',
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
