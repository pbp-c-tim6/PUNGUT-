from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User
from apps.activity.models import ActivityLog, Like, Comment
from apps.events.models import Event


class ActivityAjaxTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='ajaxuser', password='password123')
        self.other_user = User.objects.create_user(username='otherajax', password='password123')
        self.activity = ActivityLog.objects.create(
            user=self.user,
            title='Aktivitas Ajax',
            duration_minutes=30,
            verification_status='not_required',
        )
        self.comment = Comment.objects.create(
            user=self.user,
            activity=self.activity,
            content='Komentar Ajax',
        )

    def test_activity_like_ajax_and_standard(self):
        self.client.login(username='ajaxuser', password='password123')
        url = reverse('apps.activity:activity_like', args=[self.activity.pk])

        res_ajax_like = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(res_ajax_like.status_code, 200)
        self.assertEqual(res_ajax_like.json(), {'liked': True, 'total_likes': 1})

        res_ajax_unlike = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(res_ajax_unlike.status_code, 200)
        self.assertEqual(res_ajax_unlike.json(), {'liked': False, 'total_likes': 0})

        res_std = self.client.post(url)
        self.assertEqual(res_std.status_code, 302)
        self.assertTrue(Like.objects.filter(user=self.user, activity=self.activity).exists())

    def test_comment_like_ajax(self):
        self.client.login(username='ajaxuser', password='password123')
        url = reverse('apps.activity:comment_like', args=[self.comment.pk])

        res_like = self.client.post(url)
        self.assertEqual(res_like.status_code, 200)
        self.assertEqual(res_like.json(), {'liked': True, 'total_likes': 1})

        res_unlike = self.client.post(url)
        self.assertEqual(res_unlike.status_code, 200)
        self.assertEqual(res_unlike.json(), {'liked': False, 'total_likes': 0})

    def test_activity_share_ajax(self):
        url = reverse('apps.activity:activity_share', args=[self.activity.pk])
        res = self.client.post(url)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data.get('success'))
        self.assertEqual(data.get('share_count'), 1)

        res_second = self.client.post(url)
        self.assertEqual(res_second.status_code, 200)
        self.assertEqual(res_second.json().get('share_count'), 2)

        res_not_found = self.client.post(reverse('apps.activity:activity_share', args=[999999]))
        self.assertEqual(res_not_found.status_code, 404)

    def test_comment_delete_ajax_and_permissions(self):
        self.client.login(username='otherajax', password='password123')
        url = reverse('apps.activity:comment_delete', args=[self.comment.pk])
        res_forbidden = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(res_forbidden.status_code, 403)

        self.client.login(username='ajaxuser', password='password123')
        res_del_ajax = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(res_del_ajax.status_code, 200)
        self.assertEqual(res_del_ajax.json(), {'status': 'deleted'})
        self.assertFalse(Comment.objects.filter(pk=self.comment.pk).exists())

    def test_activity_delete_ajax_flow(self):
        del_url = reverse('apps.activity:activity_delete', args=[self.activity.pk])

        self.client.login(username='otherajax', password='password123')
        res_forbidden = self.client.post(del_url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(res_forbidden.status_code, 403)
        self.assertEqual(res_forbidden.json(), {'error': 'Tidak memiliki izin'})

        event = Event.objects.create(
            creator=self.user,
            title='Event Bersih',
            quota=10,
            event_date=timezone.now() + timezone.timedelta(days=2),
        )
        verified_act = ActivityLog.objects.create(
            user=self.user,
            event=event,
            duration_minutes=30,
            verification_status='verified',
        )
        self.client.login(username='ajaxuser', password='password123')
        res_verified_err = self.client.post(
            reverse('apps.activity:activity_delete', args=[verified_act.pk]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(res_verified_err.status_code, 403)
        self.assertIn('diverifikasi', res_verified_err.json()['error'])

        res_success = self.client.post(del_url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(res_success.status_code, 200)
        self.assertEqual(res_success.json(), {'status': 'deleted'})
        self.assertFalse(ActivityLog.objects.filter(pk=self.activity.pk).exists())
