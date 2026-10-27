from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from .forms import EventForm, LocationReportForm
from .models import Event, LocationReport


def event_list(request):
    events = Event.objects.all().order_by('-event_date', '-created_at')
    return render(request, 'events/event_list.html', {'events': events})


def event_detail(request, pk):
    event = get_object_or_404(Event, pk=pk)
    return render(request, 'events/event_detail.html', {'event': event})


@login_required
def event_create(request):
    if request.method == 'POST':
        form = EventForm(request.POST)
        if form.is_valid():
            event = form.save(commit=False)
            event.creator = request.user
            event.save()
            return redirect('events:event_detail', pk=event.pk)
    else:
        form = EventForm(initial=request.GET)
    return render(request, 'events/event_form.html', {'form': form, 'title': 'Create Event'})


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

    return render(request, 'events/event_form.html', {'form': form, 'event': event, 'title': 'Edit Event'})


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
    return render(request, 'events/report_list.html', {'reports': reports})


def report_detail(request, pk):
    report = get_object_or_404(LocationReport, pk=pk)
    return render(request, 'events/report_detail.html', {'report': report})


@login_required
def report_create(request):
    if request.method == 'POST':
        form = LocationReportForm(request.POST, request.FILES)
        if form.is_valid():
            report = form.save(commit=False)
            report.reporter = request.user
            report.save()
            return redirect('events:report_detail', pk=report.pk)
    else:
        form = LocationReportForm()
    return render(request, 'events/report_form.html', {'form': form, 'title': 'Create Location Report'})


@login_required
def report_update(request, pk):
    report = get_object_or_404(LocationReport, pk=pk)
    if request.user != report.reporter:
        return redirect('events:report_detail', pk=report.pk)

    if request.method == 'POST':
        form = LocationReportForm(request.POST, request.FILES, instance=report)
        if form.is_valid():
            form.save()
            return redirect('events:report_detail', pk=report.pk)
    else:
        form = LocationReportForm(instance=report)

    return render(request, 'events/report_form.html', {'form': form, 'report': report, 'title': 'Edit Location Report'})


@login_required
def report_delete(request, pk):
    report = get_object_or_404(LocationReport, pk=pk)
    if request.user != report.reporter:
        return redirect('events:report_detail', pk=report.pk)

    if request.method == 'POST':
        report.delete()
        return redirect('events:report_list')

    return render(request, 'events/report_confirm_delete.html', {'report': report})
