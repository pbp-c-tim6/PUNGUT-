from django.test import TestCase
from apps.accounts.models import User
from apps.activity.forms import ActivityLogForm, CommentForm
from apps.activity.models import ActivityLog


class ActivityFormTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='formuser', password='password123')

    def test_activity_form_valid(self):
        data = {
            'title': 'Pembersihan Kali',
            'location': 'Kali Ciliwung',
            'description': 'Membersihkan sampah plastik',
            'duration_minutes': 60,
            'waste_collected': 5.5,
            'volunteers_count': 3,
            'distance_covered': 1.2,
        }
        form = ActivityLogForm(data=data)
        self.assertTrue(form.is_valid())
        activity = form.save(commit=False)
        activity.user = self.user
        activity.save()
        self.assertEqual(activity.title, 'Pembersihan Kali')
        self.assertEqual(activity.waste_collected, 5.5)

    def test_activity_form_defaults(self):
        data = {
            'title': 'Minimal Activity',
            'location': 'Taman Kota',
            'description': 'Deskripsi singkat',
            'duration_minutes': 30,
        }
        form = ActivityLogForm(data=data)
        self.assertTrue(form.is_valid())
        activity = form.save(commit=False)
        activity.user = self.user
        activity.save()
        self.assertEqual(activity.waste_collected, 0.0)
        self.assertEqual(activity.volunteers_count, 1)
        self.assertEqual(activity.distance_covered, 0.0)

    def test_comment_form_valid_and_invalid(self):
        valid_form = CommentForm(data={'content': 'Semangat terus!'})
        self.assertTrue(valid_form.is_valid())

        invalid_form = CommentForm(data={'content': ''})
        self.assertFalse(invalid_form.is_valid())
        self.assertIn('content', invalid_form.errors)
