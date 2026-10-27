import uuid

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.activity.forms import ActivityLogForm
from apps.activity.models import ActivityLog

from .forms import EventForm, LocationReportForm
from .models import Event, EventComment, EventCommentLike, LocationReport


def event_list(request):
    active_events = Event.objects.filter(status='published').filter(
        Q(lifecycle_status='ongoing')
        | Q(lifecycle_status='not_started', event_date__gte=timezone.now())
    )
    events = active_events.annotate(
        participant_count=Count('participants', distinct=True),
    )
    now = timezone.now()
    filters = request.GET.get('filter', 'all')
    if filters == 'week':
        events = events.filter(
            Q(lifecycle_status='ongoing')
            | Q(event_date__date__lte=(now + timedelta(days=7)).date()),
        )
    if filters == 'beach':
        events = events.filter(category='beach')
    query = request.GET.get('q', '').strip()
    if query:
        events = events.filter(
            Q(title__icontains=query) | Q(location_name__icontains=query),
        )
    sort = request.GET.get('sort', 'date')
    if sort == 'newest':
        events = events.order_by('-created_at')
    else:
        events = events.order_by('event_date')
    all_events = active_events
    context = {
        'events': events,
        'event_count': events.count(),
        'active_count': all_events.count(),
        'participant_total': sum(e.participants.count() for e in all_events),
        'filters': filters,
        'sort': sort,
    }
    return render(request, 'events/event_list.html', context)


def event_detail(request, pk):
    event = get_object_or_404(
        Event.objects.annotate(
            participant_count=Count('participants', distinct=True),
        ),
        pk=pk,
    )
    if event.status == 'draft' and request.user != event.creator:
        from django.http import Http404

        raise Http404
    is_owner = request.user.is_authenticated and request.user.pk == event.creator_id
    joined = (
        request.user.is_authenticated
        and event.participants.filter(pk=request.user.pk).exists()
    )
    activity_window_closed = bool(event.event_end and event.event_end <= timezone.now())
    event_activities = ActivityLog.objects.filter(event=event).select_related(
        'user',
    )
    if not is_owner:
        event_activities = event_activities.none()
    comments = list(event.comments.select_related('user').prefetch_related('likes'))
    if request.user.is_authenticated:
        user_liked_ids = set(
            EventCommentLike.objects.filter(
                comment__event=event,
                user=request.user,
            ).values_list('comment_id', flat=True)
        )
        for c in comments:
            c.user_has_liked = c.id in user_liked_ids
    else:
        for c in comments:
            c.user_has_liked = False
    return render(
        request,
        'events/event_detail.html',
        {
            'event': event,
            'joined': joined,
            'is_owner': is_owner,
            'can_join': (
                event.status == 'published'
                and event.lifecycle_status == 'not_started'
                and not joined
                and not is_owner
                and not activity_window_closed
                and event.participant_count < event.quota
            ),
            'can_create_activity': (
                joined
                and not is_owner
                and event.accepts_activities
            ),
            'activity_window_closed': activity_window_closed,
            'available_slots': max(event.quota - event.participant_count, 0),
            'event_activities': event_activities,
            'comments': comments,
        },
    )


@login_required
def event_create(request):
    if request.method == 'POST':
        form = EventForm(request.POST, request.FILES)
        if form.is_valid():
            event = form.save(commit=False)
            event.creator = request.user
            event.status = 'draft' if 'save_draft' in request.POST else 'published'
            event.lifecycle_status = 'not_started'
            event.started_at = None
            event.completed_at = None
            event.save()
            messages.success(
                request,
                (
                    'Draf event tersimpan.'
                    if event.status == 'draft'
                    else 'Event berhasil dipublikasikan.'
                ),
            )
            return redirect('events:event_detail', pk=event.pk)
    else:
        form = EventForm(initial=request.GET)
    return render(
        request,
        'events/event_form.html',
        {'form': form, 'title': 'Create Event'},
    )


@login_required
def event_join(request, pk):
    event = get_object_or_404(Event, pk=pk, status='published')
    if request.method == 'POST':
        if event.lifecycle_status != 'not_started':
            messages.error(request, 'Pendaftaran event sudah ditutup.')
        elif event.event_end and event.event_end <= timezone.now():
            messages.error(request, 'Waktu event sudah berakhir dan pendaftaran ditutup.')
        elif event.participants.filter(pk=request.user.pk).exists():
            messages.info(request, 'Kamu sudah bergabung di event ini.')
        elif event.participants.count() >= event.quota:
            messages.error(request, 'Kuota event sudah penuh.')
        else:
            event.participants.add(request.user)
            messages.success(request, 'Kamu berhasil bergabung!')
    return redirect('events:event_detail', pk=event.pk)


