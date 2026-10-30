from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import User, UserSettings, Follow
from apps.activity.models import ActivityLog, Like, Comment
from apps.events.models import Event


class ActivityViewsExtendedTests(TestCase):
    def setUp(self):
        self.user1 = User.objects.create_user(username='user_one', password='password123')
        self.user2 = User.objects.create_user(username='user_two', password='password123')
        self.private_user = User.objects.create_user(username='user_private', password='password123')
        UserSettings.objects.create(user=self.private_user, is_private=True)

        self.act1 = ActivityLog.objects.create(
            user=self.user1,
            title='Aktivitas 1',
            duration_minutes=30,
            views_count=10,
            verification_status='not_required',
        )
        self.act2 = ActivityLog.objects.create(
            user=self.user2,
            title='Aktivitas 2',
            duration_minutes=45,
            views_count=20,
            verification_status='not_required',
        )
        Like.objects.create(user=self.user1, activity=self.act2)

    def test_feed_filters_and_sorting(self):
        self.client.login(username='user_one', password='password123')
        Follow.objects.create(follower=self.user1, following=self.user2)

        res_following = self.client.get(reverse('apps.activity:feed'), {'scope': 'following'})
        self.assertEqual(res_following.status_code, 200)
        acts = list(res_following.context['activities'])
        self.assertIn(self.act2, acts)
        self.assertNotIn(self.act1, acts)

        res_likes = self.client.get(reverse('apps.activity:feed'), {'min_likes': '1'})
        self.assertEqual(res_likes.status_code, 200)
        self.assertEqual(list(res_likes.context['activities']), [self.act2])

        for sort_key in ['created_asc', 'likes_desc', 'views_desc', 'unknown_sort']:
            res_sort = self.client.get(reverse('apps.activity:feed'), {'sort': sort_key})
            self.assertEqual(res_sort.status_code, 200)

    def test_activity_detail_privacy_and_views_count(self):
        private_act = ActivityLog.objects.create(
            user=self.private_user,
            title='Rahasia',
            duration_minutes=20,
            verification_status='not_required',
        )

        res_denied = self.client.get(reverse('apps.activity:activity_detail', args=[private_act.pk]))
        self.assertEqual(res_denied.status_code, 404)

        initial_views = self.act1.views_count
        res_view = self.client.get(reverse('apps.activity:activity_detail', args=[self.act1.pk]))
        self.assertEqual(res_view.status_code, 200)
        self.act1.refresh_from_db()
        self.assertEqual(self.act1.views_count, initial_views + 1)

        self.client.get(reverse('apps.activity:activity_detail', args=[self.act1.pk]))
        self.act1.refresh_from_db()
        self.assertEqual(self.act1.views_count, initial_views + 1)

    def test_activity_detail_comment_and_reply_post(self):
        self.client.login(username='user_one', password='password123')
        res_comment = self.client.post(
            reverse('apps.activity:activity_detail', args=[self.act1.pk]),
            {'content': 'Komentar pertama'},
        )
        self.assertEqual(res_comment.status_code, 302)
        parent_comment = Comment.objects.get(content='Komentar pertama')

        res_reply = self.client.post(
            reverse('apps.activity:activity_detail', args=[self.act1.pk]),
            {'content': 'Balasan komentar', 'parent_id': parent_comment.pk},
        )
        self.assertEqual(res_reply.status_code, 302)
        reply = Comment.objects.get(content='Balasan komentar')
        self.assertEqual(reply.parent, parent_comment)

    def test_comments_thread_endpoint(self):
        res_anon_get = self.client.get(reverse('apps.activity:comments_thread', args=[self.act1.pk]))
        self.assertEqual(res_anon_get.status_code, 200)

        res_anon_post = self.client.post(
            reverse('apps.activity:comments_thread', args=[self.act1.pk]),
            {'content': 'Anonim'},
        )
        self.assertEqual(res_anon_post.status_code, 302)
        self.assertIn('login', res_anon_post.url)

        self.client.login(username='user_one', password='password123')
        res_auth_post = self.client.post(
            reverse('apps.activity:comments_thread', args=[self.act1.pk]),
            {'content': 'Komentar via thread'},
        )
        self.assertEqual(res_auth_post.status_code, 302)
        self.assertTrue(Comment.objects.filter(content='Komentar via thread').exists())

    def test_activity_delete_unauthorized_and_verified(self):
        self.client.login(username='user_two', password='password123')
        res_unauth = self.client.post(reverse('apps.activity:activity_delete', args=[self.act1.pk]))
        self.assertEqual(res_unauth.status_code, 302)
        self.assertTrue(ActivityLog.objects.filter(pk=self.act1.pk).exists())

        event = Event.objects.create(
            creator=self.user1,
            title='Event Bersih Kali',
            quota=10,
            event_date=timezone.now() + timezone.timedelta(days=2),
        )
        verified_act = ActivityLog.objects.create(
            user=self.user1,
            event=event,
            duration_minutes=30,
            verification_status='verified',
        )

        self.client.login(username='user_one', password='password123')
        res_verified = self.client.post(reverse('apps.activity:activity_delete', args=[verified_act.pk]))
        self.assertEqual(res_verified.status_code, 302)
        self.assertTrue(ActivityLog.objects.filter(pk=verified_act.pk).exists())
