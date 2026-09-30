from django.shortcuts import render
from .models import ActivityLog

def activity_feed(request):
    # Semua aktivitas terbaru beserta relasi user dan likes
    activities = ActivityLog.objects.all().select_related('user').prefetch_related('likes', 'comments')
    
    context = {
        'activities': activities,
    }
    return render(request, 'activity/feed.html', context)