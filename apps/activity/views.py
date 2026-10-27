from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db.models import Count, F
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST
from .models import ActivityLog, Like, Comment
from .forms import ActivityLogForm, CommentForm



def activity_feed(request):
    activities = (
        ActivityLog.objects.select_related('user')
        .annotate(
            like_count=Count('likes', distinct=True),
            comment_count=Count('comments', distinct=True),
        )
        .order_by('-created_at')
    )
    return render(request, 'feed.html', {'activities': activities})


@login_required
def activity_create(request):
    if request.method == 'POST':
        form = ActivityLogForm(request.POST, request.FILES or None)
        if form.is_valid():
            activity = form.save(commit=False)
            activity.user = request.user
            activity.save()
            return redirect('apps.activity:activity_detail', pk=activity.pk)
    else:
        form = ActivityLogForm()

    return render(request, 'activity/create.html', {'form': form})


@require_http_methods(['GET', 'POST'])
def activity_detail(request, pk):
    activity = get_object_or_404(
        ActivityLog.objects.select_related('user').annotate(
            like_count=Count('likes', distinct=True),
            comment_count=Count('comments', distinct=True),
        ),
        pk=pk,
    )

    user_has_liked = False
    if request.user.is_authenticated:
        user_has_liked = Like.objects.filter(user=request.user, activity=activity).exists()

    # 1. Menangani submit komentar & balasan komentar
    if request.method == 'POST':
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        content = request.POST.get('content', '').strip()
        parent_id = request.POST.get('parent_id')

        if content:
            parent_comment = None
            if parent_id:
                parent_comment = Comment.objects.filter(pk=parent_id, activity=activity).first()

            Comment.objects.create(
                user=request.user,
                activity=activity,
                content=content,
                parent=parent_comment
            )
            return redirect('apps.activity:activity_detail', pk=activity.pk)

    # 2. Ambil hanya komentar utama (parent=None) beserta balasan dan user
    comments = (
        activity.comments.filter(parent=None)
        .select_related('user')
        .prefetch_related('replies__user', 'likes')
        .order_by('created_at')
    )

    related_activities = (
        ActivityLog.objects.exclude(pk=activity.pk)
        .select_related('user')
        .order_by('-created_at')[:3]
    )

    context = {
        'activity': activity,
        'user_has_liked': user_has_liked,
        'comments': comments,
        'related_activities': related_activities,
    }
    return render(request, 'activity/detail.html', context)

@login_required
@require_POST
def comment_like(request, pk):
    comment = get_object_or_404(Comment, pk=pk)

    if request.user in comment.likes.all():
        comment.likes.remove(request.user)
        liked = False
    else:
        comment.likes.add(request.user)
        liked = True

    return JsonResponse({
        'liked': liked,
        'total_likes': comment.likes.count(),
    })

@login_required
@require_POST
@login_required
@require_POST
def activity_like(request, pk):
    activity = get_object_or_404(ActivityLog, pk=pk)
    
    # Cari apakah user sudah me-like activity ini
    like_obj = Like.objects.filter(user=request.user, activity=activity).first()
    
    if like_obj:
        like_obj.delete()
        liked = False
    else:
        Like.objects.create(user=request.user, activity=activity)
        liked = True

    total_likes = activity.likes.count()

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'liked': liked,
            'total_likes': total_likes,
        })

    return redirect('apps.activity:activity_detail', pk=pk)


# ==============================================================================
# FITUR BAGIKAN (SHARE COUNTER)
# ==============================================================================
@require_POST
def activity_share(request, pk):
    # Mengupdate counter share_count menggunakan F() expression agar atomic & thread-safe
    updated_count = ActivityLog.objects.filter(pk=pk).update(share_count=F('share_count') + 1)
    
    if not updated_count:
        return JsonResponse({'error': 'Activity not found'}, status=404)

    activity = ActivityLog.objects.only('share_count').get(pk=pk)

    return JsonResponse({
        'success': True,
        'share_count': activity.share_count,
    })