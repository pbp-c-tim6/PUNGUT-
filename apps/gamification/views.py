from django.shortcuts import render

from .models import Streak


def leaderboard(request):
	streaks = Streak.objects.filter(current_streak__gt=0).select_related("user").order_by(
		"-current_streak", "-longest_streak", "user__username"
	)

	return render(
		request,
		"leaderboard.html",
		{
			"leaders": streaks,
			"participant_count": streaks.count(),
			"top_streak": streaks.first(),
		},
	)