@login_required
def event_comment_create(request, pk):
    event = get_object_or_404(Event, pk=pk, status='published')
    if request.method == 'POST' and request.POST.get('content', '').strip():
        EventComment.objects.create(
            event=event,
            user=request.user,
            content=request.POST['content'].strip()[:1000],
        )
    return redirect('events:event_detail', pk=pk)


@login_required
@require_POST
def event_comment_like(request, pk, comment_pk):
    comment = get_object_or_404(EventComment, pk=comment_pk, event_id=pk)
    like, created = EventCommentLike.objects.get_or_create(
        comment=comment,
        user=request.user,
    )
    if not created:
        like.delete()
        liked = False
    else:
        liked = True

    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({
            'liked': liked,
            'total_likes': comment.likes.count(),
        })
    return redirect('events:event_detail', pk=pk)


@login_required
@require_POST
def event_comment_delete(request, pk, comment_pk):
    comment = get_object_or_404(EventComment, pk=comment_pk, event_id=pk)
    if comment.user == request.user or comment.event.creator == request.user or request.user.is_superuser:
        comment.delete()
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'status': 'deleted'})
        return redirect('events:event_detail', pk=pk)
    return JsonResponse({'error': 'Tidak memiliki izin'}, status=403)



@login_required
def event_update(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if request.user != event.creator:
        return redirect('events:event_detail', pk=event.pk)

    if request.method == 'POST':
        form = EventForm(request.POST, instance=event)
        if form.is_valid():
            form.save()
            return redirect('events:event_detail', pk=event.pk)
    else:
        form = EventForm(instance=event)

    return render(
        request,
        'events/event_form.html',
        {'form': form, 'event': event, 'title': 'Edit Event'},
    )


@login_required
def event_delete(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if request.user != event.creator:
        return redirect('events:event_detail', pk=event.pk)

    if request.method == 'POST':
        event.delete()
        return redirect('events:event_list')

    return render(request, 'events/event_confirm_delete.html', {'event': event})


@login_required
@require_POST
def event_start(request, pk):
    with transaction.atomic():
        event = get_object_or_404(Event.objects.select_for_update(), pk=pk)
        if event.creator_id != request.user.pk:
            raise PermissionDenied
        try:
            event.start()
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, 'Event berhasil dimulai.')
    return redirect('events:event_detail', pk=pk)


@login_required
@require_POST
def event_complete(request, pk):
    with transaction.atomic():
        event = get_object_or_404(Event.objects.select_for_update(), pk=pk)
        if event.creator_id != request.user.pk:
            raise PermissionDenied
        try:
            event.complete()
        except ValidationError as error:
            messages.error(request, error.messages[0])
        else:
            messages.success(request, 'Event ditandai selesai.')
    return redirect('events:event_detail', pk=pk)


@login_required
def event_activity_create(request, pk):
    event = get_object_or_404(Event, pk=pk, status='published')
    if not event.accepts_activities:
        messages.error(request, 'Event belum berlangsung atau sudah berakhir.')
        return redirect('events:event_detail', pk=event.pk)
    if (
        request.user.pk == event.creator_id
        or not event.participants.filter(pk=request.user.pk).exists()
    ):
        raise PermissionDenied

    if request.method == 'POST':
        form = ActivityLogForm(request.POST, request.FILES or None)
        if form.is_valid():
            activity = form.save(commit=False)
            activity.user = request.user
            activity.event = event
            activity.verification_status = 'pending'
            activity.reviewed_at = None
            activity.reviewed_by = None
            activity.save()
            form.save_m2m()
            messages.success(
                request,
                'Aktivitas tersimpan dan menunggu verifikasi penyelenggara.',
            )
            return redirect('apps.activity:activity_detail', pk=activity.pk)
    else:
        form = ActivityLogForm()

    return render(
        request,
        'activity/create.html',
        {
            'form': form,
            'event': event,
        },
    )


@login_required
def event_my_activities(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if event.status == 'draft' and request.user.pk != event.creator_id:
        from django.http import Http404

        raise Http404
    activities = (
        ActivityLog.objects.filter(event=event, user=request.user)
        .select_related('reviewed_by')
        .order_by('-created_at')
    )
    return render(
        request,
        'events/event_my_activities.html',
        {'event': event, 'activities': activities},
    )


@login_required
@require_POST
def event_activity_review(request, pk, activity_pk):
    event = get_object_or_404(Event, pk=pk)
    if event.creator_id != request.user.pk:
        raise PermissionDenied
    if event.lifecycle_status not in ('ongoing', 'completed'):
        messages.error(request, 'Aktivitas hanya dapat ditinjau setelah event dimulai.')
        return redirect('events:event_detail', pk=event.pk)

    activity = get_object_or_404(ActivityLog, pk=activity_pk, event=event)
    if activity.user_id == request.user.pk:
        raise PermissionDenied
    if activity.verification_status != 'pending':
        messages.info(request, 'Aktivitas ini sudah pernah ditinjau.')
        return redirect('events:event_detail', pk=event.pk)

    decision = request.POST.get('decision')
    if decision not in ('verified', 'rejected'):
        return HttpResponseBadRequest('Keputusan verifikasi tidak valid.')

    activity.verification_status = decision
    activity.reviewed_at = timezone.now()
    activity.reviewed_by = request.user
    activity.save(update_fields=[
        'verification_status',
        'reviewed_at',
        'reviewed_by',
        'updated_at',
    ])
    messages.success(request, 'Status aktivitas berhasil diperbarui.')
    return redirect('events:event_detail', pk=event.pk)


def report_list(request):
    reports = LocationReport.objects.all().order_by('-created_at')
    return render(
        request,
        'events/report_list.html',
        {'reports': reports},
    )


def report_detail(request, pk):
    report = get_object_or_404(LocationReport, pk=pk)
    has_coordinates = report.latitude is not None and report.longitude is not None
    return render(
        request,
        'events/report_detail.html',
        {'report': report, 'has_coordinates': has_coordinates},
    )


@login_required
def report_create(request):
    if request.method == 'POST':
        form = LocationReportForm(request.POST, request.FILES)
        if form.is_valid():
            report = form.save(commit=False)
            report.reporter = request.user
            report.submission_key = str(form.cleaned_data['submission_key'])
            report.verification_status = 'pending'
            report.reviewed_at = None
            report.reviewed_by = None
            try:
                with transaction.atomic():
                    report.save()
            except IntegrityError:
                duplicate = LocationReport.objects.filter(
                    submission_key=report.submission_key,
                    reporter=request.user,
                ).first()
                if duplicate:
                    return redirect('events:report_detail', pk=duplicate.pk)
                raise
            messages.success(
                request,
                'Laporan berhasil dikirim. Kontribusi berat menunggu verifikasi admin.',
            )
            return redirect('events:report_detail', pk=report.pk)
    else:
        form = LocationReportForm(initial={'submission_key': uuid.uuid4()})
    return render(
        request,
        'events/report_form.html',
        {'form': form, 'title': 'Buat Laporan Lokasi'},
    )


@login_required
def report_update(request, pk):
    report = get_object_or_404(LocationReport, pk=pk)
    if request.user != report.reporter:
        return redirect('events:report_detail', pk=report.pk)

    if request.method == 'POST':
        form = LocationReportForm(request.POST, request.FILES, instance=report)
        if form.is_valid():
            updated = form.save(commit=False)
            if report.verification_status == 'verified':
                updated.verification_status = 'pending'
                updated.reviewed_at = None
                updated.reviewed_by = None
            updated.save()
            messages.success(
                request,
                (
                    'Laporan berhasil diperbarui. Perubahan kontribusi '
                    'menunggu verifikasi ulang.'
                ),
            )
            return redirect('events:report_detail', pk=report.pk)
    else:
        form = LocationReportForm(
            instance=report,
            initial={'submission_key': report.submission_key or uuid.uuid4()},
        )

    return render(
        request,
        'events/report_form.html',
        {'form': form, 'report': report, 'title': 'Edit Location Report'},
    )


@login_required
def report_delete(request, pk):
    report = get_object_or_404(LocationReport, pk=pk)
    if request.user != report.reporter:
        return redirect('events:report_detail', pk=report.pk)

    if request.method == 'POST':
        report.delete()
        return redirect('events:report_list')

    return render(request, 'events/report_confirm_delete.html', {'report': report})
