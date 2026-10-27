from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.events.models import LocationReport


class VerifiedWasteLeaderboardTests(TestCase):
    def test_leaderboard_shows_only_verified_collected_weight(self):
        user = get_user_model().objects.create_user(
            username='michelle',
            display_name='Michelle',
        )
        LocationReport.objects.create(
            reporter=user,
            title='Verified',
            cleanup_status='cleaned',
            collected_weight_kg=Decimal('5.50'),
            verification_status='verified',
        )
        LocationReport.objects.create(
            reporter=user,
            title='Pending',
            cleanup_status='cleaned',
            collected_weight_kg=Decimal('8.00'),
            verification_status='pending',
        )
        response = self.client.get(reverse('apps.gamification:leaderboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Michelle')
        self.assertContains(response, '5.50 kg')
        self.assertNotContains(response, '13.5 kg')
