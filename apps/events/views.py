import uuid
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from apps.activity.forms import ActivityLogForm
from apps.activity.models import ActivityLog

from .forms import EventForm, LocationReportForm
from .models import Event, EventComment, EventCommentLike, LocationReport

#mengatur logika utama, seperti membuat Event, mengedit, mengarsipkan, 
#join dan cancel join, hingga memulai dan menyelesaikan Event.
def event_list(request):
    published_events = Q(
        status='published',
        is_archived=False,
    ) & (
        Q(lifecycle_status='ongoing')
        | Q(lifecycle_status='not_started', event_date__gte=timezone.now())
    )
    if request.user.is_authenticated:
        base_filter = published_events | Q(status='draft', creator=request.user, is_archived=False)
    else:
        base_filter = published_events

    active_events = Event.objects.filter(base_filter).annotate(
        participant_count=Count('participants', distinct=True),
    )
    events = active_events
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
    user_joined_ids = set()
    if request.user.is_authenticated:
        user_joined_ids = set(request.user.joined_events.values_list('pk', flat=True))

    for event in events:
        event.sync_lifecycle_status()
        event.is_user_joined = event.pk in user_joined_ids
        event.is_user_creator = (event.creator_id == request.user.pk) if request.user.is_authenticated else False

    all_events = active_events
    context = {
        'events': events,
        'event_count': events.count(),
        'active_count': all_events.count(),
        'participant_total': sum(event.participant_count for event in all_events),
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
    event.sync_lifecycle_status()
    is_owner = request.user.is_authenticated and request.user.pk == event.creator_id
    joined = (
        request.user.is_authenticated
        and event.participants.filter(pk=request.user.pk).exists()
    )
    if event.status == 'draft' and not is_owner:
        raise Http404
    if event.is_archived and not (is_owner or joined):
        raise Http404

    activity_window_closed = bool(event.event_end and event.event_end <= timezone.now())
    event_start_passed = bool(event.event_date and event.event_date <= timezone.now())
    has_user_activity = (
        joined
        and ActivityLog.objects.filter(event=event, user=request.user).exists()
    )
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
            'can_edit_event': (
                is_owner
                and not event.is_archived
                and event.lifecycle_status != 'completed'
            ),
            'edit_restricted': event.lifecycle_status == 'ongoing',
            'can_delete_event': is_owner and event.can_be_deleted(),
            'delete_block_message': (
                'Event hanya dapat dihapus paling lambat 24 jam sebelum jadwal dimulai.'
            ),
            'can_cancel_join': (
                joined
                and not is_owner
                and not event.is_archived
                and event.lifecycle_status in ('not_started', 'ongoing')
                and not (
                    event.lifecycle_status == 'ongoing'
                    and has_user_activity
                )
            ),
            'has_user_activity': has_user_activity,
            'cancel_join_block_message': (
                'Keikutsertaan tidak dapat dibatalkan setelah aktivitas dikirim.'
                if has_user_activity
                else 'Keikutsertaan tidak dapat dibatalkan setelah event selesai.'
            ),
            'can_join': (
                event.status == 'published'
                and not event.is_archived
                and event.lifecycle_status == 'not_started'
                and not joined
                and not is_owner
                and event.event_date is not None
                and not event_start_passed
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
    if request.method != 'POST':
        get_object_or_404(
            Event,
            pk=pk,
            status='published',
            is_archived=False,
        )
        return redirect('events:event_detail', pk=pk)

    with transaction.atomic():
        event = get_object_or_404(
            Event.objects.select_for_update(),
            pk=pk,
            status='published',
            is_archived=False,
        )
        if event.lifecycle_status != 'not_started':
            messages.error(request, 'Pendaftaran event sudah ditutup.')
        elif event.event_date is None or event.event_date <= timezone.now():
            messages.error(request, 'Waktu event sudah berakhir dan pendaftaran ditutup.')
        elif event.participants.filter(pk=request.user.pk).exists():
            messages.info(request, 'Kamu sudah bergabung di event ini.')
        elif event.participants.count() >= event.quota:
            messages.error(request, 'Kuota event sudah penuh.')
        else:
            event.participants.add(request.user)
            messages.success(request, 'Kamu berhasil bergabung!')
    next_url = request.POST.get('next')
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(next_url)
    return redirect('events:event_detail', pk=event.pk)


@login_required
@require_POST
def event_cancel_join(request, pk):
    with transaction.atomic():
        event = get_object_or_404(
            Event.objects.select_for_update(),
            pk=pk,
            is_archived=False,
        )

        event.sync_lifecycle_status()
        if event.creator_id == request.user.pk:
            messages.error(request, 'Penyelenggara tidak dapat membatalkan status pemilik event.')
        elif not event.participants.filter(pk=request.user.pk).exists():
            messages.error(request, 'Kamu belum bergabung sebagai peserta event ini.')
        elif not event.can_cancel_participation:
            messages.error(request, 'Keikutsertaan tidak dapat dibatalkan setelah event selesai.')
        elif event.lifecycle_status == 'ongoing' and ActivityLog.objects.filter(
            event=event,
            user=request.user,
        ).exists():
            messages.error(
                request,
                'Keikutsertaan tidak dapat dibatalkan setelah aktivitas dikirim.',
            )
        elif event.lifecycle_status not in ('not_started', 'ongoing'):
            messages.error(request, 'Keikutsertaan event ini tidak dapat dibatalkan.')
        else:
            event.participants.remove(request.user)
            messages.success(request, 'Keikutsertaan event berhasil dibatalkan.')

    next_url = request.POST.get('next')
    if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(next_url)
    return redirect('events:event_detail', pk=event.pk)


@login_required
def event_comment_create(request, pk):
    event = get_object_or_404(
        Event,
        pk=pk,
        status='published',
        is_archived=False,
    )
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
    event = get_object_or_404(
        Event,
        pk=pk,
        status='published',
        is_archived=False,
    )
    if request.method == 'POST':
        comment = get_object_or_404(EventComment, pk=comment_pk, event=event)
        like, created = EventCommentLike.objects.get_or_create(
            comment=comment,
            user=request.user,
        )
        if not created:
            like.delete()
    return redirect('events:event_detail', pk=pk)


@login_required
@require_http_methods(['GET', 'POST'])
def event_update(request, pk):
    edit_restricted = False
    if request.method == 'POST':
        with transaction.atomic():
            event = get_object_or_404(
                Event.objects.select_for_update(),
                pk=pk,
                is_archived=False,
            )
            if request.user.pk != event.creator_id:
                raise PermissionDenied
            if event.lifecycle_status == 'completed':
                raise PermissionDenied('Event yang selesai tidak dapat diedit.')

            edit_restricted = event.lifecycle_status == 'ongoing'
            editable_fields = (
                ('description', 'organizer_notes')
                if edit_restricted
                else None
            )
            form = EventForm(
                request.POST,
                request.FILES,
                instance=event,
                editable_fields=editable_fields,
            )
            if form.is_valid():
                updated_event = form.save(commit=False)
                if updated_event.status == 'draft' and 'publish' in request.POST:
                    updated_event.status = 'published'
                updated_event.save()
                form.save_m2m()
                messages.success(request, 'Event berhasil diperbarui.')
                return redirect('events:event_detail', pk=event.pk)
    else:
        event = get_object_or_404(Event, pk=pk, is_archived=False)
        if request.user.pk != event.creator_id:
            raise PermissionDenied
        if event.lifecycle_status == 'completed':
            raise PermissionDenied('Event yang selesai tidak dapat diedit.')
        edit_restricted = event.lifecycle_status == 'ongoing'
        editable_fields = (
            ('description', 'organizer_notes')
            if edit_restricted
            else None
        )
        form = EventForm(instance=event, editable_fields=editable_fields)

    return render(
        request,
        'events/event_form.html',
        {
            'form': form,
            'event': event,
            'title': 'Edit Event',
            'edit_restricted': edit_restricted,
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def event_delete(request, pk):
    if request.method == 'POST':
        with transaction.atomic():
            event = get_object_or_404(
                Event.objects.select_for_update(),
                pk=pk,
                is_archived=False,
            )
            if request.user.pk != event.creator_id:
                raise PermissionDenied

            try:
                event.archive(now=timezone.now())
            except ValidationError as error:
                messages.error(request, error.messages[0])
                return redirect('events:event_detail', pk=event.pk)

            messages.success(request, 'Event berhasil dihapus dari daftar publik.')
            return redirect('events:event_list')

    event = get_object_or_404(Event, pk=pk, is_archived=False)
    if request.user.pk != event.creator_id:
        raise PermissionDenied

    return render(
        request,
        'events/event_confirm_delete.html',
        {
            'event': event,
            'can_delete_event': event.can_be_deleted(),
            'delete_block_message': (
                'Event hanya dapat dihapus paling lambat 24 jam sebelum jadwal dimulai.'
            ),
        },
    )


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
    if request.method == 'POST':
        with transaction.atomic():
            event = get_object_or_404(
                Event.objects.select_for_update(),
                pk=pk,
                status='published',
                is_archived=False,
            )
            if not event.accepts_activities:
                messages.error(request, 'Event belum berlangsung atau sudah berakhir.')
                return redirect('events:event_detail', pk=event.pk)
            if (
                request.user.pk == event.creator_id
                or not event.participants.filter(pk=request.user.pk).exists()
            ):
                raise PermissionDenied

            activity_initial = _activity_initial_from_event(event)
            form_data = request.POST.copy()
            for field_name, value in activity_initial.items():
                if field_name not in form_data:
                    form_data[field_name] = value
            form = ActivityLogForm(
                form_data,
                request.FILES or None,
                initial=activity_initial,
            )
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
        event = get_object_or_404(
            Event,
            pk=pk,
            status='published',
            is_archived=False,
        )
        if not event.accepts_activities:
            messages.error(request, 'Event belum berlangsung atau sudah berakhir.')
            return redirect('events:event_detail', pk=event.pk)
        if (
            request.user.pk == event.creator_id
            or not event.participants.filter(pk=request.user.pk).exists()
        ):
            raise PermissionDenied
        form = ActivityLogForm(initial=_activity_initial_from_event(event))

    return render(
        request,
        'activity/create.html',
        {
            'form': form,
            'event': event,
        },
    )


def _activity_initial_from_event(event):
    initial = {
        'title': event.title,
        'location': event.location_name,
        'description': event.description,
    }
    if event.event_date:
        now = timezone.now()
        duration_minutes = None
        if event.event_end and event.event_end > event.event_date:
            max_duration = int((event.event_end - event.event_date).total_seconds() // 60)
            if now > event.event_date:
                elapsed = int((now - event.event_date).total_seconds() // 60)
                duration_minutes = min(elapsed, max_duration)
            else:
                duration_minutes = max_duration
        elif now > event.event_date:
            duration_minutes = int((now - event.event_date).total_seconds() // 60)
        if duration_minutes and duration_minutes > 0:
            initial['duration_minutes'] = duration_minutes
    return initial


@login_required
def event_my_activities(request, pk):
    event = get_object_or_404(Event, pk=pk)
    is_owner = request.user.pk == event.creator_id
    is_participant = event.participants.filter(pk=request.user.pk).exists()
    if (event.status == 'draft' and not is_owner) or (
        event.is_archived and not (is_owner or is_participant)
    ):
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
    if event.is_archived:
        messages.error(request, 'Event yang diarsipkan hanya dapat dilihat sebagai riwayat.')
        return redirect('events:event_detail', pk=event.pk)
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
    total_reports = reports.count()
    cleaned_reports = reports.filter(cleanup_status='cleaned').count()
    uncleaned_reports = reports.filter(cleanup_status='reported').count()
    return render(
        request,
        'events/report_list.html',
        {
            'reports': reports,
            'total_reports': total_reports,
            'cleaned_reports': cleaned_reports,
            'uncleaned_reports': uncleaned_reports,
        },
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

    if report.verification_status == 'verified':
        messages.error(request, 'Laporan yang sudah diverifikasi tidak dapat dihapus')
        return redirect('events:report_detail', pk=report.pk)
    
    

    if request.method == 'POST':
        report.delete()
        return redirect('events:report_list')

    return render(request, 'events/report_confirm_delete.html', {'report': report})
