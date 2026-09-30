from django.contrib import admin

from .models import Event, LocationReport


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ('title', 'creator', 'location_name', 'event_date', 'quota')
    list_filter = ('event_date', 'creator')
    search_fields = ('title', 'location_name', 'creator__username')


@admin.register(LocationReport)
class LocationReportAdmin(admin.ModelAdmin):
    list_display = ('reporter', 'category', 'urgency', 'created_at')
    list_filter = ('category', 'urgency', 'created_at')
    search_fields = ('description', 'reporter__username')
