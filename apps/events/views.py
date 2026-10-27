import uuid

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .forms import EventForm, LocationReportForm
from .models import Event, EventComment, EventCommentLike, LocationReport


def event_list(request):
    events = Event.objects.filter(status='published').annotate(
        participant_count=Count('participants', distinct=True),
    )
    now = timezone.now()
    events = events.filter(event_date__gte=now)
    filters = request.GET.get('filter', 'all')
    if filters == 'week':
        events = events.filter(
            event_date__date__lte=(now + timedelta(days=7)).date(),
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
    all_events = Event.objects.filter(status='published', event_date__gte=now)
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
    joined = (
        request.user.is_authenticated
        and event.participants.filter(pk=request.user.pk).exists()
    )
    return render(
        request,
        'events/event_detail.html',
        {
            'event': event,
            'joined': joined,
            'available_slots': max(event.quota - event.participant_count, 0),
            'comments': event.comments.select_related('user').prefetch_related('likes'),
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
        if event.participants.filter(pk=request.user.pk).exists():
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
def event_comment_like(request, pk, comment_pk):
    if request.method == 'POST':
        comment = get_object_or_404(EventComment, pk=comment_pk, event_id=pk)
        like, created = EventCommentLike.objects.get_or_create(
            comment=comment,
            user=request.user,
        )
        if not created:
            like.delete()
    return redirect('events:event_detail', pk=pk)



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
