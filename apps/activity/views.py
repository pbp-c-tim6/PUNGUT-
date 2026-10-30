from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.db.models import Count, F, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST
from apps.accounts.models import User
from apps.accounts.models import can_view_user_content
from .models import ActivityLog, Like, Comment
from .forms import ActivityLogForm, CommentForm

def activity_feed(request):
    if request.user.is_authenticated:
        visible_activity_users = User.objects.filter(
            Q(user_settings__isnull=True)
            | Q(user_settings__is_private=False)
            | Q(followers_set__follower=request.user)
        ).values("pk")
        public_filter = (
            (Q(user_id__in=visible_activity_users) | Q(user=request.user))
            & (Q(event__isnull=True) | Q(verification_status='verified'))
        )
        own_pending_filter = Q(user=request.user, verification_status='pending')
        activities_filter = public_filter | own_pending_filter
    else:
        visible_activity_users = User.objects.filter(
            Q(user_settings__isnull=True)
            | Q(user_settings__is_private=False)
        ).values("pk")
        activities_filter = (
            Q(user_id__in=visible_activity_users)
            & (Q(event__isnull=True) | Q(verification_status='verified'))
        )

    activities = (
        ActivityLog.objects.filter(activities_filter)
        .select_related('user', 'event')
        .annotate(
            like_count=Count('likes', distinct=True),
            comment_count=Count('comments', distinct=True),
        )
    )

    scope = request.GET.get('scope', 'all')
    if scope == 'following' and request.user.is_authenticated:
        following_user_ids = request.user.following.values_list('pk', flat=True)
        activities = activities.filter(user_id__in=following_user_ids)
    else:
        scope = 'all'

    has_photo = request.GET.get('has_photo')
    if has_photo == '1':
        activities = activities.filter(
            Q(photo_file__isnull=False) & ~Q(photo_file='')
            | Q(photo__isnull=False) & ~Q(photo='')
        )

    min_likes = request.GET.get('min_likes')
    if min_likes == '1':
        activities = activities.filter(like_count__gte=1)

    sort = request.GET.get('sort', 'created_desc')
    sort_mapping = {
        'created_desc': ('-created_at',),
        'created_asc': ('created_at',),
        'likes_desc': ('-like_count', '-created_at'),
        'views_desc': ('-views_count', '-created_at'),
    }
    order_fields = sort_mapping.get(sort, ('-created_at',))
    if sort not in sort_mapping:
        sort = 'created_desc'

    activities = activities.order_by(*order_fields)

    has_active_filters = (
        (scope != 'all')
        or (sort != 'created_desc')
        or (has_photo == '1')
        or (min_likes == '1')
    )

    context = {
        'activities': activities,
        'current_scope': scope,
        'current_sort': sort,
        'current_has_photo': has_photo == '1',
        'current_min_likes': min_likes == '1',
        'has_active_filters': has_active_filters,
    }
    return render(request, 'feed.html', context)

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
def comments_thread(request, pk):
    activity = get_object_or_404(
        ActivityLog.objects.select_related('user'),
        pk=pk,
    )
    if request.method == 'POST':
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())

        form = CommentForm(request.POST)
        if form.is_valid():
            comment = form.save(commit=False)
            comment.user = request.user
            comment.activity = activity
            comment.save()
            return redirect('apps.activity:comments_thread', pk=activity.pk)
    else:
        form = CommentForm()

    comments = (
        activity.comments.filter(parent__isnull=True)
        .select_related('user')
        .order_by('created_at')
    )
    return render(
        request,
        'activity/comments_thread.html',
        {
            'activity': activity,
            'comments': comments,
            'form': form,
        },
    )


@require_http_methods(['GET', 'POST'])
def activity_detail(request, pk):
    activity = get_object_or_404(
        ActivityLog.objects.select_related('user').annotate(
            like_count=Count('likes', distinct=True),
            comment_count=Count('comments', distinct=True),
        ),
        pk=pk,
    )
    if not can_view_user_content(request.user, activity.user):
        raise Http404

    if request.method == 'GET':
        session_key = f'viewed_activity_{activity.pk}'
        if not request.session.get(session_key, False):
            ActivityLog.objects.filter(pk=activity.pk).update(views_count=F('views_count') + 1)
            request.session[session_key] = True
            activity.views_count += 1

    user_has_liked = False
    if request.user.is_authenticated:
        user_has_liked = Like.objects.filter(user=request.user, activity=activity).exists()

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

@require_POST
def activity_share(request, pk):
    updated_count = ActivityLog.objects.filter(pk=pk).update(share_count=F('share_count') + 1)
    
    if not updated_count:
        return JsonResponse({'error': 'Activity not found'}, status=404)

    activity = ActivityLog.objects.only('share_count').get(pk=pk)

    return JsonResponse({
        'success': True,
        'share_count': activity.share_count,
    })
@login_required
@require_POST
def comment_delete(request, pk):
    comment = get_object_or_404(Comment, pk=pk)
    activity_pk = comment.activity.pk

    if comment.user == request.user or comment.activity.user == request.user or request.user.is_superuser:
        comment.delete()
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'status': 'deleted'})
        return redirect('apps.activity:activity_detail', pk=activity_pk)

    return JsonResponse({'error': 'Tidak memiliki izin'}, status=403)

@login_required
@require_POST
def activity_delete(request, pk):
    activity = get_object_or_404(ActivityLog, pk=pk)
    if not activity.can_be_deleted_by(request.user):
        if activity.user_id == request.user.pk and activity.verification_status == 'verified':
            error_msg = 'Aktivitas yang telah diverifikasi tidak dapat dihapus.'
        else:
            error_msg = 'Tidak memiliki izin'
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'error': error_msg}, status=403)
        messages.error(request, error_msg)
        return redirect('apps.activity:activity_detail', pk=pk)
    activity.delete()
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({'status': 'deleted'})
    return redirect('apps.activity:feed')
