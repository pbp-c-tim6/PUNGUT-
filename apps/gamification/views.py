from datetime import timedelta

from django.shortcuts import render
from django.utils import timezone

from .models import Streak
from .services import verified_waste_leaders


def leaderboard(request):
    active_since = timezone.localdate() - timedelta(days=1)
    streaks = (
        Streak.objects.filter(
            current_streak__gt=0,
            last_activity_date__gte=active_since,
        )
        .select_related('user')
        .order_by('-current_streak', '-longest_streak', 'user__username')
    )
    weight_leaders = verified_waste_leaders()
    streak_rows = [
        {
            'user_id': streak.user_id,
            'name': (
                streak.user.display_name
                or streak.user.get_full_name()
                or streak.user.username
            ),
            'current_streak': streak.current_streak,
            'longest_streak': streak.longest_streak,
            'rank': position,
        }
        for position, streak in enumerate(streaks, start=1)
    ]

    return render(
        request,
        'leaderboard.html',
        {
            'leaders': streaks,
            'participant_count': streaks.count(),
            'top_streak': streaks.first(),
            'weight_leaders': weight_leaders,
            'weight_leader_count': len(weight_leaders),
            'streak_rows': streak_rows,
        },
    )
