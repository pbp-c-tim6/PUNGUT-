from datetime import timedelta

from django.shortcuts import render
from django.utils import timezone

from .models import Streak


def leaderboard(request):
	active_since = timezone.localdate() - timedelta(days=1)
	streaks = Streak.objects.filter(
		current_streak__gt=0,
		last_activity_date__gte=active_since,
	).select_related("user").order_by(
		"-current_streak", "-longest_streak", "user__username"
	)

	return render(
		request,
		"gamification/leaderboard.html",
		{
			"leaders": streaks,
			"participant_count": streaks.count(),
			"top_streak": streaks.first(),
		},
	)
